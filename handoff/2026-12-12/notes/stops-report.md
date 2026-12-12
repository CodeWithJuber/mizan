# Why a MIZAN chat answer stops midway: every path, ranked

Repository: `/home/user/wt/mizan-jobgaps` (origin/main 21a05cc). Read-only investigation; nothing edited.
Marks: **VERIFIED** = I read the code path end to end. **SUSPECTED** = the code path is read but the
trigger in production (or an upstream behaviour) is inferred from docs, not observed.

## How one message travels (the path every finding refers to)

1. Browser: `runChatRequest` (`frontend/src/utils/chatRequest.ts`) sends `POST /api/chat/stream` once and
   reads SSE in `consumeChatStream` (`frontend/src/utils/chatSse.ts:107-140`). It never repeats the POST
   and never reconnects.
2. Server: `_chat_turn` in `backend/api/main.py` (about lines 2990-3534) runs the agent as a server-owned
   run. Frames go through `ChatEventChannel` (`backend/api/chat_stream.py:328-392`): 64-frame queue,
   20 s send wait (`SEND_TIMEOUT_SECONDS`, line 25), 15 s heartbeat (line 24), 128 KB per frame (line 27),
   text cut into 2048-char chunks (line 28). A slow or closed reader is *detached*: the run continues,
   later frames are dropped, and the terminal frame is put on the queue. Frames carry SSE `id`s, but
   nothing reads `Last-Event-ID` and no route replays frames.
3. Agent: `BaseAgent._model_turn` (`backend/agents/base.py:5098`) drives `_agentic_loop`
   (`base.py:1999-2213`, 2436-2510), which calls `_streaming_create` (`base.py:2930-3085`) and then
   `AnthropicProvider` (`backend/providers.py:567-658`, wrapper 1100-1199).
4. End: on success `chat_complete` is sent after the history save (`main.py:3378-3448`). On failure
   `persist_partial("error")` saves the text so far and sends an `error` frame (`main.py:3360-3363`).
   On cancel it saves the partial as cancelled and sends `delivery_stopped` (`main.py:3449-3474`).
5. Browser after an error: `ChatProvider.tsx:906-975` draws an error bubble from the *local* buffer.
   It asks for history again only when `chatFailureNeedsRecovery` (`frontend/src/utils/chatRecovery.ts:89-98`)
   is true. That function covers transport, timeout, delivery and save codes, but not `agent_failed`,
   `provider_unavailable`, `output_budget_exhausted` or `empty_answer`.

Ways to carry on, as the UI offers them today (VERIFIED):
- **Continue** shows only when the saved `finish_reason` is `length`/`max_tokens`
  (`ChatProvider.tsx:782-792`, `ChatThread.tsx:193-201`). `finish_reason` comes from the *last* model
  call's `stop_reason` (`backend/api/usage.py:82-84`).
- **Retry** on the last assistant message (`ChatThread.tsx:187`) resends the user's text as a new run.
  It starts over: the partial is not used and the work is paid for again.
- **Continue the run** (`ChatPage.tsx:80-110`) shows only when the URL carries `?continue=<run id>`.
  No error bubble links to it.

---

## 1. Phone transport drop: the screen freezes while the run continues, and there is no live resume. VERIFIED

**Likelihood:** highest for a phone user. iOS and Android suspend or kill `fetch` streams when the app
goes to the background, the screen locks, or the network changes (Wi-Fi to cellular). Any run longer
than a few seconds is exposed.

**Where:**
- `frontend/src/utils/chatRequest.ts:31-47`: a `fetch`/reader exception becomes a
  `chat_transport_error` event carrying the browser's raw message ("Load failed", "Failed to fetch",
  "network error").
- `frontend/src/utils/chatSse.ts:107-140`: if the body ends with no terminal event, it throws
  "Connection interrupted. Your partial response is preserved; check history before retrying."
