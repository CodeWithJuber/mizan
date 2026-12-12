# F2c report: rollout evals and parallel harness jobs

Worktree: `/home/user/wt/forgekit-rollouts`. Branch: `ccr-7b6d230e-z77qst-rollouts`. Base: origin/master 8a9cec24.
Status: committed locally. Not pushed. No PR opened.

## Commits

| SHA | Message |
| --- | --- |
| 653587a0 | `feat(harness): run queued jobs in parallel, each in its own git worktree` (12 files, +425/−27) |
| c42be545 | `feat(eval): rollout evals with pass@k, pass^k, a frozen lite set and harness A/B` (22 files, +1454/−36) |
| 159fbaf7 | `refactor(eval): read suites with certify's inputJson, not a new readJson helper` |

- All three commits end with the two requested trailers. No model id appears elsewhere in the commits or the code.
- I verified commit 1 on its own in a temporary worktree: `docs check`, biome (errors), `typecheck`, and the harness, workspace, ratchet, layering, commands and docs_check tests all pass. That worktree and its temp branch have been deleted.

## Survey: what already existed and what was missing

- **pass@k:** existed as `ladder.passAtN(m,k,n)` (src/ladder.js:53), which is equal to Chen's 1 − C(n−c,k)/C(n,k). Missing: pass^k, any runner that repeats a task, and per-task reporting.
- **Frozen suite:** `rollout_eval.freezeSuite`/`checkFrozen` (src/rollout_eval.js:40, :101) existed. They hash the whole suite, require at least 20 tasks, and use the paired baseline/candidate schema. Missing: a per-task lite set, a refusal that names the changed task, and `--refreeze`.
- **Regression tasks from failures:** nothing existed. Records are read through `readHarnessRun` (src/harness_trace.js), which already validates the id against `/^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$/` and hashes it into a directory under FORGE_HOME. Redaction is `redactSecrets`/`hasSecret` in src/secrets.js.
- **Harness A/B:** `harness_council.recordShapeTrial` (src/harness_council.js, around lines 150–170) uses `gradeLadder` for team-vs-single shapes only. Missing: comparing two profiles on the same model.
- **Parallel jobs:** `dispatchNext` (src/harness_jobs.js) claimed and ran one job in the main checkout, and `jobs work` took no flags. The store's claim/lease (`BEGIN IMMEDIATE`) was already safe for concurrent claims. Missing: N lanes, worktrees, cleanup, and a working directory for each run.
- **Worktree helper:** src/workspace/worktrees.js existed for sessions only (`ws`). It never forces removal and always keeps the branch. I reused it rather than adding a new git spawn site.
- **src/eval.js** is the impact-oracle scorer and is unrelated.

## What was built (final file:line)

### Evals
- **src/ladder.js:22 `LADDER_LEVELS`** is shared with `cli/evidence.js teamLadder`, which loses its local copy. **src/ladder.js:68 `passAllN`** computes pass^k as ∏(c−j)/(n−j).
- **src/rollout_eval.js**, added to the existing module:
  - `passAtK` :268 and `passHatK` :273
  - `checkEvalSuite` :329: version 1, 1–1000 tasks, unique ids; a task is ≤16 KiB with no NUL, ESC or secret-shaped text
  - `taskDigest` :344: canonical SHA-256 of task, acceptance and profile
  - `freezeLite` :359 and `liteTasks` :394: refuses a changed or missing task by name unless `refreeze`
  - `runRepeats` :430, `summarizeRepeats` :455
  - `compareArms` :491: B is the group and A the pool in `gradeLadder`; the two arms must differ
  - `failureTask` :519: refuses passed and unfinished runs; every string is redacted; `source{run,status,reason}`
- **src/commands_eval.js:9 `EVAL_COMMAND`:** a strict registry entry in its own module (core layer, added to test/ratchets/layers.json), following the commands_certify.js precedent.
  - src/commands.js only gains an import, `eval:` and its GROUPS entry. It stays at 2723 lines because I reflowed its header comment.
  - The `harness` entry is untouched.
  - src/cli.js:119 adds the handler.
- **src/cli/eval.js:145 `handleEval`:** subcommands `run`, `ab`, `freeze` and `add-failure`.
  - The suite is `.forge/evals/suite.json`; the lite set is `<suite>.lite.json`.
  - Input JSON is read through certify's shared `inputJson` (bounded, refuses symlinks) and written atomically.
  - The real runner is `harnessRunner` :61. Each attempt is one `runProjectHarness` run in a fresh `evals` worktree of HEAD, discarded afterwards in a `finally`. A run passes when its status is `done` and `evidence.ok === true`.
- **src/workspace/worktrees.js:197 `discardWorktree`:** force-removes a worktree and its branch, only for the `evals` kind.

