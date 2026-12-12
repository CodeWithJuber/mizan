"""An overload the provider reports in the middle of a stream is not the end of the
answer: nothing shown yet means the call is sent again, text already shown is kept and
continued once, and no tool ever runs twice (R20, docs/chat-limits-and-metrics.md)."""

import json
from unittest.mock import AsyncMock

import anthropic
import httpx2
import pytest

from agents.provider_limits import ProviderLimits
from agents.specialized import create_agent
from providers import (
    AnthropicProvider,
    BaseLLMProvider,
    ContentBlock,
    LLMResponse,
    provider_error_status,
    provider_retry_delay,
)

SCHEMAS = [{"name": "workspace_read", "description": "d", "input_schema": {"type": "object"}}]


def stream_error(kind: str = "overloaded_error", message: str = "Overloaded"):
    """What the SDK raises for an ``error`` event inside a stream that began with 200."""
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": kind, "message": message}}
    return anthropic.APIStatusError(
        str(body), response=httpx2.Response(200, request=request), body=body
    )


class Stream:
    """A native stream: ``chunks`` of text, then ``error`` raised or ``final`` returned."""

    def __init__(self, chunks=(), *, error=None, final=None):
        self.chunks, self.error, self.final = list(chunks), error, final

    def set_progress_callback(self, callback):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    @property
    def text_stream(self):
        yield from self.chunks
        if self.error is not None:
            raise self.error

    def get_final_response(self):
        return self.final or LLMResponse(
            [ContentBlock(type="text", text="".join(self.chunks))], "end_turn", "fixture"
        )


class Scripted(BaseLLMProvider):
    provider_name = "fixture"

    def __init__(self, streams):
        self.streams, self.requests = list(streams), []

    def stream(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs.get("messages"), default=str)))
        return self.streams.pop(0)

    def create(self, **kwargs):
        raise AssertionError("a failed stream must not be replayed as a blocking call")


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    monkeypatch.setattr("agents.base.provider_limits", lambda: ProviderLimits(5.0, 5.0, 10.0))
    # The wait before a re-send is random; here it is nothing.
    monkeypatch.setattr(
        "agents.base.provider_retry_delay",
        lambda exc, attempt: None if provider_retry_delay(exc, attempt) is None else 0.0,
    )
    result = create_agent("general")
    result.ai_model = "fixture-model"
    return result


async def loop(agent, task="summarise the notes"):
    chunks = []
    async for chunk in agent._agentic_loop(
        "sys", [{"role": "user", "content": task}], SCHEMAS, True, task
    ):
        chunks.append(chunk)
    return chunks


# ── What counts as "the provider was unavailable" ──────────────────────────


@pytest.mark.parametrize(
    "kind, status",
    [("overloaded_error", 529), ("api_error", 500), ("rate_limit_error", 429)],
)
def test_an_error_event_inside_a_stream_counts_as_its_http_status(kind, status):
    exc = stream_error(kind)
    assert exc.status_code == 200  # the stream itself had begun
    assert provider_error_status(exc) == status
    assert provider_retry_delay(exc, 0, rng=lambda: 0.5) is not None


def test_other_errors_inside_a_stream_are_never_sent_again():
    for kind in ("invalid_request_error", "authentication_error", "permission_error"):
        exc = stream_error(kind)
        assert provider_error_status(exc) == 200
        assert provider_retry_delay(exc, 0) is None
    # A body that is not the provider's error shape proves nothing.
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    odd = anthropic.APIStatusError(
        "x", response=httpx2.Response(200, request=request), body="overloaded_error"
    )
    assert provider_retry_delay(odd, 0) is None


