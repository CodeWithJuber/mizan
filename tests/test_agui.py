"""AG-UI: the web chat's own turn as AG-UI 1.0 events; held actions as the run's
interrupts, answered by the next run's ``resume`` (docs/agui.md)."""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from ag_ui.core import RunAgentInput
from fastapi.testclient import TestClient

from api import agui
from memory.dhikr import DhikrMemorySystem
from security.auth import MizanAuth

# ── what an AG-UI client checks (the rules @ag-ui/client's verifier enforces) ──


def events_of(text: str) -> list[dict]:
    found = []
    for frame in text.split("\n\n"):
        data = [line[6:] for line in frame.splitlines() if line.startswith("data: ")]
        if data:
            found.append(json.loads("\n".join(data)))
    return found


def well_formed(events: list[dict]) -> None:
    """Starts with RUN_STARTED, ends once, and closes all it opens before RUN_FINISHED."""
    assert events and events[0]["type"] == "RUN_STARTED"
    text, tools, steps, reasoning = set(), set(), set(), set()
    for position, event in enumerate(events):
        kind = event["type"]
        if kind in ("RUN_FINISHED", "RUN_ERROR"):
            assert position == len(events) - 1, "nothing may follow the end of a run"
        if kind == "RUN_FINISHED":
            assert not (text or tools or steps or reasoning), (text, tools, steps, reasoning)
        if kind == "TEXT_MESSAGE_START":
            assert event["messageId"] not in text
            text.add(event["messageId"])
        elif kind == "TEXT_MESSAGE_CONTENT":
            assert event["messageId"] in text and event["delta"]
        elif kind == "TEXT_MESSAGE_END":
            text.remove(event["messageId"])
        elif kind == "TOOL_CALL_START":
            tools.add(event["toolCallId"])
        elif kind == "TOOL_CALL_ARGS":
            assert event["toolCallId"] in tools
        elif kind == "TOOL_CALL_END":
            tools.remove(event["toolCallId"])
        elif kind == "STEP_STARTED":
            steps.add(event["stepName"])
        elif kind == "STEP_FINISHED":
            steps.remove(event["stepName"])
        elif kind == "REASONING_START":
            reasoning.add(event["messageId"])
        elif kind == "REASONING_END":
            reasoning.remove(event["messageId"])
        for value in event.values():
            assert value is not None, f"{kind}: an optional field is left out, never null"


def frame(kind: str, **data) -> str:
    payload = {**data, "type": kind, "session_id": "t1", "message_id": "m1", "request_id": "r"}
    return f"id: 1\nevent: {kind}\ndata: {json.dumps(payload)}\n\n"


def dumped(events) -> list[dict]:
    return [json.loads(event.model_dump_json(by_alias=True)) for event in events]


def run_input(**overrides) -> RunAgentInput:
    body = {
        "threadId": "thread-1",
        "runId": "run-1",
        "state": None,
        "messages": [{"id": "u1", "role": "user", "content": "hello"}],
        "tools": [],
        "context": [],
        "forwardedProps": {},
        **overrides,
    }
    return RunAgentInput.model_validate(body)


# ── the translation ────────────────────────────────────────────────────────


