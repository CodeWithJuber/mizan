"""Phone: ``place_call``, a scripted call for the person, always asked first.

MIZAN writes what the call says and asks; the person sees the number, every word,
the questions, the longest length and its most cost, and allows it (in every mode,
Full auto too; held when no one is watching). The call's first words say an AI
assistant is calling on behalf of the person; nothing is recorded, the callee's
spoken answers are kept as text for the person alone and erased with the chat.
Calls ring only from 08:00 to 21:00 where the phone is, never an emergency,
premium-rate or shared-cost number, never with the Quran or a hadith spoken;
the money for the longest call is admitted before dialing and the call is
charged once, by the minutes Twilio reports."""

from __future__ import annotations

import logging
import secrets
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import pytest

from phone import calls, service, store, twilio
from security import approvals, sakk
from security.approvals import ApprovalContext, bind_approvals, params_digest, tool_category
from security.auth import TokenPayload, bind_principal, reset_principal
from tadbir import tabayyun
from tests import phone_fixtures
from tests.phone_fixtures import PK_MOBILE, spend

phone_env = phone_fixtures.phone_env
BASE = "https://mizan.example.org"
# 15:00 in Karachi; 23:30 there is DAY + 8.5 hours.
DAY = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
NIGHT = datetime(2026, 12, 11, 18, 30, tzinfo=UTC)

CALL = {
    "to": "+92 300 1234567",
    "script": "I am calling to move Alice's dental appointment from Thursday.",
    "questions": ["Is Friday at 4 in the afternoon free?", "Should she bring anything?"],
}
SAID = "call the clinic on +92 300 1234567 and move my appointment from Thursday to Friday 4pm"


@pytest.fixture(autouse=True)
def daytime(monkeypatch):
    monkeypatch.setattr(calls, "now", lambda: DAY)


@pytest.fixture
def as_alice(phone_env):
    bound = bind_principal(TokenPayload("alice", "alice", ["user"], 10**12, 0, "fixture"))
    store.name_set("alice", "Alice Khan")
    yield "alice"
    reset_principal(bound)


@pytest.fixture
def agent(phone_env, monkeypatch):
    from agents.specialized import create_agent
    from security.izn import IznPermission
    from skills.registry import SkillRegistry

    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    registry = SkillRegistry()
    registry.discover_builtin()
    return create_agent("general", skill_registry=registry, izn=IznPermission())


@pytest.fixture
def decisions(monkeypatch):
    asked: list[dict] = []
    answers: list[tuple[str, str]] = []

    async def decide(approvals, tool, params, **kwargs):
        asked.append({"tool": tool, "params": params, **kwargs})
        return answers.pop(0) if answers else ("allow", "")

    monkeypatch.setattr("agents.base.request_decision", decide)
    return asked, answers


def _token() -> str:
    import os

    return os.environ["TWILIO_AUTH_TOKEN"]


async def _placed(owner: str = "alice", chat: str = "chat-1", **changes) -> dict:
    found = await calls.place(
        owner,
        chat_id=chat,
        to=changes.get("to", CALL["to"]),
        script=changes.get("script", CALL["script"]),
        questions=changes.get("questions", CALL["questions"]),
        language=changes.get("language", ""),
        admin=False,
    )
    return dict(found)


def _ref(fake) -> str:
    url = fake.sent[-1]["Url"]
    assert url.startswith(BASE + calls.VOICE_PATH + "/")
    return str(url.rsplit("/", 1)[1])


def _voice(client, path: str, form: dict[str, str], *, signature: str | None = ""):
    import os

    form = {"AccountSid": os.environ["TWILIO_ACCOUNT_SID"], **form}
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if signature == "":
        signature = twilio.signature(_token(), BASE + path, form)
    if signature is not None:
        headers["X-Twilio-Signature"] = signature
    return client.post(path, content=urlencode(form), headers=headers)


def _said(document: str) -> list[ET.Element]:
    root = ET.fromstring(document)  # noqa: S314 - MIZAN's own TwiML, built by ElementTree
    assert root.tag == "Response"
    return list(root)


