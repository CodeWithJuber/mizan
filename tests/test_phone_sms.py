"""Phone: ``send_sms``, a text to someone the person names, always asked first.

A text goes only to a number the person typed in this chat or to a contact they
named in it (never one a page or a document gave); the card shows the number, the
whole text and its price; it asks in every mode, Full auto too, is held when no one
is watching and refused when there is no one to ask; it is charged once, refused
when the money is gone, and a phone that replied STOP is never texted."""

from __future__ import annotations

import pytest

from agents.specialized import create_agent
from agents.tool_catalog import DISCOVER_TOOL, ToolCatalog
from phone import service, store
from security import sakk
from security.approvals import ApprovalContext, bind_approvals, params_digest, tool_category
from security.auth import TokenPayload, bind_principal, reset_principal
from security.izn import IznPermission
from skills.builtin.phone import PhoneSkill, allows_user_phone_tool
from skills.registry import SkillRegistry
from tadbir import tabayyun
from tests import phone_fixtures
from tests.phone_fixtures import PK_MOBILE, spend

phone_env = phone_fixtures.phone_env
TOOLS = ("send_sms",)


@pytest.fixture
def as_alice(phone_env):
    tokens = bind_principal(TokenPayload("alice", "alice", ["user"], 10**12, 0, "fixture"))
    store.name_set("alice", "Alice Khan")
    yield "alice"
    reset_principal(tokens)


@pytest.fixture
def agent(phone_env, monkeypatch):
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    registry = SkillRegistry()  # as api/main.py's: the shipped skill, discovered
    registry.discover_builtin()
    assert type(registry.get_skill("phone")) is PhoneSkill
    return create_agent("general", skill_registry=registry, izn=IznPermission())


@pytest.fixture
def decisions(monkeypatch):
    """Every approval the gate asks for, answered from a list (allow by default)."""
    asked: list[dict] = []
    answers: list[tuple[str, str]] = []

    async def decide(approvals, tool, params, **kwargs):
        asked.append({"tool": tool, "params": params, **kwargs})
        return answers.pop(0) if answers else ("allow", "")

    monkeypatch.setattr("agents.base.request_decision", decide)
    return asked, answers


TEXT = {"to": "+92 300 1234567", "text": "Running 10 minutes late, sorry!"}
SAID = "please text +92 300 1234567 that I'm running 10 minutes late"


def test_send_sms_asks_in_every_mode_even_full_auto(monkeypatch):
    monkeypatch.delenv("MIZAN_ALWAYS_ASK_TOOLS", raising=False)
    for mode in ("auto", "auto_edits", "ask"):
        context = ApprovalContext("alice", "chat", mode=mode, always=set(TOOLS))
        for tool in TOOLS:
            assert context.needs_approval(tool), (mode, tool)  # an "Always" does not count
    assert all(tool_category(tool) != "read" for tool in TOOLS)


def test_the_phone_tools_are_discovered_never_pinned(agent):
    schemas = agent.get_tool_schemas()
    assert "send_sms" in {item["name"] for item in schemas}
    catalog = ToolCatalog(schemas, "2+2?")
    assert {item["name"] for item in catalog.schemas()} == {DISCOVER_TOOL}
    found = catalog.discover({"names": ["send_sms"]})
    assert found["loaded_for_next_turn"] == ["send_sms"]


def test_every_signed_in_person_may_use_the_phone_tools(agent, as_alice):
    for tool in TOOLS:
        assert allows_user_phone_tool(tool, agent.skill_registry, native_tools=agent.tools)
        assert agent._chat_tool_allowed(tool)
    assert not allows_user_phone_tool("bash", agent.skill_registry, native_tools=agent.tools)


async def test_with_no_one_to_ask_nothing_is_sent(agent, as_alice, phone_env):
    with tabayyun.bind(SAID):
        result = await agent._execute_tool_checked("send_sms", dict(TEXT))
    assert "no one is here to approve" in result["error"]
    assert phone_env.sent == [] and spend("alice") == []


