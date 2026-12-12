# Review: PR F "agents that work alone" (cc0f68b..3092fb3)

## VERDICT: BLOCK

Owner isolation on every job, watcher and Bab route holds. One person's schedules can delay every other person's schedules on the server, with no bound. Two smaller correctness defects in the spec's own areas (DST, Fahm brief parsing) should be fixed in the same pass.

## Findings (most severe first)

### F1 BLOCK: one signed-in person can starve every schedule on the server (no minimum interval, serial loop)
- `backend/automation/qadr.py` `run_due` (~l.322-360 at 3092fb3) awaits each due job one after another, server-wide. Each job is a full agent run.
- `create_job` (`backend/api/main.py` ~l.10532) accepts any cron that `valid_cron` accepts, including `* * * * *`. There is no minimum interval and no per-owner cap on concurrent runs. Before this change only administrators could reach this. `_ADMIN_PREFIXES` now holds only `/api/automation/webhooks` (l.693).
- Probe `fprobe/p_serial.py`: three jobs of "mallory" at 1 s each, then alice's job. Start times: `{'mallory-0': 0.0, 'mallory-1': 1.0, 'mallory-2': 2.01, 'alice-job': 3.01}`. With 20 jobs (the default limit) at every minute, each running a sandboxed program or a zero-model-call recipe up to its timeout, every other person's job starts tens of minutes late, every minute. Iqtisad's $1 a day does not bound runs that make no paid model call.
- Each run also writes two messages to the job's chat (`_scheduled_run`, main.py ~l.5785-5820). At every minute that is 2,880 rows a day per job and about 57,600 a day per person, with no bound.
- Fix: a minimum interval for non-admins (for example 15 or 60 min, a setting). Also run due jobs as separate tasks, with at most one run per job and a per-owner cap (or a server-wide semaphore).
- Test that would catch it: a non-admin `POST /api/automation/jobs` with `* * * * *` gets 422; and `run_due` with one owner's slow job does not delay another owner's job.

### F2 SHOULD-FIX: a job runs twice on the fall-back day
- `qadr.next_run_after` (qadr.py ~l.797) hands croniter an aware local time. After a run, the next time is computed from "now". In the repeated hour this gives the same wall-clock time again.
- Probe `fprobe/p_cron.py`, which walks the scheduler's own sequence:
  - `30 1 * * *` in Europe/London gives `2026-10-25T00:30Z` then `2026-10-25T01:30Z`. That is two runs on 25 Oct.
  - America/New_York `30 1 * * *` gives `2026-11-01T05:30Z` then `06:30Z`, also two runs.
- Spring forward is fine: one run, moved to 02:00/03:00 local. Jobs with no `tz` still read as UTC, and stored times are UTC.
- The test (`tests/test_working_alone.py:180`) only checks 09:00, so it cannot see this.
- Fix: skip a next time whose local wall-clock time equals the last run's (or use fold=0 only).
- Test: run the sequence above and assert one run per local day.

### F3 SHOULD-FIX: `_BRIEF_WORD` replaces the person's own task with the morning brief
- `backend/tadbir/fahm.py` ~l.241 and l.305: any watch request that mentions agenda, calendar or to-do becomes `morning_brief`, and the actual task is dropped. Probe `fprobe/p_fahm.py`:
  - "every day at 8 post my agenda to the team slack channel" gives `morning_brief` at 08:00.
  - "every evening at 7 check the calendar of the mosque website https://example.org and tell me new events" gives `morning_brief` at 19:00.
  - "every day at 9 review the todo list in my project and fix the failing tests" gives `morning_brief`.
- This is also a keyword list deciding intent. The repository rule says Fahm reads intent by evidence, with no word lists or cue regexes. The trigger regexes `_EVERY`/`_CLOCK`/`_AYAH_WORD` were already there, but choosing *which task* belongs in Qasd seeds or a facet.
- Test: add the three messages above with the expectation that the task is kept.

### F4 SHOULD-FIX: "every night at 12" is read as noon
- `fahm._trigger` with `_AT_CLOCK` (fahm.py ~l.285-294): an hour that is not below 12 is never shifted. Probe: "every night at 12 remind me to sleep" gives `daily 12:00`.
- Before this change the same message gave no time at all (no am/pm). Now it gives the wrong one.
- In the same area, "the meeting is every day at 7 in room 5" now parses as a watcher (`task 'the meeting is in room 5'`). Whether one is actually created depends on Qasd reading it as `watch`; not probed end to end.

