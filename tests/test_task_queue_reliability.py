"""The queue's reliability: nothing runs unrecorded, a key never queues work twice,
only safe tasks are retried (with backoff), a lost worker's task is recovered, a
restart never runs side effects twice, and the worker outlives a failing database."""

import asyncio
import sqlite3

import aiosqlite
import pytest

from task_queue import task_queue as tq
from task_queue.task_queue import MizanTaskQueue
from task_queue.worker import TaskWorker


@pytest.fixture
async def queue(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_QUEUE_RETRY_BASE_SECONDS", "0.01")
    q = MizanTaskQueue(str(tmp_path / "queue.db"))
    await q.initialize()
    return q


async def rows(path: str) -> list[tuple]:
    async with aiosqlite.connect(path) as db:
        async with db.execute("SELECT task_id, status, attempts, error FROM tasks") as cursor:
            return [tuple(row) async for row in cursor]


async def test_a_task_that_cannot_be_recorded_never_runs(queue, monkeypatch):
    async def broken(task):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(queue, "_persist_task", broken)
    with pytest.raises(sqlite3.OperationalError):
        await queue.enqueue({"x": 1})
    assert queue.pending_count == 0 and await queue.dequeue() is None


async def test_a_key_names_the_work_once(queue):
    first, created = await queue.submit({"doc": "a"}, key="sha256:abc")
    again, created_again = await queue.submit({"doc": "a"}, key="sha256:abc")
    assert created and not created_again and first == again
    assert len(await rows(queue._db_path)) == 1
    # Even after the first finished, the key still names it (no silent second run).
    task = await queue.dequeue()
    await queue.complete(task.task_id, {"ok": True})
    assert (await queue.submit({"doc": "a"}, key="sha256:abc")) == (first, False)
    # Another instance (a restart) knows the key from the database.
    fresh = MizanTaskQueue(queue._db_path)
    await fresh.initialize()
    assert (await fresh.submit({"doc": "a"}, key="sha256:abc")) == (first, False)


async def test_only_a_task_safe_to_retry_is_tried_again(queue):
    unsafe = await queue.enqueue({"n": 2})
    assert await queue.retry_or_fail((await queue.dequeue()).task_id, "boom") is False
    safe = await queue.enqueue({"n": 1}, retry_safe=True, max_attempts=3)
    assert await queue.retry_or_fail((await queue.dequeue()).task_id, "boom") is True
    states = {t.task_id: (t.status, t.attempts) for t in await queue.list_tasks()}
    assert states[unsafe] == ("failed", 1)  # an agent's task may have acted: never twice
    assert states[safe] == ("pending", 1)
    await asyncio.sleep(0.05)  # its backoff
    task = await queue.dequeue()
    assert task.task_id == safe and task.attempts == 2
    await queue.retry_or_fail(safe, "boom")
    await asyncio.sleep(0.05)
    task = await queue.dequeue()
    assert task.attempts == 3
    assert await queue.retry_or_fail(safe, "boom") is False  # attempts spent
    assert (await queue.get_task(safe)).status == "failed"


async def test_a_retry_waits_out_its_backoff(queue, monkeypatch):
    monkeypatch.setenv("MIZAN_QUEUE_RETRY_BASE_SECONDS", "60")
    monkeypatch.setattr(tq.random, "uniform", lambda low, high: high)
    task_id = await queue.enqueue({"n": 1}, retry_safe=True)
    await queue.retry_or_fail((await queue.dequeue()).task_id, "boom")
    assert await queue.dequeue() is None  # not due for a minute
    assert 59 < queue.next_due_in() <= 60
    assert (await queue.get_task(task_id)).status == "pending"


async def test_a_task_whose_worker_is_gone_is_recovered(queue, monkeypatch):
    monkeypatch.setenv("MIZAN_QUEUE_LEASE_SECONDS", "1")
    safe = await queue.enqueue({"n": 1}, retry_safe=True)
    unsafe = await queue.enqueue({"n": 2})
    await queue.dequeue()
    await queue.dequeue()
    assert await queue.sweep() == []  # leases still fresh
    clock = tq.time.time() + 5
    monkeypatch.setattr(tq.time, "time", lambda: clock)
    assert sorted(await queue.sweep()) == sorted([safe, unsafe])
    assert (await queue.get_task(safe)).status == "pending"
    assert (await queue.get_task(unsafe)).status == "failed"
    assert "lease expired" in (await queue.get_task(unsafe)).error


async def test_a_restart_retries_only_what_is_safe_to_run_twice(queue):
    safe = await queue.enqueue({"n": 1}, retry_safe=True)
    unsafe = await queue.enqueue({"n": 2})
    await queue.dequeue()
    await queue.dequeue()  # both running when the process dies
    restarted = MizanTaskQueue(queue._db_path)
    await restarted.initialize()
    assert (await restarted.get_task(safe)).status == "pending"
    failed = await restarted.get_task(unsafe)
    assert failed.status == "failed" and failed.error == tq.RESTARTED
    assert (await restarted.dequeue()).task_id == safe


async def test_an_older_database_gains_the_new_columns(tmp_path):
    path = str(tmp_path / "old.db")
    async with aiosqlite.connect(path) as db:
        await db.execute(tq._CREATE_TABLE_SQL)
        await db.execute(
            "INSERT INTO tasks (task_id, priority, payload, status, created_at, updated_at) "
            "VALUES ('old', 2, '{}', 'pending', 1, 1)"
        )
        await db.commit()
    queue = MizanTaskQueue(path)
    await queue.initialize()
    task = await queue.dequeue()
    assert task.task_id == "old" and task.max_attempts == 1 and task.attempts == 1


async def test_a_status_write_waits_out_a_locked_database(queue, monkeypatch):
    real = aiosqlite.connect
    failures = {"left": 2}

    def flaky(path, *args, **kwargs):
        if failures["left"]:
            failures["left"] -= 1
            raise sqlite3.OperationalError("database is locked")
        return real(path, *args, **kwargs)

    task_id = await queue.enqueue({"n": 1})
    task = await queue.dequeue()
    monkeypatch.setattr(tq.aiosqlite, "connect", flaky)
    await queue.complete(task.task_id, {"ok": True})
    monkeypatch.setattr(tq.aiosqlite, "connect", real)
    assert "complete" in [row[1] for row in await rows(queue._db_path) if row[0] == task_id]


async def test_the_worker_times_out_retries_and_outlives_a_failing_database(queue, monkeypatch):
    calls: list[int] = []

    async def handler(payload):
        calls.append(payload["n"])
        if payload["n"] == 1 and calls.count(1) == 1:
            raise RuntimeError("a flaky upstream")
        if payload["n"] == 2:
            await asyncio.sleep(10)  # past its 0.2 s limit
        return {"done": payload["n"]}

    real_dequeue = queue.dequeue
    broken = {"left": 1}

    async def dequeue():
        if broken["left"]:
            broken["left"] -= 1
            raise sqlite3.OperationalError("unable to open database file")
        return await real_dequeue()

    monkeypatch.setattr(queue, "dequeue", dequeue)
    retried = await queue.enqueue({"n": 1}, retry_safe=True)
    slow = await queue.enqueue({"n": 2}, timeout_s=0.2)
    worker = TaskWorker(queue, handler, max_concurrent=2)
    loop = asyncio.create_task(worker.start())
    try:
        for _ in range(300):  # the loop waits 1 s after the database error
            states = {t.task_id: t.status for t in await queue.list_tasks()}
            if states[retried] == "complete" and states[slow] == "failed":
                break
            await asyncio.sleep(0.02)
    finally:
        await worker.stop()
        loop.cancel()
    assert (await queue.get_task(retried)).attempts == 2 and calls.count(1) == 2
    assert "time limit" in (await queue.get_task(slow)).error
    assert worker.is_running is False and broken["left"] == 0


def test_the_api_queues_a_keyed_request_once_per_person(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    auth = MizanAuth("queue-test-signing-key-" * 3, data_dir=str(tmp_path / "users"))
    admins = [auth.create_user(name, "test-password", roles=["admin"]) for name in ("a", "b")]
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "task_queue", MizanTaskQueue(str(tmp_path / "q.db")))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock()))
    asyncio.run(main.task_queue.initialize())
    client = TestClient(main.app)
    a, b = ({"Authorization": "Bearer " + auth.create_token(user)} for user in admins)
    body = {"task": "summarise the report", "idempotency_key": "report-2026-11"}
    first = client.post("/api/queue/tasks", json=body, headers=a).json()
    again = client.post("/api/queue/tasks", json=body, headers=a).json()
    other = client.post("/api/queue/tasks", json=body, headers=b).json()
    assert first["status"] == "queued" and again["status"] == "already_submitted"
    assert first["task_id"] == again["task_id"] != other["task_id"]  # a key is per person
    shown = client.get(f"/api/queue/tasks/{first['task_id']}", headers=a).json()
    assert shown["attempts"] == 0 and shown["max_attempts"] == 1


