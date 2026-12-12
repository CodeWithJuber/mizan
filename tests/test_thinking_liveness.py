"""A long think is not read as a dead call, and the notes a model writes between tool
calls reach the run's timeline, never its answer (R20, docs/chat-limits-and-metrics.md)."""

import asyncio
import json
import threading
from unittest.mock import AsyncMock

import anthropic
import httpx2
import pytest

import providers
from agents.events import bind_event_sink
from agents.provider_limits import ProviderLimits, provider_limits
from agents.specialized import create_agent
from providers import (
    INTERRUPTED_NOTE,
    AnthropicProvider,
    BaseLLMProvider,
    ContentBlock,
    LLMResponse,
    thinking_display,
)


@pytest.fixture(autouse=True)
def fresh_display(monkeypatch):
    monkeypatch.delenv("MIZAN_ANTHROPIC_THINKING_DISPLAY", raising=False)
    monkeypatch.setattr(providers, "_DISPLAY_REFUSED", set())


def message(content, stop_reason="end_turn"):
    return {
        "id": "msg-fixture",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 5},
    }


def provider_with(handler):
    provider = AnthropicProvider(api_key="t" * 16)  # a placeholder, built at run time
    original = provider._client
    provider._client = original.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler), trust_env=False)
    )
    original.close()
    return provider


def sse(events: list[dict]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def streamed(model: str, note: str, answer: str = "Done.") -> list[dict]:
    """A message whose first block is a thinking block holding ``note``."""
    start = message([], stop_reason=None)
    start["model"] = model
    return [
        {"type": "message_start", "message": start},
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": "", "signature": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": note},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "sig-1"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {
            "type": "content_block_delta",
            "index": 1,
            "delta": {"type": "text_delta", "text": answer},
        },
        {"type": "content_block_stop", "index": 1},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 9},
        },
        {"type": "message_stop"},
    ]


# ── The request ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "model, display",
    [
        ("claude-opus-5-5", "updates"),
        ("anthropic/claude-opus-5-5", "updates"),
        ("claude-fable-5-1", "updates"),
        ("claude-opus-4-8", "summarized"),
        ("claude-sonnet-5", "summarized"),
        ("claude-sonnet-4-5", None),
        ("gpt-5", None),
    ],
)
def test_each_model_gets_the_thinking_display_it_documents(model, display):
    assert thinking_display(model) == display


def test_the_request_asks_for_progress_notes_with_their_beta():
    seen = []

    def respond(request):
        seen.append((request, json.loads(request.content)))
        return httpx2.Response(200, json=message([{"type": "text", "text": "ok"}]))

    provider_with(respond).create("claude-opus-5-5", 64, "s", [{"role": "user", "content": "x"}])
    request, body = seen[0]
    assert body["thinking"] == {"type": "adaptive", "display": "updates"}
    assert "thinking-display-updates-2026-08-18" in request.headers["anthropic-beta"]


def test_a_summarizing_model_sends_no_updates_beta_and_older_ones_nothing(monkeypatch):
    seen = []

    def respond(request):
        seen.append((request, json.loads(request.content)))
        return httpx2.Response(200, json=message([{"type": "text", "text": "ok"}]))

    provider = provider_with(respond)
    provider.create("claude-opus-4-8", 64, "s", [{"role": "user", "content": "x"}])
    provider.create("claude-sonnet-4-5", 64, "s", [{"role": "user", "content": "x"}])
    (summarizing, body), (_older, older) = seen
    assert body["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert "thinking-display-updates" not in summarizing.headers.get("anthropic-beta", "")
    assert "thinking" not in older
    monkeypatch.setenv("MIZAN_ANTHROPIC_THINKING_DISPLAY", "off")
    provider.create("claude-opus-5-5", 64, "s", [{"role": "user", "content": "x"}])
    assert "thinking" not in seen[-1][1]


def test_a_refused_display_is_sent_again_once_without_it_and_remembered():
    bodies = []

    def respond(request):
        body = json.loads(request.content)
        bodies.append((request, body))
        if "thinking" in body:
            return httpx2.Response(
                400,
                json={
                    "type": "error",
                    "error": {
                        "type": "invalid_request_error",
                        "message": "thinking.display: unknown value 'updates'",
                    },
                },
            )
        return httpx2.Response(200, json=message([{"type": "text", "text": "done"}]))

    provider = provider_with(respond)
    response = provider.create("claude-opus-5-5", 64, "s", [{"role": "user", "content": "x"}])
    assert response.content[0].text == "done" and len(bodies) == 2
    resent, body = bodies[1]
    assert "thinking" not in body
    assert "thinking-display-updates" not in resent.headers.get("anthropic-beta", "")
    provider.create("claude-opus-5-5", 64, "s", [{"role": "user", "content": "x"}])
    assert len(bodies) == 3  # asked without it at once from then on


def test_another_bad_request_with_thinking_is_still_not_replayed():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx2.Response(
            400,
            json={"type": "error", "error": {"type": "invalid_request_error", "message": "bad"}},
        )

    with pytest.raises(anthropic.BadRequestError):
        provider_with(respond).create(
            "claude-opus-5-5", 64, "s", [{"role": "user", "content": "x"}]
        )
    assert len(calls) == 1


# ── The stream ─────────────────────────────────────────────────────────────


def _read(provider, model):
    stream = provider.stream(model, 256, "s", [{"role": "user", "content": "x"}])
    notes, thinking = [], []
    stream.set_note_callback(notes.append)
    stream.set_thinking_callback(thinking.append)
    with stream as live:
        text = "".join(live.text_stream)
        final = live.get_final_response()
    return text, notes, thinking, final


def test_a_progress_note_is_passed_on_and_never_becomes_answer_text():
    def respond(request):
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse(streamed("claude-opus-5-5", "Reading the config next.")),
        )

    text, notes, thinking, final = _read(provider_with(respond), "claude-opus-5-5")
    assert text == "Done." and notes == ["Reading the config next."]
    assert thinking == [True, False]
    assert [block.type for block in final.content] == ["text"]
    assert "Reading the config" not in final.content[0].text


