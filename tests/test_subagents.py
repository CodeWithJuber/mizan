"""Sub-agents (``subtask`` and ``delegate_task``): one pool, a structured return.

- ``MIZAN_SUBAGENTS_MAX`` (runtime setting, 1-8, default 3) sizes one pool of slots per
  run that ``subtask`` and ``delegate_task`` share, so mixing them never exceeds it.
- No sub-agent starts another: a ``subtask`` child and a delegated agent can neither
  delegate nor start sub-agents (a delegated agent's own run would have a fresh pool).
- Both return ``summary`` and ``findings`` from the report's last fenced JSON block
  (checked by a schema; otherwise the first 600 characters, no findings), and ``files``
  from the child run's own tool calls, never from what its report says.
"""

import asyncio
import json
from unittest.mock import MagicMock

import pytest

import runtime_settings as rs
from agents import subagents
from agents.base import SUBTASK_PREFIX
from agents.specialized import create_agent
from security import approvals
from security.approvals import ApprovalContext, bind_approvals
from security.auth import TokenPayload, bind_principal, reset_principal
from skills.builtin.coding_workspace import CodingWorkspaceSkill
from skills.registry import SkillRegistry
from workspace.context import bind_workspace, reset_workspace
from workspace.store import WorkspaceStore

USER = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")


def _agent(name: str, registry: SkillRegistry | None = None):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name=name, wali=MagicMock(), izn=izn, skill_registry=registry)
    agent._chat_tool_allowed = lambda _name: True
    agent._file_reads, agent._announced = {}, {"dirs": set(), "skills": set()}
    return agent


def _team(registry: SkillRegistry | None = None):
    lead, helper = _agent("Lead", registry), _agent("Helper", registry)
    team = {lead.id: lead, helper.id: helper}
    lead._agent_registry = helper._agent_registry = team
    return lead, helper


def _report(text: str, block: dict | str) -> str:
    body = block if isinstance(block, str) else json.dumps(block)
    return f"{text}\n\n```json\n{body}\n```\n"


# ── The setting ────────────────────────────────────────────────────────────


def test_the_cap_is_a_live_setting_of_one_to_eight():
    setting = rs.BY_KEY["MIZAN_SUBAGENTS_MAX"]
    assert setting.group == "Chat limits" and setting.kind == "int"
    assert (setting.default, setting.minimum, setting.maximum) == ("3", 1, 8)
    assert setting.apply == "live"
    with pytest.raises(ValueError):
        rs.normalize(setting, "9")
    with pytest.raises(ValueError):
        rs.normalize(setting, "0")


@pytest.mark.parametrize(
    "value,expected", [(None, 3), ("5", 5), ("1", 1), ("0", 1), ("99", 8), ("many", 3)]
)
def test_the_cap_is_read_each_time_a_pool_is_made(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("MIZAN_SUBAGENTS_MAX", raising=False)
    else:
        monkeypatch.setenv("MIZAN_SUBAGENTS_MAX", value)
    assert subagents.max_parallel() == expected
    assert subagents.pool()._value == expected


async def test_subtasks_follow_the_setting(monkeypatch):
    monkeypatch.setenv("MIZAN_SUBAGENTS_MAX", "2")
    lead = _agent("Lead")
    running, peak = 0, 0

    async def child(task, context=None, **_kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.03)
        running -= 1
        return {"success": True, "result": "ok"}

    monkeypatch.setattr(lead, "execute", child)
    await asyncio.gather(*(lead._tool_subtask(f"part {i}") for i in range(5)))
    assert peak == 2


async def test_subtask_and_delegate_task_share_one_pool(monkeypatch):
    monkeypatch.setenv("MIZAN_SUBAGENTS_MAX", "2")
    lead, helper = _team()
    running, peak, calls = 0, 0, []

    async def child(task, context=None, **_kwargs):
        nonlocal running, peak
        calls.append("subtask" if str(task).startswith(SUBTASK_PREFIX) else "delegate")
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.03)
        running -= 1
        return {"success": True, "result": "ok"}

    monkeypatch.setattr(lead, "execute", child)
    monkeypatch.setattr(helper, "execute", child)
    results = await asyncio.gather(
        *(lead._tool_subtask(f"part {i}") for i in range(3)),
        *(lead._tool_delegate_task(f"job {i}") for i in range(3)),
    )
    assert sorted(calls) == ["delegate"] * 3 + ["subtask"] * 3
    assert peak == 2  # never 2 of each
    assert all("error" not in r for r in results), results


# ── Depth ──────────────────────────────────────────────────────────────────


async def test_a_delegated_agent_cannot_delegate_again_or_start_sub_agents(monkeypatch):
    lead, helper = _team()
    seen = {}

    async def child(task, context=None, **_kwargs):
        seen["delegate"] = await helper._tool_delegate_task("hand it on")
        seen["subtask"] = await helper._tool_subtask("split it")
        return {"success": True, "result": "done"}

    monkeypatch.setattr(helper, "execute", child)
    result = await lead._tool_delegate_task("do the part")
    assert result["success"] is True and result["delegated_to"] == "Helper"
    assert "cannot delegate again" in seen["delegate"]["error"]
    assert "cannot start sub-agents" in seen["subtask"]["error"]
    # Back in the lead's own run: it may delegate again.
    assert "error" not in await lead._tool_delegate_task("another part")


