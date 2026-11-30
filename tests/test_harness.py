"""Harness nudges in the model-driven agent loop (docs/harness.md).

Each is a note for the model, never a block, and each has its own setting, on by default:
budget warnings, build/verify guidance, the project's local context, diagnostics after an
edit, and long tool results kept whole behind a ``ref``. (PreCompletion is tested in
test_chat_reliability.py, the per-file edit loop in test_tawbah_loop.py and the reasoning
sandwich in test_reasoning_budget.py.)
"""

import asyncio
import json
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from agents import harness
from agents.provider_limits import run_clock, run_deadline
from agents.specialized import create_agent
from agents.tool_catalog import ToolCatalog
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from security.approvals import tool_category
from security.auth import TokenPayload, bind_principal, reset_principal
from workspace.context import bind_workspace, reset_workspace
from workspace.store import WorkspaceStore

OWNER = TokenPayload("owner", "owner", ["user"], 10**12, 0, "fixture")


class Recording(BaseLLMProvider):
    provider_name = "fixture"

    def __init__(self, script):
        self.script = list(script)
        self.requests: list[dict] = []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.requests.append(
            {"system": system, "messages": deepcopy(messages), "tools": deepcopy(tools)}
        )
        return self.script.pop(0)


def tool(n, name="workspace_edit", params=None):
    return LLMResponse(
        content=[
            ContentBlock(type="tool_use", id=f"c{n}", name=name, input=params or {"path": "a.py"})
        ],
        stop_reason="tool_use",
    )


def text(value):
    return LLMResponse(content=[ContentBlock(type="text", text=value)], stop_reason="end_turn")


def make_agent(script, **config):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Harness", wali=MagicMock(), izn=izn)
    agent.ai_model = "fixture-model"
    agent.ai_client = Recording(script)
    agent.config.update(config)
    return agent


async def loop(agent, results=None, schemas=None):
    async def run_tool(name, params):
        return (results or {}).get(name, {"ok": True, "path": params.get("path")})

    agent._execute_tool_safe = run_tool
    schemas = schemas or [
        {"name": "workspace_edit", "description": "d", "input_schema": {"type": "object"}}
    ]
    return [
        chunk
        async for chunk in agent._agentic_loop(
            "sys", [{"role": "user", "content": "fix it"}], schemas, False, "fix it"
        )
    ]


def user_texts(messages):
    return [m["content"] for m in messages if m["role"] == "user" and isinstance(m["content"], str)]


@pytest.fixture
def harness_on(monkeypatch):
    for key in harness.SETTINGS:
        monkeypatch.setenv(key, "on")


# ── Every item is a setting, on by default ────────────────────────────────


def test_every_nudge_is_a_registered_setting_on_by_default(monkeypatch):
    import runtime_settings

    registered = {setting.key: setting for setting in runtime_settings.SETTINGS}
    assert len(harness.SETTINGS) == 8
    for key in harness.SETTINGS:
        assert registered[key].default == "on"
        assert registered[key].choices == ("on", "off")
        monkeypatch.delenv(key, raising=False)
        assert harness.enabled(key)
        monkeypatch.setenv(key, "off")
        assert not harness.enabled(key)


# ── Budget warnings ───────────────────────────────────────────────────────


def test_budget_warnings_fire_once_each_at_half_three_quarters_and_nine_tenths():
    watch = harness.BudgetWatch(step_budget=10, started=0.0, deadline=6000.0)
    assert watch.note(4, 10.0) is None
    half = watch.note(5, 10.0)
    assert half is not None and half.startswith("[System: 50% of this run's budget is used")
    assert "(5 steps / 100 min left)" in half
    assert "finish the required work and verify it" in half
    assert watch.note(6, 20.0) is None  # 60%: nothing new
    assert "75%" in (watch.note(8, 20.0) or "")
    assert "90%" in (watch.note(9, 20.0) or "")
    assert watch.note(10, 20.0) is None  # each threshold once


def test_the_clock_counts_like_the_steps_and_a_jump_says_the_highest():
    watch = harness.BudgetWatch(step_budget=100, started=0.0, deadline=600.0)
    jumped = watch.note(1, 570.0)  # 95% of the time, 1% of the steps
    assert jumped is not None and "90%" in jumped and "(99 steps / 1 min left)" in jumped
    assert watch.note(2, 580.0) is None  # 50% and 75% were passed with it


