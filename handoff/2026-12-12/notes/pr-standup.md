## What & why

`test/standup.test.js` "forge standup through the CLI, and the dashboard's Standup route" fails on every branch from 6 Dec 2026 12:00 UTC.

- **Cause:** the test runs `standup --json --since 7d` in a child process, which reads the real clock. Its fixture sessions were dated from a pinned `NOW = 2026-11-29T12:00Z`. Once that date was more than 7 days old, every session fell outside the window, and `sessions.length >= 7` failed.
- **Where it showed:** the failure appeared in the Node 22, Node 24, quality-gate and install-smoke jobs, e.g. on #374 (run 47667558110).
- **Fix:** `NOW` comes from the real clock, with a comment explaining why. Every other assertion in the file is relative to `NOW`:
  - the board and history use rolling windows;
  - the dated Codex paths are only walked, never parsed for a date.

  So the unit tests stay deterministic, and the CLI test and its child process now share one clock. One line of test code changes; nothing in `src/` does.

## Checklist
- [x] `npm test` passes on the supported CI versions (Node 22 and 24). Locally, `test/standup.test.js` failed 1 of 3 before the change and passed 3 of 3 after it, in four runs.
- [x] `npm run check` passes (Biome lint + format): `biome check test/standup.test.js` is clean.
- [ ] New public functions have a test: not applicable (test-only change).
- [x] Conventional commit message (`test(standup): …`).
- [ ] Release note under changelog.d for user-facing changes: not applicable (no user-facing change).
- [x] No new runtime dependency.
- [ ] Substrate/docs updated: not applicable. `node src/cli.js docs check` passes.

## Risk & rollback
- Risk level: low. Test-only.
- Rollback plan: revert the commit.

## Extra checks (tick if applicable)
- [ ] `npm run typecheck` passes: not run (no source change).
- [ ] Input validated at boundaries: not applicable.
- [ ] Authorization/ownership checked: not applicable.
- [x] Logs contain no secrets/PII.
- [x] If AI-assisted: I understand it, and the test failed before and passes after.

**Note:** this PR's "Secret scan (gitleaks)" check will fail like every other PR's until #373's `.gitleaksignore` reaches master. That finding is commit `e1eceefd` on `research/memory-retrieval-budget-study`, not this change.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