### Parallel jobs
- **src/workspace/worktrees.js:** adds kinds `ws`, `jobs` and `evals` (`checkKind`, `homeOf`). `branchName`, `worktreePath`, `createWorktree`, `listWorktrees` and `removeWorktree` take a kind. Ids must still be UUIDs, so a path or branch cannot contain `..`, a separator or a leading `-`.
- **src/harness_jobs.js:**
  - :261 `MAX_PARALLEL = 16`
  - :278 `dispatchParallel`:
    - validates N and requires a repository with a commit before claiming anything;
    - runs N lanes of `dispatchNext`; each claims synchronously before its first await, through the store's own lease;
    - each lane creates or reuses `.forge/worktrees/jobs/<id>` on `forge/jobs/<id>`;
    - keeps the worktree of a job that will resume, and of a failed job under `--keep-failed`;
    - otherwise calls `removeWorktree`, which keeps a dirty worktree and names its files;
    - uses `Promise.allSettled`; errors are redacted.
- **src/harness_jobs_cli.js:72 `workFlags`:** parses `--parallel N`, `--parallel=N` and `--keep-failed`. `--keep-failed` requires `--parallel`; anything else is refused. Plain `work` behaves as before.
- **src/harness_loop.js:267 `workdir`** must be an absolute path. It is used for the gate root, the tool root, repository slices and verify. The record, trust, pause and approvals stay on `root`. src/harness_runtime.js:117 passes it through.

### Docs (same change)
- docs/GUIDE.md: a new `forge eval` section after the team ladder.
- docs/HARNESS.md: a paragraph on parallel jobs, an evidence-table row and an eval paragraph.
- README.md: a new failure-mode bullet.
- mintlify/cli/substrate.mdx: a `forge eval` section.
- mintlify/guides/supervised-runs.mdx: "Running queued jobs in parallel" and "Measuring a harness change".
- Generated blocks via `node src/cli.js docs render`: global/commands/skills/eval/SKILL.md and the README, GUIDE, EVIDENCE, ARCHITECTURE and help blocks.
- Changelog: changelog.d/ccr-7b6d230e-z77qst-rollouts.md (`### Added`).

## Tests added (each failed before its change)

Fail-first evidence is in the scratchpad:
- f2c-failfirst-eval.txt: missing `LADDER_LEVELS`, `checkEvalSuite` and `src/cli/eval.js`.
- f2c-failfirst-jobs.txt: missing `MAX_PARALLEL`; the jobs-kind test fails; the workdir test fails with ENOENT.
- f2c-failfirst-evalwt.txt: the real runner had no worktree isolation.
- f2c-failfirst-discard.txt: no `discardWorktree` export.

| File | Tests |
| --- | --- |
| test/ladder.test.js:26 | `passAllN` against C(k,n)/C(m,n), and `LADDER_LEVELS` |
| test/rollout_eval.test.js | :99 both estimators against brute-force enumeration; :143 suite validation; :165 lite freeze and refreeze; :208 repeats and summary; :249 A/B on the ladder; :295 redacted regression task |
| test/eval_cli.test.js | :73 add-failure from a real `runHarness` failed run, with an injected credential built at run time and absent from the suite file; :98 refusals (passed run, `../../etc/passwd`, `..`, `a/b`, `-rf` as an unknown flag, `-- -rf` as an invalid id, unknown run); :123 freeze, `--lite` refusal naming the task, `--refreeze`; :166 ab; :194 missing, symlinked or invalid suite; :209 every attempt starts from HEAD in its own worktree, and none is left behind even when the run throws |
| test/workspace_worktrees.test.js | :150 jobs namespace; :178 `discardWorktree` removes an eval worktree and its branch and leaves a session worktree's work alone |
| test/harness_jobs_parallel.test.js | real temp git repos: :39 two jobs run at once, none twice, cleanup with branch kept; :85 keep-failed, dirty kept, parked job resumes in the same worktree; :136 caps (0, −1, 17, 1.5, NaN, "2") and a non-repository refused before any claim; :151 CLI flag parsing |
| test/harness_loop.test.js:466 | a run with a workdir edits and verifies there; its trace and approvals stay with the project |

No network and no model calls. Runners and models are stubs. Worktree tests use `mkdtemp` + `git init`.

## Check outputs