def test_a_bound_run_clock_is_the_loops_deadline():
    assert run_deadline() is None
    with run_clock(120):
        deadline = run_deadline()
        assert deadline is not None and 119 < deadline - harness.now() <= 120
    assert run_deadline() is None


async def test_the_loop_warns_after_tool_results_and_never_between_a_call_and_its_result(
    harness_on, monkeypatch
):
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1), tool(2), tool(3), text("done")], max_steps=4)
    monkeypatch.setattr(agent.self_healer, "should_checkpoint", lambda turn, budget: False)
    await loop(agent, results={"workspace_edit": {"ok": True, "path": "a.py"}})
    last = agent.ai_client.requests[-1]["messages"]
    notes = [t for t in user_texts(last) if "of this run's budget is used" in t]
    assert [note.split("%")[0][-2:] for note in notes] == ["50", "75"]
    for index, message in enumerate(last):
        if message["role"] == "assistant" and any(
            getattr(b, "type", None) == "tool_use"
            or (isinstance(b, dict) and b.get("type") == "tool_use")
            for b in message["content"]
        ):
            following = last[index + 1]["content"]
            assert isinstance(following, list) and following[0]["type"] == "tool_result"


async def test_a_budget_note_joins_the_lawwama_checkpoint_of_the_same_turn(harness_on, monkeypatch):
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1), tool(2), text("done")], max_steps=4)
    monkeypatch.setattr(agent.self_healer, "should_checkpoint", lambda turn, budget: turn == 2)
    await loop(agent)
    last = agent.ai_client.requests[-1]["messages"]
    lawwama = [t for t in user_texts(last) if t.startswith("[Lawwama checkpoint")]
    assert len(lawwama) == 1 and "50% of this run's budget is used" in lawwama[0]
    assert not [t for t in user_texts(last) if t.startswith("[System: 50%")]


async def test_budget_warnings_can_be_turned_off(harness_on, monkeypatch):
    monkeypatch.setenv("MIZAN_BUDGET_WARNINGS", "off")
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1), tool(2), tool(3), text("done")], max_steps=4)
    await loop(agent)
    assert not any(
        "budget is used" in t for t in user_texts(agent.ai_client.requests[-1]["messages"])
    )


# ── Build/verify guidance in the system prompt of a project run ───────────


async def test_a_project_run_is_told_to_plan_build_verify_and_fix(
    harness_on, tmp_path, monkeypatch
):
    from agents.base import workspace_only

    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    agent = make_agent([])
    plain = await agent._build_system_prompt()
    assert "Your work will be checked by running it" not in plain
    with workspace_only("project-1"):
        coding = await agent._build_system_prompt()
    assert "Plan and discover" in coding and "Verify" in coding
    assert (
        "Your work will be checked by running it; use exactly the paths and names the request gives."
        in coding
    )
    selected = bind_workspace("project-1")
    try:
        assert "Your work will be checked by running it" in await agent._build_system_prompt()
        monkeypatch.setenv("MIZAN_BUILD_VERIFY", "off")
        assert "Your work will be checked by running it" not in await agent._build_system_prompt()
    finally:
        reset_workspace(selected)


async def test_the_system_prompt_stays_byte_stable_through_a_run(harness_on, monkeypatch):
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "on")
    agent = make_agent([tool(1), tool(2), text("draft"), text("final")], max_steps=4)
    await loop(agent)
    systems = {request["system"] for request in agent.ai_client.requests}
    assert len(agent.ai_client.requests) == 4 and len(systems) == 1


# ── LocalContext: the project, read once at the start of a project run ────


