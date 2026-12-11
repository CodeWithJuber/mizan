""" "Always in this chat" holds for the chat's later messages, can be revoked, and is
erased with the chat.

The web chat binds ``approvals.chat_context``: it is interactive, seeds what the person
allowed before in this chat (``chat_always`` in held_actions.db) and keeps new grants.
"""

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from agents import events
from memory.dhikr import DhikrMemorySystem
from security import approvals
from security.approvals import bind_approvals, chat_always_store, chat_context, request_approval
from security.auth import MizanAuth


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


async def allow_always(context, tool, params):
    async def sink(kind, payload):
        if kind == "approval_request":
            approvals.broker.resolve(context.user_id, payload["approval_id"], "always")

    with events.bind_event_sink(sink), bind_approvals(context):
        return await request_approval(context, tool, params)


async def test_always_carries_to_the_next_message_of_the_same_chat_only(data):
    first = chat_context("alice", "chat-1", "ask")
    assert first.interactive and first.persist_always
    assert await allow_always(first, "workspace_run", {"command": "npm test"}) == "always"
    same_kind = {"command": "npm test -- -t login"}
    assert not first.needs_approval("workspace_run", params=same_kind)
    # "Always" allows the kind of command approved, not every command of the tool.
    assert first.needs_approval("workspace_run", params={"command": "npm publish"})

    later = chat_context("alice", "chat-1", "ask")  # the chat's next message
    assert not later.needs_approval("workspace_run", params=same_kind)
    assert chat_context("alice", "chat-2", "ask").needs_approval("workspace_run", params=same_kind)
    assert chat_context("bob", "chat-1", "ask").needs_approval("workspace_run", params=same_kind)
    listed = chat_always_store().list("alice", "chat-1")
    assert [item["tool"] for item in listed] == ["workspace_run:^npm test"]


async def test_revoking_applies_to_a_run_going_on_now(data):
    running = chat_context("alice", "chat-1", "ask")
    await allow_always(running, "workspace_git", {"action": "commit", "message": "x"})
    assert not running.needs_approval("workspace_git", params={"action": "commit"})
    assert chat_always_store().remove("alice", "chat-1", "workspace_git:commit")
    assert running.needs_approval("workspace_git", params={"action": "commit"})
    assert not chat_always_store().remove("alice", "chat-1", "workspace_git:commit")


@pytest.fixture
def api(data, monkeypatch):
    import api.main as main

    memory = DhikrMemorySystem(str(data / "memory.db"))
    auth = MizanAuth("always-test-signing-key-" * 4, data_dir=str(data / "users"))
    users = {name: auth.create_user(name, "pw", roles=["user"]) for name in ("amina", "other")}
    tokens = {
        name: {"Authorization": "Bearer " + auth.create_token(user)} for name, user in users.items()
    }
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setenv("DB_PATH", memory.db_path)
    monkeypatch.setattr(main, "active_sessions", {})
    monkeypatch.setattr(main, "_stream_sessions", set())
    monkeypatch.setattr(main, "_stream_runs", {})
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock(), send=AsyncMock()))
    return main, TestClient(main.app), users, tokens, memory


def test_list_revoke_and_erase_with_the_chat(api):
    main, client, users, tokens, memory = api
    amina = users["amina"].id
    asyncio.run(memory.authorize_session("chat-1", amina, create=True))
    asyncio.run(memory.save_message("chat-1", "user", "build it"))
    chat_always_store().add(amina, "chat-1", "workspace_run")
    chat_always_store().add(amina, "chat-1", "workspace_git:commit")

    listed = client.get("/api/chat/chat-1/always", headers=tokens["amina"]).json()
    assert [item["tool"] for item in listed["always"]] == ["workspace_run", "workspace_git:commit"]
    assert client.get("/api/chat/chat-1/always", headers=tokens["other"]).status_code == 404
    assert (
        client.delete("/api/chat/chat-1/always/workspace_run", headers=tokens["other"]).status_code
        == 404
    )
    revoked = client.delete("/api/chat/chat-1/always/workspace_run", headers=tokens["amina"])
    assert revoked.json() == {"session_id": "chat-1", "revoked": "workspace_run"}
    again = client.delete("/api/chat/chat-1/always/workspace_run", headers=tokens["amina"])
    assert again.status_code == 404

    erased = client.delete("/api/chat/chat-1", headers=tokens["amina"])
    assert erased.status_code == 200, erased.text
    assert erased.json()["removed"]["always allowed"] == 1
    assert chat_always_store().keys(amina, "chat-1") == set()


def test_the_web_chat_seeds_what_was_allowed_before(api, monkeypatch):
    main, client, users, tokens, memory = api
    amina = users["amina"].id
    chat_always_store().add(amina, "chat-1", "workspace_run")
    seen = []

    class Agent:
        id, name, ai_model, max_tool_turns = "a", "Khalifah", "test", 10
        _llm_calls: list = []
        _last_tool_results: list = []

        async def execute(self, content, context, **callbacks):
            seen.append(approvals.current_approvals())
            return {"success": True, "result": "ok", "usage": {}}

    monkeypatch.setattr(main, "active_agents", {"a": Agent()})
    body = {
        "session_id": "chat-1",
        "content": "run the tests",
        "request_id": str(uuid.uuid4()),
        "permission_mode": "ask",
    }
    assert client.post("/api/chat/stream", json=body, headers=tokens["amina"]).status_code == 200
    (context,) = seen
    assert context.interactive and context.persist_always
    assert "workspace_run" in context.always