def test_a_streamed_turn_becomes_one_well_formed_run():
    t = agui.Translator("t1", "run-1")
    events = t.started()
    for raw in (
        frame("status", status="running", phase="context_preparation"),
        frame("status", status="running", phase="agent_execution"),
        frame("thinking", phase="analysis", content="Read the file first"),
        frame("tool_start", call_id="c1", name="workspace_read", input={"path": "a.py"}),
        frame("tool_result", call_id="c1", name="workspace_read", ok=True, summary="12 lines"),
        frame("todo", todos=[{"content": "read", "status": "completed"}]),
        frame("chat_stream", chunk="The file "),
        frame("chat_stream", chunk="has 12 lines."),
        frame("artifact", artifact={"id": "a1", "title": "Report"}),
        frame("chat_complete", response="The file has 12 lines.", usage={"isnad": {"sahih": 1}},
              completion_status="complete", agent="Coder"),
    ):  # fmt: skip
        events += t.frame(raw)
    events += t.finish([])
    out = dumped(events)
    well_formed(out)
    kinds = [event["type"] for event in out]
    assert kinds.count("STEP_STARTED") == 2 and "MESSAGES_SNAPSHOT" not in kinds
    assert [e["delta"] for e in out if e["type"] == "TEXT_MESSAGE_CONTENT"] == [
        "The file ",
        "has 12 lines.",
    ]
    result = next(e for e in out if e["type"] == "TOOL_CALL_RESULT")
    assert result == {
        "type": "TOOL_CALL_RESULT",
        "messageId": "c1-result",
        "toolCallId": "c1",
        "content": "12 lines",
        "role": "tool",
    }
    assert (
        next(e for e in out if e["type"] == "STATE_SNAPSHOT")["snapshot"]["todos"][0]["status"]
        == "completed"
    )
    customs = {e["name"]: e["value"] for e in out if e["type"] == "CUSTOM"}
    assert customs["mizan.artifact"] == {"artifact": {"id": "a1", "title": "Report"}}
    assert customs["mizan.answer"]["usage"] == {"isnad": {"sahih": 1}}
    assert customs["mizan.answer"]["checks"] == {"completion_status": "complete"}
    assert "outcome" not in out[-1] and out[-1]["type"] == "RUN_FINISHED"