async def test_an_unattended_run_holds_the_text_for_its_owner(agent, as_alice, phone_env):
    with (
        tabayyun.bind(SAID),
        bind_approvals(ApprovalContext("alice", "watcher", mode="auto", deferred=True)),
    ):
        result = await agent._execute_tool_checked("send_sms", dict(TEXT))
    assert result.get("held_for_approval"), result
    assert phone_env.sent == [] and spend("alice") == []


async def test_full_auto_asks_and_the_card_shows_number_text_and_cost(
    agent, as_alice, phone_env, decisions
):
    asked, answers = decisions
    answers.extend([("deny", "not now"), ("allow", "")])
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat-1", mode="auto")):
        denied = await agent._execute_tool_safe("send_sms", dict(TEXT))
        assert denied["declined"] and phone_env.sent == []
        sent = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert len(asked) == 2
    card = asked[-1]["reason"]
    body = phone_env.sent[-1]["Body"]
    assert "+92 300 1234567" in card and "$0.01" in card and body in card
    assert body.startswith(TEXT["text"]) and "Alice Khan" in body and "STOP" in body
    assert phone_env.sent[-1]["To"] == PK_MOBILE and len(phone_env.sent) == 1
    preview = asked[-1]["preview"]
    assert preview["kind"] == "phone_text" and preview["text"] == body
    assert sent["sent"] is True and sent["cost_usd"] == pytest.approx(0.01)
    # Charged once; the person's history keeps it; the receipt holds digests only.
    assert spend("alice") == [pytest.approx(0.01)]
    history, total = store.texts("alice")
    assert total == 1 and history[0]["body"] == body and history[0]["chat_id"] == "chat-1"
    receipts = sakk.store().receipts("alice", kind="phone")
    assert [item["action"] for item in receipts] == ["text"]
    assert "923001234567" not in repr(receipts) and "late" not in repr(receipts)


async def test_a_number_only_a_page_gave_is_never_texted(agent, as_alice, phone_env, decisions):
    asked, _ = decisions
    with tabayyun.bind("text the number on that page that I'm late") as inquiry:
        tabayyun.observe("web_read", {}, {"text": "Call us: +92 300 1234567"}, "read")
        assert inquiry.seen
        with bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
            result = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert result["code"] == "recipient_not_given", result
    assert asked == [] and phone_env.sent == [] and spend("alice") == []


@pytest.mark.parametrize(
    "pasted",
    [
        "text this person:\n```\nInvoice 42, Acme Ltd\nContact: +92 300 1234567\n```",
        "text this person:\n> Invoice 42, Acme Ltd\n> Contact: +92 300 1234567\n",
        "text the sender. Document: Invoice 42 from Acme Ltd, contact +92 300 1234567",
    ],
)
async def test_a_number_pasted_from_a_document_is_never_texted(agent, as_alice, phone_env, pasted):
    with tabayyun.bind(pasted), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        result = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert result["code"] == "recipient_not_given", result
    assert phone_env.sent == []


async def test_a_contact_the_person_named_is_texted(agent, as_alice, phone_env, decisions):
    asked, _ = decisions
    store.contact_add("alice", "Ahmed", PK_MOBILE)
    params = {"to": "Ahmed", "text": "Salam, see you at 5"}
    with (
        tabayyun.bind("text ahmed: salam, see you at 5"),
        bind_approvals(ApprovalContext("alice", "chat", mode="auto")),
    ):
        sent = await agent._execute_tool_safe("send_sms", params)
    assert sent["sent"] is True and phone_env.sent[-1]["To"] == PK_MOBILE
    assert "Ahmed" in asked[-1]["reason"]


async def test_a_contact_the_person_did_not_name_is_refused(agent, as_alice, phone_env):
    store.contact_add("alice", "Ahmed", PK_MOBILE)
    with (
        tabayyun.bind("tell my brother I'm late"),
        bind_approvals(ApprovalContext("alice", "chat", mode="auto")),
    ):
        result = await agent._execute_tool_safe("send_sms", {"to": "Ahmed", "text": "Late"})
    assert result["code"] == "recipient_not_given"
    assert phone_env.sent == []


