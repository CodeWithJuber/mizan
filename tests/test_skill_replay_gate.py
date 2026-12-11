"""A saved recorded skill replays through the agent's real tool gate
(``BaseAgent._execute_tool_safe`` → ``_execute_tool_checked``), never a stand-in: a step's
category comes from its filled arguments with the gate's own ``tool_category``, the
stored "asks first" flag only makes a step stricter, and a step that changes something
never runs with no one to ask, on any path that runs a task without an approval context
(the WebSocket ``task`` message, ``/api/tasks``, the federation route)
(docs/skill-recorder.md)."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agents.base import BaseAgent
from security import approvals, katib
from security.auth import TokenPayload, bind_principal, reset_principal

OWNER = "alice"
PUSH = "show the project git push in Lahore"


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    monkeypatch.delenv("MIZAN_SKILL_REPLAY", raising=False)
    yield tmp_path


@pytest.fixture
def dispatched(monkeypatch):
    """Every call that got past the whole gate (nothing runs for real)."""
    calls: list[tuple[str, dict]] = []

    async def dispatch(self, tool, params):
        calls.append((tool, dict(params)))
        return {"ok": True, "log": "abc123 first commit"}

    monkeypatch.setattr(BaseAgent, "_dispatch_tool", dispatch)
    return calls


@pytest.fixture
def agent(monkeypatch, mock_wali, mock_izn):
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    from agents.specialized import create_agent

    return create_agent("general", name="Replay gate", wali=mock_wali, izn=mock_izn)


@pytest.fixture
def admin():
    """The owner, signed in (an admin reaches every tool, so only the gate decides)."""
    token = bind_principal(TokenPayload(OWNER, "Alice", ["admin"], 9999999999, 0, "t"))
    yield OWNER
    reset_principal(token)


def record(owner, request, steps):
    with katib.recording(owner, "chat-1", "general", request) as handle:
        assert handle is not None
        for tool, params, result in steps:
            katib.tool(tool, params, result, None)
        katib.finish(handle, "done", "complete")
    katib.flush()
    return handle["id"]


def save(owner, draft, name):
    from agent_skills import drafts

    made = drafts.create(owner, draft)
    return drafts.save(owner, drafts.update(owner, made["id"], {"name": name})["id"])


def older_git_recipe(owner):
    """A recipe as the first build could make it: the git action an input, the step
    stored as a read. Filled for "push", it is a change."""
    return save(
        owner,
        {
            "name": "project-git",
            "description": "Shows the project's git history",
            "when_to_use": "When you ask for the project's git history again.",
            "source": {"kind": "run", "run": "r1", "chat": "chat-1"},
            "request": "show the project git log in Lahore",
            "parameters": [{"name": "action", "label": "Action", "example": "log", "kind": "word"}],
            "steps": [
                {
                    "n": 1,
                    "tool": "workspace_git",
                    "arguments": {"action": {"$": "param", "name": "action"}, "workspace_id": "w1"},
                    "effect": "read",
                    "asks_first": False,
                    "replayable": True,
                }
            ],
        },
        "project-git",
    )


def replay(agent, task):
    from agent_skills import replay as module

    return asyncio.run(module.run(agent, task))


def pushed(calls):
    return [
        params
        for tool, params in calls
        if tool == "workspace_git" and params.get("action") == "push"
    ]


# ── the review's probe 1 ─────────────────────────────────────────────────


def test_probe_1_an_action_word_stays_the_recorded_action(agent, dispatched, admin):
    from agent_skills import recorder

    run = record(
        OWNER,
        "show the project git log in Lahore",
        [("workspace_git", {"action": "log", "workspace_id": "w1"}, {"log": "abc"})],
    )
    draft = recorder.from_run(OWNER, run)
    step = draft["steps"][0]
    # What the tool does is never an input: the recorded literal stays.
    assert step["arguments"]["action"] == "log"
    assert "action" not in {p["name"] for p in draft["parameters"]}
    assert (step["effect"], step["asks_first"]) == ("read", False)
    save(OWNER, draft, "project-git-log")
    # No one to ask: a push is not this skill, and nothing pushes.
    assert replay(agent, PUSH) is None
    with approvals.bind_approvals(approvals.ApprovalContext(OWNER, "chat-2", "auto")):
        assert replay(agent, PUSH) is None
    assert pushed(dispatched) == []
    # The recorded read still replays through the real gate.
    assert replay(agent, "show the project git log in Lahore") is not None
    assert dispatched == [("workspace_git", {"action": "log", "workspace_id": "w1"})]


# ── the category comes from the filled arguments ─────────────────────────


def test_a_step_stored_as_a_read_that_fills_to_a_change_never_runs_with_no_one_to_ask(
    agent, dispatched, admin
):
    older_git_recipe(OWNER)
    assert approvals.current_approvals() is None
    assert replay(agent, PUSH) is None  # handed to the loop, which is told not to run it
    assert pushed(dispatched) == []
    assert "no one" in agent._faculty_guidance.lower()


def test_a_step_stored_as_a_read_that_fills_to_a_change_asks_first(
    agent, dispatched, admin, monkeypatch
):
    older_git_recipe(OWNER)
    asked = []

    async def decide(context, tool, params, **kwargs):
        asked.append((tool, dict(params)))
        return "deny", "not now"

    monkeypatch.setattr("agents.base.request_decision", decide)
    with approvals.bind_approvals(approvals.ApprovalContext(OWNER, "chat-2", "auto")):
        result = replay(agent, PUSH)
    assert asked == [("workspace_git", {"action": "push", "workspace_id": "w1"})]
    assert result is not None and result["skill_replay"]["stopped_at"] == 1
    assert pushed(dispatched) == []
    # Unattended: held for the owner, never run now.
    held = approvals.ApprovalContext(OWNER, "watcher", "auto", deferred=True)
    with approvals.bind_approvals(held):
        result = replay(agent, PUSH)
    assert result is not None and "held" in result["result"]
    assert pushed(dispatched) == []


def test_the_stored_flag_only_makes_a_step_stricter(agent, dispatched, admin, monkeypatch):
    from agent_skills import drafts, recorder

    run = record(
        OWNER,
        "search the web for Lahore weather",
        [("web_search", {"query": "Lahore weather"}, {"results": []})],
    )
    made = drafts.create(OWNER, recorder.from_run(OWNER, run))
    # The person made a read ask first; that holds on every replay.
    changed = drafts.update(
        OWNER, made["id"], {"name": "lahore-weather", "steps": [{"n": 1, "asks_first": True}]}
    )
    drafts.save(OWNER, changed["id"])
    asked = []

    async def decide(context, tool, params, **kwargs):
        asked.append(tool)
        return "deny", ""

    monkeypatch.setattr("agents.base.request_decision", decide)
    assert replay(agent, "search the web for Karachi weather") is None  # no one to ask
    assert dispatched == []
    with approvals.bind_approvals(approvals.ApprovalContext(OWNER, "chat-2", "auto")):
        result = replay(agent, "search the web for Karachi weather")
    assert asked == ["web_search"] and dispatched == []
    assert result is not None and result["skill_replay"]["stopped_at"] == 1


# ── paths that run a task with a person but no approval context ─────────


@pytest.fixture
def legacy_api(tmp_path, monkeypatch, mock_wali, mock_izn, dispatched):
    import api.main as main
    from agents.federation import AgentFederation
    from memory.dhikr import DhikrMemorySystem
    from security.auth import MizanAuth

    auth = MizanAuth("skill-replay-gate-test-key-" * 4, data_dir=str(tmp_path / "users"))
    memory = DhikrMemorySystem(str(tmp_path / "memory.db"))
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", memory)
    monkeypatch.setattr(main, "active_sessions", {})
    monkeypatch.setattr(main, "_user_agents", {})
    monkeypatch.setattr(main, "manager", main.ConnectionManager())
    monkeypatch.setattr(main, "federation", AgentFederation())
    monkeypatch.setattr(main.wali, "check_rate_limit", lambda *args: {"allowed": True})
    monkeypatch.setattr(main.balancer, "assign", lambda agent_id: None)
    monkeypatch.setattr(main.balancer, "release", lambda agent_id: None)
    monkeypatch.setattr(main.balancer, "select_agent", lambda *args: None)
    monkeypatch.setattr(
        main, "get_provider_status", lambda: {"active": "test", "default_model": "test-model"}
    )
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    from agents.specialized import create_agent

    agent = create_agent("general", name="Task agent", wali=mock_wali, izn=mock_izn)
    agent.ai_client = SimpleNamespace(provider_name="test")
    agent.ai_model = "test-model"

    async def think(*args, **kwargs):
        yield "Answered in words."

    monkeypatch.setattr(BaseAgent, "think", lambda self, *a, **k: think())
    monkeypatch.setattr(main, "active_agents", {agent.id: agent})
    user = auth.create_user("owner-admin", "test-" + "password", roles=["admin"])
    handed: list[str] = []
    from agent_skills import replay as module

    real = module._hand_on

    def hand_on(agent, recipe, reason, done):
        handed.append(reason)
        real(agent, recipe, reason, done)

    monkeypatch.setattr(module, "_hand_on", hand_on)
    older_git_recipe(user.id)
    return main, agent, auth.create_token(user), handed


class FakeWebSocket:
    def __init__(self, messages):
        self.messages, self.sent = list(messages), []

    async def accept(self):
        pass

    async def close(self, **kwargs):
        pass

    async def receive_json(self):
        from starlette.websockets import WebSocketDisconnect

        if self.messages:
            return self.messages.pop(0)
        raise WebSocketDisconnect(code=1000)

    async def send_json(self, data):
        self.sent.append(data)


@pytest.mark.parametrize("path", ["websocket task", "/api/tasks", "/api/federation/route"])
def test_no_path_without_an_approval_context_replays_a_change(legacy_api, dispatched, path):
    main, agent, token, handed = legacy_api
    headers = {"Authorization": f"Bearer {token}"}
    if path == "websocket task":
        socket = FakeWebSocket([{"type": "task", "task": PUSH, "agent_id": agent.id}])
        asyncio.run(main.websocket_endpoint(socket, "client-label", token=token))
        assert any(event.get("type") == "task_done" for event in socket.sent)
    elif path == "/api/tasks":
        client = TestClient(main.app)
        response = client.post(
            "/api/tasks", json={"task": PUSH, "agent_id": agent.id}, headers=headers
        )
        assert response.status_code == 200, response.text
    else:
        client = TestClient(main.app)
        response = client.post("/api/federation/route", json={"task": PUSH}, headers=headers)
        assert response.status_code == 200, response.text
    # The change was not run, and the skill was found and bound on this path.
    assert pushed(dispatched) == []
    assert handed and "no one" in handed[-1].lower()
