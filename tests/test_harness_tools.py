"""Tools (Harness Engineering port, phase 3).

- A model's tool arguments are checked against the tool's own schema before it runs:
  harmless drift is repaired, anything else is told back and nothing runs.
- A model reads a project file before changing it, and again when it changed since.
- Edits keep a file's CRLF line endings, say which lines come closest when the text is
  not found, and only a weak-tier (local) model gets the fuzzy fallback.
- Search skips symlinks, special files and dependency folders instead of failing.
- One turn's reads run together; each call that may change something runs alone.
"""

import asyncio
import os
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from agents.base import _model_directed
from agents.specialized import create_agent
from agents.tool_args import check, problem
from providers import weak_tier
from security import approvals
from security.auth import TokenPayload, bind_principal, reset_principal
from skills.builtin.coding_workspace import CodingWorkspaceSkill
from skills.registry import SkillRegistry
from workspace.context import bind_workspace, reset_workspace
from workspace.store import FUZZY_EDITS, WorkspaceStore, replaced

USER = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
STR, INT, BOOL = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def schema(required, **props):
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


# ── Arguments ──────────────────────────────────────────────────────────────


def test_arguments_are_checked_and_harmless_drift_repaired():
    sch = schema(["n", "s"], n=INT, s=STR, b=BOOL, k={"type": "string", "enum": ["a", "b"]})
    value, errors = check(sch, {"n": "42", "s": 7, "b": "TRUE", "k": "a"})
    assert (value, errors) == ({"n": 42, "s": "7", "b": True, "k": "a"}, [])
    assert check(sch, {"n": 1.0, "s": "x"})[0]["n"] == 1
    errors = check(sch, {"n": "x", "k": "z", "zz": 1})[1]
    assert sorted(errors) == [
        "args.k: must be one of ['a', 'b']",
        "args.n: expected an integer",
        "args.s: required",
        "args.zz: unknown argument",
    ]
    # Unknown arguments are an error only where the schema closes its properties.
    assert check({"type": "object", "properties": {}}, {"extra": 1}) == ({"extra": 1}, [])
    # Outside the subset: passes through unchecked.
    assert check({"anyOf": []}, 5) == (5, [])
    # A nullable type and a list of types.
    assert check({"type": ["string", "null"]}, None) == (None, [])
    assert check({"type": ["integer", "null"]}, "3") == (3, [])
    assert check({"type": "array", "items": INT}, ["1", 2]) == ([1, 2], [])
    assert "args[1]: expected an integer" in check({"type": "array", "items": INT}, [1, "x"])[1]
    told = problem(["args.s: required"])
    assert "Nothing ran" in told["error"] and told["invalid_arguments"] == ["args.s: required"]


class Scripted:
    provider_name = "fake"
    supports_tools = True

    def __init__(self, script):
        self.script = list(script)

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        return self.script.pop(0)


async def test_wrong_arguments_never_reach_the_tool():
    from providers import ContentBlock, LLMResponse

    def use(n, **args):
        return LLMResponse(
            content=[ContentBlock(type="tool_use", id=f"c{n}", name="count", input=args)],
            stop_reason="tool_use",
        )

    done = LLMResponse(content=[ContentBlock(type="text", text="ok")], stop_reason="end_turn")
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Args", wali=MagicMock(), izn=izn)
    agent.ai_client = Scripted([use(1, times="x"), use(2, times="3"), done])
    ran = []

    async def tool(name, params):
        ran.append(params)
        return {"ok": True}

    agent._execute_tool_safe = tool
    schemas = [{"name": "count", "description": "d", "input_schema": schema(["times"], times=INT)}]
    async for _chunk in agent._agentic_loop("sys", [{"role": "user", "content": "x"}], schemas):
        pass
    assert ran == [{"times": 3}]  # the first call never ran; the second was repaired


# ── Edits ──────────────────────────────────────────────────────────────────


def test_crlf_files_keep_their_line_endings():
    after, count = replaced("alpha\r\nbeta\r\ngamma\r\n", "alpha\nbeta", "alpha\nBETA")
    assert (after, count) == ("alpha\r\nBETA\r\ngamma\r\n", 1)


def test_text_not_found_names_the_closest_lines():
    with pytest.raises(HTTPException) as missing:
        replaced("def a():\n    return 1\n", "    retrun 1", "    return 2")
    assert missing.value.status_code == 404
    assert "Closest lines in the file: return 1" in missing.value.detail


def test_only_a_weak_model_gets_the_fuzzy_fallback():
    source = (
        "class A:\n    def run(self):\n        x = compute(1)\n        return x\n\n"
        "    def stop(self):\n        pass\n"
    )
    quoted = "def run(self):\n    x = compute(1)\n    return x"
    wanted = "def run(self):\n    x = compute(2)\n    return x + 1"
    with pytest.raises(HTTPException):
        replaced(source, quoted, wanted)  # a frontier model: exact text only
    token = FUZZY_EDITS.set(True)
    try:
        # Wrong indentation: the replacement is re-indented to fit.
        after, _ = replaced(source, quoted, wanted)
        assert after == source.replace("compute(1)", "compute(2)").replace(
            "return x\n", "return x + 1\n"
        )
        # A near miss finds the one similar block.
        after, _ = replaced(
            source,
            "    def stop(self) -> None:\n        pass",
            "    def stop(self):\n        return None",
        )
        assert "    def stop(self):\n        return None\n" in after
        # Ambiguity is refused, never guessed.
        with pytest.raises(HTTPException) as twice:
            replaced("\ta = 1\n  a = 1\n", "    a = 1", "a = 2")
        assert twice.value.status_code == 409
        with pytest.raises(HTTPException) as unrelated:
            replaced(source, "completely unrelated text here", "x")
        assert "no single block is similar enough" in unrelated.value.detail
    finally:
        FUZZY_EDITS.reset(token)


