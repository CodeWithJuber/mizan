## What and why

This PR is M3 of the harness work: sub-agents that share one limit and report in a fixed shape, and background coding jobs that can work on one of your projects or on a fresh copy of it.

- **One sub-agent pool per run** (`backend/agents/subagents.py`, `docs/agentic-coding.md`).
  - `MIZAN_SUBAGENTS_MAX` (Chat limits, 1–8, default 3, read when a run starts) sizes one pool of slots per run. `subtask` and `delegate_task` both draw on it, so mixing them never runs more at once. Deep research's angles follow the same setting.
  - No sub-agent starts another (D-0022). A `subtask` child can neither delegate nor start sub-agents, and a delegated agent cannot delegate again.
- **A structured return.** Both tools return `summary`, `findings` and `files`.
  - `summary` and `findings` come from the report's last fenced JSON block, checked against a schema. Otherwise the summary is the report's first 600 characters and there are no findings.
  - A block over 16,000 characters, or nested deeper than the parser can follow, is not parsed; the report's own words stand.
  - `files` are the paths the child run's own tool calls read or changed, collected in `_execute_tool_safe`, never the paths its report names (D-0021).
  - `subtask` keeps `report`. `delegate_task` keeps `result`, now up to 8,000 characters, and still sends the task exactly as given (D-0026).
- **Sub-agent reports are outside text.** A delegated agent's report now joins Amanah's untrusted set, as a sub-agent's already did. It is scanned and fenced as data, and a real finding taints the run.
- **Background coding jobs** (`backend/workspace/jobs.py`, `docs/automation.md` "On a coding project", `docs/task-queue.md`). `POST /api/queue/tasks` and `POST /api/automation/jobs` take `workspace_id` and `fresh_copy`.
  - **Ownership.** The owner is checked when the job is saved and again when it runs. Another person's project answers 404, even for an admin. A project deleted since fails the run with a clear reason before anything is touched.
  - **The run.** It is bound like a chat turn: the project is bound for the tools and marked busy, its cap per run applies, and a checkpoint is taken first.
  - **Without a copy,** the job claims the project atomically, and a busy project refuses it (D-0025).
  - **A fresh copy** is a new project of the same owner, "<source> (job <UTC date-time>)":
    - no `.git`;
    - the source's protected paths, rules, goal, defaults and cap are kept, but not its GitHub link (D-0024);
    - checkpoint objects are linked, not copied;
    - it counts against `MIZAN_WORKSPACE_MAX_PROJECTS` when the job is saved and when it runs (D-0023);
    - a copy whose run never started is removed, and one a run worked on is kept for review (D-0027).
  - `MIZAN_QUEUE_CONCURRENCY` (1–8, default 3, read at startup) replaces the worker's fixed three tasks at once.
  - **Frontend:** the Schedules form and a new add-task form on the Queue page pick one of your projects and a fresh copy (`features/code/JobProject.tsx`, `components/QueueTaskForm.tsx`), with loading, empty and error states.

**Documented, not built:**
- Copies are never deleted automatically, so a daily fresh-copy job fills the quota and then fails with the reason.
- A chat may still start in a project a job holds; only the job side refuses.
- PATCH cannot change a job's project.
- The admin-only queue route's `metadata` and `agent_id` behave as they already did on `main`.

## How it was checked

- After merging `main` (with M2c, #54):
  - `ruff check` and `ruff format --check` are clean.
  - `PYTHONPATH=backend:. mypy backend/` finds no issues in 341 source files.
  - 19 targeted test files pass: 661 tests, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`. They are the sub-agents, background jobs, task queue and reliability, automation security, research, the harness suites, harness profiles, the A/B, the capability block, the API reference, the tool catalog, personal agents, runtime settings and Tadbir.
- Frontend: `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` and `npm run size` all pass.
  - Vitest: 197 tests.
  - Colour ratchet: unchanged (1530).
  - Entry bundle: 171.97 of 190 kB.
- `forge verify --base origin/main` after the fix below: **PASS**. It ran `pytest -q`, the frontend's `npm test` and the VS Code extension's `npm test`, covering 34 changed files and 3/3 packages (`packages/bayan` excluded). Its "not in codebase" advisory names only Python builtins, SQL words and the new setting's name, which appears only inside strings.
- **A fix to a check already on `main`** (`3a88f59`, test only). The first `forge verify` run failed one of 4,621 tests: `test_project_settings.py::test_each_change_is_a_receipt_naming_its_fields_not_their_values`. This PR touches neither that test nor the code it checks.
  - **Cause.** The test looked for `"2.5"` anywhere in the settings history, and Sakk writes a receipt's time with milliseconds, so a receipt written at `…:12.534` holds `2.5`. That happens in about one run in fifty.
  - **Reproduced** with Sakk's clock frozen at 05:22:12.534.
  - **The check is now at least as strict:**
    - the answer holds only `changes`;
    - each change holds only `fields` and `at`;
    - every `at` parses as an ISO time;
    - the values set are looked for in everything else.

    It passes under the frozen clock, the real clock and an unwritable data dir.
- `forge precommit` passed before every commit. The generic secret-rule scan over `origin/main..HEAD` found nothing.
- **Independent review:** it read the diff, the spec and the test results, and said **ALLOW**. Its four findings were none blocking.
  - Three are fixed test-first in `f526cc2`:
    - a hostile or oversized JSON block falls back and never raises;
    - a copy whose run never started is removed;
    - `delegate_task` sends the task unprefixed, and its report is outside text.
  - The fourth (a chat may start in a project a job holds) is documented above.
- **Merging `main`:** both branches had added D-0016…D-0020 to `.forge/decisions.md`. M2c's keep their numbers, and this branch's seven are renumbered D-0021…D-0027. Nothing referred to the old numbers. CHANGELOG keeps both sides, and the regenerated API reference (393 routes) matches the merge.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`agentic-coding.md`, `automation.md`, `task-queue.md`, `research.md`, `admin-settings.md`, `coding-workspaces.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