class Sandbox:
    """The project's sandbox: its live session (``session``), else one-shot runs."""

    def __init__(
        self,
        monkeypatch,
        stdout="node\npython3\nnpm\npip\n",
        exit_code=0,
        delay=0.0,
        session=True,
        timed_out=False,
    ):
        from workspace import execution, session_client

        self.calls: list[dict] = []
        self.stdout, self.exit_code, self.delay = stdout, exit_code, delay
        self.timed_out = timed_out
        self.cancelled = False

        async def answer(command, timeout_s, sandbox, apply=False):
            self.calls.append(
                {"command": command, "apply": apply, "timeout_s": timeout_s, "sandbox": sandbox}
            )
            try:
                if self.delay:
                    await asyncio.sleep(self.delay)  # the sync and the command, in the runner
            except asyncio.CancelledError:
                self.cancelled = True
                raise
            out = self.stdout(command) if callable(self.stdout) else self.stdout
            return {
                "stdout": out,
                "stderr": "",
                "exit_code": self.exit_code,
                "timed_out": self.timed_out,
            }

        async def running(user_id, project):
            return session

        async def execute(user_id, project, command, language, timeout_s):
            return await answer(command, timeout_s, "session")

        async def run_project(store, project, command, language, timeout_s, *, apply=True):
            return await answer(command, timeout_s, "isolated-docker", apply)

        monkeypatch.setattr(session_client, "running", running)
        monkeypatch.setattr(session_client, "execute", execute)
        monkeypatch.setattr(execution, "run_project", run_project)
        monkeypatch.setattr(execution, "configuration", lambda: ("https://runner", "t" * 40))


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    harness._TOOLS.clear()
    principal = bind_principal(OWNER)
    store = WorkspaceStore("owner")
    workspace = store.create("Shop")["id"]
    store.write(
        workspace,
        "package.json",
        json.dumps({"name": "shop", "scripts": {"test": "node --test", "build": "vite build"}}),
    )
    store.write(workspace, "src/app.js", "export const secret = 'not shown';\n")
    store.write(workspace, "tests/app.test.js", "import '../src/app.js';\n")
    store.write(workspace, "node_modules/left-pad/index.js", "module.exports = 1;\n")
    store.write(workspace, "requirements.txt", "# pinned\nrequests==2.33.0\n")
    store.write(
        workspace, "pyproject.toml", "[tool.pytest.ini_options]\n[tool.ruff]\nline-length = 100\n"
    )
    selected = bind_workspace(workspace)
    try:
        yield store, workspace
    finally:
        reset_workspace(selected)
        reset_principal(principal)


async def test_local_context_describes_the_project_as_fenced_data(harness_on, project, monkeypatch):
    store, workspace = project
    sandbox = Sandbox(monkeypatch, session=False)
    block = await harness.local_context("owner", workspace)
    assert block is not None
    assert block.startswith("[PROJECT CONTEXT") and "<<untrusted" in block
    assert "package.json" in block and "src/" in block and "src/app.js" in block
    assert "node_modules/" in block and "left-pad" not in block  # dependencies are not listed
    assert '"test": "node --test"' in block and "vite build" in block
    assert "tool.pytest" in block and "tool.ruff" in block and "requests==2.33.0" in block
    assert "npm test" in block and "pytest" in block and "workspace_verify" in block
    assert "node, python3, npm, pip" in block
    assert "not shown" not in block  # source files are named, never read in
    assert sandbox.calls and sandbox.calls[0]["apply"] is False  # the probe changes nothing
    # The probe runs once per project session.
    await harness.local_context("owner", workspace)
    assert len(sandbox.calls) == 1


async def test_without_a_runner_nothing_is_probed(harness_on, project, monkeypatch):
    from workspace import execution

    _store, workspace = project
    monkeypatch.setattr(execution, "configuration", lambda: ("", ""))

    async def never(*args, **kwargs):
        raise AssertionError("no runner: no probe")

    monkeypatch.setattr(execution, "run_project", never)
    block = await harness.local_context("owner", workspace)
    assert block is not None and "Sandbox tools: unknown" in block


async def test_a_large_tree_is_capped_at_about_sixty_entries(harness_on, project, monkeypatch):
    store, workspace = project
    Sandbox(monkeypatch)
    for index in range(80):
        store.write(workspace, f"pages/p{index:02d}.html", "<p></p>")
    block = await harness.local_context("owner", workspace) or ""
    listed = [line for line in block.splitlines() if line.startswith("  ")]
    assert len(listed) <= 60 and "more not listed" in block


