"""OpenTelemetry export of MIZAN's runs (GenAI semantic conventions), off unless asked.

Set ``OTEL_EXPORTER_OTLP_ENDPOINT`` (or ``OTEL_EXPORTER_OTLP_TRACES_ENDPOINT``) and MIZAN
sends each run as traces over OTLP/HTTP to any collector that reads them (an
OpenTelemetry collector, Grafana Tempo, Jaeger, Langfuse, Opik, Phoenix):

- ``invoke_agent <agent>`` per run (``gen_ai.agent.name``, ``gen_ai.agent.id``,
  ``gen_ai.conversation.id`` as a SHA-256 prefix of the chat id, never the chat id),
- ``execute_tool <tool>`` per tool call (``gen_ai.tool.name``, its outcome),
- ``chat <model>`` per model call (``gen_ai.request.model``, ``gen_ai.provider.name``,
  ``gen_ai.usage.input_tokens`` / ``output_tokens``, its duration).

No words leave: no prompt, answer, tool input or result, unless the administrator sets
``MIZAN_OTEL_CONTENT=on``; even then only the request's first 1,000 characters with
secrets covered by Satr. Headers for the collector (an API key) come from the standard
``OTEL_EXPORTER_OTLP_HEADERS``. ``MIZAN_OTEL=off`` turns it off with an endpoint set.
With nothing set, every function here returns at once.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger("mizan.telemetry")

_tracer: Any = None
_provider: Any = None


def wanted() -> bool:
    if os.getenv("MIZAN_OTEL", "on").strip().lower() in {"off", "0", "false", "no"}:
        return False
    return bool(
        os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    )


def content() -> bool:
    return os.getenv("MIZAN_OTEL_CONTENT", "off").strip().lower() in {"on", "1", "true", "yes"}


def configure(exporter: Any = None) -> bool:
    """Start exporting (at startup). ``exporter``: tests pass an in-memory one.

    Never stops the server: a missing package or an exporter that cannot be built (a
    malformed ``OTEL_*`` setting) is logged and nothing is exported."""
    global _tracer, _provider
    if exporter is None and not wanted():
        return False
    try:
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

        try:
            from _version import __version__
        except ImportError:  # imported from outside backend/
            __version__ = "unknown"
        resource = Resource.create({"service.name": "mizan", "service.version": __version__})
        provider = TracerProvider(resource=resource)
        if exporter is None:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        else:
            provider.add_span_processor(SimpleSpanProcessor(exporter))
    except Exception as exc:  # noqa: BLE001 - tracing is optional; the server still starts
        logger.warning("[OTEL] not exporting traces: %s: %s", type(exc).__name__, exc)
        return False
    _provider, _tracer = provider, provider.get_tracer("mizan")
    logger.info("[OTEL] exporting traces")
    return True


def shutdown() -> None:
    global _tracer, _provider
    provider = _provider
    # Calls still running see no tracer from here on; the provider then sends what is batched.
    _tracer, _provider = None, None
    if provider is not None:
        try:
            provider.shutdown()
        except Exception:  # noqa: BLE001 - never blocks shutting down
            logger.debug("[OTEL] shutdown failed", exc_info=True)


def active() -> bool:
    return _tracer is not None


def _chat(session: str) -> str:
    return hashlib.sha256(session.encode()).hexdigest()[:16] if session else ""


def _error(span: Any, description: str | None = None) -> None:
    from opentelemetry.trace import Status, StatusCode

    span.set_status(Status(StatusCode.ERROR, description))


# Every function below reads the tracer once and never raises into its caller: a run,
# a tool call and a model call go on whatever the tracing does.


@contextmanager
def run(agent: str, agent_id: str, session: str = "", request: str = "") -> Iterator[Any]:
    """One run: the parent of its tool and model spans (``None`` when nothing is exported)."""
    tracer, span, token = _tracer, None, None
    if tracer is not None:
        try:
            from opentelemetry import context, trace

            attributes: dict[str, Any] = {
                "gen_ai.operation.name": "invoke_agent",
                "gen_ai.agent.name": agent,
                "gen_ai.agent.id": agent_id,
            }
            if session:
                attributes["gen_ai.conversation.id"] = _chat(session)
            if content() and request:
                from security.satr import cover_text

                attributes["mizan.request"] = cover_text(request[:1000])
            span = tracer.start_span(f"invoke_agent {agent}", attributes=attributes)
            token = context.attach(trace.set_span_in_context(span))
        except Exception:  # noqa: BLE001 - the run goes on untraced
            logger.debug("[OTEL] run span not started", exc_info=True)
            if span is not None:
                span.end()
            span, token = None, None
    try:
        yield span
    finally:
        if span is not None:
            try:
                from opentelemetry import context

                if token is not None:
                    context.detach(token)
                span.end()
            except Exception:  # noqa: BLE001 - never breaks the run's ending
                logger.debug("[OTEL] run span not ended", exc_info=True)


def ended(span: Any, status: str) -> None:
    """How the run ended (complete, failed, stopped, raised); failed and raised are errors."""
    if span is None:
        return
    try:
        span.set_attribute("mizan.run.status", status)
        if status in ("failed", "raised"):
            _error(span)
    except Exception:  # noqa: BLE001 - never breaks the run's ending
        logger.debug("[OTEL] run status not set", exc_info=True)


def tool_call(name: str, outcome: str, duration_ms: float) -> None:
    """One finished tool call, with its real duration (a child of the run's span)."""
    tracer = _tracer
    if tracer is None:
        return
    try:
        end = time.time_ns()
        span = tracer.start_span(
            f"execute_tool {name}",
            attributes={
                "gen_ai.operation.name": "execute_tool",
                "gen_ai.tool.name": name,
                "mizan.tool.outcome": outcome,
            },
            start_time=end - int(max(0.0, duration_ms) * 1_000_000),
        )
        if outcome == "error":
            _error(span)
        span.end(end_time=end)
    except Exception:  # noqa: BLE001 - never touches the tool's result or its receipt
        logger.debug("[OTEL] tool span not recorded", exc_info=True)


def model_call(
    model: str, provider: str, usage: dict | None, latency_ms: float, error: str = ""
) -> None:
    """One finished model call, recorded after the fact with its real duration."""
    tracer = _tracer
    if tracer is None:
        return
    try:
        end = time.time_ns()
        usage = usage or {}
        attributes: dict[str, Any] = {
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": model,
            "gen_ai.provider.name": provider,
        }
        for ours, theirs in (
            ("input_tokens", "gen_ai.usage.input_tokens"),
            ("output_tokens", "gen_ai.usage.output_tokens"),
        ):
            if isinstance(usage.get(ours), int):
                attributes[theirs] = usage[ours]
        span = tracer.start_span(
            f"chat {model}",
            attributes=attributes,
            start_time=end - int(max(0.0, latency_ms) * 1_000_000),
        )
        if error:
            _error(span, error[:200])
        span.end(end_time=end)
    except Exception:  # noqa: BLE001 - never touches the answer
        logger.debug("[OTEL] model span not recorded", exc_info=True)
