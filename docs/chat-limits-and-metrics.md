# Chat output limits and metric provenance

An answer that contains only a length-limit warning is not a successful answer.
An empty, length-limited provider response is asked once more at low reasoning
effort; a second one ends with the safe `output_budget_exhausted` code. Mizan
does not replay tools, count that result as successful learning, or substitute
private provider reasoning for answer text. Visible truncated answers continue
text-only, up to `MIZAN_CHAT_MAX_CONTINUATIONS` times (default 20; see
[Unlimited conversations](#unlimited-conversations)).

The per-call output budget defaults to the selected model's own output cap (up
to 16,000 tokens per call, so one call stays inside its wait limit; longer
answers continue automatically; the live Anthropic Models API and OpenRouter catalog supply
the caps, with a static table as fallback). Configure it with an agent's
`max_output_tokens` setting or `MIZAN_CHAT_MAX_OUTPUT_TOKENS`; the allowed range
is 256 up to the model cap (at most 128,000). Emotion/tone rules no longer
determine this budget. These are application bounds, not a promise of unlimited
answers or provider availability.

Claude requests use API version `2026-10-21` (anthropic SDK 2.x): no sampling
parameters (`MIZAN_CHAT_TEMPERATURE` applies to other providers only), effort
from `MIZAN_CHAT_EFFORT` (default `high`) on models that support it, automatic
prompt caching (`MIZAN_ANTHROPIC_PROMPT_CACHE`, default on) and, on the current
Opus/Sonnet/Fable models, server-side refusal fallbacks
(`MIZAN_ANTHROPIC_FALLBACKS`, default on). Thinking blocks are sent back
unchanged inside one tool loop. A refusal ends the run with the
`model_refused` code. The reasoning sandwich (`MIZAN_EFFORT_SANDWICH`,
[harness.md](harness.md)) raises one call's effort one step, for the first
call of a loop (planning) and the call after the PreCompletion checklist
(verification); every per-call level, the low-effort retry's too, is clamped
to what the model supports (the same per-model rules as `MIZAN_CHAT_EFFORT`),
so an older model never receives a level it rejects. Agent telemetry and
recalled memory travel with the request context so the system prompt stays
cacheable.

For the two explicitly supported OpenRouter Nemotron 3.5 Super VL IDs, Mizan
requests at most 1,024 reasoning tokens and at most a quarter of the output
budget. Below 2,048 output tokens it disables optional reasoning. Other models
retain their existing request format.

OpenRouter documents that reasoning commonly shares the output limit and can
consume it before any answer text is emitted. The model listing documents
optional reasoning and token-budget support. This mechanism matches a possible
cause of the reported empty length-limit response; a screenshot alone does not
establish the exact reasoning usage of that historical call. References checked
2026-10-26: [reasoning controls](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)
and [model listing](https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free).

## Interrupted streams

An attempted provider POST is never silently replayed after a stream failure,
including failures before visible text. SDK retries are disabled, and the
agent's recovery path cannot make another model call after an attempted call.
Providers that support only buffered output retain their normal adapter.

Wall-clock budgets supplement the provider SDK's socket inactivity timeout:

| Environment setting | Default seconds | Allowed range | Covers |
|---|---:|---:|---|
| `MIZAN_LLM_FIRST_PROGRESS_SECONDS` | 60 | 1–180 | First progress: text, tool arguments or streamed reasoning |
| `MIZAN_LLM_BUFFERED_FIRST_PROGRESS_SECONDS` | 180 | 1–900 | Same, for providers without streaming deltas |
| `MIZAN_LLM_PROGRESS_SECONDS` | 60 | 1–180 | Subsequent meaningful progress |
| `MIZAN_LLM_THINKING_SECONDS` | 300 | 1–1800 | Silence while a Claude thinking block is open (never past the call cap) |
| `MIZAN_LLM_MAX_CALL_SECONDS` | 600 | 1–1800 | Entire provider call |
| `MIZAN_CHAT_RUN_SECONDS` | 1800 | 30–7200 | Context preparation, agent queue and execution |

Comments and keepalives do not extend the progress deadline. Streamed reasoning
does, as liveness only (never as answer text): Claude thinking deltas and the
`reasoning` deltas OpenRouter and OpenAI-compatible providers send. A model that
is visibly reasoning is not cut off as stalled; `MIZAN_LLM_MAX_CALL_SECONDS`
still bounds the whole call. (On 27 Oct 2026 a reasoning model on production
thought for more than 60 s before its first word and was cut off with "exceeded
its wait limit".)

**A long think is not a stall.** A Claude request asks for adaptive thinking with
a display mode fixed per model (`providers.thinking_display`): `updates` on the
models that write short progress notes between tool calls, `summarized` on the
other adaptive models. With the API's default, `omitted`, a thinking block
streams nothing, so a think longer than 60 s was cut off as `provider_timeout`.
While a thinking block is open (from its start event to its stop event) the
call may be silent for up to `MIZAN_LLM_THINKING_SECONDS`; outside one the 60 s
rule stands. Each progress note becomes a plain status line in the run's
timeline (a `note` event, scrubbed by Amanah like an answer); it is never answer
text and is never kept. Reasoning summaries are neither shown nor kept. The mode
is fixed per model, never changed between calls, so the prompt cache and the
thinking kept across tool calls stay valid (D-0082).
A local timeout closes the stream where supported; it cannot establish whether
the upstream provider stopped or charged for its work.

**Out of provider credit (HTTP 402).** OpenRouter refuses a request before
generating anything when its `max_tokens` would cost more than the account's
credit, and says how many tokens it can afford ("can only afford 1570").
MIZAN then sends the same request once more with that limit
(`providers.affordable_tokens`), and otherwise answers with `error_code:
provider_credit`, which says an administrator needs to add credit. (On 27 Oct
2026 the production account's credit ran out; requests above about 1,000
output tokens were refused.)

**A dropped connection does not stop the run.** Phones switch networks, lock
their screens and pause background tabs, and a proxy may restart. The run
belongs to the server, not to the connection: when the reader disconnects, or
stops reading for `SEND_TIMEOUT_SECONDS`, the server stops sending to it and the
run goes on to finish and save its answer, within `MIZAN_CHAT_RUN_SECONDS`. The
run-state endpoint reports it as active until then; the app polls it and then
reads the saved answer from history. Only the Stop button cancels a run:
`POST /api/chat/{session_id}/stop` (optionally with the `request_id` it names)
cancels the owner's active run, saves what was produced, and records the reason
`user_stopped`. While a recovered run is active, the status banner offers
**Stop this run**.

A Stop is final for the person at once: the answer says "Stopped by you" and
Send is open, while the server may still be cancelling for a moment. The app
then reads run-state quietly, every second for up to 15 s
(`settleStop` in `frontend/src/hooks/useChatRecovery.ts`), without a "still
working" banner; a new message sent meanwhile waits on the server, up to the
same 15 s (`wait_for_stop` in `backend/api/chat_stream.py`), for the stopped
run to finish instead of being refused with `chat_stream_active`. Only a run
still active after that shows "MIZAN is still stopping this run on the server."

A stream that closes before a completion or error event is incomplete on that
connection. The chat keeps the received text and a visible notice, and never
automatically repeats an uncertain POST: it waits for the server's run and then
reads history.

**The page notices, and keeps checking.** The server sends a heartbeat every
15 s; a stream silent for 45 s (`STREAM_IDLE_MS`, three missed heartbeats) is a
connection that died without closing, which is what a phone that changes
network or a proxy that drops the stream leaves behind. A page that slept (a
locked phone) wakes with that timer already due, so the bytes that waited with
it get 5 s more before the stream is called lost (`frontend/src/utils/chatSse.ts`).
The answer then says "Connection lost." and the banner beneath it says, while
the server still has the run, "MIZAN is still working; the answer appears here
when it is saved." When the request itself never got through, it says "Could not
reach MIZAN. Your message may not have arrived." instead of the browser's own
words. An outcome the server could not confirm is checked again by itself after
2, 4, 8, 16 and then every 30 s, for at most 30 minutes; a confirmed active run
every 5 s. When the person comes back (the page is shown again, the network
returns, or the page is restored from the back/forward cache), it checks at
once (`frontend/src/hooks/useChatRecovery.ts`). Every check is a GET: none
sends the message again or frees Send before the outcome is known.

After a deploy, a browser tab opened earlier still runs the old app. When it
first opens a page whose code file the new build no longer has, Vite reports
`vite:preloadError` and the tab reloads once to get the new build
(`frontend/src/utils/staleBuild.ts`), instead of showing "Something went wrong".

The delivery deadline applies to the actual ASGI network write. With the outer
transport guard active, the response does not apply another network deadline to
Starlette's internal middleware handoff. A production QA request on 2026-10-26
hit that inner deadline after approximately 75 seconds despite a healthy backend
and a 300-second proxy timeout. Slow network writes remain bounded.

Runs never wait for one another. `queue_wait_ms` used to hold whole minutes:
every run of an agent took one lock, so a chat waited for the agent's other
chats, its AGI test run and runs whose browser had gone away (the live
benchmark of 27 October measured 72-191 s of queue for 29 ms of work). Each run
now works on its own copy of the agent (`BaseAgent.execute`): the copy keeps the
configuration it started with, a settings change waits only for the moment a
copy is taken, and what the run adds to the agent's counters is added back when
it ends. `queue_wait_ms` is now the time to take that copy.

Cancellation receipts record a fixed reason, execution stage and elapsed request
time. Provider attempt timings are included only when observed for that request;
missing token counters stay missing. An answer's "in" count is every prompt token
it sent: Anthropic reports the cached part of a prompt apart from `input_tokens`
(`cache_read`, `cache_creation`, summed over every call), and the chat adds them
back (`promptTokens` in `utils/responseMetrics.ts`). If saving a reply fails, the server emits a
terminal `history_save_failed` error without claiming that the reply was saved.

The authenticated run-state endpoint reports an active run, a terminal receipt,
an uncertain outcome or an idle session. Recovery reads status and history; it
does not resubmit the prompt. The browser retains received partial text with its
original request identity and keeps Send locked while the outcome is uncertain.
An active-session conflict has its own error code and the active run's identity,
instead of appearing as a generic network error. A session remains occupied
until both its producer and response transport have finished.

## Unlimited conversations

A conversation is not limited by the model's context window:

- **History budget.** Each request sends the recent turns that fit
  `MIZAN_CONTEXT_FILL` (default 0.5) of the selected model's context window,
  capped by `MIZAN_CONTEXT_HISTORY_TOKENS` (default 150,000).
- **Running summary.** Older turns are folded into a per-session summary
  (`session_summaries` table) by the session's own model, chunk by chunk. A
  summary that grows too large is compressed again. Without a usable model
  an extractive digest is used, so a long chat never stops. `/compact` folds
  the whole session on demand. Summaries are attributed context, not facts.
- **Steps.** A run may use `MIZAN_CHAT_MAX_STEPS` (default 100) tool rounds,
  independent of the Nafs level (which still decides *which* tools exist).
  At the limit the model writes a progress report instead of the run failing.
  Before that it is told, once each at 50%, 75% and 90% of the steps or of the
  run's time (`MIZAN_CHAT_RUN_SECONDS`), how many steps and minutes are left
  (`MIZAN_BUDGET_WARNINGS`, [harness.md](harness.md)).
- **Continuations.** A length-limited answer continues up to
  `MIZAN_CHAT_MAX_CONTINUATIONS` (default 20) times; it stops early if a
  continuation repeats earlier text.
- **Cut-off tool calls.** A tool call cut by the output limit never runs; the
  turn is requested again with more room (twice at most) and the model is
  told to split large inputs.
- **One long run.** Claude runs use server-side compaction
  (`MIZAN_ANTHROPIC_COMPACTION`); other providers replace older tool results
  with excerpts once a run passes ~60% of the window. Each excerpt names a
  `ref`, and the read-only `read_result` tool (found by discovery, never
  pinned) returns the whole result or a slice of it (`MIZAN_RESULT_OFFLOAD`,
  [harness.md](harness.md)). Tool results are capped at
  `MIZAN_CHAT_TOOL_RESULT_CHARS` with valid JSON.
- **History in the UI.** `GET /api/chat/{session_id}?limit=50&before=<id>`
  pages older messages; the chat view offers "Load earlier messages".
- **Small models.** A provider that serves a fixed window declares it (the
  MiniMind/hybrid worker: 2,048 tokens with 256 output). Its declaration wins
  over the model table. History budgets reserve room for the output and the
  system prompt, windows ≤ 8K use halved budgets (small tokenizers count more
  tokens), and every request is fitted before it is sent: the oldest turns go
  first, the running summary last, then the output cap shrinks.

## Provider failures

An upstream failure does not end the reply when it can be recovered safely:

- **Gateway fallbacks.** OpenRouter requests carry a `models` list, so the
  gateway itself retries the next model inside the same request.
  `MIZAN_OPENROUTER_FALLBACKS=auto` (default) adds up to two *free*
  tool-capable models for a free primary, preferring the same vendor and the
  largest context, so a failover never changes the cost; a paid primary gets
  none. Set `none`, or a comma-separated list of model IDs.
- **Explicit rejections are retried.** HTTP 408, 409, 425, 429, 500, 502, 503
  or 529 means the provider answered with an error, so nothing was generated
  or billed. The same request is sent again up to twice, only while no answer
  text has been shown, after a random share of 1.5s then 3s (full jitter, so
  clients that failed together do not retry together); a 429 waits what its
  `Retry-After` asks, at most 20s.
- **A prompt the provider finds too long** (HTTP 400/413 saying so) is folded
  and sent once more: MIZAN counts that model's prompts a quarter larger from
  then on (`providers.note_overflow`, at most 3x), so the request is fitted to
  the window again with the oldest turns dropped first. A second refusal ends
  the reply.
- **The size estimate learns.** A request is fitted to the model's window by
  its UTF-8 bytes / 4, scaled by the tokens per byte the provider's own usage
  has shown for that model (Iqtisad's learned ratio, after three calls;
  `providers.token_scale`, bounded to 0.75–3x).
- **Ambiguous failures are never replayed.** Timeouts, dropped connections
  and 504s may still be running upstream; they end the reply as before.
- **An overload inside the stream.** The provider can stop a stream it has
  begun with an `error` event (`overloaded_error`, `api_error`,
  `rate_limit_error`); the SDK reports it with the stream's own status, 200, so
  MIZAN reads the error's type instead (`providers.provider_error_status`: 529,
  500, 429). Before any text the same request is sent again, as for a 529,
  even when a tool call's arguments had begun to arrive: no tool runs until a
  response is complete, so nothing of the stopped call ran.
  After text, what the person already read is kept as history and the answer
  is continued once per run, from where it stopped (`_INTERRUPTED_PROMPT`);
  nothing of the interrupted call ran, so continuing repeats no action. A
  second such stop ends the run as `provider_unavailable`, whose message says
  the text is kept and to ask again (D-0084). It stays a definite ending on the
  client: the server has already saved what was written (D-0085).
- **A continued answer keeps its tools.** An answer cut off by the output limit
  is continued, and a run at its step budget wraps up, in a call that may run
  no tool. On the native Claude provider that call still carries the tools of
  the call before it, with `tool_choice: none` (`providers.TOOLS_HELD`); taking
  them away changes the tool set in the middle of the conversation, which loses
  the cached prefix and the thinking kept so far and costs another request.
  Other providers are sent no tools, as before; a tool asked for in such a call
  is never run (D-0086).
- When retries and fallbacks are exhausted the reply ends with
  `provider_unavailable` instead of the generic `agent_failed`.
- **Reasoning that used the whole output limit.** A reasoning model can end
  with `stop_reason: max_tokens` and no answer text. The agent and Lisan ask
  once more with the reasoning effort lowered (`providers.REASONING_EFFORT`:
  Anthropic `output_config.effort`, OpenRouter `reasoning.effort`); a second
  empty answer ends as `output_budget_exhausted`. Qiyas (ARC) then says no
  rule was found rather than handing the puzzle to the agent loop.

## Run state and the end of a stream

- **Every chat is a run lease.** `POST /api/chat/stream` and the async
  `POST /api/chat` both hold one, so `GET /api/chat/{id}/run-state` shows the
  run and `POST /api/chat/{id}/stop` (body optional; `{"request_id"}` stops
  only that request) cancels it. A cancelled `/api/chat` run saves a
  "stopped" message.
- **A restart never leaves a run "running".** At boot, receipts still
  accepted or running were cut off by the restart and read as `cancelled`
  (`ChatStreamLedger.interrupt_unfinished`).
- **The ending always arrives.** A reader that falls behind is detached: the
  deltas it missed are dropped, but `chat_complete` and `error`
  (`TERMINAL_EVENTS`) are still queued, so the stream ends with the whole
  answer instead of breaking off.
- **The streamed text is the kept text.** Notes about an answer (sources,
  the Truth Gate's summary, a ruling question's referral) are under it, in
  `usage`, never added to `response`. Only a Truth Gate correction, or words
  an injected instruction planted, change it after it streamed; when the
  user's own message carries an injection the answer streams once clean.

## Request language and available tools

Explicit output-language instructions take priority. Otherwise, the assistant
matches the current message's natural language. A saved reply language is omitted
from the effective provider context whenever the request contains Unicode prose;
it remains available as a fallback for syntax-only or language-neutral input.
This detects prose rather than classifying languages, and does not change the
stored preference. Short follow-ups can use the conversation without reissuing
an older language instruction. Quoted code and tool results do not establish the
current response language. Retrieved context appears before the current request.
Greeting preferences remain independent. Custom role defaults and heuristic
observations cannot override the current request's language, tone or format.

Each execution builds a tool catalogue from available handlers, enabled skills,
loaded plugins, the selected workspace, the permission gates and the agent's own
tool, connector and skill lists (the Nafs level no longer hides tools). It ranks current-request relevance against the tools' names and metadata.
A bounded discovery tool makes the other permitted tools reachable without
sending every schema on every message. Discovery does not execute an action or
consume an approval; an actual call still passes the normal authorization and
argument checks. This is runtime selection, not learned model training.

The schema window defaults to 16 definitions and 32,768 UTF-8 bytes. Set
`MIZAN_TOOL_CATALOG_LIMIT` (2–32) and `MIZAN_TOOL_CATALOG_BYTES` (4,096–65,536; the
older `MIZAN_CHAT_TOOL_SCHEMA_LIMIT` and `_BYTES` still work when the new names are
unset), or the agent's `tool_schema_limit` and `tool_schema_bytes`. An ordinary chat
still sends only the discovery tool: the window holds what the request names.
Generation temperature uses the explicit agent `temperature` or
`MIZAN_CHAT_TEMPERATURE` (default 0.5, bounded 0–1).

### Rates and per-agent settings

| Setting | Default | What it bounds |
|---------|---------|----------------|
| `MIZAN_CHAT_PER_MINUTE` | 60 | Chat messages per signed-in user per minute (429 with `Retry-After` past it). |
| `MIZAN_TOOL_CALLS_PER_MINUTE` | 120 | Calls of one tool by one agent per minute (Izn). |
| `MIZAN_DEFAULT_PERMISSION_MODE` | `ask` | The permission mode of a chat that sends none. |
| `MIZAN_MODEL_ROUTES` | empty | Which model answers a chat that names none ([admin-settings.md](admin-settings.md#model-routes)). |
| `MIZAN_ALWAYS_ASK_TOOLS` | empty | Tools that ask a person in every mode. |
| `MIZAN_PRECOMPLETION`, `MIZAN_EDIT_LOOP`, `MIZAN_BUDGET_WARNINGS`, `MIZAN_EFFORT_SANDWICH`, `MIZAN_BUILD_VERIFY`, `MIZAN_LOCAL_CONTEXT`, `MIZAN_EDIT_DIAGNOSTICS`, `MIZAN_RESULT_OFFLOAD` | `on` | The agent loop's harness nudges: notes for the model, never limits ([harness.md](harness.md)). |

Each agent's own `settings` ([personal-agents.md](personal-agents.md)) win over the
server's values for that agent's runs: `temperature` (other providers only: Claude
requests never send it), `effort` (instead of `MIZAN_CHAT_EFFORT`), `max_steps`
(instead of `MIZAN_CHAT_MAX_STEPS`), `max_output_tokens` (instead of
`MIZAN_CHAT_MAX_OUTPUT_TOKENS`), `orchestration` (instead of `MIZAN_ORCHESTRATION`)
and `permission_mode` (instead of `MIZAN_DEFAULT_PERMISSION_MODE`). `null` means the
server's value. A chat message's own `effort` (`low` to `max`, the coding status bar)
wins over the agent's for that one run ([agentic-coding.md](agentic-coding.md)). Qalb oscillation no longer
changes it. Deterministic self-checks report diagnostics without appending
canned English caveats or rewriting text after it has streamed.

The agent editor loads provider/model options from the runtime catalogue and
preserves the actual current provider, model and role even if catalogue loading
fails. Browsing options does not change an agent. A name or custom-instruction
edit leaves its model unchanged; an explicit model change uses the provider-aware
endpoint. Creation submits the selected provider/model together and persists the
validated configuration before publishing the agent. API callers omitting the
selection use the current runtime configuration rather than a fixed model ID.

The current production Compose template maps these chat settings from `.env`.
Installations retaining an older Compose template need the corresponding
environment entries before `.env` changes reach the container. Deployments
preserve existing runtime values; an absent setting uses the application default.

## Deployment draining

The production image waits up to 90 seconds for active application work during
shutdown, with a 105-second Docker stop budget. For a custom 10–180-second grace,
set `MIZAN_GRACEFUL_SHUTDOWN_SECONDS` in the environment invoking
`scripts/deploy_production.sh`; this is not a plain Compose `.env` override.
The script derives matching application/container limits and gives both forward
deployment and rollback enough stop time for the larger of the old/new limits.
Invalid grace settings fail before containers are stopped. This reduces restart
interruptions but does not make a single-backend rollout zero-downtime. On the
first rollout, the old process receives the longer Docker stop allowance; its
application shutdown timer cannot be changed retroactively.

## What the displayed numbers mean

| Display | Source | What it establishes |
|---|---|---|
| Input/output tokens | Provider usage records, summed across observed calls | Reported usage; absent counters remain absent |
| Reasoning tokens | Provider counter, when present | Reported reasoning usage, usually included in output tokens |
| Non-reasoning tokens | Output minus reasoning | Can include tool arguments as well as answer text |
| Model-call time | Mizan's timer around provider attempts | Local elapsed call time, not a provider token-generation benchmark |
| Agent time | Execution-entry to return timer | Queue wait, execution and capture; excludes API preparation and message persistence |
| Cost | Provider report or marked price-table estimate | No invented price when neither is available |
| Qalb | Keyword tone rules with a neutral default | A tone hint, not a measured emotional state |
| Lubb / Yaqin / Mizan | Text rules and internal inference labels | Heuristics, not independent factual verification |
| Ruh workload | Task-complexity and idle-time counter | Dynamic internal workload, not CPU use, trained weights or intelligence |
| Nafs stage | Agent policy state | Available tools and turn limits, not a validated capability benchmark |
| Rule flags | Patterns found by the self-check | Zero flags does not establish zero errors |

The previous `Health 100%` and `Hallucination 30%` values can appear even for a
known incorrect answer such as `2 + 2 = 5`. They are not measured accuracy or
server-health rates. The chat UI therefore says **Accuracy / hallucination rate:
Not measured** and describes the remaining diagnostics as heuristics, including
when rendering older messages.

Owned checkpoint details identify the registry generation and verified artifact
selected for a request. Selection alone does not prove generation completed or
that the answer is correct. See [the owned learning lifecycle](own-learning-cycle.md)
for the separate training, evaluation, activation and rollback receipts.