async def test_the_project_run_gets_one_context_block_before_its_request(
    harness_on, project, monkeypatch
):
    _store, workspace = project
    Sandbox(monkeypatch)
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    agent = make_agent([text("Nothing to change")])
    await agent.execute("Fix the failing test in src/app.js")
    first = agent.ai_client.requests[0]
    blocks = [t for t in user_texts(first["messages"]) if t.startswith("[PROJECT CONTEXT")]
    assert len(blocks) == 1
    assert "package.json" not in first["system"]  # outside data never enters the system prompt
    position = first["messages"].index(
        next(m for m in first["messages"] if m["content"] == blocks[0])
    )
    assert position == len(first["messages"]) - 2  # just before the request itself
    monkeypatch.setenv("MIZAN_LOCAL_CONTEXT", "off")
    agent.ai_client = Recording([text("ok")])
    await agent.execute("Fix the failing test in src/app.js")
    assert not [
        t
        for t in user_texts(agent.ai_client.requests[0]["messages"])
        if t.startswith("[PROJECT CONTEXT")
    ]


async def test_a_conversational_message_in_a_project_chat_pays_for_no_context(
    harness_on, project, monkeypatch
):
    from agents.base import workspace_only

    _store, workspace = project
    sandbox = Sandbox(monkeypatch)
    agent = make_agent([])
    schemas = agent.get_tool_schemas()
    assert await agent._local_context("salaam, kaise ho?", schemas) is None
    assert not sandbox.calls  # nothing read, nothing probed
    assert await agent._local_context("Refactor the login form into a component", schemas)
    # What Fahm already read decides when it read anything.
    agent._understood = {"intent": "converse"}
    assert await agent._local_context("Refactor the login form into a component", schemas) is None
    agent._understood = {"intent": "edit_project"}
    assert await agent._local_context("ok", schemas)
    agent._understood = None
    with workspace_only(workspace):  # the coding hand-off always gets it
        assert await agent._local_context("salaam", schemas)


def test_the_coding_hand_off_can_follow_a_skill():
    from agents.base import WORKSPACE_AGENT_TOOLS

    assert "activate_skill" in WORKSPACE_AGENT_TOOLS
    assert "read_result" in WORKSPACE_AGENT_TOOLS


# ── Diagnostics after an edit, in the project's sandbox ───────────────────


async def test_a_python_edit_gets_ruffs_findings(harness_on, project, monkeypatch):
    store, workspace = project
    store.write(workspace, "app.py", "import os\n")
    sandbox = Sandbox(
        monkeypatch, stdout="app.py:1:8: F401 `os` imported but unused\n", exit_code=1
    )
    found = await harness.edit_diagnostics("owner", workspace, "app.py")
    assert found is not None and found["command"] == "ruff check"
    assert found["findings"] == 1 and "F401" in found["output"] and "<<untrusted" in found["output"]
    (call,) = sandbox.calls
    assert "ruff check --no-fix --no-cache --output-format concise" in call["command"]
    assert call["sandbox"] == "session"  # where workspace_run runs, never this host


async def test_javascript_is_checked_by_node_and_typescript_by_tsc_with_a_tsconfig(
    harness_on, project, monkeypatch
):
    store, workspace = project
    sandbox = Sandbox(monkeypatch, stdout="", exit_code=0)
    clean = await harness.edit_diagnostics("owner", workspace, "src/app.js")
    assert clean is not None and clean["findings"] == 0 and clean["command"] == "node --check"
    assert "node --check ./src/app.js" in sandbox.calls[-1]["command"]
    store.write(workspace, "src/view.ts", "export const n: number = 'x';\n")
    assert await harness.edit_diagnostics("owner", workspace, "src/view.ts") is None  # no tsconfig
    store.write(workspace, "tsconfig.json", "{}")
    sandbox.stdout = (
        "src/view.ts(1,14): error TS2322: Type 'string' is not assignable to type 'number'.\n"
        "src/other.ts(3,1): error TS1005: ';' expected.\n"
    )
    sandbox.exit_code = 2
    typed = await harness.edit_diagnostics("owner", workspace, "src/view.ts")
    assert typed is not None and typed["command"] == "tsc --noEmit"
    assert (
        typed["findings"] == 1 and "TS2322" in typed["output"] and "other.ts" not in typed["output"]
    )
    # tsc never writes a build-info file into the project, whatever the config (extends,
    # incremental, composite, tsBuildInfoFile): both are turned off on the command line.
    assert (
        "tsc --noEmit -p . --pretty false --incremental false --composite false"
        in (sandbox.calls[-1]["command"])
    )
    store.write(workspace, "tsconfig.json", '{"extends": "./base.json"}')
    assert await harness.edit_diagnostics("owner", workspace, "src/view.ts") is not None
    # A config tsc cannot read checks nothing: no finding is claimed for the file.
    sandbox.stdout = "error TS5083: Cannot read file '/workspace/base.json'.\n"
    sandbox.exit_code = 1
    assert await harness.edit_diagnostics("owner", workspace, "src/view.ts") is None


