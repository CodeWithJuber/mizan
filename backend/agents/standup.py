"""Standup: one live view of every run of a person's agents, like a team's standup.

Each run (``BaseAgent.execute``) is kept here while it works, in memory, with what it
is doing now: the tool in progress and what it is about (a file, a command's first
word, a site), how many tools it ran and how many failed, the tokens it used, and the
run that called it (a sub-agent's parent). Its status is decided by rules from what
MIZAN already knows, never by a model, so watching costs no tokens:

- ``needs_you``: an approval or a question (elicitation, Tabayyun) waits in its chat;
- ``blocked``: paused (Waqf), or the same failure came back three times (Tawbah);
- ``waiting``: it called a sub-agent (``subtask``, ``delegate_task``) that still works;
- ``working``: a tool is in progress, or it made progress in the last two minutes;
- ``stalled``: running, but no progress for two minutes or more;
- ``done``: ended (complete, failed, stopped, raised), kept a few minutes, then only
  in its run record (Katib).

Nothing here is written to disk. ``GET /api/standup`` shows a person their own runs;
administrators see everyone's statuses and tool names, never their words.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

logger = logging.getLogger("mizan.standup")

STALL_SECONDS = 120.0
# An ended run stays in the live view this long, so a glance shows what just finished.
DONE_SECONDS = 300.0
# A Tawbah loop marks the run blocked for this long (it is told to change approach).
LOOP_SECONDS = 60.0
SUBAGENT_TOOLS = frozenset({"subtask", "delegate_task"})
MAX_RUNS = 2000

_lock = threading.Lock()
_runs: dict[str, dict[str, Any]] = {}
_current: ContextVar[str | None] = ContextVar("mizan_standup_run", default=None)


def _now() -> float:
    return time.time()


def _about(tool: str, params: Any) -> str:
    """What a tool call is about, in a few words: a path, a command's first word, a
    site's host, a query's first words. Never its content."""
    if not isinstance(params, dict):
        return ""
    for key in ("path", "file_path", "file", "workspace_path"):
        value = params.get(key)
        if isinstance(value, str) and value.strip():
            return os.path.basename(value.strip().rstrip("/"))[:80] or value[:80]
    command = params.get("command") or params.get("cmd")
    if isinstance(command, str) and command.strip():
        # The program, not a VAR=value set before it (which may hold a secret).
        words = [w for w in command.split() if "=" not in w.split("/")[0]]
        return words[0][:40] if words else ""
    url = params.get("url")
    if isinstance(url, str) and "://" in url:
        return url.split("://", 1)[1].split("/", 1)[0][:80]
    for key in ("query", "q", "prompt", "action"):
        value = params.get(key)
        if isinstance(value, str) and value.strip():
            words = value.split()
            return " ".join(words[:6])[:60] + ("…" if len(words) > 6 else "")
    return ""


def _prune(now: float) -> None:
    for key in [
        k for k, run in _runs.items() if run["ended"] and now - run["ended"] > DONE_SECONDS
    ]:
        _runs.pop(key, None)
    if len(_runs) > MAX_RUNS:  # never grows without bound, whatever happens to runs
        for key in sorted(_runs, key=lambda k: _runs[k]["started"])[: len(_runs) - MAX_RUNS]:
            _runs.pop(key, None)


@contextmanager
def running(
    owner: str, session: str, agent: str, agent_id: str, request: str, record: str = ""
) -> Iterator[str | None]:
    """Keep this run in the standup while the block runs; yields its id. ``record``: its
    Katib run record, to replay once it ended."""
    entry: dict[str, Any] | None = None
    token = None
    if owner:
        try:
            from security.satr import cover_text

            now = _now()
            entry = {
                "id": uuid.uuid4().hex,
                "owner": owner,
                "session": session or "",
                "agent": agent,
                "agent_id": agent_id,
                "parent": _current.get(),
                "request": cover_text(" ".join(str(request or "").split())[:200]),
                "started": now,
                "progress": now,
                "doing": {},  # call id -> {tool, about, since}
                "tools": 0,
                "errors": 0,
                "tokens": {"input": 0, "output": 0},
                "paused": "",
                "loop_at": 0.0,
                "ended": 0.0,
                "outcome": "",
                "record": record,
            }
            with _lock:
                _prune(now)
                _runs[entry["id"]] = entry
            token = _current.set(entry["id"])
        except Exception:  # noqa: BLE001 - a run the standup cannot show still runs
            logger.debug("[STANDUP] run not shown", exc_info=True)
            entry = None
    try:
        yield entry["id"] if entry is not None else None
    finally:
        try:
            if token is not None:
                _current.reset(token)
        except ValueError:  # reset from another context: the run still ends below
            logger.debug("[STANDUP] run context not reset", exc_info=True)
        if entry is not None:
            with _lock:
                entry["ended"] = _now()
                entry["doing"] = {}
                if not entry["outcome"]:
                    entry["outcome"] = "raised"


def _entry() -> dict[str, Any] | None:
    run_id = _current.get()
    return _runs.get(run_id) if run_id else None


def ended(outcome: str) -> None:
    """How the bound run ended: complete, failed, stopped or raised."""
    with _lock:
        entry = _entry()
        if entry is not None:
            entry["outcome"] = outcome


def tool_started(tool: str, params: Any) -> str:
    """A tool call of the bound run began; returns its key for ``tool_finished``."""
    key = uuid.uuid4().hex
    if _current.get() is None:
        return key
    try:
        from security.satr import cover_text

        about = cover_text(_about(tool, params))
    except Exception:  # noqa: BLE001 - shown without what it is about
        about = ""
    with _lock:
        entry = _entry()
        if entry is not None:
            now = _now()
            entry["doing"][key] = {"tool": tool, "about": about, "since": now}
            entry["progress"] = now
    return key


def tool_finished(key: str, outcome: str, notice: str = "") -> None:
    """The call ended: ok, error, held, paused or declined."""
    with _lock:
        entry = _entry()
        if entry is None:
            return
        entry["doing"].pop(key, None)
        entry["tools"] += 1
        entry["errors"] += int(outcome == "error")
        entry["progress"] = _now()
        if outcome == "paused":
            entry["paused"] = notice[:200] or "paused"


def model_used(usage: dict | None) -> None:
    with _lock:
        entry = _entry()
        if entry is None:
            return
        for key in ("input", "output"):
            # Anthropic says input_tokens; OpenRouter/OpenAI usage is normalised to input (#120)
            for name in (f"{key}_tokens", key):
                value = (usage or {}).get(name)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    entry["tokens"][key] += value
                    break
        entry["progress"] = _now()


def looped() -> None:
    """The same failure came back three times (Tawbah): the run is told to change course."""
    with _lock:
        entry = _entry()
        if entry is not None:
            entry["loop_at"] = _now()


def status(entry: dict[str, Any], now: float, asking: set[tuple[str, str]], live: set[str]) -> str:
    """The rule, in order. ``asking``: (owner, chat) pairs with an approval or a question
    waiting; ``live``: ids of runs still working (a sub-agent waited on)."""
    if entry["ended"]:
        return "done"
    if entry["session"] and (entry["owner"], entry["session"]) in asking:
        return "needs_you"
    if entry["paused"] or now - entry["loop_at"] < LOOP_SECONDS:
        return "blocked"
    doing = list(entry["doing"].values())
    if any(item["tool"] in SUBAGENT_TOOLS for item in doing) and any(
        run_id in live for run_id in entry.get("children", ())
    ):
        return "waiting"
    if doing or now - entry["progress"] < STALL_SECONDS:
        return "working"
    return "stalled"


def _asking(owner: str | None) -> set[tuple[str, str]]:
    """Chats where a person is asked something now (approvals and questions)."""
    found: set[tuple[str, str]] = set()
    try:
        from connectors import elicitation
        from security import approvals

        if owner:
            owners = [owner]
        else:
            with _lock:
                owners = sorted({run["owner"] for run in _runs.values()})
        for person in owners:
            for item in approvals.broker.pending_for(person):
                found.add((person, str(item.get("session_id") or "")))
            for item in elicitation.broker.pending_for(person):
                found.add((person, str(item.get("session_id") or "")))
    except Exception:  # noqa: BLE001 - a status view never breaks on a broker
        pass
    return found


def _shown(entry: dict[str, Any], now: float, state: str, words: bool) -> dict[str, Any]:
    doing = sorted(entry["doing"].values(), key=lambda item: item["since"])
    latest = doing[-1] if doing else None
    shown: dict[str, Any] = {
        "id": entry["id"],
        "parent": entry["parent"],
        "agent": entry["agent"],
        "agent_id": entry["agent_id"],
        "status": state,
        "outcome": entry["outcome"] or None,
        "started": entry["started"],
        "seconds": round((entry["ended"] or now) - entry["started"], 1),
        "quiet_seconds": round(now - entry["progress"], 1),
        "tools": entry["tools"],
        "errors": entry["errors"],
        "tokens": dict(entry["tokens"]),
        "doing": {"tool": latest["tool"], "seconds": round(now - latest["since"], 1)}
        if latest
        else None,
    }
    if words:  # the person's own view
        shown["record"] = entry["record"] or None
        shown["session"] = entry["session"]
        shown["request"] = entry["request"]
        shown["paused"] = entry["paused"] or None
        if latest:
            shown["doing"]["about"] = latest["about"]
    else:
        shown["owner"] = entry["owner"]
    return shown


def view(owner: str | None) -> list[dict[str, Any]]:
    """Live and just-ended runs: one person's with their words (``owner``), or everyone's
    without (``None``, administrators)."""
    now = _now()
    asking = _asking(owner)
    with _lock:
        _prune(now)
        runs = [dict(run) for run in _runs.values() if owner is None or run["owner"] == owner]
        live = {run["id"] for run in runs if not run["ended"]}
        children: dict[str, list[str]] = {}
        for run in runs:
            if run["parent"]:
                children.setdefault(run["parent"], []).append(run["id"])
        for run in runs:
            run["children"] = children.get(run["id"], [])
        shown = [
            _shown(run, now, status(run, now, asking, live), owner is not None) for run in runs
        ]
    return sorted(shown, key=lambda run: run["started"], reverse=True)


def counts(runs: list[dict[str, Any]]) -> dict[str, int]:
    found: dict[str, int] = {}
    for run in runs:
        found[run["status"]] = found.get(run["status"], 0) + 1
    return found


# ── Your computer: Claude Code and Codex sessions (scripts/standup_reporter.py) ──

# A computer's report is shown this long after it last came (the reporter sends every few
# seconds; a computer that stopped reporting drops off by itself).
EXTERNAL_SECONDS = 120.0
MAX_MACHINES = 10
_external: dict[str, dict[str, dict[str, Any]]] = {}


def _prune_external(now: float) -> None:
    """Every computer that stopped reporting, for everyone (called under the lock)."""
    for owner in list(_external):
        machines = _external[owner]
        for name in [n for n, report in machines.items() if now - report["at"] > EXTERNAL_SECONDS]:
            machines.pop(name, None)
        if not machines:
            _external.pop(owner, None)


def report_external(owner: str, machine: str, sessions: list[dict[str, Any]]) -> None:
    """A computer's sessions, as its reporter last saw them (replacing its last report).
    Every text is covered by Satr: a reporter is outside code."""
    from security.satr import cover_text

    shown = []
    for session in sessions[:100]:
        item = dict(session)
        for key in ("project", "title", "about", "tool"):
            item[key] = cover_text(str(item.get(key) or ""))
        shown.append(item)
    now = _now()
    with _lock:
        _prune_external(now)
        machines = _external.setdefault(owner, {})
        machines[machine] = {"machine": machine, "at": now, "sessions": shown}
        while len(machines) > MAX_MACHINES:  # the oldest report goes first
            machines.pop(min(machines, key=lambda name: machines[name]["at"]))


def external(owner: str) -> list[dict[str, Any]]:
    """The person's computers that reported in the last two minutes, newest first."""
    now = _now()
    with _lock:
        _prune_external(now)
        reports = [
            {**report, "seconds_ago": round(now - report["at"], 1)}
            for report in (_external.get(owner) or {}).values()
            if now - report["at"] <= EXTERNAL_SECONDS
        ]
    return sorted(reports, key=lambda report: report["at"], reverse=True)


def reset() -> None:
    """Tests: forget every run and report."""
    with _lock:
        _runs.clear()
        _external.clear()
