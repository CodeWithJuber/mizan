"""Per-chat connector switches: which of a person's connectors one chat may use.

A chat starts with every connector of its owner on: what the person connected and
trusts (today's behaviour). The person may switch a connector off for one chat
(the composer's "+" menu, ``PUT /api/chat/{id}/connectors``). Kept per owner in
``private/<sha256(owner)>/chat_connectors.json`` as the connector ids each chat has
switched OFF, so a connector added later is on everywhere until switched off.
Only ids are kept: no names, no words of the chat.

A run binds its chat (``bind_run`` in ``BaseAgent.execute``); a nested run that
names no chat (a sub-agent, a delegate) keeps its parent's, so a switched-off
connector is not reachable through one. While bound, a switched-off connector's
tools are not offered (``connectors.tools.user_tool_schemas``, and with it the
model loop, Tadbir's Amal and tool discovery) and a call to one anyway is refused
with ``connector_off`` before any approval is asked (``refusal``).

A store that exists but cannot be read fails closed: every connector is off in a
bound chat until the person saves a choice again (the bad file is kept aside as
``chat_connectors.json.bad-<UTC time>``), so a fault never switches back on what
the person switched off. Mahw drops a chat's entry (``forget_chat``).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import threading
import uuid
from collections.abc import Iterator
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_CHATS = 5000
FILE = "chat_connectors.json"
_LOCK = threading.RLock()
# path → ((mtime_ns, size), chats | None for unreadable)
_cache: dict[str, tuple[tuple[int, int], dict[str, dict] | None]] = {}
_bound: ContextVar[tuple[str, str] | None] = ContextVar("connector_chat", default=None)


class UnknownConnector(ValueError):
    """An id in the set that is not one of the person's connectors."""

    code = "unknown_connector"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _path(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    return root / hashlib.sha256(owner.encode()).hexdigest() / FILE


def _parse(text: str) -> dict[str, dict] | None:
    try:
        data = json.loads(text)
    except ValueError:
        return None
    chats = data.get("chats") if isinstance(data, dict) else None
    if not isinstance(chats, dict):
        return None
    kept: dict[str, dict] = {}
    for chat, entry in chats.items():
        off = entry.get("off") if isinstance(entry, dict) else None
        if not isinstance(off, list) or not all(isinstance(item, str) for item in off):
            return None
        kept[str(chat)] = {"off": list(off), "updated": str(entry.get("updated") or "")}
    return kept


def _read(owner: str) -> dict[str, dict] | None:
    """The owner's chats ({} when nothing was saved; None when the file is unreadable)."""
    path = _path(owner)
    try:
        info = path.stat()
    except OSError:
        return {}
    stamp, key = (info.st_mtime_ns, info.st_size), str(path)
    hit = _cache.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    try:
        chats = _parse(path.read_text())
    except OSError:
        chats = None
    if len(_cache) > 2000:
        _cache.clear()
    _cache[key] = (stamp, chats)
    return chats


def _write(owner: str, chats: dict[str, dict]) -> None:
    path = _path(owner)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.parent / f".{uuid.uuid4().hex}.tmp"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump({"chats": chats}, handle)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
        _cache.pop(str(path), None)


def invalidate() -> None:
    with _LOCK:
        _cache.clear()


def readable(owner: str) -> bool:
    return _read(owner) is not None


def off(owner: str, chat_id: str) -> set[str] | None:
    """The connector ids switched off in this chat; None when the store is unreadable
    (read as: every connector off)."""
    with _LOCK:
        chats = _read(owner)
    if chats is None:
        return None
    return set((chats.get(chat_id) or {}).get("off") or [])


def set_off(owner: str, chat_id: str, ids: set[str]) -> None:
    """Replace the set switched off in this chat (ids already checked by the caller)."""
    with _LOCK:
        chats = _read(owner)
        if chats is None:
            # The person chose again: the unreadable file is kept aside, never lost.
            path = _path(owner)
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            with contextlib.suppress(OSError):
                path.replace(path.with_name(f"{FILE}.bad-{stamp}"))
            chats = {}
        chats = dict(chats)
        if ids:
            chats[chat_id] = {"off": sorted(ids), "updated": _now()}
        else:
            chats.pop(chat_id, None)
        if len(chats) > MAX_CHATS:
            oldest = sorted(chats, key=lambda chat: chats[chat].get("updated") or "")
            for chat in oldest[: len(chats) - MAX_CHATS]:
                chats.pop(chat, None)
        _write(owner, chats)


def forget_chat(owner: str, chat_id: str) -> int:
    """Mahw: the chat's switches go with it. Returns 1 when there were any."""
    with _LOCK:
        chats = _read(owner)
        if not chats or chat_id not in chats:
            return 0
        rest = {chat: entry for chat, entry in chats.items() if chat != chat_id}
        _write(owner, rest)
        return 1


# ── the chat a run works in ──────────────────────────────────────────────


def bind_run(owner: str, chat_id: str | None) -> Token | None:
    """Bind the run's chat; a run that names none keeps the chat it runs in (None)."""
    if not owner or not chat_id:
        return None
    return _bound.set((owner, chat_id))


def reset(token: Token | None) -> None:
    if token is not None:
        _bound.reset(token)


@contextlib.contextmanager
def bound(owner: str, chat_id: str) -> Iterator[None]:
    token = bind_run(owner, chat_id)
    try:
        yield
    finally:
        reset(token)


def current() -> tuple[str, str] | None:
    return _bound.get()


def is_off(owner: str, server_id: str) -> bool:
    """Whether the bound chat has this owner's connector switched off."""
    chat = _bound.get()
    if chat is None or chat[0] != owner:
        return False
    switched = off(owner, chat[1])
    return switched is None or server_id in switched


def refusal(owner: str, tool_name: str) -> dict[str, Any] | None:
    """The typed refusal for a call to a switched-off connector's tool, else None."""
    if not tool_name.startswith("mcp__") or _bound.get() is None:
        return None
    from connectors.manager import resolve_tool

    resolved = resolve_tool(owner, tool_name)
    if resolved is None or not is_off(owner, str(resolved[0].get("id") or "")):
        return None
    name = str(resolved[0].get("name") or "")
    return {
        "error": f"{name} is switched off in this chat. Turn it on in the chat's connectors "
        "menu to use it here.",
        "code": "connector_off",
        "connector": name,
    }


# ── what the routes show and save ────────────────────────────────────────


def _row(server: dict, on: bool) -> dict:
    from connectors import store
    from connectors.manager import offered

    tools = [
        tool
        for tool in server.get("tools") or []
        if not tool.get("held") and store.policy(server, str(tool.get("name") or "")) != "never"
    ]
    return {
        "id": server.get("id"),
        "name": server.get("name"),
        "transport": server.get("transport"),
        "status": server.get("status") or "disconnected",
        "enabled": bool(server.get("enabled", True)),
        "usable": bool(offered(server)),
        "tools": len(tools),
        "on": on,
    }


def listing(owner: str, chat_id: str, limit: int = 50, offset: int = 0) -> dict:
    """The person's connectors with on/off for this chat (a summary, no configuration)."""
    from connectors import store

    servers = store.list_servers(owner)
    switched = off(owner, chat_id)
    rows = [
        _row(server, switched is not None and server.get("id") not in switched)
        for server in servers
    ]
    return {
        "session_id": chat_id,
        "readable": switched is not None,
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "connectors": rows[offset : offset + limit],
    }


def replace(owner: str, chat_id: str, ids: list[str]) -> None:
    """Save the complete set switched off in this chat; any id not the person's own
    connector is refused (``UnknownConnector``) and nothing changes."""
    from connectors import store

    own = {str(server.get("id")) for server in store.list_servers(owner)}
    wanted = set(ids)
    if wanted - own:
        raise UnknownConnector("Each connector must be one of yours")
    set_off(owner, chat_id, wanted)