- **Touched and related suites**, at the final tree: collective, commands, docs_check, docs_render, eval, eval_cli, evidence, evidence_team, ladder, layering, ratchet, rollout_eval, `workspace_*` and `harness*`. Result: 475 tests, 474 pass, 0 fail, 1 skipped (the opt-in Docker smoke test).
- **Full `npm test` at HEAD 159fbaf7** (`scratchpad/f2c-npmtest-final2.txt`): 4897 tests, 4880 pass, 4 fail. All 4 are known environmental failures: the crawl proxy (#951), the mail_audit/review proxy (#2661), standup CLI (#4292, PR #375) and serve loopback (#4499). The trust_defaults and harness_plan_cli failures did not occur in this run.
- **`npx @biomejs/biome check`:** 0 errors, 13 warnings, 77 infos. The one diagnostic in my files is a pre-existing `useTemplate` info in `rollout_eval.save()`, present on master.
- **`npm run typecheck`:** clean.
- **`node src/cli.js docs check`:** "✓ docs and code agree".
- **Ratchets:** commands.js 2723 lines (limit 2723); no new empty catch; no new git spawn site (everything uses `util.git`); readjson-definitions holds at 15.
- **End-to-end** in a trusted temp harness project:
  - `harness jobs work --parallel 2` returns `{parallel:2, jobs:[]}`;
  - `--parallel 99` is refused;
  - `--keep-failed` alone is refused;
  - plain `work` returns `null`.
- **Secret scan:** `git log -p origin/master..HEAD | generic_rule.py` prints `hits: 0`. Grep for `gh[pousr]_|AKIA|xox|-----BEGIN` finds nothing. The `sk-` matches are only `task-id` and `passk-passk` (an anchor).
- **Repo hygiene:** the node_modules symlink is ignored and was never staged.

## Open items and risks (smallest safe choices made)

1. **Done jobs usually keep their worktree.** A finished job whose edits are uncommitted keeps its worktree, with its files named, because removal never forces and nothing auto-commits. Harness edits are normally uncommitted, so most successful jobs will keep theirs. How job results get merged back (commit on the job branch, PR, discard) is not designed yet and needs a decision.
2. **`--parallel N` runs one batch** of up to N jobs and does not drain the queue. MAX_PARALLEL is 16, a hand-set choice.
3. **`harness` help does not mention `--parallel`.** The usage and summary of the `harness` registry entry were left untouched for PR #374. After #374 merges, add it in src/commands_harness.js. The flags are documented in HARNESS.md, Mintlify and the jobs CLI error text.
4. **Merge conflicts with #374 are likely:**
   - the commands.js import block, next to `commands_certify`;
   - the test/ratchets/layers.json core list;
   - adjacent sections of HARNESS.md and supervised-runs.mdx;
   - generated counts.

   Resolve by keeping both sides and running `node src/cli.js docs render`.
5. **Eval assumptions:**
   - A run passes on `done` plus `evidence.ok`.
   - An attempt parked on approval counts as a failure.
   - Runs are sequential, with no budget cap across the whole eval beyond each run's own budget.
   - Each attempt's worktree starts from HEAD, so uncommitted changes in the checkout are not evaluated.
6. **The lite hash covers task, acceptance and profile only.** It does not cover the repository commit, the harness config or the verifier. Scores can still move with those, and the result does not record the commit.
7. **The A/B vote is computed from pass/fail only.** Harness runs have no free-form answer, so the ladder's level-2 vote counts wrong answers as one bloc. The output prints the ladder's standard caution about this.
8. **`.forge/worktrees/` shows as untracked** in user repos. It is not in `FORGE_PRIVATE_DIRS`, and session worktrees already behave the same way.
9. **Where records live.** Harness run records are in FORGE_HOME/harness-runs, not `.forge/harness/runs`. `add-failure` relies on the run store's id validation and hashing for path safety.

## Lesson worth recording

The `readjson-definitions` ratchet counts tracked files only. It passed while `src/cli/eval.js` was untracked and failed in the full run once the file was committed (`f2c-npmtest-final.txt`). The fix is in 159fbaf7, and the full suite is green apart from the 4 known failures. For the main session: rerun `test/ratchet.test.js` after `git add`, not before.

## Review follow-up (from f2c-review.md: 1 MEDIUM, 2 LOW)

New commits on `ccr-7b6d230e-z77qst-rollouts`, local only, not pushed:

| SHA | Message |
| --- | --- |
| ff1d78b3 | `fix(harness): verify a worktree run against the project's receipt` |
| 71bf4611 | `fix(harness): name worktree failures, reuse a job's branch, undo half-made worktrees` |

### 1. MEDIUM: the receipt verifier in a worktree

**Choice.** I kept receipt mode working in a worktree. I did not refuse it and did not auto-run `forge verify`: running suites the agent may have edited, on the host, is exactly what receipt mode exists to avoid.

**How it works.**
- `src/harness_loop.js:1333` passes `project: root` to the verifier, next to `root: workdir`.
- `src/harness_verify.js:388/393` resolves `project`. `checkReceipt(root, project)` at :62 reads the signed `provenance.json` and the authenticated event from the project's `.forge`. `verifyClaim` computes the tree in the worktree (`cwd: root`).
- A run passes only while the worktree is the same commit with an identical fingerprint. The fingerprint is path-independent and excludes `.forge/`.
- So a project receipt never vouches for a worktree's edits. As in the checkout, a task that edits files needs the `container` verifier.

**Not a silent failure.** `src/cli/eval.js:118 verifierNote` adds `verifier` and `caution` to the `run` and `ab` results and prints them when the mode is `receipt`.

**Tests** (each failed first; see `f2c-failfirst-receipt.txt`):
- `test/harness_verify.test.js:112` uses a real `forge verify` receipt and a real job worktree:
  - with no project given, verification fails;
  - with the project given, it passes;
  - a tracked edit fails;
  - an untracked file fails;
  - after a restore and `git clean`, it passes again;
  - a receipt for uncommitted project changes fails against the clean worktree.
- `test/harness_loop.test.js:466` asserts the loop passes `project`.
- `test/eval_cli.test.js` checks the caution. Before the change, `r.verifier` was undefined.

**Docs:** the HARNESS.md verifier table, the parallel section and the evidence row; the GUIDE eval section; the Mintlify guide; and the changelog.

### 2. LOW: worktree failures were masked

- **Real cause reported.** `src/harness_jobs.js:~300`: the lane catches a `worktreeFor` failure and returns `{status:"dispatch_error", reason:"the job's worktree could not be prepared: <cause>"}`. The job's result names the cause, it is still retried with backoff, and the job never runs without its worktree.
- **Leftover branch reused.** `worktreeFor` reuses a listed worktree only when its folder exists. Otherwise it calls `createWorktree(..., {reuseBranch: true})` (harness_jobs.js:291), which:
  - prunes a stale registration (worktrees.js:101);
  - checks out the job's existing `forge/jobs/<id>` branch with its commits;
  - never deletes, recreates or moves the branch.

  Without `reuseBranch`, an existing branch is still refused.
- **Tests** (each failed first; see `f2c-failfirst-review23.txt`):
  - `test/harness_jobs_parallel.test.js:177`: a job commits, parks, has its folder deleted or its worktree removed through git, then resumes on its branch and finishes `done`. A plain file at the worktree path makes the job's result read "worktree could not be prepared: a folder already exists", not "Runner unavailable", and the job stays queued.
  - `test/workspace_worktrees.test.js:231`: the `reuseBranch` unit test.

### 3. LOW: half-made worktrees

**Fix.** `src/workspace/worktrees.js:140 undoCreate`. When `git worktree add` leaves HEAD on another commit, it:
- force-removes the worktree, which this call created into a folder that did not exist before;
- prunes the stale record;
- deletes the new branch only when this call created it and `rev-list base..tip` counts 0;
- otherwise names the kept branch (and any folder left behind) in the error.

A pre-existing folder or branch is still refused before git runs.

**Test.** `test/workspace_worktrees.test.js:208` uses a real `post-checkout` hook (POSIX only):
- with `reset --hard HEAD~1`, the folder, the registration and the branch are all gone;
- with a hook that commits, the branch is kept and the error says so.

### Checks at HEAD 71bf4611

- **Targeted tests:** the `harness*`, `workspace_*`, eval_cli, rollout_eval, ladder, ratchet, layering, commands, docs_check and docs_render suites. Result: 461 tests, 460 pass, 0 fail, 1 skipped (the opt-in Docker test).
- **Full `npm test`** (`f2c-npmtest-review.txt`): 4901 tests, 4884 pass, 4 fail. The 4 are the known environmental failures: crawl proxy, review proxy, standup, serve loopback.
- **`npx @biomejs/biome check`:** 0 errors, 13 warnings, 77 infos. Same counts as before.
- **`npm run typecheck`:** exit 0.
- **`node src/cli.js docs check`:** "✓ docs and code agree".
- **Ratchets:** `commands.js` is still 2723 lines; no new empty catch.
- **Isolation check.** Commit ff1d78b3 was checked on its own from an index export: docs check, the 6 affected test files, biome errors and tsc all pass.
- **Secret scan:** `git log -p origin/master..HEAD | generic_rule.py` prints `hits: 0`. Grep for `gh[pousr]_|AKIA|xox|-----BEGIN` finds nothing.

### Remaining open items

- **Receipt mode cannot pass editing tasks**, in a worktree or in the checkout. Evals and parallel jobs of tasks that edit need `forge harness verifier set <container.json>`. This is documented, and eval prints a caution.
- **Unreadable git errors.** When `git worktree add <path> <branch>` fails for reuse (for example, the branch is checked out in another worktree elsewhere), the message is generic: util.git swallows git's stderr.