def test_a_corrected_answer_replaces_what_streamed():
    history = run_input().messages
    t = agui.Translator("t1", "run-1", history)
    events = t.started()
    events += t.frame(frame("tool_start", call_id="c1", name="python_exec", input={"code": "2+2"}))
    events += t.frame(frame("tool_result", call_id="c1", name="python_exec", summary="4"))
    events += t.frame(frame("chat_stream", chunk="2 + 2 = 5"))
    events += t.frame(frame("chat_complete", response="2 + 2 = 4"))
    events += t.finish([])
    out = dumped(events)
    well_formed(out)
    [snapshot] = [e for e in out if e["type"] == "MESSAGES_SNAPSHOT"]
    messages = snapshot["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "assistant"]
    assert messages[0] == {"id": "u1", "role": "user", "content": "hello"}
    assert messages[1]["toolCalls"][0]["function"] == {"name": "python_exec",
                                                       "arguments": '{"code": "2+2"}'}  # fmt: skip
    assert messages[2]["toolCallId"] == "c1" and messages[2]["content"] == "4"
    assert messages[3] == {"id": "m1", "role": "assistant", "content": "2 + 2 = 4"}


def test_an_answer_that_never_streamed_is_sent_whole():
    t = agui.Translator("t1", "run-1")
    out = dumped(t.started() + t.frame(frame("chat_complete", response="Salam")) + t.finish([]))
    well_formed(out)
    assert [e["delta"] for e in out if e["type"] == "TEXT_MESSAGE_CONTENT"] == ["Salam"]
    assert not [e for e in out if e["type"] == "MESSAGES_SNAPSHOT"]


def test_a_failure_ends_the_run_and_nothing_follows():
    t = agui.Translator("t1", "run-1")
    events = t.started() + t.frame(frame("status", phase="agent_execution"))
    events += t.frame(frame("chat_stream", chunk="Partly"))
    events += t.frame(frame("error", code="budget_exhausted", message="Today's limit is spent"))
    events += t.frame(frame("chat_stream", chunk="more"))
    events += t.finish([]) + t.failed()
    out = dumped(events)
    assert out[-1] == {"type": "RUN_ERROR", "message": "Today's limit is spent",
                       "code": "budget_exhausted"}  # fmt: skip
    assert [e["type"] for e in out].count("RUN_ERROR") == 1


def test_held_actions_end_the_run_as_interrupts_tied_to_their_calls():
    from security.approvals import params_digest

    params = {"command": "rm -rf build"}
    t = agui.Translator("t1", "run-1")
    events = t.started()
    events += t.frame(frame("tool_start", call_id="c9", name="bash", input=params))
    events += t.frame(frame("tool_result", call_id="c9", name="bash", ok=False, summary="held"))
    events += t.frame(frame("chat_complete", response="I need your approval to delete build."))
    held = [
        {
            "id": "a" * 32,
            "tool": "bash",
            "reason": "This command changes files",
            "shown": json.dumps(params),
            "complete": True,
            "params_sha256": params_digest(params),
            "needs": 1,
        }
    ]
    out = dumped(events + t.finish(held))
    well_formed(out)
    outcome = out[-1]["outcome"]
    [question] = outcome["interrupts"]
    assert outcome["type"] == "interrupt" and question["id"] == "a" * 32
    assert question["toolCallId"] == "c9" and question["reason"] == "tool_call"
    assert (
        "rm -rf build" in question["message"] and "bash needs your approval" in question["message"]
    )
    schema = question["responseSchema"]
    assert schema["required"] == ["approved"]
    assert schema["properties"]["params_sha256"]["const"] == params_digest(params)


def test_the_input_names_the_chat_and_the_new_message():
    turn = agui.read_input(
        run_input(forwardedProps={"agent_id": "coder", "permission_mode": "ask", "theme": "dark"})
    )
    assert turn.thread_id == "thread-1" and turn.message.text == "hello"
    assert turn.props == {"agent_id": "coder", "permission_mode": "ask"}  # theme is the client's
    parts = run_input(
        messages=[
            {"id": "u2", "role": "user", "content": [
                {"type": "text", "text": "What is this?"},
                {"type": "image", "source": {"type": "data", "value": "aGVsbG8gd29ybGQ=",
                                             "mimeType": "image/png"}},
            ]},
        ]
    )  # fmt: skip
    message = agui.read_input(parts).message
    assert message.text == "What is this?"
    assert message.images == [{"media_type": "image/png", "data": "aGVsbG8gd29ybGQ="}]
    answered = run_input(
        messages=[
            {"id": "u1", "role": "user", "content": "hello"},
            {"id": "m1", "role": "assistant", "content": "Salam"},
        ]
    )
    assert agui.read_input(answered).message is None  # nothing new to answer


@pytest.mark.parametrize(
    "overrides, said",
    [
        ({"threadId": "a thread/with slash"}, "threadId"),
        ({"forwardedProps": {"permission_mode": "plan"}}, "permission_mode"),
        ({"messages": [{"id": "u", "role": "user", "content": "   "}]}, "no words"),
        (
            {"messages": [{"id": "u", "role": "user", "content": [
                {"type": "text", "text": "see"},
                {"type": "image", "source": {"type": "url", "value": "https://x.example/a.png"}},
            ]}]},
            "not a link",
        ),
    ],
)  # fmt: skip
def test_input_mizan_cannot_take_is_refused_with_its_reason(overrides, said):
    with pytest.raises(ValueError, match=said):
        agui.read_input(run_input(**overrides))


@pytest.mark.parametrize(
    "entry, expected",
    [
        ({"interruptId": "x", "status": "resolved", "payload": {"approved": True}}, "allow"),
        ({"interruptId": "x", "status": "resolved", "payload": True}, "allow"),
        ({"interruptId": "x", "status": "resolved", "payload": {"approved": "yes"}}, "deny"),
        ({"interruptId": "x", "status": "resolved", "payload": "ok"}, "deny"),
        ({"interruptId": "x", "status": "resolved"}, "deny"),
        ({"interruptId": "x", "status": "cancelled", "payload": {"approved": True}}, "deny"),
    ],
)
def test_only_a_plain_yes_allows_a_held_action(entry, expected):
    run = run_input(resume=[entry])
    assert agui.decision(run.resume[0])[0] == expected


def test_a_reason_and_the_fingerprint_seen_go_with_the_answer():
    run = run_input(
        resume=[{"interruptId": "x", "status": "resolved",
                 "payload": {"approved": False, "reason": " not on main ", "params_sha256": "ab"}}]
    )  # fmt: skip
    assert agui.decision(run.resume[0]) == ("deny", "not on main", "ab")


def test_the_same_message_gives_the_same_request():
    first = agui.request_id("alice", "t1", "u1")
    assert first == agui.request_id("alice", "t1", "u1")
    assert first != agui.request_id("bob", "t1", "u1") != agui.request_id("alice", "t1", "u2")


# ── approvals for a run a client attends ───────────────────────────────────


def test_an_attended_run_follows_its_mode_and_holds_instead_of_asking():
    from security.approvals import ApprovalContext, client_context

    auto = client_context("alice", "t1", "auto", "agui")
    assert auto.deferred and auto.attended and not auto.unattended
    assert not auto.needs_approval("bash", params={"command": "ls -la /"})
    ask = client_context("alice", "t1", "ask", "agui")
    assert ask.needs_approval("workspace_write", params={"path": "a.py", "content": "x"})
    watcher = ApprovalContext("alice", "s", "auto", deferred=True, origin="watcher:1")
    assert watcher.unattended and watcher.needs_approval("http_post", params={"url": "https://x"})


def test_pausing_unattended_runs_leaves_an_attended_one_alone(monkeypatch, tmp_path):
    from security import waqf
    from security.approvals import bind_approvals, client_context, unattended

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    waqf.pause("unattended", "", "maintenance", "admin")
    with bind_approvals(client_context("alice", "t1", "auto", "agui")):
        assert waqf.current("coder") is None
    with unattended("alice", "s", "watcher:1"):
        assert waqf.current("coder") is not None


# ── the routes ─────────────────────────────────────────────────────────────


class HoldingAgent:
    """Streams an answer and, when told to, holds one command for the person."""

    id = "agui-agent"
    name = "Coder"
    ai_model = "ruh-remote"
    max_tool_turns = 10

    def __init__(self):
        self.calls = []
        self.hold = False
        self._llm_calls = []
        self._last_tool_results = []

    async def execute(self, content, context, **callbacks):
        from agents.events import emit
        from security.approvals import current_approvals, hold_action

        approvals = current_approvals()
        self.calls.append((content, approvals))
        params = {"command": "git push origin main"}
        if self.hold:
            await emit("tool_start", {"call_id": "c1", "name": "bash", "input": params})
            hold_action(approvals, "bash", params, "This command changes the remote")
            await emit("tool_result", {"call_id": "c1", "name": "bash", "ok": False,
                                       "summary": "held for approval"})  # fmt: skip
        await callbacks["stream_callback"]("Ready")
        return {"success": True, "result": "Ready", "usage": {}}


@pytest.fixture
def api(tmp_path, monkeypatch):
    import api.main as main

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    auth = MizanAuth("agui-test-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    users = {
        name: auth.create_user(name, "test-password", roles=["user"]) for name in ("alice", "bob")
    }
    tokens = {
        name: {"Authorization": "Bearer " + auth.create_token(u)} for name, u in users.items()
    }
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setenv("DB_PATH", memory.db_path)
    monkeypatch.setattr(main, "active_sessions", {})
    monkeypatch.setattr(main, "_stream_sessions", set())
    monkeypatch.setattr(main, "_stream_runs", {})
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock(), send=AsyncMock()))
    agent = HoldingAgent()
    monkeypatch.setattr(main, "active_agents", {agent.id: agent})
    return main, TestClient(main.app), tokens, users, agent


