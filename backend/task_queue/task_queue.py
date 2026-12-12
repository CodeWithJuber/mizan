"""Persistent priority task queue backed by aiosqlite.

Reliability (docs/task-queue.md):

- A task is written to the database before it can run: an insert that fails
  raises, and nothing runs that was not recorded.
- An idempotency key names a piece of work once: submitting it again returns the
  same task and creates nothing.
- A running task holds a lease its worker renews; a running task whose lease ran
  out (its worker is gone) is recovered by ``sweep``.
- Only a task marked safe to retry (its handler may run twice) is tried again,
  with exponential backoff, up to ``max_attempts``; any other task fails once and
  waits for a person, because running it twice may repeat a side effect.
- On restart, a task left running is pending again when safe to retry and failed
  otherwise ("inspect side effects before retrying").
- Status writes are retried when SQLite is briefly unavailable.
"""

import asyncio
import heapq
import json
import logging
import math
import os
import random
import sqlite3
import time
import uuid
from dataclasses import dataclass, field

import aiosqlite

from task_queue.priorities import TaskPriority

logger = logging.getLogger("mizan.queue")

_CREATE_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS tasks (
        task_id TEXT PRIMARY KEY,
        priority INTEGER NOT NULL,
        payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        agent_id TEXT,
        result TEXT,
        error TEXT,
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL
    )
"""

# Added after the first schema; ALTER TABLE adds any an older database lacks.
_COLUMNS = {
    "attempts": "INTEGER NOT NULL DEFAULT 0",
    "max_attempts": "INTEGER NOT NULL DEFAULT 1",
    "retry_safe": "INTEGER NOT NULL DEFAULT 0",
    "not_before": "REAL NOT NULL DEFAULT 0",
    "lease_until": "REAL NOT NULL DEFAULT 0",
    "timeout_s": "REAL",
    "idem_key": "TEXT",
}

_RESTORE_SQL = (
    "SELECT task_id, priority, payload, status, agent_id, created_at, result, error, "
    "attempts, max_attempts, retry_safe, not_before, lease_until, timeout_s, idem_key "
    "FROM tasks ORDER BY priority, created_at"
)

_INSERT_SQL = (
    "INSERT INTO tasks (task_id, priority, payload, status, agent_id, created_at, updated_at, "
    "attempts, max_attempts, retry_safe, not_before, lease_until, timeout_s, idem_key) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

_LEASE_SQL = (
    "UPDATE tasks SET lease_until = ?, updated_at = ? WHERE task_id = ? AND status = 'running'"
)

_UPDATE_SQL = (
    "UPDATE tasks SET status = ?, result = ?, error = ?, attempts = ?, not_before = ?, "
    "lease_until = ?, updated_at = ? WHERE task_id = ?"
)

RESTARTED = "Interrupted by worker restart; inspect side effects before retrying"
WRITE_TRIES = 4


def _seconds(name: str, default: float) -> float:
    try:
        return max(0.0, float(os.getenv(name, str(default))))
    except ValueError:
        return default


def lease_seconds() -> float:
    """How long a running task's claim lasts without a renewal (its worker renews it)."""
    return max(1.0, _seconds("MIZAN_QUEUE_LEASE_SECONDS", 60.0))


def task_seconds() -> float:
    """The longest one attempt may run before it is stopped (a task may set its own)."""
    return max(1.0, _seconds("MIZAN_QUEUE_TASK_SECONDS", 1800.0))


def backoff(attempt: int) -> float:
    """Seconds before attempt ``attempt + 1``: exponential with full jitter, capped."""
    base = _seconds("MIZAN_QUEUE_RETRY_BASE_SECONDS", 5.0)
    return random.uniform(0, min(300.0, base * 2 ** max(0, attempt - 1)))


def effective_priority(task: "QueuedTask", now: float) -> float:
    try:
        tau = max(1.0, float(os.getenv("MIZAN_QUEUE_AGING_SECONDS", "300")))
    except ValueError:
        tau = 300.0
    return task.priority - math.log1p(max(0.0, now - task.created_at) / tau)