### F5 NOTE: run history and the job's chat are not covered by Mahw
- Rows in `job_runs` (`backend/automation/store.py`) keep `chat_id` after the chat is erased: nothing in `memory/mahw.py` mentions `job_runs` or `job_session`. The next run also silently recreates the chat (`authorize_session(..., create=True)`).
- They hold no answer text, but the brief asked for Mahw coverage.
- On failure, `_scheduled_run` writes the raw exception text into the chat (`f"This run could not finish: {exc}"`).

### F6 NOTE: smaller points
- `PATCH /api/automation/jobs/{id}` cannot clear `tz` back to UTC: `exclude_none` plus `update_job` skipping None.
- `valid_cron` accepts `0 0 31 2 *`. The job is saved with `next_run` null and never runs, with no message (that rule is older than this change).
- `GET /api/preferences` (any signed-in user, older than this change) now also lists everyone's `channel_agent:<app>:<user>` choices.
- A job's task such as "every morning at 7 send me my agenda" makes a watcher on each run. The guard `inside_watcher` covers only watchers; this is bounded by `MAX_WATCHERS` 30.
- `_watcher_task` uses `_owner_token` (it ignores `enabled`), so a disabled account's watchers still run. This is older than the change; jobs do refuse a disabled owner.

## Checked and sound
- **Routes under `/api/automation`:**
  - Jobs: list, create, PATCH, DELETE, `/runs`, `/copies` GET and DELETE. Each goes through `_owned_job` and answers 404 for another person's id (tested for all five).
  - There is no job "run now" route.
  - The webhook routes (list, create, PATCH, DELETE, `/trigger`) are still admin-only by prefix. Tested: 403.
  - There is no other route under that prefix.
  - `JobUpdateRequest` has no `owner_id`. Only an administrator on an ownerless job adopts it.
  - `agent_id` is checked with `_visible_agent` on create and update.
  - `workspace_id` is checked with `jobs.check_saved` for the owner.
- **Job limit:** the count and the insert in `create_job` have no `await` between them, so concurrent creates cannot pass the limit. Update, pause/resume and import cannot add a job.
- **Runs as the owner:** `_scheduled_run` → `_run_unattended` → `_unattended_principal` re-reads the account each run (gone or disabled: refused; role from the record). `chat_agent_for` gives the private copy. `approvals.unattended` uses a deferred context with no "Always" grants loaded, even in the job's chat, so execute-class tools outside the sandbox are held. Spending binds to the owner.
- **`_chosen_agent`:** a person cannot save another's private agent (404). An agent unshared or reassigned later falls back to `_tadbir_coordinator()` with `AGENT_GONE_NOTE`, never the old persona. `chat_agent_for` re-checks visibility.
- **Bab:** `PUT /api/bab/agents/{channel}` takes `channel` from the allowlist and the person from the token, so it cannot be forged.
- **`tz`:** validated with ZoneInfo. Traversal (`../../etc/passwd`, `/etc/passwd`, NUL, `zone.tab`) is refused, and so is `max_length` 64. Croniter finishes in about 1 ms even on impossible dates.
- **Watcher runs:** filtered by owner; deleted on remove, cancel and erase, and when a one-time watcher fires. Each job keeps at most 10 runs (trim), deleted with the job.
- **Morning brief:** only the owner's calendar, to-dos and digest notices, no model call. It goes through the usual notice path, so it is held during salah.
- **Gates:** the colour ratchet went down (1526 → 1516). No skip, xfail, `type: ignore` or ts-ignore was added. The four `noqa: BLE001` follow the existing pattern. The changed assertion in `test_automation_security.py` keeps the owner checks above it and adds webhooks → 403. The two removed fixture fields are not in the diff, so no committed test lost an assertion.

## What I ran
- `MIZAN_DATA_DIR=<tmp> pytest -q tests/test_working_alone.py tests/test_automation_security.py tests/test_muraqabah.py tests/test_background_jobs.py`: `145 passed in 54.55s`.
- `fprobe/p_cron.py` (DST, zone and cron probes): outputs quoted under F2 and in "Checked and sound".
- `fprobe/p_fahm.py`: outputs quoted under F3 and F4.
- `fprobe/p_serial.py`: output quoted under F1.
- Not run: mypy, ruff, the frontend, Playwright.

---

# Re-review of a85ebcc (branch head 1820124; merge only touches requirements.txt)

