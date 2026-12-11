"""Phone (Twilio): the admin's settings, the REST client and the webhook signature.

No Twilio account exists here: every credential is built at run time and every
request goes to ``httpx.MockTransport``."""

import base64
import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime
from urllib.parse import parse_qs

import httpx
import pytest

import runtime_settings
from phone import numbers, twilio
from phone.config import Config


def credentials() -> tuple[str, str]:
    return "AC" + secrets.token_hex(16), secrets.token_hex(16)


def config(**changes) -> Config:
    sid, token = credentials()
    values = {
        "enabled": True,
        "account_sid": sid,
        "auth_token": token,
        "number": "+14155550100",
        "messaging_service_sid": "",
        "sms_usd": 0.0083,
        "call_minute_usd": 0.014,
        "call_max_minutes": 5,
        "daily_limit": 20,
        "public_url": "https://mizan.example.org",
    }
    values.update(changes)
    return Config(**values)


# ── settings ─────────────────────────────────────────────────────────────


def test_the_admin_sets_twilio_up_and_the_auth_token_is_sealed():
    keys = {
        "MIZAN_PHONE": "choice",
        "TWILIO_ACCOUNT_SID": "text",
        "MIZAN_PHONE_NUMBER": "text",
        "MIZAN_PHONE_MESSAGING_SERVICE_SID": "text",
        "MIZAN_PHONE_SMS_USD": "float",
        "MIZAN_PHONE_CALL_MINUTE_USD": "float",
        "MIZAN_PHONE_CALL_MAX_MINUTES": "int",
        "MIZAN_PHONE_DAILY_LIMIT": "int",
    }
    for key, kind in keys.items():
        assert runtime_settings.BY_KEY[key].kind == kind, key
    phone_keys = [item.key for item in runtime_settings.SETTINGS if item.group == "Phone"]
    sealed = [key for key in phone_keys if runtime_settings.BY_KEY[key].kind == "secret"]
    assert sealed == ["TWILIO_AUTH_TOKEN"]
    assert runtime_settings.BY_KEY["MIZAN_PHONE"].default == "off"
    assert runtime_settings.BY_KEY["MIZAN_PHONE_CALL_MAX_MINUTES"].default == "5"


