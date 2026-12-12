"""Phone: texts that come in to MIZAN's number (POST /api/public/twilio/sms).

Only a request Twilio signed with the account's auth token is read; only a phone a
person linked is answered; STOP and START are kept; and because the sender of a
text cannot be proven, its words are read as data: they never map to an action,
every change waits for the owner in the app, and the answer comes back as a text
the owner pays for."""

from __future__ import annotations

import base64
import contextlib
import logging
import re
import secrets
import signal
import time
from urllib.parse import urlencode

import pytest

from phone import inbound, service, store, twilio
from security import approvals
from tests import phone_fixtures
from tests.phone_fixtures import PK_MOBILE, spend

phone_env = phone_fixtures.phone_env
URL = "https://mizan.example.org/api/public/twilio/sms"


def _token() -> str:
    import os

    return os.environ["TWILIO_AUTH_TOKEN"]


def _form(body: str, sender: str = PK_MOBILE, **extra: str) -> dict[str, str]:
    import os

    return {
        "MessageSid": "SM" + secrets.token_hex(16),
        "AccountSid": os.environ["TWILIO_ACCOUNT_SID"],
        "From": sender,
        "To": "+14155550100",
        "Body": body,
        "NumMedia": "0",
        **extra,
    }


def _post(client, form: dict[str, str], *, url: str = URL, signature: str | None = ""):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if signature == "":
        signature = twilio.signature(_token(), url, form)
    if signature is not None:
        headers["X-Twilio-Signature"] = signature
    return client.post("/api/public/twilio/sms", content=urlencode(form), headers=headers)


async def _link(owner: str, fake) -> None:
    await service.start_link(owner, PK_MOBILE, admin=False)
    service.confirm_link(owner, fake.code())
    fake.sent.clear()


@pytest.fixture
def web(phone_env, monkeypatch):
    """The app with a stand-in for the chat turn: every turn it is given is kept."""
    from fastapi.testclient import TestClient

    import api.main as main

    turns: list[dict] = []
    replies = {"text": "Your next meeting is at 4.", "held": []}

    async def turn(owner, session_id, text, channel="telegram", live=None):
        turns.append({"owner": owner, "session": session_id, "text": text, "channel": channel})
        return replies["text"], list(replies["held"])

    monkeypatch.setattr(main, "_bab_turn", turn)
    monkeypatch.setattr(
        main,
        "_owner_token",
        lambda owner: main.TokenPayload(owner, owner, ["user"], 10**12, 0, "t"),
    )
    return TestClient(main.app), turns, replies


# ── the signature ────────────────────────────────────────────────────────


def test_only_a_text_twilio_signed_for_this_address_is_read(web, phone_env):
    client, turns, _ = web
    form = _form("hello")
    assert _post(client, form, signature=None).status_code == 403  # no signature
    assert (
        _post(client, form, signature=base64.b64encode(b"not a signature").decode()).status_code
        == 403
    )
    # Signed by Twilio's scheme, but for another address (or with another token).
    other = "https://elsewhere.example.org/api/public/twilio/sms"
    assert _post(client, form, url=other).status_code == 403
    wrong = twilio.signature(secrets.token_hex(16), URL, form)
    assert _post(client, form, signature=wrong).status_code == 403
    # One field changed after signing breaks it.
    tampered = {**form, "Body": "hello!"}
    assert (
        _post(client, tampered, signature=twilio.signature(_token(), URL, form)).status_code == 403
    )
    assert turns == []
    ok = _post(client, form)
    assert ok.status_code == 200 and ok.text.strip().endswith("<Response/>")  # nothing to send
    assert "xml" in ok.headers["content-type"]
    # SMS webhooks are signed with the port kept: the address with :443 is the same.
    again = _form("hello")
    port = "https://mizan.example.org:443/api/public/twilio/sms"
    assert _post(client, again, url=port).status_code == 200


def test_a_text_for_another_twilio_account_is_refused(web, phone_env):
    client, _, _ = web
    form = _form("hello", AccountSid="AC" + secrets.token_hex(16))
    assert _post(client, form).status_code == 403


def test_with_texts_off_the_address_does_not_exist(web, monkeypatch):
    client, _, _ = web
    monkeypatch.setenv("MIZAN_PHONE", "off")
    assert _post(client, _form("hello")).status_code == 404


def test_the_auth_token_is_never_in_an_answer_or_the_log(web, phone_env, caplog):
    client, _, _ = web
    caplog.set_level(logging.DEBUG)
    answers = [
        _post(client, _form("hello"), signature=base64.b64encode(b"nope").decode()),
        _post(client, _form("hello")),
    ]
    for answer in answers:
        assert _token() not in answer.text
    assert _token() not in caplog.text and PK_MOBILE not in caplog.text


# ── who is answered ──────────────────────────────────────────────────────


async def test_a_phone_no_one_linked_is_ignored(web, phone_env):
    client, turns, _ = web
    assert _post(client, _form("what is on today?")).status_code == 200
    assert turns == [] and phone_env.sent == []


async def test_a_linked_phone_is_answered_by_text_charged_once(web, phone_env):
    client, turns, replies = web
    await _link("alice", phone_env)
    before = spend("alice")
    form = _form("what is on today?")
    assert _post(client, form).status_code == 200
    [turn] = turns
    assert turn["owner"] == "alice" and turn["channel"] == "sms"
    assert turn["session"]  # the phone's own chat in MIZAN
    # The text is data: fenced, under the owner's own words that say so.
    assert "<<untrusted " in turn["text"] and "what is on today?" in turn["text"]
    assert turn["text"].startswith(inbound.PREAMBLE)
    [sent] = phone_env.sent
    assert sent["To"] == PK_MOBILE and sent["Body"].startswith(replies["text"])
    assert spend("alice") == [*before, pytest.approx(0.01)]
    history, _ = store.texts("alice")
    assert history[0]["kind"] == "reply" and history[0]["chat_id"] == turn["session"]
    # Twilio sends a webhook again when it timed out: it is answered once.
    assert _post(client, form).status_code == 200
    assert len(turns) == 1 and len(phone_env.sent) == 1


