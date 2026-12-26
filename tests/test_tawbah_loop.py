"""Tawbah loop detection: the same failure three times is a loop, not progress.

Within one run each failed tool call is normalised into a signature (the tool, the
error's class, its message with numbers, paths and ids taken out). The third identical
signature stops that path: the model is told it failed three times the same way and must
change approach, a diagnosis is recorded, and where Wazn routes the run's model, the
rest of the run goes one tier stronger.
"""

from unittest.mock import MagicMock

from agents.specialized import create_agent
from core.tawbah import THRASH_K, TawbahLoop, error_class, failure_signature, normalize_error
from providers import BaseLLMProvider, ContentBlock, LLMResponse


def test_volatile_parts_are_normalised():
    one = normalize_error(
        'File "/home/a/proj/src/app.py", line 12, in run\n'
        "KeyError: 'user' at 0x7f3a2b1c (id 3f2a9b1c-4d5e-4f60-8a7b-9c0d1e2f3a4b) after 1532 ms"
    )
    two = normalize_error(
        'File "/tmp/run-77/src/app.py", line 48, in run\n'
        "KeyError: 'user' at 0x55aa11 (id 0b1c2d3e-0000-4f60-8a7b-123456789abc) after 9 ms"
    )
    assert one == two
    assert "app.py" in one and "/home/a" not in one


def test_the_signature_is_tool_class_and_message():
    first = {"error": "ModuleNotFoundError: No module named 'requests'", "exit_code": 1}
    again = {"error": "ModuleNotFoundError: No module named 'requests'", "exit_code": 1}
    other = {"error": "ModuleNotFoundError: No module named 'flask'", "exit_code": 1}
    assert failure_signature("bash", first) == failure_signature("bash", again)
    assert failure_signature("bash", first) != failure_signature("workspace_run", first)
    assert failure_signature("bash", first) != failure_signature("bash", other)
    assert failure_signature("bash", {"ok": True}) is None  # not a failure
    assert error_class(first["error"]) == "ModuleNotFoundError"
    assert error_class("connection timed out") == "timeout"
    # A run's stderr says why when there is no error field.
    ran = {"stdout": "", "stderr": "Traceback ...\nValueError: bad input 42\n", "exit_code": 1}
    assert error_class(ran["stderr"]) == "ValueError"
    assert failure_signature("workspace_run", ran) is not None


def test_the_third_identical_failure_stops_that_path():
    loop = TawbahLoop()
    failed = {"error": "Permission denied: /etc/shadow"}
    assert loop.observe("bash", failed) is None
    assert loop.observe("bash", {"ok": True}) is None  # a success in between changes nothing
    assert loop.observe("bash", failed) is None
    diagnosis = loop.observe("bash", failed)
    assert diagnosis is not None and diagnosis["count"] == THRASH_K == 3
    assert diagnosis["tool"] == "bash" and diagnosis["first"] is True
    later = loop.observe("bash", failed)
    assert later is not None and later["count"] == 4 and later["first"] is False
    assert len(loop.diagnoses) == 1
    assert loop.observe("bash", {"error": "No such file: x.txt"}) is None  # another path


def test_the_stop_note_keeps_the_error_and_says_change_approach():
    loop = TawbahLoop()
    failed = {"error": "SyntaxError: invalid syntax (line 3)"}
    for _ in range(2):
        loop.observe("python_exec", failed)
    diagnosis = loop.observe("python_exec", failed)
    noted = loop.stop_note(failed, diagnosis)
    assert noted["error"] == failed["error"]
    assert "3 times" in noted["tawbah"] and "change approach" in noted["tawbah"].lower()


# ── In the agent's loop ────────────────────────────────────────────────────


class Scripted(BaseLLMProvider):
    provider_name = "fake"

    def __init__(self, script):
        self.script = list(script)
        self.models: list[str] = []
        self.seen: list[list] = []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.models.append(model)
        self.seen.append(messages)
        return self.script.pop(0)


def call(n):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=f"c{n}", name="bash", input={"command": "make"})],
        stop_reason="tool_use",
    )


def text(value):
    return LLMResponse(content=[ContentBlock(type="text", text=value)], stop_reason="end_turn")


def agent_with(script, model="cheap-model"):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Tawbah", wali=MagicMock(), izn=izn)
    agent.ai_model = model
    agent.ai_client = Scripted(script)
    return agent


async def run(agent):
    failures = []

    async def failing(name, params):
        failures.append(name)
        return {
            "stdout": "",
            "stderr": "make: *** No rule to make target 'all'.  Stop.\n",
            "exit_code": 2,
        }

    agent._execute_tool_safe = failing
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    chunks = [
        chunk
        async for chunk in agent._agentic_loop(
            "sys", [{"role": "user", "content": "build it"}], schemas, False, "build it"
        )
    ]
    return chunks, failures


def tool_results(messages):
    found = []
    for message in messages:
        if message["role"] == "user" and isinstance(message["content"], list):
            found += [
                part["content"] for part in message["content"] if part.get("type") == "tool_result"
            ]
    return found


async def test_the_loop_tells_the_model_to_change_approach_and_records_why(monkeypatch):
    monkeypatch.delenv("MIZAN_LISAN_MODELS", raising=False)
    agent = agent_with([call(1), call(2), call(3), text("I could not build it: no Makefile.")])
    agent._tawbah_loops = []
    _chunks, failures = await run(agent)
    assert failures == ["bash"] * 3
    results = tool_results(agent.ai_client.seen[-1])
    assert len(results) == 3
    assert "tawbah" not in results[0] and "tawbah" not in results[1]
    assert "3 times" in results[2] and "change approach" in results[2].lower()
    (diagnosis,) = agent._tawbah_loops
    assert diagnosis["tool"] == "bash" and diagnosis["count"] == 3
    assert any(r.error_type == "repeated_failure" for r in agent.tawbah._records.values())
    assert set(agent.ai_client.models) == {"cheap-model"}  # no Wazn list: same model