- Server side, the run does not stop. `event_frames` `finally` → `channel.detach()`
  (`main.py:3513-3534`), and `ChatEventChannel` drops every later non-terminal frame
  (`chat_stream.py:328-392`). The answer is finished and saved on the server.
- Recovery: `frontend/src/hooks/useChatRecovery.ts`:
  - It polls `run-state` every 5 s only while the state is `active` (lines 73-79).
  - If the first check takes more than 15 s, or a GET fails (for example while the phone is still
    offline), the state becomes `unknown` (lines 47-53, 67-69). Polling stops, a manual Refresh is
    shown, and Send is blocked (`recoveryBlocksSend`).
- There is no `visibilitychange`, `online` or `pageshow` handler anywhere in `frontend/src`
  (grep-confirmed), so coming back to the app does not re-check anything.

**What the person sees:** the answer frozen partway, an error bubble with a raw browser string or
"Connection interrupted…", and often a "state unknown / Refresh" notice with Send disabled. The full
answer appears only after a manual refresh or a later history load. On the phone this looks exactly
like "the response stops in the middle".

**Does the UI say why / offer a way on:** partly. It says the connection was interrupted, but in browser
words. Retry starts a new run, which duplicates work already finished on the server. Nothing resumes
the live stream.

**Root-cause fix:**
1. Make the stream resumable. Keep a bounded per-run frame log (the run already owns a lease and a
   `ChatStreamLedger`) and add `GET /api/chat/{id}/events?after=<seq>`, or honour `Last-Event-ID` on a
   GET, which replays frames after `seq` and then follows live. On a transport error the client
   reconnects with backoff instead of ending.
2. In `useChatRecovery`, re-check on `visibilitychange` (visible), `online` and `pageshow`. Keep polling
   `unknown` with backoff (for example 2, 4, 8, 15 s) instead of stopping; never leave Send blocked
   with no automatic re-check.