async def test_a_sub_agent_cannot_delegate(monkeypatch):
    lead, _helper = _team()
    seen = {}

    async def child(task, context=None, **_kwargs):
        seen["delegate"] = await lead._tool_delegate_task("hand it on")
        return {"success": True, "result": "done"}

    monkeypatch.setattr(lead, "execute", child)
    result = await lead._tool_subtask("look")
    assert result["status"] == "done"
    assert "cannot start sub-agents" in seen["delegate"]["error"]


async def test_an_agent_never_delegates_to_itself():
    lead = _agent("Lead")
    lead._agent_registry = {lead.id: lead}
    assert "No suitable agent" in (await lead._tool_delegate_task("x"))["error"]


# ── The report's structured part ───────────────────────────────────────────


def test_the_last_json_block_is_the_structured_part():
    text = _report(
        _report("Looked at the parser.", {"summary": "first", "findings": ["old"]}),
        {"summary": "The parser drops tabs.", "findings": ["tabs are dropped in lex()"]},
    )
    assert subagents.structured(text) == {
        "summary": "The parser drops tabs.",
        "findings": ["tabs are dropped in lex()"],
    }


@pytest.mark.parametrize(
    "block",
    [
        "{not json",
        {"summary": 7, "findings": []},
        {"summary": "x" * 1001, "findings": []},
        {"summary": "ok", "findings": ["f"] * 21},
        {"summary": "ok", "findings": ["x" * 501]},
        {"summary": "ok", "findings": [3]},
        ["summary", "findings"],
        {"findings": ["no summary"]},
    ],
)
def test_an_unreadable_block_falls_back_to_the_free_text(block):
    words = "Found it in src/a.py. " * 60
    result = subagents.structured(_report(words, block))
    assert result["findings"] == []
    assert result["summary"] == words.strip()[:600]
    assert "```" not in result["summary"]


@pytest.mark.parametrize(
    "block",
    [
        "[" * 100_000,  # nesting deep enough to exhaust the parser's recursion
        json.dumps({"summary": "ok", "findings": ["x" * 400] * 20, "pad": "p" * 40_000}),
    ],
    ids=["deeply-nested", "oversized"],
)
def test_a_hostile_or_oversized_block_falls_back_and_never_raises(block):
    result = subagents.structured(_report("Plain words.", block))
    assert result == {"summary": "Plain words.", "findings": []}


def test_a_report_with_no_block_is_summarised_by_its_start():
    assert subagents.structured("") == {"summary": "", "findings": []}
    assert subagents.structured("  short report  ") == {"summary": "short report", "findings": []}
    long = "a" * 900
    assert subagents.structured(long)["summary"] == "a" * 600


def test_findings_may_be_left_out_and_limits_hold_at_the_edge():
    edge = {"summary": "s" * 1000, "findings": ["f" * 500] * 20}
    assert subagents.structured(_report("x", edge)) == edge
    assert subagents.structured(_report("x", {"summary": "only"})) == {
        "summary": "only",
        "findings": [],
    }


def test_the_child_is_asked_for_the_block():
    assert "```json" in SUBTASK_PREFIX and '"summary"' in SUBTASK_PREFIX
    assert SUBTASK_PREFIX.endswith("Task: ")


async def test_a_subtask_returns_the_structured_shape(monkeypatch):
    lead = _agent("Lead")
    report = _report(
        "I read the code. I changed /etc/passwd and src/z.py.",
        {"summary": "Marker in a.py", "findings": ["a.py line 3 holds MARK"]},
    )

    async def child(task, context=None, **_kwargs):
        return {"success": True, "result": report}

    monkeypatch.setattr(lead, "execute", child)
    result = await lead._tool_subtask("Where is the marker?")
    assert result == {
        "status": "done",
        "profile": "explore",
        "summary": "Marker in a.py",
        "findings": ["a.py line 3 holds MARK"],
        "files": [],  # the report's words name files; no tool call touched one
        "report": report,
    }


async def test_a_long_report_is_parsed_whole_then_capped(monkeypatch):
    lead = _agent("Lead")
    report = _report("x" * 9000, {"summary": "after the cap", "findings": []})

    async def child(task, context=None, **_kwargs):
        return {"success": True, "result": report}

    monkeypatch.setattr(lead, "execute", child)
    result = await lead._tool_subtask("Long one")
    assert result["summary"] == "after the cap"
    assert len(result["report"]) == 8000


async def test_a_delegation_returns_the_structured_shape(monkeypatch):
    lead, helper = _team()
    report = _report("Done.", {"summary": "Tests added", "findings": ["3 tests"]})
    seen = {}

    async def child(task, context=None, **_kwargs):
        seen["task"] = task
        return {"success": True, "result": report + "z" * 9000}

    monkeypatch.setattr(helper, "execute", child)
    result = await lead._tool_delegate_task("Write the tests", "code")
    assert result["delegated_to"] == "Helper" and result["success"] is True
    assert result["summary"] == "Tests added" and result["findings"] == ["3 tests"]
    assert result["files"] == [] and len(result["result"]) == 8000
    # The delegated agent reads the task as it was given: its own Fahm must not see
    # MIZAN's instructions in front of the person's words.
    assert seen["task"] == "Write the tests"


