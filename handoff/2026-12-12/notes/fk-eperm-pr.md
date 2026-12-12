## What & why

CI's macOS install smoke failed on master with `kill EPERM` thrown from the hook bench (`test/bench.test.js`, "bench hooks: work a chain detaches without a busy marker has ended when runHookBench returns").

The bench drains each run by probing its process group with `kill(-pgid, 0)`. `groupAlive` treated every error except `ESRCH` as fatal. Darwin answers the probe with `EPERM` while a member of the group has exited but has not been reaped yet. That is a moment the drain should wait through, not a reason to end the whole bench.

The fix:
- **`signalGroup(pgid, signal, kill = process.kill)`** in `bench/hooks.mjs`, exported so it can be tested. It sends the signal to the whole group, with `0` only probing:
  - `ESRCH` means the group is gone;
  - `EPERM` means it is still there;
  - any other error is rethrown.
- `groupAlive` probes through `signalGroup`, so on `EPERM` the drain keeps waiting within `DETACHED_DRAIN_MS`.
- The `SIGKILL` at the drain deadline goes through `signalGroup` too, so an `EPERM` there counts the run as stopped instead of throwing.
- A new test, `test/bench_signal_group.test.js`, gives `signalGroup` a stand-in `kill` that fails with a chosen code. Its 4 tests failed before the fix (no export) and pass after it.
- A release note is in `changelog.d/`. `ARCHITECTURE.md` was re-rendered: the repo map's `test → bench` edge count went from 9 to 10 because of the new test file.

The failure can't be reproduced on Linux, so this PR's own macOS install smoke is the real check.

## Checklist
- [x] `npm test` passes on the supported CI versions (Node 22 and 24): the full suite passes locally on Node 22; CI covers both.
- [x] `npm run check` passes (Biome lint + format)
- [x] New public functions have a test (`signalGroup`)
- [x] Conventional commit message (`fix(bench): …`)
- [x] Release note added under changelog.d
- [x] No new runtime dependency
- [ ] Substrate/docs updated: not applicable, no substrate, router, gate or MCP change

## Risk & rollback
- Risk level: low. Only the bench's drain changes, which affects test and bench runs, not the CLI.
- Rollback plan: revert this commit.

## Extra checks (tick if applicable)
- [x] `npm run typecheck` passes
- [x] Errors handled: only `ESRCH` and `EPERM` are absorbed, and anything else is rethrown (tested)
- [ ] Authorization/ownership checked: not applicable
- [x] Logs contain no secrets/PII
- [x] If AI-assisted: I understand it, verified the package APIs, and it has tests

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
