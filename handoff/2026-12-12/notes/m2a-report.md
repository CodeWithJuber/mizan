# M2a report: Imtihan isolation, loop tracing, benchmark basics, Ibrah from use

Worktree `/home/user/wt/mizan-imtihan`, branch `ccr-7b6d230e-z77qst-imtihan`, from origin/main 25336bd. Committed locally. Nothing was pushed and no PR was opened.

## Commits

| SHA | Subject |
|---|---|
| 714bda4 | fix(imtihan): evaluations act for no one and trace the loop's tools (items 1–3) |
| 0e5db72 | feat(imtihan): pass@k, five repeats, a frozen lite set, a harness fingerprint, slow/partial/corrupt faults (item 4) |
| 9ae1c7b | feat(imtihan): turn a failed answer into an Ibrah regression task (item 5) |

## What I checked in the survey (against 25336bd)

1. **Runs used `stateless.bind()` only.** `imtihan/runner.py` `run_suite` and `tadbir/muqabala.py` `compare` did nothing more. `security/sakk.py` `record_tool`/`record` checked no binding. So every tool call in an AGI-test run or a debug comparison wrote a receipt into the chain of the admin who started it. Confirmed.
2. **Games memory ignored the stateless binding.** `imtihan/games/play.py` `mizan_arm` always used `_MEMORY[owner]` and always wrote `sijill.note`. Confirmed.
3. **`_execute_tool_safe` (agents/base.py) opened no trace span.** Only Tadbir's `engine._tool` did, so Muqabala's `tool_calls` missed the loop's calls. Confirmed.
4. **Benchmark basics were missing or partial.**
   - `MAX_REPEATS = 3`. The report had `pass_all` (pass^k) but no pass@k.
   - There was no lite set and no fingerprint.
   - Faults were `fail` only. This was partial.
5. **Ibrah could only be written by hand.** `tasks/ibrah.jsonl` was gitignored and hand-written, and no route or UI fed it. Confirmed missing.

## What I built

### Item 1: no receipts for evaluations

- `backend/memory/stateless.py:106` adds `evaluating()`, and `:112` adds `evaluation()`. It binds a separate `_evaluation` ContextVar and then `bind()`.
- `backend/security/sakk.py:463` adds `_evaluating()`. `record_tool` (`:476`) and `record` (`:487`) write nothing inside an evaluation.
- `runner.run_suite` and `muqabala.compare` now bind `stateless.evaluation()`.
- **Why the check is `evaluating()` and not `active()`:**
  - `stateless.active()` is also true for a person's own `stateless: true` chat. That chat still acts for them, through real tools in their sandbox or connectors, so its receipts must be kept.
  - Only an evaluation (the AGI test, or a debug comparison) acts for no one.
  - A test covers both sides.

### Item 2: games and the stateless binding

- `backend/imtihan/games/play.py:160` sets `remembers = not stateless.active()`. Without it, a game starts from empty memory, keeps nothing, and writes no Sijill note.
- The helper `_played` is at `:177`.

### Item 3: a span for every loop tool call

- `backend/tadbir/trace.py:106` adds `tool_started`, and `:124` adds `tool_finished`. Behaviour:
  - A span is recorded only while a trace is bound. With no trace, nothing is recorded.
  - Params and result go through `events.bounded`/`summarize` and Satr. The result is capped at `RESULT_CHARS = 4000`, and `MAX_SPANS` still applies.
  - A call is counted once even under Tadbir's own `execute_tool` span. The new `_open` ContextVar records which span is open.
- `backend/agents/base.py:3336` and `:3373` wire it into `_execute_tool_safe`.
- Muqabala's `tool_calls` now counts the loop's calls. The test asserts `tool_calls == 1`.

### Item 4: benchmark basics

**Repeats and pass@k** (`backend/imtihan/report.py`):
- Runs take up to 5 repeats (`runner.MAX_REPEATS = 5`, `runner.py:30`). The limit is the same in the API (`le=5`), the CLI help and the UI select (1–5).
- `pass_at_k(n, c, k)` at `:104` is the unbiased estimator 1 − C(n−c,k)/C(n,k):
  - None when k < 1 or n < k;
  - 1.0 when n − c < k, which includes c = n;
  - 0 when c = 0.
