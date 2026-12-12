# M3 report: sub-agent pool, structured sub-agent return, background coding jobs

Worktree `/home/user/wt/mizan-subagents`, branch `ccr-7b6d230e-z77qst-subagents`, based on
origin/main `7b5e931`. Nothing pushed, no PR opened.

## Commits

| Commit | What |
|---|---|
| `7c43c39` | feat(agents): one sub-agent pool per run and a structured sub-agent return |
| `6ffc1fd` | feat(jobs): run a queued task or a scheduled job on a project, or a fresh copy of it |
| `ee24913` | feat(frontend): pick a project and a fresh copy for a scheduled job or a queued task |

Each ends with the two required trailer lines. `forge precommit` passed before each commit
(the first attempt at `6ffc1fd` was refused: a test line `auth=auth,` matched the secret
scan's "assigned" rule; the field was unused and removed, and test credentials are now built at
run time with `secrets`).

## What was built

1. `MIZAN_SUBAGENTS_MAX` (Chat limits, int, default 3, 1-8), read when a run starts
   (`agents/subagents.py: max_parallel/pool/slots`). One semaphore per run copy
   (`self._subtask_slots`) is shared by `subtask` and `delegate_task`; research's angles use a
   semaphore of the same size (`agents/research.py`). `SUBTASK_PARALLEL` was removed (nothing
   outside used it).
2. `subtask` returns `{status, profile, summary, findings, files, report}`. `SUBTASK_PREFIX`
   asks for a fenced JSON block `{"summary", "findings"}`; the last block is validated with
   jsonschema (summary 1-1000 characters, at most 20 findings of at most 500); otherwise the
   summary is the first 600 characters of the text with blocks removed and findings `[]`.
   `files` come from a ContextVar collector set around the child run and filled in
   `_execute_tool_safe`'s finally block from the tool calls that really ran (failed calls add
   nothing), at most 50, deduplicated, in order (D-0016). `report` is capped at 8000.
3. `delegate_task`: the same shape plus `result` (at most 8000), with `delegated_to` and
   `success`; it takes a slot from the shared pool; `_DELEGATE_DEPTH` refuses delegation from a
   delegated agent ("A delegated agent cannot delegate again; do this part yourself") and a
   subtask child can neither delegate nor start sub-agents (D-0017), so mixing the two tools
   cannot exceed the cap. The self-delegation check is kept.