@dataclass(order=True)
class QueuedTask:
    """A task in the priority queue."""

    priority: int
    created_at: float = field(compare=True)
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()), compare=False)
    payload: dict = field(default_factory=dict, compare=False)
    status: str = field(default="pending", compare=False)
    agent_id: str | None = field(default=None, compare=False)
    result: dict | None = field(default=None, compare=False)
    error: str | None = field(default=None, compare=False)
    attempts: int = field(default=0, compare=False)
    max_attempts: int = field(default=1, compare=False)
    retry_safe: bool = field(default=False, compare=False)
    not_before: float = field(default=0.0, compare=False)
    lease_until: float = field(default=0.0, compare=False)
    timeout_s: float | None = field(default=None, compare=False)
    idem_key: str | None = field(default=None, compare=False)


class MizanTaskQueue:
    """Priority task queue with aiosqlite persistence."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._heap: list[QueuedTask] = []
        self._lock = asyncio.Lock()
        self._tasks: dict[str, QueuedTask] = {}
        self._by_key: dict[str, QueuedTask] = {}
        self._event = asyncio.Event()
        self._writes = asyncio.Lock()

    async def initialize(self) -> None:
        """Create tables and restore pending tasks from DB."""
        now = time.time()
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("PRAGMA secure_delete = ON")
            await db.execute(_CREATE_TABLE_SQL)
            async with db.execute("PRAGMA table_info(tasks)") as cursor:
                have = {row[1] async for row in cursor}
            for name, kind in _COLUMNS.items():
                if name not in have:
                    await db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {kind}")
            await db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS tasks_idem_key ON tasks(idem_key) "
                "WHERE idem_key IS NOT NULL"
            )
            # A task left running was cut off by the restart. One whose handler may run
            # twice is tried again; any other may have acted already, so it waits for a
            # person instead of running twice.
            await db.execute(
                "UPDATE tasks SET status = 'pending', not_before = ?, lease_until = 0, "
                "error = ?, updated_at = ? WHERE status = 'running' AND retry_safe = 1 "
                "AND attempts < max_attempts",
                (now, "Interrupted by worker restart; tried again", now),
            )
            await db.execute(
                "UPDATE tasks SET status = 'failed', error = ?, updated_at = ? "
                "WHERE status = 'running'",
                (RESTARTED, now),
            )
            await db.commit()
            self._heap.clear()
            self._tasks.clear()
            self._by_key.clear()
            await self._restore_pending(db)
            if self._heap:
                self._event.set()

    async def _restore_pending(self, db: aiosqlite.Connection) -> None:
        """Load pending tasks from the database into the in-memory heap."""
        async with db.execute(_RESTORE_SQL) as cursor:
            async for row in cursor:
                task = QueuedTask(
                    priority=row[1],
                    created_at=row[5],
                    task_id=row[0],
                    payload=json.loads(row[2]),
                    status=row[3],
                    agent_id=row[4],
                    result=json.loads(row[6]) if row[6] else None,
                    error=row[7],
                    attempts=int(row[8] or 0),
                    max_attempts=int(row[9] or 1),
                    retry_safe=bool(row[10]),
                    not_before=float(row[11] or 0),
                    lease_until=float(row[12] or 0),
                    timeout_s=row[13],
                    idem_key=row[14],
                )
                if task.status == "pending":
                    heapq.heappush(self._heap, task)
                self._tasks[task.task_id] = task
                if task.idem_key:
                    self._by_key[task.idem_key] = task

    async def enqueue(
        self,
        payload: dict,
        priority: int = TaskPriority.HAJAH,
        agent_id: str | None = None,
        **options,
    ) -> str:
        """Add a task to the queue. Returns task_id (an existing one for a known key)."""
        task_id, _created = await self.submit(payload, priority, agent_id, **options)
        return task_id

    async def submit(
        self,
        payload: dict,
        priority: int = TaskPriority.HAJAH,
        agent_id: str | None = None,
        *,
        key: str | None = None,
        retry_safe: bool = False,
        max_attempts: int | None = None,
        timeout_s: float | None = None,
    ) -> tuple[str, bool]:
        """Add a task: (task_id, created). With ``key``, work already submitted under it
        is returned instead (created False), whatever its status."""
        if key is not None:
            known = self._by_key.get(key)
            if known is not None:
                return known.task_id, False
        task = QueuedTask(
            priority=priority,
            created_at=time.time(),
            payload=payload,
            agent_id=agent_id,
            retry_safe=retry_safe,
            max_attempts=max(1, min(10, max_attempts or (3 if retry_safe else 1))),
            timeout_s=timeout_s,
            idem_key=key,
        )
        try:
            # Recorded first: a task that is not in the database never runs.
            await self._persist_task(task)
        except sqlite3.IntegrityError:
            # The same key, submitted by another request a moment earlier.
            existing = await self._task_by_key(key) if key else None
            if existing is None:
                raise
            return existing, False
        async with self._lock:
            heapq.heappush(self._heap, task)
            self._tasks[task.task_id] = task
            if key is not None:
                self._by_key[key] = task
        self._event.set()
        return task.task_id, True

    async def dequeue(self) -> QueuedTask | None:
        """Claim the task with the best *effective* priority. None if none is due.

        effective = priority − ln(1 + wait / τ): waiting raises a task's
        urgency smoothly (τ = MIZAN_QUEUE_AGING_SECONDS, default 300), so a
        stream of urgent work cannot starve lower levels forever. A task waiting
        out a retry's backoff (``not_before``) is not due yet.
        """
        async with self._lock:
            self._heap = [task for task in self._heap if task.status == "pending"]
            now = time.time()
            due = [task for task in self._heap if task.not_before <= now]
            if due:
                task = min(due, key=lambda t: (effective_priority(t, now), t.created_at))
                # The claim is recorded first: if the write fails the task stays pending
                # here and is claimed again later, never lost as "running".
                await self._commit(
                    task, status="running", attempts=task.attempts + 1,
                    lease_until=now + lease_seconds(),
                )  # fmt: skip
                # By identity: tasks with equal priority and time compare equal.
                self._heap = [queued for queued in self._heap if queued is not task]
                heapq.heapify(self._heap)
                return task
            # Nothing due: wait_for_task sleeps until the next task's time instead.
            self._event.clear()
        return None

    def next_due_in(self) -> float | None:
        """Seconds until the next waiting task is due (None when nothing waits)."""
        waiting = [t.not_before for t in self._heap if t.status == "pending"]
        return max(0.0, min(waiting) - time.time()) if waiting else None

    async def wait_for_task(self, timeout: float = 30.0) -> QueuedTask | None:
        """Wait for next available task with timeout."""
        due = self.next_due_in()
        if due is not None:
            timeout = min(timeout, max(0.05, due))
        try:
            await asyncio.wait_for(self._event.wait(), timeout=timeout)
        except TimeoutError:
            if due is None:
                return None
        return await self.dequeue()

    async def heartbeat(self, task_id: str) -> None:
        """Renew a running task's lease (its worker is alive). Only the lease of a row
        still running is touched: a late renewal never undoes a finished state."""
        task = self._tasks.get(task_id)
        if task is not None and task.status == "running":
            # In memory first: the worker is alive whether or not the database is, so a
            # long outage never lets sweep take a live task for a lost one.
            task.lease_until = time.time() + lease_seconds()
            await self._write(_LEASE_SQL, (task.lease_until, time.time(), task_id))

    async def complete(self, task_id: str, result: dict) -> None:
        """Mark task as complete with result. If the write fails the task is still
        running with its lease, so ``sweep`` recovers it once the lease runs out."""
        task = self._tasks.get(task_id)
        if task is None:
            await self._write(
                _UPDATE_SQL,
                ("complete", json.dumps(result), None, 0, 0, 0, time.time(), task_id),
            )
            return
        await self._commit(task, status="complete", result=result, lease_until=0.0)

    async def fail(self, task_id: str, error: str) -> None:
        """Mark task as failed with error message (same recovery as ``complete``)."""
        task = self._tasks.get(task_id)
        if task is None:
            await self._write(_UPDATE_SQL, ("failed", None, error, 0, 0, 0, time.time(), task_id))
            return
        await self._commit(task, status="failed", error=error, lease_until=0.0)

    async def retry_or_fail(self, task_id: str, error: str) -> bool:
        """After an attempt failed: try again later when the task is safe to retry and
        has attempts left (True), else mark it failed (False)."""
        task = self._tasks.get(task_id)
        if task is None or not task.retry_safe or task.attempts >= task.max_attempts:
            await self.fail(task_id, error)
            return False
        async with self._lock:
            await self._commit(
                task, status="pending", error=error, lease_until=0.0,
                not_before=time.time() + backoff(task.attempts),
            )  # fmt: skip
            if all(queued is not task for queued in self._heap):
                heapq.heappush(self._heap, task)
        self._event.set()
        return True

    async def sweep(self) -> list[str]:
        """Recover running tasks whose lease ran out: their worker is gone (the
        attempt was cancelled) or their result could not be saved. A task waiting
        for a worker slot is not claimed yet, so it is never swept. Returns their ids."""
        now = time.time()
        stale = [
            task
            for task in list(self._tasks.values())
            if task.status == "running" and 0 < task.lease_until < now
        ]
        recovered = []
        for task in stale:
            logger.warning("Task %s lost its worker; recovering", task.task_id)
            try:
                await self.retry_or_fail(
                    task.task_id,
                    "Its worker stopped, or its result could not be saved (lease expired)",
                )
                recovered.append(task.task_id)
            except (sqlite3.Error, OSError):
                logger.warning("Task %s could not be recovered yet", task.task_id)
        return recovered

    async def get_task(self, task_id: str) -> QueuedTask | None:
        """Get task by ID."""
        return self._tasks.get(task_id)

    async def list_tasks(self, status: str | None = None) -> list[QueuedTask]:
        """List all tasks, optionally filtered by status."""
        tasks = list(self._tasks.values())
        if status:
            tasks = [t for t in tasks if t.status == status]
        return sorted(tasks, key=lambda t: (t.priority, t.created_at))

    async def cancel(self, task_id: str) -> bool:
        """Cancel a pending task. Returns True if cancelled."""
        task = self._tasks.get(task_id)
        if task and task.status == "pending":
            await self._commit(task, status="cancelled")
            return True
        return False

    def owned_by(self, owner_id: str) -> list[QueuedTask]:
        """Tasks queued for a person (document tasks name theirs as ``owner``)."""
        return [
            t
            for t in self._tasks.values()
            if owner_id and owner_id in (t.payload.get("owner_id"), t.payload.get("owner"))
        ]

    async def erase_owner(self, owner_id: str) -> int:
        """Forget every task of a person, with its payload and result; how many."""
        ids = [t.task_id for t in self.owned_by(owner_id)]
        for task_id in ids:
            await self._write("DELETE FROM tasks WHERE task_id = ?", (task_id,))
            self._tasks.pop(task_id, None)
        return len(ids)

    @property
    def pending_count(self) -> int:
        """Number of tasks still pending."""
        return sum(1 for t in self._tasks.values() if t.status == "pending")

    async def _task_by_key(self, key: str) -> str | None:
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute("SELECT task_id FROM tasks WHERE idem_key = ?", (key,)) as cur:
                row = await cur.fetchone()
        return str(row[0]) if row else None

    async def _persist_task(self, task: QueuedTask) -> None:
        """Insert a task in the database (an existing id or key raises IntegrityError)."""
        await self._write(
            _INSERT_SQL,
            (
                task.task_id,
                task.priority,
                json.dumps(task.payload),
                task.status,
                task.agent_id,
                task.created_at,
                time.time(),
                task.attempts,
                task.max_attempts,
                int(task.retry_safe),
                task.not_before,
                task.lease_until,
                task.timeout_s,
                task.idem_key,
            ),
        )

    async def _save(self, task: QueuedTask) -> None:
        """Write a task's state (status, result, error, attempts, timing)."""
        await self._write(
            _UPDATE_SQL,
            (
                task.status,
                json.dumps(task.result) if task.result is not None else None,
                task.error,
                task.attempts,
                task.not_before,
                task.lease_until,
                time.time(),
                task.task_id,
            ),
        )

    async def _commit(self, task: QueuedTask, **changes) -> None:
        """Write a task's next state, then take it on in memory: a failed write leaves
        memory as the database still has it (raises)."""
        current = {name: getattr(task, name) for name in changes}
        for name, value in changes.items():
            setattr(task, name, value)
        try:
            await self._save(task)
        except BaseException:
            for name, value in current.items():
                setattr(task, name, value)
            raise

    async def _write(self, sql: str, params: tuple) -> None:
        """One statement, retried with backoff while SQLite is locked or unavailable;
        the last error is raised. A constraint violation is raised at once."""
        for attempt in range(WRITE_TRIES):
            try:
                async with self._writes, aiosqlite.connect(self._db_path) as db:
                    # A freed row is overwritten with zeros: a deleted task's words leave no copy.
                    await db.execute("PRAGMA secure_delete = ON")
                    await db.execute(sql, params)
                    await db.commit()
                return
            except sqlite3.IntegrityError:
                raise
            except (sqlite3.OperationalError, OSError) as exc:
                if attempt == WRITE_TRIES - 1:
                    raise
                logger.warning("Queue write failed (%s); trying again", exc)
                await asyncio.sleep(0.05 * 2**attempt)
