"""The agent loop's cheap caps and provider resilience (Harness Engineering port, phase 2).

- Tawbah repeats: the same batch of calls with the same inputs, in a row, whatever its
  result. The 3rd gets a note; the 8th is not run and the run stops taking steps.
- A provider that refuses a prompt as too long: MIZAN counts that model's prompts larger
  from then on and sends the folded request once.
- The context estimate follows the tokens per byte the provider's own usage reports.
- An agent's own per-run caps (``max_run_tokens``, ``max_run_usd``) count every paid call
  of the run (Iqtisad); reaching one ends the run with one short tool-less report.
"""

from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

import providers
from agents import agent_settings
from agents.specialized import create_agent
from api import iqtisad
from core.tawbah import TawbahLoop
from providers import BaseLLMProvider, ContentBlock, LLMResponse, context_overflow


class StatusError(Exception):
    def __init__(self, status: int, message: str = ""):
        super().__init__(message or f"HTTP {status}")
        self.status_code = status


class Scripted(BaseLLMProvider):
    provider_name = "fake"

    def __init__(self, script):
        self.script = list(script)
        self.seen: list[list] = []
        self.tools: list[list] = []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.seen.append([dict(m) for m in messages])
        self.tools.append(list(tools or []))
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def call(n, command="ls"):
    return LLMResponse(
        content=[
            ContentBlock(type="tool_use", id=f"c{n}", name="bash", input={"command": command})
        ],
        stop_reason="tool_use",
    )


def text(value):
    return LLMResponse(content=[ContentBlock(type="text", text=value)], stop_reason="end_turn")


def agent_with(script, model="harness-model"):
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Harness", wali=MagicMock(), izn=izn)
    agent.ai_model = model
    agent.ai_client = Scripted(script)
    agent._tawbah_loops = []
    agent._run_budget = None
    return agent


async def run(agent, task="look around"):
    ran = []

    async def tool(name, params):
        ran.append((name, params))
        return {"stdout": "a.txt\n", "exit_code": 0}

    agent._execute_tool_safe = tool
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    chunks = [
        chunk
        async for chunk in agent._agentic_loop(
            "sys", [{"role": "user", "content": task}], schemas, False, task
        )
    ]
    return "".join(chunks), ran


def tool_results(messages):
    found = []
    for message in messages:
        if message["role"] == "user" and isinstance(message["content"], list):
            found += [
                part["content"] for part in message["content"] if part.get("type") == "tool_result"
            ]
    return found


# ── Repeats ────────────────────────────────────────────────────────────────


def test_repeats_count_the_same_batch_in_a_row():
    loop = TawbahLoop()
    same = [("bash", {"command": "ls"})]
    assert [loop.repeats(same) for _ in range(3)] == [1, 2, 3]
    assert loop.repeats([("bash", {"command": "ls -la"})]) == 1  # another call resets
    assert loop.repeats(same) == 1
    # Key order in the input does not make a different call.
    assert loop.repeats([("t", {"a": 1, "b": 2})]) == 1
    assert loop.repeats([("t", {"b": 2, "a": 1})]) == 2


async def test_the_third_repeat_gets_a_note_and_the_eighth_is_not_run():
    agent = agent_with([call(n) for n in range(1, 9)] + [text("I listed the files: a.txt.")])
    answer, ran = await run(agent)
    assert len(ran) == 7  # the 8th identical call never ran
    results = tool_results(agent.ai_client.seen[-1])
    assert "times in a row" not in results[1]
    assert "3 times in a row" in results[2]
    assert "Not run" in results[7]
    # One tool-less turn reports instead of an eighth step.
    assert agent.ai_client.tools[-1] == []
    assert "step budget" in str(agent.ai_client.seen[-1][-1]["content"])
    assert "I listed the files: a.txt." in answer
    assert answer.endswith("Ask me to continue another way.]_")
    assert agent._tawbah_loops == [
        {"kind": "repeat", "tools": ["bash"], "count": 8, "stopped": True}
    ]


async def test_reading_again_after_a_change_is_not_a_repeat():
    script = [call(1, "cat a.txt"), call(2, "touch b"), call(3, "cat a.txt")] * 3
    agent = agent_with(script + [text("Done.")])
    _answer, ran = await run(agent)
    assert len(ran) == 9
    assert not any("in a row" in result for result in tool_results(agent.ai_client.seen[-1]))


# ── Provider resilience ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("error", "overflow"),
    [
        (StatusError(400, "prompt is too long: 250000 tokens > 200000 maximum"), True),
        (StatusError(400, "This model's maximum context length is 128000 tokens"), True),
        (StatusError(413, "Request too large: input is too long"), True),
        (StatusError(400, "invalid tool schema"), False),
        (StatusError(429, "prompt is too long"), False),
        (ValueError("prompt is too long"), False),
    ],
)
def test_a_too_long_prompt_is_told_apart(error, overflow):
    assert context_overflow(error) is overflow


async def test_a_too_long_prompt_is_folded_and_sent_once_more(monkeypatch):
    monkeypatch.setattr(providers, "_OVERFLOW_SCALE", {})
    too_long = StatusError(400, "prompt is too long: 250000 tokens > 200000 maximum")
    agent = agent_with([too_long, text("Fits now.")])
    answer, _ran = await run(agent)
    assert answer == "Fits now."
    assert providers._OVERFLOW_SCALE == {"harness-model": 1.25}
    again = agent_with([too_long, too_long])
    with pytest.raises(StatusError):
        await run(again)  # only once: the second refusal is the answer