## VERDICT: BLOCK (narrow)

F1 is mostly fixed: no single person can hold up the scheduler any more. One gap is left, and sign-up is open (`POST /api/auth/register`, main.py:1371). With two free accounts, one person can still keep every other person's jobs waiting for hours, and skip them. The fix is a few lines in `_Slots._wake`. Everything else asked for is fixed, or is a NOTE.

## Findings

### R1 BLOCK (rest of F1): two accounts take all four server slots, and the queue does not rotate between people
- `backend/automation/qadr.py` `_Slots._wake`: waiters are served in arrival order. When an owner's slot frees, that owner's next waiter, which is earlier in the list, takes it back. People under their cap who are queued behind never move up.
- Probe `fprobe/p_starve.py`: m1 and m2 each have 8 hourly jobs of 1 s, and alice has 1 job created last. Output: `alice started at 4.1 s; last attacker run started at 3.1`. Alice waits for all 16 of their runs.
- At real defaults that is 20 jobs each, runs up to `MIZAN_CHAT_RUN_SECONDS` 1800 s, and 2 at once each. That is about 10 rounds of 30 min, so about 5 h. Any job of alice's that falls due meanwhile is recorded `skipped` and dropped (`start_due` moves `next_run` on). It is visible in run history but never sent as a notice. For a daily job, that day is lost.
- One account alone cannot do this. The per-person cap of 2 holds: `fprobe/p_serial2.py` shows one slow person plus alice, and alice starts at 0.14 s.
- Fix: in `_wake`, serve the waiting owner with the fewest runs going first (round robin across owners), or give each owner a share of `runs_at_once()`.
- Test: two owners with many slow jobs, plus a third owner's job created last, which must start in the first round that frees a slot.

### R2 SHOULD-FIX: a leap-day schedule gets past the minimum interval
- `qadr.shortest_gap` reads from a fixed `_FROM` 2026-01-01 and stops past 400 days, before it measures the gap. So a schedule whose first run is after that returns `None`, which means allowed.
- Probe `fprobe/p_gap.py`: `'* * 29 2 *' gap None`, `'*/5 * 29 2 *' gap None`. A non-admin can schedule every minute on 29 Feb 2028.
- The damage is limited: one day in four years, and the per-person cap and skips still apply.
- Fix: measure the gap between the first fires whatever the horizon, or look ahead more than 4 years.

### R3 NOTE: residual points
- **Minimum interval on old jobs:** it is only checked when `cron` is sent. Jobs saved before the setting was raised keep their cron. A job cannot change hands (`JobUpdateRequest` has no `owner_id`), so there is no hand-over bypass. A time-zone change does not shorten the gap, except on a spring-forward night (one 60-minute gap a year in a 120-minute setting).
- **The bounded job chat:** `Dhikr.keep_latest_messages` deletes messages, their Muhasaba reviews and the chat summary. It is not the Mahw path: vectors, episodes, receipts and learned items made from trimmed turns stay, keyed by the chat id. A later Mahw of the chat still erases them, so this is retention, not a failed erase.
- **Held-action cards and the trim:** the trim can drop a held-action card while the action is still pending. 10 runs at the 60-minute minimum is about 10 h, and held actions live 24 h. The action itself stays in `held_actions.db`, so it can still be decided (half-TTL reminder, backlog). Only the card in the job chat goes.
- **Unlinking an app:** it keeps the `app_agents` row (gateway/store.py: `unlink` does not touch it). There is no account-deletion path in the code for any store to follow.
- **`GET /api/preferences` (PRE-EXISTING, not PR F):** GET is not in `_ADMIN_PREFIXES`; only non-GET `/api/preferences` is admin-only (main.py ~l.730). So any signed-in person can **read** every preference, including other people's `default_agent:<user_id>` (written at main.py:1838) and `active_provider`/`active_model`. They **cannot change** them: POST is admin-only, and `/api/agents/default` writes the caller's own key only. PR F no longer adds keys there; the new test checks the app-agent choice is not visible in it.

## F-items: confirmed fixed
- **F1 core:**
  - `start_due` starts each run as a task (no `await` between choosing a due job and moving its `next_run`), so the same job cannot be picked twice in one tick.
  - `_in_flight` blocks overlapping runs of one job; the second is recorded `skipped` and counted as no run.
  - After a restart, in-flight runs are lost and `next_run` is computed again from now, so nothing runs twice.
  - Two jobs on one project: the second is refused by the project claim (`ProjectUnavailable`, now with a code) and recorded failed. There is no collision.
  - Minimum interval: `0,1 * * * *` and `59,0 8,9 * * *` give a 1-minute gap, so 422 `schedule_too_often`. It is checked on create and on update when `cron` is sent.