# ── asked first, with everything on the card ─────────────────────────────


def test_place_call_asks_in_every_mode_even_full_auto(monkeypatch):
    monkeypatch.delenv("MIZAN_ALWAYS_ASK_TOOLS", raising=False)
    for mode in ("auto", "auto_edits", "ask"):
        context = ApprovalContext("alice", "chat", mode=mode, always={"place_call"})
        assert context.needs_approval("place_call"), mode
    assert tool_category("place_call") != "read"


def test_place_call_is_discovered_never_pinned(agent):
    from agents.tool_catalog import DISCOVER_TOOL, ToolCatalog

    schemas = agent.get_tool_schemas()
    assert "place_call" in {item["name"] for item in schemas}
    assert {item["name"] for item in ToolCatalog(schemas, "2+2?").schemas()} == {DISCOVER_TOOL}


async def test_with_no_one_to_ask_no_call_is_placed(agent, as_alice, phone_env):
    with tabayyun.bind(SAID):
        result = await agent._execute_tool_checked("place_call", dict(CALL))
    assert "no one is here to approve" in result["error"]
    assert phone_env.sent == [] and spend("alice") == []


async def test_an_unattended_run_holds_the_call_for_its_owner(agent, as_alice, phone_env):
    with (
        tabayyun.bind(SAID),
        bind_approvals(ApprovalContext("alice", "watcher", mode="auto", deferred=True)),
    ):
        result = await agent._execute_tool_checked("place_call", dict(CALL))
    assert result.get("held_for_approval"), result
    assert phone_env.sent == [] and spend("alice") == []


async def test_full_auto_asks_and_the_card_shows_every_word_and_the_most_it_costs(
    agent, as_alice, phone_env, decisions
):
    asked, answers = decisions
    answers.extend([("deny", "not now"), ("allow", "")])
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat-1", mode="auto")):
        denied = await agent._execute_tool_safe("place_call", dict(CALL))
        assert denied["declined"] and phone_env.sent == []
    # The person's next message: in the same run a refused call is not asked again.
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat-1", mode="auto")):
        placed = await agent._execute_tool_safe("place_call", dict(CALL))
    assert len(asked) == 2
    card = asked[-1]["reason"]
    for words in ("+92 300 1234567", "AI assistant", "Alice Khan", CALL["script"]):
        assert words in card, words
    assert all(question in card for question in CALL["questions"])
    assert "5 minutes" in card and "$0.1000" in card and "not recorded" in card
    preview = asked[-1]["preview"]
    assert preview["kind"] == "phone_call" and preview["questions"] == CALL["questions"]
    assert preview["max_cost_usd"] == pytest.approx(0.10) and preview["max_minutes"] == 5
    assert preview["disclosure"].startswith("Hello. This is an AI assistant")
    # Twilio is asked once, to ring for at most the admitted length.
    assert len(phone_env.sent) == 1
    sent = phone_env.sent[0]
    assert sent["path"].endswith("/Calls.json") and sent["To"] == PK_MOBILE
    assert sent["From"] == "+14155550100" and sent["TimeLimit"] == "300"
    ref = _ref(phone_env)
    assert sent["StatusCallback"] == f"{BASE}{calls.VOICE_PATH}/{ref}/status"
    assert "Record" not in sent and "record" not in repr(sent).lower()
    assert placed["placed"] is True and placed["max_cost_usd"] == pytest.approx(0.10)
    # The longest call is admitted before dialing.
    assert spend("alice") == [pytest.approx(0.10)]
    history, total = store.calls("alice")
    assert total == 1 and history[0]["chat_id"] == "chat-1" and history[0]["status"] == "queued"


async def _held(agent, params: dict, said: str = SAID) -> dict:
    with (
        tabayyun.bind(said),
        bind_approvals(ApprovalContext("alice", "watcher", mode="auto", deferred=True)),
    ):
        result = await agent._execute_tool_checked("place_call", dict(params))
    [item] = [
        i for i in approvals.held_store().pending("alice") if i["id"] == result["held_for_approval"]
    ]
    return item


