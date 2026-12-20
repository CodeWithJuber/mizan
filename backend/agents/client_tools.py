"""Client tools: tools a remote client declares with a chat message and runs itself.

A desktop client (an IDE daemon) keeps the person's project on their own machine, so
MIZAN cannot read it. With a message it may declare tools (``client_tools`` on
``POST /api/chat/stream``); this run offers them to the model as ``client__<name>``.
A call of one goes through ``_execute_tool_safe`` like any tool (approvals by the
chat's permission mode, Satr, the Sakk receipt, Katib), then reaches the client as a
``client_tool_call`` event. The client runs it inside its own guards and answers with
``POST /api/chat/client-tools/{call_id}``. What it sends back is outside text: Amanah
reads it as such (``amanah.untrusted``). Pending calls are in-process futures owned by
one person, like approvals, so the backend keeps one worker (docs/connectors.md).
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

PREFIX = "client__"
MAX_PENDING = 200
# Ids answered already, so a second answer is told so (409) rather than "unknown".
_ANSWERED_KEPT = 1000


@dataclass(frozen=True)
class Declared:
    name: str
    description: str
    input_schema: dict
    read_only: bool


@dataclass(frozen=True)
class Binding:
    tools: dict[str, Declared]
    workspace: str | None


_bound: ContextVar[Binding | None] = ContextVar("mizan_client_tools", default=None)


def timeout_seconds() -> float:
    try:
        value = float(os.getenv("MIZAN_CLIENT_TOOL_SECONDS", "120"))
    except ValueError:
        value = 120.0
    return max(5.0, min(600.0, value))


@contextmanager
def bind(tools: list[Declared], workspace: str | None = None) -> Iterator[None]:
    """This run's client tools (none: nothing is bound and nothing changes)."""
    token = _bound.set(Binding({t.name: t for t in tools}, workspace) if tools else None)
    try:
        yield
    finally:
        _bound.reset(token)


def _declared(tool_name: str) -> Declared | None:
    binding = _bound.get()
    if binding is None or not tool_name.startswith(PREFIX):
        return None
    return binding.tools.get(tool_name[len(PREFIX) :])


def is_bound(tool_name: str) -> bool:
    return _declared(tool_name) is not None


def names() -> set[str]:
    binding = _bound.get()
    return {PREFIX + name for name in binding.tools} if binding else set()


def read_only(tool_name: str) -> bool:
    declared = _declared(tool_name)
    return bool(declared and declared.read_only)


def workspace_label() -> str | None:
    binding = _bound.get()
    return binding.workspace if binding else None


def schemas() -> list[dict]:
    binding = _bound.get()
    if binding is None:
        return []
    return [
        {
            "name": PREFIX + t.name,
            "description": f"{t.description} (Runs on the person's own machine, in their client.)",
            "input_schema": t.input_schema,
        }
        for t in binding.tools.values()
    ]


@dataclass
class _Pending:
    user_id: str
    session_id: str
    future: asyncio.Future
    created: float


class Broker:
    def __init__(self) -> None:
        self._pending: dict[str, _Pending] = {}
        self._answered: OrderedDict[str, str] = OrderedDict()

    def open(self, user_id: str, session_id: str) -> tuple[str, asyncio.Future]:
        if len(self._pending) >= MAX_PENDING:
            raise RuntimeError("Too many client tool calls are waiting")
        call_id = uuid.uuid4().hex
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[call_id] = _Pending(user_id, session_id, future, time.time())
        return call_id, future

    def resolve(self, user_id: str, call_id: str, output: str, is_error: bool) -> str:
        """``ok``, ``answered`` (this owner answered it before) or ``unknown`` (no such
        call of this owner's: another person's id reads exactly like a missing one)."""
        pending = self._pending.get(call_id)
        if pending is None or pending.user_id != user_id:
            return "answered" if self._answered.get(call_id) == user_id else "unknown"
        if pending.future.done():
            return "answered"
        pending.future.set_result({"output": output, "is_error": is_error})
        self._remember(call_id, user_id)
        return "ok"

    def close(self, call_id: str) -> None:
        pending = self._pending.pop(call_id, None)
        if pending is not None and not pending.future.done():
            pending.future.cancel()

    def _remember(self, call_id: str, user_id: str) -> None:
        self._answered[call_id] = user_id
        while len(self._answered) > _ANSWERED_KEPT:
            self._answered.popitem(last=False)


broker = Broker()


async def call(tool_name: str, arguments: dict) -> dict:
    """Send one call to the client and wait for its answer (bounded)."""
    from agents import events
    from security.approvals import current_approvals
    from security.auth import current_user_id

    declared = _declared(tool_name)
    approvals = current_approvals()
    owner = current_user_id() or ""
    if declared is None or approvals is None or not approvals.interactive or not owner:
        return {"success": False, "error": "This client tool is not available in this run"}
    try:
        call_id, future = broker.open(owner, approvals.session_id)
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}
    try:
        await events.emit(
            "client_tool_call",
            {"call_id": call_id, "name": declared.name, "input": arguments},
        )
        answer = await asyncio.wait_for(future, timeout_seconds())
    except TimeoutError:
        return {
            "success": False,
            "error": "The client did not answer this tool call in time",
            "code": "client_timeout",
        }
    finally:
        broker.close(call_id)
    if answer["is_error"]:
        return {"success": False, "error": answer["output"] or "The client reported an error"}
    return {"success": True, "output": answer["output"]}
