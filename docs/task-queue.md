# Background task queue

MIZAN's background work runs on its own priority queue (`backend/task_queue/`): a
SQLite table (`QUEUE_DB_PATH`, default `/data/mizan_queue.db`) and one worker in the
server process (`TaskWorker`, three tasks at a time). An administrator adds an agent's
task with `POST /api/queue/tasks`; MIZAN's own features (such as document processing)
submit theirs in code with `task_queue.submit(...)`.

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