async def test_wazn_moves_the_rest_of_the_run_one_tier_stronger(monkeypatch):
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "cheap-model,strong-model,strongest-model")
    agent = agent_with([call(1), call(2), call(3), text("Stopped.")])
    agent._tawbah_loops = []
    await run(agent)
    assert agent.ai_client.models == ["cheap-model"] * 3 + ["strong-model"]
    assert agent._tawbah_loops[0]["escalated_to"] == "strong-model"


def test_wazn_names_the_next_stronger_model(monkeypatch):
    from tadbir import wazn

    monkeypatch.setenv("MIZAN_LISAN_MODELS", "a,b,c")
    assert wazn.stronger("a") == "b" and wazn.stronger("b") == "c"
    assert wazn.stronger("c") is None  # already the strongest
    assert wazn.stronger("not-listed") is None  # Wazn does not route this model
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "")
    assert wazn.stronger("a") is None


# ── The same file edited again and again (ForgeKit's LoopDetection, N = 4) ──


def test_every_fourth_edit_of_one_file_says_reconsider_the_approach():
    from core.tawbah import EDIT_LOOP_K

    loop = TawbahLoop()
    assert EDIT_LOOP_K == 4
    edited = {"path": "src/app.py", "diff": "+x"}
    spellings = ["src/app.py", "./src/app.py", "src//app.py", "/src/app.py"]
    notes = [loop.observe_edit("workspace_edit", {"path": p}, {"diff": "+x"}) for p in spellings]
    assert notes[:3] == [None, None, None]
    assert notes[3] == (
        "You have edited src/app.py 4 times in this run. Consider reconsidering your approach: "
        "re-read the error and the request, and change approach rather than make another small "
        "variation."
    )
    assert loop.observe_edit("workspace_write", {}, edited) is None  # the 5th, by its result
    assert (
        loop.observe_edit(
            "workspace_edit", {}, {"error": "old_string not found", "path": "src/app.py"}
        )
        is None
    )
    for _ in range(2):
        assert loop.observe_edit("workspace_edit", {"path": "src/app.py"}, {"ok": True}) is None
    eighth = loop.observe_edit("workspace_edit", {"path": "src/app.py"}, {"ok": True})
    assert eighth is not None and "8 times" in eighth
    assert loop.observe_edit("workspace_read", {"path": "src/app.py"}, {"content": ""}) is None
    assert loop.observe_edit("workspace_edit", {"path": "other.py"}, {"ok": True}) is None
    noted = loop.edit_note({"diff": "+x"}, eighth)
    assert noted == {"diff": "+x", "edit_loop": eighth}


async def test_the_fourth_edit_result_carries_the_note_and_nothing_is_blocked(monkeypatch):
    monkeypatch.setenv("MIZAN_EDIT_LOOP", "on")
    monkeypatch.setenv("MIZAN_EDIT_DIAGNOSTICS", "off")
    monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")

    def edit(n):
        return LLMResponse(
            content=[
                ContentBlock(
                    type="tool_use", id=f"e{n}", name="workspace_edit", input={"path": "a.js"}
                )
            ],
            stop_reason="tool_use",
        )

    agent = agent_with([edit(1), edit(2), edit(3), edit(4), text("Done.")])
    ran = []

    async def editing(name, params):
        ran.append(name)
        return {"path": params["path"], "diff": "+1"}

    agent._execute_tool_safe = editing
    schemas = [{"name": "workspace_edit", "description": "d", "input_schema": {"type": "object"}}]
    async for _chunk in agent._agentic_loop(
        "sys", [{"role": "user", "content": "fix a.js"}], schemas, False, "fix a.js"
    ):
        pass
    assert ran == ["workspace_edit"] * 4  # a note, never a block
    results = tool_results(agent.ai_client.seen[-1])
    assert ["edit_loop" in r for r in results] == [False, False, False, True]
    assert "Consider reconsidering your approach" in results[3]
    monkeypatch.setenv("MIZAN_EDIT_LOOP", "off")
    agent.ai_client = Scripted([edit(1), edit(2), edit(3), edit(4), text("Done.")])
    async for _chunk in agent._agentic_loop(
        "sys", [{"role": "user", "content": "fix a.js"}], schemas, False, "fix a.js"
    ):
        pass
    assert not any("edit_loop" in r for r in tool_results(agent.ai_client.seen[-1]))


async def test_a_model_the_person_chose_is_escalated_on_its_own_provider(monkeypatch):
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "cheap-model,strong-model")
    elsewhere = []
    monkeypatch.setattr(
        "agents.base.client_for", lambda model, current: elsewhere.append(model) or current
    )
    agent = agent_with([call(1), call(2), call(3), text("Stopped.")])
    agent._tawbah_loops, agent._model_chosen = [], True
    await run(agent)
    assert not elsewhere
    assert agent.ai_client.models == ["cheap-model"] * 3 + ["strong-model"]


async def test_a_stronger_model_no_provider_can_serve_keeps_the_runs_own(monkeypatch):
    monkeypatch.setenv("MIZAN_LISAN_MODELS", "cheap-model,strong-model")

    def broken(model, current):
        raise RuntimeError("the provider's package is not installed")

    monkeypatch.setattr("agents.base.client_for", broken)
    agent = agent_with([call(1), call(2), call(3), text("Stopped.")])
    agent._tawbah_loops = []
    await run(agent)
    assert agent.ai_client.models == ["cheap-model"] * 3 + ["strong-model"]