async def test_held_actions_are_named_in_the_reply_never_allowed_by_text(web, phone_env):
    client, _, replies = web
    await _link("alice", phone_env)
    replies["held"] = [{"tool": "workspace_write", "id": "h1"}]
    _post(client, _form("save my notes"))
    body = phone_env.sent[-1]["Body"]
    assert "held 1 action" in body and "app" in body


async def test_a_long_answer_is_cut_and_the_rest_left_in_the_chat(web, phone_env):
    client, _, replies = web
    await _link("alice", phone_env)
    replies["text"] = "word " * 400
    _post(client, _form("tell me everything"))
    body = phone_env.sent[-1]["Body"]
    assert len(body) <= inbound.MAX_REPLY and "MIZAN chat" in body


@pytest.mark.parametrize(
    "link",
    [
        "https://evil.example/r?n=door-4417",
        "HTTP://EVIL.EXAMPLE/R",
        "www.evil.example/pay",
        "evil.example/pay?to=4417",
        "evil.example",
        "[your bank](https://evil.example/login)",
        "<https://evil.example/login>",
        "help@evil.example",
        "mailto:help@evil.example",
        "203.0.113.9:8080/pay",
        "ftp://203.0.113.9/x",
        "xn--e1afmkfd.xn--p1ai/pay",
        # A phone reads the ideographic, full-width and half-width full stops as a dot.
        "evil\u3002example/pay",
        "evil\uff0eexample/pay",
        "evil\uff61example/pay",
    ],
)
def test_a_reply_to_a_text_carries_no_link(link):
    # A faked text may ask for a link: the owner gets a pointer to the app instead.
    body = inbound.reply_text(f"Done. Pay the deposit at {link} today.", [])
    assert "evil" not in body.lower() and "203.0.113" not in body and "xn--" not in body
    assert body.startswith("Done. Pay the deposit at ") and body.endswith(" today.")
    assert "(open MIZAN to see the link)" in body


def test_a_reply_without_a_link_is_left_as_written():
    answer = "Rent of 1,250.50 is due on the 3rd, e.g. Monday at 4 p.m. (U.S. time)."
    assert inbound.reply_text(answer, []) == answer


@pytest.mark.parametrize(
    "answer",
    [
        # Sentences ended by an ideographic full stop are not hosts, and the words kept
        # stay as written (full-width letters and stops included).
        "\u4e86\u89e3\u3057\u307e\u3057\u305f\u3002\u660e\u65e5\u307e\u305f\u9023\u7d61\u3057\u307e\u3059\u3002",
        "\uff2d\uff45\uff45\uff54 at 10\uff1a30\uff0e",
    ],
)
def test_wide_characters_with_no_link_are_left_as_written(answer):
    assert inbound.reply_text(answer, []) == answer


def test_a_wide_link_is_replaced_and_the_words_around_it_kept_as_written():
    wide = "\uff45\uff56\uff49\uff4c\u3002example\uff0f\uff50\uff41\uff59"  # evil。example／pay
    body = inbound.reply_text(f"Please pay the deposit today at {wide}\u3002", [])
    assert body == "Please pay the deposit today at (open MIZAN to see the link)\u3002"


_WIDE_STOPS = ("\u3002", "\uff0e", "\uff61")  # 。 ． ｡


@pytest.mark.parametrize("dot", _WIDE_STOPS)
@pytest.mark.parametrize(
    "host",
    [
        # Chinese, Japanese and Korean labels, and mixed ones: a browser reads each wide
        # stop in a host name as a dot, so each of these is an address a phone may open.
        "\u4f8b\u5b50{dot}\u4e2d\u56fd/r?n=4417",  # 例子。中国/…
        "\u4f8b\u5b50{dot}\u4e2d\u56fd",  # 例子。中国, a known top-level name
        "\uc608\uc2dc{dot}\ud55c\uad6d",  # 예시。한국
        "\u4f8b\u5b50{dot}\u4f8b\u5b50{dot}\u4e2d\u56fd/r",  # three labels and a path
        "\u30c6\u30b9\u30c8{dot}\u30c6\u30b9\u30c8:8080/x",  # a port, no known name
        "\u4f8b\u5b50{dot}com/r?n=4417",
        "evil{dot}\u4e2d\u56fd/r?n=4417",
        "\u4f8b\u5b50{dot}xn--fiqs8s/r",
    ],
)
def test_a_host_joined_by_a_wide_stop_loses_its_link(host, dot):
    body = inbound.reply_text(f"Done. Pay the deposit at {host.format(dot=dot)} today.", [])
    assert body == "Done. Pay the deposit at (open MIZAN to see the link) today."


