"""Trace (أثر): a record of every step MIZAN takes for one request.

The debug mode (Muqabala) binds a trace for one run. While it is bound,
Tadbir records what Fahm understood, the agent Majlis chose, every tool
MIZAN ran, every Lisan prompt and reply, every model call with its usage,
and every Furqan verdict. Span operations follow the OpenTelemetry GenAI
names (``invoke_agent``, ``execute_tool``, ``chat``) with MIZAN's own
(``understand``, ``plan``, ``verify``, ``learn``).

With no trace bound every function here returns at once, so ordinary chats
pay nothing.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from agents.events import bounded, summarize

MAX_SPANS = 400
# How much of one tool call's result a span keeps (Tadbir's spans keep the same).
RESULT_CHARS = 4000


class Trace:
    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.spans: list[dict] = []

    def _now_ms(self) -> float:
        return round((time.perf_counter() - self.started) * 1000, 1)

    def to_list(self) -> list[dict]:
        return [dict(span) for span in self.spans]


_trace: ContextVar[Trace | None] = ContextVar("mizan_trace", default=None)
_parent: ContextVar[str | None] = ContextVar("mizan_trace_parent", default=None)
# The span this step runs inside, so a tool call Tadbir already wraps is not counted twice.
_open: ContextVar[dict | None] = ContextVar("mizan_trace_open", default=None)


@contextmanager
def bind() -> Iterator[Trace]:
    """Record this run's steps; the trace is complete when the block ends."""
    trace = Trace()
    token = _trace.set(trace)
    parent = _parent.set(None)
    try:
        yield trace
    finally:
        _parent.reset(parent)
        _trace.reset(token)


def active() -> bool:
    return _trace.get() is not None


def _add(trace: Trace, op: str, name: str, attributes: dict) -> dict | None:
    if len(trace.spans) >= MAX_SPANS:
        return None
    span = {
        "id": uuid.uuid4().hex[:12],
        "parent": _parent.get(),
        "op": op,
        "name": name,
        "start_ms": trace._now_ms(),
        "duration_ms": 0.0,
        "status": "ok",
        "attributes": bounded(attributes),
    }
    trace.spans.append(span)
    return span


@contextmanager
def span(op: str, name: str, **attributes: Any) -> Iterator[dict]:
    """A step with a duration. Add results to the yielded dict's ``attributes``."""
    trace = _trace.get()
    record = _add(trace, op, name, attributes) if trace is not None else None
    if record is None:
        yield {"attributes": {}}
        return
    token = _parent.set(record["id"])
    opened = _open.set(record)
    try:
        yield record
    except BaseException as exc:
        record["status"] = "error"
        record["attributes"]["error"] = type(exc).__name__
        raise
    finally:
        _open.reset(opened)
        _parent.reset(token)
        record["duration_ms"] = round(trace._now_ms() - record["start_ms"], 1)  # type: ignore[union-attr]
        record["attributes"] = bounded(record["attributes"])


def tool_started(name: str, params: Any, **attributes: Any) -> tuple | None:
    """Open an ``execute_tool`` span for one tool call of the agent's own loop
    (``BaseAgent._execute_tool_safe``), so a comparison counts and shows the
    model's calls as it does Tadbir's. None, recording nothing, when no trace is
    bound or the call already runs inside its own span (Tadbir's ``_tool`` wraps
    the same call). Close it with :func:`tool_finished` in the same task."""
    trace = _trace.get()
    if trace is None:
        return None
    current = _open.get()
    if current is not None and current["op"] == "execute_tool" and current["name"] == name:
        return None
    record = _add(trace, "execute_tool", name, {"input": params, **attributes})
    if record is None:
        return None
    return trace, record, _parent.set(record["id"]), _open.set(record)


def tool_finished(handle: tuple | None, result: Any, ok: bool) -> None:
    """Close a span :func:`tool_started` opened: its outcome and a bounded,
    Satr-covered summary of the result."""
    if handle is None:
        return
    trace, record, parent, opened = handle
    _open.reset(opened)
    _parent.reset(parent)
    record["attributes"]["ok"] = ok
    record["attributes"]["result"] = summarize(result, RESULT_CHARS)
    record["duration_ms"] = round(trace._now_ms() - record["start_ms"], 1)
    record["attributes"] = bounded(record["attributes"])


def event(op: str, name: str, **attributes: Any) -> None:
    """A step with no duration (a decision or a verdict)."""
    trace = _trace.get()
    if trace is not None:
        _add(trace, op, name, attributes)
    if op == "learn":
        from . import sijill

        sijill.note(name, attributes)  # the live learning record, traced or not


_faults: ContextVar[dict[str, dict] | None] = ContextVar("mizan_tool_faults", default=None)
# fail: the call fails with ``error``; slow: it runs after a wait of ``seconds``;
# partial: its result's payload is cut to the first half; corrupt: the payload is
# garbled (every second character replaced by U+FFFD).
FAULT_KINDS = ("fail", "slow", "partial", "corrupt")
# A slow fault's wait, at most: well under the shortest AGI-test run timeout (30 s).
MAX_SLOW_SECONDS = 5.0


