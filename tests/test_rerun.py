"""I'ada: a person's recorded run sent again through the current harness. Every tool call
is answered from the run's Katib record by (tool, SHA-256 of its parameters), each
recorded result once; a call the record does not hold is refused and never runs, on every
path that runs a tool (the model's loop, Tadbir's recipes, sub-agents, connectors). The
rerun is an evaluation: no Sakk receipt, no learning, no record of its own, no Standup."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from agents import siyaq, standup
from agents.base import BaseAgent
from agents.specialized import create_agent
from memory import stateless
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from security import katib, sakk
from security.approvals import params_digest
from security.auth import TokenPayload, bind_principal, reset_principal

OWNER = "alice"


def iada():
    from agents import iada as module

    return module


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.delenv("MIZAN_RUN_RECORD", raising=False)
    sakk._STORES.clear()
    standup.reset()
    yield tmp_path
    standup.reset()


@pytest.fixture
def principal():
    token = bind_principal(TokenPayload(OWNER, "Alice", ["user"], 9999999999, 0, "t"))
    yield
    reset_principal(token)


@pytest.fixture
def reached(monkeypatch):
    """Every call that gets past the gate to the tool runner: a rerun must leave it empty."""
    seen: list[tuple[str, dict]] = []

    async def checked(self, name, params):
        seen.append((name, params))
        return {"ran": True}

    monkeypatch.setattr(BaseAgent, "_execute_tool_checked", checked)
    return seen


def turn(name, call_id, **arguments):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=call_id, name=name, input=arguments)],
        stop_reason="tool_use",
        usage={"input_tokens": 20, "output_tokens": 5},
    )


def text(value):
    return LLMResponse(
        content=[ContentBlock(type="text", text=value)],
        stop_reason="end_turn",
        usage={"input_tokens": 10, "output_tokens": 4},
    )


class Scripted(BaseLLMProvider):
    """The loop's model follows a script; any call offered no tools (Lisan, the base arm)
    gets a plain answer. Keeps every tool result the loop sent back."""

    provider_name = "fixture"

    def __init__(self, turns):
        self.turns = list(turns)
        self.results: list[dict] = []

    def create(self, **kwargs):
        for message in kwargs.get("messages") or []:
            for block in message.get("content") if isinstance(message.get("content"), list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    if block not in self.results:
                        self.results.append(block)
        if not kwargs.get("tools"):
            return text("A plain answer.")
        return self.turns.pop(0) if self.turns else text("Done.")


SEARCH = {
    "name": "web_search",
    "description": "Search the web.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
}


def an_agent(monkeypatch, turns=(), schemas=(SEARCH,)):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    made = create_agent("general", name="Rerun", wali=MagicMock(), izn=izn)
    made._chat_tool_allowed = lambda name: True
    monkeypatch.setattr(made, "get_tool_schemas", lambda: list(schemas))
    made.ai_client, made.ai_model = Scripted(turns), "fixture-model"
    return made


def recorded(steps, *, request="Search for the nisab of zakat", answer="85 grams of gold.",
             status="complete", owner=OWNER, family=""):  # fmt: skip
    with katib.recording(owner, "chat-1", "agent-x", request) as handle:
        for name, params, result in steps:
            katib.tool(name, params, result, {"hash": "a" * 64})
        if status != "interrupted":
            katib.finish(handle, answer, status, **({"family": family} if family else {}))
    assert katib.flush()
    return handle["id"]


NISAB = {"results": [{"title": "Nisab", "snippet": "The nisab is 85 grams of gold."}]}


# ── the gate ──────────────────────────────────────────────────────────────


async def test_each_recorded_call_is_served_once_and_an_unrecorded_one_never_runs(
    principal, reached, monkeypatch
):
    run = recorded([("web_search", {"query": "zakat nisab"}, NISAB)])
    record = katib.rerunnable(OWNER, run)
    agent = an_agent(monkeypatch)
    with stateless.evaluation(), siyaq.bind_rerun(record["steps"]) as log:
        first = await agent._execute_tool_safe("web_search", {"query": "zakat nisab"})
        again = await agent._execute_tool_safe("web_search", {"query": "zakat nisab"})
        other = await agent._execute_tool_safe("web_search", {"query": "silver"})
    assert first == NISAB
    assert again == other == {"error": siyaq.UNRECORDED, "unrecorded": True}
    assert reached == []  # nothing got past the gate
    assert [(c["tool"], c["served"]) for c in log] == [
        ("web_search", True), ("web_search", False), ("web_search", False)
    ]  # fmt: skip
    assert log[0]["params_sha256"] == params_digest({"query": "zakat nisab"})


async def test_the_model_loop_is_answered_from_the_record(principal, reached, monkeypatch):
    flipped: list[str] = []

    async def search(query: str = "", **_kwargs):
        flipped.append(query)  # the real tool: it must never be called
        return {"results": []}

    run = recorded([("web_search", {"query": "zakat nisab"}, NISAB)])
    agent = an_agent(
        monkeypatch,
        [
            turn("mizan_discover_tools", "d", names=["web_search"]),
            turn("web_search", "s1", query="zakat nisab"),
            turn("web_search", "s2", query="nisab in silver"),
            text("The nisab is 85 grams of gold."),
        ],
    )
    agent.tools["web_search"] = search
    outcome = await iada().rerun(agent, katib.rerunnable(OWNER, run), {"history": []}, 60)
    assert flipped == [] and reached == []
    seen = [str(block["content"]) for block in agent.ai_client.results]
    assert any("85 grams" in shown for shown in seen)  # the recorded result reached the model
    assert any(siyaq.UNRECORDED in shown for shown in seen)  # and the refusal
    after = outcome["after"]
    assert [(c["tool"], c["served"]) for c in after["tools"]] == [
        ("web_search", True), ("web_search", False)
    ]  # fmt: skip
    assert outcome["before"]["tools"][0]["tool"] == "web_search"
    assert outcome["served"] == 1 and outcome["unrecorded"] == 1
    assert outcome["diverged_at"] == 1
    assert after["status"] == "complete" and "85 grams" in after["answer"]
    assert after["usage"]["model_calls"] >= 3 and after["usage"]["input_tokens"] > 0
    assert outcome["before"]["answer"] == "85 grams of gold."


async def test_a_connector_tool_is_never_called(principal, reached, monkeypatch):
    sent: list[dict] = []

    async def call(user_id, name, arguments):
        sent.append(arguments)  # the connector's real call: it must never happen
        return {"sent": True}

    monkeypatch.setattr("connectors.tools.call", call)
    agent = an_agent(monkeypatch)
    run = recorded([("mcp__mail__send", {"to": "team@example.com"}, {"sent": True})])
    with stateless.evaluation(), siyaq.bind_rerun(katib.rerunnable(OWNER, run)["steps"]):
        served = await agent._execute_tool_safe("mcp__mail__send", {"to": "team@example.com"})
        refused = await agent._execute_tool_safe("mcp__mail__send", {"to": "all@example.com"})
    assert served == {"sent": True} and refused["unrecorded"] is True
    assert sent == [] and reached == []


async def test_a_subtask_is_answered_from_the_record_and_a_sub_agent_runs_no_tool(
    principal, reached, monkeypatch
):
    started: list[str] = []

    async def subtask(prompt: str = "", profile: str = "explore"):
        started.append(prompt)  # the real tool would start a sub-agent
        return {"status": "done", "report": "fresh"}

    agent = an_agent(monkeypatch)
    agent.tools["subtask"] = subtask
    recorded_report = {"status": "done", "profile": "explore", "report": "kept"}
    run = recorded(
        [
            ("web_search", {"query": "zakat nisab"}, NISAB),
            ("subtask", {"prompt": "Find the nisab", "profile": "explore"}, recorded_report),
        ]
    )
    steps = katib.rerunnable(OWNER, run)["steps"]
    with stateless.evaluation(), siyaq.bind_rerun(steps) as log:
        served = await agent._execute_tool_safe(
            "subtask", {"prompt": "Find the nisab", "profile": "explore"}
        )
        refused = await agent._execute_tool_safe("subtask", {"prompt": "Something new"})
    assert served == recorded_report and refused["unrecorded"] is True
    assert started == [] and reached == []
    assert [c["served"] for c in log] == [True, False]


async def test_a_sub_agent_started_inside_a_rerun_is_gated_too(principal, reached, monkeypatch):
    """However a nested run starts, its own tool calls meet the same record."""
    from agents.base import SUBTASK_PREFIX

    inside: list[dict] = []

    async def impl(self, task, context, *_args, **_kwargs):
        if str(task).startswith(SUBTASK_PREFIX):
            inside.append(await self._execute_tool_safe("web_search", {"query": "zakat nisab"}))
            inside.append(await self._execute_tool_safe("web_search", {"query": "new"}))
            return {"success": True, "result": "report"}
        return {"success": True, "result": "lead"}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    agent = an_agent(monkeypatch)
    run = recorded([("web_search", {"query": "zakat nisab"}, NISAB)])
    with stateless.evaluation(), siyaq.bind_rerun(katib.rerunnable(OWNER, run)["steps"]) as log:
        report = await agent._tool_subtask("Find the nisab")
    assert report["status"] == "done"
    assert inside[0] == NISAB and inside[1]["unrecorded"] is True
    assert reached == [] and [c["served"] for c in log] == [True, False]


@pytest.fixture
def mizan_agent(monkeypatch):
    """An agent whose requests MIZAN's own recipes run (Tadbir); any model call fails."""
    from security.izn import IznPermission

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "mizan")
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    made = create_agent("general", izn=IznPermission())
    made.ai_client = Scripted([])
    schemas = [{"name": "workspace_run", "description": "", "input_schema": {"type": "object"}}]
    monkeypatch.setattr(made, "get_tool_schemas", lambda: schemas)
    monkeypatch.setattr(made, "_chat_tool_allowed", lambda name: True)
    return made


