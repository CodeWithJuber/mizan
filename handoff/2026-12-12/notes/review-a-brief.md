# Independent review: R20 PR A, "answers never stop silently"

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/review-a-report.md`

## What to review
- Git worktree `/home/user/wt/mizan-nostop`, branch `ccr-7b6d230e-z77qst-nostop`.
  The change is `git diff origin/main...HEAD` (5 commits after main `61873f6`, plus one merge of
  main). Read the diff and the code it touches. Read-only: do not edit, commit, push, or run
  `forge sync`/`forge doctor --fix`.
- The spec is the section "PR A: answers never stop silently" in
  `/root/.claude/plans/https-github-com-codewithjuber-mizan-use-glittery-treehouse.md`
  (search for that heading; it sits inside "R20 (8 Dec)"). Two recorded departures from it:
  `.forge/decisions.md` D-0085 (provider_unavailable stays a definite ending on the client) and
  D-0082..D-0086 generally.
- Test results so far: backend `tests/test_continuation_tools.py`, `test_chat_reliability.py`,
  `test_thinking_liveness.py`, `test_stream_overload.py`, `test_reasoning_budget.py`,
  `test_provider_resilience.py` and the provider suites pass (526); frontend typecheck, lint,
  372 Vitest tests, the node-script tests, build, size pass; Playwright `e2e/reconnect.spec.ts`,
  `smoke.spec.ts`, `research.spec.ts` pass on desktop and phone (25). A full `forge verify` is
  running separately; do not start another full test run.

## Questions to answer, each with file:line evidence
1. **Liveness cannot hang.** Can any path keep a provider call open past
   `MIZAN_LLM_MAX_CALL_SECONDS` (600 s), or keep a run past `MIZAN_CHAT_RUN_SECONDS`? Look at
   the thinking allowance in `backend/agents/base.py` (`_streaming_create`, the watchdog,
   `thinking` open/close tracking) and `backend/agents/provider_limits.py`. What if a
   `content_block_start` for thinking never gets its `content_block_stop`?
2. **No action is ever repeated.** The mid-stream overload path (`provider_retry_delay`,
   `provider_error_status`, `resumed_after_error`, `_INTERRUPTED_PROMPT` in `base.py`) and the
   continuation path (`TOOLS_HELD`, `held_tools`, `holds_tools`). Can a tool run twice, or a tool
   requested in a continuation/wrap-up run at all? Can the retry before text re-send a request
   whose stream had already produced a tool call? Is `TOOLS_HELD` ever left set for a later call
   (ContextVar reset paths, the copied context for the stream thread, exceptions)?
3. **Notes leak nothing.** Progress notes (`note` events): can a reasoning summary, the
   interrupted-work sentinel, or text an injected instruction planted reach the answer, the
   saved message, the timeline or the logs? Is every note scrubbed (`amanah.scrub`)?
4. **Only the draft is withdrawn.** `_TurnText` and the two retract sites in `_agentic_loop`:
   can a retract remove text from an earlier step, or leave a withdrawn draft in the saved
   answer? What does the transport (`backend/api/chat_stream.py` `withdrawn`) do when the
   draft is not the tail?
5. **The client never resends and never loops forever.** `frontend/src/utils/chatSse.ts`
   (`readOrLost`, `ConnectionLost`), `chatRequest.ts`, `chatRecovery.ts`
   (`recoveryRetryDelay`), `hooks/useChatRecovery.ts` (timers, the visibility/online/pageshow
   listener). Can any path POST the chat again, unlock Send before the outcome is known, leak
   timers or listeners, or check more often than the spec says? Does a page woken from sleep
   call a live stream lost wrongly?
6. **Anything else** you would block a merge for (security, a broken contract, a missing
   test for a claimed behaviour, docs that contradict the code).

## Report format
Verdict first: ALLOW or BLOCK. Then findings ranked most severe first, each with: file:line,
what is wrong, a concrete failure scenario, and the smallest fix. Mark each as must-fix or
should-fix. Say which questions you checked and found nothing. Keep it under 120 lines.