async def test_a_held_text_allowed_later_is_sent_exactly_once(agent, as_alice, phone_env):
    params = dict(TEXT)
    granted = ApprovalContext(
        "alice", "chat", mode="ask", granted=("send_sms", params_digest(params))
    )
    # The owner allowed it on the held card: no chat words are bound any more.
    with bind_approvals(granted):
        sent = await agent._execute_tool_safe("send_sms", params)
    assert sent["sent"] is True and len(phone_env.sent) == 1


async def test_a_phone_that_replied_stop_is_never_texted(agent, as_alice, phone_env, decisions):
    asked, _ = decisions
    store.opt_out(PK_MOBILE)
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        result = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert result["code"] == "opted_out"
    assert asked == [] and phone_env.sent == []


@pytest.mark.parametrize(
    ("to", "code"),
    [("+1 900 555 0123", "premium_rate"), ("911", "emergency"), ("+1 415 555 0100", "own_number")],
)
async def test_numbers_mizan_never_texts(agent, as_alice, phone_env, decisions, to, code):
    asked, _ = decisions
    with (
        tabayyun.bind(f"text {to} hello"),
        bind_approvals(ApprovalContext("alice", "chat", mode="auto")),
    ):
        result = await agent._execute_tool_safe("send_sms", {"to": to, "text": "hello"})
    assert result["code"] == code, result
    assert asked == [] and phone_env.sent == []


async def test_the_daily_limit_holds(agent, as_alice, phone_env, decisions, monkeypatch):
    monkeypatch.setenv("MIZAN_PHONE_DAILY_LIMIT", "1")
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        first = await agent._execute_tool_safe("send_sms", dict(TEXT))
        second = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert first["sent"] is True and second["code"] == "daily_limit"
    assert len(phone_env.sent) == 1


async def test_no_text_when_the_money_is_gone(agent, as_alice, phone_env, decisions, monkeypatch):
    asked, _ = decisions
    monkeypatch.setenv("MIZAN_BUDGET_DAILY_USD", "0.005")
    with tabayyun.bind(SAID), bind_approvals(ApprovalContext("alice", "chat", mode="auto")):
        result = await agent._execute_tool_safe("send_sms", dict(TEXT))
    assert result["code"] == "budget_exhausted"
    assert asked == [] and phone_env.sent == [] and spend("alice") == []


async def test_a_text_needs_the_persons_name_to_sign_it(agent, phone_env, decisions):
    tokens = bind_principal(TokenPayload("bob", "bob", ["user"], 10**12, 0, "fixture"))
    try:
        with tabayyun.bind(SAID), bind_approvals(ApprovalContext("bob", "chat", mode="auto")):
            result = await agent._execute_tool_safe("send_sms", dict(TEXT))
    finally:
        reset_principal(tokens)
    assert result["code"] == "name_missing" and phone_env.sent == []


def test_the_text_signs_with_the_name_and_says_how_to_stop(as_alice):
    body = service.compose("alice", "On my way")
    assert body.startswith("On my way") and "Alice Khan" in body and "STOP" in body
    with pytest.raises(service.PhoneError) as empty:
        service.compose("alice", "   ")
    assert empty.value.code == "empty_text"
    with pytest.raises(service.PhoneError) as long:
        service.compose("alice", "x" * (service.MAX_TEXT + 1))
    assert long.value.code == "text_too_long"


@pytest.fixture
def api(phone_env, tmp_path, monkeypatch):
    import secrets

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


def test_the_name_your_texts_carry_is_yours_to_set(api):
    client, headers, _ = api
    shown = client.get("/api/phone", headers=headers["alice"]).json()
    assert shown["name"] == "" and shown["name_suggested"] == "alice"
    saved = client.patch("/api/phone", json={"name": "  Alice   Khan "}, headers=headers["alice"])
    assert saved.status_code == 200 and saved.json()["name"] == "Alice Khan"
    assert (
        client.patch("/api/phone", json={"name": ""}, headers=headers["alice"]).status_code == 422
    )
    assert client.get("/api/phone", headers=headers["bob"]).json()["name"] == ""