POWER = "Python me 2**100 calculate karke run karo aur result batao"
RAN = {"stdout": "1267650600228229401496703205376\n", "stderr": "", "exit_code": 0}


async def test_a_tadbir_recipe_is_answered_from_the_record(principal, reached, mizan_agent):
    """MIZAN's own recipe (plan, run the program, check its output) calls its tool
    through the same gate: the recorded run is served, nothing runs."""
    params = {"command": "print(2**100)", "language": "python", "timeout_s": 60}
    run = recorded([("workspace_run", params, RAN)], request=POWER, answer="2**100 = 1267…")
    outcome = await iada().rerun(mizan_agent, katib.rerunnable(OWNER, run), {"history": []}, 60)
    assert reached == []
    assert [(c["tool"], c["served"]) for c in outcome["after"]["tools"]] == [
        ("workspace_run", True)
    ]
    assert "1267650600228229401496703205376" in outcome["after"]["answer"]
    assert outcome["diverged_at"] is None and outcome["unrecorded"] == 0


async def test_a_tadbir_recipe_never_runs_a_program_the_record_lacks(
    principal, reached, mizan_agent
):
    other = {"command": "print(2**99)", "language": "python", "timeout_s": 60}
    run = recorded([("workspace_run", other, RAN)], request=POWER)
    outcome = await iada().rerun(mizan_agent, katib.rerunnable(OWNER, run), {"history": []}, 60)
    assert reached == []  # the new program was never run
    assert outcome["served"] == 0 and outcome["unrecorded"] >= 1
    assert outcome["diverged_at"] == 0
    assert "1267650600228229401496703205376" not in outcome["after"]["answer"]