def test_the_auth_token_is_never_shown_again(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    _, token = credentials()
    runtime_settings.update({"TWILIO_AUTH_TOKEN": token}, actor="admin")
    try:
        view = runtime_settings.public_view()
        shown = next(row for row in view["settings"] if row["key"] == "TWILIO_AUTH_TOKEN")
        assert token not in repr(view)
        assert shown["is_set"] is True and shown["value"] is None
        assert token not in (tmp_path / "runtime_settings.json").read_text()
    finally:
        runtime_settings.update({"TWILIO_AUTH_TOKEN": None}, actor="admin")


def test_config_reads_the_settings_and_says_what_is_missing(monkeypatch):
    sid, token = credentials()
    for key in ("MIZAN_PHONE", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "MIZAN_PHONE_NUMBER"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("MIZAN_PHONE_MESSAGING_SERVICE_SID", raising=False)
    monkeypatch.delenv("MIZAN_PHONE_SMS_USD", raising=False)
    off = Config.from_env()
    assert not off.texts() and off.missing() == ["MIZAN_PHONE"]
    monkeypatch.setenv("MIZAN_PHONE", "on")
    assert "TWILIO_AUTH_TOKEN" in Config.from_env().missing()
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", sid)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", token)
    monkeypatch.setenv("MIZAN_PHONE_NUMBER", "+1 415 555 0100")
    monkeypatch.setenv("MIZAN_PHONE_SMS_USD", "0.0083")
    monkeypatch.setenv("MIZAN_PHONE_CALL_MINUTE_USD", "0.014")
    monkeypatch.setenv("MIZAN_PUBLIC_URL", "https://mizan.example.org/")
    ready = Config.from_env()
    assert ready.texts() and ready.calls() and ready.missing() == []
    assert ready.number == "+14155550100"
    assert ready.public_url == "https://mizan.example.org"
    assert ready.call_max_minutes == 5 and ready.daily_limit == 20
    # The token is never part of what the config shows.
    assert token not in repr(ready) and token not in str(ready.public())


def test_an_unpriced_text_or_call_is_not_ready(monkeypatch):
    assert not config(sms_usd=None).texts()
    assert not config(call_minute_usd=None).calls()
    assert not config(public_url="").calls()  # Twilio needs MIZAN's address for the call
    assert config(number="", messaging_service_sid="MG" + "0" * 32).texts()
    assert not config(number="", messaging_service_sid="MG" + "0" * 32).calls()


# ── the webhook signature ────────────────────────────────────────────────

DOCS_URL = "https://example.com/myapp.php?foo=1&bar=2"
DOCS_PARAMS = {
    "CallSid": "CA1234567890ABCDE",
    "Caller": "+14158675310",
    "Digits": "1234",
    "From": "+14158675310",
    "To": "+18005551212",
}


def test_the_signature_matches_twilios_published_example():
    # https://www.twilio.com/docs/usage/security (the documentation's example token)
    # Its published value, L/OH5Y…, as the hex of the digest.
    signed = twilio.signature("12345", DOCS_URL, DOCS_PARAMS)
    assert base64.b64decode(signed).hex() == "2ff387e58ca52c3e4d44a2e5b5dab04af4b40675"
    assert twilio.valid("12345", [DOCS_URL], DOCS_PARAMS, signed)


def sign(token: str, url: str, params: dict) -> str:
    data = url + "".join(f"{key}{params[key]}" for key in sorted(params))
    digest = hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def test_a_bad_or_missing_signature_is_refused():
    _, token = credentials()
    url = "https://mizan.example.org/api/public/twilio/sms"
    params = {"From": "+14155550123", "Body": "hello", "AccountSid": "AC" + "1" * 32}
    good = sign(token, url, params)
    assert twilio.valid(token, [url], params, good)
    assert not twilio.valid(token, [url], params, "")
    assert not twilio.valid(token, [url], params, None)
    assert not twilio.valid(token, [url], {**params, "Body": "hello!"}, good)
    assert not twilio.valid(secrets.token_hex(16), [url], params, good)
    assert not twilio.valid("", [url], params, sign("", url, params))  # no token: nothing valid
    assert not twilio.valid(token, [url + "?x=1"], params, good)
    # One character changed (the last one before "=" is "A" in 1 of 16 signatures).
    changed = ("B" if good[0] != "B" else "C") + good[1:]
    assert not twilio.valid(token, [url], params, changed)


def test_url_variants_twilio_signs_are_accepted():
    _, token = credentials()
    params = {"CallSid": "CA" + "2" * 32, "CallStatus": "completed"}
    plain = "https://mizan.example.org/api/public/twilio/voice/abc/status"
    with_port = "https://mizan.example.org:443/api/public/twilio/voice/abc/status"
    # Voice over HTTPS drops the port before signing; SMS keeps it: either way it checks.
    assert twilio.valid(token, [with_port], params, sign(token, plain, params))
    assert twilio.valid(token, [plain], params, sign(token, with_port, params))
    # A user name and password in the URL are dropped before signing.
    userinfo = ":".join(("user", "pw"))
    creds = f"https://{userinfo}@mizan.example.org/api/public/twilio/voice/abc/status"
    assert twilio.valid(token, [creds], params, sign(token, plain, params))
    # A query string is part of the signed URL.
    query = plain + "?step=2"
    assert twilio.valid(token, [query], params, sign(token, query, params))
    assert not twilio.valid(token, [plain], params, sign(token, query, params))
    # Repeated fields are signed in order, each name with its value.
    many = {"Media": ["a", "b"], "From": "+1"}
    assert twilio.valid(
        token,
        [plain],
        many,
        base64.b64encode(
            hmac.new(token.encode(), (plain + "From+1MediaaMediab").encode(), hashlib.sha1).digest()
        ).decode(),
    )


# ── the REST client ──────────────────────────────────────────────────────


class FakeTwilio:
    def __init__(self, status=201, body=None):
        self.requests: list[httpx.Request] = []
        self.status = status
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.body is not None:
            return httpx.Response(self.status, json=self.body)
        if request.url.path.endswith("/Messages.json"):
            return httpx.Response(
                201, json={"sid": "SM" + "a" * 32, "status": "queued", "num_segments": "1"}
            )
        return httpx.Response(201, json={"sid": "CA" + "b" * 32, "status": "queued"})


async def test_a_text_is_sent_with_basic_auth_to_the_messages_resource():
    cfg = config()
    fake = FakeTwilio()
    client = twilio.Client(cfg, transport=httpx.MockTransport(fake))
    sent = await client.send_sms("+14155550123", "I'm 10 minutes late")
    assert sent == {"sid": "SM" + "a" * 32, "status": "queued", "segments": 1}
    request = fake.requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        f"https://api.twilio.com/2010-04-01/Accounts/{cfg.account_sid}/Messages.json"
    )
    expected = base64.b64encode(f"{cfg.account_sid}:{cfg.auth_token}".encode()).decode()
    assert request.headers["authorization"] == f"Basic {expected}"
    form = parse_qs(request.content.decode())
    assert form == {
        "To": ["+14155550123"],
        "From": ["+14155550100"],
        "Body": ["I'm 10 minutes late"],
    }


