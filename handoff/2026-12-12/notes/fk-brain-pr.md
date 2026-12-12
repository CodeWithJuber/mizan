## What & why

In a fresh clone of a repository that commits its project memory, `forge sync` removed the whole "Project memory (Forge brain)" block from `AGENTS.md`.

The cause: `brainBlock` read the block from `.forge/brain/AGENTS.brain.md`, which is a generated index. Repositories ignore that file while committing `.forge/brain/facts/`, so a clone has the facts but no index. Only `forge remember`, `forge brain` and the cortex MCP rebuilt it. That also meant a fact edited by hand stayed out of `AGENTS.md` until the next `forge remember`. We found this in MIZAN: running `forge sync` with 2.6.0 dropped its 7 committed facts.

The fix: `brainBlock` now rebuilds the index from the facts and the repo ledger every time it is read. When there is no fact, it returns nothing and writes nothing.

Tests (`test/brain.test.js`):
- a fresh clone (facts present, index removed) keeps its block through `sync`;
- a fact file edited after its index was built reaches the block;
- no brain gives no block and creates no folder.

The first two failed before the fix. The brain, sync and ledger suites pass: 61 of 61.

## Checklist
- [x] `npm test` passes on the supported CI versions (Node 22 and 24): the full suite passes locally on Node 22 except `serve: loopback hosts are unchanged and silent`, which needs IPv6 (`::1`) that this container lacks; it is unchanged by this PR and passes in CI
- [x] `npm run check` passes (Biome lint + format)
- [x] New public functions have a test (no new export; `brainBlock` behaviour is tested)
- [x] Conventional commit message
- [x] Release note added under changelog.d
- [x] No new runtime dependency
- [ ] Substrate/docs updated: not applicable

## Risk & rollback
- Risk level: low. The block is rebuilt on each sync from the same facts `forge remember` indexes, and nothing is written when there is no fact.
- Rollback plan: revert this commit.

## Extra checks (tick if applicable)
- [x] `npm run typecheck` passes
- [x] Errors handled (unchanged paths; `ledgerFacts` already fails soft)
- [ ] Authorization/ownership checked: not applicable
- [x] Logs contain no secrets/PII
- [x] If AI-assisted: I understand it, verified the package APIs, and it has tests

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