async def test_read_result_reads_the_reruns_own_results_never_the_record(
    principal, reached, monkeypatch
):
    agent = an_agent(monkeypatch)
    run = recorded([(siyaq.TOOL, {"ref": "r1"}, {"content": "the old run's r1"})])
    with stateless.evaluation(), siyaq.bind_rerun(katib.rerunnable(OWNER, run)["steps"]) as log:
        found = await agent._execute_tool_safe(siyaq.TOOL, {"ref": "r1"})
    assert "unrecorded" not in found and "old run" not in str(found)
    assert log == [] and reached == []


# ── the rerun acts for no one ─────────────────────────────────────────────


async def test_a_rerun_keeps_no_receipt_learning_record_or_standup_entry(principal, monkeypatch):
    async def impl(self, task, context, *_args, **_kwargs):
        await self._execute_tool_safe("web_search", {"query": "zakat nisab"})
        self.adaptive.put("rerun-probe", {"learned": True})
        return {"success": True, "result": "85 grams."}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    agent = an_agent(monkeypatch)
    run = recorded([("web_search", {"query": "zakat nisab"}, NISAB)])
    before = katib.runs(OWNER)
    outcome = await iada().rerun(agent, katib.rerunnable(OWNER, run), {"history": []}, 60)
    assert outcome["after"]["status"] == "complete" and outcome["served"] == 1
    assert sakk.store().receipts(OWNER, kind="tool") == []  # no Sakk receipt
    assert agent.adaptive.get("rerun-probe") is None  # no learning write
    assert katib.runs(OWNER) == before  # no record of the rerun itself
    assert standup.view(OWNER) == []  # no Standup entry
    assert not stateless.evaluating() and not siyaq.rerunning()  # bindings end with it


