"""Waqf (وقف, a pause): the kill switch, and a circuit breaker that pulls it.

A pause stops runs and hands the work back to people. Admins pause everything, one
person's runs, one agent (every person's copy of it) or only unattended runs (watchers,
schedules, triggers, the queue); a person pauses their own unattended runs. A paused
run is refused before it starts; one already running stops before its next step or
tool call, without another model call. Only a person lifts a pause, and each pause and
resume is a Sakk receipt.

The breaker pauses an agent by itself when 10 or more of its last 20 runs failed
(an error, not a refusal by a limit or a person), and tells the admins; a person
resumes it after looking. Pauses live in ``$MIZAN_DATA_DIR/waqf.json``.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger("mizan.waqf")

SCOPES = ("all", "user", "agent", "user_agent", "unattended", "own_unattended")
BREAKER_WINDOW = 20
BREAKER_FAILURES = 10
# Ends of a run that are a limit or a person speaking, never the agent failing.
NOT_FAILURES = frozenset(
    {"budget_exhausted", "paused", "cancelled", "task_cancelled", "declined", "rate_limited"}
)

_lock = threading.Lock()
# (file, its mtime) → its pauses: another data directory never reads this one's list.
_cache: tuple[tuple[str, float], list[dict]] | None = None
_outcomes: dict[str, deque[bool]] = {}


class Paused(RuntimeError):
    def __init__(self, pause: dict):
        self.pause = pause
        super().__init__(notice(pause))


def _path() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "waqf.json"


UNREADABLE = {
    "id": "unreadable",
    "scope": "all",
    "target": "",
    "reason": "the pause list cannot be read (an administrator repairs it)",
}


def _read() -> list[dict]:
    """The pauses in force. Anything but a readable list of pauses is UNREADABLE, which
    pauses everything: a broken list must never read as "nothing is paused"."""
    global _cache
    path = _path()
    try:
        stamp = path.stat().st_mtime
    except FileNotFoundError:
        return []
    except Exception:  # noqa: BLE001 - e.g. a permission error: fail closed
        logger.error("[WAQF] %s cannot be read: everything is treated as paused", path)
        return [dict(UNREADABLE)]
    if _cache is not None and _cache[0] == (str(path), stamp):
        return _cache[1]
    try:
        loaded = json.loads(path.read_text())
        if not isinstance(loaded, list) or not all(
            isinstance(item, dict) and item.get("scope") in SCOPES and item.get("id")
            for item in loaded
        ):
            raise ValueError("not a list of pauses")
        pauses = [dict(item) for item in loaded]
    except Exception:  # noqa: BLE001 - any unreadable list pauses everything
        logger.error("[WAQF] %s cannot be read: everything is treated as paused", path)
        return [dict(UNREADABLE)]
    _cache = ((str(path), stamp), pauses)
    return pauses


def readable() -> bool:
    with _lock:
        return not any(item.get("id") == "unreadable" for item in _read())


def _write(pauses: list[dict]) -> None:
    global _cache
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid.uuid4().hex[:8]}.tmp")
    temporary.write_text(json.dumps(pauses, ensure_ascii=False, indent=1))
    os.replace(temporary, path)
    _cache = None


def pauses() -> list[dict]:
    with _lock:
        return [dict(item) for item in _read()]


def forget_owner(owner: str) -> int:
    """Drop the pauses that name a person (their own, or of one of their agents), as
    their account is deleted; how many."""
    with _lock:
        current = _read()
        if any(p.get("id") == "unreadable" for p in current):
            raise ValueError("The pause list cannot be read; an administrator repairs it first")
        mine = [
            p
            for p in current
            if p.get("target") == owner or str(p.get("target", "")).startswith(f"{owner}|")
        ]
        if mine:
            _write([p for p in current if p not in mine])
        return len(mine)


def pause(scope: str, target: str, reason: str, by: str, *, auto: bool = False) -> dict:
    if scope not in SCOPES:
        raise ValueError(f"scope is one of {', '.join(SCOPES)}")
    target = "" if scope in {"all", "unattended"} else str(target or "")[:300]
    if scope != "all" and scope != "unattended" and not target:
        raise ValueError("this scope needs a target")
    item = {
        "id": uuid.uuid4().hex,
        "scope": scope,
        "target": target,
        "reason": " ".join(str(reason or "").split())[:300] or "paused",
        "by": by,
        "auto": auto,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    with _lock:
        current = _read()
        if any(p.get("id") == "unreadable" for p in current):
            # Writing now would replace the broken list and lift what it held.
            raise ValueError("The pause list cannot be read; an administrator repairs it first")
        if any(p["scope"] == scope and p["target"] == target for p in current):
            return next(p for p in current if p["scope"] == scope and p["target"] == target)
        _write([*current, item])
    _receipt(by, "pause", item)
    return item


def resume(pause_id: str, by: str, *, owner_only: str | None = None) -> dict | None:
    """Lift one pause. ``owner_only``: a person may lift only their own pause of their
    unattended runs, or the breaker's pause of their own copy of an agent."""
    with _lock:
        current = list(_read())
        found = next((p for p in current if p.get("id") == pause_id), None)
        if found is None or found.get("id") == "unreadable":
            return None
        if owner_only is not None and not (
            (found["scope"] == "own_unattended" and found["target"] == owner_only)
            or (
                found["scope"] == "user_agent" and str(found["target"]).startswith(f"{owner_only}|")
            )
        ):
            return None
        _write([p for p in current if p.get("id") != pause_id])
        if found["scope"] in {"agent", "user_agent"}:
            _outcomes.pop(found["target"], None)  # the breaker starts again from nothing
    _receipt(by, "resume", found)
    return found


