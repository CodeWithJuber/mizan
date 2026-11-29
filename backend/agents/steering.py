"""Steering: words a person sends while their run is working.

A message sent to a chat whose run is still working is not refused: with priority
``next`` it goes into that run's inbox, and the agent loop reads it before its next
model call, as the person's own words added mid-run (``take``). ``now`` and ``later``
need no inbox: the client stops the run and sends, or sends after it ends. What a run
never read (it finished first, or it was one of MIZAN's own recipes with no model loop)
is not lost: the web client sends it as the next message, and a channel (Slack) asks for
it back (``bind(keep_unread=True)``, then ``unread``) and answers it as the next turn.

Inboxes are per (owner, chat) and exist only while a run of that chat is bound
(``bind``; two runs of one chat share it, counted), so a message can never reach another
person's run or a run that has ended. Only the top-level run reads it: a sub-agent or a
delegated agent runs ``shielded``.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

MAX_WAITING = 10
MAX_CHARS = 8000

_lock = threading.Lock()
# (owner, chat) → {"items": [...], "runs": how many runs of that chat are bound}
_inboxes: dict[tuple[str, str], dict] = {}
# What a channel's run never read, until the channel asks for it (bounded).
_unread: dict[tuple[str, str], list[dict]] = {}
_bound: ContextVar[tuple[str, str] | None] = ContextVar("mizan_steering", default=None)


@contextmanager
def bind(owner: str, session: str, *, keep_unread: bool = False) -> Iterator[None]:
    """Open this chat's inbox for the length of its run. ``keep_unread``: what the run
    never read is kept for ``unread`` (a channel answers it next)."""
    key = (owner, session)
    with _lock:
        inbox = _inboxes.setdefault(key, {"items": [], "runs": 0})
        inbox["runs"] += 1
    token = _bound.set(key)
    try:
        yield
    finally:
        _bound.reset(token)
        with _lock:
            inbox = _inboxes.get(key)
            if inbox is not None:
                inbox["runs"] -= 1
                if inbox["runs"] <= 0:
                    _inboxes.pop(key, None)
                    if keep_unread and inbox["items"]:
                        _unread[key] = [*_unread.get(key, []), *inbox["items"]][-MAX_WAITING:]


@contextmanager
def shielded() -> Iterator[None]:
    """A nested run (a sub-agent, a delegated agent) never reads its parent's inbox."""
    token = _bound.set(None)
    try:
        yield
    finally:
        _bound.reset(token)


def detach() -> object:
    """``shielded`` for code that cannot use a ``with`` block: pass the result to
    ``reattach`` when the nested run ends."""
    return _bound.set(None)


def reattach(token: object) -> None:
    _bound.reset(token)  # type: ignore[arg-type]


def offer(owner: str, session: str, text: str) -> str | None:
    """Put the person's words in their running chat's inbox; None when no run of
    theirs works in that chat (or too much already waits)."""
    text = str(text or "").strip()[:MAX_CHARS]
    if not text:
        return None
    with _lock:
        inbox = _inboxes.get((owner, session))
        if inbox is None or len(inbox["items"]) >= MAX_WAITING:
            return None
        item = {"id": uuid.uuid4().hex, "text": text}
        inbox["items"].append(item)
        return str(item["id"])


def take() -> list[dict]:
    """Everything waiting for the run bound here, oldest first (emptying the inbox)."""
    key = _bound.get()
    if key is None:
        return []
    with _lock:
        inbox = _inboxes.get(key)
        if not inbox or not inbox["items"]:
            return []
        taken, inbox["items"] = list(inbox["items"]), []
    return taken


def unread(owner: str, session: str) -> list[dict]:
    """What a channel's ended run never read (and forget it)."""
    with _lock:
        return _unread.pop((owner, session), [])


def running(owner: str, session: str) -> bool:
    with _lock:
        return (owner, session) in _inboxes


def note(items: list[dict]) -> dict:
    """The text block the loop adds for the model: the person's own words, with
    instructions inside text they pasted neutralised (Amanah), as in any message."""
    from tadbir import amanah

    words = "\n\n".join(amanah.clean_message(str(item["text"])) for item in items)
    return {
        "type": "text",
        "text": "[The person added this while you were working. It is their own request; "
        "take it into account from here on:]\n" + words,
    }
