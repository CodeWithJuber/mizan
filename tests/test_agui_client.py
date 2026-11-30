"""Outside AG-UI agents as connectors: one tool, ``mcp__<name>__run``, each call one
AG-UI run against a real local server (docs/agui.md)."""

import asyncio
import json
import socket
import threading
import time

import pytest
import uvicorn
from ag_ui.core import (
    EventType,
    Interrupt,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallStartEvent,
)
from ag_ui.encoder import EventEncoder
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.testclient import TestClient

from connectors import agui_client, store
from connectors.manager import ConnectorManager
from security.approvals import ApprovalContext, bind_approvals
from security.auth import TokenPayload

ALICE = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
BOB = TokenPayload("bob", "Bob", ["user"], 9999999999, 0, "bob-token")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def outside_agent(seen: list) -> FastAPI:
    """A small AG-UI 1.0 server: what it says depends on the message it is sent."""
    app = FastAPI()
    encoder = EventEncoder()

    @app.post("/agent")
    async def agent(request: Request):
        body = await request.json()
        run = RunAgentInput.model_validate(body)
        seen.append({"body": body, "authorization": request.headers.get("authorization")})
        said = run.messages[-1].content if run.messages else ""
        if said == "not a stream":
            return JSONResponse({"answer": "plain JSON"})
        if said == "redirect":
            return RedirectResponse("http://127.0.0.1:9/elsewhere", status_code=307)
        if said == "flood":

            async def endless():  # one line that does not end for minutes
                yield "data: "
                for _ in range(100_000):
                    yield "a" * 1000
                    await asyncio.sleep(0.005)

            return StreamingResponse(endless(), media_type="text/event-stream")

        def events():
            yield RunStartedEvent(thread_id=run.thread_id, run_id=run.run_id)
            if said == "fail":
                yield RunErrorEvent(message="the model is down", code="model_down")
                return
            if run.resume:
                answer = f"You said {'yes' if run.resume[0].payload['approved'] else 'no'}."
            else:
                yield ToolCallStartEvent(tool_call_id="t1", tool_call_name="search")
                yield ToolCallArgsEvent(tool_call_id="t1", delta='{"q": "flights"}')
                yield ToolCallEndEvent(tool_call_id="t1")
                answer = "Found 3 flights."
            yield TextMessageStartEvent(message_id="m1", role="assistant")
            yield TextMessageContentEvent(message_id="m1", delta=answer[:5])
            yield TextMessageContentEvent(message_id="m1", delta=answer[5:])
            yield TextMessageEndEvent(message_id="m1")
            outcome = None
            if said == "book it":
                outcome = RunFinishedInterruptOutcome(
                    type="interrupt",
                    interrupts=[Interrupt(id="i-1", reason="confirmation", message="Pay 420 AED?")],
                )
            yield RunFinishedEvent(thread_id=run.thread_id, run_id=run.run_id, outcome=outcome)

        async def frames():
            for event in events():
                yield encoder.encode(event)
                if said == "from the future" and event.type == EventType.RUN_STARTED:
                    yield 'data: {"type": "HOLOGRAM_SNAPSHOT", "x": 1}\n\n'

        return StreamingResponse(frames(), media_type="text/event-stream")

    return app


@pytest.fixture
def served(tmp_path, monkeypatch):
    import connectors.manager as manager_module
    import connectors.tools as tools_module

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS", "127.0.0.1")
    manager = ConnectorManager()
    monkeypatch.setattr(manager_module, "manager", manager)
    monkeypatch.setattr(tools_module, "manager", manager)
    seen: list = []
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(outside_agent(seen), host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        assert time.time() < deadline, "the AG-UI server did not start"
        time.sleep(0.02)
    yield manager, f"http://127.0.0.1:{port}/agent", seen
    server.should_exit = True
    thread.join(10)


def api_client(user):
    from api import connectors as api

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_auth] = lambda: user
    return TestClient(app)


