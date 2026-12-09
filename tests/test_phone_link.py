"""Phone: a person links their own phone by a 6-digit code texted to it.

No Twilio account exists here: credentials are built at run time and every
request goes to ``httpx.MockTransport``."""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
from datetime import timedelta
from urllib.parse import parse_qs

import httpx
import pytest

from phone import service, store

PK_MOBILE = "+923001234567"


class FakeTwilio:
    def __init__(self, status: int = 201, body: dict | None = None):
        self.sent: list[dict] = []
        self.status = status
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        self.sent.append({"path": request.url.path, **form})
        if self.body is not None:
            return httpx.Response(self.status, json=self.body)
        return httpx.Response(201, json={"sid": "SM" + secrets.token_hex(16), "status": "queued"})

    def code(self) -> str:
        match = re.match(r"(\d{6}) is your MIZAN code", self.sent[-1]["Body"])
        assert match is not None
        return match.group(1)


@pytest.fixture
def phone_env(tmp_path, monkeypatch):
    from api import iqtisad
    from connectors import secrets as sealed
    from gateway import store as bab_store

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    monkeypatch.setenv("MIZAN_PHONE", "on")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + secrets.token_hex(16))
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", secrets.token_hex(16))
    monkeypatch.setenv("MIZAN_PHONE_NUMBER", "+14155550100")
    monkeypatch.setenv("MIZAN_PHONE_SMS_USD", "0.01")
    monkeypatch.setenv("MIZAN_PHONE_CALL_MINUTE_USD", "0.02")
    monkeypatch.setenv("MIZAN_PUBLIC_URL", "https://mizan.example.org")
    monkeypatch.delenv("MIZAN_PHONE_MESSAGING_SERVICE_SID", raising=False)
    monkeypatch.delenv("MIZAN_BUDGET_DAILY_USD", raising=False)
    monkeypatch.delenv("MIZAN_BUDGET_MONTHLY_USD", raising=False)
    sealed.reset_cache()
    store.reset()
    iqtisad._LEDGERS.clear()
    bab_store._STORES.clear()
    fake = FakeTwilio()
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(fake))
    yield fake
    sealed.reset_cache()
    store.reset()
    iqtisad._LEDGERS.clear()
    bab_store._STORES.clear()


def spend(owner: str) -> list[float]:
    from api import iqtisad

    ledger = iqtisad.ledger()
    assert ledger is not None
    with sqlite3.connect(ledger.path) as conn:
        return [
            row[0]
            for row in conn.execute(
                "SELECT cost_usd FROM spend WHERE owner_id = ? ORDER BY created", (owner,)
            )
        ]


async def test_a_code_texted_to_the_phone_links_it(phone_env):
    from gateway import store as bab_store

    sent = await service.start_link("alice", "0300 1234567", "PK", admin=False)
    assert sent["sent"] is True and sent["to"] == "+92 ••• ••• 567"
    assert phone_env.sent[-1]["To"] == PK_MOBILE and phone_env.sent[-1]["From"] == "+14155550100"
    assert service.status("alice")["code_waiting"] is True
    linked = service.confirm_link("alice", phone_env.code())
    assert linked["linked"]["number"] == PK_MOBILE
    assert linked["linked"]["display"] == "+92 300 1234567"
    assert store.owner_of(PK_MOBILE) == "alice"
    # Bab's link: texts from this phone become turns of one chat of Alice's.
    link = bab_store.store().link("sms", store.digest(PK_MOBILE))
    assert link is not None and link["owner_id"] == "alice"
    assert link["session_id"].startswith("sms-")
    # The code cost one text and left a receipt of digests, never the number.
    assert spend("alice") == [pytest.approx(0.01)]
    from security import sakk

    receipts = sakk.store().receipts("alice", kind="phone")
    assert {item["action"] for item in receipts} == {"link_code", "linked"}
    assert PK_MOBILE not in repr(receipts) and "923001234567" not in repr(receipts)