async def test_a_reruns_model_calls_are_real_and_charged(principal, monkeypatch):
    import httpx2

    from api import iqtisad
    from providers import AnthropicProvider

    monkeypatch.setenv("MIZAN_PRICE_OVERRIDES", "priced-model:10/40")
    iqtisad._LEDGERS.clear()
    iqtisad._INFLIGHT.clear()

    def respond(request):
        return httpx2.Response(200, json={
            "id": "msg-1", "type": "message", "role": "assistant", "model": "priced-model",
            "content": [{"type": "text", "text": "85 grams."}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 20, "output_tokens": 30},
        })  # fmt: skip

    provider = AnthropicProvider(api_key="test-placeholder")
    original = provider._client
    provider._client = original.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(respond), trust_env=False)
    )
    original.close()

    async def impl(self, task, context, *_args, **_kwargs):
        said = self.ai_client.create("priced-model", 200, "s", [{"role": "user", "content": task}])  # fmt: skip
        return {"success": True, "result": said.content[0].text}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    agent = an_agent(monkeypatch)
    agent.ai_client = provider
    outcome = await iada().rerun(agent, katib.rerunnable(OWNER, recorded([])), {"history": []}, 60)
    assert outcome["after"]["answer"] == "85 grams."
    spent = iqtisad.summary(OWNER, admin=False)["spent_usd"]["day"]
    assert spent == pytest.approx((20 * 10 + 30 * 40) / 1e6)  # an evaluation, but paid


async def test_a_rerun_that_runs_out_of_time_is_reported(principal, monkeypatch):
    import asyncio

    async def impl(self, task, context, *_args, **_kwargs):
        await asyncio.sleep(5)
        return {"success": True, "result": "late"}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    agent = an_agent(monkeypatch)
    run = recorded([])
    outcome = await iada().rerun(agent, katib.rerunnable(OWNER, run), {"history": []}, 0.05)
    assert outcome["after"]["status"] == "timed_out" and outcome["after"]["answer"] == ""


# ── what can be rerun ────────────────────────────────────────────────────


def test_only_an_intact_finished_record_of_ones_own_with_a_request_is_rerun(data):
    import sqlite3

    run = recorded([("web_search", {"query": "zakat nisab"}, NISAB)])
    found = katib.rerunnable(OWNER, run)
    assert found["request"].startswith("Search for the nisab") and found["status"] == "complete"
    assert found["answer"] == "85 grams of gold." and [s["tool"] for s in found["steps"]] == [
        "web_search"
    ]
    assert katib.rerunnable("bob", run) is None  # another person's: not found
    with sqlite3.connect(katib._path(OWNER)) as conn:
        conn.execute("UPDATE steps SET data = replace(data, '85', '86') WHERE seq = 1")
    with pytest.raises(katib.Refused) as changed:
        katib.rerunnable(OWNER, run)
    assert changed.value.code == "record_changed"
    empty = recorded([], request="")
    with pytest.raises(katib.Refused) as wordless:
        katib.rerunnable(OWNER, empty)
    assert wordless.value.code == "no_request"
    with katib.recording(OWNER, "chat-1", "agent-x", "still going") as handle:
        assert katib.flush()
        with pytest.raises(katib.Refused) as live:
            katib.rerunnable(OWNER, handle["id"])
        assert live.value.code == "still_running"
        katib.finish(handle, "done", "complete")
    interrupted = recorded([], status="interrupted", request="cut off")
    assert katib.rerunnable(OWNER, interrupted)["status"] == "interrupted"


