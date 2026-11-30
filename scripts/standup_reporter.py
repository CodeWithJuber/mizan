#!/usr/bin/env python3
"""Standup reporter: your computer's Claude Code and Codex sessions on your MIZAN Standup.

Run it on the computer where you use Claude Code or the Codex CLI. It reads their session
files (read only: it never writes a file or sends a signal to a process), works out each
session's status by rules (no model, no tokens) and sends the statuses to your MIZAN
server, where Agents → Standup shows them under "On your computer". Standard library only.

    export MIZAN_URL=https://your-mizan.example
    export MIZAN_API_KEY=...            # Settings → Account → API keys (or MIZAN_TOKEN)
    python3 standup_reporter.py         # every 5 s until stopped
    python3 standup_reporter.py --once  # print what would be sent, send nothing

What leaves the computer, by default: for each session its source (claude-code, codex),
a digest of its id, its folder's name, its status, the tool in progress, timings and
sub-agent counts, and this computer's name. Never a prompt, an answer, a file's content
or a command. With ``--details`` also the session's title and what the tool in progress
is about (a file's name, a command's program name); with ``--hide-names`` folder names
go as digests. The key goes only to MIZAN_URL: https, or http for this computer only;
a redirect is refused.

Statuses:
- Claude Code (``$CLAUDE_CONFIG_DIR`` or ``~/.claude``): a running session's own status
  file (``sessions/<pid>.json``; on Linux and macOS used while its process exists, checked
  with signal 0, which delivers nothing; on Windows, where os.kill would end the process,
  only while the file was updated in the last ten minutes) saying it waits = needs_you; the transcript (``projects/<folder>/<id>.jsonl``) gives
  the tool calls not answered yet: AskUserQuestion or ExitPlanMode = needs_you,
  Task/Agent = waiting (a sub-agent), any other = working, stalled after two quiet
  minutes; a limit, login or API error message as the last word = blocked; the turn
  ended = idle. Sub-agents from ``<id>/subagents/*.meta.json`` (``finished``).
- Codex (``$CODEX_HOME`` or ``~/.codex``): ``sessions/**/rollout-*.jsonl``. A turn is open
  between ``task_started`` and ``task_complete``/``turn_aborted`` (when neither is in the
  part read, a pending call or a recent write means open); a call without its output is
  in progress. Codex does not write approval requests to this file, so a call that waits
  for your approval shows as stalled after two quiet minutes, never as needs_you.
  Sub-agents from ``parent_thread_id``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import socket
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

TAIL_BYTES = 512 * 1024
QUIET_SECONDS = 120.0
LIVE_FILE_SECONDS = 600.0
MAX_SESSIONS = 100
ASKS = {"AskUserQuestion", "ExitPlanMode"}
SUBAGENT_TOOLS = {"Task", "Agent"}
# How Claude Code words an API, limit or login failure (the start of its message).
BLOCKED = re.compile(
    r"^\s*(API Error\b|Claude AI usage limit reached|You'?ve hit your (usage )?limit|"
    r"You have hit your limit|Invalid API key|Please run /login|OAuth token (has )?expired|"
    r"Credit balance is too low)",
    re.IGNORECASE,
)
CODEX_CALLS = {"function_call", "custom_tool_call", "local_shell_call"}
CODEX_OUTPUTS = {"function_call_output", "custom_tool_call_output", "local_shell_call_output"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:24]


def _regular(path: Path) -> bool:
    """A regular file (a FIFO or a device named like a session file is never opened)."""
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except OSError:
        return False


def _parse(raw: bytes | str) -> Any:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None


def tail_lines(path: Path, limit: int = TAIL_BYTES) -> list[dict]:
    """The JSON lines at the end of a file (its last ``limit`` bytes)."""
    if not _regular(path):
        return []
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - limit))
            raw = handle.read(limit)
    except OSError:
        return []
    lines = raw.split(b"\n")
    if size > limit:
        lines = lines[1:]  # the first one was cut
    return [item for item in (_parse(line) for line in lines) if isinstance(item, dict)]


def first_line(path: Path) -> dict:
    if not _regular(path):
        return {}
    try:
        with path.open("rb") as handle:
            item = _parse(handle.readline(1024 * 1024))
    except OSError:
        return {}
    return item if isinstance(item, dict) else {}


def read_json(path: Path) -> dict:
    if not _regular(path):
        return {}
    try:
        item = _parse(path.read_bytes()[: 1024 * 1024])
    except OSError:
        return {}
    return item if isinstance(item, dict) else {}


def when(value: Any) -> float | None:
    """An ISO timestamp (or epoch seconds/ms) as epoch seconds."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value) / (1000 if value > 1e11 else 1)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def about(name: str, arguments: Any) -> str:
    """What a call is about, in a few words: a file's name or a command's program name.
    Never a path, an argument or a VAR=value set before the program."""
    if isinstance(arguments, str):
        arguments = _parse(arguments)
    if not isinstance(arguments, dict):
        return ""
    for key in ("file_path", "path", "notebook_path"):
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            return os.path.basename(value.rstrip("/\\"))[:80]
    command = arguments.get("command") or arguments.get("cmd")
    if isinstance(command, list):
        words = [str(part) for part in command]
    elif isinstance(command, str):
        try:
            words = shlex.split(command)
        except ValueError:  # an unclosed quote: nothing is guessed from it
            return ""
    else:
        return ""
    for word in words:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word):
            continue  # an environment setting, which may hold a secret
        return os.path.basename(word.rstrip("/\\"))[:40]
    return ""