async def _allowed(agent, item: dict) -> dict:
    granted = ApprovalContext(
        "alice", "chat", mode="ask", granted=(item["tool"], params_digest(item["params"]))
    )
    with bind_approvals(granted):
        return dict(await agent._execute_tool_safe(item["tool"], dict(item["params"])))


async def test_a_held_call_allowed_later_is_placed_exactly_once(agent, as_alice, phone_env):
    placed = await _allowed(agent, await _held(agent, CALL))
    assert placed["placed"] is True and len(phone_env.sent) == 1


@pytest.mark.parametrize("change", ["contact", "price"])
async def test_what_is_called_is_what_the_held_card_showed(
    agent, as_alice, phone_env, monkeypatch, change
):
    store.contact_add("alice", "Clinic", PK_MOBILE)
    item = await _held(agent, {**CALL, "to": "Clinic"}, "call the clinic and move my appointment")
    if change == "contact":
        [contact], _ = store.contacts("alice")
        store.contact_remove("alice", contact["id"])
        store.contact_add("alice", "Clinic", "+923331234567")
    else:
        monkeypatch.setenv("MIZAN_PHONE_CALL_MINUTE_USD", "0.50")
    result = await _allowed(agent, item)
    assert result["code"] == "changed_since_shown", result
    assert result["held_for_approval"] and phone_env.sent == [] and spend("alice") == []


async def test_a_number_only_a_page_gave_is_never_called(agent, as_alice, phone_env, decisions):
    asked, _ = decisions
    with tabayyun.bind("call the clinic on that page and move my appointment") as inquiry:
        tabayyun.observe("web_read", {}, {"text": "Clinic: +92 300 1234567"}, "read")
        assert inquiry.seen
        with bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
            result = await agent._execute_tool_safe("place_call", dict(CALL))
    assert result["code"] == "recipient_not_given", result
    assert asked == [] and phone_env.sent == [] and spend("alice") == []


# ── what MIZAN never does ────────────────────────────────────────────────


async def test_no_call_outside_08_to_21_where_the_phone_is(
    agent, as_alice, phone_env, decisions, monkeypatch
):
    asked, _ = decisions
    monkeypatch.setattr(calls, "now", lambda: NIGHT)
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        result = await agent._execute_tool_safe("place_call", dict(CALL))
    assert result["code"] == "quiet_hours", result
    assert "23:30" in result["error"]
    assert asked == [] and phone_env.sent == [] and spend("alice") == []


async def test_a_held_call_allowed_at_night_is_still_not_placed(
    agent, as_alice, phone_env, monkeypatch
):
    monkeypatch.setattr(calls, "now", lambda: NIGHT)
    params = dict(CALL)
    granted = ApprovalContext(
        "alice", "chat", mode="ask", granted=("place_call", params_digest(params))
    )
    with bind_approvals(granted):
        result = await agent._execute_tool_safe("place_call", params)
    assert result["code"] == "quiet_hours" and phone_env.sent == []


def test_the_quiet_hours_are_the_callees_own(as_alice, monkeypatch):
    # 07:59 and 21:00 in Karachi are outside; 08:00 and 20:59 inside.
    for hour, minute, open_ in ((2, 59, False), (3, 0, True), (15, 59, True), (16, 0, False)):
        monkeypatch.setattr(calls, "now", lambda h=hour, m=minute: DAY.replace(hour=h, minute=m))
        if open_:
            assert calls.prepare("alice", CALL["to"], CALL["script"], [], "", admin=False)
        else:
            with pytest.raises(service.PhoneError) as refused:
                calls.prepare("alice", CALL["to"], CALL["script"], [], "", admin=False)
            assert refused.value.code == "quiet_hours"


@pytest.mark.parametrize(
    ("to", "code"),
    [("+1 900 555 0123", "premium_rate"), ("112", "emergency"), ("+1 415 555 0100", "own_number")],
)
async def test_numbers_mizan_never_calls(agent, as_alice, phone_env, decisions, to, code):
    asked, _ = decisions
    with (
        tabayyun.bind(f"call {to} and say hello"),
        bind_approvals(ApprovalContext("alice", "chat", mode="auto")),
    ):
        result = await agent._execute_tool_safe("place_call", {**CALL, "to": to})
    assert result["code"] == code, result
    assert asked == [] and phone_env.sent == []