- **F2:** probe `fprobe/p_dst2.py`. A fixed time runs exactly once on both transition nights:
  - Sydney 02:30: back once; forward moved to 03:00.
  - Lord_Howe 01:45 back once; Lord_Howe 02:15 forward moved to 02:30.
  - London and New York 01:30 back once.
  - Hourly jobs: the repeated hour's second runs are skipped (London 01:00 BST then 02:00 GMT; Lord_Howe :45 skips 01:45+10:30). The hour that does not exist is skipped (Lord_Howe 02:00). There are no double runs.
- **F3:** `_BRIEF_WORD` is gone. `_PARTS_OF_DAY`/`_HOURS_OF` only read a time; they do not decide intent (the trigger parser was already regex-based).
  - Probe `fprobe/p_fahm2.py`: the four cases keep their own task or give no time. "post my agenda …": None. "check the calendar … https://example.org …": an agent task at 19:00. "review the todo list …": None.
  - "the meeting is every day at 7 in room 5": None, and the test `tests/test_working_alone.py` checks that no watcher is stored.
  - The watcher card still comes back (`by_agent` True for an agent task, False for the ayah).
  - The morning brief is still offered on the Watchers page (`frontend/src/pages/WatchersPage.tsx`:36).
- **F4:** "every night at 12" is 00:00; "har raat 12 baje" is 00:00; "every day at 7" with no part of the day is not guessed; "07:30" is read as 24-hour time.
- **F5:** `job_runs.chat_erased` plus `scheduler.forget_chat`, called from `delete_chat`, are scoped by owner.
- **F6:**
  - `tz: null` clears to UTC (tested, survives a reload).
  - A cron that never runs gets 422 `schedule_never_runs`.
  - Watchers of a disabled or deleted owner are not run (`owner_active` in `tick`; `_watcher_task`/`_watcher_page` use `_unattended_principal`).
- **F7:** a failed run writes a plain sentence with its code (`qadr.failure`); the exception text goes only to the log (tested with `/srv/internal`).
- **F8:** a job's task cannot make watchers (`qadr.running_job()` leads to `Defer` in `engine._watch`; tested).
- **`app_agents`:** reads and writes are keyed by `(owner_id, channel)` from the token, and the channel comes from the allowlist.

## Tests changed in a85ebcc
- These are all in `tests/test_working_alone.py` (new in this PR) and the e2e spec. Each one now asserts the behaviour asked for:
  - The failure detail must hold `run_failed` and must **not** hold "provider down".
  - The morning request keeps its own task, and the card's `by_agent` is True.
  - The ayah card's `by_agent` is False.
  - The app agent is set through `PUT /api/bab/agents/telegram` (status 200), and `GET /api/preferences` must not show the choice.
  - The e2e assertion "Done" visible became "Done" count 2, plus new checks for Skipped and "Its chat was erased".
- No assertion was dropped without a stronger one taking its place. No skip, xfail or `type: ignore` was added.

## Ran
- `pytest -q tests/test_working_alone.py` at 1820124: `68 passed in 25.73s`.
- `fprobe/p_serial2.py`: one slow person plus alice, alice starts at 0.14 s; two slow people, alice starts at 1.0 s; skips recorded.
- `fprobe/p_starve.py`: `alice started at 4.1 s; last attacker run started at 3.1`.
- `fprobe/p_gap.py`, `fprobe/p_dst2.py`, `fprobe/p_fahm2.py`: outputs quoted above.

---

# Re-review of 03cf5f2

## VERDICT: ALLOW

At the default caps R1 is closed: two accounts with 20 jobs each no longer hold up a third person. R2, the run-time minimum, the held cards and unlink are closed. Two smaller defects remain open. I recommend fixing both before or right after merge, but neither breaks an invariant. In both, the run is still the owner's and still goes through the unattended gates.