- `_pass_at` (`:116`) and `_attempts` (`:132`) skip errored attempts. Per-block and index results carry `pass_at_k` (keys "1".."k") next to `pass_all` (pass^k).
- The Markdown report shows a pass@1..k / pass^k line when there was more than one attempt. The UI shows it via `passAtRow` (`frontend/src/utils/imtihan.ts:330`) in `ReportSummary`.

**Lite set** (`backend/imtihan/lite.py`, `lite.json`):
- `select` (`:49`) picks 30 tasks from the repository's own tasks only. `ibrah.jsonl` and `locked_eval` are excluded.
- Selection is stratified by block: one task per block, then largest remainder. Draws use the seed `random.Random("mizan-lite-v1:<block>")`.
- Each task is pinned by `sha256(sakk.canonical(task))` (RFC 8785), as `locked_eval` pins its set.
- `check` (`:84`) raises `LiteChanged` naming the task. The API returns it as a 409 (`except RuntimeError`).
- To refreeze, run `python -m imtihan --freeze-lite [--reselect]` (`freeze`, `:105`).
- UI: a "Lite set only (N tasks)" checkbox. `GET /api/imtihan/tasks` now returns `lite` (the frozen ids) so the cost estimate counts them.

**Harness fingerprint** (`runner.fingerprint`, `runner.py:113`):
- Contents:
  - orchestration and Claude effort, as the agent runs with them;
  - every `agents/harness.py` toggle;
  - the git commit;
  - the SHA-256 of each task file;
  - a hash of the [id, digest] list of the tasks that ran;
  - whether it was a lite run.
- A digest is taken over all of it.
- The full dict is stored on the run. The digest appears in `report["fingerprint"]`, in the run summary and history, in the Markdown report, and in the UI (first 12 characters, plus a "lite" marker).

**Fault kinds** (`trace.py:153–209`):
- `FAULT_KINDS` = fail, slow, partial, corrupt.
  - `slow` is an async sleep capped at `MAX_SLOW_SECONDS = 5`.
  - `partial` keeps the first half of the result's longest string, working on a copy.
  - `corrupt` replaces every second character of that string with U+FFFD, also on a copy.
- Each fault fires deterministically and is used up after `times` calls. An unknown kind raises `ValueError`.
- Wired at `base.py:3366–3368`, before Satr.
- Three new tasks in `agentic/tasks.jsonl:9–11` use them: `agent-recover-slow`, `agent-recover-partial`, `agent-recover-corrupt`. The suite now has 192 tasks and 16 agentic tasks, and the counts are updated in the tests and docs.

### Item 5: Ibrah from use

`backend/imtihan/ibrah.py` holds the logic.
- `build` (`:114`) checks and assembles the task:
  - **Kinds:** complaint, sidq or check.
  - **Satr:** `cover_text` runs on the request and the expectation. A rule word that holds a secret is refused.
  - **Amanah, expectation:** `beyond_instructions` runs on the expectation and the rule words. An override, exfiltration link or hidden text is refused.
  - **Amanah, request:** `scan_message` runs on the request. The request is stored as data, and its finding kinds go in `amanah`. A "should say" word that matches the injection's `payload` is refused; the same word is allowed under "should not say".
  - **Scripture guard** (`holds_scripture`, `:65`): refuses `ruh_reader.scripture`, or a run of four or more Arabic-script words that is vowelled or read as Arabic by `fahm.detect_language`. Urdu passes. The message is "give its reference instead".
  - **Reference tasks** become `kind: quote` (quran|hadith, parsed), scored against MIZAN's source.
  - **Faculty** is checked against `faculties.json` and defaults to "learning".
  - **Id** is `ibrah-<12 hex>` of `request_digest` (`:60`): the SHA-256 of the request after normalising spacing and case.
- `add` (`:218`) appends under a lock. A duplicate raises `Duplicate`, which the route turns into 409. An `OSError` becomes 503.