@pytest.mark.parametrize(
    "change",
    [
        {"script": "Please listen: بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ"},
        {"script": "Alice asked me to read you Quran 24:35 before we start."},
        {"questions": ["Do you know the hadith in Bukhari 5031?"]},
    ],
)
def test_the_quran_and_hadith_are_never_spoken_in_a_call(as_alice, change):
    with pytest.raises(service.PhoneError) as refused:
        calls.prepare(
            "alice",
            CALL["to"],
            change.get("script", CALL["script"]),
            change.get("questions", CALL["questions"]),
            "",
            admin=False,
        )
    assert refused.value.code == "scripture"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"script": "   "}, "empty_script"),
        ({"script": "x" * (calls.MAX_SCRIPT + 1)}, "script_too_long"),
        ({"questions": ["one?", "two?", "three?", "four?"]}, "too_many_questions"),
        ({"questions": ["x" * (calls.MAX_QUESTION + 1)]}, "question_too_long"),
        ({"language": "xx-YY"}, "unsupported_language"),
    ],
)
def test_what_a_call_may_say(as_alice, change, code):
    with pytest.raises(service.PhoneError) as refused:
        calls.prepare(
            "alice",
            CALL["to"],
            change.get("script", CALL["script"]),
            change.get("questions", CALL["questions"]),
            change.get("language", ""),
            admin=False,
        )
    assert refused.value.code == code


async def test_no_call_when_the_money_for_its_longest_length_is_gone(
    agent, as_alice, phone_env, decisions, monkeypatch
):
    asked, _ = decisions
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.05")  # 5 minutes cost $0.10
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        result = await agent._execute_tool_safe("place_call", dict(CALL))
    assert result["code"] == "budget_exhausted"
    assert asked == [] and phone_env.sent == [] and spend("alice") == []


async def test_calls_count_against_the_daily_limit(as_alice, phone_env, monkeypatch):
    monkeypatch.setenv("MIZAN_PHONE_DAILY_LIMIT", "1")
    await _placed()
    with pytest.raises(service.PhoneError) as refused:
        await _placed()
    assert refused.value.code == "daily_limit" and len(phone_env.sent) == 1


async def test_a_phone_that_replied_stop_is_never_called(as_alice, phone_env):
    store.opt_out(PK_MOBILE)
    with pytest.raises(service.PhoneError) as refused:
        await _placed()
    assert refused.value.code == "opted_out" and phone_env.sent == []


async def test_calls_need_their_own_settings(as_alice, phone_env, monkeypatch):
    monkeypatch.delenv("MIZAN_PHONE_CALL_MINUTE_USD")
    with pytest.raises(service.PhoneError) as refused:
        await _placed()
    assert refused.value.code == "calls_off" and refused.value.status == 503


async def test_a_call_twilio_refused_is_not_paid_for(as_alice, phone_env):
    phone_env.status, phone_env.body = 400, {"code": 21211, "message": "invalid"}
    with pytest.raises(service.PhoneError) as refused:
        await _placed()
    assert refused.value.code == "invalid_number"
    assert spend("alice") == [pytest.approx(0.0)]
    history, _ = store.calls("alice")
    assert history[0]["status"] == "failed" and history[0]["cost_usd"] == 0.0


# ── the call itself ──────────────────────────────────────────────────────


@pytest.fixture
def web(phone_env):
    from fastapi.testclient import TestClient

    import api.main as main

    return TestClient(main.app)


