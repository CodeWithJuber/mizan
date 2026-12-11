"""Per-chat connector switches: a chat may turn each of its owner's connectors off.

Default: every connector on (what the person connected and trusts). A connector
switched off in a chat is not offered there (the model loop, Tadbir's Amal, tool
discovery) and a call to its tool anyway is refused with ``connector_off``, before
anyone is asked to approve it. Nested runs (sub-agents) keep their chat's switches.
"""

import json
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.server.mcpserver import MCPServer

from agents.specialized import create_agent
from connectors import store, switches
from connectors.manager import ConnectorManager
from security.approvals import ApprovalContext, bind_approvals
from security.auth import TokenPayload, bind_principal, reset_principal

ALICE = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
BOB = TokenPayload("bob", "Bob", ["user"], 9999999999, 0, "bob-token")


def mail_server() -> MCPServer:
    server = MCPServer("mail")

    @server.tool(annotations={"readOnlyHint": True})
    def search_mail(query: str) -> str:
        """Search the mailbox"""
        return f"found {query}"

    return server


def tool(slug: str, name: str, description: str, read_only: bool = True) -> dict:
    return {
        "name": name,
        "exposed": f"mcp__{slug}__{name}",
        "description": description,
        "raw_description": description,
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}},
        "annotations": {"readOnlyHint": read_only},
        "read_only": read_only,
        "destructive": False,
        "idempotent": False,
        "fingerprint": "f" * 16,
    }


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Alice's Mail and Calendar connectors, each with one listed tool."""
    import connectors.manager as manager_module
    import connectors.tools as tools_module

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    manager = ConnectorManager()
    manager.client_factory = lambda connection: Client(mail_server())
    monkeypatch.setattr(manager_module, "manager", manager)
    monkeypatch.setattr(tools_module, "manager", manager)
    mail = store.add_server(
        ALICE.user_id, {"name": "Mail", "transport": "http", "url": "https://mail.example/mcp"}
    )
    calendar = store.add_server(
        ALICE.user_id,
        {"name": "Calendar", "transport": "http", "url": "https://cal.example/mcp"},
    )
    store.update_server(
        ALICE.user_id,
        mail["id"],
        tools=[tool("mail", "search_mail", "Search the mailbox")],
        policies={"search_mail": "allow"},
    )
    store.update_server(
        ALICE.user_id,
        calendar["id"],
        tools=[tool("calendar", "list_events", "List calendar events")],
        policies={"list_events": "allow"},
    )
    yield manager, mail, calendar
    switches.invalidate()


def offered_names(user_id: str) -> set[str]:
    from connectors.tools import user_tool_schemas

    return {schema["name"] for schema in user_tool_schemas(user_id)}


def test_every_connector_is_on_until_switched_off(two):
    _, mail, calendar = two
    assert switches.off(ALICE.user_id, "chat-1") == set()
    with switches.bound(ALICE.user_id, "chat-1"):
        assert offered_names(ALICE.user_id) == {
            "mcp__mail__search_mail",
            "mcp__calendar__list_events",
        }
    switches.set_off(ALICE.user_id, "chat-1", {mail["id"]})
    assert switches.off(ALICE.user_id, "chat-1") == {mail["id"]}
    with switches.bound(ALICE.user_id, "chat-1"):
        assert offered_names(ALICE.user_id) == {"mcp__calendar__list_events"}
    # Another chat of hers, a run bound to no chat, and Bob's chat with the same id: all on.
    with switches.bound(ALICE.user_id, "chat-2"):
        assert "mcp__mail__search_mail" in offered_names(ALICE.user_id)
    assert "mcp__mail__search_mail" in offered_names(ALICE.user_id)
    assert switches.off(BOB.user_id, "chat-1") == set()


def test_the_store_lives_in_the_owners_private_folder_and_holds_no_names(two, tmp_path):
    _, mail, _ = two
    switches.set_off(ALICE.user_id, "chat-1", {mail["id"]})
    files = list((tmp_path / "private").glob("*/chat_connectors.json"))
    assert len(files) == 1
    text = files[0].read_text()
    assert mail["id"] in text and "Mail" not in text and ALICE.user_id not in text