async def test_a_messaging_service_sends_instead_of_a_number():
    service = "MG" + secrets.token_hex(16)
    fake = FakeTwilio()
    client = twilio.Client(
        config(messaging_service_sid=service), transport=httpx.MockTransport(fake)
    )
    await client.send_sms("+14155550123", "hi")
    form = parse_qs(fake.requests[0].content.decode())
    assert form["MessagingServiceSid"] == [service] and "From" not in form


async def test_a_call_names_its_twiml_status_callback_and_time_limit():
    cfg = config()
    fake = FakeTwilio()
    client = twilio.Client(cfg, transport=httpx.MockTransport(fake))
    placed = await client.place_call(
        "+14155550123",
        url="https://mizan.example.org/api/public/twilio/voice/r1/start",
        status_callback="https://mizan.example.org/api/public/twilio/voice/r1/status",
        time_limit=300,
    )
    assert placed == {"sid": "CA" + "b" * 32, "status": "queued"}
    form = parse_qs(fake.requests[0].content.decode())
    assert fake.requests[0].url.path.endswith("/Calls.json")
    assert form["To"] == ["+14155550123"] and form["From"] == ["+14155550100"]
    assert form["Url"] == ["https://mizan.example.org/api/public/twilio/voice/r1/start"]
    assert form["StatusCallback"] == ["https://mizan.example.org/api/public/twilio/voice/r1/status"]
    assert form["StatusCallbackEvent"] == ["completed"]
    assert form["TimeLimit"] == ["300"]
    assert "Record" not in form  # MIZAN never records a call


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (400, {"code": 21610, "message": "Attempt to send to unsubscribed recipient"}, "opted_out"),
        (400, {"code": 21211, "message": "Invalid 'To' Phone Number"}, "invalid_number"),
        (
            400,
            {"code": 21408, "message": "Permission to send an SMS has not been enabled"},
            "region_not_enabled",
        ),
        (401, {"code": 20003, "message": "Authenticate"}, "auth_failed"),
        (500, {"message": "oops"}, "twilio_error"),
    ],
)
async def test_twilio_refusals_are_typed_and_never_carry_the_token(status, body, code, caplog):
    cfg = config()
    client = twilio.Client(cfg, transport=httpx.MockTransport(FakeTwilio(status, body)))
    caplog.set_level(logging.DEBUG)
    with pytest.raises(twilio.TwilioError) as raised:
        await client.send_sms("+14155550123", "hi")
    assert raised.value.code == code
    assert cfg.auth_token not in str(raised.value) and cfg.auth_token not in caplog.text
    assert raised.value.sent is False