async def test_the_first_words_say_an_ai_assistant_is_calling_for_the_person(
    web, as_alice, phone_env
):
    await _placed()
    ref = _ref(phone_env)
    answer = _voice(
        web, f"{calls.VOICE_PATH}/{ref}", {"CallSid": "CA1", "CallStatus": "in-progress"}
    )
    assert answer.status_code == 200 and "xml" in answer.headers["content-type"]
    said = _said(answer.text)
    assert said[0].tag == "Say"
    first = said[0].text or ""
    assert first.startswith("Hello. This is an AI assistant") and "Alice Khan" in first
    assert "not recorded" in first
    assert said[1].tag == "Say" and said[1].text == CALL["script"]
    gather = said[2]
    assert gather.tag == "Gather" and gather.get("input") == "speech"
    assert gather.get("actionOnEmptyResult") == "true" and gather.get("method") == "POST"
    assert gather.get("action") == f"{BASE}{calls.VOICE_PATH}/{ref}/answer/0"
    assert [item.text for item in gather] == [CALL["questions"][0]]
    # No recording of any kind: no <Record>, no record attribute.
    assert "Record" not in answer.text and "record=" not in answer.text.lower()
    assert _token() not in answer.text


async def test_the_answers_are_kept_as_words_and_the_call_ends_politely(web, as_alice, phone_env):
    placed = await _placed()
    ref = _ref(phone_env)
    base = f"{calls.VOICE_PATH}/{ref}/answer"
    first = _voice(
        web, f"{base}/0", {"SpeechResult": "Yes, Friday at 4 is free.", "Confidence": "0.91"}
    )
    gather = _said(first.text)[0]
    assert gather.tag == "Gather" and gather.get("action", "").endswith("/answer/1")
    # Twilio retried the same answer: kept once.
    _voice(web, f"{base}/0", {"SpeechResult": "Yes, Friday at 4 is free.", "Confidence": "0.91"})
    last = _voice(web, f"{base}/1", {})  # no speech: the call moves on
    said = _said(last.text)
    assert [item.tag for item in said] == ["Say", "Hangup"]
    assert "Alice Khan" in (said[0].text or "")
    found = store.call("alice", placed["call_id"])
    assert found is not None
    assert [(item["step"], item["answer"]) for item in found["answers"]] == [
        (0, "Yes, Friday at 4 is free.")
    ]
    assert found["answers"][0]["question"] == CALL["questions"][0]


async def test_a_call_without_questions_says_its_words_and_hangs_up(web, as_alice, phone_env):
    await _placed(questions=[])
    said = _said(_voice(web, f"{calls.VOICE_PATH}/{_ref(phone_env)}", {}).text)
    assert [item.tag for item in said] == ["Say", "Say", "Say", "Hangup"]


async def test_voice_webhooks_need_twilios_signature(web, as_alice, phone_env, caplog):
    import base64

    caplog.set_level(logging.DEBUG)
    await _placed()
    path = f"{calls.VOICE_PATH}/{_ref(phone_env)}"
    assert _voice(web, path, {}, signature=None).status_code == 403
    assert _voice(web, path, {}, signature=base64.b64encode(b"nope").decode()).status_code == 403
    assert (
        _voice(web, path + "/status", {"CallStatus": "completed"}, signature=None).status_code
        == 403
    )
    assert _voice(web, path + "/answer/0", {"SpeechResult": "x"}, signature=None).status_code == 403
    # Signed, but for a call MIZAN does not know (or one Mahw erased): hang up.
    unknown = _voice(web, f"{calls.VOICE_PATH}/{secrets.token_urlsafe(18)}", {})
    assert unknown.status_code == 200 and [item.tag for item in _said(unknown.text)] == ["Hangup"]
    assert _token() not in caplog.text and PK_MOBILE not in caplog.text


async def test_with_calls_off_the_voice_addresses_do_not_exist(
    web, as_alice, phone_env, monkeypatch
):
    await _placed()
    path = f"{calls.VOICE_PATH}/{_ref(phone_env)}"
    monkeypatch.setenv("MIZAN_PHONE", "off")
    assert _voice(web, path, {}).status_code == 404


# ── money ────────────────────────────────────────────────────────────────