The route `POST /api/imtihan/ibrah` is at `backend/api/main.py:8406`; its model `IbrahTaskRequest` is at `:8390`.
- `_require_admin` (403), then `authorize_session` (404 for a chat that is not the admin's).
- It finds the assistant message by stored `id` or by `metadata.message_id`.
  - It returns 404 when there is no such message.
  - It returns 422 when the message is not an answer or has no request before it.
- `kind: sidq` requires a Truth Gate report on that answer (`usage.sidq` with corrected, removed or flagged items). Otherwise it returns 422.
- On success it writes the audit event `ibrah_task_added`.
- `docs/api-reference.md` and `docs/openapi.json` were regenerated (382 routes).

UI:
- An admin-only "Add to regression suite" `IconAction` on answers that have a `messageId` (`frontend/src/components/ChatMessage.tsx:863`).
- `RegressionDialog.tsx` and the pure `regression.ts` in `frontend/src/features/chat/`. It reuses the ui Dialog, RadioGroup, Textarea, Input and Label components and uses theme tokens only. The colour ratchet is unchanged at 1530.
- `ChatThread.tsx` holds the dialog state and derives the request from the previous user message.

**Docs:** `docs/imtihan.md` (the "Ibrah from use" section, the API row, the Ibrah table row, the lite set and fingerprint section, faults, pass@k), `docs/sakk.md`, `docs/debug-mode.md`, `CLAUDE.md`, `README.md` (192) and CHANGELOG (Added/Fixed under Unreleased).

## Tests (each failed before the change; evidence in `scratchpad/m2a-fail/`)

| Item | Tests | Failure before the change |
|---|---|---|
| 1 | `tests/test_imtihan_isolation.py`: stateless chat keeps receipts; debug comparison writes none; AGI test writes none | `item1.txt`: 2 failed on receipts |
| 2 | `tests/test_games.py::test_an_evaluation_neither_reads_nor_keeps_won_levels` | `item2.txt` |
| 3 | `test_imtihan_isolation.py`: a bound trace sees a loop call once (also under Tadbir's span); covered and bounded; an unbound run records nothing | `item3.txt`: 4 failed without the base.py hook |
| 4 | `tests/test_imtihan_bench.py`, 21 tests: pass@k edge cases (n<k, c=0, c=n), five repeats, fingerprint and history, frozen set matches, candidates exclude local and downloaded tasks, a changed task stops a lite run until refrozen, API 409 naming the task plus the `lite` ids on the tasks route, CLI freeze, degraded and slow faults through the safe gate | `item4.txt`: 20 failed, 1 passed with the code stashed; `item4-import.txt`; `item4-frontend.txt`: missing `passAtRow` export, route test failing with main.py stashed |
| 4 (UI) | `frontend/src/utils/imtihan.test.ts`: 4 `passAtRow` checks | in `item4-frontend.txt` |
| 5 | `tests/test_imtihan_ibrah.py`, 18 tests: unit, duplicate, Satr, Amanah, scripture (vowelled Quran, unvowelled Quran, hadith), Urdu and reference kept, refusals with reasons, route (admin adds once then 409; 403/404 for a member or another chat; sidq 422; scripture 422; 503 on an unwritable folder) | `item5.txt`: collection error without the module, then 4 route tests failing without the route |
| 5 (UI) | `frontend/src/features/chat/regression.spec.ts`: 4 tests | `item5.txt`: failed before `regression.ts` existed |

## Gates (final state, after commit 9ae1c7b's content)

- **ruff:** `ruff check backend/ tests/` passes ("All checks passed!"), and `ruff format --check` on the touched files reports them already formatted.
- **mypy:** run on the touched files (`imtihan/{ibrah,runner,report,lite,__main__}.py`, `tadbir/trace.py`, `agents/base.py`, `api/main.py`) and compared with a base checkout at 25336bd, ignoring line numbers. There are 0 new errors.
  - One new error appeared in `lite.frozen` (Any return) and is fixed.
  - The remaining errors were already present on main, for example in the runner's agentic module.
- **Targeted pytest:** set in `scratchpad/m2a-set5.txt`, 31 files.
  - Normal run: 807 passed, 2 skipped (`m2a-run5.txt`).
  - With `MIZAN_DATA_DIR=/proc/mizan-nope`: 806 passed, 1 failed (`m2a-run5-nope.txt`). The failure is `test_sakk::test_a_new_checkpoint_is_signed_when_a_chain_moves`, which also fails on main 25336bd (it needs to seal `connectors.key`). It is not caused by these changes.
- `tests/test_api_reference.py` and `tests/test_dynamic_tool_catalog.py` pass (52 passed).
- **Frontend:**
  - `npm run typecheck`: exit 0.
  - `npm run lint`: exit 0. Warnings stay at 154, under the cap of 162, and none are in new files. The two `set-state-in-effect` warnings in ImtihanPanel were already there. The raw palette count stays at 1530 of 1530 allowed.
  - `npm test`: 24 files, 153 tests passed.
  - `npm run test:utils`: all pass.
  - The node_modules symlink is excluded by `.git/info/exclude` and was not committed.
- **Secrets:** `git log -p origin/main..HEAD | generic_rule.py` prints `hits: 0` before and after each commit. The grep for `sk-ant|AKIA|gh[pousr]_|xox|-----BEGIN` finds nothing. Test credentials are built at run time. No model ids appear outside the trailers.

## Open items

1. **Debug compare in `auto` mode.** A debug comparison on a person's real project now leaves no receipt for its tool calls, because it is an evaluation. If comparisons ever run mutating tools on real data, decide whether those should keep a receipt.
2. **Fingerprint commit in production.** The production Docker image has no git, so `fingerprint.commit` is null there. A build arg or a baked `VERSION`/commit file would fix it.
3. **Fingerprint not published.** The scorecard's `REPORT_KEYS` does not list `fingerprint`, so published runs do not carry it. Add it if the public page should show it.
4. **Games never remember in the AGI test.** This is by design under the stateless binding. Won-level memory is no longer measured by the test.
5. **Ibrah file lost on redeploy.** `ibrah.jsonl` lives under the code folder (`/app/backend/imtihan/tasks` in production), so a redeploy that replaces `/app` loses it. Consider `$MIZAN_DATA_DIR/imtihan/ibrah.jsonl`; the brief named the tasks path.
6. **Ibrah keeps no history.** A task stores only the request, not the turns before it, so a failure that depends on context is not reproduced. This was the smallest safe option.
7. **Mahw does not reach Ibrah.** Deleting a chat does not remove an Ibrah task made from it. Each task records `from: {chat, message}`, so Mahw could remove it later. This is documented in `docs/imtihan.md`.
8. **Kinds `complaint` and `check` are not verified.** They are taken from the admin; only `sidq` is checked against the answer's metadata.
9. **Unvowelled Quran without Iqtibas.** The scripture guard catches it through Arabic-language detection of 4+ word runs. An English translation of an ayah is not detected.
10. **Pre-existing failure.** `test_sakk` checkpoint test fails under `/proc/mizan-nope`, on main as well.
11. **Stale route count.** CLAUDE.md says "327 routes", but `docs/api-reference.md` now lists 382. The number was already wrong on main (381) and I left it as it was.

## Facts worth remembering (memory is read-only, so these are for the main session)

- **`scripts/api_reference.py` takes no `--help`.** Any run regenerates `docs/api-reference.md` and `docs/openapi.json` at once. Source: running it in this worktree.
- **The Write tool turns `\uXXXX` escapes into literal characters.** In a raw string in Python source this can plant invisible characters such as U+FEFF. Build such regexes from escapes written by a script, then check the file for Cf/Co/Cn characters. Source: `ibrah.py` in this task.
- **`stateless.active()` cannot tell a person's stateless chat from an evaluation.** Use `stateless.evaluating()` (new) for "acts for no one". Source: this change.
- **Base versus head mypy.** A detached worktree of the base commit (`git worktree add --detach <dir> <sha>`) gives a clean per-file comparison, with line numbers stripped. Source: this task.
- **Nothing in memory was used or found relevant to this task.**

## Follow-up from the lead: Ibrah vs Mahw and the data folder (commit e3684fc)

Both fixes are in one commit on `ccr-7b6d230e-z77qst-imtihan`, which is now 4 commits ahead of origin/main. Not pushed.

### 1. Mahw erases Ibrah tasks made from an erased chat
- `imtihan/ibrah.py`:
  - new `forget_chat(session_id)` removes every task whose `from.chat` names the chat, from both Ibrah files.
  - Files are rewritten atomically (temp file, then `os.replace`) under the module lock.
  - A file that cannot be rewritten is logged and keeps its tasks, which the trace check then reports.
- `memory/mahw.py`:
  - `_erase_chat_rows` calls `ibrah.forget_chat` and counts the result as `removed["regression tasks"]`.
  - `_finish_chat` also probes the 20-character pieces against every Ibrah task's string values, using a new `_probe_held` with the same "kept text explains itself" rule as `_probe`.
  - Leftovers appear in `traces_by_store["regression tasks"]`.
  - The module docstring now lists the store.
- New tests in `tests/test_mahw.py`:
  - `test_regression_tasks_made_from_the_chat_go_too`: the task is gone, the receipt counts 1, there are 0 traces, and the other chat's task is kept.
  - `test_a_regression_task_holding_the_chats_words_is_reported`: a task with no `from` is not removed, and the check reports it as a trace.

### 2. New Ibrah tasks are written to the data folder
- `ibrah.path()` is now `$MIZAN_DATA_DIR/imtihan/ibrah.jsonl`, with the same default as `runs.db`.
- `ibrah.local_path()` is the hand-written, gitignored `tasks/ibrah.jsonl`.
- `ibrah.tasks()` reads the local file first, then the data-folder file, and deduplicates by the SHA-256 of the canonical JSON (`sakk.canonical`).
- Reading fails soft:
  - a file that is missing or unreadable is skipped (logged);
  - a line that is not JSON, not a dict, or has no `id` is skipped.
- `add()` refuses a duplicate request found in either file.
- `runner`:
  - `_task_files()` now always leaves out `LOCAL_FILES`;
  - `_gather(local=True)` adds `ibrah.tasks()`;
  - `_file_digests()` hashes both Ibrah files (`tasks/ibrah.jsonl`, `data/imtihan/ibrah.jsonl`) and skips any it cannot read.
- The lite set still leaves out both files. The bench test now also covers a data-folder task.
- Route: an `OSError` returns 503 with "The regression suite could not be written: MIZAN's data folder (MIZAN_DATA_DIR) is not writable on this server. Nothing was kept." The test points `MIZAN_DATA_DIR` at a file to check this.
- Docs updated:
  - `docs/imtihan.md`: table row, lite set, fingerprint, the Ibrah section, the "Once" bullet, a new "Erased with its chat" bullet; "Not yet" trimmed to the request-only limit;
  - `docs/mahw.md`: store table row and the check list;
  - the `CLAUDE.md` Imtihan line;
  - the unreleased CHANGELOG entry;
  - route docstring, with `docs/api-reference.md` and `openapi.json` regenerated (one line each).

### Gates
- **Tests first:** before the fix, 8 tests failed (`scratchpad/m2a-fail/fix-before.txt`).
- **ruff:** `ruff check backend/ tests/` reports all checks passed, and ruff format is clean on the touched files.
- **mypy:** ran on ibrah, runner, lite, mahw and main, against HEAD 9ae1c7b in a temporary worktree (line numbers stripped). Both have 77 errors; `comm -13` shows nothing new.
- **Targeted pytest** (`scratchpad/m2a-set6.txt`: set5 plus test_mahw and test_api_reference):
  - normally: 812 passed, 2 skipped (`m2a-fix-normal.txt`);
  - with `MIZAN_DATA_DIR=/proc/mizan-nope`: 811 passed, 2 skipped, 1 failed. The failure is the pre-existing `test_sakk::test_a_new_checkpoint_is_signed_when_a_chain_moves`, identical on main (`m2a-fix-nope.txt`).
  - After the docstring reflow, the touched files passed 58/58 both ways (`m2a-fix-after.txt`).
- **Secrets:** `git log -p origin/main..HEAD | generic_rule.py` prints `hits: 0`, and a grep for sk-ant, AKIA, gh?_, xox and -----BEGIN finds 0.