async def test_a_missing_tool_a_timed_out_check_or_no_runner_add_nothing(
    harness_on, project, monkeypatch
):
    from workspace import execution

    store, workspace = project
    store.write(workspace, "app.py", "x = 1\n")
    Sandbox(monkeypatch, stdout="", exit_code=127)
    assert await harness.edit_diagnostics("owner", workspace, "app.py") is None
    sandbox = Sandbox(monkeypatch, stdout="", exit_code=124, timed_out=True)
    assert await harness.edit_diagnostics("owner", workspace, "app.py") is None
    assert sandbox.calls[-1]["timeout_s"] == harness.DIAGNOSTIC_SECONDS  # the runner bounds it
    monkeypatch.setattr(execution, "configuration", lambda: ("", ""))
    assert await harness.edit_diagnostics("owner", workspace, "app.py") is None
    assert await harness.edit_diagnostics("owner", workspace, "notes.md") is None  # no checker


async def test_diagnostics_never_cancel_a_session_sync_in_progress(
    harness_on, project, monkeypatch
):
    store, workspace = project
    store.write(workspace, "app.py", "import os\n")
    sandbox = Sandbox(monkeypatch, stdout="app.py:1:8: F401 unused\n", exit_code=1, delay=0.2)
    monkeypatch.setattr(harness, "DIAGNOSTIC_SECONDS", 0.05)
    found = await harness.edit_diagnostics("owner", workspace, "app.py")
    # Slower than the old client-side bound, and still waited for: the command's own time
    # limit is the runner's, and a sync the session started is never cut off.
    assert found is not None and found["findings"] == 1
    assert not sandbox.cancelled


async def test_without_a_live_session_an_edit_starts_no_one_shot_run(
    harness_on, project, monkeypatch
):
    store, workspace = project
    store.write(workspace, "app.py", "x = 1\n")
    sandbox = Sandbox(monkeypatch, session=False)
    assert await harness.edit_diagnostics("owner", workspace, "app.py") is None
    assert not sandbox.calls


async def test_only_the_first_thirty_lines_are_kept(harness_on, project, monkeypatch):
    store, workspace = project
    store.write(workspace, "app.py", "x = 1\n")
    Sandbox(
        monkeypatch, stdout="".join(f"app.py:{n}:1: E1 bad\n" for n in range(1, 80)), exit_code=1
    )
    found = await harness.edit_diagnostics("owner", workspace, "app.py")
    assert found is not None and found["findings"] == 79
    assert found["output"].count("E1 bad") == 30


async def test_the_loop_adds_diagnostics_to_a_successful_edit_only(
    harness_on, project, monkeypatch
):
    store, workspace = project
    store.write(workspace, "a.py", "import os\n")
    sandbox = Sandbox(monkeypatch, stdout="a.py:1:8: F401 unused\n", exit_code=1)
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1), tool(2), text("done")])
    script = iter([{"path": "a.py", "diff": "+import os"}, {"error": "old_string not found"}])

    async def run_tool(name, params):
        return next(script)

    agent._execute_tool_safe = run_tool
    schemas = [{"name": "workspace_edit", "description": "d", "input_schema": {"type": "object"}}]
    _chunks = [
        c async for c in agent._agentic_loop("sys", [{"role": "user", "content": "x"}], schemas)
    ]
    first, second = [r["result"] for r in agent._last_tool_results]
    assert first["diagnostics"]["findings"] == 1
    assert "diagnostics" not in second
    assert len(sandbox.calls) == 1
    monkeypatch.setenv("MIZAN_EDIT_DIAGNOSTICS", "off")
    agent.ai_client = Recording([tool(3), text("done")])
    script = iter([{"path": "a.py", "diff": "+x"}])
    _chunks = [
        c async for c in agent._agentic_loop("sys", [{"role": "user", "content": "x"}], schemas)
    ]
    assert "diagnostics" not in agent._last_tool_results[0]["result"]
    assert len(sandbox.calls) == 1