def _seconds(value: float, cap: float) -> float:
    return round(min(cap, max(0.0, value)), 1)


def _session(source: str, ident: str, folder: str, options: argparse.Namespace) -> dict:
    name = os.path.basename(folder.rstrip("/\\")) if folder else ""
    return {
        "id": digest(f"{source}:{ident}"),
        "source": source,
        "project": (digest(name)[:12] if options.hide_names and name else name)[:120],
        "title": "",
        "status": "idle",
        "tool": "",
        "about": "",
        "tool_seconds": 0.0,
        "quiet_seconds": 0.0,
        "subagents": 0,
        "subagents_live": 0,
    }


# ── Claude Code ─────────────────────────────────────────────────────────────


def _alive(pid: Any, updated: float | None, now: float) -> bool:
    """Whether the session that wrote a status file still runs. The file changes only
    when its status does, so its age says nothing on its own while a session is busy."""
    if os.name == "posix":
        try:
            os.kill(int(pid), 0)  # signal 0: an existence check; nothing is delivered
        except PermissionError:
            return True  # it exists, under another user
        except (OSError, OverflowError, ValueError, TypeError):
            return False
        return True
    # Elsewhere (Windows) os.kill would end the process: trust only a recent file.
    return updated is not None and now - updated <= LIVE_FILE_SECONDS


def claude_live(root: Path, now: float) -> dict[str, str]:
    """Running sessions' own status (sessions/<pid>.json), by session id."""
    found: dict[str, str] = {}
    for path in (root / "sessions").glob("*.json"):
        item = read_json(path)
        updated = when(item.get("statusUpdatedAt")) or when(item.get("updatedAt"))
        if not item.get("sessionId") or not _alive(item.get("pid"), updated, now):
            continue
        found[str(item["sessionId"])] = str(item.get("status") or "").lower()[:40]
    return found


def _asks(live: str) -> bool:
    return any(word in live for word in ("wait", "permission", "input", "approval", "ask"))


def claude_status(lines: list[dict], now: float, mtime: float, live: str) -> dict:
    """Status, the call in progress and the title from a transcript's last lines."""
    calls: dict[str, tuple[str, Any, float]] = {}
    answered: set[str] = set()
    title, last_text, last_kind, errored = "", "", "", False
    for item in lines:
        kind = item.get("type")
        if kind == "ai-title" and isinstance(item.get("aiTitle"), str):
            title = item["aiTitle"]
        message = item.get("message")
        if kind not in ("user", "assistant") or not isinstance(message, dict):
            continue
        last_kind = str(kind)
        if kind == "assistant":
            last_text, errored = "", bool(item.get("isApiErrorMessage"))
        stamp = when(item.get("timestamp")) or mtime
        content = message.get("content")
        if isinstance(content, str):
            if kind == "assistant":
                last_text = content
            continue
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("id"):
                calls[str(block["id"])] = (str(block.get("name") or ""), block.get("input"), stamp)
            elif block.get("type") == "tool_result" and block.get("tool_use_id"):
                answered.add(str(block["tool_use_id"]))
            elif block.get("type") == "text" and kind == "assistant":
                last_text = str(block.get("text") or "")
    waiting = [call for cid, call in calls.items() if cid not in answered]
    quiet = max(0.0, now - mtime)
    state: dict[str, Any] = {"title": title, "quiet_seconds": _seconds(quiet, 1e8)}
    if waiting:
        name, arguments, since = max(waiting, key=lambda call: call[2])
        state.update(
            tool=name[:80], about=about(name, arguments), tool_seconds=_seconds(now - since, 1e7)
        )
    if _asks(live) or any(call[0] in ASKS for call in waiting):
        state["status"] = "needs_you"  # a permission prompt or a question to the person
    elif any(call[0] in SUBAGENT_TOOLS for call in waiting):
        state["status"] = "waiting"
    elif waiting:
        state["status"] = "working" if quiet < QUIET_SECONDS or live == "busy" else "stalled"
    elif last_kind == "assistant" and (errored or BLOCKED.match(last_text)):
        state["status"] = "blocked"
    elif live == "busy" or (last_kind == "user" and quiet < QUIET_SECONDS):
        state["status"] = "working"
    elif last_kind == "user":
        state["status"] = "stalled"
    else:
        state["status"] = "idle"  # the turn ended: waiting for the person's next message
    return state