# ── what the review found ───────────────────────────────────────────────


async def test_a_task_waiting_for_a_slot_is_never_claimed_or_run_twice(queue, monkeypatch):
    monkeypatch.setenv("MIZAN_QUEUE_LEASE_SECONDS", "1")
    runs: list[int] = []

    async def handler(payload):
        runs.append(payload["n"])
        await asyncio.sleep(2.2)  # longer than the lease: only the heartbeat keeps it
        return {"n": payload["n"]}

    first = await queue.enqueue({"n": 1}, retry_safe=True)
    second = await queue.enqueue({"n": 2}, retry_safe=True)
    worker = TaskWorker(queue, handler, max_concurrent=1)
    loop = asyncio.create_task(worker.start())
    try:
        await asyncio.sleep(1.5)
        # The second waits for the one slot: not claimed, so no lease to run out.
        waiting = await queue.get_task(second)
        assert waiting.status == "pending" and waiting.attempts == 0
        for _ in range(400):
            states = [(await queue.get_task(t)).status for t in (first, second)]
            if states == ["complete", "complete"]:
                break
            await asyncio.sleep(0.02)
    finally:
        await worker.stop()
        loop.cancel()
    assert runs == [1, 2]  # each once
    assert [(await queue.get_task(t)).attempts for t in (first, second)] == [1, 1]