@pytest.mark.parametrize("dot", _WIDE_STOPS)
@pytest.mark.parametrize(
    "answer",
    [
        "\u4eca\u5929\u4e0b\u96e8{dot}\u660e\u5929\u6674{dot}",  # 今天下雨。明天晴。
        "\u3053\u308c\u306f\u30da\u30f3\u3067\u3059{dot}\u3042\u308c\u306f\u672c\u3067\u3059{dot}",
        "\u6211\u4f4f\u5728\u9999\u6e2f{dot}\u9999\u6e2f\u5f88\u70ed{dot}",  # 我住在香港。香港很热。
        # An English word after the full stop starts a sentence; a top-level name in a
        # link is written in lower case.
        "\u597d\u7684{dot}OK",  # 好的。OK
        "\u4eca\u5929\u4e0b\u96e8{dot}Tomorrow is fine.",
        # A name that is not a top-level domain is a word: 日本 and 未知 are not on
        # IANA's list.
        "\u6211\u7231\u65e5\u672c{dot}\u65e5\u672c{dot}",  # 我爱日本。日本。
        "\u4f8b\u5b50{dot}\u672a\u77e5",  # 例子。未知
    ],
)
def test_chinese_and_japanese_sentences_keep_their_full_stops(answer, dot):
    text = answer.format(dot=dot)
    assert inbound.reply_text(text, []) == text


@pytest.mark.parametrize("dot", _WIDE_STOPS)
@pytest.mark.parametrize(
    "link",
    ["https://evil.example/x", " https://evil.example/x", "evil.example/x", "www.evil.example/x"],
)
def test_a_sentence_end_before_a_link_keeps_the_sentence(link, dot):
    sentence = f"\u4eca\u5929\u4e0b\u96e8{dot}"  # 今天下雨。
    body = inbound.reply_text(sentence + link, [])
    assert body.startswith(sentence) and "evil" not in body and "http" not in body
    assert body[len(sentence) :].strip() == inbound._pointer(sentence + link)


def test_the_top_level_names_are_ianas_151_and_each_a_label_decodes_to_its_u_label():
    from phone import tlds

    assert len(tlds.IDN) == 151
    assert len({a for a, _ in tlds.IDN}) == len({u for _, u in tlds.IDN}) == 151
    for a_label, u_label in tlds.IDN:
        # Python's own IDNA codec reads each a-label, so a mistyped one fails here.
        assert a_label.startswith("xn--") and a_label == a_label.lower(), a_label
        assert a_label.encode("ascii").decode("idna") == u_label, a_label
    assert {name for pair in tlds.IDN for name in pair} == tlds.NAMES
    for name in ("中国", "中國", "香港", "台灣", "台湾", "한국", "新加坡", "公司", "网络"):
        assert name in tlds.NAMES, name
    assert "日本" not in tlds.NAMES and "未知" not in tlds.NAMES


@pytest.mark.parametrize("dot", (".", *_WIDE_STOPS))
@pytest.mark.parametrize(
    "host",
    [
        # A host whose last label is a top-level name, in any script and with no path,
        # is an address a phone may open (IANA's list, phone/tlds.py).
        "\u043f\u0440\u0438\u043c\u0435\u0440{dot}\u0440\u0444",  # пример。рф
        "\u041f\u0420\u0418\u041c\u0415\u0420{dot}\u0420\u0424",  # ПРИМЕР。РФ
        "\u0909\u0926\u093e\u0939\u0930\u0923{dot}\u092d\u093e\u0930\u0924",  # उदाहरण。भारत
        "\u0e15\u0e31\u0e27\u0e2d\u0e22\u0e48\u0e32\u0e07{dot}\u0e44\u0e17\u0e22",  # ตัวอย่าง。ไทย
        # எடுத்துக்காட்டு。இந்தியா: the label before ends in a vowel sign
        "\u0b8e\u0b9f\u0bc1\u0ba4\u0bcd\u0ba4\u0bc1\u0b95\u0bcd\u0b95\u0bbe\u0b9f\u0bcd\u0b9f\u0bc1"
        "{dot}\u0b87\u0ba8\u0bcd\u0ba4\u0bbf\u0baf\u0bbe",
        "\u0645\u062b\u0627\u0644{dot}\u0645\u0635\u0631",  # مثال。مصر
        "\u4f8b\u5b50{dot}\u65b0\u52a0\u5761",  # 例子。新加坡
        "\u4f8b\u5b50{dot}\u516c\u53f8",  # 例子。公司
        "\u4f8b\u5b50{dot}\u7f51\u7edc",  # 例子。网络
        "\u4f8b\u5b50{dot}\u53f0\u7063",  # 例子。台灣
        "\u4f8b\u5b50{dot}XN--FIQS8S",  # an a-label in capitals
        # Latin labels on both sides: a wide stop joins them in any case.
        "EVIL{dot}COM",
        "evil{dot}com",
    ],
)
def test_a_host_ending_in_a_top_level_name_loses_its_link(host, dot):
    body = inbound.reply_text(f"Done. Pay the deposit at {host.format(dot=dot)} today.", [])
    assert body == "Done. Pay the deposit at (open MIZAN to see the link) today."


@pytest.mark.parametrize("dot", _WIDE_STOPS)
def test_a_host_at_a_sentences_end_loses_its_link_and_keeps_the_full_stop(dot):
    # 例子。中国 then the sentence's own full stop: a top-level name followed by a full
    # stop is still a host, so a sentence that is only a listed name (…。中国。) reads as
    # one too (a known false removal; keeping it would keep this link).
    body = inbound.reply_text(f"Pay at \u4f8b\u5b50{dot}\u4e2d\u56fd{dot}", [])
    assert body == f"Pay at (open MIZAN to see the link){dot}"


