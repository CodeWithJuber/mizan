"""A run the person stopped may take a moment to cancel; a new message waits for it."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from api.chat_stream import ChatRunLease, wait_for_stop  # noqa: E402


def _lease(producer: asyncio.Task) -> ChatRunLease:
    lease = ChatRunLease("chat-1", "req-1", "msg-1")
    lease.producer = producer
    lease.stop_requested = True
    lease.transport_finished = True
    return lease


def test_waits_until_a_stopping_run_has_finished():
    async def scenario() -> bool:
        lease = _lease(asyncio.create_task(asyncio.sleep(0.1)))
        assert not lease.finished
        return await wait_for_stop(lease, timeout=2)

    assert asyncio.run(scenario()) is True


def test_gives_up_on_a_run_that_does_not_stop_in_time():
    async def scenario() -> tuple[bool, bool]:
        producer = asyncio.create_task(asyncio.sleep(10))
        lease = _lease(producer)
        finished = await wait_for_stop(lease, timeout=0.1)
        producer.cancel()
        return finished, lease.finished

    assert asyncio.run(scenario()) == (False, False)


def test_a_second_waiter_never_drops_the_run_the_first_waiter_started():
    """Two messages wait on one stopping run: the first to wake claims the chat,
    the second must not free that claim (else two runs go at once)."""
    from api.chat_stream import drop_finished  # noqa: PLC0415

    async def scenario() -> tuple[dict, set]:
        key = ("user-1", "chat-1")
        old = _lease(asyncio.create_task(asyncio.sleep(0)))
        await asyncio.sleep(0.01)
        assert old.finished
        runs = {key: old}
        sessions = {key}
        # The first waiter drops the finished run and claims the chat with its own.
        drop_finished(runs, sessions, key, old)
        new = ChatRunLease("chat-1", "req-2", "msg-2")
        sessions.add(key)
        runs[key] = new
        # The second waiter still holds the old lease: nothing of the new run goes.
        drop_finished(runs, sessions, key, old)
        return runs, sessions

    runs, sessions = asyncio.run(scenario())
    assert runs[("user-1", "chat-1")].request_id == "req-2"
    assert ("user-1", "chat-1") in sessions
