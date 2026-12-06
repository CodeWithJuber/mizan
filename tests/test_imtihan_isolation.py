"""An evaluation acts for no one: the AGI test and a debug comparison write no Sakk
receipt under the person who started them, while a person's own ``stateless: true``
chat keeps every receipt (a stateless chat still acts for that person)."""

from unittest.mock import MagicMock

import pytest

from agents.specialized import create_agent
from imtihan import runner
from memory import stateless
from providers import BaseLLMProvider, ContentBlock, LLMResponse
from security import sakk
from security.auth import TokenPayload, bind_principal, reset_principal
from tadbir import muqabala, trace

OWNER = "examiner-1"
SEARCH = {"web_search": {"zakat nisab": [{"title": "Nisab", "url": "https://example.org/n",
                                         "snippet": "The nisab is 85 grams of gold."}]}}  # fmt: skip
SCHEMA = {
    "name": "web_search",
    "description": "Search the web.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
}


def _turn(name, call_id, **arguments):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=call_id, name=name, input=arguments)],
        stop_reason="tool_use",
    )


def _text(value):
    return LLMResponse(content=[ContentBlock(type="text", text=value)], stop_reason="end_turn")


class Searching(BaseLLMProvider):
    """The model in MIZAN's loop discovers web_search, searches once, then answers; any
    call offered no tools (the base arm, Lisan) gets a plain answer."""

    provider_name = "fixture"

    def __init__(self):
        self.turns = [
            _turn("mizan_discover_tools", "d", names=["web_search"]),
            _turn("web_search", "s", query="zakat nisab"),
            _text("The nisab is 85 grams of gold."),
        ]

    def create(self, **kwargs):
        if not kwargs.get("tools"):
            return _text("About 85 grams of gold, I believe.")
        return self.turns.pop(0) if self.turns else _text("Done.")


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    sakk._STORES.clear()
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    made = create_agent("general", name="Examined", wali=MagicMock(), izn=izn)
    made._chat_tool_allowed = lambda name: True
    monkeypatch.setattr(made, "get_tool_schemas", lambda: [SCHEMA])
    made.ai_client, made.ai_model = Searching(), "fixture-model"
    principal = bind_principal(TokenPayload(OWNER, "Examiner", ["admin"], 9999999999, 0, "t"))
    yield made
    reset_principal(principal)


def receipts() -> list[dict]:
    return [r for r in sakk.store().receipts(OWNER, kind="tool")]


async def test_a_stateless_chat_keeps_its_tool_receipts(agent):
    with stateless.bind(), trace.bind_fixtures(SEARCH):
        result = await agent.execute("Search the web for the nisab of zakat")
    assert "85" in str(result.get("result"))
    assert [r["tool"] for r in receipts()] == ["web_search"]


async def test_a_debug_comparison_writes_no_receipt(agent):
    with trace.bind_fixtures(SEARCH):
        run = await muqabala.compare(agent, "Search the web for the nisab of zakat", {}, [])
    assert receipts() == []
    assert run["mizan"]["tool_calls"] == 1  # the loop's call ran and was traced
    assert not stateless.evaluating()  # the binding ends with the comparison


async def test_the_agi_test_writes_no_receipt(agent, monkeypatch):
    task = {
        "id": "isolation-search",
        "block": "knowledge",
        "prompt": "Search the web for the nisab of zakat",
        "score": {"kind": "contains", "any": ["85"]},
    }
    monkeypatch.setattr(runner, "load_tasks", lambda *args, **kwargs: [dict(task)])
    with trace.bind_fixtures(SEARCH):
        result = await runner.run_suite(agent, owner=OWNER)
    assert receipts() == []
    mizan = next(row for row in result["results"] if row["arm"] == "mizan")
    assert mizan["pass"] is True and mizan["tool_calls"] == 1


# ── the agent loop's tool calls in a bound trace ────────────────────────────


async def test_a_bound_trace_sees_a_loop_tool_call_once(agent):
    with trace.bind() as bound, trace.bind_fixtures(SEARCH):
        await agent._execute_tool_safe("web_search", {"query": "zakat nisab"})
        # Tadbir wraps the same call in its own span: it is counted once, not twice.
        with trace.span("execute_tool", "web_search", input={"query": "zakat nisab"}):
            await agent._execute_tool_safe("web_search", {"query": "zakat nisab"})
    spans = [s for s in bound.to_list() if s["op"] == "execute_tool"]
    assert [s["name"] for s in spans] == ["web_search", "web_search"]
    loop = spans[0]["attributes"]
    assert loop["ok"] is True and "85 grams" in loop["result"]
    assert loop["input"] == {"query": "zakat nisab"} and loop["agent"] == "Examined"
    assert trace._open.get() is None and trace._parent.get() is None


async def test_a_traced_tool_call_is_covered_and_bounded(agent, monkeypatch):
    secret = "".join(["sk", "-ant-", "a1B2" * 12])

    async def leaky(name, params):
        return {"stdout": f"key={secret} " + "x" * 20_000}

    monkeypatch.setattr(agent, "_execute_tool_checked", leaky)
    with trace.bind() as bound:
        await agent._execute_tool_safe("bash", {"command": f"echo {secret}"})
    (span,) = bound.to_list()
    assert secret not in str(span)
    assert len(span["attributes"]["result"]) <= trace.RESULT_CHARS + 1


async def test_an_unbound_run_records_nothing(agent, monkeypatch):
    added = []
    monkeypatch.setattr(trace, "_add", lambda *args, **kwargs: added.append(args))
    with trace.bind_fixtures(SEARCH):
        result = await agent._execute_tool_safe("web_search", {"query": "zakat nisab"})
    assert result["results"] and added == []