# ── Tool-result offload: excerpts keep a ref to the whole result ──────────


def compactable(agent, turns=4, size=3000):
    agent.ai_client = Recording([])
    agent.ai_client.provider_name = "fixture"
    agent._model_limits = lambda: (2000, 500)
    messages = [{"role": "user", "content": "go"}]
    for n in range(turns):
        messages.append(
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": f"t{n}", "name": "bash", "input": {}}],
            }
        )
        body = json.dumps({"stdout": f"turn {n} " + "x" * size})
        messages.append(
            {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": body}],
            }
        )
    return messages


async def test_an_excerpted_result_keeps_a_ref_that_reads_it_whole(harness_on):
    agent = make_agent([])
    agent._result_store = harness.ResultStore()
    messages = compactable(agent)
    original = messages[2]["content"][0]["content"]
    agent._compact_run_messages(messages)
    excerpt = json.loads(messages[2]["content"][0]["content"])
    assert excerpt["compacted"] is True and excerpt["ref"]
    whole = await agent._tool_read_result(excerpt["ref"])
    assert whole["content"] == original and whole["total_characters"] == len(original)
    part = await agent._tool_read_result(excerpt["ref"], start=10, length=20)
    assert part["content"] == original[10:30] and part["start"] == 10
    assert "error" in await agent._tool_read_result("r999")
    # The last two tool turns stay whole; an excerpt is never excerpted again.
    assert messages[-1]["content"][0]["content"].startswith('{"stdout"')
    agent._compact_run_messages(messages)
    assert json.loads(messages[2]["content"][0]["content"]) == excerpt


def test_with_offload_off_excerpts_carry_no_ref(harness_on, monkeypatch):
    monkeypatch.setenv("MIZAN_RESULT_OFFLOAD", "off")
    agent = make_agent([])
    messages = compactable(agent)
    agent._compact_run_messages(messages)
    assert "ref" not in json.loads(messages[2]["content"][0]["content"])


def test_read_result_is_a_discoverable_read_never_pinned(harness_on, monkeypatch, tmp_path):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    agent = make_agent([])
    assert tool_category("read_result") == "read"
    schemas = agent.get_tool_schemas()
    assert "read_result" in {s["name"] for s in schemas}
    catalog = ToolCatalog(schemas, "2+2? Reply in English in one line. No tools.")
    assert [s["name"] for s in catalog.schemas()] == ["mizan_discover_tools"]
    assert catalog.discover({"names": ["read_result"]})["loaded_for_next_turn"] == ["read_result"]
    monkeypatch.setenv("MIZAN_RESULT_OFFLOAD", "off")
    assert "read_result" not in {s["name"] for s in agent.get_tool_schemas()}


async def test_a_re_read_result_reaches_the_model_fenced_as_data(harness_on, monkeypatch):
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1, "read_result", {"ref": "r1"}), text("done")])
    agent._result_store = harness.ResultStore()
    await loop(
        agent,
        results={"read_result": {"ref": "r1", "content": "old output"}},
        schemas=[{"name": "read_result", "description": "d", "input_schema": {"type": "object"}}],
    )
    (result,) = [
        part["content"]
        for m in agent.ai_client.requests[-1]["messages"]
        if m["role"] == "user" and isinstance(m["content"], list)
        for part in m["content"]
    ]
    assert result.startswith("<<untrusted") and "old output" in result