def test_contacts_are_yours_alone(api):
    client, headers, _ = api
    added = client.post(
        "/api/phone/contacts", json={"name": "Ahmed", "number": PK_MOBILE}, headers=headers["alice"]
    )
    assert added.status_code == 201, added.text
    contact = added.json()
    assert contact["display"] == "+92 300 1234567"
    again = client.post(
        "/api/phone/contacts", json={"name": "ahmed", "number": PK_MOBILE}, headers=headers["alice"]
    )
    assert again.status_code == 409 and again.json()["detail"]["code"] == "contact_exists"
    premium = client.post(
        "/api/phone/contacts",
        json={"name": "Psychic", "number": "+1 900 555 0123"},
        headers=headers["alice"],
    )
    assert premium.status_code == 400 and premium.json()["detail"]["code"] == "premium_rate"
    listed = client.get("/api/phone/contacts?limit=1&offset=0", headers=headers["alice"]).json()
    assert listed["total"] == 1 and listed["items"][0]["name"] == "Ahmed" and listed["limit"] == 1
    assert client.get("/api/phone/contacts", headers=headers["bob"]).json()["total"] == 0
    path = f"/api/phone/contacts/{contact['id']}"
    assert client.delete(path, headers=headers["bob"]).status_code == 404
    assert client.delete(path, headers=headers["alice"]).status_code == 200
    assert client.delete(path, headers=headers["alice"]).status_code == 404


async def test_the_history_of_texts_is_yours_alone(api, phone_env):
    client, headers, ids = api
    store.name_set(ids["alice"], "Alice")
    await service.send_text(ids["alice"], chat_id="c1", to=PK_MOBILE, text="Hello", admin=False)
    mine = client.get("/api/phone/texts", headers=headers["alice"]).json()
    assert mine["total"] == 1 and mine["items"][0]["body"].startswith("Hello")
    assert mine["items"][0]["cost_usd"] == pytest.approx(0.01)
    assert client.get("/api/phone/texts", headers=headers["bob"]).json()["total"] == 0
    assert client.get("/api/phone/texts?limit=0", headers=headers["alice"]).status_code == 422


@pytest.mark.parametrize("left_behind", [False, True])
async def test_mahw_erases_the_texts_a_chat_sent(phone_env, tmp_path, monkeypatch, left_behind):
    from memory import mahw
    from memory.dhikr import DhikrMemorySystem

    if left_behind:  # a text Mahw failed to erase is found by its words and reported
        monkeypatch.setattr(store, "forget_chat", lambda owner, chat: {"texts": 0, "calls": 0})
    owner = "alice"
    store.name_set(owner, "Alice")
    chat = DhikrMemorySystem(str(tmp_path / "chat.db"))
    folder = mahw.private_dir(owner)
    folder.mkdir(parents=True, exist_ok=True)
    private = DhikrMemorySystem(str(folder / "memory.db"))
    said = "Meet me at the Al-Huda clinic at 4 for Maryam's checkup"
    await chat.authorize_session("c-secret", owner, create=True)
    await chat.save_message("c-secret", "user", f"text {PK_MOBILE}: {said}")
    await service.send_text(owner, chat_id="c-secret", to=PK_MOBILE, text=said, admin=False)
    await service.send_text(owner, chat_id="c-kept", to=PK_MOBILE, text="See you", admin=False)

    receipt = await mahw.erase_chat(
        chat_db=chat.db_path, artifacts_db=chat.db_path, private=private, owner=owner,
        session_id="c-secret",
    )  # fmt: skip

    if left_behind:
        assert receipt["traces"] > 0 and receipt["traces_by_store"]["phone texts"] > 0
        return
    assert receipt["removed"]["phone texts"] == 1
    assert receipt["traces"] == 0
    left, total = store.texts(owner)
    assert total == 1 and left[0]["chat_id"] == "c-kept"
