## What and why

Answers stopped in the middle, many times, on the phone, the computer, the Code page and Telegram, in four ways: the text stopped with no message, the text disappeared, the reply kept spinning, or an error showed. This PR fixes the five causes found in the code, ranked by how many of those symptoms each explains.

1. **A long think is a sign of life, not a timeout** (`providers.py`, `agents/base.py`, `agents/provider_limits.py`).
   - **The cause.** Claude thinks by default, and with the API's default `display: "omitted"` a thinking block streams nothing. The watchdog ended any call silent for 60 s as `provider_timeout`.
   - **The fix.** Requests now ask for a thinking display fixed per model: `updates` on the models that write progress notes between tool calls, `summarized` on the other adaptive models. The mode never changes between calls, so the prompt cache and the kept thinking stay valid.
   - **The new limit.** While a thinking block is open, a call may be silent for up to `MIZAN_LLM_THINKING_SECONDS`: 300 s by default, never past the 600 s call cap, and a new admin setting. Outside a thinking block the 60 s rule stands.
   - **Notes.** Each progress note becomes a plain status line in the run timeline, scrubbed by Amanah. It is never answer text and never kept. Reasoning summaries are never shown or kept.
2. **Only the draft is withdrawn** (`agents/base.py` `_TurnText`). When the PreCompletion check or the capability nudge holds back a draft, only that model call's text leaves the screen. Before, the narration of every earlier step went with it.
3. **An overload inside the stream** (`providers.provider_error_status`, `agents/base.py`).
   - **The cause.** The SDK reports a mid-stream `error` event with the stream's own status, 200, so it was never retried.
   - **How it is read now.** The error's type is read instead: `overloaded_error` 529, `api_error` 500, `rate_limit_error` 429.
   - **Before any text**, the same request is sent again, even when a tool call's arguments had begun to arrive: no tool runs until a response is complete.
   - **After text**, the text is kept and the answer is continued once per run from where it stopped. Nothing of the interrupted call ran, so no action repeats.
   - **The final message** now says the text is kept and to ask again.
4. **A continued answer keeps its tools** (`providers.TOOLS_HELD`, `holds_tools`).
   - **On Claude**, a continuation or a wrap-up now carries the tools of the call before it, with `tool_choice: none`. Taking the tools away changed the tool set mid-conversation, which lost the cached prefix and the kept thinking and cost another request.
   - **Other providers** are sent no tools, as before.
   - **A tool asked for** in such a call is still never run.
5. **The page notices a lost stream and keeps checking** (`frontend/src/utils/chatSse.ts`, `chatRequest.ts`, `chatRecovery.ts`, `hooks/useChatRecovery.ts`, `components/ChatRunStatus.tsx`).
   - **Detecting a dead stream.** A stream silent for 45 s (three missed heartbeats) is a lost connection. A page woken from sleep gets 5 s more for the bytes that waited.
   - **What the person reads.** "Connection lost." and, while the server still has the run, "MIZAN is still working; the answer appears here when it is saved." A request that never got through says "Could not reach MIZAN. Your message may not have arrived." instead of the browser's "Failed to fetch".
   - **Checking again.** An unconfirmed outcome is checked by itself after 2, 4, 8, 16, then every 30 s, for up to 30 minutes. It is checked at once when the page is shown again, the network returns, or the page is restored.
   - **Nothing is resent.** Every check is a GET: the message is never sent twice, and Send stays locked until the outcome is known.

Telegram and the other channels get items 1 to 4 through the same agent loop.

**Two departures from the approved plan, recorded as decisions:**
- **D-0085.** `provider_unavailable` stays a definite ending on the client rather than a state to poll: the server has already ended the run and saved what was written.
- **Contrast.** The chat's error notice and `btn-danger` buttons were changed for text contrast after axe flagged them on the new browser test. The notice now uses normal text on the red tint; the buttons use red text and outline on the surface, as the shadcn destructive button does. DESIGN.md listed both as known red-on-red spots.

Decisions D-0082 to D-0086 are in `.forge/decisions.md`. Docs: `docs/chat-limits-and-metrics.md`, `docs/harness.md`, CHANGELOG, CLAUDE.md, `.env.example`.

## How it was checked

- **New tests, each failing on main first:**
  - `tests/test_thinking_liveness.py` (19);
  - three in `tests/test_chat_reliability.py` (only the draft is withdrawn, and a later retract never reuses an earlier draft's length);
  - `tests/test_stream_overload.py` (12, including the real SDK raising the 200-status error mid-stream);
  - `tests/test_continuation_tools.py` (7, including the exact request body sent to the API);
  - `RunTimeline.spec.tsx` (3);
  - `chatSse.spec.ts`, `chatRequest.spec.ts` and `useChatRecovery.spec.tsx` (26: 19 failed on the old code; the other 7 guard behaviour that must not change);
  - `e2e/reconnect.spec.ts` on desktop and phone, with axe: the mock server cuts the stream mid-answer and saves the answer a second later; the page says so, checks at once on `visibilitychange`, and shows the saved answer with one POST in total.
- **Changed assertions.**
  - Three older node-script checks pinned the old words ("Connection interrupted", the browser's raw "Failed to fetch"). They now check the new words exactly; what they guard (a lasting notice, a visible failure, loading cleared) is unchanged.
  - One existing backend assertion kept its meaning: the `provider_unavailable` message still names "automatic retries".
- **Backend:** ruff and format are clean; `PYTHONPATH=backend:. mypy backend/` reports no issues in 372 files; 526 tests pass in the loop and provider suites.
- **Frontend:**
  - typecheck, lint (with the colour ratchet) and 372 Vitest tests pass;
  - the node-script tests, build and size budgets pass;
  - Playwright `reconnect`, `smoke` and `research` pass on desktop and phone (25).
- **Branch checks:** `forge precommit` ran on every commit; `forge verify --base origin/main` says **PASS** on the final commit (the full pytest suite, the frontend suite and the VS Code extension suite); the generic-rule secret scan over every commit finds 0.
- **Independent review** (from the diff, the spec and these results only): **ALLOW**, no must-fix item. It checked that no call can hang past the 600 s cap, that no tool action is ever repeated, that notes leak neither reasoning summaries nor injected text, that only the draft is withdrawn, and that the client never resends or loops forever. Of its four should-fix items:
  - a stream stopped after tool arguments began, with no text, is sent again: safe, as no tool runs before a complete response; now said in the docs and D-0084;
  - the length of a withdrawn draft was never cleared, so a future retract site that named none would have reused an old one: now read once (`_take_withdrawn`), with a test that failed first;
  - withdrawing at a piece boundary only, and a transport ignoring a retract that is not at the end: both by design today and unreachable with the current code, so left as they are.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None added.
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written with Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
