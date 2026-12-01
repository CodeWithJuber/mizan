"""Coding workspace, phase 1: what the status bar and the answer's usage row read.

- a chat message may choose the effort of its run (``StreamChatMessage.effort``), which
  replaces the agent's own for that run only (FR-003);
- a top-level run returns its Katib record id, so the answer links to its record; a
  nested run does not (FR-004).
"""

from unittest.mock import MagicMock

import pytest

from agents import agent_settings
from security import katib


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    from agents.specialized import create_agent

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    return create_agent("general", name="Coder", wali=MagicMock(), izn=izn)


def _seeing_effort(agent, monkeypatch, seen):
    from providers import AGENT_EFFORT

    async def impl(task, context, *args, **kwargs):
        seen.append(AGENT_EFFORT.get())
        return {"success": True, "result": "done"}

    monkeypatch.setattr(agent, "_execute_impl", impl)


async def test_a_chosen_effort_replaces_the_agents_own_for_that_run(agent, monkeypatch):
    from providers import AGENT_EFFORT, requested_effort

    seen: list = []
    _seeing_effort(agent, monkeypatch, seen)
    agent_settings.apply(agent.config, agent_settings.merge({}, {"effort": "low"}))
    with requested_effort("max"):
        await agent.execute("build it")
    await agent.execute("build it again")  # the next message chose nothing
    assert seen == ["max", "low"]
    assert AGENT_EFFORT.get() is None  # nothing leaks past the run


async def test_a_chosen_effort_holds_for_the_runs_sub_agents_and_resets_after(agent, monkeypatch):
    """A sub-agent works for the message's run, so it thinks at the chosen effort too; the
    agent's own effort comes back once the run is over."""
    from agents.base import BaseAgent
    from agents.specialized import create_agent
    from providers import AGENT_EFFORT, requested_effort

    inner = create_agent("general", name="Helper", wali=MagicMock(), izn=agent.izn)
    agent_settings.apply(inner.config, agent_settings.merge({}, {"effort": "low"}))
    seen: dict = {}

    async def impl(self, task, context, *_args, **_kwargs):
        seen[self.name] = AGENT_EFFORT.get()
        if self.name == "Coder":
            await inner.execute("look at one file")
        return {"success": True, "result": "done"}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    with requested_effort("xhigh"):
        await agent.execute("build it")
    assert seen == {"Coder": "xhigh", "Helper": "xhigh"}
    await inner.execute("alone")
    assert seen["Helper"] == "low"  # its own effort, once no message chose one


async def test_no_chosen_effort_keeps_the_agents_and_a_bad_one_is_refused(agent, monkeypatch):
    from providers import requested_effort

    seen: list = []
    _seeing_effort(agent, monkeypatch, seen)
    with requested_effort(None):
        await agent.execute("build it")
    assert seen == [None]  # neither chosen nor set on the agent: the server default
    with pytest.raises(ValueError), requested_effort("turbo"):
        pass


def test_the_chat_request_accepts_only_known_efforts():
    from pydantic import ValidationError

    from api.main import StreamChatMessage

    assert StreamChatMessage(session_id="s1", content="hi", effort="xhigh").effort == "xhigh"
    assert StreamChatMessage(session_id="s1", content="hi").effort is None
    with pytest.raises(ValidationError):
        StreamChatMessage(session_id="s1", content="hi", effort="turbo")


async def test_a_top_level_run_returns_its_record_and_a_nested_run_does_not(agent, monkeypatch):
    from agents.base import BaseAgent
    from agents.specialized import create_agent
    from security.auth import TokenPayload, bind_principal, reset_principal

    inner = create_agent("general", name="Helper", wali=MagicMock(), izn=agent.izn)
    nested: dict = {}

    async def impl(self, task, context, *_args, **_kwargs):
        if self.name == "Coder":
            nested.update(await inner.execute("look at one file"))
        return {"success": True, "result": "All done.", "usage": {"model": "m"}}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    principal = bind_principal(TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t"))
    try:
        result = await agent.execute("build it", {"session_id": "chat-9"})
    finally:
        reset_principal(principal)
    assert katib.flush()
    [row] = katib.runs("alice")
    assert result["run_record"] == row["id"] and row["session"] == "chat-9"
    assert result["usage"]["run_record"] == row["id"]  # what the answer's usage row reads
    assert "run_record" not in nested


async def test_a_stateless_run_has_no_record(agent, monkeypatch):
    from agents.base import BaseAgent
    from memory import stateless
    from security.auth import TokenPayload, bind_principal, reset_principal

    async def impl(self, task, context, *_args, **_kwargs):
        return {"success": True, "result": "All done."}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    principal = bind_principal(TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t"))
    try:
        with stateless.bind():
            result = await agent.execute("build it", {"session_id": "chat-9"})
    finally:
        reset_principal(principal)
    assert "run_record" not in result