def test_the_sdk_raises_that_shape_for_an_overload_mid_stream():
    start = {
        "id": "msg-fixture",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 11, "output_tokens": 1},
    }
    events = [
        {"type": "message_start", "message": start},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Part one, "},
        },
        {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
    ]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()

    def respond(request):
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    provider = AnthropicProvider(api_key="t" * 16)  # a placeholder, built at run time
    original = provider._client
    provider._client = original.with_options(
        http_client=httpx2.Client(transport=httpx2.MockTransport(respond), trust_env=False),
        max_retries=0,
    )
    original.close()
    seen = []
    with pytest.raises(anthropic.APIStatusError) as raised:
        stream = provider.stream("claude-opus-5-5", 256, "s", [{"role": "user", "content": "x"}])
        with stream as live:
            for chunk in live.text_stream:
                seen.append(chunk)
    assert "".join(seen) == "Part one, "
    assert provider_error_status(raised.value) == 529
    assert provider_retry_delay(raised.value, 0) is not None


# ── What the loop does with it ─────────────────────────────────────────────


async def test_an_overload_before_any_text_sends_the_call_again(agent):
    agent.ai_client = Scripted([Stream(error=stream_error()), Stream(["All of it."])])
    chunks = await loop(agent)
    assert "".join(chunks) == "All of it."
    first, second = agent.ai_client.requests
    assert first == second  # the same request, nothing added


async def test_an_overload_after_text_keeps_it_and_continues_once(agent):
    agent.ai_client = Scripted(
        [Stream(["Part one, "], error=stream_error()), Stream(["part two."])]
    )
    chunks = await loop(agent)
    assert "".join(chunks) == "Part one, part two."
    again = agent.ai_client.requests[1]
    # What the person already read is history, and the model is told to go on from it.
    assert again[-2] == {"role": "assistant", "content": [{"type": "text", "text": "Part one, "}]}
    assert again[-1]["role"] == "user"
    assert "interrupted" in again[-1]["content"] and "do not repeat" in again[-1]["content"]


async def test_a_second_overload_after_text_ends_the_run_with_the_provider_error(agent):
    agent.ai_client = Scripted(
        [
            Stream(["Part one, "], error=stream_error()),
            Stream(["part two, "], error=stream_error()),
            Stream(["never asked for."]),
        ]
    )
    with pytest.raises(anthropic.APIStatusError):
        await loop(agent)
    assert len(agent.ai_client.requests) == 2


async def test_an_error_that_is_not_an_overload_is_not_continued(agent):
    agent.ai_client = Scripted(
        [Stream(["Part one, "], error=stream_error("invalid_request_error")), Stream(["x"])]
    )
    with pytest.raises(anthropic.APIStatusError):
        await loop(agent)
    assert len(agent.ai_client.requests) == 1


async def test_a_tool_runs_once_however_the_stream_before_it_ended(agent):
    ran = []

    async def run_tool(name, params):
        ran.append(name)
        return {"ok": True, "content": "notes"}

    agent._execute_tool_safe = run_tool
    call = LLMResponse(
        [ContentBlock(type="tool_use", id="t1", name="workspace_read", input={"path": "a.md"})],
        "tool_use",
        "fixture",
    )
    agent.ai_client = Scripted(
        [
            Stream(error=stream_error()),  # cut while the tool call was being written
            Stream(final=call),
            Stream(["Read it: "], error=stream_error()),  # cut after the tool had run
            Stream(["two notes."]),
        ]
    )
    chunks = await loop(agent, "read a.md")
    assert ran == ["workspace_read"]
    assert "".join(c for c in chunks if not c.startswith("\n[Tool:")) == "Read it: two notes."


async def test_a_run_that_stays_overloaded_says_the_provider_was_unavailable(agent):
    agent.ai_client = Scripted([Stream(error=stream_error()) for _ in range(4)])
    result = await agent.execute("answer", stream_callback=AsyncMock())
    assert result["success"] is False
    assert result["error_code"] == "provider_unavailable"
    assert result["provider_status"] == 529


def test_the_person_is_told_what_happened_and_what_to_do():
    from api.main import chat_failure_payload

    for code in ("provider_unavailable", "provider_timeout"):
        said = chat_failure_payload({"success": False, "error_code": code, "provider_status": 529})
        assert said["code"] == code
        # Plain words: what is kept, and the next step. No transport vocabulary.
        assert "kept above" in said["message"] and "Ask again" in said["message"]
        assert "upstream" not in said["message"] and "fallback" not in said["message"]
