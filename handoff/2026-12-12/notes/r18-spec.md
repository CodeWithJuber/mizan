## R18 (8 Dec): close the review leftovers (your choice: "Close review leftovers")

**Context.** R17 is done: #64 merged as `760c254` (you merged it at 13:56), main's CI is green on it, Codex found nothing, and no PR is open. You chose the small fixes the reviews left documented, in one PR, tests first. Code read today on `origin/main` `760c254`:

- **Watchers DB.** `muraqabah.Store._connect` (`backend/automation/muraqabah.py:422`) sets no PRAGMA. The calendar and Inbox stores already set `PRAGMA secure_delete = ON` (`taqwim/store.py:92`, `inbox/accounts.py:96`).
- **A fired `once` reminder stays forever.** `fired()` (`:543`) only clears `next_due`, so the row keeps its title, which is the to-do's title or the email's subject. It also keeps counting against `MAX_WATCHERS` = 30 (`add`, `:463`).
  - `deliver_waiting` (`:741`) reads the priority from the watcher row, so a removed watcher's notice would fall back to "judge".
- **A deleted to-do's reminder stays.**
  - `taqwim/service.py` `_unwatch` (`:517`) calls `remove`, which leaves the watcher's notices: a held one is still delivered after salah, even for a to-do that is done.
  - `update_todo` sets the to-do's `watcher_id` to None on cancel.
  - `remove_todo` deletes the row first and the reminder after.
  - The posted chat message (`_watcher_deliver`, `api/main.py:5774`, metadata `notice_id`) has no delete path at all: chat messages leave `agent_messages` only through Mahw's whole-chat erase.
  - Telegram and push copies cannot be recalled.
- **Fresh-copy jobs fill the project quota.** `jobs.bound` (`workspace/jobs.py:83`) makes "<source> (job <UTC>)" copies, and `copy_project` (`workspace/store.py:655`) records only `copied_from`, not the job. The only way to delete a copy is one at a time on the Code page (`DELETE /api/workspaces/{id}`, `api/coding_workspace.py:333`).

### Changes (branch `ccr-7b6d230e-z77qst-leftovers` from `760c254`, new worktree `/home/user/wt/mizan-leftovers` with its own `npm ci`; I build it myself, tests first)

**1. `secure_delete` on `muraqabah.db`.**
- `_connect` runs `PRAGMA secure_delete = ON`, as the two other stores do.
- Test: the PRAGMA reads 1, and after `erase` the database file no longer holds the watcher's distinctive title bytes.

**2. A fired `once` reminder frees its slot and its title.**
- **Notices carry their own priority.** `notices` gets a `priority` column (an `ALTER TABLE` migration, like `meta`). `notice()` records the watcher's priority, and `deliver_waiting` reads the notice's own priority first, then the watcher's.
- **The fired watcher is deleted.** `fired()` deletes a `once` watcher instead of updating it, in the same transaction that inserts its notice: `fire` hands the notice to `fired`. Recurring watchers are unchanged, and so is the failure path in `tick`.
- **Older spent rows.** At startup, `once` rows already spent (`last_fired` set, `next_due` NULL) are deleted after their notices take the watcher's priority.
- **The chat message names its watcher.** `deliver_waiting` adds `watcher_id` to the delivered message's metadata.
- **Tests:**
  - with 30 watchers, one of them spent, `add` succeeds;
  - a fired reminder's row is gone, while its held notice is still delivered as "always" after salah;
  - the older-row cleanup.
- **One changed test.** `test_a_one_time_reminder_fires_once_and_waits_out_salah` asserts that the spent row stays. It now asserts that the row is gone and the notice is delivered once. The PR says why.

**3. A deleted to-do's reminder goes, including its posted message.**
- **The retract hook.** `muraqabah.set_retract(fn)`: `Store.erase` first calls `fn(owner, watcher_id, notice_ids)`, then removes the notices and the watcher. Both steps are keyed by `watcher_id`, so a retry after a failure finishes the job. If `fn` raises, `erase` raises and nothing in the store changes.
- **Registered in `api/main.py`,** beside the deliver callback. It calls a new synchronous `Dhikr.forget_notice_messages(session_id, watcher_id, notice_ids)`. Here `session_id` is the owner's own `muraqabah_session` id, so only that person's Muraqabah chat is touched. It deletes the `agent_messages` rows whose metadata names that `watcher_id`, or one of those notice ids (which covers messages posted before this change), and drops that chat's saved running summary so it is rebuilt from what is left.
- **Cancelling a reminder.** New `Store.cancel(owner, watcher_id)` removes the watcher and its waiting notices (pending, held, digest) and keeps those already delivered. `_unwatch` uses it when a to-do is done, its reminder is turned off, or its due time passes.
- **A stable key per to-do.** A to-do keeps one `watcher_id` for life:
  - `update_todo` no longer clears it on cancel;
  - `_watch` re-adds a missing watcher under the same id (`Store.add(..., watcher_id=)`, used only when no row has it).