def body(**overrides) -> dict:
    return {
        "threadId": "thread-1",
        "runId": str(uuid.uuid4()),
        "state": None,
        "messages": [{"id": "u1", "role": "user", "content": "push my branch"}],
        "tools": [],
        "context": [],
        "forwardedProps": {},
        **overrides,
    }


def test_a_run_streams_the_chat_turn_and_its_held_action(api):
    main, client, tokens, users, agent = api
    agent.hold = True
    response = client.post("/api/agui", json=body(), headers=tokens["alice"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    out = events_of(response.text)
    well_formed(out)
    assert out[0]["threadId"] == "thread-1" and out[0]["protocolVersion"] == "1.0"
    [(content, approvals)] = agent.calls
    assert content == "push my branch"
    assert approvals.deferred and approvals.attended and approvals.origin == "agui"
    [question] = out[-1]["outcome"]["interrupts"]
    assert question["toolCallId"] == "c1" and "git push origin main" in question["message"]
    from security.approvals import held_store

    [waiting] = held_store().pending(users["alice"].id)
    assert waiting["id"] == question["id"] and waiting["session_id"] == "thread-1"
    # The turn is the chat's: saved under the thread, readable on the web.
    saved = client.get("/api/chat/thread-1", headers=tokens["alice"]).json()["messages"]
    assert [m["role"] for m in saved] == ["user", "assistant"]


def test_the_next_run_answers_the_interrupt_and_never_repeats_the_message(api, monkeypatch):
    main, client, tokens, users, agent = api
    agent.hold = True
    first = events_of(client.post("/api/agui", json=body(), headers=tokens["alice"]).text)
    held_id = first[-1]["outcome"]["interrupts"][0]["id"]
    seen = []

    async def decide(user, held, decision, **kw):
        seen.append((user.user_id, held, decision, kw))
        return {"held_id": held, "status": "done", "tool": "bash", "result": {"exit_code": 0}}

    monkeypatch.setattr(main, "_decide_held", decide)
    resume = [{"interruptId": held_id, "status": "resolved", "payload": {"approved": True}}]
    second = client.post("/api/agui", json=body(resume=resume), headers=tokens["alice"])
    out = events_of(second.text)
    well_formed(out)
    assert seen == [(users["alice"].id, held_id, "allow",
                     {"seen": None, "via": "agui", "reason": None})]  # fmt: skip
    assert next(e for e in out if e["type"] == "TOOL_CALL_RESULT")["content"] == '{"exit_code": 0}'
    assert len(agent.calls) == 1  # the message the first run answered is not run again
    assert "outcome" not in out[-1]


def test_a_denied_interrupt_is_decided_for_real_and_only_by_its_owner(api):
    from security.approvals import held_store

    main, client, tokens, users, agent = api
    agent.hold = True
    first = events_of(client.post("/api/agui", json=body(), headers=tokens["alice"]).text)
    held_id = first[-1]["outcome"]["interrupts"][0]["id"]
    allow = [{"interruptId": held_id, "status": "resolved", "payload": {"approved": True}}]
    # Bob cannot answer in Alice's chat, and her held action is nothing to him in his own.
    theirs = body(messages=[], resume=allow)
    assert client.post("/api/agui", json=theirs, headers=tokens["bob"]).status_code in (403, 404)
    agent.hold = False
    client.post("/api/agui", json=body(threadId="bobs"), headers=tokens["bob"])
    mine = body(threadId="bobs", messages=[], resume=allow)
    again = events_of(client.post("/api/agui", json=mine, headers=tokens["bob"]).text)
    result = next(e for e in again if e["type"] == "TOOL_CALL_RESULT")
    assert "Nothing is waiting" in result["content"]
    assert [item["id"] for item in held_store().pending(users["alice"].id)] == [held_id]
    # Alice says no: it is decided, and nothing runs.
    cancel = [{"interruptId": held_id, "status": "cancelled"}]
    out = events_of(
        client.post(
            "/api/agui", json=body(messages=[], resume=cancel), headers=tokens["alice"]
        ).text
    )
    well_formed(out)
    assert next(e for e in out if e["type"] == "TOOL_CALL_RESULT")["content"].startswith("Denied")
    assert held_store().pending(users["alice"].id) == []


def test_a_resent_message_is_not_answered_twice(api):
    _, client, tokens, _, agent = api
    assert client.post("/api/agui", json=body(), headers=tokens["alice"]).status_code == 200
    again = client.post("/api/agui", json=body(), headers=tokens["alice"])
    assert again.status_code == 409 and len(agent.calls) == 1


def test_the_routes_need_a_login_a_valid_input_and_the_chat_owner(api):
    _, client, tokens, _, agent = api
    assert client.post("/api/agui", json=body()).status_code == 401
    assert (
        client.post("/api/agui", json=body(messages=[]), headers=tokens["alice"]).status_code == 422
    )
    planned = body(forwardedProps={"permission_mode": "plan"})
    assert client.post("/api/agui", json=planned, headers=tokens["alice"]).status_code == 422
    assert (
        client.post("/api/agui", json={"threadId": "t"}, headers=tokens["alice"]).status_code == 422
    )
    assert client.post("/api/agui", json=body(), headers=tokens["alice"]).status_code == 200
    # Bob cannot write into Alice's chat by naming her thread.
    assert client.post("/api/agui", json=body(), headers=tokens["bob"]).status_code in (403, 404)
    assert len(agent.calls) == 1


def test_an_agent_is_named_by_the_path(api):
    _, client, tokens, _, agent = api
    response = client.post("/api/agui/agui-agent", json=body(), headers=tokens["alice"])
    assert response.status_code == 200 and agent.calls
    missing = client.post(
        "/api/agui/no-such-agent", json=body(threadId="t2"), headers=tokens["alice"]
    )
    assert missing.status_code == 503


def test_an_allowed_interrupt_runs_once_as_its_owner_with_that_grant_only(api, monkeypatch):
    from security.approvals import current_approvals, held_store
    from security.auth import current_user_id

    main, client, tokens, users, agent = api
    agent.hold = True
    first = events_of(client.post("/api/agui", json=body(), headers=tokens["alice"]).text)
    held_id = first[-1]["outcome"]["interrupts"][0]["id"]
    ran = []

    class Runner:
        async def _execute_tool_safe(self, tool, params):
            granted = current_approvals()
            ran.append((tool, params, current_user_id(), granted.was_granted(tool, params)))
            return {"exit_code": 0, "stdout": "pushed"}

    monkeypatch.setattr(main, "_tadbir_coordinator", lambda: Runner())
    allow = [{"interruptId": held_id, "status": "resolved", "payload": {"approved": True}}]
    out = events_of(
        client.post("/api/agui", json=body(messages=[], resume=allow), headers=tokens["alice"]).text
    )
    well_formed(out)
    assert ran == [("bash", {"command": "git push origin main"}, users["alice"].id, True)]
    result = next(e for e in out if e["type"] == "TOOL_CALL_RESULT")
    assert json.loads(result["content"]) == {"exit_code": 0, "stdout": "pushed"}
    assert held_store().get(users["alice"].id, held_id)["status"] != "waiting"
    # Answering again runs nothing: the action was claimed once.
    again = events_of(
        client.post("/api/agui", json=body(messages=[], resume=allow), headers=tokens["alice"]).text
    )
    assert (
        "Nothing is waiting" in next(e for e in again if e["type"] == "TOOL_CALL_RESULT")["content"]
    )
    assert len(ran) == 1
    # The chat's run slot was handed back: the next message is not refused as still running.
    assert not main._stream_runs and not main._stream_sessions
    nxt = body(messages=[{"id": "u2", "role": "user", "content": "thanks"}])
    assert client.post("/api/agui", json=nxt, headers=tokens["alice"]).status_code == 200