def add_agent(url: str) -> dict:
    response = api_client(ALICE).post(
        "/api/connectors",
        json={
            "name": "Travel",
            "transport": "agui",
            "url": url,
            "headers": {"Authorization": "Bearer travel-agent-key"},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_an_outside_agent_is_one_tool_that_asks_first(served):
    from connectors import tools

    manager, url, _ = served
    view = add_agent(url)
    assert view["transport"] == "agui" and "headers" not in view  # values never shown
    [tool] = view["tools"]
    assert tool["name"] == "run" and tool["exposed"] == "mcp__travel__run"
    assert tool["policy"] == "ask" and tool["read_only"] is False
    assert tools.asks_first("alice", "mcp__travel__run")
    [schema] = [s for s in tools.user_tool_schemas("alice") if s["name"] == "mcp__travel__run"]
    assert "never this chat" in schema["description"]
    from tadbir import amanah

    assert amanah.untrusted("mcp__travel__run")  # its words are outside text
    server = store.get_server("alice", view["id"])
    assert manager.live_status("alice", server) == ("connected", None)
    tested = await manager.test("alice", view["id"])
    assert tested["ok"] is True  # it answered a GET (405): it is there, and nothing ran


async def test_a_call_is_one_run_with_only_the_message_and_its_thread(served):
    manager, url, seen = served
    add_agent(url)
    with bind_approvals(ApprovalContext("alice", "chat-1", "auto")):
        first = await manager.call("alice", "mcp__travel__run", {"message": "Find flights to Doha"})
        second = await manager.call("alice", "mcp__travel__run", {"message": "And to Muscat"})
    with bind_approvals(ApprovalContext("alice", "chat-2", "auto")):
        other = await manager.call("alice", "mcp__travel__run", {"message": "Hello"})
    assert first["content"] == "Found 3 flights." and first["its_tools"] == ["search"]
    assert first["connector"] == "Travel" and "interrupts" not in first
    body = seen[0]["body"]
    assert seen[0]["authorization"] == "Bearer travel-agent-key"
    assert [m["content"] for m in body["messages"]] == ["Find flights to Doha"]  # no chat history
    assert body["tools"] == [] and body["context"] == [] and body["forwardedProps"] == {}
    # One outside thread per MIZAN chat: the same chat continues it; ids never leave.
    assert first["thread_id"] == second["thread_id"] != other["thread_id"]
    assert first["thread_id"].startswith("mizan-") and "chat-1" not in json.dumps(body)


async def test_what_the_agent_stops_to_ask_goes_to_the_person_and_back(served):
    manager, url, seen = served
    add_agent(url)
    with bind_approvals(ApprovalContext("alice", "chat-1", "auto")):
        asked = await manager.call("alice", "mcp__travel__run", {"message": "book it"})
        answered = await manager.call(
            "alice",
            "mcp__travel__run",
            {"resume": [{"interrupt_id": "i-1", "approved": True, "reason": "within budget"}]},
        )
    assert asked["status"] == "waiting for the person"
    assert asked["interrupts"] == [
        {"interrupt_id": "i-1", "reason": "confirmation", "message": "Pay 420 AED?"}
    ]
    assert answered["content"] == "You said yes."
    resumed = seen[-1]["body"]
    assert resumed["messages"] == [] and resumed["resume"] == [
        {"interruptId": "i-1", "status": "resolved",
         "payload": {"approved": True, "reason": "within budget"}}
    ]  # fmt: skip


@pytest.mark.parametrize(
    "message, code",
    [
        ("fail", "model_down"),
        ("not a stream", "agui_not_a_stream"),
        ("redirect", "agui_http_307"),  # a redirect is never followed
    ],
)
async def test_a_failing_agent_is_a_tool_error_never_a_crash(served, message, code):
    manager, url, _ = served
    add_agent(url)
    result = await manager.call("alice", "mcp__travel__run", {"message": message})
    assert result["code"] == code and result["connector"] == "Travel"


async def test_an_event_of_a_later_version_is_skipped(served):
    manager, url, _ = served
    add_agent(url)
    result = await manager.call("alice", "mcp__travel__run", {"message": "from the future"})
    assert result["content"] == "Found 3 flights."


@pytest.mark.parametrize(
    "arguments",
    [
        {"message": "  "},
        {"message": "x", "resume": 5},
        {"message": 7},
        {"resume": [{"interrupt_id": "", "approved": True}]},
        ["not", "an", "object"],
    ],
)
async def test_arguments_off_the_schema_are_a_tool_error_and_nothing_is_sent(served, arguments):
    manager, url, seen = served
    add_agent(url)
    result = await manager.call("alice", "mcp__travel__run", arguments)
    assert result["code"] == "invalid_arguments" and seen == []


async def test_a_line_that_never_ends_is_cut_off_at_the_limit(served, monkeypatch):
    manager, url, _ = served
    add_agent(url)
    monkeypatch.setattr(agui_client, "MAX_BYTES", 100_000)
    started = time.monotonic()
    result = await manager.call("alice", "mcp__travel__run", {"message": "flood"})
    # Cut off at the limit, not when the line ends (100 MB over ~8 minutes) or the call times out.
    assert result["code"] == "agui_too_long" and time.monotonic() - started < 15


def test_a_repeated_answer_is_sent_once():
    run = agui_client.run_input(
        "t",
        {"resume": [{"interrupt_id": "i-1", "approved": True},
                    {"interrupt_id": "i-1", "approved": False}]},
    )  # fmt: skip
    assert [(entry.interrupt_id, entry.payload) for entry in run.resume] == [
        ("i-1", {"approved": True})
    ]


async def test_a_private_address_is_refused_at_call_time(served, monkeypatch):
    manager, url, seen = served
    add_agent(url)
    monkeypatch.delenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS")
    result = await manager.call("alice", "mcp__travel__run", {"message": "Hello"})
    assert result["code"] == "blocked_destination" and seen == []


def test_the_api_keeps_it_to_https_headers_and_its_owner(served, monkeypatch):
    _, url, _ = served
    alice, bob = api_client(ALICE), api_client(BOB)
    oauth = {"name": "x", "transport": "agui", "url": url, "oauth": {"client_id": "c"}}
    assert alice.post("/api/connectors", json=oauth).status_code == 422
    monkeypatch.delenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS")
    plain = {"name": "x", "transport": "agui", "url": "http://agent.example/run"}
    assert alice.post("/api/connectors", json=plain).status_code == 422
    monkeypatch.setenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS", "127.0.0.1")
    view = add_agent(url)
    assert bob.get(f"/api/connectors/{view['id']}").status_code == 404
    connected = alice.post(f"/api/connectors/{view['id']}/connect")
    assert connected.status_code == 200 and connected.json()["status"] == "connected"
    renamed = alice.patch(f"/api/connectors/{view['id']}", json={"name": "Trips"}).json()
    assert renamed["tools"][0]["description"].startswith("[Trips AG-UI agent]")
    # Becoming an MCP server drops the run tool until that server lists its own.
    moved = alice.patch(f"/api/connectors/{view['id']}", json={"transport": "http"}).json()
    assert moved["tools"] == []


def test_the_run_it_sends_is_valid_ag_ui():
    run = agui_client.run_input("mizan-x", {"message": "hi", "resume": []})
    again = RunAgentInput.model_validate_json(run.model_dump_json(by_alias=True, exclude_none=True))
    assert again.thread_id == "mizan-x" and again.messages[0].content == "hi"
    with pytest.raises(agui_client.AguiError):
        agui_client.run_input("t", {"message": "x" * (agui_client.MESSAGE_CHARS + 1)})
    with pytest.raises(agui_client.AguiError):
        agui_client.run_input("t", {"resume": [{"approved": True}]})
