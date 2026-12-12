## What and why

This closes the small leftovers the Calendar, Inbox and background-jobs reviews documented, test first.

**Reminders keep less** (`backend/automation/muraqabah.py`, `docs/muraqabah.md`)
- `muraqabah.db` is now written with SQLite's `secure_delete`, as the calendar and Inbox stores are. A removed watcher's title (a to-do's title, an email's subject) and a removed notice's text are overwritten, not left in free pages.
- A `once` reminder is removed as it fires, in the same transaction that writes its notice. Before, it kept its title for good and took one of the person's 30 watcher places.
  - The notice now carries the reminder's own priority (new `notices.priority` column), so a notice held during salah is still delivered as `always`.
  - Spent rows an earlier version kept are removed when the store opens.
- Each posted chat message names its watcher (`watcher_id` in the message metadata).

**Taking a reminder back**
- `Store.cancel` (to-do done, reminder off, due date gone) drops what still waits, and keeps what was already delivered. Before, a notice held during salah was still sent after the to-do was done.
- `Store.erase` (to-do deleted, Inbox account removed) first calls the server's hook (`muraqabah.set_retract` → `Dhikr.forget_notice_messages`). The hook reads only that owner's own Muraqabah chat, matches the watcher id or the notice ids, and drops the chat's running summary. Only then does `erase` remove the watcher and its notices. If the hook fails, nothing is removed and the delete can be retried.
- A to-do keeps one reminder id for life (D-0079). A fired or cancelled reminder is made again under it (`Store.add(watcher_id=)`), so deleting the to-do later finds every message its reminders posted.
- `remove_todo` now erases the reminder before the row. If that fails, the to-do stays and the route answers 503.
- Copies already sent to Telegram, WhatsApp or a phone cannot be called back. The docs say so.

**Delete a job's old copies** (`docs/automation.md`, Deleting a job's old copies)
- A scheduled job's fresh copy now names the job that made it. The job id goes from Qadr through `_scheduled_run`, `_run_unattended` and `jobs.bound(job_id=)` to `copy_project(job=)`. A copy of a copy names none.
- `GET /api/automation/jobs/{id}/copies` lists the job's copies, newest first, and names the one kept.
- `DELETE /api/automation/jobs/{id}/copies` deletes all but the newest, each the way the Code page deletes a project. That delete path is now one helper, `api.coding_workspace.remove_project`, which stops the sandbox session first. A copy a run is working in is skipped (`busy`). The answer is `{deleted, kept, busy, failed}`, and running it twice deletes nothing more.
- Both routes are for the job's owner only. Anyone else gets 403, administrators included, because copies are projects in the owner's own space.
- Copies made before this change carry no job name. They count only under D-0080: this job is the owner's only fresh-copy job on that project, the copy was made from it, and its name still ends `(job YYYY-MM-DD HH:MM UTC)`.
- On the Schedules tab, a fresh-copy job of yours gets **Delete old copies**. It opens a dialog (shadcn `Dialog`) that lists what goes and what is kept, with a plain empty state, a destructive confirm, and a toast with the counts.

**One changed test, and why.** `test_a_one_time_reminder_fires_once_and_waits_out_salah` asserted that the spent watcher row stays after it fires. It now asserts that the row is gone and that the held notice is still delivered once, as `always`, after salah. Removing that row is the point of the change. Two Inbox tests now look at the notices, not the watcher row, for the same reason.

Docs updated: `docs/muraqabah.md`, `docs/calendar.md`, `docs/inbox.md`, `docs/automation.md`, `docs/task-queue.md`, CHANGELOG (Added, Fixed, Security), CLAUDE.md, and the API reference, regenerated (439 routes). Decisions D-0079 and D-0080 are in `.forge/decisions.md`.

## How it was checked

- **Tests first.** All 18 new or changed backend tests failed on `origin/main` and pass now.
- **Backend:**
  - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`: clean.
  - `PYTHONPATH=backend:. mypy backend/`: no issues in 372 files.
- **Targeted pytest:** watcher, calendar, Inbox, background jobs, projects, API reference, Bab mail, tool catalog, memory/learning and Mahw suites, 414 passed and 10 skipped. They also pass with `MIZAN_DATA_DIR=/proc/mizan-nope`. With the review fix, the watcher, calendar and Inbox suites pass 98 of 98.
- **Frontend:**
  - `npm run typecheck`, `npm run lint` (colour ratchet 1526 of 1526), `npx vitest run` (340, including the new `jobCopies.spec.ts`), `npm run build`, `npm run size` (every budget met).
  - The new Playwright spec `e2e/automation.spec.ts`, on desktop and phone with axe, plus the smoke and calendar specs: 25 of 25.
- **ForgeKit:** `forge precommit` passes on both commits. `forge verify --base origin/main` on the final tree says **PASS** (pytest, frontend and VS Code extension suites).
- **Secret scan:** the generic-rule scan over the diff finds 0.
- **Review:** an independent review of the ownership and erasure parts said **ALLOW**.
  - It found that an erase reaches only the owner's own Muraqabah chat, that an erase which fails can be retried, and that the copy routes are owner-only and never delete a busy copy.
  - Its one should-fix is fixed test-first in `45e276f`: a one-time reminder whose firing failed was deleted and left nothing. Now it leaves a notice with its own words.
  - One smaller note is also fixed: when saving a new to-do fails, a failed cleanup of its reminder no longer hides the save's own error.
  - Noted, not changed: an untagged copy made by a job since deleted (or no longer on fresh copies) counts for the one remaining fresh-copy job on that project, as D-0080 allows. And a notice a watcher writes in the same instant its erase runs can outlive the erase, as it could before this change.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). No new third-party code or data.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Written with Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