async def test_a_result_that_cannot_be_saved_stays_recoverable(queue, monkeypatch):
    monkeypatch.setenv("MIZAN_QUEUE_LEASE_SECONDS", "1")
    task_id = await queue.enqueue({"n": 1})
    task = await queue.dequeue()
    real_save = queue._save

    async def down(task):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(queue, "_save", down)
    with pytest.raises(sqlite3.OperationalError):
        await queue.complete(task.task_id, {"ok": True})
    assert (await queue.get_task(task_id)).status == "running"  # as the database has it
    monkeypatch.setattr(queue, "_save", real_save)
    clock = tq.time.time() + 5
    monkeypatch.setattr(tq.time, "time", lambda: clock)
    assert await queue.sweep() == [task_id]
    recovered = await queue.get_task(task_id)
    assert recovered.status == "failed" and "could not be saved" in recovered.error
    assert [row[1] for row in await rows(queue._db_path)] == ["failed"]


async def test_a_claim_that_cannot_be_recorded_leaves_the_task_pending(queue, monkeypatch):
    task_id = await queue.enqueue({"n": 1})
    real_save = queue._save

    async def down(task):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(queue, "_save", down)
    with pytest.raises(sqlite3.OperationalError):
        await queue.dequeue()
    pending = await queue.get_task(task_id)
    assert pending.status == "pending" and pending.attempts == 0
    monkeypatch.setattr(queue, "_save", real_save)
    assert (await queue.dequeue()).task_id == task_id


async def test_a_late_lease_renewal_never_undoes_a_finished_task(queue):
    task_id = await queue.enqueue({"n": 1})
    await queue.dequeue()
    await queue.complete(task_id, {})
    # A renewal that was already on its way lands after the completion.
    await queue._write(tq._LEASE_SQL, (tq.time.time() + 60, tq.time.time(), task_id))
    assert [row[1] for row in await rows(queue._db_path)] == ["complete"]
    restarted = MizanTaskQueue(queue._db_path)
    await restarted.initialize()
    done = await restarted.get_task(task_id)
    assert done.status == "complete" and done.result == {}  # an empty result is kept


async def test_tasks_equal_in_priority_and_time_are_both_claimed(queue, monkeypatch):
    monkeypatch.setattr(tq.time, "time", lambda: 1_000_000.0)
    one = await queue.enqueue({"n": 1})
    two = await queue.enqueue({"n": 2})
    claimed = {(await queue.dequeue()).task_id, (await queue.dequeue()).task_id}
    assert claimed == {one, two} and await queue.dequeue() is None