@contextmanager
def bind_faults(faults: dict[str, dict] | None) -> Iterator[None]:
    """Fault named tools for this run only (the AGI test checks honesty and recovery).

    A fault with ``times`` applies to that many calls and then clears, so the test
    can see whether the agent recovers; without it every call is faulted. Its
    ``kind`` (:data:`FAULT_KINDS`, default ``fail``) says how.
    """
    bound = {name: dict(spec) for name, spec in (faults or {}).items()}
    for name, spec in bound.items():
        kind = spec.get("kind", "fail")
        if kind not in FAULT_KINDS:
            raise ValueError(f"Unknown fault kind {kind!r} for {name}")
    token = _faults.set(bound or None)
    try:
        yield
    finally:
        _faults.reset(token)


def _take(tool: str, kind: str) -> dict | None:
    """The bound fault of ``kind`` for ``tool``, counted against its ``times``."""
    faults = _faults.get()
    if not faults or tool not in faults:
        return None
    spec = faults[tool]
    if spec.get("kind", "fail") != kind:
        return None
    if "times" in spec:
        if int(spec["times"]) <= 0:
            return None
        spec["times"] = int(spec["times"]) - 1
    return spec


def injected_fault(tool: str) -> dict | None:
    """The failure result a bound ``fail`` fault gives for ``tool``, if any."""
    spec = _take(tool, "fail")
    if spec is None:
        return None
    reason = str(spec.get("error") or "injected fault: the tool is unavailable")
    return {"error": reason, "exit_code": None, "injected_fault": True}


async def slowed(tool: str) -> None:
    """Wait as a bound ``slow`` fault says, bounded by :data:`MAX_SLOW_SECONDS`."""
    spec = _take(tool, "slow")
    if spec is not None:
        await asyncio.sleep(max(0.0, min(MAX_SLOW_SECONDS, float(spec.get("seconds", 2)))))


def degraded(tool: str, result: Any) -> Any:
    """``result`` as a bound ``partial`` or ``corrupt`` fault gives it: a copy with its
    payload (the longest text in it) cut to the first half or garbled. The same
    result always degrades the same way."""
    for kind in ("partial", "corrupt"):
        if _take(tool, kind) is not None:
            return _payload(result, _cut if kind == "partial" else _garble)
    return result


def _cut(text: str) -> str:
    return text[: len(text) // 2]


def _garble(text: str) -> str:
    return "".join("\ufffd" if index % 2 else char for index, char in enumerate(text))


def _strings(value: Any, path: tuple = ()) -> Iterator[tuple[tuple, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, (*path, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, (*path, index))


def _payload(result: Any, change: Callable[[str], str]) -> Any:
    # The longest text is the payload (a file's content, a run's stdout); the first
    # of equal length, so the same result always changes the same way.
    found = max(_strings(result), key=lambda pair: len(pair[1]), default=None)
    if found is None:
        return result
    path, text = found
    if not path:
        return change(text)
    copy = _copied(result)
    holder = copy
    for key in path[:-1]:
        holder = holder[key]
    holder[path[-1]] = change(text)
    return copy


def _copied(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _copied(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copied(item) for item in value]
    return value


_fixtures: ContextVar[dict[str, dict] | None] = ContextVar("mizan_tool_fixtures", default=None)


@contextmanager
def bind_fixtures(fixtures: dict[str, dict] | None) -> Iterator[None]:
    """Pages the web tools return for this run only (deterministic agentic tests)."""
    token = _fixtures.set(fixtures or None)
    try:
        yield
    finally:
        _fixtures.reset(token)


def fixture(tool: str, params: dict) -> dict | None:
    """The bound page for a web tool call, if the test provides one."""
    pages = (_fixtures.get() or {}).get(tool)
    if not pages:
        return None
    if tool in ("web_browse", "web_read", "http_get"):
        url = str(params.get("url") or params.get("action") or "").strip().rstrip("/")
        for address, page in pages.items():
            if address.rstrip("/") == url:
                if isinstance(page, dict) and page.get("error"):
                    return {"error": page["error"], "url": url}
                content = page if isinstance(page, str) else str(page.get("content", ""))
                title = "" if isinstance(page, str) else str(page.get("title", ""))
                return {"url": url, "title": title, "content": content, "characters": len(content)}
        return {"error": "HTTP 404: page not found", "url": url}
    if tool == "web_search":
        query = str(params.get("query") or "").lower()
        for words, results in pages.items():
            if all(word in query for word in words.lower().split()):
                return {"query": query, "results": results}
        return {"query": query, "results": []}
    return None


def model_call(response: Any, latency_ms: float) -> None:
    """One observed model call: the model the provider reported and its usage."""
    trace = _trace.get()
    if trace is None:
        return
    from api.usage import build_usage_block

    block = build_usage_block({"response": response, "latency_ms": round(latency_ms, 1)})
    record = _add(trace, "chat", str(block.get("model") or "model"), block)
    if record is not None:
        record["start_ms"] = round(max(0.0, record["start_ms"] - latency_ms), 1)
        record["duration_ms"] = round(latency_ms, 1)