def test_summaries_and_the_interrupted_sentinel_are_never_notes():
    def respond(request):
        model = json.loads(request.content)["model"]
        note = INTERRUPTED_NOTE if model == "claude-opus-5-5" else "I weigh two readings."
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=sse(streamed(model, note))
        )

    provider = provider_with(respond)
    for model in ("claude-opus-5-5", "claude-opus-4-8"):
        text, notes, thinking, _final = _read(provider, model)
        assert text == "Done." and notes == [] and thinking == [True, False]


# ── The watchdog ───────────────────────────────────────────────────────────


class Thinking:
    """A native stream: a thinking block open for ``hold`` seconds with nothing
    streamed, then ``answer``. ``block=False`` holds the same silence outside one."""

    def __init__(self, hold: float, *, block: bool = True, note: str | None = None):
        self.hold, self.block, self.note = hold, block, note
        self.progress = self.thinking = self.notes = None
        self.closed = threading.Event()

    def set_progress_callback(self, callback):
        self.progress = callback

    def set_thinking_callback(self, callback):
        self.thinking = callback

    def set_note_callback(self, callback):
        self.notes = callback

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def close(self):
        self.closed.set()

    @property
    def text_stream(self):
        if self.block:
            self.thinking(True)
        if self.closed.wait(self.hold):
            return
        if self.block:
            self.thinking(False)
            if self.note:
                self.notes(self.note)
        yield "Done."

    def get_final_response(self):
        return LLMResponse([ContentBlock(type="text", text="Done.")], "end_turn", "fixture")


class Native(BaseLLMProvider):
    provider_name = "fixture"

    def __init__(self, stream):
        self.stream_object, self.posts = stream, 0

    def stream(self, **kwargs):
        self.posts += 1
        return self.stream_object

    def create(self, **kwargs):
        raise AssertionError("a timed-out stream must not be replayed")


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    # 50 ms of silence ends a call, unless a thinking block is open (300 ms).
    monkeypatch.setattr(
        "agents.base.provider_limits", lambda: ProviderLimits(0.05, 0.05, 1.0, thinking=0.3)
    )
    result = create_agent("general")
    result.ai_model = "fixture-model"
    return result


async def test_a_long_think_inside_a_thinking_block_is_not_cut(agent):
    agent.ai_client = Native(Thinking(0.15))
    result = await asyncio.wait_for(agent.execute("answer", stream_callback=AsyncMock()), 3)
    assert result["success"] and "Done." in result["result"]


async def test_the_same_silence_outside_a_thinking_block_still_ends_the_call(agent):
    stream = Thinking(0.15, block=False)
    agent.ai_client = Native(stream)
    result = await asyncio.wait_for(agent.execute("answer", stream_callback=AsyncMock()), 3)
    assert result["error_code"] == "provider_timeout"
    assert result["provider_timeout_phase"] == "first_progress"
    assert stream.closed.is_set()


async def test_a_thinking_block_open_too_long_ends_with_its_own_phase(agent):
    stream = Thinking(0.6)
    agent.ai_client = Native(stream)
    result = await asyncio.wait_for(agent.execute("answer", stream_callback=AsyncMock()), 3)
    assert result["error_code"] == "provider_timeout"
    assert result["provider_timeout_phase"] == "thinking"


async def test_a_note_reaches_the_timeline_and_not_the_answer(agent):
    frames = []

    async def sink(kind, payload):
        frames.append((kind, payload))

    agent.ai_client = Native(Thinking(0.01, note="Reading the config next."))
    with bind_event_sink(sink):
        result = await asyncio.wait_for(agent.execute("answer", stream_callback=AsyncMock()), 3)
    assert result["success"] and "Reading the config" not in result["result"]
    assert ("note", {"text": "Reading the config next."}) in frames


def test_a_note_is_cut_short_and_never_repeats_an_injected_payload():
    from agents.base import progress_note
    from tadbir import amanah

    assert progress_note("   ") is None
    assert len(progress_note("word " * 400) or "") <= 600
    with amanah.bind():
        amanah.taint([{"kind": "instruction", "payload": ["evil.example"], "excerpt": "x"}])
        assert "evil.example" not in (progress_note("Opening evil.example now.") or "")


def test_the_thinking_allowance_is_a_bounded_setting(monkeypatch):
    assert provider_limits().thinking == 300
    monkeypatch.setenv("MIZAN_LLM_THINKING_SECONDS", "999999")
    assert provider_limits().thinking == 1800
    monkeypatch.setenv("MIZAN_LLM_THINKING_SECONDS", "nan")
    assert provider_limits().thinking == 300