def test_the_estimate_follows_reported_usage(monkeypatch):
    monkeypatch.setattr(providers, "_OVERFLOW_SCALE", {})
    monkeypatch.setattr(iqtisad, "tokens_per_byte", lambda model: None)
    assert providers.token_scale("m") == 1.0  # nothing seen yet: bytes / 4
    monkeypatch.setattr(iqtisad, "tokens_per_byte", lambda model: 0.5)
    assert providers.token_scale("m") == pytest.approx(2.0)  # Arabic-like text
    monkeypatch.setattr(iqtisad, "tokens_per_byte", lambda model: 0.05)
    assert providers.token_scale("m") == pytest.approx(0.75)  # never below
    monkeypatch.setattr(iqtisad, "tokens_per_byte", lambda model: 5.0)
    assert providers.token_scale("m") == pytest.approx(3.0)  # never above
    monkeypatch.setattr(iqtisad, "tokens_per_byte", lambda model: None)
    assert providers.note_overflow("m") == pytest.approx(1.25)
    assert providers.token_scale("m") == pytest.approx(1.25)
    for _ in range(10):
        providers.note_overflow("m")
    assert providers.token_scale("m") == pytest.approx(3.0)


def test_iqtisad_learns_tokens_per_byte(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    assert iqtisad.tokens_per_byte("Some-Model") is None
    store = iqtisad.ledger()
    for value in (0.3, 0.3, 0.3):
        store.observe("ratio:some-model", value)
    assert iqtisad.tokens_per_byte("Some-Model") == pytest.approx(0.3)


# ── Per-run caps ───────────────────────────────────────────────────────────


def test_a_run_counts_every_paid_call_and_a_nested_run_adds_to_it():
    assert iqtisad.run_spend() is None
    with iqtisad.bind_run() as outer:
        iqtisad._count_run({"input": 100, "output": 20, "cache_read": 5}, 0.01)
        with iqtisad.bind_run() as inner:
            assert inner is outer
            iqtisad._count_run({"input": 10, "output": 1}, 0.002)
        iqtisad._count_run({}, 0.0)  # a call cut off: no tokens reported
    assert outer == {"tokens": 136, "usd": pytest.approx(0.012), "calls": 3}
    assert iqtisad.run_spend() is None


async def test_a_run_at_its_token_cap_reports_and_stops(monkeypatch):
    agent = agent_with([call(1), text("Listed a.txt; the cap stopped me.")])
    agent.config["max_run_tokens"] = 5_000
    spend = {"tokens": 0, "usd": 0.0, "calls": 0}
    monkeypatch.setattr(iqtisad, "run_spend", lambda: spend)

    async def costly(name, params):
        spend["tokens"] += 6_000  # the first step's model call cost this much
        return {"stdout": "a.txt\n", "exit_code": 0}

    agent._execute_tool_safe = costly
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    chunks = [
        c async for c in agent._agentic_loop("sys", [{"role": "user", "content": "x"}], schemas)
    ]
    answer = "".join(chunks)
    assert "Listed a.txt; the cap stopped me." in answer
    assert "per-run token or cost limit" in answer
    assert agent._run_budget == {"limit": "tokens", "max": 5_000, "used": 6_000, "source": "agent"}
    assert agent.ai_client.tools[-1] == []  # the report turn calls no tool
    assert "cost limit" in str(agent.ai_client.seen[-1][-1]["content"])


def test_the_usd_cap_and_no_cap(monkeypatch):
    agent = agent_with([])
    spend = {"tokens": 10, "usd": 0.5, "calls": 2}
    monkeypatch.setattr(iqtisad, "run_spend", lambda: spend)
    assert agent._run_limit_reached() is None  # no cap set
    agent.config["max_run_usd"] = 0.25
    assert agent._run_limit_reached() == {
        "limit": "usd",
        "max": 0.25,
        "used": 0.5,
        "source": "agent",
    }
    agent.config["max_run_usd"] = 1.0
    assert agent._run_limit_reached() is None


async def test_a_projects_cap_stops_a_run_with_its_own_notice(monkeypatch):
    """Coding workspace FR-006: the chat's project caps the run; the run reports and stops,
    and says the project's cap stopped it (where to raise it), not the agent's."""
    agent = agent_with([call(1), text("Wrote the page; the project's cap stopped me.")])
    spend = {"tokens": 0, "usd": 0.0, "calls": 0}
    monkeypatch.setattr(iqtisad, "run_spend", lambda: spend)

    async def costly(name, params):
        spend["usd"] += 0.30  # the first step cost more than the project allows
        return {"stdout": "ok\n", "exit_code": 0}

    agent._execute_tool_safe = costly
    schemas = [{"name": "bash", "description": "d", "input_schema": {"type": "object"}}]
    with iqtisad.project_cap(0.25):
        chunks = [
            c async for c in agent._agentic_loop("sys", [{"role": "user", "content": "x"}], schemas)
        ]
    answer = "".join(chunks)
    assert "Wrote the page; the project's cap stopped me." in answer
    assert "this project's cost cap per run" in answer and "project's settings" in answer
    assert agent._run_budget == {"limit": "usd", "max": 0.25, "used": 0.3, "source": "project"}
    assert agent.ai_client.tools[-1] == []  # the report turn calls no tool


def test_the_caps_are_agent_settings_off_by_default():
    assert agent_settings.of({})["max_run_tokens"] is None
    assert agent_settings.of({})["max_run_usd"] is None
    patch = agent_settings.AgentSettingsPatch(max_run_tokens=200_000, max_run_usd=0.5)
    config: dict = {}
    agent_settings.apply(config, agent_settings.merge(None, patch.model_dump(exclude_unset=True)))
    assert config["max_run_tokens"] == 200_000 and config["max_run_usd"] == 0.5
    for bad in ({"max_run_tokens": 10}, {"max_run_usd": 0}, {"max_run_usd": 5000}):
        with pytest.raises(ValidationError):
            agent_settings.AgentSettingsPatch(**bad)