async def test_the_call_is_charged_once_by_the_minutes_it_lasted(web, as_alice, phone_env):
    placed = await _placed()
    path = f"{calls.VOICE_PATH}/{_ref(phone_env)}/status"
    ended = {"CallSid": "CA1", "CallStatus": "completed", "CallDuration": "61"}
    assert _voice(web, path, ended).status_code == 204
    assert _voice(web, path, ended).status_code == 204  # Twilio retried: charged once
    assert spend("alice") == [pytest.approx(0.04)]  # 2 started minutes at $0.02
    found = store.call("alice", placed["call_id"])
    assert found is not None
    assert found["status"] == "completed" and found["duration_s"] == 61
    assert found["cost_usd"] == pytest.approx(0.04) and found["ended"]
    receipts = sakk.store().receipts("alice", kind="phone")
    assert sorted(item["action"] for item in receipts) == ["call", "call_ended"]
    assert "923001234567" not in repr(receipts) and "dental" not in repr(receipts)


async def test_an_unanswered_call_costs_nothing(web, as_alice, phone_env):
    await _placed()
    path = f"{calls.VOICE_PATH}/{_ref(phone_env)}/status"
    _voice(web, path, {"CallStatus": "no-answer", "CallDuration": "0"})
    assert spend("alice") == [pytest.approx(0.0)]


async def test_a_call_is_never_charged_above_what_was_admitted(web, as_alice, phone_env):
    await _placed()
    path = f"{calls.VOICE_PATH}/{_ref(phone_env)}/status"
    _voice(web, path, {"CallStatus": "completed", "CallDuration": "3600"})
    assert spend("alice") == [pytest.approx(0.10)]


async def test_a_call_erased_while_it_rang_is_still_settled_by_its_report(web, as_alice, phone_env):
    await _placed(chat="c-gone")
    ref = _ref(phone_env)
    store.forget_chat("alice", "c-gone")  # Mahw, mid-call
    # Its words are gone: Twilio's next fetch hangs up...
    said = _said(_voice(web, f"{calls.VOICE_PATH}/{ref}/answer/0", {"SpeechResult": "x"}).text)
    assert [item.tag for item in said] == ["Hangup"]
    # ...and its report still settles the money, once, by the minutes it lasted.
    ended = {"CallStatus": "completed", "CallDuration": "61"}
    assert _voice(web, f"{calls.VOICE_PATH}/{ref}/status", ended).status_code == 204
    assert _voice(web, f"{calls.VOICE_PATH}/{ref}/status", ended).status_code == 204
    assert spend("alice") == [pytest.approx(0.04)]
    assert store.owed(ref) is None
    # What stayed for the money held no number and no words.
    with store._shared() as conn:
        assert conn.execute("SELECT COUNT(*) FROM owed").fetchone()[0] == 0


@pytest.mark.parametrize("erased", [False, True])
async def test_a_call_whose_report_never_came_is_settled_after_its_longest_length(
    as_alice, phone_env, monkeypatch, erased
):
    await _placed(chat="c-1")
    ref = _ref(phone_env)
    debt = store.owed(ref)
    assert debt is not None and debt["sid"].startswith("CA")
    assert PK_MOBILE not in repr(debt) and "dental" not in repr(debt)
    if erased:
        store.forget_chat("alice", "c-1")
    phone_env.calls[debt["sid"]] = {"status": "completed", "duration": "61"}
    # While the call may still run, Twilio is not asked.
    assert await calls.sweep() == 0 and phone_env.asked == []
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=1))
    assert await calls.sweep() == 1
    assert phone_env.asked == [debt["sid"]]
    assert spend("alice") == [pytest.approx(0.04)]  # not the $0.10 it was admitted at
    assert await calls.sweep() == 0 and phone_env.asked == [debt["sid"]]  # settled once


@pytest.mark.parametrize("turned_off", ["MIZAN_PUBLIC_URL", "MIZAN_PHONE_NUMBER"])
async def test_a_call_is_still_settled_after_new_calls_are_turned_off(
    as_alice, phone_env, monkeypatch, turned_off
):
    # No new call can be placed (no public address, or no number to call from), and
    # Twilio's report cannot reach MIZAN; the account can still be asked how it went.
    await _placed()
    debt = store.owed(_ref(phone_env))
    assert debt is not None
    phone_env.calls[debt["sid"]] = {"status": "completed", "duration": "61"}
    monkeypatch.delenv(turned_off)
    assert not calls.service.config().calls()
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=1))
    assert await calls.sweep() == 1 and phone_env.asked == [debt["sid"]]
    assert spend("alice") == [pytest.approx(0.04)]


