## What and why

Three gaps around background jobs, left documented by the M3 review.

**1. A chat could start in a project a background job was working in, so both edited the same files at once.**
- A job without `fresh_copy` now holds its project alone. `claimed()` records the claim, and marks it in a `ContextVar` as held by the job's own run (`backend/workspace/context.py`).
- While a job holds the project, these are refused with 409 `{"code": "project_claimed", "message": "A background job is working in this project. Send your message when it finishes."}`, before anything is saved:
  - a message from the web chat or AG-UI (the web composer gets the text back);
  - a Slack or other Bab turn (the thread gets those words, and nothing runs);
  - a debug comparison with a `workspace_id`. It also counts itself in while it runs, so a job, delete or restore waits for it.
- If the job claims the project between that check and the stream, the stream ends at once with the same error, and nothing runs.
- **Not refused:**
  - the job's own run, Tadbir's hand-off inside it, and its sub-agents' tasks and threads, which carry the claim in their context;
  - two chats in one project, as before;
  - a job on a fresh copy, which never holds its source.

**2. A job's project could not be changed.**
- `PATCH /api/automation/jobs/{id}` takes `workspace_id` (where `null` takes the project off) and `fresh_copy`.
- Only the job's owner may change them. Anyone else gets 403, administrators included; they can still pause the job.
- The new choice goes through `jobs.check_saved`: 404 for a project that is not theirs, 422 for a copy of nothing, 413 at the quota. On a refusal the job is unchanged.
- The change survives a restart.
- Schedules has a **Change project** dialog (`features/automation/JobProjectDialog.tsx`). It reuses the job's project fields.

**3. The queue route let `metadata` replace the checked fields.**
- The payload is built from `metadata` first, so `task`, `agent_id`, `owner_id`, `workspace_id` and `fresh_copy` always win.
- A named `agent_id` is checked when the task is submitted: 404, and nothing is queued.

**Independent review:** ALLOW. Its two should-fix items are fixed in `32ad496`, test first:
- A claim ended outside the context it began in raised before freeing the project, which then stayed locked until a restart. It is now freed first.
- The debug comparison above.

**Left out, by design:**
- A rerun of a recorded run (`/api/runs/{id}/rerun`) is not refused. It serves the recorded tool results and changes no file.
- The Code page's own file edits while a job runs. Delete, restore and import already wait.

## How it was checked

- **New tests** (`tests/test_background_jobs.py`, `chatFailure.test.ts`, `JobProject.spec.tsx`, `e2e/automation.spec.ts`), each failing before its fix:
  - while a job holds a project, a web chat gets 409 and saves nothing, and a Slack turn answers and runs nothing;
  - the job's own nested binding, thread and task still work;
  - a fresh-copy job leaves its source free, and two chats still share a project;
  - a claim ended in another context frees the project;
  - a debug comparison waits, and counts itself in while it runs;
  - a chat a job overtakes before its stream ends with the reason;
  - changing a job's project: by its owner, checked, unchanged on failure, survives a reload, owner only;
  - the queue keeps the sent task and agent, and refuses an unknown agent;
  - the dialog: deleted project, refusal keeps it open, desktop and phone with axe.
- **Backend:**
  - `ruff check backend/ tests/ scripts/` passes, and `ruff format --check backend/ nlp/ tests/` (648 files) passes.
  - `PYTHONPATH=backend:. mypy backend/` finds no issues in 372 files.
  - The touched suites (background jobs, AG-UI, automation security, Bab Slack, chat SSE, coding workspace, task queue, Muqabala, rerun) pass. With `MIZAN_DATA_DIR=/proc/mizan-nope` they give 327 passed and 1 failed. That one, `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`, fails the same way on `main` (`21a05cc`), because `WorkspaceStore` creates its directory there. It is not caused by this change.
- **Frontend:** `npm run typecheck`, `lint` (colour ratchet), `npx vitest run`, `npm run test:utils`, `build` and `size` pass. `e2e/automation.spec.ts` passes 4/4 on desktop and phone (`--trace off`).
- **API reference** regenerated (`scripts/api_reference.py`): only the PATCH body changed.
- **ForgeKit:** `forge precommit` passes, and `forge verify --base origin/main` says PASS.
- **Secret scan:** the generic-rule scan over `origin/main..HEAD` finds 0.

## Checklist

- [x] The tests, lint and typecheck pass locally (above; the one data-dir failure is on `main` too).
- [x] A change in behaviour updates its document under `docs/`: `automation.md`, `task-queue.md`, `coding-workspaces.md`, `agentic-coding.md`, `debug-mode.md`, CHANGELOG, CLAUDE.md, the API reference. No architecture change.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] No new third-party code or data.
- [x] CLA: same author as earlier pull requests.
- [x] Written with Claude Code (AI), reviewed by an independent reviewer agent.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
