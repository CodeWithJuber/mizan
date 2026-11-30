"""Human-in-the-loop controls: Waqf (the kill switch and its circuit breaker), a Deny's
reason reaching the agent, approval fatigue, held actions that expire visibly and remind
their owner, and dual control (the owner and a different administrator)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from agents.events import bind_event_sink
from agents.specialized import create_agent
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from security import waqf
from security.approvals import (
    ApprovalBroker,
    ApprovalContext,
    HeldActions,
    bind_approvals,
    broker,
    request_decision,
)
from security.auth import TokenPayload, bind_principal, reset_principal


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    waqf.reset()
    yield tmp_path
    waqf.reset()


# ── Waqf ────────────────────────────────────────────────────────────────────


def test_each_scope_stops_only_what_it_names():
    assert waqf.check("alice", "coder") is None
    one = waqf.pause("user", "alice", "too many runs", "admin")
    assert waqf.check("alice", "coder")["id"] == one["id"]
    assert waqf.check("bob", "coder") is None
    waqf.pause("agent", "coder", "broken prompt", "admin")
    assert waqf.check("bob", "coder")["scope"] == "agent"
    assert waqf.check("bob", "writer") is None
    waqf.pause("own_unattended", "bob", "away", "bob")
    assert waqf.check("bob", "writer") is None  # bob's chat still works
    assert waqf.check("bob", "writer", unattended=True)["scope"] == "own_unattended"
    everything = waqf.pause("all", "", "incident", "admin")
    assert waqf.check("carol", "x")["id"] == everything["id"]


def test_only_a_person_resumes_and_people_lift_only_their_own(data):
    own = waqf.pause("own_unattended", "bob", "away", "bob")
    admins = waqf.pause("user", "bob", "review", "admin")
    assert waqf.resume(admins["id"], "bob", owner_only="bob") is None
    assert waqf.resume(own["id"], "bob", owner_only="bob")["id"] == own["id"]
    assert waqf.resume(admins["id"], "admin")["scope"] == "user"
    assert waqf.pauses() == []


@pytest.mark.parametrize("broken", ["{not json", "null", "5", "{}", '[{"scope": "nope"}]'])
def test_an_unreadable_pause_list_pauses_everything(data, broken):
    (data / "waqf.json").write_text(broken)
    assert waqf.check("anyone", "any")["scope"] == "all"
    assert not waqf.readable()


def test_a_broken_list_is_never_overwritten_by_a_new_pause(data):
    (data / "waqf.json").write_text("garbage")
    with pytest.raises(ValueError):
        waqf.pause("user", "bob", "x", "admin")
    assert waqf.check("alice", "any")["id"] == "unreadable"  # still everything
    fixed = waqf.repair("admin")
    assert waqf.readable() and waqf.check("alice", "any")["id"] == fixed["id"]
    waqf.resume(fixed["id"], "admin")
    assert waqf.check("alice", "any") is None


def test_the_breaker_pauses_only_that_persons_copy():
    for _ in range(9):
        assert waqf.record_outcome("alice", "coder", True) is None
    for _ in range(10):
        waqf.record_outcome("alice", "coder", False)
    assert waqf.check("alice", "coder") is None  # 9 of 20 failed: not yet
    tripped = waqf.record_outcome("alice", "coder", True)
    assert tripped["auto"] and tripped["scope"] == "user_agent"
    assert "10 of its last 20" in tripped["reason"]
    assert waqf.check("alice", "coder") is not None
    assert waqf.check("bob", "coder") is None  # alice's failures never stop bob
    # alice may resume her own copy after looking; the count starts again.
    assert waqf.resume(tripped["id"], "alice", owner_only="bob") is None
    assert waqf.resume(tripped["id"], "alice", owner_only="alice")["id"] == tripped["id"]
    assert waqf.record_outcome("alice", "coder", True) is None


def test_limits_and_people_are_not_failures():
    assert not waqf.failed({"success": True})
    assert not waqf.failed({"success": False, "error_code": "budget_exhausted"})
    assert not waqf.failed({"success": False, "error_code": "paused"})
    assert waqf.failed({"success": False, "error_code": "provider_unavailable"})


class Scripted(BaseLLMProvider):
    provider_name = "fake"

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.calls += 1
        return self.script.pop(0)


def tool_call(n):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=f"c{n}", name="bash", input={"command": "ls"})],
        stop_reason="tool_use",
    )


def agent_with(script):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Pausable", wali=MagicMock(), izn=izn)
    agent.ai_model = "m"
    agent.ai_client = Scripted(script)
    return agent


async def test_a_paused_run_is_refused_before_it_starts():
    agent = agent_with([])
    waqf.pause("agent", agent._waqf_agent(), "under review", "admin")
    result = await agent.execute("hello")
    assert result["success"] is False and result["error_code"] == "paused"
    assert "under review" in result["error"] and agent.ai_client.calls == 0


async def test_a_running_run_stops_before_its_next_step_without_spending():
    agent = agent_with([tool_call(1), tool_call(2), tool_call(3)])
    ran = []

    async def tool(name, params):
        ran.append(name)
        waqf.pause("all", "", "incident", "admin")  # an admin pulls the switch mid-run
        return {"stdout": "a.txt", "exit_code": 0}

    agent._execute_tool_safe = tool
    agent._paused = None
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    chunks = [
        c
        async for c in agent._agentic_loop(
            "sys", [{"role": "user", "content": "go"}], schemas, False, "go"
        )
    ]
    assert ran == ["bash"] and agent.ai_client.calls == 1  # no model call after the pause
    assert "MIZAN is paused by an administrator: incident" in "".join(chunks)


async def test_every_tool_call_checks_the_switch():
    agent = agent_with([])
    agent._paused = None
    waqf.pause("all", "", "incident", "admin")
    result = await agent._execute_tool_safe("bash", {"command": "ls"})
    assert result["paused"] is True and agent._paused["scope"] == "all"


# ── Approvals: a Deny's reason, fatigue ─────────────────────────────────────


async def test_a_deny_carries_the_persons_reason():
    events = []

    async def sink(kind, payload):
        events.append((kind, payload))
        if kind == "approval_request":
            broker.resolve("u", payload["approval_id"], "deny", "  use the staging   database ")

    with bind_event_sink(sink):
        decision, said = await request_decision(ApprovalContext("u", "s", "ask"), "bash", {})
    assert (decision, said) == ("deny", "use the staging database")


async def test_the_agent_reads_the_reason(monkeypatch):
    from agents import base

    async def deny(*args, **kwargs):
        return "deny", "not on Fridays"

    monkeypatch.setattr(base, "request_decision", deny)
    agent = agent_with([])
    agent._paused = None
    with bind_approvals(ApprovalContext("u", "s", "ask", interactive=True)):
        result = await agent._execute_tool_checked("bash", {"command": "touch x"})
    assert result["declined"] and result["reason"] == "not on Fridays"
    assert result["error"].endswith("Their reason: not on Fridays")


async def test_fast_allows_in_a_row_are_noticed():
    fresh = ApprovalBroker()
    context = ApprovalContext("u", "s", "ask")
    for _ in range(10):
        approval_id, _future = fresh.open(context, "bash")
        assert fresh.resolve("u", approval_id, "allow")
    assert fresh.quick_allows("u") == 10
    approval_id, _future = fresh.open(context, "bash")
    fresh.resolve("u", approval_id, "deny")
    assert fresh.quick_allows("u") == 0


# ── Held actions: expiry, reminders, dual control ───────────────────────────


def held(store, owner="alice", needs=1, tool="bash"):
    return store.hold(ApprovalContext(owner, "s", "ask", deferred=True, origin="watcher:1"),
                      tool, {"command": "deploy"}, "why", needs=needs)  # fmt: skip


def age(store, held_id, hours):
    with store._connect() as conn:
        created = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
        expires = (datetime.now(UTC) - timedelta(hours=hours) + timedelta(hours=24)).isoformat()
        conn.execute(
            "UPDATE held SET created = ?, expires = ? WHERE id = ?", (created, expires, held_id)
        )


def test_an_expired_action_is_kept_and_listed(data):
    store = HeldActions(str(data / "held.db"))
    old = held(store)
    fresh = held(store)
    age(store, old, 25)
    assert [item["id"] for item in store.pending("alice")] == [fresh]
    [gone] = store.expired("alice")
    assert gone["id"] == old and gone["status"] == "expired"
    assert store.claim("alice", old, "allow") is None
    assert store.backlog("alice")["pending"] == 1


def test_owners_are_reminded_once_at_half_time(data):
    store = HeldActions(str(data / "held.db"))
    waiting = held(store)
    held(store, owner="bob")
    age(store, waiting, 13)
    assert store.due_reminders() == {"alice": [waiting]}
    assert store.due_reminders() == {"alice": [waiting]}  # not sent yet: asked again
    store.reminded([waiting])
    assert store.due_reminders() == {}


def test_a_deny_reason_is_kept(data):
    store = HeldActions(str(data / "held.db"))
    item = held(store)
    denied = store.claim("alice", item, "deny", reason="wrong server")
    assert denied["status"] == "denied"
    with store._connect() as conn:
        assert conn.execute("SELECT denied_reason FROM held").fetchone()[0] == "wrong server"


def test_dual_control_needs_the_owner_and_another_person(data):
    store = HeldActions(str(data / "held.db"))
    item = held(store, needs=2)
    assert store.claim("alice", item, "allow", checker="alice") is None  # maker ≠ checker
    first = store.claim("alice", item, "allow")
    assert first["status"] == "waiting"
    assert store.claim("alice", item, "allow") is None  # the owner's side is given
    assert [h["id"] for h in store.checks("admin")] == [item]
    assert store.checks("alice") == []  # never asked to check their own
    second = store.claim("", item, "allow", checker="admin")
    assert second["status"] == "allowed"
    assert {a["role"] for a in second["approvals"]} == {"owner", "checker"}


def test_either_person_can_refuse_a_dual_action(data):
    store = HeldActions(str(data / "held.db"))
    item = held(store, needs=2)
    assert store.claim("", item, "deny", checker="admin", reason="no")["status"] == "denied"
    assert store.claim("alice", item, "allow") is None


async def test_a_dual_control_tool_is_held_for_two(monkeypatch):
    monkeypatch.setenv("MIZAN_DUAL_CONTROL_TOOLS", "bash")
    agent = agent_with([])
    agent._paused = None
    user = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t")
    principal = bind_principal(user)
    try:
        with bind_approvals(ApprovalContext("alice", "s", "auto", interactive=True)):
            result = await agent._execute_tool_checked("bash", {"command": "deploy"})
        assert result["dual_control"] and result["held_for_approval"]
        result = await agent._execute_tool_checked("bash", {"command": "deploy"})
        assert result["approval_required"]  # no one to ask
    finally:
        reset_principal(principal)


async def test_decisions_through_the_api_wait_for_both(monkeypatch, data):
    from api import main
    from security import approvals

    monkeypatch.setattr(approvals, "_HELD_STORES", {})
    store = approvals.held_store()
    item = held(store, needs=2)
    owner = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t")
    admin = TokenPayload("root", "Root", ["admin"], 9999999999, 0, "t")
    waiting = await main._decide_held(owner, item, "allow")
    assert waiting == {"held_id": item, "status": "waiting", "waiting_for": "an administrator"}
    denied = await main._decide_held(admin, item, "deny", checker=True, reason="not today")
    assert denied["status"] == "denied"
    done = json.loads(store._run("SELECT result FROM held")[0]["result"])
    assert done == {"declined": True, "reason": "not today"}
    await asyncio.sleep(0)
