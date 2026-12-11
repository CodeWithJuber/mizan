# Background task queue

MIZAN's background work runs on its own priority queue (`backend/task_queue/`): a
SQLite table (`QUEUE_DB_PATH`, default `/data/mizan_queue.db`) and one worker in the
server process (`TaskWorker`, `MIZAN_QUEUE_CONCURRENCY` tasks at a time: 1–8, default 3,
read when MIZAN starts, System settings → Model). An administrator adds an agent's
task with `POST /api/queue/tasks` or the form on Automations → Queue; MIZAN's own
features (such as document processing) submit theirs in code with
`task_queue.submit(...)`.

## What it guarantees

| Problem | What the queue does |
|---------|---------------------|
| The database write fails when a task is added | The task is written **before** it can run: `submit` raises and nothing runs that was not recorded |
| The same work is sent twice (a retried request, a double click, the same file uploaded again) | An **idempotency key** names the work once: the same key returns the first task, whatever its status, and queues nothing. `POST /api/queue/tasks` takes `idempotency_key`, scoped to the person who sent it (`status: "already_submitted"`) |
| A worker dies while a task runs (its coroutine cancelled, its result impossible to save) | A task is **claimed only when a worker slot is free**, so a task waiting for a slot holds no lease. A claimed task holds a **lease** (`MIZAN_QUEUE_LEASE_SECONDS`, 60) its worker renews every third of it; a renewal only extends the lease of a task still running, so a late one never undoes a finished state. Every loop of the worker **sweeps** running tasks whose lease ran out |
| A status write fails | The database is written **first** and memory follows only on success: a claim that cannot be recorded leaves the task pending, and a result that cannot be saved leaves it running with its lease, so the sweep recovers it ("its result could not be saved"): a task safe to retry then runs again, which is what safe to retry allows |
| A task hangs | Each attempt has a **time limit** (`MIZAN_QUEUE_TASK_SECONDS`, 1800, or the task's own `timeout_s`) and is stopped at it |
| An attempt fails | A task marked **safe to retry** (its handler may run twice: pure work, idempotent writes) is tried again after **exponential backoff with jitter** (`MIZAN_QUEUE_RETRY_BASE_SECONDS`, 5; at most 300 s), up to `max_attempts` (3 by default, at most 10). Any other task fails at once and waits for a person |
| The server restarts mid-task | A task left `running` is `pending` again when safe to retry with attempts left, else `failed` with "Interrupted by worker restart; inspect side effects before retrying" |
| SQLite is locked or briefly unavailable | Status writes are tried four times with backoff; the worker loop waits out a failing database (1 s doubling to 30 s) and never stops |

An agent's task (`POST /api/queue/tasks`) is **never** retried by itself: it may have
sent a message, written a file or called a connector, and running it again could do
that twice. Its attempts and outcome are on `GET /api/queue/tasks/{id}` (`attempts`,
`max_attempts`).

## A task on a coding project

`POST /api/queue/tasks` takes an optional `workspace_id`, one of the sender's own coding
projects, and `fresh_copy`. The task then runs as a chat turn on that project would:
the project bound for the workspace tools, marked busy, its cap per run in force, and a
checkpoint "Before a background job (queue)" first, so its changes can be undone.

- The project is checked as the sender's when the task is queued (404 for an id that is
  not theirs, 422 for `fresh_copy` without a project) and again when it starts. A
  project deleted since fails the task with "The job's project is no longer available
  (deleted, or not yours): not run", and nothing is touched.
- Without `fresh_copy`, a project a chat or another job is working in fails the task
  ("A chat or job is working in this project; run the job when it finishes"). While
  the task works there, it holds the project alone: a chat message to it is refused
  with 409 `project_claimed` until the task ends
  ([automation.md](automation.md#on-a-coding-project)).
- With `fresh_copy`, the task works on a new project of the sender's, copied from the
  source as the run starts and named "<source> (job <UTC date-time>)". It counts against
  `MIZAN_WORKSPACE_MAX_PROJECTS`: refused when queued (413) if the sender is at the
  limit, and failed at the start if they reached it since. The copy and its rules are
  described in [automation.md](automation.md#on-a-coding-project). A queued task's copy
  names no job, so it is deleted from the Code page, not with a job's old copies.
- `metadata` never names a project or asks for a copy: those keys are dropped from it.
  The payload is built from the rest of `metadata` first and the checked fields after,
  so `metadata` can never replace `task`, `agent_id`, `owner_id`, `workspace_id` or
  `fresh_copy`.
- A named `agent_id` is checked when the task is queued: an agent that does not exist,
  or that the sender may not see, answers 404 "Agent not found" and nothing is queued
  (it no longer fails later in the worker as "No agent available").
- The task's result carries `project`: `{id, name, fresh_copy}`, plus `copied_from` for
  a copy.

## Wide research

A started wide research run ([wide-research.md](wide-research.md)) is one task on this
queue, submitted by MIZAN when you press Start or Retry, not through
`POST /api/queue/tasks`:

- **Key:** `wide:<owner>:<run>:<generation>`. A double press queues it once, and Retry
  makes a new generation, so tried-again rows are new work.
- **Safe to retry** (`max_attempts` 5): a second attempt resumes the run. Rows already
  done stay, and rows that were working wait again. A restart re-queues it the same
  way.
- **Time limit:** 10 minutes per round of helpers (`ceil(items / MIZAN_WIDE_PARALLEL)`
  rounds) plus 5 minutes, at most 6 hours.
- **As whom:** the run's owner, with their default agent, their consent choices and
  their spending limits, under deferred approvals (nothing waits for a person; an
  action that needs one is held). The helpers inside it work `MIZAN_WIDE_PARALLEL` at
  once (default 4), within the one task slot.
- **When it ends:** the owner is told once on their devices and linked channels.

The Queue page links to Research → Wide research, where the run's table is followed.

## In code

```python
task_id, created = await task_queue.submit(
    {"kind": "document", "document": doc_id},
    TaskPriority.HAJAH,
    key=f"document:{owner}:{sha256}",  # the same file once
    retry_safe=True,                    # extraction may run twice
    max_attempts=3,
    timeout_s=600,
)
```

`enqueue(...)` is the older form and returns only the id.

## Tests

`tests/test_task_queue_reliability.py` covers each row above: nothing unrecorded runs,
keys across restarts, retries only when safe, backoff, lease recovery, restart, an
older database gaining the new columns, a locked database, the worker's time limit and
its loop surviving a database error, and the API's per-person keys.
`tests/test_background_jobs.py` covers tasks and jobs on a project: the checks at save
and at run, the copy, busy projects, the quota and `MIZAN_QUEUE_CONCURRENCY`.