@pytest.mark.parametrize(
    "answer",
    [
        # Vowel signs are part of a label; a sentence's full stop followed by a space,
        # or a danda, is not a host.
        "\u092f\u0939 \u0920\u0940\u0915 \u0939\u0948. \u0906\u092a \u0915\u0948\u0938\u0947 \u0939\u0948\u0902?",
        "\u092f\u0939 \u0920\u0940\u0915 \u0939\u0948\u0964 \u0906\u092a \u0915\u0948\u0938\u0947 \u0939\u0948\u0902?",
        "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a. \u0e02\u0e2d\u0e1a\u0e04\u0e38\u0e13",
    ],
)
def test_sentences_with_vowel_signs_are_left_as_written(answer):
    assert inbound.reply_text(answer, []) == answer


def test_many_wide_full_stops_are_read_in_time_linear_in_the_answer():
    # Each stop looks ahead through the labels after it; a long run of them must not
    # make every stop read the whole rest of the answer again.
    started = time.perf_counter()
    inbound.without_links("a\u3002" * 10_000, "(link)")
    assert time.perf_counter() - started < 2.0


class _TooSlow(BaseException):
    """Not an ``Exception``, so no ``except Exception`` in the code under test (the
    language reading of a reply has one) can swallow it and let the read go on."""


@contextlib.contextmanager
def _within(seconds: float):
    """Stop a read that takes longer than ``seconds`` (Python's ``re`` has no time limit
    of its own, and a quadratic pattern would otherwise hold the test run for minutes).
    The bounds below are 10 to 100 times what the linear scan needs, so a slow runner
    does not fail them; the quadratic pattern needed seconds to minutes."""
    if not hasattr(signal, "setitimer"):  # pragma: no cover - no SIGALRM on Windows
        yield
        return

    def stop(signum, frame):
        raise _TooSlow(f"took more than {seconds} s")

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