def test_the_first_divergence_is_found_on_top_level_calls():
    a, b, c = ({"tool": "t", "params_sha256": x} for x in "abc")
    assert iada().diverged([a, b], [a, b]) is None
    assert iada().diverged([a, b], [a, c]) == 1
    assert iada().diverged([a, b], [a]) == 1  # the rerun stopped sooner
    assert iada().diverged([], [a]) == 0
    steps = [
        {"kind": "tool", "tool": "subtask", "params_sha256": "s", "ok": True},
        {"kind": "tool", "tool": "web_search", "params_sha256": "n", "ok": True, "nested": True},
        {"kind": "tool", "tool": siyaq.TOOL, "params_sha256": "r", "ok": True},
        {"kind": "tool", "tool": "http_get", "params_sha256": "h", "ok": False},
    ]
    assert [s["tool"] for s in iada().sequence(steps)] == ["subtask", "http_get"]


def test_the_history_is_the_chat_before_the_run_without_its_request():
    messages = [
        {"role": "user", "content": "hello", "created_at": "2026-12-01T10:00:00+00:00"},
        {"role": "assistant", "content": "hi", "created_at": "2026-12-01T10:00:01+00:00"},
        {"role": "user", "content": "Search the nisab", "created_at": "2026-12-01T10:05:00+00:00"},
        {"role": "assistant", "content": "85 g", "created_at": "2026-12-01T10:05:09+00:00"},
        {"role": "system", "content": "note", "created_at": "2026-12-01T09:00:00+00:00"},
    ]
    from datetime import datetime

    started = datetime.fromisoformat("2026-12-01T10:05:01+00:00").timestamp()
    assert iada().history(messages, started, "Search the nisab") == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
    ]
    assert iada().history([], started, "Search the nisab") == []


def test_an_unanswered_message_before_the_request_stays_in_the_history():
    # The chat's last earlier message is the person's own, unanswered, and not this
    # run's request: it is the chat as it stood, so it is kept.
    messages = [
        {"role": "user", "content": "hello", "created_at": "2026-12-01T10:00:00+00:00"},
        {"role": "user", "content": "are you there?", "created_at": "2026-12-01T10:01:00+00:00"},
        {"role": "user", "content": "Search the nisab", "created_at": "2026-12-01T10:05:00+00:00"},
    ]
    from datetime import datetime

    started = datetime.fromisoformat("2026-12-01T10:05:01+00:00").timestamp()
    assert iada().history(messages, started, "Search the nisab") == [
        {"role": "user", "content": "hello"},
        {"role": "user", "content": "are you there?"},
    ]
    # The record covers a secret in the request: the message is still the request.
    key = "gh" + "p_" + "x7Y" * 12  # a token's shape, built here: no literal is committed
    secret = [*messages[:2], {**messages[2], "content": f"Search the nisab with {key}"}]
    covered = katib.as_recorded(f"Search the nisab with {key}")
    assert key not in covered
    assert iada().history(secret, started, covered) == [
        {"role": "user", "content": "hello"},
        {"role": "user", "content": "are you there?"},
    ]
    # Saved after the run started (a slow clock): nothing to drop.
    early = datetime.fromisoformat("2026-12-01T10:04:00+00:00").timestamp()
    assert iada().history(messages, early, "Search the nisab") == [
        {"role": "user", "content": "hello"},
        {"role": "user", "content": "are you there?"},
    ]


async def test_a_rerun_asks_no_source_about_the_answer(principal, monkeypatch):
    from tadbir import ahl_dhikr

    asked: list[str] = []

    async def consult(question, *_args, **_kwargs):
        asked.append(question)
        return [], []

    monkeypatch.setattr(ahl_dhikr, "enabled", lambda: True)
    monkeypatch.setattr(ahl_dhikr, "factual", lambda _question: True)
    monkeypatch.setattr(ahl_dhikr, "ruling", lambda _question: False)
    monkeypatch.setattr(ahl_dhikr, "consult", consult)
    agent = an_agent(monkeypatch)
    question = "What is the capital of Bahrain?"

    result = {"result": "Manama is the capital."}
    with siyaq.bind_rerun([]):
        await agent._ahl_dhikr(result, question)
    assert asked == []
    assert result["ahl"]["checked"] == 0 and result["ahl"]["not_asked"] == "rerun"

    # Outside a rerun the sources are asked as before.
    plain = {"result": "Manama is the capital."}
    await agent._ahl_dhikr(plain, question)
    assert asked == [question] and "not_asked" not in plain["ahl"]


