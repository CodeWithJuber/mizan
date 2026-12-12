# Review of PR A "answers never stop silently" (branch ccr-7b6d230e-z77qst-nostop)

VERDICT: ALLOW. No must-fix finding. Four should-fix items, none blocking.
Basis: the diff, the spec section, D-0082..D-0086 and a read of the touched code. I ran no tests.

## Findings (most severe first)

1. should-fix. Spec clause 3 "After a tool call has started: never retried" is not implemented.
   backend/agents/base.py:2247-2262 decides only on `streamed` (text). A stream that sent tool-argument
   deltas and then an overload event, with no text, is re-sent through the ordinary retry (provider_retries).
   No action repeats: tools run only after `final_holder` returns (base.py:2305+), and a failed stream never
   returns one. So this is a spec/behaviour mismatch, not a bug. D-0084 says nothing about it.
   Fix: say in D-0084 that "nothing ran, so a re-send is safe", or add a flag set when a tool-arg delta is seen.

2. should-fix. `_TurnText.withdraw` (base.py:64-79) over-withdraws if the draft's yielded length differs from
   `_withdrawn_chars`. A shorter draft pops whole earlier pieces (left < 0 is accepted as normal). Today
   `len(new_text)` equals the sum of the call's yielded chunks, so it holds. In the non-stream path the text
   is yielded after the call (base.py:2209), and `partial_text` comes from IncompleteToolCall (base.py:2218),
   which does not feed a retract site. Fix: when left < 0 after the loop, treat it as a misalignment.
   Reproduce the call's piece boundaries, or cut at the character count, not at piece granularity.

3. should-fix. A stale `_withdrawn_chars` is read through `getattr(self, "_withdrawn_chars", None)`
   (base.py:5239, 5821). Both yield sites set it first, so it is correct today. Another future site that
   yields the marker without setting it would reuse the old number. Fix: reset it to None after each retract.

4. should-fix. chat_stream.withdrawn() (chat_stream.py:34-40) returns None when the draft is not the tail of
   the streamed text, and the transport then drops the retract frame silently (main.py:3062, 3793, 11986).
   The live reply then keeps a withdrawn draft on screen while the agent's own `full_response` has dropped it.
   Not reachable by the code reviewed (the draft is always the tail, text and sources match). It is only
   covered by tests that were not read.

## Questions checked, nothing must-fix

Q1 Liveness. The thinking allowance is bounded: `remaining_budget` (base.py:3060-3074) returns "total" whenever
   `total_deadline <= progress_deadline`. A thinking block that never closes is cut at 600 s at most. Thinking
   deltas reset `at`, but `total` still caps the call. A stuck `thinking=True` only widens the text-silence
   allowance from 60 s to 300 s, inside the same cap. Thinking limit max 1800 is clamped by total, since
   `total_deadline` is always checked. The callbacks run in the stream thread under `progress_lock`. Nothing found.
Q2 No repeated action. A tool block in a continuation or wrap-up raises
   "A text-only continuation requested an action; no tool ran" (base.py:2306). `offered_names` is empty then, so
   run_block refuses too. `tool_choice: none` only affects Anthropic (providers.py:640-642).
   TOOLS_HELD is set and reset in try/finally in `_blocking_create`. In `_streaming_create` the reset follows
   `copy_context()` with no await between, and the thread keeps its copied value. `_call_tools_held` is cleared
   in `finally` (base.py:2279). The mid-stream resume appends only the streamed text and `_INTERRUPTED_PROMPT`
   (base.py:2252-2258). It happens once per run (`resumed_after_error`), and the interrupted call returned no
   response, so nothing it asked for ran. Nothing found beyond item 1.
Q3 Notes. Only `display == "updates"` passes notes (providers.py:1264, 1281). The interrupted sentinel is
   dropped (providers.py:1281). `progress_note` cuts to 600 chars and runs `amanah.scrub` with the run's taint.
   Notes go through events `emit`, which applies `bounded` (Satr). They are never added to `accumulated_text`.
   The frontend keeps them in `activity.notes` only (agentActivity.ts). Residual trust: in "updates" mode the
   note is the model's thinking-block text, which relies on the API contract that only notes appear.
Q4 Draft only. Both retract sites restore `accumulated_text = text_before_call`, and the pieces keep
   after-tool paragraph prefixes as (yielded, shown) pairs. Matches D-0083. See items 2 to 4 for the edges.
Q5 Client. All recovery calls are GETs. No path POSTs again: runChatRequest's catch only emits an event.
   `readOrLost` clears its timer on every read result or error, and re-arms a 5 s grace only when the timer
   fired more than 5 s late (a slept page); a pending read is released by `reader.cancel()` in the finally.
   The retry delay is 2, 4, 8, 16, then 30 s, with a 30-minute window (chatRecovery.ts). The listeners are
   removed on cleanup. The visibility/online/pageshow handler runs only for "unknown" or "active" states of
   the current session. Three simultaneous events cause up to three GETs, and the `sequence`/abort pair keeps
   only the last. A hidden tab with a live stream is not called lost, because heartbeats clear the timer.
   Send stays locked while `unknown`/`active` (`recoveryBlocksSend`). Nothing found.
Q6 Other. runtime_settings and provider_limits agree (300 default, max 1800). Public error texts changed
   (main.py:2597) and both say what is kept. A display-refusal fallback exists (`_without_display`, remembered
   per model). Not checked: docs/tests content beyond the diff stat, the frontend e2e, the chat_stream retract
   tests.

## What would flip to BLOCK
A reproduction where `len(new_text)` differs from the sum of yielded chunks at a retract site (item 2),
or a path where a stream with tool-argument deltas leads to an executed tool before the retry.