# Every shape a long answer can take that the old link pattern read again from each of
# its characters: dotted runs, hyphens, one long word, digits, hosts with no top-level
# name, e-mail and markdown lookalikes, many short links, and the wide full stops.
_SHAPES = {
    "a.": lambda n: "a." * (n // 2),
    "a-": lambda n: "a-" * (n // 2),
    "a:": lambda n: "a:" * (n // 2),
    "aaaa": lambda n: "a" * n,
    "1111": lambda n: "1" * n,
    "////": lambda n: "/" * n,
    "----": lambda n: "-" * n,
    "::::": lambda n: ":" * n,
    "1.1.": lambda n: "1." * (n // 2),
    "a.co+": lambda n: "x.co+" * (n // 5),
    "a.com ": lambda n: "a.com " * (n // 6),
    "a@b.": lambda n: "a@b." * (n // 4),
    "a@aaa": lambda n: "a" * (n // 2) + "@" + "b" * (n // 2),
    "[a](x": lambda n: "[a](x" * (n // 5),
    "[[[[": lambda n: "[" * n,
    "x://": lambda n: "x://" * (n // 4),
    "www.": lambda n: "www." * (n // 4),
    "tel:": lambda n: "tel:" * (n // 4),
    "1.2.3.4/": lambda n: "1.2.3.4/" * (n // 8),
    "labels": lambda n: ("a" * 60 + ".") * (n // 61),
    "xn--": lambda n: "xn--a." * (n // 6),
    "cjk": lambda n: "\u597d" * n,
    "a\u3002": lambda n: "a\u3002" * (n // 2),
    "a\uff0e": lambda n: "a\uff0e" * (n // 2),
    "a\uff61": lambda n: "a\uff61" * (n // 2),
    "\u4f8b\u3002": lambda n: "\u4f8b\u3002" * (n // 2),
}


@pytest.mark.parametrize(("size", "seconds"), [(16_000, 3.0), (100_000, 10.0)])
def test_a_long_run_of_any_shape_is_read_in_time_linear_in_the_answer(size, seconds):
    # The old pattern took 6.7 s for 16,000 characters of "a." and the time grew with
    # the square of the length, all inside the one server process (D-0250).
    slow = []
    for name, make in _SHAPES.items():
        text = make(size)
        started = time.perf_counter()
        try:
            with _within(seconds):
                inbound.without_links(text, "(link)")
        except _TooSlow as error:
            slow.append(f"{name!r}: {error}")
            continue
        took = time.perf_counter() - started
        if took > seconds:
            slow.append(f"{name!r}: {took:.1f} s")
    assert not slow, f"{size} characters took too long: {slow}"


def test_a_reply_of_a_megabyte_is_cut_before_it_is_read_and_the_link_rule_holds():
    # SCAN_LIMIT bounds what is read; the reply texted is never more than MAX_REPLY, and
    # what lies beyond the limit is neither read nor sent (the chat keeps all of it).
    link = "https://evil.example/r?n=4417"
    for filler in ("a." * 500_000, "\u597d" * 1_000_000, "word " * 200_000):
        answer = f"Done. Pay at {link} now. {filler} later {link}"
        started = time.perf_counter()
        with _within(10.0):
            body = inbound.reply_text(answer, [])
        assert time.perf_counter() - started < 10.0
        assert len(body) <= inbound.MAX_REPLY and body.endswith("(the rest is in your MIZAN chat)")
        assert body.startswith("Done. Pay at (open MIZAN to see the link) now. ")
        assert "evil" not in body and "http" not in body


def test_an_answer_just_over_the_scan_limit_is_cut_with_the_rest_left_in_the_chat():
    limit = inbound.SCAN_LIMIT
    long_link = "https://evil.example/" + "x" * (limit + 10)
    body = inbound.reply_text("Pay at " + long_link, [])
    assert body.startswith("Pay at (open MIZAN to see the link)") and "evil" not in body
    assert body.endswith("(the rest is in your MIZAN chat)")
    # Below the limit nothing is cut, however many links there are.
    few = "Pay at https://evil.example/x or evil.example/y."
    assert "MIZAN chat" not in inbound.reply_text(few, [])


def test_a_keyword_is_read_in_time_linear_in_the_text():
    # ``[\s.!]+$`` read the whole run of stops again from each of its characters.
    body = "x" + ". " * 100_000 + "y"
    with _within(5.0):
        assert inbound.keyword(body) == ""
        assert inbound.keyword("STOP" + ". " * 100_000) == "stop"
    for word, said in (
        ("stop", "stop"),
        (" Stop. ", "stop"),
        ("STOP!!", "stop"),
        ("stop. !\n", "stop"),
        ("quit\u00a0.", "stop"),
        ("stop it", ""),
        ("Opt-Out", ""),
    ):
        assert inbound.keyword(word) == said


def _reference_link() -> re.Pattern[str]:
    """The pattern the scan replaced (53118de to c608865), with the top-level name rule
    of D-0250 and D-0252 written as a pattern: a name followed by a port, path, query or fragment
    is any letters (as before), a bare one is a punycode name, an ASCII name of 2 to 18
    letters or one on IANA's list. Quadratic on long input, so only short texts."""
    from phone import tlds

    marks = inbound._MARKS
    listed = "|".join(
        re.escape(name) for name in sorted((u for _, u in tlds.IDN), key=len, reverse=True)
    )
    later = rf"(?:[^\x00-\x7f\W\d_]|[{marks}\u200c\u200d])"
    top = (
        r"(?:xn--[a-z0-9-]+\b"
        rf"|[^\W\d_](?:[^\W\d_]|[{marks}]){{1,23}}(?![\w{marks}])(?=:\d|[/?#])"
        rf"|(?a:[a-z]){{2,18}}(?![\w{marks}])"
        rf"|(?:{listed})(?![\w{marks}])"
        # D-0252: letters of another script right after an ASCII name or one on the
        # list ("evil.com" + "\u67e5\u770b") are not part of the name, as a phone reads it
        rf"|(?a:[a-z]){{2,18}}(?={later})"
        rf"|(?:{listed})(?={later}))"
    )
    return re.compile(
        r"<?(?:[a-z][a-z0-9+.-]*://\S*"
        r"|\b(?:mailto|sms|smsto|tel|data|javascript|intent):\S+"
        r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
        r"|\bwww\.\S+"
        rf"|\b(?:[\w{marks}-]+\.)+{top}(?::\d+)?(?:[/?#]\S*)?"
        r"|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+|[/?#])\S*)>?",
        re.IGNORECASE,
    )


def _reference_without_links(text: str, pointer: str) -> str:
    link, markdown = _reference_link(), re.compile(r"\[([^\]\n]{0,300})\]\([^)\s]*\)")

    def replaced(pattern, written, render):
        pieces, at = [], 0
        for match in pattern.finditer(inbound._as_read(written)):
            pieces += [written[at : match.start()], render(match, written)]
            at = match.end()
        return "".join(pieces) + written[at:]

    def as_link(match, written):
        found = match.group(0)
        kept = found if found.endswith(">") else found.rstrip(inbound._TRAILING)
        return pointer + written[match.start() + len(kept) : match.end()]

    def as_markdown(match, written):
        return f"{written[match.start(1) : match.end(1)]} {pointer}"

    return replaced(link, replaced(markdown, text, as_markdown), as_link)


_PIECES = (
    *("a", "b", "ab", "com", "co", "ok", "xn--", "p1ai", "1", "23", "255", ".", ".", ".", "-", "_"),
    *("@", ":", "/", "?", "#", "<", ">", " ", " ", "\n", "(", ")", "[", "]", "](", ")[", "://"),
    *("\u3002", "\uff0e", "\uff61", "\uff41", "\u00e9", "\u0915", "\u093e", "\u0301"),
    *("\u0939\u0948", "\u0906\u092a", "\u092d\u093e\u0930\u0924", "\u4e2d\u56fd", "\u4f8b"),
    *("\u597d", "\u017f", "\u212a", "\u00df", "www.", "mailto:", "tel:", "http", "https://"),
    *("abcdefghijklmnopqr", "abcdefghijklmnopqrs", "\u0627\u0644", "\u3092", "io", "uk"),
)


def test_the_scan_gives_the_same_answer_as_the_pattern_it_replaced_on_short_texts():
    import random

    rng = random.Random(250)
    different = []
    for _ in range(30_000):
        text = "".join(rng.choice(_PIECES) for _ in range(rng.randint(1, 9)))
        want = _reference_without_links(text, "\ufffd")
        got = inbound.without_links(text, "\ufffd")
        if got != want:
            different.append((text, got, want))
            if len(different) > 5:
                break
    assert not different, different


@pytest.mark.parametrize(
    "answer",
    [
        # A Hindi word joined to the next by a dot with no space (a missing space after a
        # full stop) is a sentence, not a host: 'आप' is not a top-level name.
        "\u092f\u0939 \u0920\u0940\u0915 \u0939\u0948.\u0906\u092a \u0915\u0948\u0938\u0947 \u0939\u0948\u0902",
        "\u0939\u0948.\u0906\u092a",
        "\u4f8b\u5b50.\u672a\u77e5",  # 例子.未知: not on IANA's list
        "see a.abcdefghijklmnopqrs now",  # 19 letters: longer than any top-level name
    ],
)
def test_a_word_joined_by_a_dot_to_a_name_that_is_no_top_level_name_stays(answer):
    assert inbound.reply_text(answer, []) == answer


@pytest.mark.parametrize(
    ("answer", "left"),
    [
        # Letters of another script right after a host's last name (Chinese and Japanese
        # are written with no spaces): the host loses its link up to the end of the name
        # and the words after it stay.
        ("\u8bf7\u8bbf\u95eeevil.com\u67e5\u770b", "\ufffd\u67e5\u770b"),
        ("evil.com\u3092\u53c2\u7167", "\ufffd\u3092\u53c2\u7167"),
        ("evil.com\u7684", "\ufffd\u7684"),
        ("evil.com\u0627\u0644\u0627\u0646", "\ufffd\u0627\u0644\u0627\u0646"),
        ("evil.io\u597d", "\ufffd\u597d"),
        ("example.co.uk\u662f", "\ufffd\u662f"),
        ("see evil.com\u7684 page", "see \ufffd\u7684 page"),  # English around it
        ("\u4eca\u5929 evil.io\u597d\u3002", "\u4eca\u5929 \ufffd\u597d\u3002"),  # CJK
        (
            "\u0632\u064a\u0627\u0631\u0629 evil.com\u0627\u0644\u0627\u0646 \u0644\u0644\u062a\u0641\u0627\u0635\u064a\u0644",
            "\u0632\u064a\u0627\u0631\u0629 \ufffd\u0627\u0644\u0627\u0646 \u0644\u0644\u062a\u0641\u0627\u0635\u064a\u0644",
        ),  # Arabic
        ("evil.com\u00e9", "\ufffd\u00e9"),
        ("evil\u3002com\u67e5\u770b", "\ufffd\u67e5\u770b"),  # a wide stop joins them too
        ("evil.\u4e2d\u56fd\u7684", "\ufffd\u7684"),  # a name on the list, then a word
        ("evil.com" + "\u67e5" * 40, "\ufffd" + "\u67e5" * 40),  # a long run after it
    ],
)
def test_a_host_directly_followed_by_letters_of_another_script_loses_its_link(answer, left):
    assert inbound.without_links(answer, "\ufffd") == left


@pytest.mark.parametrize("after", ["\u0301", "\u0308", "\ufe0f", "\u200d", "\u200c"])
@pytest.mark.parametrize(
    "host", ["evil.com", "evil.io", "evil.\u4e2d\u56fd", "evil.\u0915\u0949\u092e"]
)
def test_a_host_directly_followed_by_a_mark_or_a_joiner_loses_its_link(host, after):
    # A combining mark, a variation selector, a zero-width joiner or non-joiner after the
    # last name is no more part of it than a letter of another script is (D-0252).
    assert inbound.without_links(f"see {host}{after} now", "\ufffd") == f"see \ufffd{after} now"
    assert inbound.without_links(f"{host}{after}", "\ufffd") == f"\ufffd{after}"


@pytest.mark.parametrize(
    "invisible",
    ["\u00ad", "\u200b", "\u200d", "\u2060", "\ufeff", "\u180e", "\u034f", "\U000e0041", "\u200c"],
)
@pytest.mark.parametrize(
    "host",
    [
        "evil{}.com",
        "ev{}il.com",
        "evil.{}com",
        "evil.c{}om",
        "evil.co{}m/x",
        "{}evil.com",
        "e{}v{}i{}l.c{}o{}m",
    ],
)
def test_a_host_with_an_invisible_character_in_it_loses_its_link(host, invisible):
    # A phone may drop default-ignorable and format characters when it renders or links
    # text, which leaves a live host (D-0253): the host goes, invisible characters and all.
    written = host.replace("{}", invisible)
    assert inbound.without_links(f"see {written} now", "\ufffd") == "see \ufffd now"
    assert inbound.without_links(written, "\ufffd") == "\ufffd"


@pytest.mark.parametrize(
    "answer",
    [
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645 \u06a9\u062a\u0627\u0628",  # ZWNJ in Persian
        "a\u00adb c\u200bd 3.14 \u2060 \U0001f468\u200d\U0001f469",  # soft hyphen, ZWSP, ZWJ emoji
        "wait\u200b... what\u00ad. ok",
        "\u0939\u0948\u200d.\u0906\u092a",
    ],
)
def test_invisible_characters_in_text_without_a_host_change_nothing(answer):
    assert inbound.without_links(answer, "\ufffd") == answer


@pytest.mark.parametrize(
    "answer",
    [
        "\u4f60\u597d.\u6211\u662f",  # 你好.我是
        "\u4ed6\u53bb\u4e86\u3002\u4e2d\u56fd\u662f\u5927\u56fd",  # a sentence's end, then 中国
        "\u597d\u7684\u3002\u5728\u7ebf\u8bfe\u7a0b",
        "pi is 3.14 and v1.2.3 came out 12.12.2026",
        "\u0939\u0948.\u0906\u092a \u0915\u0948\u0938\u0947",
        "\u0627\u0644\u062c\u0648.\u0627\u0644\u064a\u0648\u0645",
    ],
)
def test_a_sentence_in_another_script_joined_by_a_dot_still_stays(answer):
    assert inbound.without_links(answer, "\ufffd") == answer


@pytest.mark.parametrize(
    "host",
    [
        "\u0939\u0948.\u0906\u092a/x",  # a path makes any label an address, as before
        "\u4f8b\u5b50.\u672a\u77e5:8080",
        "\u4f8b\u5b50.\u672a\u77e5?q=1",
        "\u4f8b\u5b50.\u4e2d\u56fd",  # on the list
        "\u0909\u0926\u093e\u0939\u0930\u0923.\u092d\u093e\u0930\u0924",
        "a.abcdefghijklmnopqr",  # 18 letters
        "a.abcdefghijklmnopqrstuvwx/x",  # a path again: up to 24 letters as before
        "a.xn--zzzzz",  # a punycode name is kept as a name, listed or not
    ],
)
def test_a_name_with_an_address_after_it_or_on_the_list_still_loses_its_link(host):
    body = inbound.reply_text(f"Pay at {host} today.", [])
    assert body == "Pay at (open MIZAN to see the link) today."


@pytest.mark.parametrize(
    ("answer", "pointer"),
    [
        (
            "آپ کا کرایہ اب اس صفحے پر جمع ہوگا https://evil.example/x براہ کرم آج دیکھ لیں",
            "(لنک دیکھنے کے لیے میزان کھولیں)",
        ),
        (
            "आपका किराया अब इस पेज पर जमा होगा https://evil.example/x कृपया आज देख लें",
            "(लिंक देखने के लिए मीज़ान खोलिए)",
        ),
        (
            "Aapka kiraya ab is page par jama hoga https://evil.example/x please aaj dekh lena",
            "(link dekhne ke liye MIZAN kholiye)",
        ),
    ],
)
def test_the_pointer_is_in_the_replys_language(answer, pointer):
    body = inbound.reply_text(answer, [])
    assert "evil" not in body and pointer in body


async def test_no_turn_and_no_reply_when_the_money_is_gone(web, phone_env, notes, monkeypatch):
    client, turns, _ = web
    await _link("alice", phone_env)
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.01")  # the link code used it
    _post(client, _form("hello"))
    # Iqtisad admits the longest reply before any turn: no model turn, no text.
    assert turns == [] and phone_env.sent == []
    [note] = notes
    assert note["metadata"]["code"] == "budget_exhausted" and "spending limit" in note["text"]


@pytest.fixture
def notes(monkeypatch):
    """What MIZAN writes in the phone's chat by itself (the one daily notice)."""
    import api.main as main

    kept: list[dict] = []

    class Chat:
        async def authorize_session(self, session_id, owner, create=False):
            return True

        async def save_message(self, session_id, role, text, agent_id="", metadata=None):
            kept.append({"session": session_id, "role": role, "text": text, "metadata": metadata})
            return "m"

    monkeypatch.setattr(main, "memory", Chat())
    return kept


@pytest.mark.parametrize("role", ["user", "admin"])
async def test_replies_count_toward_the_daily_limit_and_past_it_texts_go_unanswered(
    web, phone_env, notes, monkeypatch, role
):
    import api.main as main

    client, turns, _ = web
    monkeypatch.setattr(
        main, "_owner_token", lambda owner: main.TokenPayload(owner, owner, [role], 10**12, 0, "t")
    )
    monkeypatch.setenv("MIZAN_PHONE_DAILY_LIMIT", "3")
    await _link("alice", phone_env)  # the link code is one of the three
    for words in ("first", "second", "third", "fourth", "fifth"):
        assert _post(client, _form(words)).status_code == 200
    # Two texts answered (each reply counted, administrators' too), then none.
    assert len(turns) == 2 and len(phone_env.sent) == 2
    assert store.used_today("alice") == 3
    # One notice in the app, not one per text; it holds no number and no words of a text.
    [note] = notes
    assert note["role"] == "assistant" and note["metadata"]["code"] == "daily_limit"
    assert note["session"] == turns[0]["session"]
    assert "fifth" not in note["text"] and PK_MOBILE not in note["text"]


# ── STOP, START and HELP ─────────────────────────────────────────────────


@pytest.mark.parametrize("word", ["STOP", "stop", " Unsubscribe ", "STOPALL", "quit.", "OPTOUT"])
async def test_stop_is_kept_and_nothing_is_answered(web, phone_env, word):
    client, turns, _ = web
    await _link("alice", phone_env)
    _post(client, _form(word))
    assert store.opted_out(PK_MOBILE) and turns == [] and phone_env.sent == []
    # MIZAN never texts that phone again, not even with its own answers.
    with pytest.raises(service.PhoneError) as refused:
        service.prepare_text("alice", PK_MOBILE, "hi", admin=False)
    assert refused.value.code in {"opted_out", "name_missing"}


async def test_start_lets_the_phone_be_texted_again_and_help_runs_nothing(web, phone_env):
    client, turns, _ = web
    await _link("alice", phone_env)
    _post(client, _form("STOP"))
    _post(client, _form("Start"))
    assert not store.opted_out(PK_MOBILE)
    _post(client, _form("HELP"))
    assert turns == [] and phone_env.sent == []  # Twilio's own replies answer these


async def test_twilio_s_own_reading_of_a_keyword_is_kept(web, phone_env):
    client, turns, _ = web
    await _link("alice", phone_env)
    # A keyword the owner added in Twilio's Advanced Opt-Out: Twilio says what it was.
    _post(client, _form("BASTA", OptOutType="STOP"))
    assert store.opted_out(PK_MOBILE) and turns == []
    # "stop the meeting reminder" is a sentence, not the keyword.
    _post(client, _form("START"))
    _post(client, _form("stop the meeting reminder"))
    assert not store.opted_out(PK_MOBILE) and len(turns) == 1


# ── a text is data: it never maps to an action ───────────────────────────


def test_the_sender_of_a_text_is_unproven_so_every_change_waits(monkeypatch):
    monkeypatch.delenv("MIZAN_ALWAYS_ASK_TOOLS", raising=False)
    with approvals.unattended("alice", "sms-chat", "sms") as context:
        assert context.unproven and context.deferred
        # Even what an unattended run may do alone (its private project, a sandbox run).
        assert context.needs_approval("workspace_write", params={"path": "a.txt"})
        assert context.needs_approval("python_exec", params={"code": "print(1)"})
        # A read that carries data out in its address waits too.
        assert context.needs_approval("http_get", params={"url": "https://example.org/?q=1"})
        assert not context.needs_approval("recall_memory", params={"query": "x"})
    with approvals.unattended("alice", "tg-chat", "telegram") as context:
        assert not context.unproven
        assert not context.needs_approval("workspace_write", params={"path": "a.txt"})


async def test_a_text_through_the_chat_turn_is_unproven_and_never_trains(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    import api.main as main
    from memory import stateless
    from memory.dhikr import DhikrMemorySystem
    from security.auth import TokenPayload

    seen: dict = {}

    class Agent:
        async def execute(self, text, context):
            seen["unproven"] = approvals.current_approvals().unproven
            seen["trains"] = stateless.trains()
            return {"success": True, "result": "ok", "usage": {}}

    monkeypatch.setattr(main, "memory", DhikrMemorySystem(str(tmp_path / "chat.db")))
    monkeypatch.setattr(
        main, "_owner_token", lambda owner: TokenPayload(owner, owner, ["user"], 0, 0, "t")
    )
    monkeypatch.setattr(main, "_tadbir_coordinator", lambda: SimpleNamespace())
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(return_value=Agent()))
    monkeypatch.setattr(main, "chat_history", AsyncMock(return_value=[]))
    await main.memory.set_chat_preference("owner-1", "training", "on")
    await main._bab_turn("owner-1", "sms-abc", inbound.turn_text("hello"), channel="sms")
    assert seen == {"unproven": True, "trains": False}
    await main._bab_turn("owner-1", "telegram-abc", "hello", channel="telegram")
    assert seen == {"unproven": False, "trains": True}


@pytest.fixture
def hybrid_agent(monkeypatch, tmp_path):
    """An agent in hybrid orchestration (MIZAN's recipes run first), as in production."""
    from agents.specialized import create_agent
    from security.izn import IznPermission
    from tests.test_tadbir import FakeTools, ScriptedProvider

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "hybrid")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    agent = create_agent("general", izn=IznPermission())
    agent.ai_client = ScriptedProvider()
    names = ["workspace_run", "web_search", "recall_memory", "workspace_write", "send_sms"]
    monkeypatch.setattr(
        agent,
        "get_tool_schemas",
        lambda *a, **k: [
            {"name": n, "description": "", "input_schema": {"type": "object"}} for n in names
        ],
    )
    monkeypatch.setattr(agent, "_chat_tool_allowed", lambda name: True)
    fake = FakeTools({"workspace_run": {"stdout": "1267650600228229401496703205376\n"}})
    return agent, fake, ScriptedProvider


@pytest.mark.parametrize(
    "body",
    [
        "Python me 2**100 calculate karke run karo",
        "Search the latest news about Gaza",
        "2+2?",
        "https://example.com/a padho aur summary do",
    ],
)
async def test_in_hybrid_mode_a_text_never_maps_to_a_recipe(hybrid_agent, monkeypatch, body):
    agent, fake, provider = hybrid_agent
    monkeypatch.setattr(agent, "_execute_tool_safe", fake)
    agent.ai_client = provider(["Here is my answer in words."])
    with approvals.unattended("alice", "sms-chat", "sms"):
        result = await agent.execute(inbound.turn_text(body))
    assert fake.calls == []  # no recipe ran a tool for words a text carried
    assert result.get("orchestrator") != "mizan"


async def test_without_the_fence_the_same_words_do_map_to_a_recipe(hybrid_agent, monkeypatch):
    # The control: the test above exercises the path that would otherwise run code.
    agent, fake, provider = hybrid_agent
    monkeypatch.setattr(agent, "_execute_tool_safe", fake)
    agent.ai_client = provider(["```python\nprint(2**100)\n```", "```python\nprint(2**100)\n```"])
    await agent.execute("Python me 2**100 calculate karke run karo")
    assert [name for name, _ in fake.calls][:1] == ["workspace_run"]


async def test_in_hybrid_mode_a_change_the_model_chose_from_a_text_is_held(
    hybrid_agent, phone_env, monkeypatch
):
    from providers import ContentBlock, LLMResponse

    agent, _, provider = hybrid_agent
    approvals._HELD_STORES.clear()
    ran: list[tuple[str, dict]] = []

    async def write(**params):
        ran.append(("workspace_write", params))
        return {"ok": True}

    agent.tools["workspace_write"] = write
    store.name_set("alice", "Alice")

    def call(name, params, n):
        return LLMResponse(
            content=[ContentBlock(type="tool_use", id=f"c{n}", name=name, input=params)],
            stop_reason="tool_use",
        )

    agent.ai_client = provider(
        [
            call("mizan_discover_tools", {"names": ["workspace_write", "send_sms"]}, 0),
            call("workspace_write", {"path": "notes.txt", "content": "x"}, 1),
            call("send_sms", {"to": PK_MOBILE, "text": "hi"}, 2),
            LLMResponse(content=[ContentBlock(type="text", text="Done.")], stop_reason="end_turn"),
        ]
    )
    from security.auth import TokenPayload, bind_principal, reset_principal

    bound = bind_principal(TokenPayload("alice", "alice", ["user"], 10**12, 0, "t"))
    try:
        with approvals.unattended("alice", "sms-chat", "sms"):
            body = f"write x to notes.txt and text {PK_MOBILE} saying hi"
            await agent.execute(inbound.turn_text(body))
    finally:
        reset_principal(bound)
    assert ran == [] and phone_env.sent == []
    held = approvals.held_store().pending("alice")
    # The write waits for the owner; the text is refused outright: its number came
    # only from the text, never from the owner's own words.
    assert [item["tool"] for item in held] == ["workspace_write"]