async def test_a_rerun_of_a_ruling_question_still_ends_with_the_referral(principal, monkeypatch):
    from tadbir import ahl_dhikr

    async def consult(*_args, **_kwargs):
        raise AssertionError("a rerun asks no source")

    monkeypatch.setattr(ahl_dhikr, "enabled", lambda: True)
    monkeypatch.setattr(ahl_dhikr, "ruling", lambda _question: True)
    monkeypatch.setattr(ahl_dhikr, "consult", consult)
    agent = an_agent(monkeypatch)
    result = {"result": "Ask a scholar near you."}
    with siyaq.bind_rerun([]):
        await agent._ahl_dhikr(result, "Is this trade allowed?")
    assert result["ahl"]["ruling"] is True and result["ahl"]["referral"]


# ── what the record keeps for a rerun ────────────────────────────────────


async def test_a_nested_runs_steps_are_marked_and_the_family_is_kept(principal, monkeypatch):
    helper = an_agent(monkeypatch)
    lead = an_agent(monkeypatch)

    async def impl(self, task, context, *_args, **_kwargs):
        if task == "help":
            await self._execute_tool_safe("web_search", {"query": "inside"})
            return {"success": True, "result": "helped"}
        await self._execute_tool_safe("web_search", {"query": "outside"})
        await helper.execute("help", {})
        self._understood = {"intent": "web_search", "language": "en"}
        return {"success": True, "result": "done"}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    await lead.execute("look it up", {"session_id": "chat-9"})
    [row] = katib.runs(OWNER)
    steps = katib.replay(OWNER, row["id"])["steps"]
    tools = [s for s in steps if s["kind"] == "tool"]
    assert [(s["tool"], s.get("nested", False)) for s in tools] == [
        ("web_search", False), ("web_search", True)
    ]  # fmt: skip
    assert steps[-1]["kind"] == "answer" and steps[-1]["family"] == "web_search"


# ── side paths a rerun must not take ─────────────────────────────────────


async def test_the_harness_probes_nothing_in_a_rerun(monkeypatch):
    from agents import harness
    from workspace import session_client

    touched: list[str] = []

    async def running(owner, project):
        touched.append("running")
        return True

    async def execute(*args, **kwargs):
        touched.append("execute")
        return {"stdout": "node\n", "exit_code": 0}

    monkeypatch.setattr(harness, "_runner", lambda: True)
    monkeypatch.setattr(session_client, "running", running)
    monkeypatch.setattr(session_client, "execute", execute)
    with siyaq.bind_rerun([]):
        assert await harness.sandbox_tools(OWNER, MagicMock(), "p1") is None
        assert await harness.edit_diagnostics(OWNER, "p1", "a.js") is None
    assert touched == []


async def test_an_evaluation_saves_no_watcher(monkeypatch, tmp_path):
    from automation import muraqabah
    from security.izn import IznPermission

    monkeypatch.setenv("MIZAN_ORCHESTRATION", "mizan")
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    agent = create_agent("general", izn=IznPermission())
    agent.ai_client = None
    token = bind_principal(TokenPayload("amina", "Amina", ["user"], 9999999999, 0, "t"))
    try:
        with stateless.evaluation():
            result = await agent.execute(
                "Har subah Fajr ke baad ek ayat aur Hijri date bhejo, Karachi"
            )
    finally:
        reset_principal(token)
    store = muraqabah.default_store()
    assert store.watchers("amina") == [] and store.place("amina") is None
    assert result["success"] is False or "watcher" in str(result.get("result")).lower()


# ── the route ─────────────────────────────────────────────────────────────


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    from api import main

    async def no_preferences(user_id):
        return {}

    monkeypatch.setattr(main.memory, "get_chat_preferences", no_preferences)
    return main, TestClient(main.app, raise_server_exceptions=False)


