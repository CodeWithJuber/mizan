## What & why

Renaming a test case in its own file made `forge verify` say **SUSPECT**, even when every check was kept. It happened on a real change: a review reversed one rule in a MIZAN branch, so the test `test_tools_the_agent_allows_win_and_denials_add_up` became `test_a_profile_only_narrows_the_tools_and_denials_add_up`. The new case kept four of its five assertions, inverted the fifth on purpose, and added one. The scan matched cases only by name, shape or an identical body, so the old case looked "removed or renamed" and turned an otherwise clean run into SUSPECT. The same edit under the old name was never a finding.

**The change** (`src/test_integrity.js`). After the four existing pairing passes, a fifth pass pairs a leftover old case with a new case when:
- both are in the same file and both are named;
- the new case has at least as many strong checks, and at least as many checks in all (strong plus weak);
- the new case keeps at least 60% of the old case's lines that contain a word character (`RENAME_KEPT`).

The best-scoring candidate wins, and one old case pairs with at most one new one.

**What a person sees.** A paired rename is not a finding. It is returned as `testIntegrity.renamed` (`{file, line, from, to}`, deduplicated, at most 30, names passed through `redactSecrets`) and printed as `test renamed: "file":line "old" → "new"`. A pair whose new case adds a trivial assertion is still reported.

**Still flagged** (tests in `test/test_integrity.test.js`):
- a rename that drops a check;
- a rename that trades a strong check for a presence check;
- a rename with the same number of checks over an unrelated body;
- a rename that also moves to another file;
- a case deleted while an unrelated one is added beside it.

**Docs:** the SUSPECT rows in `docs/GUIDE.md` and `mintlify/concepts/verification-gates.mdx`, and `changelog.d/ccr-7b6d230e-z77qst-rename-scan.md`.

## Checklist
- [x] `npm test` passes on the supported CI versions (Node 22 and 24). Locally 5081 of 5095 pass; the one failure is "serve: loopback hosts are unchanged and silent", which needs IPv6, and this container has none. It is not touched by this change.
- [x] `npm run check` passes (Biome lint + format)
- [x] New public functions have a test (three new cases; `test_integrity.test.js` 10/10, with `verify.test.js` 72/72)
- [x] Conventional commit message (`fix(verify): …`)
- [x] Release note added under [changelog.d](https://github.com/CodeWithJuber/forgekit/tree/master/changelog.d) for user-facing changes
- [x] No new runtime dependency (dev deps ok)
- [x] Substrate/docs updated if this changes `forge substrate`, `forge impact`, router/gate, or MCP substrate tools (n/a; the verification-gates docs are updated)

## Risk & rollback
- **Risk level:** low. The pass only runs on cases the four earlier passes left unpaired. It can only turn a "removed or renamed" finding into a listed rename, and only when no check is lost. Any other finding still makes the run SUSPECT.
- **Rollback plan:** revert the commit. The scan then reports every rename again.

## Extra checks (tick if applicable)
- [x] `npm run typecheck` passes
- [x] Input validated at boundaries; errors handled (no swallowing)
- [ ] Authorization/ownership checked (if it touches access)
- [x] Logs contain no secrets/PII (the file and case names pass through `redactSecrets`)
- [x] If AI-assisted: I understand it, verified the package APIs, and it has tests. Written by Claude Code.

Measured on the MIZAN branch (`ccr-7b6d230e-z77qst-profiles`) with base `9652683`, the scan is now clear and lists that rename. `node src/cli.js docs check` passes.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
