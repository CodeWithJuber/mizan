"""Structured agent activity events (tool calls, todos, approvals) for live UIs.

A transport that can deliver structured frames binds a sink for one run;
agents emit through it. Runs without a sink (REST, scheduler, queue) emit
nothing, so events never reach a connection that did not ask for them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from security.satr import MARKER, SECRET_KEY, cover_text

logger = logging.getLogger("mizan.events")

EventSink = Callable[[str, dict], Awaitable[None]]

_sink: ContextVar[EventSink | None] = ContextVar("mizan_agent_event_sink", default=None)

# Frames stay well below the transport's per-event limit.
MAX_EVENT_BYTES = 96 * 1024
MAX_TEXT_CHARS = 32 * 1024
# An event over MAX_EVENT_BYTES has its text halved down to this before each of its
# values is summarised in SUMMARY_CHARS, halved down to MIN_SUMMARY_CHARS.
MIN_TEXT_CHARS = 1024
SUMMARY_CHARS = 4000
MIN_SUMMARY_CHARS = 250
# What was cut, as an event carries it (``fit``'s ``cuts_key``): counted inside the
# event's own size, merged by place until it is this short.
MAX_CUTS = 50
MAX_CUT_BYTES = 8 * 1024
# Satr covers a long text only up to its cut plus this margin, never its whole length:
# a secret that starts before the cut ends inside it. The longest text one Satr pattern
# matches is a JWT's three parts of up to 4,096 characters; a private key whose end is
# past the margin is covered to the margin's end.
COVER_MARGIN = 16 * 1024
LONGEST_MATCH = 3 * 4096 + 64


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


Memo = dict[int, tuple[str, int, str]]


def _covered(value: str, size: int, memo: Memo | None) -> tuple[str, int, int]:
    """Satr's cover of the first ``size`` characters of ``value`` (once per value for one
    ``fit``), how many of its characters are settled, as covering the whole value gives
    them, and how many characters of the value it leaves out. Settled: a covered
    character stands for one at most as far into the value as its own place plus every
    character covered before it, and only the last LONGEST_MATCH characters Satr read
    can be covered otherwise than in the whole value."""
    kept = memo.get(id(value)) if memo is not None else None
    if kept is None or kept[0] is not value or kept[1] < min(size, len(value)):
        covered: str = cover_text(value[:size])
        kept = (value, min(size, len(value)), covered)
        if memo is not None:
            memo[id(value)] = kept
    _, read, text = kept
    if read >= len(value):
        return text, len(text), 0
    # Every character not in the text as written was covered (a marker that was in the
    # value as written counts as covered too, so this never says too few).
    written = len(text) - sum(len(marker.group(0)) for marker in MARKER.finditer(text))
    return text, max(0, read - LONGEST_MATCH - (read - written)), len(value) - read


def _cut_at(text: str, limit: int, *, whole_marker: bool = True) -> int:
    """Where ``text`` is cut at ``limit``: a marker the cut would split is kept whole
    (it reads as covered), or with ``whole_marker`` false left out."""
    end = min(limit, len(text))
    for marker in MARKER.finditer(text, max(0, end - 64), end + 64):
        if marker.start() < end < marker.end():
            kept: int = marker.end() if whole_marker else marker.start()
            return kept
    return end


def bounded(
    value: Any,
    depth: int = 0,
    *,
    limit: int = MAX_TEXT_CHARS,
    cuts: list[dict] | None = None,
    at: str = "",
    memo: Memo | None = None,
) -> Any:
    """JSON-safe copy with secret-looking keys redacted, secrets inside text covered
    (Satr: a long text only to its cut plus COVER_MARGIN, what is shown being what
    covering it whole shows) and text longer than ``limit`` trimmed. ``cuts``, when
    given, gets one ``{"at": place, "more": characters not shown}`` for each place
    something was left out (``input.code``, ``input.items[3]``), so a page can say so
    rather than cut silently. ``memo`` keeps each text's covered start across ``fit``'s
    attempts. The display path only: tool results reach the model, history and memory
    covered whole (``_execute_tool_safe``)."""

    def cut(more: int) -> None:
        if cuts is not None and more > 0:
            cuts.append({"at": at, "more": more})

    def inner(item: Any, place: str) -> Any:
        return bounded(item, depth + 1, limit=limit, cuts=cuts, at=place, memo=memo)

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
        # command) is covered too, not only a value under a secret-named key; covered
        # before the cut, to the cut plus COVER_MARGIN, so one the cut would split never
        # shows its start and a value of megabytes costs no more than its start.
        size = limit + COVER_MARGIN
        text, settled, rest = _covered(value, size, memo)
        end = _cut_at(text, limit)
        if end > settled:
            # Secrets covered before the cut brought it near the end of what Satr read:
            # read further once, and show no more than is settled.
            text, settled, rest = _covered(value, end + size - settled + COVER_MARGIN, memo)
            end = _cut_at(text, limit)
            if end > settled:
                end = _cut_at(text, settled, whole_marker=False)
        if end >= len(text) and not rest:
            return text
        # The rest past what Satr read is counted as written.
        cut(len(text) - end + rest)
        return text[:end] + "…"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = str(value)
    cut(len(text) - 2000)
    return text[:2000]


def _bytes(data: Any) -> int:
    return len(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))


def fit(payload: dict, *, cuts_key: str | None = None) -> tuple[dict, list[dict]]:
    """``payload`` as one event carries it, and what was left out of it (``bounded``'s
    ``cuts``, merged by ``_compact``). With ``cuts_key`` the event carries that list
    under it, and the list counts in its size: the event returned is never over
    MAX_EVENT_BYTES. An event too large keeps its shape with its text cut shorter
    (halved, down to MIN_TEXT_CHARS), so its ids and fields arrive as they are; past
    that each long value is summarised (in SUMMARY_CHARS, halved down to
    MIN_SUMMARY_CHARS) and a short one, structured or not, kept as it is."""

    def event(data: dict, cuts: list[dict]) -> dict:
        return {**data, cuts_key: cuts} if cuts_key and cuts else data

    memo: Memo = {}
    limit = MAX_TEXT_CHARS
    while True:
        found: list[dict] = []
        data = bounded(payload, limit=limit, cuts=found, memo=memo)
        cuts = _compact(found)
        if _bytes(event(data, cuts)) <= MAX_EVENT_BYTES:
            return event(data, cuts), cuts
        if limit <= MIN_TEXT_CHARS:
            break
        limit = max(MIN_TEXT_CHARS, limit // 2)
    room = SUMMARY_CHARS
    while True:
        summary, left = _summarised(data, found, room)
        if _bytes(event(summary, left)) <= MAX_EVENT_BYTES:
            return event(summary, left), left
        if room <= MIN_SUMMARY_CHARS:
            break
        room = max(MIN_SUMMARY_CHARS, room // 2)
    # Only an event of very many fields: the first ones that fit, the rest counted.
    kept: dict = {}
    size = 2 + MAX_CUT_BYTES + 64
    dropped = 0
    for key, item in summary.items():
        piece = _bytes({key: item})
        if size + piece <= MAX_EVENT_BYTES:
            kept[key] = item
            size += piece
        else:
            dropped += _length(item)
    still: list[dict] = []
    for cut in left:
        if cut["at"] and _steps(cut["at"])[0] in kept:
            still.append(cut)
        else:
            dropped += cut["more"]
    left = _compact([*still, {"at": "", "more": dropped}] if dropped else still)
    return event(kept, left), left


def _summarised(data: dict, cuts: list[dict], room: int) -> tuple[dict, list[dict]]:
    """``data`` with each value longer than ``room`` (as JSON) summarised, and what was
    cut, one count per summarised field. A short value arrives as it is, structured or
    not (an id, the tool, the scope the card reads where and undo from)."""
    summary: dict = {}
    left: list[dict] = [cut for cut in cuts if not cut["at"]]
    for key, item in data.items():
        inside = [cut for cut in cuts if cut["at"] and _under(cut["at"], key)]
        if _length(item) <= room:
            summary[key] = item
            left.extend(inside)
            continue
        summary[key] = summarize(item, room)
        more = sum(cut["more"] for cut in inside) + max(0, _length(item) - room)
        if more:
            left.append({"at": key, "more": more})
    return summary, _compact(left)


_HEAD = re.compile(r"[^.\[]*")
_STEP = re.compile(r"\.[^.\[]*|\[\d+\]")


def _steps(at: str) -> list[str]:
    """``input.children[3].text`` → ``input``, ``.children``, ``[3]``, ``.text``: the
    first steps joined are always the start of the place (a name holding ``[`` ends the
    steps there)."""
    head = _HEAD.match(at)
    steps = [head.group(0) if head else ""]
    place = len(steps[0])
    while place < len(at):
        step = _STEP.match(at, place)
        if step is None:
            steps.append(at[place:])
            break
        steps.append(step.group(0))
        place = step.end()
    return steps


def _merged(cuts: list[dict], depth: int) -> list[dict]:
    """Cuts summed per place, each place cut to its first ``depth`` steps."""
    merged: dict[str, int] = {}
    for cut in cuts:
        at = "".join(_steps(cut["at"])[:depth])
        merged[at] = merged.get(at, 0) + cut["more"]
    return [{"at": at, "more": more} for at, more in merged.items()]


def _compact(cuts: list[dict]) -> list[dict]:
    """What was cut, short enough to travel with its event: the places as they are when
    there are few; else merged to shallower places (``input.children``) until at most
    MAX_CUTS of them in MAX_CUT_BYTES; past even one per field, the first ones and the
    rest as one count at ``""``. No cut character goes uncounted."""
    if not cuts:
        return []
    deepest = max(len(_steps(cut["at"])) for cut in cuts)
    for depth in range(deepest, 0, -1):
        merged = _merged(cuts, depth)
        if len(merged) <= MAX_CUTS and _bytes(merged) <= MAX_CUT_BYTES:
            return merged
    named: list[dict] = []
    rest = 0
    size = 64
    for cut in merged:
        piece = _bytes(cut) + 2
        if cut["at"] and len(named) < MAX_CUTS - 1 and size + piece <= MAX_CUT_BYTES:
            named.append(cut)
            size += piece
        else:
            rest += cut["more"]
    return [*named, {"at": "", "more": rest}] if rest else named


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
    data, _cuts = fit(payload, cuts_key=cuts_key)
    try:
        await sink(kind, data)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - an activity frame must not fail a tool
        logger.debug("Agent activity event %s was not delivered", kind, exc_info=True)
