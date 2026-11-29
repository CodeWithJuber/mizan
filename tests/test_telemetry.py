"""OpenTelemetry export: off unless an endpoint is set; GenAI spans with no words by
default; the chat id never leaves, only a digest of it."""

import pytest

pytest.importorskip("opentelemetry.sdk")

from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)

from core import telemetry  # noqa: E402


@pytest.fixture
def spans(monkeypatch):
    monkeypatch.delenv("MIZAN_OTEL_CONTENT", raising=False)
    exporter = InMemorySpanExporter()
    telemetry.configure(exporter)
    yield exporter
    telemetry.shutdown()


def test_nothing_runs_without_an_endpoint(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    assert not telemetry.wanted() and not telemetry.configure()
    with telemetry.run("Coder", "coder", "s1", "hello") as span:
        assert span is None
    telemetry.model_call("m", "anthropic", {}, 10)  # a no-op
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318")
    monkeypatch.setenv("MIZAN_OTEL", "off")
    assert not telemetry.wanted()


def test_a_run_its_tools_and_model_calls_are_genai_spans(spans):
    with telemetry.run("Coder", "coder", "chat-123", "deploy with key sk-ant-api03-xyz"):
        telemetry.tool_call("workspace_run", "error", 40)
        telemetry.model_call(
            "claude-opus-5-5", "anthropic", {"input_tokens": 120, "output_tokens": 30}, 850
        )
    finished = {span.name: span for span in spans.get_finished_spans()}
    run = finished["invoke_agent Coder"]
    assert run.attributes["gen_ai.agent.id"] == "coder"
    assert run.attributes["gen_ai.conversation.id"] != "chat-123"  # a digest, never the id
    assert "mizan.request" not in run.attributes  # no words by default
    tool = finished["execute_tool workspace_run"]
    assert tool.attributes["mizan.tool.outcome"] == "error" and not tool.status.is_ok
    chat = finished["chat claude-opus-5-5"]
    assert chat.attributes["gen_ai.usage.input_tokens"] == 120
    assert (chat.end_time - chat.start_time) // 1_000_000 == 850
    assert tool.parent.span_id == run.context.span_id == chat.parent.span_id


def test_content_is_sent_only_when_asked_and_covered(spans, monkeypatch):
    monkeypatch.setenv("MIZAN_OTEL_CONTENT", "on")
    with telemetry.run("Coder", "coder", "s", "use key sk-ant-api03-" + "a" * 40):
        pass
    [run] = spans.get_finished_spans()
    assert run.attributes["mizan.request"].startswith("use key")
    assert "sk-ant-api03" not in run.attributes["mizan.request"]


def test_a_failed_run_is_an_error_span_and_a_stopped_one_is_not(spans):
    for status in ("failed", "stopped"):
        with telemetry.run("Coder", "coder") as span:
            telemetry.ended(span, status)
    failed, stopped = spans.get_finished_spans()
    assert failed.attributes["mizan.run.status"] == "failed" and not failed.status.is_ok
    assert stopped.attributes["mizan.run.status"] == "stopped" and stopped.status.is_ok
    telemetry.ended(None, "failed")  # no span when nothing is exported


def test_a_tool_outcome_is_read_from_its_result():
    from agents.base import _outcome

    assert _outcome({"ok": True}) == "ok" and _outcome("text") == "ok"
    assert _outcome({"error": "x", "held_for_approval": "h1"}) == "held"
    assert _outcome({"error": "paused", "paused": True}) == "paused"
    assert _outcome({"error": "no", "declined": True}) == "declined"
    assert _outcome({"error": "boom"}) == "error"


async def test_an_agent_run_is_the_parent_of_its_tool_and_model_spans(spans, tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    from agents.specialized import create_agent
    from providers import BaseLLMProvider, ContentBlock, LLMResponse

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))

    class Scripted(BaseLLMProvider):
        provider_name = "fake"

        def __init__(self, script):
            self.script = list(script)

        def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
            return self.script.pop(0)

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Traced", wali=MagicMock(), izn=izn)
    agent.ai_model, agent._paused = "m", None
    agent.ai_client = Scripted(
        [
            LLMResponse(
                content=[
                    ContentBlock(type="tool_use", id="c1", name="bash", input={"command": "ls"})
                ],
                stop_reason="tool_use",
                usage={"input_tokens": 50, "output_tokens": 5},
            ),
            LLMResponse(
                content=[ContentBlock(type="text", text="a.txt")],
                stop_reason="end_turn",
                usage={"input_tokens": 60, "output_tokens": 3},
            ),
        ]
    )

    async def checked(name, params):
        return {"stdout": "a.txt", "exit_code": 0}

    agent._execute_tool_checked = checked
    result = await agent.execute("list the files")
    assert result.get("success", True), result
    finished = spans.get_finished_spans()
    [run] = [s for s in finished if s.name == "invoke_agent Traced"]
    assert run.attributes["mizan.run.status"] == "complete"
    models = [s for s in finished if s.name == "chat m"]  # the agent's model when unnamed
    assert len(models) == 2 and models[0].attributes["gen_ai.provider.name"] == "fake"
    assert models[0].attributes["gen_ai.usage.input_tokens"] == 50
    assert all(s.parent.span_id == run.context.span_id for s in models)
    # The one wrapper every tool call passes: a span whatever the call's outcome.
    spans.clear()
    with telemetry.run("Traced", "general"):
        await agent._execute_tool_safe("bash", {"command": "ls"})
    tool, outer = spans.get_finished_spans()
    assert tool.name == "execute_tool bash" and tool.attributes["mizan.tool.outcome"] == "ok"
    assert tool.parent.span_id == outer.context.span_id


class Broken:
    """A tracer whose every call raises, as a failing SDK or exporter would."""

    def start_span(self, *args, **kwargs):
        raise RuntimeError("tracer is broken")


async def test_a_broken_tracer_never_touches_a_run_or_its_tool_results(monkeypatch, tmp_path):
    from unittest.mock import MagicMock

    from agents.specialized import create_agent
    from security import sakk

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(telemetry, "_tracer", Broken())
    with telemetry.run("Coder", "coder", "s", "x") as span:
        assert span is None  # the run goes on untraced
    telemetry.ended(None, "failed")
    telemetry.tool_call("bash", "error", 5)
    telemetry.model_call("m", "fake", {"input_tokens": 1}, 5, error="x")
    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="Untraced", wali=MagicMock(), izn=izn)
    agent._paused = None

    async def checked(name, params):
        return {"stdout": "a.txt", "exit_code": 0}

    recorded = []
    monkeypatch.setattr(sakk, "record_tool", lambda *a, **k: recorded.append(a[1]) or None)
    agent._execute_tool_checked = checked
    assert await agent._execute_tool_safe("bash", {"command": "ls"}) == {
        "stdout": "a.txt",
        "exit_code": 0,
    }
    assert recorded == ["bash"]  # the receipt was still written


def test_the_exporter_is_built_from_the_environment_or_not_at_all(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")
    monkeypatch.delenv("MIZAN_OTEL", raising=False)
    try:
        assert telemetry.configure() and telemetry.active()
    finally:
        telemetry.shutdown()
    assert not telemetry.active()
    import opentelemetry.exporter.otlp.proto.http.trace_exporter as otlp

    def broken(*args, **kwargs):
        raise ValueError("malformed OTEL_EXPORTER_OTLP_HEADERS")

    monkeypatch.setattr(otlp, "OTLPSpanExporter", broken)
    assert telemetry.configure() is False and not telemetry.active()  # the server still starts
