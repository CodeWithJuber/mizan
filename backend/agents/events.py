"""Structured agent activity events (tool calls, todos, approvals) for live UIs.

A transport that can deliver structured frames binds a sink for one run;
agents emit through it. Runs without a sink (REST, scheduler, queue) emit
nothing, so events never reach a connection that did not ask for them.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from security.satr import SECRET_KEY, cover_text

logger = logging.getLogger("mizan.events")

EventSink = Callable[[str, dict], Awaitable[None]]

_sink: ContextVar[EventSink | None] = ContextVar("mizan_agent_event_sink", default=None)

# Frames stay well below the transport's per-event limit.
MAX_EVENT_BYTES = 96 * 1024
MAX_TEXT_CHARS = 32 * 1024
# An event over MAX_EVENT_BYTES has its text halved down to this before each of its
# values is summarised in SUMMARY_CHARS.
MIN_TEXT_CHARS = 1024
SUMMARY_CHARS = 4000


@contextmanager
def bind_event_sink(sink: EventSink | None) -> Iterator[None]:
    token = _sink.set(sink)
    try:
        yield
    finally:
        _sink.reset(token)


def has_event_sink() -> bool:
    return _sink.get() is not None


def current_sink() -> EventSink | None:
    """The run's sink, for work that continues in another task (a connector's
    progress or question arrives there) to bind again with ``bind_event_sink``."""
    return _sink.get()


def _length(value: Any) -> int:
    """Characters ``value`` takes as JSON text: what a cut leaves out of it."""
    try:
        return len(json.dumps(value, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return len(str(value))


def bounded(
    value: Any,
    depth: int = 0,
    *,
    limit: int = MAX_TEXT_CHARS,
    cuts: list[dict] | None = None,
    at: str = "",
) -> Any:
    """JSON-safe copy with secret-looking keys redacted, secrets inside text covered
    (Satr) and text longer than ``limit`` trimmed. ``cuts``, when given, gets one
    ``{"at": place, "more": characters not shown}`` for each place something was left
    out (``input.code``, ``input.items[3]``), so a page can say so rather than cut
    silently."""

    def cut(more: int) -> None:
        if cuts is not None and more > 0:
            cuts.append({"at": at, "more": more})

    def inner(item: Any, place: str) -> Any:
        return bounded(item, depth + 1, limit=limit, cuts=cuts, at=place)

    if depth > 6:
        cut(_length(value))
        return "…"
    if isinstance(value, dict):
        entries = list(value.items())
        if len(entries) > 100:
            cut(_length({str(key): item for key, item in entries[100:]}))
        shown: dict = {}
        for key, item in entries[:100]:
            name = str(key)[:80]
            shown[name] = (
                "[redacted]"
                if SECRET_KEY.search(str(key))
                else inner(item, f"{at}.{name}" if at else name)
            )
        return shown
    if isinstance(value, (list, tuple)):
        listed = list(value)
        items = [inner(item, f"{at}[{index}]") for index, item in enumerate(listed[:200])]
        if len(listed) > 200:
            cut(_length(listed[200:]))
            items.append("…")
        return items
    if isinstance(value, str):
        # Satr: a credential inside a value (``curl -H "Authorization: Bearer …"`` in a
        # command) is covered too, not only a value under a secret-named key.
        if len(value) > limit:
            cut(len(value) - limit)
            value = value[:limit] + "…"
        return cover_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value)
    cut(len(text) - 2000)
    return text[:2000]


def _bytes(data: Any) -> int:
    return len(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))


def fit(payload: dict) -> tuple[dict, list[dict]]:
    """``payload`` as one event carries it, and what was left out of it (``bounded``'s
    ``cuts``). An event still over MAX_EVENT_BYTES keeps its shape with its text cut
    shorter (halved, down to MIN_TEXT_CHARS), so its ids and fields arrive as they are;
    only past that is each value summarised, short plain values kept."""
    limit = MAX_TEXT_CHARS
    while True:
        cuts: list[dict] = []
        data = bounded(payload, limit=limit, cuts=cuts)
        if _bytes(data) <= MAX_EVENT_BYTES:
            return data, cuts
        if limit <= MIN_TEXT_CHARS:
            break
        limit = max(MIN_TEXT_CHARS, limit // 2)
    summary: dict = {}
    left: list[dict] = []
    for key, item in data.items():
        if not isinstance(item, (dict, list)) and _length(item) <= SUMMARY_CHARS:
            summary[key] = item
            left.extend(cut for cut in cuts if cut["at"] == key)
            continue
        summary[key] = summarize(item, SUMMARY_CHARS)
        inside = sum(cut["more"] for cut in cuts if _under(cut["at"], key))
        more = inside + max(0, _length(item) - SUMMARY_CHARS)
        if more:
            left.append({"at": key, "more": more})
    return summary, left


def _under(at: str, place: str) -> bool:
    return at == place or at.startswith((f"{place}.", f"{place}["))


def summarize(value: Any, limit: int = 2000) -> str:
    try:
        text = json.dumps(bounded(value), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


async def emit(kind: str, payload: dict, *, cuts_key: str | None = None) -> None:
    """Deliver one event to the bound sink; delivery failures stop the run. With
    ``cuts_key``, what ``fit`` left out of the payload is sent under that key, so the
    page can say so (an approval card: nothing approved unseen)."""
    sink = _sink.get()
    if sink is None:
        return
    data, cuts = fit(payload)
    if cuts_key and cuts:
        data[cuts_key] = cuts
    try:
        await sink(kind, data)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - an activity frame must not fail a tool
        logger.debug("Agent activity event %s was not delivered", kind, exc_info=True)