def person(main, name, roles=("user",)):
    import uuid

    made = main.auth.create_user(f"{name}-{uuid.uuid4().hex[:8]}", "pw", roles=list(roles))
    return made, {"Authorization": f"Bearer {main.auth.create_token(made)}"}


def test_the_rerun_route_follows_debug_mode_and_reruns_only_ones_own(api, monkeypatch):
    main, client = api

    async def impl(self, task, context, *_args, **_kwargs):
        first = await self._execute_tool_safe("web_search", {"query": "zakat nisab"})
        await self._execute_tool_safe("web_search", {"query": "more"})
        return {"success": True, "result": f"rerun saw {first['results'][0]['snippet']}"}

    monkeypatch.setattr(BaseAgent, "_execute_impl", impl)
    agent = an_agent(monkeypatch)
    monkeypatch.setitem(main.active_agents, agent.id, agent)
    member, as_member = person(main, "rerun-member")
    other, as_other = person(main, "rerun-other")
    admin, as_admin = person(main, "rerun-admin", ("admin",))
    with katib.recording(member.id, "", agent.id, "Search for the nisab of zakat") as handle:
        katib.tool("web_search", {"query": "zakat nisab"}, NISAB, None)
        katib.finish(handle, "85 grams.", "complete")
    assert katib.flush()
    run = handle["id"]

    monkeypatch.setenv("MIZAN_DEBUG_MODE", "off")
    assert client.post(f"/api/runs/{run}/rerun", json={}, headers=as_member).status_code == 403
    monkeypatch.setenv("MIZAN_DEBUG_MODE", "admins")
    assert client.post(f"/api/runs/{run}/rerun", json={}, headers=as_member).status_code == 403
    monkeypatch.setenv("MIZAN_DEBUG_MODE", "users")
    done = client.post(f"/api/runs/{run}/rerun", json={}, headers=as_member)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["run"] == run and body["served"] == 1 and body["unrecorded"] == 1
    assert "85 grams" in body["after"]["answer"] and body["diverged_at"] == 1
    assert body["before"]["answer"] == "85 grams."
    # Never another person's run, an administrator's request included.
    assert client.post(f"/api/runs/{run}/rerun", json={}, headers=as_other).status_code == 404
    assert client.post(f"/api/runs/{run}/rerun", json={}, headers=as_admin).status_code == 404
    assert client.post("/api/runs/not-a-run/rerun", json={}, headers=as_member).status_code == 404

    monkeypatch.setattr(main._chat_messages, "check", lambda key: False)
    limited = client.post(f"/api/runs/{run}/rerun", json={}, headers=as_member)
    assert limited.status_code == 429


def test_a_changed_record_is_refused_by_the_route(api, monkeypatch):
    import sqlite3

    main, client = api
    monkeypatch.setenv("MIZAN_DEBUG_MODE", "users")
    member, as_member = person(main, "rerun-changed")
    with katib.recording(member.id, "", "agent-x", "Pay invoice 7") as handle:
        katib.tool("http_post", {"url": "https://x"}, {"paid": True}, None)
        katib.finish(handle, "Paid.", "complete")
    assert katib.flush()
    with sqlite3.connect(katib._path(member.id)) as conn:
        conn.execute("UPDATE steps SET data = replace(data, 'true', 'false') WHERE seq = 1")
    refused = client.post(f"/api/runs/{handle['id']}/rerun", json={}, headers=as_member)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "record_changed"


def test_the_message_limit_is_checked_before_the_record_is_read(api, monkeypatch):
    # A person past their limit costs no read and no chain check of a record.
    main, client = api
    monkeypatch.setenv("MIZAN_DEBUG_MODE", "users")
    member, as_member = person(main, "rerun-limited")
    read: list[str] = []
    monkeypatch.setattr(katib, "rerunnable", lambda owner, run: read.append(run))
    monkeypatch.setattr(main._chat_messages, "check", lambda key: False)
    limited = client.post(f"/api/runs/{'a' * 32}/rerun", json={}, headers=as_member)
    assert limited.status_code == 429
    assert read == []