def test_local_models_are_the_weak_tier():
    assert weak_tier(SimpleNamespace(provider_name="ollama"))
    assert weak_tier(SimpleNamespace(provider_name="mizan-owned"))
    assert not weak_tier(SimpleNamespace(provider_name="anthropic"))
    assert not weak_tier(None)


# ── The project ────────────────────────────────────────────────────────────


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    approvals._HELD_STORES.clear()
    store = WorkspaceStore(USER.user_id)
    workspace = store.create("App")["id"]
    store.write(workspace, "src/a.py", "import os\nTODO = 1\n")
    store.write(workspace, "src/b.txt", "TODO later\n")
    store.write(workspace, "node_modules/x/i.js", "TODO hidden\n")
    return store, workspace


def test_search_skips_dependencies_and_links_instead_of_failing(project, tmp_path):
    store, workspace = project
    files = store.project(workspace) / "files"
    os.symlink("/etc/hostname", files / "src" / "leak.txt")  # a link out of the project
    found = store.grep(workspace, "TODO")
    assert [m["path"] for m in found["matches"]] == ["src/a.py", "src/b.txt"]
    assert [f["path"] for f in store.glob(workspace, "**/*.py")["files"]] == ["src/a.py"]
    # A pattern that names the folder searches it.
    assert store.glob(workspace, "node_modules/**")["total"] == 1
    assert "leak.txt" not in str(store.glob(workspace, "**"))


@pytest.fixture
def agent(project):
    store, workspace = project
    registry = SkillRegistry()
    registry.register(CodingWorkspaceSkill())
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent(
        "general", name="Katib", wali=MagicMock(), izn=izn, skill_registry=registry
    )
    agent._chat_tool_allowed = lambda name: True
    agent._file_reads = {}
    principal, bound = bind_principal(USER), bind_workspace(workspace)
    yield agent, store, workspace
    reset_workspace(bound)
    reset_principal(principal)


async def as_model(agent, tool, params):
    token = _model_directed.set(True)
    try:
        return await agent._execute_tool_safe(tool, params)
    finally:
        _model_directed.reset(token)


async def test_a_model_reads_a_file_before_changing_it(agent):
    agent, store, workspace = agent
    edit = {
        "workspace_id": workspace,
        "path": "src/a.py",
        "old_string": "TODO = 1",
        "new_string": "TODO = 2",
    }
    refused = await as_model(agent, "workspace_edit", edit)
    assert refused["read_first"] and "Read src/a.py" in refused["error"]
    assert "TODO = 1" in store.read(workspace, "src/a.py")["content"]
    await as_model(agent, "workspace_read", {"workspace_id": workspace, "path": "src/a.py"})
    edited = await as_model(agent, "workspace_edit", edit)
    assert "error" not in edited
    # Its own change counts as seen: it may change the file again without re-reading.
    again = dict(edit, old_string="TODO = 2", new_string="TODO = 3")
    assert "error" not in await as_model(agent, "workspace_edit", again)
    # Changed by someone else since: read it again first.
    store.write(workspace, "src/a.py", "import os\nTODO = 9\n")
    stale = await as_model(agent, "workspace_edit", dict(edit, old_string="TODO = 9"))
    assert stale["read_first"] and "changed since you read it" in stale["error"]
    # A new file needs no read; MIZAN's own (not model-chosen) changes are not held to it.
    new = {"workspace_id": workspace, "path": "src/new.py", "content": "x = 1\n"}
    assert "error" not in await as_model(agent, "workspace_write", new)
    own = {"workspace_id": workspace, "path": "src/b.txt", "content": "done\n"}
    assert "error" not in await agent._execute_tool_safe("workspace_write", own)


# ── Batches ────────────────────────────────────────────────────────────────


async def test_reads_run_together_and_each_change_runs_alone(agent):
    agent, _store, _workspace = agent
    order = []

    async def dispatch(block):
        order.append(("start", block.id))
        await asyncio.sleep(0.05)
        order.append(("end", block.id))
        return block.id

    def block(name, call_id):
        return SimpleNamespace(name=name, id=call_id, input={"path": "src/a.py"})

    blocks = [
        block("workspace_read", "a"),
        block("workspace_grep", "b"),
        block("workspace_write", "w"),
        block("workspace_read", "c"),
    ]
    started = time.monotonic()
    results = await agent._run_batch(blocks, dispatch)
    assert results == ["a", "b", "w", "c"]  # the order the model asked
    at = order.index
    assert at(("start", "b")) < at(("end", "a"))  # the two reads overlapped
    assert max(at(("end", "a")), at(("end", "b"))) < at(("start", "w"))  # the write waits
    assert at(("end", "w")) < at(("start", "c"))  # and finishes before the next read
    assert time.monotonic() - started < 0.19  # 4 × 0.05 one by one would be 0.2


def test_what_may_run_beside_other_reads(agent):
    agent, _store, _workspace = agent
    assert agent._parallel_read("workspace_read", {"path": "a"})
    assert not agent._parallel_read("workspace_write", {"path": "a"})
    assert not agent._parallel_read("mizan_discover_tools", {})  # changes what is offered
    assert not agent._parallel_read("http_get", {"url": "https://x"})  # may carry data out
    assert not agent._parallel_read("mcp__github__list_issues", {})  # may ask its owner
    assert agent._parallel_read("workspace_run", {"command": "git status"})
    assert not agent._parallel_read("workspace_run", {"command": "npm install"})