async def test_a_call_whose_sid_twilio_wrote_in_upper_case_is_settled(
    as_alice, phone_env, monkeypatch
):
    # Upper-case hexadecimal is still Twilio's shape: the call is settled, not left
    # charged at its most.
    sid = "CA" + secrets.token_hex(16).upper()
    phone_env.body = {"sid": sid, "status": "queued"}
    await _placed()
    debt = store.owed(_ref(phone_env))
    assert debt is not None and debt["sid"] == sid
    phone_env.calls[sid] = {"status": "completed", "duration": "61"}
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=1))
    assert await calls.sweep() == 1 and phone_env.asked == [sid]
    assert spend("alice") == [pytest.approx(0.04)]


async def test_an_account_sid_in_upper_case_still_texts(phone_env, monkeypatch):
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + secrets.token_hex(16).upper())
    await service.start_link("alice", PK_MOBILE, admin=False)
    [sent] = phone_env.sent
    assert sent["To"] == PK_MOBILE and "is your MIZAN code" in sent["Body"]


@pytest.mark.parametrize("unset", ["MIZAN_PHONE", "MIZAN_PHONE_CALL_MINUTE_USD"])
async def test_with_the_phone_off_a_call_waits_at_its_most_until_it_is_on_again(
    as_alice, phone_env, monkeypatch, unset
):
    # The phone turned off, or no call price to bill at: Twilio is not asked, the call
    # stays charged at its most (docs/phone.md), and is settled once it is back.
    await _placed()
    debt = store.owed(_ref(phone_env))
    assert debt is not None
    phone_env.calls[debt["sid"]] = {"status": "completed", "duration": "61"}
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=1))
    with monkeypatch.context() as off:
        off.delenv(unset)
        assert await calls.sweep() == 0 and phone_env.asked == []
        assert spend("alice") == [pytest.approx(0.10)]
    assert await calls.sweep() == 1 and spend("alice") == [pytest.approx(0.04)]


async def test_a_call_twilio_cannot_report_on_yet_is_asked_again_later(
    as_alice, phone_env, monkeypatch
):
    await _placed()
    debt = store.owed(_ref(phone_env))
    assert debt is not None
    phone_env.calls[debt["sid"]] = {"status": "in-progress", "duration": "0"}
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=1))
    assert await calls.sweep() == 0 and len(phone_env.asked) == 1
    assert await calls.sweep() == 0 and len(phone_env.asked) == 1  # not every minute
    assert spend("alice") == [pytest.approx(0.10)]
    phone_env.calls[debt["sid"]] = {"status": "completed", "duration": "200"}
    monkeypatch.setattr(calls, "now", lambda: DAY + timedelta(hours=2))
    assert await calls.sweep() == 1 and spend("alice") == [pytest.approx(0.08)]


# ── the person's history, theirs alone ───────────────────────────────────


