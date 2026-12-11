"""One typed step to a person's connected device, and its answer.

A paired device keeps one socket open (``devices/socket.py``). ``call`` sends it a
frame ``{"id", "step"}`` and waits for ``{"id", "ok", "result" | "error"}``; anything
else a device sends is ignored here. A device can only answer the step it was asked:
it never starts a run, and what it sends is outside text, never the person's words.

The contract the tools rely on (``my_browser``, ``my_computer``):

- ``await call(owner, device_id, step, timeout=...) -> dict`` raises ``DeviceOffline``
  (no socket), ``DeviceRefused(reason)`` (the device said no: its words unchanged in
  ``reason``, a ``code`` before the first colon, the error object in ``data``) or
  ``StepTimeout``;
- ``online(owner, kind) -> list[DeviceInfo]``.

Links are kept in memory, one per device: MIZAN runs one worker (as approvals do).
A link remembers its event loop, so a call or a close from another loop or thread
(a test client, a background job) is handed to the socket's own loop.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

# Close codes a device sees: replaced by a newer connection of itself, or removed.
REPLACED = 4409
REVOKED = 4401


class DeviceOffline(Exception):
    """The device has no socket open now."""


class DeviceRefused(Exception):
    """The device answered the step with an error."""

    def __init__(self, reason: str, *, code: str = "", data: Any = None):
        super().__init__(reason)
        self.reason = reason
        match = re.match(r"^([a-z][a-z0-9_]{0,39}):", reason)
        self.code = code or (match.group(1) if match else "refused")
        self.data = data


class StepTimeout(Exception):
    """The device did not answer the step in time."""


@dataclass(frozen=True)
class DeviceInfo:
    id: str
    name: str
    kind: str
    platform: str
    last_seen: str | None
    # The names this device reached MIZAN by (its ``Host``): never sites MIZAN uses.
    host: str = ""


@dataclass(eq=False)
class Link:
    """A device's open socket: how to send a text frame to it and how to close it."""

    owner: str
    device_id: str
    kind: str
    name: str
    platform: str
    send_text: Callable[[str], Awaitable[None]]
    close_socket: Callable[[int], Awaitable[None]]
    loop: asyncio.AbstractEventLoop
    # The names this device reached MIZAN by (``Host``, ``X-Forwarded-Host``).
    host: str = ""
    pending: dict[str, asyncio.Future] = field(default_factory=dict)
    closed: bool = False
    seen: float = field(default_factory=time.time)
    _sending: asyncio.Lock | None = None

    async def send(self, frame: dict) -> None:
        if self.closed:
            raise DeviceOffline("the device's socket is closed")
        if self._sending is None:
            self._sending = asyncio.Lock()
        async with self._sending:
            await self.send_text(json.dumps(frame, ensure_ascii=False))


_lock = threading.Lock()
_links: dict[tuple[str, str], Link] = {}
_tasks: set[asyncio.Task] = set()


def _spawn(link: Link, make: Callable[[], Awaitable[Any]]) -> None:
    """Run ``make()`` on the link's own loop, from any thread."""

    def start() -> None:
        task = asyncio.ensure_future(make())
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)

    with contextlib.suppress(RuntimeError):  # that loop is closed: nothing to close
        link.loop.call_soon_threadsafe(start)


def _fail_pending(link: Link) -> None:
    for future in list(link.pending.values()):
        if not future.done():
            future.set_exception(DeviceOffline("the device disconnected"))
            # Its caller may have gone (cancelled); never warn about an unread error.
            future.exception()
    link.pending.clear()


async def _close(link: Link, code: int) -> None:
    link.closed = True
    _fail_pending(link)
    with contextlib.suppress(Exception):
        await link.close_socket(code)


# ── the socket's side ────────────────────────────────────────────────────


def attach(link: Link) -> None:
    """Make ``link`` the device's connection; an older one is closed (4409)."""
    with _lock:
        old = _links.get((link.owner, link.device_id))
        _links[(link.owner, link.device_id)] = link
    if old is not None and old is not link:
        _spawn(old, lambda: _close(old, REPLACED))