def repair(by: str) -> dict:
    """Replace an unreadable pause list with one pause of everything: nothing runs until
    an administrator has looked and resumes it. Audited like any pause."""
    item = {
        "id": uuid.uuid4().hex,
        "scope": "all",
        "target": "",
        "reason": "the pause list was unreadable and was reset; check it, then resume",
        "by": by,
        "auto": False,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    with _lock:
        _write([item])
    _receipt(by, "repair", item)
    return item


def check(owner: str, agent: str = "", *, unattended: bool = False) -> dict | None:
    """The pause that stops this run, or None."""
    with _lock:
        current = _read()
    for item in current:
        scope, target = item.get("scope"), item.get("target", "")
        if (
            scope == "all"
            or (scope == "user" and target == owner)
            or (scope == "agent" and agent and target == agent)
            or (scope == "user_agent" and agent and target == _pair(owner, agent))
            or (scope == "unattended" and unattended)
            or (scope == "own_unattended" and unattended and target == owner)
        ):
            return dict(item)
    return None


def current(agent: str = "") -> dict | None:
    """The pause that stops the run bound now (its owner, agent, attended or not)."""
    from security.approvals import current_approvals
    from security.auth import current_user_id

    approvals = current_approvals()
    # An unattended run's owner is its approval context's, even where no principal is bound.
    owner = current_user_id() or (approvals.user_id if approvals is not None else "")
    return check(owner, agent, unattended=bool(approvals is not None and approvals.unattended))


def _pair(owner: str, agent: str) -> str:
    return f"{owner}|{agent}"


def notice(item: dict) -> str:
    who = {
        "all": "MIZAN is paused by an administrator",
        "user": "Your runs are paused by an administrator",
        "agent": "This agent is paused",
        "user_agent": "Your copy of this agent is paused: too many of its runs failed",
        "unattended": "Unattended runs are paused by an administrator",
        "own_unattended": "You paused your unattended runs",
    }.get(str(item.get("scope")), "Paused")
    return f"{who}: {item.get('reason', '')}. A person must resume it."


def record_outcome(owner: str, agent: str, failed: bool) -> dict | None:
    """Count one finished run of a person's copy of an agent; pause that copy (only
    that person's) when the breaker trips, and tell them and the admins."""
    if not agent:
        return None
    key = _pair(owner, agent)
    with _lock:
        window = _outcomes.setdefault(key, deque(maxlen=BREAKER_WINDOW))
        window.append(failed)
        failures = sum(window)
        tripped = len(window) == BREAKER_WINDOW and failures >= BREAKER_FAILURES
    if not tripped:
        return None
    item = pause(
        "user_agent",
        key,
        f"circuit breaker: {failures} of its last {BREAKER_WINDOW} runs failed",
        "waqf",
        auto=True,
    )
    try:
        from tadbir import sijill

        words = f"Agent {agent} was paused for {owner or 'a person'}: {item['reason']}"
        sijill.note("waqf", {"detail": words}, owner=sijill.ADMINS)
        if owner:
            sijill.note("waqf", {"detail": words}, owner=owner)
    except Exception:  # noqa: BLE001 - the pause holds even if the note is not written
        logger.warning("[WAQF] the breaker's notes were not written", exc_info=True)
    return item


def failed(result: dict) -> bool:
    """Whether a run's result counts against its agent."""
    if result.get("success", True):
        return False
    return str(result.get("error_code") or "") not in NOT_FAILURES


def _receipt(by: str, kind: str, item: dict) -> None:
    try:
        from security import sakk

        sakk.record(
            by if by and by != "waqf" else "system",
            "waqf",
            {
                "action": kind,
                "pause": item.get("id"),
                "scope": item.get("scope"),
                "target": item.get("target"),
                "reason": item.get("reason"),
                "auto": bool(item.get("auto")),
            },
            f"{'Paused' if kind == 'pause' else 'Resumed'}: {item.get('scope')} "
            f"{item.get('target') or ''}".strip(),
            # Anyone may write a reason (their own pause): their words, under their key.
            keyed=("reason",),
        )
    except Exception:  # noqa: BLE001 - the pause itself never waits on a receipt
        logger.warning("[WAQF] receipt not written", exc_info=True)


def reset() -> None:
    """Forget the breaker's counts and the cached list (tests)."""
    global _cache
    with _lock:
        _outcomes.clear()
        _cache = None