@pytest.fixture
def api(phone_env, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    auth = MizanAuth(secrets.token_hex(32), data_dir=str(tmp_path / "users"))
    people = {
        name: auth.create_user(name, secrets.token_urlsafe(16), roles=["user"])
        for name in ("alice", "bob")
    }
    monkeypatch.setattr(main, "auth", auth)
    headers = {
        name: {"Authorization": "Bearer " + auth.create_token(person)}
        for name, person in people.items()
    }
    return TestClient(main.app), headers, {name: p.id for name, p in people.items()}


async def test_calls_and_their_answers_are_yours_alone(api, phone_env):
    client, headers, ids = api
    owner = ids["alice"]
    store.name_set(owner, "Alice")
    placed = await _placed(owner)
    call_id = placed["call_id"]
    store.answer_add(owner, call_id, 0, CALL["questions"][0], "Yes", 0.9)
    mine = client.get("/api/phone/calls", headers=headers["alice"]).json()
    assert mine["total"] == 1 and mine["items"][0]["id"] == call_id
    assert mine["items"][0]["reserved_usd"] == pytest.approx(0.10)
    assert "answers" not in mine["items"][0]
    one = client.get(f"/api/phone/calls/{call_id}", headers=headers["alice"])
    assert one.status_code == 200 and one.json()["answers"][0]["answer"] == "Yes"
    assert client.get(f"/api/phone/calls/{call_id}", headers=headers["bob"]).status_code == 404
    assert client.get("/api/phone/calls", headers=headers["bob"]).json()["total"] == 0
    assert client.get("/api/phone/calls?limit=500", headers=headers["alice"]).status_code == 422


@pytest.mark.parametrize("left_behind", [False, True])
async def test_mahw_erases_a_call_and_its_answers(phone_env, tmp_path, monkeypatch, left_behind):
    from memory import mahw
    from memory.dhikr import DhikrMemorySystem

    if left_behind:  # answers Mahw failed to erase are found by their words
        monkeypatch.setattr(store, "forget_chat", lambda owner, chat: {"texts": 0, "calls": 0})
    owner = "alice"
    store.name_set(owner, "Alice")
    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    folder = mahw.private_dir(owner)
    folder.mkdir(parents=True, exist_ok=True)
    private = DhikrMemorySystem(str(folder / "memory.db"))
    await chat.authorize_session("c-secret", owner, create=True)
    heard = "Her biopsy results came back and Dr Siddiqui wants her on Friday"
    await chat.save_message("c-secret", "user", f"call {PK_MOBILE} about the appointment")
    placed = await _placed(owner, chat="c-secret")
    store.answer_add(owner, placed["call_id"], 0, CALL["questions"][0], heard, 0.8)
    await chat.save_message("c-secret", "assistant", f"The clinic answered: {heard}")
    await _placed(owner, chat="c-kept")

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path, artifacts_db=chat.db_path, private=private, owner=owner,
        session_id="c-secret",
    )  # fmt: skip

    if left_behind:
        assert receipt["traces_by_store"]["call answers"] > 0
        return
    assert receipt["removed"]["phone calls"] == 1 and receipt["traces"] == 0
    assert store.call(owner, placed["call_id"]) is None
    left, total = store.calls(owner)
    assert total == 1 and left[0]["chat_id"] == "c-kept"


# ── in hybrid orchestration, as in production ────────────────────────────


async def test_in_hybrid_mode_a_call_the_model_chose_is_asked_first(
    phone_env, monkeypatch, tmp_path, decisions
):
    from agents.specialized import create_agent
    from providers import ContentBlock, LLMResponse
    from security.izn import IznPermission
    from tests.test_tadbir import ScriptedProvider

    asked, answers = decisions
    answers.append(("deny", "I'll call myself"))
    monkeypatch.setenv("MIZAN_ORCHESTRATION", "hybrid")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    from skills.registry import SkillRegistry

    registry = SkillRegistry()
    registry.discover_builtin()
    agent = create_agent("general", skill_registry=registry, izn=IznPermission())

    def use(name, params, n):
        return LLMResponse(
            content=[ContentBlock(type="tool_use", id=f"c{n}", name=name, input=params)],
            stop_reason="tool_use",
        )

    agent.ai_client = ScriptedProvider(
        [
            use("mizan_discover_tools", {"names": ["place_call"]}, 0),
            use("place_call", dict(CALL), 1),
            LLMResponse(content=[ContentBlock(type="text", text="Okay.")], stop_reason="end_turn"),
        ]
    )
    store.name_set("alice", "Alice Khan")
    bound = bind_principal(TokenPayload("alice", "alice", ["user"], 10**12, 0, "t"))
    try:
        with bind_approvals(ApprovalContext("alice", "chat-h", mode="auto")):
            await agent.execute(SAID)
    finally:
        reset_principal(bound)
    assert [item["tool"] for item in asked] == ["place_call"]
    assert "AI assistant" in asked[0]["reason"]
    assert phone_env.sent == [] and spend("alice") == []
    assert approvals.ALWAYS_ASK >= {"place_call", "send_sms"}