async def test_the_code_and_the_number_are_never_kept_in_clear(phone_env, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    await service.start_link("alice", PK_MOBILE, admin=False)
    code = phone_env.code()
    with sqlite3.connect(tmp_path / "phone.db") as conn:
        stored = conn.execute("SELECT code, number, digest FROM pending").fetchone()
    assert stored[0] != code and len(stored[0]) == 64
    assert "923001234567" not in stored[1] and "923001234567" not in stored[2]
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"923001234567" not in path.read_bytes(), path
    assert code not in caplog.text and "923001234567" not in caplog.text


async def test_five_wrong_codes_end_the_code(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    right = phone_env.code()
    wrong = f"{(int(right) + 1) % 10**6:06d}"
    for _ in range(4):
        with pytest.raises(service.PhoneError) as refused:
            service.confirm_link("alice", wrong)
        assert refused.value.code == "wrong_code"
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", wrong)
    assert refused.value.code == "too_many_tries" and refused.value.status == 429
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", right)
    assert refused.value.code == "no_code"
    assert store.linked("alice") is None


async def test_an_expired_code_is_refused(phone_env, monkeypatch):
    monkeypatch.setattr(store, "CODE_TTL", timedelta(seconds=-1))
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("alice", phone_env.code())
    assert refused.value.code == "code_expired" and refused.value.status == 410


async def test_another_persons_code_does_not_link(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        service.confirm_link("bob", phone_env.code())
    assert refused.value.code == "no_code"
    assert store.linked("bob") is None


async def test_a_second_code_within_a_minute_is_refused(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "too_soon"
    assert len(phone_env.sent) == 1


@pytest.mark.parametrize(
    ("raw", "region", "code"),
    [
        ("911", "US", "emergency"),
        ("+1 900 555 0123", None, "premium_rate"),
        ("+1 415 555", None, "invalid_number"),
        ("+1 415 555 0100", None, "own_number"),
    ],
)
async def test_numbers_mizan_never_texts_cannot_be_linked(phone_env, raw, region, code):
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", raw, region, admin=False)
    assert refused.value.code == code
    assert phone_env.sent == []


async def test_nothing_is_texted_while_texts_are_off(phone_env, monkeypatch):
    monkeypatch.setenv("MIZAN_PHONE", "off")
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "phone_off" and refused.value.status == 503
    assert phone_env.sent == []


async def test_the_code_is_refused_when_the_money_is_gone(phone_env, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.005")
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "budget_exhausted" and refused.value.status == 402
    assert phone_env.sent == [] and spend("alice") == []


async def test_a_text_twilio_refused_is_not_paid_for(phone_env, monkeypatch):
    refusing = FakeTwilio(400, {"code": 21211, "message": "Invalid 'To' Phone Number"})
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(refusing))
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "invalid_number" and refused.value.status == 400
    assert spend("alice") == [0.0]
    assert service.status("alice")["code_waiting"] is False


async def test_a_phone_twilio_says_opted_out_is_remembered(phone_env, monkeypatch):
    refusing = FakeTwilio(400, {"code": 21610, "message": "Attempt to send to unsubscribed"})
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(refusing))
    with pytest.raises(service.PhoneError) as refused:
        await service.start_link("alice", PK_MOBILE, admin=False)
    assert refused.value.code == "opted_out" and refused.value.status == 409
    assert store.opted_out(PK_MOBILE) is True
    assert spend("alice") == [0.0]


async def test_a_recycled_number_moves_to_whoever_holds_the_phone(phone_env):
    await service.start_link("alice", PK_MOBILE, admin=False)
    service.confirm_link("alice", phone_env.code())
    await service.start_link("bob", PK_MOBILE, admin=False)
    service.confirm_link("bob", phone_env.code())
    assert store.owner_of(PK_MOBILE) == "bob"
    assert store.linked("alice") is None


async def test_unlinking_ends_the_channel(phone_env):
    from gateway import store as bab_store

    await service.start_link("alice", PK_MOBILE, admin=False)
    service.confirm_link("alice", phone_env.code())
    assert service.unlink("alice") is True
    assert store.owner_of(PK_MOBILE) is None
    assert bab_store.store().link_for_owner("sms", "alice") is None
    assert service.unlink("alice") is False


@pytest.fixture
def api(phone_env, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", secrets.token_urlsafe(16), roles=["user"])
    bob = auth.create_user("bob", secrets.token_urlsafe(16), roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    headers = {
        u.username: {"Authorization": "Bearer " + auth.create_token(u)} for u in (alice, bob)
    }
    return TestClient(main.app), headers


def test_the_routes_link_and_unlink_only_your_own_phone(api, phone_env):
    client, headers = api
    assert client.get("/api/phone").status_code == 401
    shown = client.get("/api/phone", headers=headers["alice"]).json()
    assert shown["texts"] is True and shown["linked"] is None and shown["sms_usd"] == 0.01
    assert "TWILIO" not in repr(shown) and "auth_token" not in repr(shown)
    started = client.post("/api/phone/link", json={"number": PK_MOBILE}, headers=headers["alice"])
    assert started.status_code == 200 and started.json()["to"] == "+92 ••• ••• 567"
    assert (
        client.post(
            "/api/phone/link/confirm", json={"code": "12ab56"}, headers=headers["alice"]
        ).status_code
        == 422
    )
    confirmed = client.post(
        "/api/phone/link/confirm", json={"code": phone_env.code()}, headers=headers["alice"]
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["linked"]["number"] == PK_MOBILE
    # Bob sees nothing of Alice's phone.
    assert client.get("/api/phone", headers=headers["bob"]).json()["linked"] is None
    refused = client.post(
        "/api/phone/link", json={"number": "911", "region": "US"}, headers=headers["bob"]
    )
    assert refused.status_code == 400 and refused.json()["detail"]["code"] == "emergency"
    assert client.delete("/api/phone/link", headers=headers["bob"]).json() == {"unlinked": False}
    assert client.delete("/api/phone/link", headers=headers["alice"]).json() == {"unlinked": True}
    token = __import__("os").environ["TWILIO_AUTH_TOKEN"]
    for path in ("/api/phone",):
        assert token not in client.get(path, headers=headers["alice"]).text