## Items
1. **R1: closed at the defaults, two items open.**
   - **Fairness at the defaults:** `qadr.py` `_Slots._wake` gives a freed slot to the waiting owner with the fewest runs going, then the one waiting longest. Probe `p_r1.py`: two accounts with 20 hourly jobs each plus alice gives `alice started at 0.6 s; last other at 4.6` (before: alice last).
   - **Due again while waiting:** the run happens once, and the run history says so (`_queued` in `start_due`). Probe: `waiter ran 1 time(s)`, note "It came due 2 more times while it waited and ran once for all of them."
   - **OPEN, SHOULD-FIX (A): a job deleted or paused while it waits for a slot still runs once.**
     - Cause: `qadr.py` `_run` calls `await self._slots.acquire(owner)` and then the executor. It never checks again that `self.jobs.get(job.id) is job and job.enabled`.
     - Probe: `delete while waiting: waiter ran 1 time(s)` and `pause while waiting: waiter ran 1 time(s)`.
     - Impact: the owner's cancelled task runs as them, minutes to hours later (still under deferred approvals and their spending limit), and its chat is created again.
     - Fix: after `acquire`, release the slot and return when the job is gone or switched off.
     - Test: delete or pause the waiter while two runs hold the owner's slots; the executor must never see it.
   - **OPEN, SHOULD-FIX (B): at caps of 1, the queue goes back to first come, first served.**
     - Cause: the tie-break is arrival order. When the owner whose run just ended has 0 runs going, they tie with everyone else, and their own older waiter wins.
     - Probe with `MIZAN_AUTOMATION_RUNS_PER_PERSON=1` and `MIZAN_AUTOMATION_RUNS_AT_ONCE=1`: order `['m-0','m-1','m-2','m-3','alice-0','bilal-0']`, so alice waits for all of m's backlog. The same happens whenever `runs_per_person` is 1 and the server cap is no more than the number of busy owners.
     - This is not the default; it only happens if an administrator sets these values.
     - Fix: break ties by when each owner was last served (true round robin), not by arrival.
   - **NOTE: a restart drops a run that was waiting.** `_queued`/`_in_flight` are in memory only. `load` recomputes `next_run` from now, so that occurrence is gone, with no row in run history. This is the same as a run in progress at restart. The builder's test (`test_a_job_held_back_by_the_limits_runs_once_later_and_is_not_lost`) covers the in-process case only.
2. **R2: closed.**
   - `shortest_gap` now works from the fields: times of day, plus a walk over the calendar, day by day, to see whether the schedule runs on two days in a row.
   - Probe `p_r2.py`/`p_r2b.py`:
     - `* * 29 2 *` gives 1, `*/5 * 29 2 *` gives 5, `0,30 9 29 2 *` gives 30 (all refused at 60).
     - `0 0,23 1,31 * *` gives 60 (31st 23:00 then 1st 00:00).
     - `0 0,23 31,1 12,1 *` gives 60 (across the new year).
     - Weekday with day-of-month `0 0,23 13 * 5` gives 60; `0 0,23 * * 1,3` gives 1380.
     - `0 0 30 2 *` and `0 0 31 2 *` give `never=True` (refused).
   - Bounded: the loop runs at most one step per day it walks (28 years, or to 2099 with a year field), and a schedule that never fires returns at once. The slowest case measured was 0.18 s (7-field `0 0,23 * * 1,3 0 *`).
   - At run time the pacing rule also holds a leap-day schedule back.
3. **Minimum enforced at run time: closed.**
   - `main.py` `_job_pacing` reads the owner's current role on every run. `qadr.py` `_held_until` compares the due time with the last due (or the stored `last_run`) plus the minimum, on the job's own clock.
   - Probe `p_r3.py`: an hourly job last run 00:00, minimum raised to 180. The user's job did not run at 01:00 and its `next_run` became 03:00, in both UTC and Europe/London. An administrator's job ran.
   - After a restart the stored `last_run` is used.
4. **Held cards: closed.**
   - `_keep_job_chat` asks `held_store().pending(owner)` for this chat. `Dhikr.keep_latest_messages(..., waiting=)` keeps any older answer whose metadata `held[].id` is still pending, plus the user message that asked for it. If the pending list cannot be read, nothing is trimmed.
   - NOTE: `HeldStore.pending` is `LIMIT 100` across all of the owner's chats. With more than 100 pending held actions, a card in the job chat could still be cut; the action itself stays decidable.
5. **Unlink: closed.** `gateway/store.py` `unlink` deletes `app_agents` only `WHERE owner_id = ? AND channel = ?`, in the same transaction as the link. All four `DELETE /api/bab/*/link` routes, plus Telegram and Slack themselves, go through `unlink`. A link made again on top of an old one (`redeem`, store.py:90) keeps the choice, which is harmless.
6. **Tests: closed.** `git diff 1820124..03cf5f2 -- tests/` removes no line: it only adds (243 lines in `tests/test_working_alone.py`). No skip, xfail or `type: ignore` was added.

