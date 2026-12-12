## What & why

This is the evaluation half of the harness-engineering work: LangChain's eval practice ("How we benchmark": several runs per task, a frozen lite set) and Decoding AI's step 7 (custom benchmarks). It follows F2a (#342) and F2b (#374, `traces analyze` and `replay --rerun`), and does not depend on #374. A survey of master (8a9cec24) found:
- pass@k already in `ladder.passAtN`, and a whole-suite freeze in `rollout_eval`;
- no repeat runner, no pass^k, no regression tasks from failures, no profile A/B, and only one job at a time.

1. **`forge eval run | ab | freeze | add-failure`** (new `src/commands_eval.js` + `src/cli/eval.js`, extending `src/rollout_eval.js` and `src/ladder.js`).
   - **`run`:**
     - **Repeats:** each task runs k times. It reports pass@k (Chen's unbiased 1 − C(n−c,k)/C(n,k), the existing `passAtN`) and pass^k (C(c,k)/C(n,k), new `passAllN`), per task and overall.
     - **Isolation:** each attempt runs in a fresh worktree of HEAD (`.forge/worktrees/evals/<uuid>`) that is discarded afterwards. Otherwise a repeat would start from the previous attempt's edits and inflate pass@k.
   - **`freeze`:** writes a frozen `lite` set: task ids plus a canonical SHA-256 of each task's text, acceptance and profile. A run refuses a changed or missing lite task by name until `--refreeze`, which names the changed ids.
   - **`add-failure <run>`:** turns a failed recorded harness run into a regression task.
     - The run id is validated by `readHarnessRun`'s pattern and hashed into the directory name.
     - Passed and unfinished runs are refused.
     - Every string written passes through `redactSecrets`.
   - **`ab`:** compares two harness profiles on the same route at an equal budget, graded by `gradeLadder`. The two arms must differ.
2. **`forge harness jobs work --parallel N [--keep-failed]`** (`src/harness_jobs.js`, `src/harness_jobs_cli.js`, `src/workspace/worktrees.js`).
   - **Lanes:** up to 16 lanes, each claiming through the jobs store's existing lease (`BEGIN IMMEDIATE`), so no job runs twice. N ≤ 0, N > 16, `1e1` and a repeated flag are refused.
   - **Worktrees:**
     - each job runs in `.forge/worktrees/jobs/<id>` on branch `forge/jobs/<id>`;
     - ids are the store's UUIDs, checked before any `git` call, and the base ref goes through `--end-of-options`;
     - a job resumes on its leftover branch with its commits, which is never deleted or recreated;
     - finished worktrees are removed without force, so a dirty one is kept with its files named;
     - a failed one is kept with `--keep-failed`.
   - **Root vs worktree:** a harness run takes a `workdir`. Tools, gate validation and verification run there; the run record, trust, the pause switch and approvals stay on the project root. Config and trust load from the root, so a job cannot raise its own trust by editing its worktree.
   - **Receipt verification in a worktree:** the project's signed receipt passes a worktree only while the worktree is byte for byte the tested commit and tree. Any edit, or any untracked file, fails. So tasks that edit need a container verifier, and `eval run`/`ab` say so when the receipt verifier is in use.

`src/commands.js` stays at its line ratchet (2723). The `harness` entry is untouched, so `--parallel` appears in `harness --help` only after #374 moves that entry to `commands_harness.js`. I'll add it there in a follow-up.

## Checklist
- [x] `npm test` passes, Node 22 locally: 4901 tests, 4884 pass. The 4 failures fail identically on clean master in this container (crawl proxy, review proxy, serve loopback; standup is fixed separately in #375). Targeted and ratchet suites: 73 pass, 1 skipped (opt-in Docker).
- [x] `npm run check` / Biome: no errors.
- [x] New public functions have a test:
  - `test/rollout_eval.test.js`, `test/eval_cli.test.js`, `test/ladder.test.js`;
  - `test/harness_jobs_parallel.test.js`, `test/workspace_worktrees.test.js`;
  - `test/harness_loop.test.js`, `test/harness_verify.test.js`.

  Each test failed before its change. The worktree tests use real temp git repos; there are no network or model calls.
  `1930fe68` makes the eval CLI tests hold on Windows: the temp repo sets `core.autocrlf=false`,
  and the link refusal is a separate POSIX-only test, like certify's.
- [x] Conventional commit messages.
- [x] Release note in `changelog.d/ccr-7b6d230e-z77qst-rollouts.md`.
- [x] No new runtime dependency.
- [x] Docs: `docs/HARNESS.md`, the `eval` skill and help, the Mintlify CLI and supervised-runs pages, and `docs render`. `node src/cli.js docs check` passes.

## Risk & rollback
- **Risk level:** medium.
  - `forge eval` is new.
  - `--parallel` is opt-in; plain `jobs work` behaves as before.
  - The only change to existing behaviour is the `workdir`/`project` plumbing in `runHarness` and the verifier. Both default to the project root, which keeps today's behaviour.
- **Rollback plan:** revert the PR. Worktrees under `.forge/worktrees/{jobs,evals}` can be removed with `git worktree remove` / `git worktree prune`.

## Extra checks (tick if applicable)
- [x] `npm run typecheck` passes.
- [x] Input is validated at boundaries:
  - job and run ids, the parallel count, and suite size and shape: 1–1000 tasks of ≤16 KiB each, with no NUL, ESC or secret-shaped text;
  - suite files are read bounded, with symlinks refused on POSIX. On Windows a link is followed:
    the shared reader relies on O_NOFOLLOW, which Windows lacks, as with `forge certify` inputs.

  There are no new empty catches; the ratchet stays at 236.
- [ ] Authorization/ownership checked: not applicable. Trust and approvals stay on the project root, as above.
- [x] Logs contain no secrets. Every string `add-failure` writes and every lane error passes through `redactSecrets`. The tests use credential-shaped values built at run time.
- [x] If AI-assisted: I understand it, verified the APIs, and it has tests.
  - **The independent review** of the diff, spec and tests said ALLOW. It:
    - compared `--help` on master and the branch: only `eval` is new, and no command, alias or flag was lost;
    - ran `--parallel 3` in a temp repo and saw 3 distinct jobs in 3 worktrees;
    - checked the pass@k and pass^k edge cases;
    - proved redaction with `sk-ant-…`/`ghp_…`-shaped values built at run time.
  - **Its three findings** are fixed in `ff1d78b3` and `71bf4611`, each test-first:
    - receipt verification in a worktree always failed;
    - a worktree-creation failure was reported as "Runner unavailable";
    - a half-made worktree was left behind.
  - **Open design point:** a finished job whose edits are uncommitted keeps its worktree, since removal never forces. Merging job results back is a follow-up.

**CI note:** "Secret scan (gitleaks)" will fail here as on every PR until #373's `.gitleaksignore` reaches master. That finding is commit `e1eceefd` on `research/memory-retrieval-budget-study`, not this change. The standup test failure is fixed by #375.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