def claude_sessions(root: Path, now: float, options: argparse.Namespace) -> list[dict]:
    live = claude_live(root, now)
    since = now - options.hours * 3600
    recent = []
    for path in (root / "projects").glob("*/*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime >= since:
            recent.append((mtime, path))
    found = []
    for mtime, path in sorted(recent, reverse=True)[:MAX_SESSIONS]:
        try:
            lines = tail_lines(path)
            folder = next((str(item.get("cwd")) for item in reversed(lines) if item.get("cwd")), "")
            session = _session("claude-code", path.stem, folder, options)
            state = claude_status(lines, now, mtime, live.get(path.stem, ""))
            session.update({k: v for k, v in state.items() if k not in ("title", "about")})
            if options.details:
                session["title"] = str(state.get("title") or "")[:200]
                session["about"] = str(state.get("about") or "")[:120]
            for meta in (path.parent / path.stem / "subagents").glob("*.meta.json"):
                item = read_json(meta)
                if item:
                    session["subagents"] += 1
                    session["subagents_live"] += int(not item.get("finished"))
        except Exception as exc:  # noqa: BLE001 - one damaged file never stops the report
            print(f"skipped {path.name}: {type(exc).__name__}", file=sys.stderr)
            continue
        found.append(session)
    return found


# ── Codex ───────────────────────────────────────────────────────────────────


def codex_status(lines: list[dict], now: float, mtime: float) -> dict:
    calls: dict[str, tuple[str, Any, float]] = {}
    outputs: set[str] = set()
    turn: bool | None = None  # None: no turn event in the part read
    for item in lines:
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        kind, inner = item.get("type"), payload.get("type")
        stamp = when(item.get("timestamp")) or mtime
        if kind == "event_msg" and inner == "task_started":
            turn = True
        elif kind == "event_msg" and inner in ("task_complete", "turn_aborted"):
            turn = False
        elif kind == "response_item" and inner in CODEX_CALLS and payload.get("call_id"):
            name = str(payload.get("name") or inner)
            arguments = payload.get("arguments") or payload.get("input")
            calls[str(payload["call_id"])] = (name, arguments, stamp)
        elif kind == "response_item" and inner in CODEX_OUTPUTS and payload.get("call_id"):
            outputs.add(str(payload["call_id"]))
    quiet = max(0.0, now - mtime)
    waiting = [call for cid, call in calls.items() if cid not in outputs]
    # A long turn's start may lie before the part read: then pending work or a recent
    # write means the turn is still open.
    open_turn = turn if turn is not None else bool(waiting) or quiet < QUIET_SECONDS
    state: dict[str, Any] = {"quiet_seconds": _seconds(quiet, 1e8)}
    if not open_turn:
        state["status"] = "idle"
        return state
    if waiting:
        name, arguments, since = max(waiting, key=lambda call: call[2])
        state.update(
            tool=name[:80], about=about(name, arguments), tool_seconds=_seconds(now - since, 1e7)
        )
    # Approval requests are not written to the rollout: a quiet open turn may be one.
    state["status"] = "working" if quiet < QUIET_SECONDS else "stalled"
    return state


def codex_sessions(root: Path, now: float, options: argparse.Namespace) -> list[dict]:
    since = now - options.hours * 3600
    paths = []
    for path in (root / "sessions").rglob("rollout-*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime >= since:
            paths.append((mtime, path))
    found, parents = [], {}
    for mtime, path in sorted(paths, reverse=True)[:MAX_SESSIONS]:
        try:
            meta = first_line(path)
            payload = meta.get("payload") if isinstance(meta.get("payload"), dict) else {}
            ident = str(payload.get("id") or path.stem)
            session = _session("codex", ident, str(payload.get("cwd") or ""), options)
            state = codex_status(tail_lines(path), now, mtime)
            session.update({k: v for k, v in state.items() if k != "about"})
            if options.details:
                session["about"] = str(state.get("about") or "")[:120]
            parent = payload.get("parent_thread_id")
            if parent:
                parents[session["id"]] = digest(f"codex:{parent}")
        except Exception as exc:  # noqa: BLE001 - one damaged file never stops the report
            print(f"skipped {path.name}: {type(exc).__name__}", file=sys.stderr)
            continue
        found.append(session)
    by_id = {session["id"]: session for session in found}
    for child, parent in parents.items():
        if parent in by_id and child in by_id:
            by_id[parent]["subagents"] += 1
            by_id[parent]["subagents_live"] += int(by_id[child]["status"] != "idle")
            working = by_id[parent]["status"] in ("working", "stalled")
            if by_id[child]["status"] != "idle" and working:
                by_id[parent]["status"] = "waiting"
    return found


# ── Sending ─────────────────────────────────────────────────────────────────


def collect(options: argparse.Namespace, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    sessions = claude_sessions(options.claude_dir, now, options) + codex_sessions(
        options.codex_dir, now, options
    )
    order = ["needs_you", "blocked", "waiting", "working", "stalled", "idle"]
    sessions.sort(key=lambda s: (order.index(s["status"]), s["quiet_seconds"]))
    return {"machine": options.machine, "sessions": sessions[:MAX_SESSIONS]}


def credentials() -> dict[str, str]:
    if os.getenv("MIZAN_TOKEN"):
        return {"Authorization": f"Bearer {os.environ['MIZAN_TOKEN']}"}
    if os.getenv("MIZAN_API_KEY"):
        return {"X-API-Key": os.environ["MIZAN_API_KEY"]}
    raise SystemExit("Set MIZAN_API_KEY (Settings → Account → API keys) or MIZAN_TOKEN")


def server(url: str) -> str:
    """The server's base URL: https, or http only for this computer; no name or password."""
    parts = urllib.parse.urlsplit(url.strip().rstrip("/").removesuffix("/api"))
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or (
        parts.scheme == "http" and host not in LOCAL_HOSTS
    ):
        raise SystemExit("MIZAN_URL starts with https:// (http:// only for this computer)")
    if parts.username or parts.password or not host:
        raise SystemExit("MIZAN_URL names a host, with no name or password in it")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key is never sent on to wherever a redirect points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, PLR0913
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_opener = urllib.request.build_opener(_NoRedirect)


def send(root: str, report: dict) -> int:
    request = urllib.request.Request(  # noqa: S310 - the scheme is checked by server()
        root + "/api/standup/external",
        data=json.dumps(report).encode(),
        method="POST",
        headers={"Content-Type": "application/json", **credentials()},
    )
    with _opener.open(request, timeout=15) as response:
        return int(response.status)


def machine_name(raw: str) -> str:
    """This computer's name in the characters MIZAN accepts (ASCII letters, digits, ' ._-')."""
    cleaned = re.sub(r"[^A-Za-z0-9 ._-]", "", raw).strip()
    return cleaned[:60] or "computer"


def options_from(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--url", default=os.getenv("MIZAN_URL", ""), help="your MIZAN server (MIZAN_URL)"
    )
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between reports")
    parser.add_argument("--once", action="store_true", help="print one report and send nothing")
    parser.add_argument("--details", action="store_true", help="also session titles and file names")
    parser.add_argument("--hide-names", action="store_true", help="send folder names as digests")
    parser.add_argument("--hours", type=float, default=2.0, help="sessions active this recently")
    parser.add_argument("--machine", default=socket.gethostname(), help="this computer's name")
    parser.add_argument(
        "--claude-dir",
        type=Path,
        default=Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
    )
    parser.add_argument(
        "--codex-dir",
        type=Path,
        default=Path(os.getenv("CODEX_HOME") or Path.home() / ".codex"),
    )
    options = parser.parse_args(argv)
    options.machine = machine_name(options.machine)
    return options


def main(argv: list[str] | None = None) -> None:
    options = options_from(argv)
    if options.once:
        print(json.dumps(collect(options), indent=1))
        return
    if not options.url:
        raise SystemExit("Set MIZAN_URL or pass --url")
    root = server(options.url)
    credentials()
    host = urllib.parse.urlsplit(root).hostname
    print(f"Reporting to {host} every {options.interval:g} s; Ctrl+C stops.", file=sys.stderr)
    try:
        while True:
            try:
                send(root, collect(options))
            except urllib.error.HTTPError as exc:
                print(f"not sent: the server answered {exc.code}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - one failed report never stops the next
                print(f"not sent: {type(exc).__name__}", file=sys.stderr)
            time.sleep(max(2.0, options.interval))
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)


if __name__ == "__main__":
    main()