3. Map browser transport strings to one plain sentence ("Your phone lost the connection; MIZAN kept
   working and will show the answer when you're back").

**Reproduce first:**
- `frontend/src/hooks/useChatRecovery.spec.ts` (new): a failed run-state GET followed by a successful
  one. Expect a second check without user action (fails today: the state stays `unknown`).
- `frontend/src/features/chat/ChatProvider.spec.tsx` (extend): after a `chat_transport_error`, dispatch
  `visibilitychange` (visible). Expect `run-state` fetched and history merged (fails today: no
  listener).
- `tests/test_chat_stream_resume.py` (new): drop the SSE reader after N frames, reconnect with
  `after=N`, and expect frames N+1… plus `chat_complete` (fails today: no route).

---

## 2. Silent thinking trips the 60 s "no progress" limit. Code path VERIFIED; production trigger SUSPECTED (strong)

**Likelihood:** high for hard questions or long tool chains on the default `[model]`. The
person does not need to do anything to trigger it.

**Where:**
- `backend/providers.py:567-614` (`_request`) sends `output_config.effort`, `fallbacks: "default"`,
  cache control and the compaction beta, but **no `thinking` field**. the largest model therefore runs adaptive
  thinking with `display: "omitted"` (the default per the Claude API docs: `shared/model-migration.md`
  669-679, 1233-1235, 1759, 1775 of the claude-api skill). Thinking blocks stream with empty text,
  and on the largest model even the narration between tool calls arrives as empty thinking blocks. The docs
  warn this looks like "a long pause" or a stream "silent for minutes".
- `backend/providers.py:1100-1199` (`_AnthropicStreamWrapper.text_stream`) counts progress only on
  `text_delta`, `input_json_delta`, `thinking_delta` and `signature_delta`. `ping` events and
  `content_block_start` of a thinking block do not count.
- `backend/agents/provider_limits.py:41-43`: `first_progress` 60 s, `progress` 60 s, total 600 s per
  call. `backend/agents/base.py:2930-3085` (`_streaming_create`) raises
  `ProviderDeadlineExceeded(phase)` when no progress arrives in time.
- Error mapping (`base.py:5763-5798`) → `provider_timeout`, public text (`main.py:2592-2648`): "The
  response model exceeded its wait limit. No automatic retry was made; upstream completion is
  unconfirmed."
- No retry: provider retries (`_MAX_PROVIDER_RETRIES = 2`, `base.py:153`) apply only to explicit HTTP
  errors (`providers.py:2157-2179`), and the Tawbah retry (`base.py:5650-5740`) only applies when no
  provider attempt had started.

**What the person sees:** text (or tool steps) up to the point where the model thinks for more than a
minute without a counted delta, then the "exceeded its wait limit … upstream completion is unconfirmed"
bubble. History is reloaded (`provider_timeout` is a recovery code) and shows the same partial.

**UI why / way on:** the message is technical and does not say "the model was still thinking". Only
Retry (start over) is offered. No Continue.

**Root-cause fix:**
- Send `thinking: {"type": "adaptive", "display": "summarized"}` on Claude 4.6+ requests in
  `providers.py:_request`. Per the docs, the thinking config sits outside the compared prefix, so it
  does not invalidate replayed thinking blocks. The run then streams `thinking_delta`s, which already
  count as progress, and `thinking_cb` can show "Thinking…" summaries.
- As a second guard, count an open thinking block plus `ping`s as liveness for the `progress` phase.
  Keep the 600 s total cap as the real bound.
- When `provider_timeout` happens *after* text, say so in plain words and offer "Continue from here",
  a text-only continuation turn seeded with the partial, instead of Retry from zero.

**Reproduce first:** extend `tests/test_anthropic_api_2026.py`:
- `test_opus_request_streams_summarized_thinking`: assert `body["thinking"] == {"type": "adaptive",
  "display": "summarized"}` (fails today).
- `tests/test_chat_reliability.py` (extend): a fake stream that emits `content_block_start(thinking)`,
  then only `ping` for longer than `MIZAN_LLM_PROGRESS_SECONDS=1`, then text. Expect the answer
  completes (fails today with `provider_timeout`).

**Confirm in production:** count `provider_timeout` errors by phase (`first_progress` vs `progress`) in
the backend logs. Many `progress` timeouts on the largest model would confirm this finding.

---

## 3. Provider error mid-stream (overloaded, server error, reset) is never retried and reads as "agent failed". VERIFIED

**Likelihood:** medium. Anthropic sends `overloaded_error`/`api_error` as an SSE `error` event inside a
200 stream at busy times, and phone users see this as the answer stopping.

**Where:**
- SDK `anthropic` 2.14.0, `_streaming.py:99-111`: an SSE `error` event raises
  `_make_status_error(..., response=self.response)` using the **200** stream response.
  `_error_classes.py:343-349` (`make_status_error`) then finds no class for status 200 and returns a
  plain `APIStatusError` whose `status_code` is **200**.
- `backend/providers.py:2091` `_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 529}` and
  `provider_retry_delay` (`providers.py:2157-2179`) return `None` for 200. Neither the retry nor the
  `provider_unavailable` mapping (`base.py:5763-5798`, which requires a retry delay) applies, so the
  code becomes `{}` → **`agent_failed`**: "The agent could not complete this request. Any partial
  output was saved."
- Even a real 5xx/529 is retried only *before* any new text (`base.py:2154-2191` raises once text was
  produced). A dropped connection (`httpx` read error) is never retried by design (`providers.py:2160-2167`).
- `agent_failed` is not in `chatFailureNeedsRecovery`, so the bubble shows the local buffer and history
  is not reloaded.

**What the person sees:** the answer stops mid-sentence, followed by "The agent could not complete this
request. Any partial output was saved." Nothing says the model was busy.

**UI why / way on:** no reason given. Only Retry (start over).

**Root-cause fix:**
- In `provider_retry_delay` (or the wrapper), classify by the error body's `type`
  (`overloaded_error`, `api_error`, `rate_limit_error`) as well as by HTTP status. An SDK error raised
  from a mid-stream `error` event then maps to `provider_unavailable` with an honest message.
- After text has streamed, do not restart the call. Do a *continuation*: append the partial as an
  assistant turn and ask for the rest (the same mechanism as the max_tokens continuation, see #5 for
  the tools caveat), with a bounded number of tries. Send `finish_reason: "interrupted"` so the UI
  offers Continue.
- Add `agent_failed` and `provider_unavailable` to `chatFailureNeedsRecovery`, so the bubble always
  matches what was saved.

**Reproduce first:**
- `tests/test_anthropic_api_2026.py` (extend), `test_midstream_overloaded_event_is_provider_unavailable`:
  a fake stream response that yields a text delta and then
  `event: error / data: {"type":"error","error":{"type":"overloaded_error"}}`. Assert the run's
  `error_code == "provider_unavailable"` (fails today: `agent_failed`).
- `frontend/src/utils/chatRecovery.test.ts` (extend): `chatFailureNeedsRecovery({code: "agent_failed"})`
  should be true.

---

## 4. A "retract" wipes the whole streamed reply, narration before the tools included. VERIFIED

**Likelihood:** medium for coding or file-changing requests (PreCompletion is on by default:
`backend/agents/harness.py:67-73`). Lower for the capability nudge (only when the model wrongly says it
cannot do something).

**Where:**
- `backend/agents/base.py:2492-2510` (PreCompletion) and `2465-2490` (capability nudge): set
  `accumulated_text = ""` and `yield _RETRACT_MARKER` (`base.py:297`).
- `backend/agents/base.py:5112-5118`: `_model_turn` sends
  `stream_callback("", chunk_type="retract", text=full_response)`. `full_response` is everything
  this turn has streamed **across all tool steps**, not only the final draft.
- `backend/api/main.py` `stream_cb` `kind == "retract"` → `withdrawn()` (`chat_stream.py:34-41`)
  trims `response_parts` and emits `chat_retract`. The browser drops that many characters
  (`frontend/src/utils/streaming.ts:119-124`).
- If the checklist turn that follows then fails (timeout, #2/#3), `persist_partial` saves the emptied
  `response_parts`, so the saved answer is empty or only the error.

**What the person sees:** a long, readable answer, including "I'll do X… done", disappears. Then either
a short final message or, if the next turn fails, an empty reply with an error. On a phone this reads as
"the answer was there and then vanished".

**UI why / way on:** no explanation. `chat_retract` carries only a character count, and nothing tells
the person the agent is checking its work.

**Root-cause fix:** retract only the text of the *last model turn* (the draft being withheld), not
`full_response`. Track the offset where the current turn began and send `text=full_response[offset:]`.
Better still, keep the draft visible but marked "checking…", and keep it as the saved fallback if the
checklist turn fails. Never let a failed verify turn erase earlier saved output.

**Reproduce first:** `tests/test_chat_reliability.py` (extend the retract test at lines 371-403). A
scripted model that streams "Reading the file." → tool call → "Fixed." → PreCompletion → "Checked." The
saved message must still contain "Reading the file." (fails today: it is retracted). A second case:
the PreCompletion turn raises. The saved partial must not be empty (fails today).

---

## 5. Continuation and wrap-up turns drop `tools` after tool use: a 400 or a RuntimeError ends the answer. Code VERIFIED; the 400 SUSPECTED

**Likelihood:** medium-low. This happens when an answer after tool use hits `max_tokens` (long answers
on phones are common), when the step budget wraps up, or when a run limit triggers a wrap-up.

**Where:**
- `backend/agents/base.py:2075`: `request_tools = [] if continuations or wrapping_up else available_tools`.
- `backend/providers.py:567-614`: `if tools:` adds `tools`. An empty list means the field is omitted,
  while the history still holds `tool_use`/`tool_result` blocks and replayed thinking blocks
  (`providers.py:351-356`, 452-482).
- Per the Claude API docs (claude-api skill `shared/preserved-thinking-migration/causes.md`
  25/39/80/100), removing tools mid-conversation is a `tool_set_changed` edit that invalidates earlier
  thinking blocks. On the largest model that "might or might not return a 400". The docs' rule is: turn tool use
  off with `tool_choice: {"type": "none"}`, never by removing tools. The strip-thinking retry
  (`providers.py:485-506`) only fires when the error text names thinking plus a signature or "bound
  to a different" block. Any other 400 propagates as `agent_failed`.
- If the model still emits a `tool_use` in a continuation, `base.py:2210-2212` raises
  `RuntimeError("A text-only continuation requested an action; no tool ran")` → `agent_failed`.
- `_summarize_tool_results` (`base.py:3087-3120`) also uses `tools=[]` and caps output at
  `min(output budget, 2048)` tokens, thinking included. That can cut the summary short.

**What the person sees:** a long answer that stops exactly where it would have continued, followed by
"The agent could not complete this request…". No Continue button, because `finish_reason` is not
`max_tokens` on an error.

**Root-cause fix:** always send the same `tools` list and use `tool_choice: {"type": "none"}` for
continuations, wrap-ups and summaries. In the summary path, set `max_tokens` from the model's output
budget rather than 2048, or send the summary call with thinking off.

**Reproduce first:** `tests/test_anthropic_api_2026.py` (extend),
`test_text_only_turn_keeps_tools_and_sets_tool_choice_none`: call the provider's request builder with
history holding `tool_use` and with tools turned off. Assert `tools` is present and
`tool_choice == {"type": "none"}` (fails today: `tools` is absent).

---

## 6. A slow reader is detached for good: the text freezes until the end, then may never fill in. VERIFIED

**Likelihood:** low to medium on weak mobile networks or a busy phone. The trigger is the browser not
reading for 20 s while 64 frames are queued.

**Where:** `backend/api/chat_stream.py:383` (`asyncio.timeout(SEND_TIMEOUT_SECONDS)` on a full queue →
`detach()`). After detaching, only the terminal frame is delivered. If that terminal frame is
`chat_complete`, the frontend reloads history and the answer appears. If it is an error with a code
outside `chatFailureNeedsRecovery` (see #3), the frozen local partial stays on screen and is shorter
than what was saved.

**What the person sees:** text stops moving for a long time, then either the full answer appears at
once or an error bubble shows a shorter text than the server kept.

**UI why / way on:** none. Nothing marks the live view as stale.

**Fix:** send a `stream_lagging` notice before detaching. On any terminal event after a detach, have the
client always reload history. With #1's resumable stream, the client simply re-follows from its last
`seq`.

**Test:** `tests/test_chat_stream_resume.py` (new). Fill the channel past 64 frames with a reader that
does not read, then end the run with an error. Assert the terminal frame says `detached: true`, and
`frontend/src/features/chat/ChatProvider.spec.tsx` asserts that history is reloaded on that flag.

---

## 7. A deploy or restart cuts runs longer than the 90 s grace period. VERIFIED

**Likelihood:** low per message, but certain for anyone mid-run during a deploy.

**Where:** `Dockerfile.backend.prod:77-88` (graceful shutdown 90 s), `docker-compose.prod.yml`
(stop grace 105 s), the cancel path `main.py:3449-3474` → `delivery_stopped` "Chat delivery was
interrupted", and `interrupt_unfinished` at boot (`main.py:136-153`).

**What the person sees:** "Chat delivery was interrupted" with the partial saved. "Continue the run"
exists (Siyaq `continue_run`), but only through `?continue=<run id>` (`ChatPage.tsx:80-110`). No
bubble links to it.

**Fix:** have the error bubble for `delivery_stopped`/interrupted runs link to `?continue=<run id>`, or
show the Continue-the-run banner directly. Drain chat runs before a deploy (refuse new runs, wait for
active ones up to the grace period).

**Test:** `frontend/src/features/chat/ChatProvider.spec.tsx` (extend). An `error` event with code
`delivery_stopped` and a `run_id` should render a "Continue the run" action.

---

## 8. Limits that end a run on purpose. Code VERIFIED; how often each fires varies

| Stop | Where | What the person sees | Way on |
|---|---|---|---|
| Whole-run clock 1800 s → `chat_run_timeout` | `provider_limits.py:53-54`, `main.py:3289-3346` | Partial + timeout error | Retry only |
| Step budget / run-limit wrap-up (tool-less turn) | `base.py:2005-2009`, `2056-2064` | Answer ends with a summary instead of the work; see #5 for the 400 risk | None |
| Model-call budget `RuntimeError` | `base.py:2003-2004` | `agent_failed` | Retry only |
| Waqf pause | `base.py:2010-2020` | Pause notice | Resume by a person |
| Max-tokens continuations exhausted (20) | `base.py:141`, `2446-2461` | Answer cut; Continue shows (finish_reason `max_tokens`) | Continue |
| OutputBudgetExceeded → one low-effort retry, then `output_budget_exhausted` | `base.py:2436-2445` | Error, no recovery reload | Retry only |
| IncompleteToolCall → 2 retries | `base.py:2130-2153`, `150` | `agent_failed` after the retries | Retry only |
| Iqtisad cap: `max_tokens` cut to the money left, or `budget_exhausted` | `backend/api/iqtisad.py:643-724` | A short answer cut at the cap, or a budget error. Only when limits are configured (unset by default) | Settings → Spending |
| `MAX_RESPONSE_CHARACTERS` 1,000,000 → `response_limit_exceeded` | `chat_stream.py:29`, `main.py:3037-3069` | Cut at 1M chars | None |
| `empty_answer`, `model_refused` | `base.py:5763-5798` | Error text | Retry only |

**Fix direction for the table:** whenever text was already shown, set `finish_reason` so the UI offers
Continue (a text-only continuation, with tools kept as in #5). Today Continue depends only on the last
call's `stop_reason` (`usage.py:82-84`).

---

## 9. Checked and unlikely. VERIFIED

- **Oversized frame (> 128 KB → `StreamDeliveryError` → `delivery_failed`):** `backend/agents/events.py`
  bounds events to 96 KB and text to 32 K characters, and answer text is sent in 2048-char chunks, so
  this is not reached in normal use.
- **nginx buffering or timeouts:** `/api/` has `proxy_read_timeout` 300 s
  (`docker/nginx.conf:54-64`, `docker/nginx-nossl.conf:26-34`). The backend sends
  `X-Accel-Buffering: no` and a heartbeat every 15 s, well inside 300 s. The repository's config has
  no gzip on `/api/`. It does not set `proxy_http_version 1.1`, which is harmless for SSE behind
  `X-Accel-Buffering: no`. Any cloud proxy in front of nginx (Cloudflare and similar) was not visible
  in the repo and is **not checked**.
- **WebSocket chat path** (`main.py` ~11747): the web app uses SSE, so it was not traced.

---

## What to fix first (by phone-user impact per unit of work)

1. **#2 thinking display** (one field in `providers.py:_request` plus a test). This likely removes most
   "wait limit" stops on the largest model.
2. **#3 mid-stream error classification** (`provider_retry_delay` by error body type) plus adding
   `agent_failed`/`provider_unavailable` to `chatFailureNeedsRecovery`.
3. **#1 client side:** visibility, online and pageshow re-checks, and keep polling `unknown`. This is
   small, and the answer appears on its own when the person returns. Then build the resumable stream.
4. **#4 retract scope** (send only the last turn's text).
5. **#5** `tool_choice: none` instead of removing tools.
6. **#7** a "Continue the run" link in the interrupted bubble. Then a Continue action for every stop
   that kept text (#8).

Open checks I could not do read-only: production log counts per error code and phase (`provider_timeout`
progress vs first_progress, `agent_failed` with `APIStatusError` status 200, `delivery_stopped`,
`chat_transport_error`), and whether a CDN sits in front of nginx.