4. Background coding jobs (`workspace/jobs.py`):
   - `POST /api/queue/tasks` and `POST /api/automation/jobs` take `workspace_id` (pattern
     `^[0-9a-f]{32}$`) and `fresh_copy`. At save, `jobs.check_saved`: 422 for a copy without a
     project, `authorize_owned_workspace` (another person's id is 404, even for an admin),
     `check_quota` (413) for a copy. Metadata keys `workspace_id`/`fresh_copy` are dropped and
     the payload's fields come from the checked request only.
   - At run, `jobs.bound` re-authorizes the project as the owner; a project gone or not theirs
     raises `ProjectUnavailable` ("The job's project is no longer available (deleted, or not
     yours): not run") before anything is touched. The queue task then fails with that reason
     (never retried: agents' tasks are not retry-safe); Qadr logs it as the run's error and
     moves the job on.
   - Bound like a chat turn: `bind_workspace`, busy mark, `iqtisad.project_cap(run_usd)`, a
     checkpoint "Before a background job (<origin>)" of kind `turn`. The result gets `project`:
     `{id, name, fresh_copy}` (+ `copied_from`).
   - Without a copy: `context.claimed` checks and marks the project busy under one lock; a busy
     project refuses ("A chat or job is working in this project; run the job when it
     finishes") (D-0020).
   - With a copy: `WorkspaceStore.copy_project` makes a new project of the same owner named
     "<source> (job YYYY-MM-DD HH:MM UTC)" (source name cut to fit 100), copies the current
     files (never `.git`; `.env` inside the project copied as a file and still protected), keeps
     `protected_paths`, `rules`, `goal`, `defaults`, `run_usd` (not the GitHub link, not
     `reserved`), links the source's checkpoint objects (`os.link`, copy as fallback) for its
     first checkpoint "Copied from <source>", counts against `MIZAN_WORKSPACE_MAX_PROJECTS`
     (checked under the store lock), and removes itself if anything fails (D-0018, D-0019).
   - Qadr: `ScheduledJob.workspace_id/fresh_copy`, `add_job(..., workspace_id, fresh_copy)`,
     `run_due` passes them as keyword arguments only for a job on a project. The store adds the
     two columns; an older `automation.db` gains them when opened (`PRAGMA table_info` + written
     out `ALTER TABLE` statements).
   - `MIZAN_QUEUE_CONCURRENCY` (Model group, int, default 3, 1-8, `apply="restart"`),
     `task_queue.worker.concurrency()` replaces `max_concurrent=3` at startup.
   - Frontend: `features/code/JobProject.tsx` (project select from `useProjects`, reserved ones
     hidden; ui `Label` and `Switch` "Run on a fresh copy", shown once a project is chosen; loading,
     empty with a link to /code, and error states), used by the Schedules form and a new
     `components/QueueTaskForm.tsx` on the Queue page (the Tasks page uses the WebSocket, not the
     queue, so the queue form went on the Queue page). Job cards say which project they run on.
     Theme tokens only; raw palette count unchanged (1530 of 1530).
5. Docs: agentic-coding.md, research.md, admin-settings.md, task-queue.md, automation.md (new
   "On a coding project" section), coding-workspaces.md, CHANGELOG `[Unreleased]`, CLAUDE.md
   (research, agentic coding, task_queue and automation lines), API reference regenerated
   (`docs/api-reference.md`, `docs/openapi.json`, 386 routes).

## backend/agents/base.py line ranges changed (vs 7b5e931, new numbering)

- 37 (import of `subagents`)
- 466-468 (`_DELEGATE_DEPTH`), 473 (removed `SUBTASK_PARALLEL`), 477-485 (`SUBTASK_PREFIX` with
  the report format, `DELEGATE_PREFIX`)
- 969-972 and 989-995 (subtask and delegate_task schema descriptions)
- 3436-3437 (`_execute_tool_safe` finally: `subagents.note(...)`)
- 4527-4528 (class attribute comment), 4668-4670 (`_execute_impl`: `self._subtask_slots = subagents.pool()`)
- 6687-6825: inside `_tool_subtask` (starts 6687) and `_tool_delegate_task` (starts 6757);
  both functions stayed where they were. `_execute_tool_checked` (3460) was not touched.

## Gates

| Gate | Command | Result |
|---|---|---|
| Lint | `ruff check backend/ tests/ && ruff format --check backend/ tests/` | All checks passed; 576 files already formatted |
| Types | `PYTHONPATH=backend:. mypy backend/` | Success: no issues found in 338 source files |
| Tests | `python -m pytest -q -n 2 tests/test_background_jobs.py tests/test_subagents.py tests/test_harness_phase4.py tests/test_research.py tests/test_rerun.py tests/test_standup.py tests/test_task_queue.py tests/test_task_queue_reliability.py tests/test_automation_security.py tests/test_coding_workspace*.py tests/test_runtime_agent_settings.py tests/test_api_reference.py tests/test_dynamic_tool_catalog.py` | 302 passed, 10 skipped in 31.85s |
| Tests, unwritable data dir | the same with `MIZAN_DATA_DIR=/proc/mizan-nope` | 302 passed, 10 skipped in 30.31s |
| Failing first | `tests/test_background_jobs.py` against the previous commit's backend | collection error (`cannot import name 'concurrency'`), i.e. fails before the change |
| Frontend | `npm run typecheck && npm run lint && npm test && npm run build && npm run size` | exit 0: tsc clean; oxlint 155 warnings (cap 162, none in the new or changed lines); raw palette 1530 (allowed 1530); Vitest 25 files, 159 tests passed (incl. `JobProject.spec.tsx`, 4); build ok; size: 157.55/190, 60.31/70, 34.72/35, 8.93/12, 33.48/40 kB |
| ForgeKit precommit | `forge precommit` before each commit | "staged changes pass" |
| ForgeKit verify | `FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify` (after the last commit) | **PASS**: "tests: ✓ pass (pytest -q, npm test (frontend), npm test (vscode-extension))", 3/3 packages covered (1 excluded), provenance run 5f861cc3-605f-4899-ad88-32421283ca9a; exit 0. It reports "changed files: 0" because it ran on the clean committed tree |

Full outputs: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/pytest-normal.txt`,
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/pytest-nope.txt`,
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/frontend-gates.txt`,
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/forge-verify.txt`.

## ForgeKit loop

- `forge substrate` run at the start; impact read.
- `forge decide`: D-0016 (files from a ContextVar collector), D-0017 (no sub-agent starts
  another), D-0018 (copy naming and quota), D-0019 (what a copy keeps, linked objects), D-0020
  (a job claims a project atomically; chats keep `running_in`).
- `forge docs sync`: every doc it listed as STALE was checked. The hits are links to doc file
  names that did not change (README.md, SECURITY.md, CONTRIBUTING.md, docs/api-reference.md,
  docs/documents.md, intent/2026-11-30-coding-agent-workspace/{plan,tasks}.md) and the word
  `runs` in a JSON key list in docs/oversight.md; none describes behaviour this change altered,
  so none was edited. Stale text found by hand and fixed: agentic-coding.md said schedules and
  triggers act as "the first administrator"; they act as their owner.
- `forge handoff "M3 done" --next "review + PR"`: "state written: /home/user/wt/mizan-subagents/.forge/state.md (27 lines)". That file is untracked and was left uncommitted: no branch has ever committed `.forge/state.md`.

## What could not be done / left as it was

- `PATCH /api/automation/jobs/{id}` cannot change a job's project or `fresh_copy` (not asked);
  remove and re-create the job.
- Webhook triggers do not take a project (not asked).
- `fresh_copy` copies are never removed by MIZAN; a daily job fills the owner's quota in
  `MIZAN_WORKSPACE_MAX_PROJECTS` runs, after which runs fail with the quota reason. Documented;
  an automatic clean-up would be a separate decision.

## Open questions and findings for review

1. `delegate_task` results are not in Amanah's `_UNTRUSTED` set (subtask's are treated like
   other model output too). Should a delegated agent's text be fenced as outside data?
2. `POST /api/queue/tasks` does not check that `agent_id` is visible to the sender, and
   `metadata` can still override `task` and `agent_id` (pre-existing; only `kind`, `owner`,
   `document`, and now `workspace_id`/`fresh_copy` are dropped). Admin-only route, so low risk.
3. A chat may still start in a project while a job works there (chats use the non-refusing
   `running_in`); only jobs refuse a busy project. Should a chat warn or wait?
4. The copy keeps `run_usd`. I kept it so a job is never less limited than its source; say if
   the copy should start without a cap.
5. "Run on a fresh copy" is the ui `Switch` (there is no Checkbox in `components/ui/`).

## Memory candidates (learned in this session)

- ForgeKit's secret scan (`forge precommit`) refuses any added line shaped `auth=<name>` or
  `<secret word>=<value>`, even a Python keyword argument in a test; build test credentials at
  run time and avoid such keyword names (learned from the refused commit, `src/commit_gate.js` +
  `src/secrets.js` in the global ForgeKit install).
- This worktree has no `.venv`; the system `python` (3.13) has the backend's dependencies, so
  D-0015's ".venv on PATH" is not needed here (seen when running the gates).