## Ran
- `pytest -q tests/test_working_alone.py tests/test_automation_security.py` on an exported 03cf5f2 tree, with a fresh `MIZAN_DATA_DIR` in the scratchpad: `115 passed in 49.45s`.
- `fprobe/p_r1.py`, `p_r2.py`, `p_r2b.py`, `p_r3.py`: outputs quoted above.

## What would have flipped this
Nothing is blocking. Fixing (A) and (B) would close R1 fully. Each needs its own test: a waiter deleted or paused is never run, and at caps of 1 a third owner's job starts in the first freed slot.

---

# Last look: 5d14311

## VERDICT: ALLOW

(A), (B) and the restart note are closed. No assertion was loosened.

1. **(A), closed.**
   - **Re-read after the slot:** `qadr.py` `_run` now calls `acquire`, then `_still_to_run` (new, in the `_Slots`/`_run` hunk), then `_note_due`, then the executor. Nothing is awaited between the re-read and the executor's start, so a delete or pause from the API cannot land in between: handlers run on the same event loop.
   - **Gone or no longer theirs:** a job that was deleted, or whose `owner_id` changed, releases its slot and does not run.
   - **Paused:** a paused job releases its slot and records `skipped` with "switched off while it waited".
   - **Edited:** the job runs as saved now. `job = current` is the object `update_job` edits in place.
   - Probe `p_last.py`:
     - delete: alice's runs `[]`, history `[]`.
     - pause: `[]`, history `skipped` with "switched off while it waited for a free slot".
     - edit: ran `('new task', 'other', 'alice')`.
   - **Project or agent removed while waiting:** the executor (`_scheduled_run`) checks both again at the start of the run. `_chosen_agent` falls back with its note, and `jobs.bound` raises `ProjectUnavailable` (recorded failed). This is unchanged and was confirmed earlier.
2. **(B), closed.**
   - New rule: `_Slots._turn` picks by (runs going, last grant, arrival). An owner never served has `-1`, so they go first.
   - Probe orders:
     - Caps 1/1: `['m-0','alice-0','bilal-0','m-1','m-2','m-3']`.
     - Per-person 1, server 2: `['m1-0','m2-0','alice-0','m1-1',...]`.
     - Defaults 2/4: alice fifth, right after the first four slots (`['m1-0','m1-1','m2-0','m2-1','alice-0',...]`).
     - A newcomer arriving mid-backlog at 1/1 starts at the next free slot (`zed-0` before `m-3`).
   - Two accounts' worth of jobs simply alternate. Each account takes one turn per round, as two people would.
   - **The rewritten test** (`tests/test_working_alone.py:1131`) is the contract change I asked for, not a weaker one. The same two exact-order assertions are kept, with the expected order swapped to the new rule ("served longest ago first"), and the test still pins both positions.
3. **Restart, closed.**
   - Migration: `store.py` adds `("due", "ALTER TABLE jobs ADD COLUMN due TEXT")` to `_MIGRATIONS`.
   - Probe on an `automation.db` in the old schema:
     - The column is added in place, the old row loads, and there is no history.
     - A downgrade-style upsert that leaves out `due` still writes, with `integrity_check` ok.
   - Missed run: `due` set to yesterday 09:00 and loaded at 12:00 gives exactly one `skipped` line at 2026-12-10T09:00. `next_run` is tomorrow 09:00, and `start_due` at startup starts 0 runs (no burst, no double).
   - A second restart adds nothing: `load` calls `_note_due(job, job.next_run)` and persists it.
4. **Tests:** the only removed lines are the four of the rewritten tie-break test above; 181 lines were added. No skip, xfail or `type: ignore`.

## Ran
- On an exported 5d14311 tree (`fprobe/tree3`), with a fresh `MIZAN_DATA_DIR`: `pytest -q tests/test_working_alone.py tests/test_automation_security.py tests/test_background_jobs.py` gives `168 passed in 52.21s`.
- `fprobe/p_last.py`: outputs quoted above.

## What would flip this
Nothing is open in this scope. Remaining NOTEs from earlier sections (the `HeldStore.pending` LIMIT 100, the shared `GET /api/preferences` read that predates this PR) do not block.
