"""MIZAN as an MCP server (docs/mcp-server.md), driven by the SDK's own client."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx2
import pytest
from fastapi import HTTPException
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from api import mcp_server
from tests.test_agui import HoldingAgent, api  # noqa: F401 - the AG-UI routes' fixture and agent

# A public host, as behind nginx: the SDK's localhost-only Host check would refuse it.
ORIGIN = "https://mizan.example.com"


@asynccontextmanager
async def session(main, key: str | None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    transport = httpx2.ASGITransport(app=main.app)
    async with httpx2.AsyncClient(transport=transport, base_url=ORIGIN, headers=headers) as http:
        async with streamable_http_client(f"{ORIGIN}/api/mcp", http_client=http) as streams:
            async with ClientSession(streams[0], streams[1]) as client:
                await client.initialize()
                yield client


@pytest.fixture
def served(api, monkeypatch):  # noqa: F811
    """The app with a fresh session manager of its own (each runs once)."""
    main = api[0]
    monkeypatch.setattr(main, "_mcp_manager", mcp_server.build(main))
    return api


def answer_of(result) -> dict:
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


async def test_ask_mizan_is_the_chat_turn_and_a_follow_up_keeps_its_chat(served):
    main, client, tokens, users, agent = served
    key = main.auth.create_api_key(users["alice"].id)
    async with main._mcp_manager.run():
        async with session(main, key) as mcp:
            tools = (await mcp.list_tools()).tools
            assert [tool.name for tool in tools] == ["ask_mizan"]
            first = answer_of(await mcp.call_tool("ask_mizan", {"message": "hello"}))
            assert first["answer"] == "Ready"
            again = await mcp.call_tool(
                "ask_mizan", {"message": "more", "chat_id": first["chat_id"]}
            )
            assert answer_of(again)["chat_id"] == first["chat_id"]
    assert [call[0] for call in agent.calls] == ["hello", "more"]
    saved = client.get(f"/api/chat/{first['chat_id']}", headers=tokens["alice"]).json()
    assert [m["content"] for m in saved["messages"] if m["role"] == "user"] == ["hello", "more"]


async def test_an_action_is_held_never_asked_and_named_in_the_answer(served):
    main, _, _, users, agent = served
    agent.hold = True
    key = main.auth.create_api_key(users["alice"].id)
    async with main._mcp_manager.run():
        async with session(main, key) as mcp:
            reply = answer_of(await mcp.call_tool("ask_mizan", {"message": "push my branch"}))
    assert "1 action held for your approval" in reply["answer"]
    [(_, approvals)] = agent.calls
    assert approvals.deferred and approvals.attended


async def test_no_key_is_refused_before_the_server_and_another_persons_chat_is_refused(served):
    main, client, _, users, agent = served
    # Without a credential the request never reaches the MCP server.
    assert client.post("/api/mcp", json={}).status_code == 401
    alice = main.auth.create_api_key(users["alice"].id)
    bob = main.auth.create_api_key(users["bob"].id)
    async with main._mcp_manager.run():
        async with session(main, alice) as mcp:
            mine = answer_of(await mcp.call_tool("ask_mizan", {"message": "hello"}))
        async with session(main, bob) as mcp:
            theirs = await mcp.call_tool(
                "ask_mizan", {"message": "read it", "chat_id": mine["chat_id"]}
            )
    assert theirs.is_error
    assert [call[0] for call in agent.calls] == ["hello"]


async def test_two_people_at_once_are_each_answered_as_themselves(served):
    main, client, tokens, users, agent = served
    keys = {name: main.auth.create_api_key(users[name].id) for name in ("alice", "bob")}

    async def ask(name: str) -> dict:
        async with session(main, keys[name]) as mcp:
            return answer_of(await mcp.call_tool("ask_mizan", {"message": f"I am {name}"}))

    async with main._mcp_manager.run():
        replies = dict(
            zip(("alice", "bob"), await asyncio.gather(ask("alice"), ask("bob")), strict=True)
        )
    for name, reply in replies.items():
        other = "bob" if name == "alice" else "alice"
        mine = client.get(f"/api/chat/{reply['chat_id']}", headers=tokens[name])
        assert [m["content"] for m in mine.json()["messages"] if m["role"] == "user"] == [
            f"I am {name}"
        ]
        assert client.get(f"/api/chat/{reply['chat_id']}", headers=tokens[other]).status_code in {
            403,
            404,
        }


async def test_the_endpoint_answers_at_its_own_address_without_a_redirect(served):
    main, _, _, users, _ = served
    key = main.auth.create_api_key(users["alice"].id)
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-06-18",
    }
    async with main._mcp_manager.run():
        transport = httpx2.ASGITransport(app=main.app)
        async with httpx2.AsyncClient(transport=transport, base_url=ORIGIN) as http:
            reply = await http.post("/api/mcp", json=request, headers=headers)
    assert reply.status_code == 200, reply.text
    assert [tool["name"] for tool in reply.json()["result"]["tools"]] == ["ask_mizan"]


async def test_the_run_is_the_callers_and_a_refused_credential_never_reaches_the_tool(served):
    main, client, _, users, agent = served
    from security.auth import current_user_id

    seen = []
    execute = agent.execute

    async def recording(content, context, **callbacks):
        seen.append(current_user_id())
        return await execute(content, context, **callbacks)

    agent.execute = recording
    key = main.auth.create_api_key(users["alice"].id)
    async with main._mcp_manager.run():
        async with session(main, key) as mcp:
            answer_of(await mcp.call_tool("ask_mizan", {"message": "hello"}))
    assert seen == [users["alice"].id]
    # An unknown key and an account being deleted are refused before the MCP server.
    assert (
        client.post(
            "/api/mcp", json={}, headers={"Authorization": "Bearer mzn_" + "0" * 32}
        ).status_code
        == 401
    )
    main.auth.begin_deletion(users["alice"].id)
    assert (
        client.post("/api/mcp", json={}, headers={"Authorization": f"Bearer {key}"}).status_code
        == 401
    )


async def test_the_tool_answers_through_the_app_that_built_it(served, monkeypatch):
    # Served as backend.api.main, the tool must use that module, never load api.main again.
    main, _, _, users, agent = served

    async def refuse(authorization, x_api_key):
        raise HTTPException(401, "not this app's key")

    other = SimpleNamespace(require_auth=refuse)
    monkeypatch.setattr(main, "_mcp_manager", mcp_server.build(other))  # type: ignore[arg-type]
    key = main.auth.create_api_key(users["alice"].id)
    async with main._mcp_manager.run():
        async with session(main, key) as mcp:
            result = await mcp.call_tool("ask_mizan", {"message": "hello"})
    assert result.is_error
    assert agent.calls == []