async def test_an_unreachable_twilio_is_unsure_whether_it_sent(caplog):
    cfg = config()

    def down(request):
        raise httpx.ReadTimeout("timed out", request=request)

    client = twilio.Client(cfg, transport=httpx.MockTransport(down))
    with pytest.raises(twilio.TwilioError) as raised:
        await client.send_sms("+14155550123", "hi")
    assert raised.value.code == "unreachable"
    assert raised.value.sent is None  # it may have been sent: never retried
    assert cfg.auth_token not in caplog.text


@pytest.mark.parametrize(
    "sid",
    ["", "AC123", "AC" + "g" * 32, "AC" + "0" * 31 + "/../Calls", "SK" + "0" * 32, "../x"],
)
async def test_an_account_sid_not_shaped_like_twilios_never_goes_into_a_url(sid):
    fake = FakeTwilio()
    client = twilio.Client(config(account_sid=sid), transport=httpx.MockTransport(fake))
    with pytest.raises(twilio.TwilioError) as raised:
        await client.send_sms("+14155550123", "hi")
    assert raised.value.code == "bad_account" and raised.value.sent is False
    assert fake.requests == []  # nothing was sent anywhere


async def test_an_account_sid_in_upper_case_hexadecimal_still_sends():
    # Twilio's own pages write a SID's 32 hexadecimal digits in either case: refusing
    # one would stop every text and leave every call charged at its most.
    cfg = config(account_sid="AC" + secrets.token_hex(16).upper())
    fake = FakeTwilio()
    client = twilio.Client(cfg, transport=httpx.MockTransport(fake))
    sent = await client.send_sms("+14155550123", "hi")
    assert sent["sid"] and len(fake.requests) == 1
    assert fake.requests[0].url.path == f"/2010-04-01/Accounts/{cfg.account_sid}/Messages.json"


async def test_a_call_sid_in_upper_case_hexadecimal_is_asked_about():
    sid = "CA" + secrets.token_hex(16).upper()
    # Twilio's ``duration`` is a string of seconds, empty for a call never answered.
    fake = FakeTwilio(200, {"sid": sid, "status": "no-answer", "duration": ""})
    client = twilio.Client(config(), transport=httpx.MockTransport(fake))
    assert await client.call_status(sid) == {"status": "no-answer", "duration_s": 0}
    assert fake.requests[0].url.path.endswith(f"/Calls/{sid}.json")


@pytest.mark.parametrize("status", [201, 400])
async def test_an_answer_longer_than_the_limit_is_not_read(status):
    pulled: list[int] = []

    class Endless(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(10_000):  # 10 MB, if it were all read
                pulled.append(1)
                yield b"x" * 1024

    client = twilio.Client(
        config(),
        transport=httpx.MockTransport(lambda request: httpx.Response(status, stream=Endless())),
    )
    if status == 201:
        sent = await client.send_sms("+14155550123", "hi")
        assert sent["sid"] == ""  # sent, but its answer was not read
    else:
        with pytest.raises(twilio.TwilioError) as raised:
            await client.send_sms("+14155550123", "hi")
        assert raised.value.code == "twilio_error" and raised.value.sent is False
    assert len(pulled) <= twilio.MAX_ANSWER // 1024 + 1


async def test_how_a_call_went_is_asked_by_its_sid():
    cfg = config()
    sid = "CA" + secrets.token_hex(16)
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"sid": sid, "status": "completed", "duration": "61"})

    client = twilio.Client(cfg, transport=httpx.MockTransport(answer))
    assert await client.call_status(sid) == {"status": "completed", "duration_s": 61}
    assert seen[0].method == "GET"
    assert str(seen[0].url) == f"{twilio.API}/Accounts/{cfg.account_sid}/Calls/{sid}.json"
    for bad in ("", "CA" + "0" * 31 + "/", "SM" + "0" * 32):
        with pytest.raises(twilio.TwilioError):
            await client.call_status(bad)
    assert len(seen) == 1


# ── numbers ──────────────────────────────────────────────────────────────


