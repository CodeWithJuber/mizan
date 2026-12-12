## What and why

Dependabot's #38 bumps oxlint from 1.90.0 to 1.95.0. oxlint 1.95 finds 12 more `react(refs)`, `react(immutability)` and `react(set-state-in-effect)` warnings in today's code, so `npm run lint` (cap 162) would fail on main with 165. A Dependabot PR's CI never runs lint (`scripts/ci/plan.py` runs it only on a push to main), so merging #38 alone would turn main red.

This PR fixes the 12 findings in code. The warning cap, `.oxlintrc.json` and disable comments are unchanged. Once it is merged, #38 can be merged.

- **`ChatProvider.tsx`:**
  - `sessionIdRef` is declared next to the `sessionId` state it mirrors, before the callbacks that read it.
  - The writes to `authEpochRef`, `recoveryHistoryRef`, `startNewSessionRef` and the `latest` actions ref happened during render. They now happen in layout effects, and `latest` is declared above the steering effect that reads it. Nothing reads them during render, and layout effects run before any passive effect or event handler.
- **`DebugCompare.tsx`:** a prompt sent from the chat is used when the debug status arrives, through `useEffectEvent`, ignored after cleanup. That replaces a second effect, which set state again and needed an `exhaustive-deps` disable comment, now removed. The history load is the same request written as a promise chain.
- **`MemoryPage.tsx`:** `load()` is the same request written as a promise chain. It behaves the same on success, on error and on an unreadable answer.

New Vitest specs cover each file; none had a spec before:
- `ChatProvider.spec.tsx`, 9 tests: switching chats, new and deleted chats, the history read when a run is recovered, a sign-in change, the latest-actions ref and steering;
- `DebugCompare.spec.tsx`, 6 tests: the prompt hand-off, including under StrictMode;
- `MemoryPage.spec.tsx`, 3 tests: loading and errors.

They pass on the old code and on this one. Breaking each fix one at a time made them fail, with one exception: never updating `authEpochRef` fails no test. That guard is redundant in practice, since every history read also checks the token and chat id, and it is kept.

## How it was checked

- `npx oxlint@1.95.0 --max-warnings 162 src e2e`: 153 warnings, exit 0 (165 before).
- `npm run lint` with the pinned oxlint 1.90: 155 warnings (unchanged); colour classes 1526 of 1526 allowed.
- `npm run typecheck`, exit 0.
- `npm test`: 36 files, 259 tests passed.
- `npm run build`, and `npm run size`: every budget passes.
- `npm run e2e`, desktop and phone: 85 passed, 17 skipped (16 screenshot tests that need `SCREENSHOTS=1`, and one phone-only drawer test).
- Before this, every Dependabot update was tested together on main at `f55708a`, with the newest versions their ranges allow:
  - backend: ruff, mypy, and 4,737 tests passed;
  - frontend: typecheck, Vitest, build and size all passed.

  The only test failure was `test_workspace_forgekit.py::test_the_command_runs_the_real_forgekit_and_changes_no_file` under `-n 4`. It fails the same way with the old packages, so the updates did not cause it, and CI skips it because ForgeKit isn't installed there.
- A read of the diff by the lead.

## Checklist

- [x] The tests, lint and typecheck pass locally (frontend gates above; no backend change).
- [x] A change in behaviour updates its document under `docs/` (no behaviour changes).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
