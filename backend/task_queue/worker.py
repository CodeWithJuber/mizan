"""Async task worker that consumes from MizanTaskQueue.

Each attempt runs under a time limit while a heartbeat renews the task's lease.
A failed attempt is tried again only when the task is safe to retry
(``MizanTaskQueue.retry_or_fail``). The loop itself never stops on an error:
a database that is briefly unavailable is waited out with backoff.
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import Awaitable, Callable

from task_queue.task_queue import MizanTaskQueue, QueuedTask, lease_seconds, task_seconds

logger = logging.getLogger("mizan.queue.worker")

MAX_LOOP_BACKOFF = 30.0
CONCURRENCY_LIMIT = 8


def concurrency() -> int:
    """Tasks the worker runs at once: ``MIZAN_QUEUE_CONCURRENCY`` (3), 1-8, read at startup."""
    try:
        value = int(os.getenv("MIZAN_QUEUE_CONCURRENCY", "3"))
    except ValueError:
        return 3
    return max(1, min(CONCURRENCY_LIMIT, value))


class TaskWorker:
    """Background worker that processes tasks from the queue."""

    def __init__(
        self,
        queue: "MizanTaskQueue",
        handler: Callable[[dict], Awaitable[dict]],
        max_concurrent: int = 3,
    ) -> None:
        self._queue = queue
        self._handler = handler
        self._max_concurrent = max_concurrent
        self._running: bool = False
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._active_tasks: set[asyncio.Task] = set()

    async def start(self) -> None:
        """Start the worker loop. Blocks until stop() is called."""
        self._running = True
        logger.info("TaskWorker started (max_concurrent=%d)", self._max_concurrent)
        pause = 0.0
        while self._running:
            # A slot first, then the claim: a task never holds a lease while it waits
            # for a worker, so sweep cannot mistake it for one whose worker is gone.
            await self._semaphore.acquire()
            try:
                await self._queue.sweep()
                task = await self._queue.wait_for_task(timeout=5.0)
                pause = 0.0
            except Exception:  # noqa: BLE001 - the loop outlives a failing database
                self._semaphore.release()
                pause = min(MAX_LOOP_BACKOFF, max(1.0, pause * 2))
                logger.exception("Queue unavailable; trying again in %.0fs", pause)
                await asyncio.sleep(pause)
                continue
            if task is None:
                self._semaphore.release()
                continue
            async_task = asyncio.create_task(self._process(task))
            self._active_tasks.add(async_task)
            async_task.add_done_callback(self._active_tasks.discard)

    async def stop(self) -> None:
        """Stop the worker and wait for in-flight tasks to finish."""
        self._running = False
        if self._active_tasks:
            logger.info("Waiting for %d active tasks to complete", len(self._active_tasks))
            await asyncio.gather(*self._active_tasks, return_exceptions=True)
        logger.info("TaskWorker stopped")

    async def _heartbeat(self, task_id: str) -> None:
        while True:
            await asyncio.sleep(lease_seconds() / 3)
            try:
                await self._queue.heartbeat(task_id)
            except Exception:  # noqa: BLE001 - a missed renewal; the next one may land
                logger.warning("Lease renewal failed for task %s", task_id)

    async def _process(self, task: QueuedTask) -> None:
        """Run one attempt of a task under its time limit, renewing its lease."""
        beat = asyncio.create_task(self._heartbeat(task.task_id))
        limit = task.timeout_s or task_seconds()
        try:
            try:
                async with asyncio.timeout(limit):
                    result = await self._handler(task.payload)
            except TimeoutError:
                await self._settle(task, f"Stopped after {limit:.0f} seconds (its time limit)")
                return
            except Exception as exc:  # noqa: BLE001 - a failed attempt, recorded
                logger.error("Task %s failed: %s", task.task_id, exc)
                await self._settle(task, str(exc)[:2000] or type(exc).__name__)
                return
            try:
                await self._queue.complete(task.task_id, result)
                logger.debug("Task %s completed", task.task_id)
            except Exception:  # noqa: BLE001 - still running with its lease: sweep recovers it
                logger.exception("Task %s finished but its result could not be saved", task.task_id)
        finally:
            beat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await beat
            self._semaphore.release()

    async def _settle(self, task: QueuedTask, error: str) -> None:
        try:
            retried = await self._queue.retry_or_fail(task.task_id, error)
            if retried:
                logger.info("Task %s will be tried again (attempt %d)", task.task_id, task.attempts)
        except Exception:  # noqa: BLE001 - still running with its lease: sweep recovers it
            logger.exception("Task %s failed and its state could not be saved", task.task_id)

    @property
    def is_running(self) -> bool:
        """Whether the worker loop is active."""
        return self._running

    @property
    def active_count(self) -> int:
        """Number of tasks currently being processed."""
        return len(self._active_tasks)
