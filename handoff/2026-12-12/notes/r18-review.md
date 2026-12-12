# R18 review: ALLOW with one should-fix

## Should-fix
1. backend/automation/muraqabah.py:898 (tick failure path) with :640-660 (`fired`). The spec says the failure path is unchanged. It is not, because `fired()` now deletes every `once` watcher.
   - A `once` watcher whose run raises (model down) is deleted with no notice.
   - Before, the row stayed spent, with its title and `last_fired`, so the failure was visible.
   - Repro, with a once watcher "Report" due, `run_task` raising, `tick` run after the due time:
     `python3 -I scratchpad/review-r18/fail.py` printed `{'fired': 0, ...}` and `rows left: []`.
   - The user's one-shot task is lost silently.
   - Fix: on failure, call `fired` so it does not delete (for example `delete=False`), or leave a failure notice.
   - The existing tests pass, so none covers this.

## Notes
- Erasure reach (Q1): safe.
  - `forget_notice_messages` (dhikr.py:1411) only selects `WHERE session_id = ?`. The hook passes `muraqabah_session(owner)` (main.py:5796).
  - `erase`, `cancel`, `update` and `watcher` are all owner-scoped.
  - `add(watcher_id=)` has one caller, taqwim `_watch`, which takes the id from the owner's own to-do row. `update_todo` never reads `watcher_id` from `changes`, so the client cannot supply it.
  - The id must match `[0-9a-f]{12}`. A clash with another owner's id hits the PRIMARY KEY, raises `IntegrityError`, becomes ValueError, then CalendarError, and touches nothing.
  - Hook registration happens at `api.main` import (main.py:5806). Code that calls `erase` without importing `api.main` (CLI, scripts) skips the chat retract silently.
- Atomicity and retry (Q2): fine.
  - `retract` runs first, in one transaction. If it raises, `erase` raises before any store change (muraqabah.py:615).
  - Both steps are keyed by watcher id, so a retry finishes.
  - `remove_todo` (service.py:630) erases first and then removes the to-do, so a failed erase leaves the to-do and the delete can be retried.
  - Narrow race, not blocking: `fire()` inserts its notice after `erase` has read the notice ids. This is the same race as before the change.
    - A tick delivering or firing during an erase can post a message after the retract read, or insert a notice for an already erased watcher. The notice is then delivered, because `fired` does not check that the watcher still exists.
    - The orphan message carries `watcher_id`, but nothing retries the erase because the to-do is gone.
  - `add_todo` failure cleanup (service.py:579) now calls `erase`. If it raises, it masks the original exception.
- Fired once-watcher (Q3): fine apart from the failure path above.
  - The notice insert and watcher delete share one transaction (muraqabah.py:648-655).
  - The notice stores its own priority, and `deliver_waiting` falls back to the watcher's, then "judge".
  - `_clear_spent` is safe on an old database. The `ALTER TABLE` runs first, and `UPDATE ... priority IS NULL` copies the priority before the delete.
  - It selects only `last_fired NOT NULL AND next_due NULL` with kind `once`. A renewed once watcher gets a new `next_due` from `update`, so it is not caught.
  - Messages posted before this change are found only by notice id. If old notices were pruned, those messages are not found. The spec accepts this.
- Job copies (Q4): fine.
  - `_job_copies` (main.py:10331) returns 403 when `job.owner_id != user.user_id`, so another admin gets 403. It reads only `WorkspaceStore(user.user_id)`.
  - `bound` marks the copy busy with `running_in` right after `copy_project`, so it is already protected, and it is also the newest and so kept.
  - `remove_project` runs `refuse_if_busy`, which gives 409, reported as `busy`. The listing-to-delete window is the same as on the Code page.
  - A second DELETE finds only the newest copy, so it deletes nothing. A 404 is skipped.
  - Legacy rule: this job must be the owner's only fresh-copy job on that project. The project must also be `copied_from` that source and carry the exact ` (job YYYY-MM-DD HH:MM UTC)` suffix.
    - A project the person made would have to be renamed to that suffix to be selected. This is contrived.
    - A copy made by a deleted or no-longer-fresh job on the same project is attributed to the one remaining fresh-copy job. This matches the spec's rule but is worth saying in the PR.
  - The DELETE route checks `has_min_role("user")` inline instead of `require_editor`. It is equivalent in effect.
- Weakened checks (Q5): none found.
  - `delete_workspace` keeps the same steps, now in `remove_project`.
  - Delivered notices are kept by `cancel`, by design.

Verdict: ALLOW. I would fix item 1 first (test: a failing once watcher leaves a visible row or notice).