def test_an_unreadable_store_turns_every_connector_off_and_a_save_starts_again(two, tmp_path):
    _, mail, calendar = two
    switches.set_off(ALICE.user_id, "chat-1", set())
    path = next((tmp_path / "private").glob("*/chat_connectors.json"))
    path.write_text("{not json")
    switches.invalidate()
    # Fails closed: what the person switched off is never switched back on by a fault.
    with switches.bound(ALICE.user_id, "chat-1"):
        assert offered_names(ALICE.user_id) == set()
    assert switches.readable(ALICE.user_id) is False
    switches.set_off(ALICE.user_id, "chat-1", {calendar["id"]})
    assert switches.readable(ALICE.user_id) is True
    assert switches.off(ALICE.user_id, "chat-1") == {calendar["id"]}
    assert list(path.parent.glob("chat_connectors.json.bad-*"))


def test_forget_chat_drops_only_that_chat(two):
    _, mail, _ = two
    switches.set_off(ALICE.user_id, "chat-1", {mail["id"]})
    switches.set_off(ALICE.user_id, "chat-2", {mail["id"]})
    assert switches.forget_chat(ALICE.user_id, "chat-1") == 1
    assert switches.off(ALICE.user_id, "chat-1") == set()
    assert switches.off(ALICE.user_id, "chat-2") == {mail["id"]}
    assert switches.forget_chat(ALICE.user_id, "chat-unknown") == 0


def test_a_run_without_a_chat_keeps_the_chat_it_runs_in():
    # A sub-agent's run names no chat: it keeps its parent's switches, never none.
    outer = switches.bind_run("alice", "chat-1")
    try:
        inner = switches.bind_run("alice", None)
        assert inner is None and switches.current() == ("alice", "chat-1")
        nested = switches.bind_run("alice", "chat-9")
        assert switches.current() == ("alice", "chat-9")
        switches.reset(nested)
        assert switches.current() == ("alice", "chat-1")
    finally:
        switches.reset(outer)
    assert switches.current() is None


async def test_a_switched_off_tool_is_hidden_and_refused_before_anyone_is_asked(two):
    manager, mail, _ = two
    switches.set_off(ALICE.user_id, "chat-1", {mail["id"]})
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Switched", wali=MagicMock(), izn=izn)
    agent.ai_client = MagicMock(supports_tools=True)
    principal = bind_principal(ALICE)
    try:
        with switches.bound(ALICE.user_id, "chat-1"):
            names = {schema["name"] for schema in agent.get_tool_schemas()}
            assert "mcp__mail__search_mail" not in names
            assert "mcp__calendar__list_events" in names
            from tadbir import amal

            chosen = {schema["name"] for schema in amal.candidates(agent, lambda name: True)}
            assert "mcp__mail__search_mail" not in chosen
            assert "mcp__calendar__list_events" in chosen
            # Set to ask: a call that reached the approvals would come back declined
            # (no one to answer here), so connector_off proves it was refused first.
            store.update_server(ALICE.user_id, mail["id"], policies={"search_mail": "ask"})
            with bind_approvals(ApprovalContext(ALICE.user_id, "chat-1", "ask")):
                refused = await agent._execute_tool_safe("mcp__mail__search_mail", {"query": "x"})
            assert refused["code"] == "connector_off"
            assert refused["connector"] == "Mail"
            assert "declined" not in refused
            from connectors.tools import call

            direct = await call(ALICE.user_id, "mcp__mail__search_mail", {"query": "x"})
            assert direct["code"] == "connector_off"
        # Outside the chat the same tool runs.
        store.update_server(ALICE.user_id, mail["id"], policies={"search_mail": "allow"})
        result = await agent._execute_tool_safe("mcp__mail__search_mail", {"query": "zakat"})
        assert "found zakat" in result["content"]
    finally:
        reset_principal(principal)
        await manager.shutdown()