async def test_read_result_returns_the_middle_of_a_long_log_the_model_never_saw(
    harness_on, monkeypatch
):
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    monkeypatch.setenv("MIZAN_BUDGET_WARNINGS", "off")
    log = "".join(f"line {n:05d} of the build output\n" for n in range(7000))  # ~220k chars
    assert len(log) > 200_000
    # A key-shaped value built at run time, so no commit holds one a secret scanner would flag.
    secret = "sk-ant-api03-" + "".join(chr(65 + (n * 7) % 26) + str(n % 10) for n in range(32))
    middle = log[: len(log) // 2] + f"API_KEY={secret}\n" + log[len(log) // 2 :]
    reread = {"ref": "r1", "start": 110_000, "length": 3000}
    agent = make_agent(
        [
            tool(1, "bash", {"command": "make"}),
            tool(2, "bash", {"command": "ls"}),
            tool(3, "bash", {"command": "ls"}),
            tool(4, "read_result", reread),
            text("done"),
        ]
    )
    agent._model_limits = lambda: (8000, 500)  # a small window: older results are excerpted
    real = agent._execute_tool_safe
    calls = iter([{"stdout": middle, "exit_code": 0}, {"stdout": "a"}, {"stdout": "b"}])

    async def run_tool(name, params):
        if name == "read_result":
            return await real(name, params)
        return next(calls)

    agent._execute_tool_safe = run_tool
    schemas = [
        {"name": name, "description": "d", "input_schema": {"type": "object"}}
        for name in ("bash", "read_result")
    ]
    async for _chunk in agent._agentic_loop(
        "sys", [{"role": "user", "content": "build"}], schemas, False, "build"
    ):
        pass
    messages = agent.ai_client.requests[-1]["messages"]
    results = [
        part["content"]
        for m in messages
        if m["role"] == "user" and isinstance(m["content"], list)
        for part in m["content"]
    ]
    # Kept by ref the moment it arrived (Siyaq's stub names it), never excerpted again.
    note = json.loads(results[0].split("\n", 1)[0])
    assert note["ref"] == "r1" and "read_result" in note["more"]
    assert "compacted" not in results[0]
    reread_text = results[-1]
    assert reread_text.startswith("<<untrusted")  # fenced as data on read
    body = json.loads(reread_text.split("\n", 1)[1].rsplit("\n", 1)[0])
    assert body["total_characters"] > 200_000  # the whole result, not the clipped 20k
    assert body["start"] == 110_000 and body["length"] == 3000
    assert "line 03" in body["content"] or "line 04" in body["content"]  # its middle
    whole = agent._result_store.read("r1", 0, 10**9)
    assert secret not in json.dumps(agent._result_store.read("r1", 100_000, 16_000))
    assert whole["more"] is True and whole["length"] <= harness.ResultStore.MAX_LENGTH


def test_the_store_caps_each_result_and_the_run_and_drops_the_oldest(harness_on, monkeypatch):
    monkeypatch.setattr(harness.ResultStore, "ENTRY_CHARS", 1000)
    monkeypatch.setattr(harness.ResultStore, "TOTAL_CHARS", 2500)
    store = harness.ResultStore()
    for n in range(3):
        store.hold(f"t{n}", {"stdout": str(n) * 5000})
    assert store.read(store.keep("clipped 0", "t0"))["content"] == "clipped 0"  # t0 evicted
    ref = store.keep("clipped 2", "t2")
    kept = store.read(ref, 0, 5000)
    assert kept["total_characters"] > 5000 and kept["length"] == 1000  # capped per entry
    assert kept["kept_characters"] == 1000
    assert len(store._entries) <= 3


@pytest.mark.parametrize(("size", "kept"), [(3_000, 0), (50_000, 1)])
async def test_claude_runs_hold_nothing_they_compact_on_the_server(
    harness_on, monkeypatch, size, kept
):
    """Claude runs hold no result in case it is excerpted (the server compacts); only a
    result too long for the window is kept, by Siyaq's ref (agents/siyaq.py)."""
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
    agent = make_agent([tool(1, "bash", {"command": "make"}), text("done")])
    agent.ai_client.provider_name = "anthropic"

    async def run_tool(name, params):
        return {"stdout": "x" * size}

    agent._execute_tool_safe = run_tool
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    async for _chunk in agent._agentic_loop("sys", [{"role": "user", "content": "go"}], schemas):
        pass
    assert len(agent._result_store._entries) == kept
    assert not any(key.startswith("held:") for key in agent._result_store._entries)