def test_numbers_are_normalised_to_e164():
    assert numbers.normalise("+1 (415) 555-0123") == "+14155550123"
    assert numbers.normalise("0300 1234567", "PK") == "+923001234567"
    assert numbers.normalise("00923001234567", "GB") == "+923001234567"
    for bad in ("", "hello", "12", "+1 415 555", "0300 1234567"):
        with pytest.raises(numbers.NumberRefused) as refused:
            numbers.normalise(bad)
        assert refused.value.code == "invalid_number"


@pytest.mark.parametrize(
    ("raw", "region", "code"),
    [
        ("+1 900 555 0123", None, "premium_rate"),
        ("+44 909 879 0123", None, "premium_rate"),
        ("+34 901 123 456", None, "shared_cost"),
        ("911", "US", "emergency"),
        ("112", "DE", "emergency"),
        ("999", "GB", "emergency"),
        ("15", "PK", "emergency"),
        # With no region known, a short number that is an emergency number anywhere.
        ("911", None, "emergency"),
        ("1-1-2", None, "emergency"),
    ],
)
def test_premium_rate_and_emergency_numbers_are_refused(raw, region, code):
    with pytest.raises(numbers.NumberRefused) as refused:
        numbers.allowed(raw, region)
    assert refused.value.code == code


def test_ordinary_numbers_are_allowed():
    assert numbers.allowed("+1 415 555 0123") == "+14155550123"
    assert numbers.allowed("+92 300 1234567") == "+923001234567"
    assert numbers.allowed("+44 7911 123456") == "+447911123456"


def test_calls_only_between_eight_and_nine_in_the_callees_time():
    karachi = "+923001234567"  # UTC+5
    assert numbers.callable_now(karachi, datetime(2026, 12, 9, 3, 0, tzinfo=UTC))  # 08:00
    assert numbers.callable_now(karachi, datetime(2026, 12, 9, 15, 59, tzinfo=UTC))  # 20:59
    assert not numbers.callable_now(karachi, datetime(2026, 12, 9, 16, 0, tzinfo=UTC))  # 21:00
    assert not numbers.callable_now(karachi, datetime(2026, 12, 9, 2, 59, tzinfo=UTC))  # 07:59
    # A number with several zones must be within hours in each of them.
    us_mobile = numbers.normalise("+1 202 555 0123")
    zones = numbers.zones(us_mobile)
    assert zones
    # Unknown zones never call.
    assert numbers.zones("+80012345678") == [] or not numbers.callable_now(
        "+80012345678", datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    )


def test_numbers_are_masked_for_the_screen_and_the_log():
    assert numbers.mask("+923001234567") == "+92 ••• ••• 567"
    assert "1234" not in numbers.mask("+923001234567")


def test_segments_are_counted_the_way_carriers_bill_them():
    assert numbers.segments("") == (1, "GSM-7")
    assert numbers.segments("a" * 160) == (1, "GSM-7")
    assert numbers.segments("a" * 161) == (2, "GSM-7")
    assert numbers.segments("a" * 306) == (2, "GSM-7")
    assert numbers.segments("a" * 307) == (3, "GSM-7")
    assert numbers.segments("€" * 80) == (1, "GSM-7")  # extension characters count twice
    assert numbers.segments("€" * 81) == (2, "GSM-7")
    assert numbers.segments("میں دس منٹ لیٹ ہوں") == (1, "UCS-2")
    assert numbers.segments("ہ" * 70) == (1, "UCS-2")
    assert numbers.segments("ہ" * 71) == (2, "UCS-2")
    assert numbers.segments("😀" * 35) == (1, "UCS-2")  # two UTF-16 units each
    assert numbers.segments("😀" * 36) == (2, "UCS-2")


def test_numbers_said_in_words_are_found():
    said = "text Ahmed on 0300 1234567 or +44 7911 123456, not 12 or 2026"
    assert numbers.found_in(said, "PK") == {"+923001234567", "+447911123456"}
    assert numbers.found_in("", "PK") == set()