@pytest.fixture
def app(tmp_path, monkeypatch):
    import api.main as main
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    # Built at run time: no password-shaped literal in the source.
    password = "pw-" + "x" * 12
    auth = MizanAuth("switch-test-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    users = {name: auth.create_user(name, password, roles=["user"]) for name in ("amina", "bilal")}
    tokens = {name: auth.create_token(user) for name, user in users.items()}
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    yield main, TestClient(main.app), users, tokens, memory
    switches.invalidate()


def as_(token: str) -> dict:
    return {"Authorization": "Bearer " + token}


async def test_chat_connector_routes_check_the_chat_and_the_connectors(app):
    _, client, users, tokens, memory = app
    amina, bilal = users["amina"].id, users["bilal"].id
    assert await memory.authorize_session("chat-1", amina, create=True)
    assert await memory.authorize_session("bilals-chat", bilal, create=True)
    mail = store.add_server(
        amina, {"name": "Mail", "transport": "http", "url": "https://mail.example/mcp"}
    )
    calendar = store.add_server(
        amina, {"name": "Calendar", "transport": "http", "url": "https://cal.example/mcp"}
    )
    store.update_server(amina, mail["id"], tools=[tool("mail", "search_mail", "Search")])
    listed = client.get("/api/chat/chat-1/connectors", headers=as_(tokens["amina"]))
    assert listed.status_code == 200
    body = listed.json()
    assert body["session_id"] == "chat-1" and body["total"] == 2 and body["readable"] is True
    by_name = {row["name"]: row for row in body["connectors"]}
    assert by_name["Mail"]["on"] is True and by_name["Mail"]["tools"] == 1
    assert "header_names" not in by_name["Mail"]  # a summary, never the configuration
    saved = client.put(
        "/api/chat/chat-1/connectors", json={"off": [mail["id"]]}, headers=as_(tokens["amina"])
    )
    assert saved.status_code == 200
    rows = {row["id"]: row["on"] for row in saved.json()["connectors"]}
    assert rows == {mail["id"]: False, calendar["id"]: True}
    # Idempotent: the same set again is the same answer.
    again = client.put(
        "/api/chat/chat-1/connectors", json={"off": [mail["id"]]}, headers=as_(tokens["amina"])
    )
    assert again.json() == saved.json()
    page = client.get(
        "/api/chat/chat-1/connectors",
        params={"limit": 1, "offset": 1},
        headers=as_(tokens["amina"]),
    )
    assert page.json()["total"] == 2 and len(page.json()["connectors"]) == 1
    # Another person's chat, or a chat that does not exist: 404, nothing told.
    theirs = client.get("/api/chat/bilals-chat/connectors", headers=as_(tokens["amina"]))
    assert theirs.status_code == 404
    missing = client.put(
        "/api/chat/no-such-chat/connectors", json={"off": []}, headers=as_(tokens["amina"])
    )
    assert missing.status_code == 404
    # A connector that is not hers (or does not exist) is refused with a typed code.
    bilals = store.add_server(
        bilal, {"name": "Bilal mail", "transport": "http", "url": "https://b.example/mcp"}
    )
    refused = client.put(
        "/api/chat/chat-1/connectors", json={"off": [bilals["id"]]}, headers=as_(tokens["amina"])
    )
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "unknown_connector"
    assert switches.off(amina, "chat-1") == {mail["id"]}
    assert client.get("/api/chat/chat-1/connectors").status_code == 401


def test_mahw_erases_a_chats_switches(two, tmp_path):
    from memory import mahw

    _, mail, _ = two
    switches.set_off(ALICE.user_id, "gone", {mail["id"]})
    removed = mahw._forget_connector_switches(ALICE.user_id, "gone")
    assert removed == 1
    assert switches.off(ALICE.user_id, "gone") == set()
    stored = json.loads(next((tmp_path / "private").glob("*/chat_connectors.json")).read_text())
    assert "gone" not in stored.get("chats", {})