- **Deleting a to-do.** `remove_todo` erases the reminder first (watcher, notices and posted messages), then deletes the to-do. If the erase fails, the to-do stays and the delete can be tried again, as the Inbox's `_release` already works.
- **Inbox.** Removing an Inbox account calls the same `erase`, so its posted "Email: …" reminders go too.
- **Tests:**
  - deleting a to-do whose reminder fired removes the notice and the Muraqabah message (through the API);
  - marking a to-do done drops its held notice but keeps a message already posted, and deleting the to-do later removes that message;
  - moving the due date after the reminder fired keeps the same watcher id;
  - a failing erase leaves the to-do in place;
  - another chat's message carrying the same metadata is untouched;
  - removing an Inbox account removes its reminder message.

**4. "Delete this job's old copies".**
- **Copies name their job.** The job's id goes from Qadr's executor kwargs to `_scheduled_run`, `_automation_run`, `_run_unattended`, `jobs.bound(job_id=)` and `copy_project(..., job=)`, which records `metadata.job`. A copy of a copy does not inherit it.
- **Two new routes**, each for the job's owner only (another person, administrators included, gets 403):
  - `GET /api/automation/jobs/{id}/copies` lists that job's copies, newest first, and names the one kept.
  - `DELETE /api/automation/jobs/{id}/copies` (`require_editor`) deletes all but the newest. It skips any copy a run is working in and reports `{deleted, kept, busy, failed}`. Running it twice deletes nothing more.
- **Copies made before this change** carry no job name. They are counted only when this job is the owner's only fresh-copy job on that project and the name has the `(job YYYY-MM-DD HH:MM UTC)` shape.
- **Shared delete path.** Each copy is deleted by the Code page's own steps (busy check, stop the session, remove), moved into one helper that both routes use.
- **Job card.** When a job runs on fresh copies, its card gets **Delete old copies**. The button opens a dialog (shadcn `Dialog`) that lists what goes and what is kept, with a plain empty state ("Only the newest copy is left"). The confirm button is the destructive variant, and the result is a toast with the counts.
- **Tests:**
  - backend: a copy records its job; the owner check; the newest copy is kept; busy copies are skipped; the rule for older untagged copies; sessions are stopped; a second call deletes nothing;
  - a Vitest for the summary text;
  - the mock-server routes, plus a Playwright check of the dialog on desktop and phone with axe.

**Docs, in the same change:**
- `docs/muraqabah.md`: a reminder is removed when it fires, `secure_delete`, and erase removes the posted message (Telegram and push copies stay).
- `docs/calendar.md`, `docs/inbox.md`, `docs/automation.md`, `docs/task-queue.md`.
- CHANGELOG `[Unreleased]`, and the Muraqabah, Calendar and automation lines in CLAUDE.md.
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` (2 new routes), with the route count in CLAUDE.md.
- `forge decide` for the stable reminder key and the rule for older copies.

### Gates, then ship
1. **Backend:**
   - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`;
   - `PYTHONPATH=backend:. mypy backend/`;
   - pytest on `test_muraqabah`, `test_taqwim_*`, `test_inbox*`, `test_background_jobs`, `test_coding_workspace`, `test_api_reference`, `test_bab_mail` and `test_dynamic_tool_catalog`, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
2. **Frontend:** `npm run typecheck`, `lint` (colour ratchet), `test`, `build`, `size`, and the new e2e spec (`--trace off`).
3. **ForgeKit and the secret scan:**
   - `forge precommit` (in a throwaway worktree with the diff applied);
   - `forge verify --base origin/main`, which must say PASS;
   - the generic-rule secret scan over the range, which must find 0.
4. **Independent review** of the diff for the parts touching ownership and erasure:
   - the retract hook can reach only the owner's Muraqabah chat;
   - copies are deleted only for the job's owner, and a busy copy is never deleted;
   - nothing can be deleted twice in a harmful way.
   I fix what it confirms, test-first.
5. **Ship:** push, open a draft PR following the template, and subscribe. When CI is green, mark it ready, which starts Codex. Merge with `merge_method=merge`, pinned to the head SHA, once Codex is clean with no open threads. Then confirm main's CI on the merge commit.

If the same check fails twice for the same reason, I stop and report.

**Verification:**
- each new test failed before its fix;
- every gate above is green;
- `merged: true`, and main's CI is green on the merge commit (lint, typecheck, Test, frontend, images).

**Still yours (unchanged):**
- in the cloud environment, add `FORGE_LLM=1`, `FORGE_JEV_MEMORY=all` and the setup script, from a computer;
- deploy production and upgrade the runner;
- optionally, add `timeout-minutes` to CI's Test job;
- publish the next ForgeKit release.

The two M6a defaults in `docs/writing.md` still stand:
- a document saved from a chat survives erasing the chat;
- "Find sources" asks your `ilm` and Wikipedia, with no web search.