def test_a_chat_is_still_asked_when_the_always_store_cannot_be_opened(monkeypatch, caplog):
    # A data directory that cannot be created (a non-root server whose MIZAN_DATA_DIR is
    # unset falls back to /data/mizan): the chat goes on with no remembered grants, so the
    # person is asked again rather than the message failing.
    monkeypatch.setenv("MIZAN_DATA_DIR", "/proc/mizan-no-such-dir")
    context = chat_context("alice", "chat-1", "ask")
    assert context.always == set()
    assert context.needs_approval("workspace_run")
    assert "always" in caplog.text.lower()


async def test_the_prompt_says_when_always_would_not_cover_the_tool(data, monkeypatch):
    # A tool asked every time (a text, a call, a pull request, or one the administrator
    # named) gets no "Always in this chat": the card is told so, the button is not shown.
    monkeypatch.setenv("MIZAN_ALWAYS_ASK_TOOLS", "deploy_site")
    context = chat_context("alice", "chat-1", "ask")
    seen: dict[str, bool] = {}

    async def sink(kind, payload):
        if kind == "approval_request":
            seen[payload["tool"]] = payload.get("always_asks", False)
            approvals.broker.resolve(context.user_id, payload["approval_id"], "deny")

    with events.bind_event_sink(sink), bind_approvals(context):
        for tool in ("send_sms", "place_call", "deploy_site", "workspace_run"):
            await request_approval(context, tool, {"command": "npm test"})
    assert seen == {
        "send_sms": True,
        "place_call": True,
        "deploy_site": True,
        "workspace_run": False,
    }


async def test_always_for_an_always_asked_tool_is_this_one_call_and_nothing_is_kept(
    data, monkeypatch
):
    # A client that ignores `always_asks` and answers "always" to a text gets this one
    # send: no grant in the chat or in the store, so a tool an administrator later takes
    # off MIZAN_ALWAYS_ASK_TOOLS never runs on a grant given while it was always asked.
    monkeypatch.setenv("MIZAN_ALWAYS_ASK_TOOLS", "deploy_site")
    context = chat_context("alice", "chat-1", "ask")
    resolved: list[str] = []

    async def sink(kind, payload):
        if kind == "approval_request":
            approvals.broker.resolve(context.user_id, payload["approval_id"], "always")
        if kind == "approval_resolved":
            resolved.append(payload["decision"])

    with events.bind_event_sink(sink), bind_approvals(context):
        assert await request_approval(context, "send_sms", {"to": "Mum", "text": "hi"}) == "allow"
        assert await request_approval(context, "deploy_site", {"site": "blog"}) == "allow"
    assert resolved == ["allow", "allow"]
    assert context.always == set()
    assert chat_always_store().keys("alice", "chat-1") == set()
    assert chat_always_store().list("alice", "chat-1") == []

    monkeypatch.delenv("MIZAN_ALWAYS_ASK_TOOLS")  # taken off the list: it asks as any tool
    assert chat_context("alice", "chat-1", "ask").needs_approval("deploy_site")
    assert context.needs_approval("deploy_site")


async def test_a_grant_kept_for_an_always_asked_tool_is_removed_when_met(data, monkeypatch):
    # A grant stored before the tool was named always-asked (or by an older server) is
    # never used while it is, and is removed when a chat meets it, both when the chat's
    # grants are read and in a run that holds it already; other grants stay.
    store = chat_always_store()
    store.add("alice", "chat-1", "deploy_site")
    store.add("alice", "chat-1", "workspace_run:^npm test")
    running = chat_context("alice", "chat-1", "ask")  # read before the tool was named
    assert "deploy_site" in running.always

    monkeypatch.setenv("MIZAN_ALWAYS_ASK_TOOLS", "deploy_site")
    assert running.needs_approval("deploy_site")
    assert "deploy_site" not in running.always
    assert store.keys("alice", "chat-1") == {"workspace_run:^npm test"}

    store.add("alice", "chat-1", "deploy_site")  # one more kept by an older server
    later = chat_context("alice", "chat-1", "ask")
    assert "deploy_site" not in later.always
    assert store.keys("alice", "chat-1") == {"workspace_run:^npm test"}
    store.add("alice", "chat-1", "deploy_site")
    client = approvals.client_context("alice", "chat-1", "ask", origin="agui")
    assert "deploy_site" not in client.always
    assert store.keys("alice", "chat-1") == {"workspace_run:^npm test"}

    monkeypatch.delenv("MIZAN_ALWAYS_ASK_TOOLS")
    for context in (running, later, chat_context("alice", "chat-1", "ask")):
        assert context.needs_approval("deploy_site")
        assert not context.needs_approval("workspace_run", params={"command": "npm test"})