def detach(link: Link) -> None:
    """The socket ended: forget it (if it is still the device's) and fail its steps."""
    with _lock:
        if _links.get((link.owner, link.device_id)) is link:
            del _links[(link.owner, link.device_id)]
    link.closed = True
    _fail_pending(link)


def resolve(link: Link, frame: dict) -> bool:
    """An answer from the device: completes the step it names, if that step waits."""
    rid = frame.get("id")
    future = link.pending.get(rid) if isinstance(rid, str) else None
    if future is None or future.done():
        return False
    if frame.get("ok") is True:
        result = frame.get("result")
        future.set_result(
            result if isinstance(result, dict) else ({} if result is None else {"value": result})
        )
    else:
        future.set_exception(refusal(frame.get("error")))
    return True


def refusal(error: Any) -> DeviceRefused:
    if isinstance(error, str) and error.strip():
        return DeviceRefused(error[:4000])
    if isinstance(error, dict):
        code = str(error.get("code") or "refused")[:64]
        message = str(error.get("message") or "")[:4000]
        return DeviceRefused(f"{code}: {message}" if message else code, code=code, data=error)
    return DeviceRefused("refused")


# ── the tools' side ──────────────────────────────────────────────────────


def _current(owner: str, device_id: str) -> Link | None:
    with _lock:
        link = _links.get((owner, device_id))
    return None if link is None or link.closed else link


async def _ask(link: Link, step: dict, timeout: float) -> dict:
    rid = uuid.uuid4().hex
    future: asyncio.Future = link.loop.create_future()
    link.pending[rid] = future
    try:
        try:
            await link.send({"id": rid, "step": step})
        except DeviceOffline:
            raise
        except Exception:
            raise DeviceOffline("the device's socket closed") from None
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise StepTimeout(f"the device did not answer within {timeout:g} s") from None
    finally:
        link.pending.pop(rid, None)


async def call(owner: str, device_id: str, step: dict, *, timeout: float) -> dict:
    """Send one step to the device and return its result."""
    link = _current(owner, device_id)
    if link is None:
        raise DeviceOffline("the device is not connected")
    if asyncio.get_running_loop() is link.loop:
        return await _ask(link, step, timeout)
    try:
        future = asyncio.run_coroutine_threadsafe(_ask(link, step, timeout), link.loop)
    except RuntimeError:
        raise DeviceOffline("the device is not connected") from None
    try:
        return await asyncio.wrap_future(future)
    except asyncio.CancelledError:
        future.cancel()
        raise


def online(owner: str, kind: str) -> list[DeviceInfo]:
    """The person's devices of ``kind`` with a socket open now."""
    with _lock:
        links = [
            link
            for (who, _id), link in _links.items()
            if who == owner and link.kind == kind and not link.closed
        ]
    return [
        DeviceInfo(
            link.device_id,
            link.name,
            link.kind,
            link.platform,
            datetime.fromtimestamp(link.seen, UTC).isoformat(),
            link.host,
        )
        for link in sorted(links, key=lambda item: item.name.casefold())
    ]


def is_online(owner: str, device_id: str) -> bool:
    return _current(owner, device_id) is not None


def notify(owner: str, device_id: str, frame: dict) -> bool:
    """Send a frame that asks for no answer (``forget_site``); False if offline."""
    link = _current(owner, device_id)
    if link is None:
        return False

    async def send() -> None:
        with contextlib.suppress(Exception):
            await link.send(frame)

    _spawn(link, send)
    return True


def drop(owner: str, device_id: str | None = None, *, code: int = REVOKED) -> int:
    """Close the socket of one device of ``owner`` (or of all of them) at once."""
    with _lock:
        keys = [key for key in _links if key[0] == owner and device_id in (None, key[1])]
        links = [_links.pop(key) for key in keys]
    for link in links:
        _spawn(link, lambda link=link: _close(link, code))  # type: ignore[misc]
    return len(links)


def reset() -> None:
    """Forget every link (tests)."""
    with _lock:
        _links.clear()