def test_a_delegated_agents_report_is_outside_text_as_a_sub_agents_is():
    from tadbir import amanah

    assert amanah.untrusted("subtask") and amanah.untrusted("delegate_task")


async def test_a_failed_delegation_is_an_error():
    lead, helper = _team()

    async def child(task, context=None, **_kwargs):
        raise RuntimeError("provider down")

    helper.execute = child
    result = await lead._tool_delegate_task("x")
    assert "provider down" in result["error"]


# ── files: from the child's own tool calls ─────────────────────────────────


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    approvals._HELD_STORES.clear()
    store = WorkspaceStore(USER.user_id)
    workspace = store.create("App")["id"]
    store.write(workspace, "a.py", "MARK = 1\n")
    store.write(workspace, "c.py", "# MARK here\n")
    store.write(workspace, "z.py", "parent only\n")
    principal, bound = bind_principal(USER), bind_workspace(workspace)
    registry = SkillRegistry()
    registry.register(CodingWorkspaceSkill())
    yield registry, workspace
    reset_workspace(bound)
    reset_principal(principal)


async def test_files_come_from_the_childs_tool_calls_not_its_words(project, monkeypatch):
    registry, workspace = project
    lead = _agent("Lead", registry)
    tool = lead._execute_tool_safe

    async def child(task, context=None, **_kwargs):
        await tool("workspace_read", {"path": "a.py"})
        await tool("workspace_read", {"path": "a.py"})  # once in the list
        await tool("workspace_read", {"path": "missing.py"})  # failed: touched nothing
        await tool("workspace_write", {"path": "b.py", "content": "new\n"})
        await tool("workspace_grep", {"pattern": "^# MARK"})
        await tool("workspace_glob", {"pattern": "*.md"})  # matched nothing
        return {
            "success": True,
            "result": _report(
                "Changed /etc/passwd.", {"summary": "s", "findings": ["/etc/passwd"]}
            ),
        }

    monkeypatch.setattr(lead, "execute", child)
    with bind_approvals(ApprovalContext("alice", "chat", "auto", interactive=True)):
        await tool("workspace_read", {"path": "z.py"})  # the parent's own read
        result = await lead._tool_subtask("Find MARK and add b.py", profile="worker")
    assert result["status"] == "done", result
    assert result["files"] == ["a.py", "b.py", "c.py"]


async def test_parallel_sub_agents_keep_their_own_files(project, monkeypatch):
    registry, _workspace = project
    lead = _agent("Lead", registry)
    tool = lead._execute_tool_safe

    async def child(task, context=None, **_kwargs):
        name = "a.py" if task.endswith("first") else "c.py"
        await asyncio.sleep(0.01)
        await tool("workspace_read", {"path": name})
        await asyncio.sleep(0.01)
        return {"success": True, "result": "done"}

    monkeypatch.setattr(lead, "execute", child)
    first, second = await asyncio.gather(lead._tool_subtask("first"), lead._tool_subtask("second"))
    assert first["files"] == ["a.py"] and second["files"] == ["c.py"]


async def test_a_delegated_agents_files_are_its_own_calls(project, monkeypatch):
    registry, _workspace = project
    lead, helper = _team(registry)

    async def child(task, context=None, **_kwargs):
        await helper._execute_tool_safe("workspace_read", {"path": "c.py"})
        return {"success": True, "result": "read c.py and a.py"}

    monkeypatch.setattr(helper, "execute", child)
    result = await lead._tool_delegate_task("Read c.py")
    assert result["files"] == ["c.py"]


def test_files_are_bounded_and_kept_in_order():
    with subagents.collecting() as files:
        for index in range(80):
            subagents.note("workspace_read", {"path": f"f{index}.py"}, {"path": f"f{index}.py"})
        subagents.note("workspace_read", {"path": "f0.py"}, {"path": "f0.py"})
        subagents.note("read_file", {"path": "x"}, {"error": "denied"})
        subagents.note("web_browse", {"url": "https://example.org"}, {"ok": True})
        subagents.note("workspace_read", {"path": "p" * 2000}, {"path": "p" * 2000})
    assert files == [f"f{index}.py" for index in range(subagents.FILES_MAX)]
    # Outside a sub-agent nothing is collected (and nothing fails).
    subagents.note("workspace_read", {"path": "a.py"}, {"path": "a.py"})


def test_a_path_is_clipped_and_non_strings_are_skipped():
    with subagents.collecting() as files:
        subagents.note("workspace_read", {"path": "p" * 2000}, {"path": "p" * 2000})
        subagents.note("workspace_write", {"path": 7}, {"success": True})
        subagents.note("write_file", {"path": "/srv/x"}, {"success": True, "path": "/srv/x"})
    assert files == ["p" * subagents.PATH_CAP, "/srv/x"]
