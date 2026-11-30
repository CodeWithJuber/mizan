# Traces (OpenTelemetry)

MIZAN can send every run as traces to any OpenTelemetry collector (an OpenTelemetry
Collector, Grafana Tempo, Jaeger, Langfuse, Opik, Phoenix). It is off until an endpoint is
set; with none set, nothing is built and nothing is sent (`backend/core/telemetry.py`).

## Turning it on

Set the first three in `.env` or in Settings → Developer → System settings (the endpoint
and headers apply at restart, the content choice at once):

| Setting | What it does |
|---------|--------------|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | The collector, OTLP over HTTP, e.g. `http://collector:4318` |
| `OTEL_EXPORTER_OTLP_HEADERS` | Headers the collector needs, e.g. `Authorization=Bearer …` (a sealed secret setting) |
| `MIZAN_OTEL_CONTENT` | `true`: also send each run's request, its first 1,000 characters, with secrets covered by Satr. `false` by default |
| `MIZAN_OTEL` | `.env` only: `off` stops exporting even with an endpoint set |

`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` (`.env`) works instead of the endpoint for traces only,
and the other standard `OTEL_*` variables of the OTLP exporter apply too (timeouts,
certificates, compression). Spans are sent in batches; the ones still waiting are sent when
the server stops. Tracing never stops MIZAN or a run: a missing package or an exporter that
cannot be built is logged at startup and nothing is exported, and a span that fails is
dropped.

## What is sent

Names and attributes follow the OpenTelemetry semantic conventions for generative AI.

| Span | When | Attributes |
|------|------|------------|
| `invoke_agent <agent>` | each run (a sub-agent's run is its child) | `gen_ai.agent.name`, `gen_ai.agent.id`, `gen_ai.conversation.id` (the first 16 hex of the SHA-256 of the chat id, never the id), `mizan.run.status` (complete, failed, stopped, raised; failed and raised are errors) |
| `execute_tool <tool>` | each tool call, whatever its outcome | `gen_ai.tool.name`, `mizan.tool.outcome` (ok, error, held, paused, declined), its real duration |
| `chat <model>` | each model call | `gen_ai.request.model`, `gen_ai.provider.name`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, its real duration |

The service is `mizan` with its version. No words leave unless `MIZAN_OTEL_CONTENT` is on:
no prompt, answer, tool input or result, no person's id and no chat id. For the words of a
run, use its record (Settings → Oversight → Your recent runs, `docs/oversight.md`), which
stays on the server.
