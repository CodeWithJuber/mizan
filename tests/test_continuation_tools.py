"""A cut-off answer is continued with the same tools on the request, told that none may
be called, instead of with its tools taken away: on Claude a changed tool set costs the
thinking kept so far and one more request (R20, docs/chat-limits-and-metrics.md)."""

import json

import httpx2
import pytest

import providers
from agents.specialized import create_agent
from providers import TOOLS_HELD, AnthropicProvider, BaseLLMProvider, ContentBlock, LLMResponse

SCHEMAS = [
    {"name": name, "description": "d", "input_schema": {"type": "object"}}
    for name in ("workspace_read", "workspace_edit")
]


def text(words, stop="end_turn"):
    return LLMResponse([ContentBlock(type="text", text=words)], stop, "fixture")


def call(name="workspace_read"):
    return LLMResponse(
        [ContentBlock(type="tool_use", id="t1", name=name, input={"path": "a.py"})],
        "tool_use",
        "fixture",
    )


class Recording(BaseLLMProvider):
    """Records each request's tool names and whether they were on hold."""

    provider_name = "fixture"

    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        names = [tool["name"] for tool in tools or []]
        self.requests.append({"tools": names, "held": TOOLS_HELD.get()})
        return self.responses.pop(0)


class Holding(Recording):
    holds_tools = True


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_BUDGET_WARNINGS", "off")
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    result = create_agent("general")
    result.ai_model = "fixture-model"

    async def run_tool(name, params):
        result.ran.append(name)
        return {"ok": True}

    result.ran = []
    result._execute_tool_safe = run_tool
    return result


async def loop(agent, task="explain a.py at length"):
    return [
        chunk
        async for chunk in agent._agentic_loop(
            "sys", [{"role": "user", "content": task}], SCHEMAS, False, task
        )
    ]


async def test_a_continuation_keeps_the_same_tools_on_hold(agent):
    agent.ai_client = Holding([text("part one, ", stop="max_tokens"), text("part two.")])
    chunks = await loop(agent)
    assert "".join(chunks) == "part one, part two."
    first, second = agent.ai_client.requests
    assert first["tools"] and first["held"] is False
    assert second == {"tools": first["tools"], "held": True}


async def test_the_wrap_up_at_the_step_budget_keeps_them_on_hold_too(agent):
    agent.config["max_steps"] = 1
    agent.ai_client = Holding([call(), text("Read a.py; the rest is left.")])
    await loop(agent, "read a.py")
    first, second = agent.ai_client.requests
    assert second == {"tools": first["tools"], "held": True}
    assert agent.ran == ["workspace_read"]


async def test_a_provider_that_cannot_hold_tools_is_sent_none_as_before(agent):
    agent.ai_client = Recording([text("part one, ", stop="max_tokens"), text("part two.")])
    await loop(agent)
    first, second = agent.ai_client.requests
    assert first["tools"] and second == {"tools": [], "held": False}


async def test_a_tool_asked_for_in_a_continuation_is_still_never_run(agent):
    agent.ai_client = Holding([text("part one, ", stop="max_tokens"), call("workspace_edit")])
    with pytest.raises(RuntimeError, match="no tool ran"):
        await loop(agent)
    assert agent.ran == []


async def test_the_hold_never_leaks_into_the_next_request(agent):
    agent.ai_client = Holding([text("part one, ", stop="max_tokens"), text("part two.")])
    await loop(agent)
    assert TOOLS_HELD.get() is False
    agent.ai_client = Holding([text("A new answer.")])
    await loop(agent, "another question")
    assert agent.ai_client.requests == [{"tools": [s["name"] for s in SCHEMAS], "held": False}]


# ── What reaches the API ───────────────────────────────────────────────────


def sent_by(provider_call):
    seen = []

    def respond(request):
        seen.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "msg-fixture",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": "ok"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 3, "output_tokens": 1},
            },
        )

    provider = AnthropicProvider("test-placeholder")
    original = provider._client
    provider._client = original.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(respond), trust_env=False)
    )
    original.close()
    provider_call(provider)
    return seen[0]


def test_tools_on_hold_are_sent_with_a_choice_of_none(monkeypatch):
    monkeypatch.setattr(providers, "_DISPLAY_REFUSED", set())
    ask = [{"role": "user", "content": "x"}]

    def held(provider):
        hold = TOOLS_HELD.set(True)
        try:
            provider.create("claude-opus-5-5", 64, "s", ask, tools=SCHEMAS)
        finally:
            TOOLS_HELD.reset(hold)

    body = sent_by(held)
    assert [tool["name"] for tool in body["tools"]] == [s["name"] for s in SCHEMAS]
    assert body["tool_choice"] == {"type": "none"}

    free = sent_by(lambda provider: provider.create("claude-opus-5-5", 64, "s", ask, tools=SCHEMAS))
    assert "tool_choice" not in free

    def held_without_tools(provider):
        hold = TOOLS_HELD.set(True)
        try:
            provider.create("claude-opus-5-5", 64, "s", ask)
        finally:
            TOOLS_HELD.reset(hold)

    bare = sent_by(held_without_tools)
    assert "tools" not in bare and "tool_choice" not in bare


def test_only_the_native_claude_provider_says_it_can_hold_tools():
    assert AnthropicProvider.holds_tools is True
    assert BaseLLMProvider.holds_tools is False
