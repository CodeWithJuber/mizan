"""Izn approvals for interactive chats: ask the user before acting.

A chat that can show prompts binds an :class:`ApprovalContext` with its
permission mode:

- ``auto``: run every permitted tool (no prompts).
- ``auto_edits``: private project edits run; commands, external writes and
  unknown tools wait for the user.
- ``ask``: every tool that changes something waits for the user.
- ``plan``: read-only tools only; changes are refused and proposed instead.

Runs no one is watching (watchers, schedules, triggers, the queue) bind a
*deferred* context: an action that needs a person is not run and not refused
for good, but held with its exact parameters in :class:`HeldActions`; the
owner allows or denies it later, and it then runs exactly once.

A run read through an AG-UI client (``POST /api/agui``) is deferred too, but
*attended*: the person is there, so the chat's permission mode decides what
needs them, as on the web; what does is held and handed back as the run's
interrupts, which the client's next run allows or denies (docs/agui.md).

Pending decisions are in-process futures, so the backend must keep a single
worker process (``uvicorn --workers 1``).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import runtime_settings

logger = logging.getLogger("mizan.approvals")

MODES = ("auto", "auto_edits", "ask", "plan")
APPROVAL_TIMEOUT_SECONDS = 600
# The app that showed the card went away (closed, reloaded, gave up): no one else can
# answer it, so the wait ends this long after, not at the deadline (docs/api-testing.md).
READER_GONE_SECONDS = 60

# Tools that only observe. Everything else may change state.
READ_ONLY_TOOLS = frozenset(
    {
        "mizan_discover_tools",
        "recall_memory",
        "query_knowledge",
        "disambiguate_sense",
        "compact_context",
        # A tool result of this run, read again whole (agents/harness.py offload).
        "read_result",
        "todo_write",
        # 'Azm: writes only MIZAN's own record of what the person decided.
        "record_decision",
        "web_browse",
        "web_search",
        "workspace_list",
        "workspace_tree",
        "workspace_read",
        "workspace_glob",
        "workspace_grep",
        "workspace_diff",
        "activate_skill",
        "read_skill_file",
        "list_files",
        "read_file",
        "http_get",
        # Shahid with nothing approved: every request that would change a page is held.
        "shahid_read",
        # The person's own calendar events, read (taqwim/service.py).
        "calendar_read",
    }
)
# Private, checkpointed project edits (auto in ``auto_edits`` mode).
EDIT_TOOLS = frozenset(
    {
        "workspace_create",
        "workspace_write",
        "workspace_edit",
        "workspace_checkpoint",
        "workspace_artifact",
    }
)


# Outward-facing actions a person decides every time, in every mode, never "always":
# a pull request speaks for the person on GitHub (workspace/github.py); an event or a
# to-do goes into the person's own calendar or list, perhaps a CalDAV server's
# (taqwim/service.py, D-0074); a text speaks for the person to someone else, from
# MIZAN's phone number, and costs money (phone/service.py); a call speaks for the
# person in a synthesised voice and costs money by the minute (phone/calls.py).
ALWAYS_ASK = frozenset(
    {"workspace_pull_request", "calendar_add_event", "todo_add", "send_sms", "place_call"}
)


def fast_allow_seconds() -> float:
    """Approval fatigue: an allow within this many seconds of the question is quick
    (``MIZAN_APPROVAL_FAST_ALLOW_SECONDS``)."""
    return float(runtime_settings.current("MIZAN_APPROVAL_FAST_ALLOW_SECONDS"))


def fatigue_streak() -> int:
    """This many quick allows in a row and the next question says so, a hint only;
    nothing is blocked (``MIZAN_APPROVAL_FATIGUE_STREAK``)."""
    return int(runtime_settings.current("MIZAN_APPROVAL_FATIGUE_STREAK"))


def dual_control_tools() -> frozenset[str]:
    """Tools two different people must allow: the owner and an administrator
    (``MIZAN_DUAL_CONTROL_TOOLS``, comma-separated; none by default). They never run
    inside the live run: they are held for both decisions."""
    raw = os.getenv("MIZAN_DUAL_CONTROL_TOOLS", "")
    return frozenset(name.strip() for name in raw.split(",") if name.strip())


def always_ask_tools() -> frozenset[str]:
    """Tools a person decides each time, whatever the chat's mode, and never with no
    one to ask: :data:`ALWAYS_ASK` plus ``MIZAN_ALWAYS_ASK_TOOLS`` (comma-separated)."""
    raw = os.getenv("MIZAN_ALWAYS_ASK_TOOLS", "")
    return ALWAYS_ASK | frozenset(name.strip() for name in raw.split(",") if name.strip())


def default_mode() -> str:
    """The permission mode of a chat that sends none (``MIZAN_DEFAULT_PERMISSION_MODE``,
    default ``ask``). A value outside :data:`MODES` raises ``ConfigError``, never a
    quiet fall back to a mode that asks less."""
    mode: str = runtime_settings.current("MIZAN_DEFAULT_PERMISSION_MODE")
    return mode


# Runs inside MIZAN's isolated sandbox (no host access, egress allowlist):
# unattended runs may use it without a person present.
SANDBOXED_TOOLS = frozenset({"workspace_run", "workspace_verify"})

# Reads that can still send data away (in the URL): held after an injection finding.
EXFILTRATING_READS = frozenset({"http_get", "web_fetch", "fetch_url"})

# Channels whose sender cannot be proven (a text's sender number can be forged): a
# run they start answers in words, and every tool but a few local reads waits for the
# owner (D-0205, D-0208).
UNPROVEN_CHANNELS = frozenset({"sms"})
# The only tools such a run uses on its words alone: local reads that neither carry
# data out nor change anything (the tool catalogue, the person's own memory, notes and
# calendar, a result of this run). Everything else waits for the owner (D-0208).
UNPROVEN_READS = frozenset(
    {
        "mizan_discover_tools",
        "recall_memory",
        "query_knowledge",
        "read_result",
        "calendar_read",
        "disambiguate_sense",
    }
)

# Tools with an ``action`` parameter whose some actions only observe. The
# action, not the tool, decides; a missing action is the tool's default, status.
READ_ACTIONS: dict[str, frozenset[str]] = {
    "workspace_git": frozenset({"status", "diff", "log"}),
    "workspace_sandbox": frozenset({"status", "logs"}),
}


def _action(params: dict | None) -> str:
    return str((params or {}).get("action") or "status")


def tool_category(tool_name: str, read_only_hint: bool = False, params: dict | None = None) -> str:
    if tool_name in READ_ONLY_TOOLS or read_only_hint:
        return "read"
    if tool_name in READ_ACTIONS and _action(params) in READ_ACTIONS[tool_name]:
        return "read"
    if tool_name == "subtask" and str((params or {}).get("profile") or "explore") == "explore":
        return "read"  # an explore sub-agent runs in plan mode: it can only read
    if tool_name in EDIT_TOOLS:
        return "edit"
    return "execute"


# What an approval card may say about an action (approval_scope): an edit Rewind puts
# back whole; a command it puts back only in the project's files; what leaves MIZAN (a
# request sent, a page form submitted, a pull request, a connector's tool) it cannot.
# ``write_file`` and ``python_exec`` act in a project only for a person who is not an
# administrator (their sandbox project); an administrator's run on the server itself.
REWINDABLE = frozenset({"workspace_write", "workspace_edit", "write_file"})
SANDBOX_PROGRAMS = frozenset({"python_exec"})
SENT_OUT = frozenset({"http_post", "shahid_submit", "workspace_pull_request"})
# An administrator's call of these runs on the server itself, never in a project
# (agents/base.py ``_tool_bash`` and the host tools); everyone else's runs in their own
# sandbox project.
ON_SERVER_FOR_ADMINS = frozenset({"bash", "python_exec", "write_file", "read_file", "list_files"})
SCOPE_NAME_CHARS = 100


def web_host(url: object) -> str | None:
    """The host a request to ``url`` contacts, read by httpx, the client ``http_get`` and
    ``http_post`` send with (agents/base.py, connectors/net_guard.py): so the card cannot
    name another host than the one contacted (``https://good.example@evil.example/`` is
    evil.example). In ASCII, so a look-alike name in other letters shows as the name the
    request uses (``xn--…``); lower case, a trailing dot dropped (the same host). None for
    what is not an http(s) address."""
    import httpx

    if not isinstance(url, str):
        return None
    try:
        parsed = httpx.URL(url)
        host = parsed.raw_host.decode("ascii")
    except (httpx.InvalidURL, UnicodeError, ValueError, TypeError):
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = host.lower().removesuffix(".")
    return host or None


def approval_scope(
    tool_name: str,
    params: dict | None,
    *,
    project: str | None = None,
    checkpoint: bool = False,
    on_server: bool = False,
    scratch: bool = False,
) -> dict:
    """Where an action acts and whether it can be taken back, for the person deciding:
    ``where`` (the project, the person's Scratch project, a web host, a connector, the
    server itself) and ``undo`` (``checkpoint``: Rewind puts the files back;
    ``files_only``: the files, not what a command did outside them; ``none``: MIZAN
    cannot take it back). ``project`` is the name of the project the run works on
    (``scratch``: it is the person's own Scratch project, the one a plain chat runs
    code in), ``checkpoint`` whether this run kept one before its message,
    ``on_server`` that the action runs on the server itself (an administrator's
    command): then no project is named and nothing is promised. A part MIZAN does not
    know is left out rather than guessed."""
    from security import shell

    if on_server:
        return {"where": {"kind": "server"}, "undo": "none"}
    args = params if isinstance(params, dict) else {}
    scope: dict = {}
    host = web_host(args.get("url"))
    if tool_name.startswith("mcp__"):
        server = tool_name.split("__")[1] if tool_name.count("__") >= 2 else ""
        if server:
            scope["where"] = {"kind": "connector", "name": server[:SCOPE_NAME_CHARS]}
    elif tool_name.startswith("client__"):
        # The person's own machine, through their client: MIZAN cannot take it back.
        from agents import client_tools

        label = client_tools.workspace_label()
        scope["where"] = {"kind": "client", **({"name": label[:SCOPE_NAME_CHARS]} if label else {})}
    elif host and not project:
        scope["where"] = {"kind": "host", "name": host[:SCOPE_NAME_CHARS]}
    elif project and scratch:
        scope["where"] = {"kind": "scratch"}
    elif project:
        scope["where"] = {"kind": "project", "name": project[:SCOPE_NAME_CHARS]}
    if tool_name.startswith(("mcp__", "client__")) or tool_name in SENT_OUT:
        scope["undo"] = "none"
    elif project and checkpoint and tool_name in REWINDABLE:
        scope["undo"] = "checkpoint"
    elif project and checkpoint and tool_name in shell.FREE_COMMAND_TOOLS | SANDBOX_PROGRAMS:
        scope["undo"] = "files_only"
    return scope


def always_key(tool_name: str, params: dict | None = None) -> str:
    """What "Always in this chat" allows for a tool without a command line: the tool,
    or one action of an action tool (allowing git commits does not allow every git
    action)."""
    if tool_name in READ_ACTIONS:
        return f"{tool_name}:{_action(params)}"
    return tool_name


def always_keys(tool_name: str, params: dict | None = None) -> list[str]:
    """What answering "Always" to this call allows from now on. A tool that runs a
    free command line is allowed one kind of command at a time ("bash:^git commit"
    allows ``git commit -m x``, not ``git push``; interpreters, sudo and rm only the
    exact text approved); a command the shell computes or redirects is allowed once
    and granted nothing."""
    from security import shell

    if tool_name in shell.FREE_COMMAND_TOOLS:
        command = shell.command_line(tool_name, params or {})
        if command.strip():
            return [f"{tool_name}:{key}" for key in shell.grant_keys(command)]
    return [always_key(tool_name, params)]


def granted_tool(key: str) -> str:
    """The tool an "Always" key is for (``bash:^git commit`` → ``bash``)."""
    return key.split(":", 1)[0]


def allowed_always(tool_name: str, params: dict | None, granted: set[str]) -> bool:
    """An earlier "Always" covers this call. For a free command line the tool's bare
    name never does (a grant made before commands were read one by one asks again)."""
    from security import shell

    if tool_name in shell.FREE_COMMAND_TOOLS:
        command = shell.command_line(tool_name, params or {})
        if command.strip():
            prefix = f"{tool_name}:"
            keys = [key[len(prefix) :] for key in granted if key.startswith(prefix)]
            return bool(shell.covered(command, keys))
    return always_key(tool_name, params) in granted


# ── A project's rules: allow / ask / deny as data ─────────────────────────

RULE_EFFECTS = ("allow", "ask", "deny")
_RULE_RANK = {"allow": 0, "ask": 1, "deny": 2}


def rule_subjects(tool_name: str, params: dict | None) -> list[str]:
    """What a rule's ``match`` is tested against: for a tool that runs a command
    line, each simple command it runs (also inside ``sh -c``, eval, ``$(…)`` and
    backticks), as written and as the program it runs past ``sudo``/``env``/``VAR=``;
    else the project path of a file tool, else ``*``."""
    from security import shell

    params = params if isinstance(params, dict) else {}
    command = shell.command_line(tool_name, params)
    if command.strip():
        subjects: list[str] = []
        for words in shell.simple_commands(command) or [[command.strip()]]:
            for form in (words, shell.program(words)):
                text = " ".join(form)
                if text and text not in subjects:
                    subjects.append(text)
        return subjects or [command.strip()]
    path = params.get("path")
    if isinstance(path, str) and path.strip():
        text = path.strip()
        return [text[2:] if text.startswith("./") else text]
    return ["*"]


def rule_effect(rules: list[dict] | None, tool_name: str, params: dict | None) -> str | None:
    """The most restrictive effect of the rules that match this call (deny > ask >
    allow), or None when the permission mode decides. A call is allowed by rule only
    when a rule allows every one of its commands; a refusal or a question for any
    one of them holds for the call. A rule that cannot be read asks."""
    from fnmatch import fnmatchcase

    if not rules:
        return None
    if not isinstance(rules, list) or any(
        not isinstance(rule, dict) or rule.get("effect") not in RULE_EFFECTS for rule in rules
    ):
        return "ask"
    verdicts: list[str | None] = []
    for subject in rule_subjects(tool_name, params):
        hits = [
            str(rule["effect"])
            for rule in rules
            if fnmatchcase(tool_name, str(rule.get("tool") or ""))
            and fnmatchcase(subject, str(rule.get("match") or "*"))
        ]
        verdicts.append(max(hits, key=_RULE_RANK.__getitem__) if hits else None)
    matched = [verdict for verdict in verdicts if verdict]
    if not matched:
        return None
    worst = max(matched, key=_RULE_RANK.__getitem__)
    return None if worst == "allow" and None in verdicts else worst


@dataclass(eq=False)
class ApprovalContext:
    user_id: str
    session_id: str
    mode: str = "auto_edits"
    always: set[str] = field(default_factory=set)
    # No one is watching this run: actions that need a person are held.
    deferred: bool = False
    origin: str = ""  # "watcher:<id>", "schedule", "trigger:<id>", "queue"
    # One call the owner already allowed (a held action): (tool, params digest).
    granted: tuple[str, str] | None = None
    # A person is reading this chat now and can answer prompts (the web chat).
    interactive: bool = False
    # "Always in this chat" is kept for the chat's later messages (chat_always).
    persist_always: bool = False
    # A button the person pressed with this message, never read from its words:
    # {"plan_approved": True} or {"fix": {"source", "error"}} (Tadbir's coding handoff).
    button: dict = field(default_factory=dict)
    # Deferred, but a person reads the run through a client that answers its held
    # actions after it (AG-UI interrupts): the mode decides what needs them.
    attended: bool = False
    # No one proved the request came from the owner (an inbound text): every tool but
    # the local reads of :data:`UNPROVEN_READS` waits for the owner.
    unproven: bool = False
    # Set when the app reading this run's events goes away (ChatEventChannel.gone).
    reader_gone: asyncio.Event | None = None
    # What the agent was told for each call, by (tool, params digest), that the person did
    # not allow in this run: the same call is not put to them twice. Emptied when they
    # write again (steering).
    refused: dict[tuple[str, str], dict] = field(default_factory=dict)

    @property
    def unattended(self) -> bool:
        """No one is reading this run: watchers, schedules, triggers, the queue, Bab."""
        return self.deferred and not self.attended

    def was_granted(self, tool_name: str, params: dict) -> bool:
        return self.granted == (tool_name, params_digest(params))

    def _drop_always(self, tool_name: str) -> None:
        """A grant this chat holds for a tool that is asked every time is never used,
        and is removed when met, here and in the store: else the tool would run on it
        once an administrator takes it off ``MIZAN_ALWAYS_ASK_TOOLS``."""
        stale = {key for key in self.always if granted_tool(key) == tool_name}
        if stale:
            self.always -= stale
            _forget_grants(self.user_id, self.session_id, stale)

    def needs_approval(
        self, tool_name: str, read_only_hint: bool = False, params: dict | None = None
    ) -> bool:
        category = tool_category(tool_name, read_only_hint, params)
        if tool_name in always_ask_tools():
            self._drop_always(tool_name)
            return True
        if _ask_first.get() and (category != "read" or _ask_every.get()):
            return True  # a recorded skill's replay: every change asks, an Always too
        if self.unproven:
            # Deny by default: an "Always" given in the app, a read-only hint or a
            # project's allow rule does not cover a sender no one proved.
            return tool_name not in UNPROVEN_READS
        if category == "read" or allowed_always(tool_name, params, self.always):
            return False
        if self.unattended:
            # Unattended: private project edits and sandboxed runs go ahead;
            # anything else that acts on the world waits for the owner.
            return category == "execute" and tool_name not in SANDBOXED_TOOLS
        if self.mode == "auto":
            return False
        if self.mode == "auto_edits":
            return category == "execute"
        return True  # ask; plan is refused before reaching here

    def blocks(
        self, tool_name: str, read_only_hint: bool = False, params: dict | None = None
    ) -> bool:
        return self.mode == "plan" and tool_category(tool_name, read_only_hint, params) != "read"


_context: ContextVar[ApprovalContext | None] = ContextVar("mizan_approval_context", default=None)


@contextmanager
def bind_approvals(context: ApprovalContext | None) -> Iterator[None]:
    token = _context.set(context)
    try:
        yield
    finally:
        _context.reset(token)


def current_approvals() -> ApprovalContext | None:
    return _context.get()


# A recorded skill replaying (agent_skills/replay.py): MIZAN acts on a past decision, so
# every call that changes something asks the person now, whatever the chat's mode.
_ask_first: ContextVar[bool] = ContextVar("mizan_ask_first", default=False)
# A replayed step the person (or an Amanah hold) marked "asks first": a read asks too.
_ask_every: ContextVar[bool] = ContextVar("mizan_ask_every", default=False)


@contextmanager
def asking_first(every: bool = False) -> Iterator[None]:
    before, also = _ask_first.set(True), _ask_every.set(every)
    try:
        yield
    finally:
        _ask_every.reset(also)
        _ask_first.reset(before)


def asks_first(tool_name: str, read_only_hint: bool = False, params: dict | None = None) -> bool:
    """This call changes something while a recorded skill replays, or is a step marked
    to ask first whatever it does (docs/skill-recorder.md)."""
    return _ask_first.get() and (
        _ask_every.get() or tool_category(tool_name, read_only_hint, params) != "read"
    )


@dataclass
class _Pending:
    user_id: str
    session_id: str
    tool: str
    future: asyncio.Future
    created: float
    reason: str = ""  # what the person said with a Deny, for the agent to read
    expires: float = 0.0
    card: dict = field(default_factory=dict)  # input, category, reason: to draw it again


# The app that asked gave the approval up (DELETE): no one answered it.
_WITHDRAWN = "withdrawn"


class Decision(tuple):
    """``(decision, said)`` as callers unpack it, and ``expired``: no one answered."""

    expired: bool

    def __new__(cls, decision: str, said: str, expired: bool = False) -> Decision:
        made = super().__new__(cls, (decision, said))
        made.expired = expired
        return made


class ApprovalBroker:
    """Owner-scoped pending decisions keyed by an unguessable approval id."""

    def __init__(self) -> None:
        self._pending: dict[str, _Pending] = {}
        # Per person: allows in a row, each given within fast_allow_seconds().
        self._quick: dict[str, int] = {}

    def open(
        self,
        context: ApprovalContext,
        tool: str,
        expires: float | None = None,
        card: dict | None = None,
    ) -> tuple[str, asyncio.Future]:
        approval_id = uuid.uuid4().hex
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        now = time.time()
        self._pending[approval_id] = _Pending(
            context.user_id,
            context.session_id,
            tool,
            future,
            now,
            expires=now + APPROVAL_TIMEOUT_SECONDS if expires is None else expires,
            card=dict(card or {}),
        )
        return approval_id, future

    def withdraw(self, user_id: str, approval_id: str) -> bool:
        """The app that asked gives the approval up: the wait ends as if unanswered."""
        pending = self._pending.get(approval_id)
        if pending is None or pending.user_id != user_id or pending.future.done():
            return False
        pending.future.set_result(_WITHDRAWN)
        return True

    def shorten(self, approval_id: str, until: float) -> None:
        pending = self._pending.get(approval_id)
        if pending is not None:
            pending.expires = min(pending.expires, until)

    def resolve(self, user_id: str, approval_id: str, decision: str, reason: str = "") -> bool:
        pending = self._pending.get(approval_id)
        if pending is None or pending.user_id != user_id or pending.future.done():
            return False
        if decision not in {"allow", "deny", "always"}:
            return False
        if decision == "deny":
            pending.reason = " ".join(str(reason or "").split())[:500]
        quick = decision != "deny" and time.time() - pending.created <= fast_allow_seconds()
        self._quick[user_id] = self._quick.get(user_id, 0) + 1 if quick else 0
        pending.future.set_result(decision)
        return True

    def reason(self, approval_id: str) -> str:
        pending = self._pending.get(approval_id)
        return pending.reason if pending is not None else ""

    def quick_allows(self, user_id: str) -> int:
        """Allows in a row this person gave within seconds of being asked."""
        return self._quick.get(user_id, 0)

    def close(self, approval_id: str) -> None:
        pending = self._pending.pop(approval_id, None)
        if pending is not None and not pending.future.done():
            pending.future.cancel()

    def pending_for(self, user_id: str) -> list[dict]:
        return [
            {
                "approval_id": approval_id,
                "session_id": item.session_id,
                "tool": item.tool,
                "created_at": item.created,
                "expires_at": _iso(item.expires),
                **item.card,
            }
            for approval_id, item in self._pending.items()
            if item.user_id == user_id and not item.future.done()
        ]


broker = ApprovalBroker()


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds")


async def _answer(approval_id: str, future: asyncio.Future, timeout: float, gone) -> str | None:
    """The decision, or None when no one answered: by the deadline, or within
    READER_GONE_SECONDS of the app that showed the card going away."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    if gone is not None and not gone.is_set():
        waiter = asyncio.ensure_future(gone.wait())
        try:
            await asyncio.wait({future, waiter}, timeout=timeout, return_when="FIRST_COMPLETED")
        finally:
            waiter.cancel()
    if future.done():
        return str(future.result())
    remaining = deadline - loop.time()
    if gone is not None and gone.is_set() and remaining > READER_GONE_SECONDS:
        remaining = READER_GONE_SECONDS
        broker.shorten(approval_id, time.time() + remaining)
    try:
        return str(await asyncio.wait_for(future, max(0.0, remaining)))
    except TimeoutError:
        return None


async def request_approval(
    context: ApprovalContext,
    tool_name: str,
    params: dict,
    *,
    reason: str = "",
    timeout: float | None = None,
    preview: dict | None = None,
) -> str:
    """Ask the user through the run's event sink; returns allow | deny | always."""
    decision, _said = await request_decision(
        context, tool_name, params, reason=reason, timeout=timeout, preview=preview
    )
    return str(decision)


async def request_decision(
    context: ApprovalContext,
    tool_name: str,
    params: dict,
    *,
    reason: str = "",
    timeout: float | None = None,
    preview: dict | None = None,
    scope: dict | None = None,
) -> Decision:
    """Ask the user through the run's event sink: (allow | deny | always, the reason
    they gave with a Deny), and ``.expired`` when no one answered. ``preview`` (a file change's diff)
    is shown on the prompt, and ``scope`` (approval_scope: where it acts, whether it can
    be undone). Unanswered (the deadline, the app gone, the app withdrawing it) is a deny."""
    from agents.events import emit, has_event_sink

    if not has_event_sink():
        return Decision("deny", "")
    timeout = APPROVAL_TIMEOUT_SECONDS if timeout is None else timeout
    category = tool_category(tool_name, params=params)
    expires = time.time() + timeout
    approval_id, future = broker.open(
        context,
        tool_name,
        expires,
        {"input": shown(params), "category": category, "reason": reason},
    )
    streak = broker.quick_allows(context.user_id)
    try:
        await emit(
            "approval_request",
            {
                "approval_id": approval_id,
                "tool": tool_name,
                "input": params,
                "category": category,
                "reason": reason,
                "expires_in": int(timeout),
                "expires_at": _iso(expires),
                **({"preview": preview} if preview else {}),
                **({"scope": scope} if scope else {}),
                # Asked every time, in every mode: the card offers no "Always in this chat".
                **({"always_asks": True} if tool_name in always_ask_tools() else {}),
                # Approval fatigue: the prompt suggests "Always" or a project rule.
                **({"fatigue": {"quick_allows": streak}} if streak >= fatigue_streak() else {}),
            },
            # What a value too long for one event lost on the way: the card says so.
            cuts_key="cut",
        )
        answered = await _answer(approval_id, future, timeout, context.reader_gone)
        expired = answered in (None, _WITHDRAWN)
        decision = "deny" if expired or answered is None else answered
        if expired:
            logger.info("Approval %s for %s ended with no answer", approval_id, tool_name)
        if decision == "always" and tool_name in always_ask_tools():
            # Asked every time: an "always" from a client that offered it anyway is this
            # one call, and nothing is kept for a later one.
            decision = "allow"
        if decision == "always":
            for key in always_keys(tool_name, params):
                context.always.add(key)
                if context.persist_always:
                    chat_always_store().add(context.user_id, context.session_id, key)
        said = broker.reason(approval_id) if decision == "deny" else ""
        await emit(
            "approval_resolved",
            {
                "approval_id": approval_id,
                "decision": decision,
                **({"expired": True} if expired else {}),
            },
        )
        return Decision(decision, said, expired)
    finally:
        broker.close(approval_id)


# ── "Always in this chat", kept for the chat's later messages ───────────


class ChatAlways:
    """What a person allowed "always" in one of their chats, per chat and owner.
    Erased with the chat (Mahw); each grant can be revoked."""

    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS chat_always (owner_id TEXT NOT NULL, "
                "session_id TEXT NOT NULL, tool TEXT NOT NULL, created TEXT NOT NULL, "
                "PRIMARY KEY (owner_id, session_id, tool))"
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        # A freed row is overwritten with zeros, so deleted words leave no copy in the file.
        conn.execute("PRAGMA secure_delete = ON")
        return conn

    def keys(self, owner_id: str, session_id: str) -> set[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT tool FROM chat_always WHERE owner_id = ? AND session_id = ?",
                (owner_id, session_id),
            ).fetchall()
        return {row[0] for row in rows}

    def list(self, owner_id: str, session_id: str) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT tool, created FROM chat_always WHERE owner_id = ? AND session_id = ? "
                "ORDER BY created",
                (owner_id, session_id),
            ).fetchall()
        return [{"tool": tool, "created": created} for tool, created in rows]

    def add(self, owner_id: str, session_id: str, key: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO chat_always (owner_id, session_id, tool, created) "
                "VALUES (?, ?, ?, ?)",
                (owner_id, session_id, key[:200], datetime.now(UTC).isoformat()),
            )

    def remove(self, owner_id: str, session_id: str, key: str) -> bool:
        with self._lock, self._connect() as conn:
            removed = conn.execute(
                "DELETE FROM chat_always WHERE owner_id = ? AND session_id = ? AND tool = ?",
                (owner_id, session_id, key),
            ).rowcount
        for context in list(_live):
            if context.user_id == owner_id and context.session_id == session_id:
                context.always.discard(key)
        return bool(removed)

    def erase_chat(self, owner_id: str, session_id: str) -> int:
        with self._lock, self._connect() as conn:
            removed = conn.execute(
                "DELETE FROM chat_always WHERE owner_id = ? AND session_id = ?",
                (owner_id, session_id),
            ).rowcount
        for context in list(_live):
            if context.user_id == owner_id and context.session_id == session_id:
                context.always.clear()
        return int(removed)


_ALWAYS_STORES: dict[str, ChatAlways] = {}
# Contexts of runs going on now, so a revoke applies at once.
_live: weakref.WeakSet[ApprovalContext] = weakref.WeakSet()


def chat_always_store() -> ChatAlways:
    path = str(Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "held_actions.db")
    if path not in _ALWAYS_STORES:
        _ALWAYS_STORES[path] = ChatAlways(path)
    return _ALWAYS_STORES[path]


def _forget_grants(owner_id: str, session_id: str, keys: set[str]) -> None:
    """Remove grants that may never be used (a tool now asked every time)."""
    try:
        store = chat_always_store()
        for key in keys:
            store.remove(owner_id, session_id, key)
    except (OSError, sqlite3.Error) as error:
        # Still never used: needs_approval asks for an always-asked tool first.
        logger.warning("A grant for a tool asked every time could not be removed: %s", error)


def kept_grants(owner_id: str, session_id: str) -> set[str]:
    """What the person allowed "always" in this chat before, less any grant for a tool
    that is now asked every time, which is removed as it is read."""
    keys = chat_always_store().keys(owner_id, session_id)
    asked = always_ask_tools()
    stale = {key for key in keys if granted_tool(key) in asked}
    if stale:
        _forget_grants(owner_id, session_id, stale)
    return keys - stale


def chat_context(owner_id: str, session_id: str, mode: str) -> ApprovalContext:
    """The approval context of a message in a web chat: a person is reading it, and
    what they allowed "always" in this chat before still holds."""
    context = ApprovalContext(owner_id, session_id, mode, interactive=True, persist_always=True)
    try:
        context.always |= kept_grants(owner_id, session_id)
    except (OSError, sqlite3.Error) as error:
        # The store lives in MIZAN_DATA_DIR; when it cannot be opened the chat goes on with
        # no remembered grants, so the person is asked again: never fewer questions, and
        # never a refused message.
        logger.warning("Earlier 'always' grants could not be read for this chat: %s", error)
    _live.add(context)
    return context


# ── Held actions: decisions for runs no one is watching ──────────────────

HELD_TTL = timedelta(hours=24)


def params_digest(params: dict) -> str:
    return hashlib.sha256(
        json.dumps(params, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


class HeldActions:
    """Actions an unattended run wanted to take, waiting for their owner.

    Each is stored with the exact parameters and their SHA-256; a decision is
    accepted once, by the owner, before it expires, and only if the stored
    parameters still match their digest. One past its time is marked ``expired``
    (kept, never silently dropped), and its owner is reminded once at half its time.

    Dual control (``needs`` 2): the owner AND a different administrator must allow
    it, in either order; a Deny by either ends it."""

    def __init__(self, path: str | None = None):
        directory = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))
        self.path = path or str(directory / "held_actions.db")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS held (
                    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, origin TEXT NOT NULL,
                    session_id TEXT NOT NULL, tool TEXT NOT NULL, params TEXT NOT NULL,
                    params_sha256 TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL,
                    expires TEXT NOT NULL, status TEXT NOT NULL, decided TEXT,
                    decided_via TEXT, result TEXT);
                CREATE INDEX IF NOT EXISTS idx_held_owner ON held(owner_id, status);
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(held)")}
            for column, kind in (
                ("needs", "INTEGER NOT NULL DEFAULT 1"),
                ("approvals", "TEXT NOT NULL DEFAULT '[]'"),
                ("reminded", "INTEGER NOT NULL DEFAULT 0"),
                ("denied_reason", "TEXT"),
            ):
                if column not in columns:
                    conn.execute(f"ALTER TABLE held ADD COLUMN {column} {kind}")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        # A freed row is overwritten with zeros, so deleted words leave no copy in the file.
        conn.execute("PRAGMA secure_delete = ON")
        return conn

    def _run(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock, self._connect() as conn:
            return conn.execute(sql, params).fetchall()

    def hold(
        self,
        context: ApprovalContext,
        tool: str,
        params: dict,
        reason: str = "",
        *,
        needs: int = 1,
    ) -> str:
        held_id = uuid.uuid4().hex
        now = datetime.now(UTC)
        self._run(
            "INSERT INTO held (id, owner_id, origin, session_id, tool, params, params_sha256, "
            "reason, created, expires, status, needs) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (held_id, context.user_id, context.origin or "unattended", context.session_id, tool,
             json.dumps(params, ensure_ascii=False, default=str), params_digest(params),
             reason[:300], now.isoformat(), (now + HELD_TTL).isoformat(), 2 if needs == 2 else 1),
        )  # fmt: skip
        return held_id

    @staticmethod
    def _public(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["params"] = json.loads(item["params"])
        item["result"] = json.loads(item["result"]) if item.get("result") else None
        item["approvals"] = json.loads(item.get("approvals") or "[]")
        return item

    def expire(self) -> int:
        """Mark what passed its time ``expired``: kept and listed, never run."""
        now = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            return conn.execute(
                "UPDATE held SET status = 'expired' WHERE status = 'pending' AND expires <= ?",
                (now,),
            ).rowcount

    def expired(self, owner_id: str, limit: int = 50) -> list[dict]:
        self.expire()
        rows = self._run(
            "SELECT * FROM held WHERE owner_id = ? AND status = 'expired' "
            "ORDER BY created DESC LIMIT ?",
            (owner_id, limit),
        )
        return [self._public(row) for row in rows]

    def backlog(self, owner_id: str) -> dict:
        self.expire()
        rows = self._run(
            "SELECT COUNT(*) AS n, MIN(created) AS oldest FROM held "
            "WHERE owner_id = ? AND status = 'pending'",
            (owner_id,),
        )
        return {"pending": int(rows[0]["n"]), "oldest": rows[0]["oldest"]}

    def due_reminders(self) -> dict[str, list[str]]:
        """Owners with actions waiting past half their time and not yet reminded: their
        ids. ``reminded`` marks them once the reminder was sent."""
        self.expire()
        half = (datetime.now(UTC) - HELD_TTL / 2).isoformat()
        rows = self._run(
            "SELECT id, owner_id FROM held WHERE status = 'pending' AND reminded = 0 "
            "AND created <= ?",
            (half,),
        )
        owners: dict[str, list[str]] = {}
        for row in rows:
            owners.setdefault(row[1], []).append(row[0])
        return owners

    def reminded(self, held_ids: list[str]) -> None:
        with self._lock, self._connect() as conn:
            conn.executemany("UPDATE held SET reminded = 1 WHERE id = ?", [(i,) for i in held_ids])

    def checks(self, checker: str, limit: int = 100) -> list[dict]:
        """Dual-control actions of other people still waiting for an administrator."""
        self.expire()
        rows = self._run(
            "SELECT * FROM held WHERE status = 'pending' AND needs = 2 AND owner_id != ? "
            "ORDER BY created LIMIT ?",
            (checker, limit),
        )
        return [
            item
            for item in (self._public(row) for row in rows)
            if not any(a.get("role") == "checker" for a in item["approvals"])
        ]

    def get(self, owner_id: str, held_id: str) -> dict | None:
        rows = self._run("SELECT * FROM held WHERE id = ? AND owner_id = ?", (held_id, owner_id))
        return self._public(rows[0]) if rows else None

    def pending(self, owner_id: str) -> list[dict]:
        self.expire()
        now = datetime.now(UTC).isoformat()
        rows = self._run(
            "SELECT * FROM held WHERE owner_id = ? AND status = 'pending' AND expires > ? "
            "ORDER BY created DESC LIMIT 100",
            (owner_id, now),
        )
        return [self._public(row) for row in rows]

    def claim(
        self,
        owner_id: str,
        held_id: str,
        decision: str,
        via: str = "web",
        seen: str | None = None,
        *,
        checker: str | None = None,
        reason: str = "",
    ) -> dict | None:
        """Take one pending action for a decision (allow | deny), at most once.
        ``seen`` is the start of the SHA-256 of the parameters the person was
        shown; given, the decision holds only for exactly those parameters.

        ``checker``: an administrator deciding someone else's dual-control action
        (``owner_id`` is then ignored). With two needed, the first Allow comes back
        with status ``waiting`` and the action runs only after the second."""
        if decision not in {"allow", "deny"}:
            return None
        now = datetime.now(UTC)
        with self._lock, self._connect() as conn:
            if checker is None:
                row = conn.execute(
                    "SELECT * FROM held WHERE id = ? AND owner_id = ? AND status = 'pending'",
                    (held_id, owner_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM held WHERE id = ? AND owner_id != ? AND status = 'pending' "
                    "AND needs = 2",
                    (held_id, checker),
                ).fetchone()
            if row is None or row["expires"] <= now.isoformat():
                return None
            if params_digest(json.loads(row["params"])) != row["params_sha256"]:
                return None  # changed after it was held: never run it
            if seen is not None and (len(seen) < 12 or not row["params_sha256"].startswith(seen)):
                return None  # not what the person was shown
            role = "checker" if checker is not None else "owner"
            given = json.loads(row["approvals"] or "[]")
            if decision == "allow" and int(row["needs"] or 1) == 2:
                if any(a.get("role") == role for a in given):
                    return None  # this side already allowed it
                given.append(
                    {"role": role, "by": checker or owner_id, "via": via, "at": now.isoformat()}
                )
                if {a.get("role") for a in given} != {"owner", "checker"}:
                    conn.execute(
                        "UPDATE held SET approvals = ? WHERE id = ? AND status = 'pending'",
                        (json.dumps(given), held_id),
                    )
                    return {**self._public(row), "approvals": given, "status": "waiting"}
            status = "allowed" if decision == "allow" else "denied"
            updated = conn.execute(
                "UPDATE held SET status = ?, decided = ?, decided_via = ?, approvals = ?, "
                "denied_reason = ? WHERE id = ? AND status = 'pending'",
                (status, now.isoformat(), via, json.dumps(given),
                 " ".join(reason.split())[:500] if decision == "deny" else None, held_id),
            ).rowcount  # fmt: skip
            if not updated:
                return None
        return {**self._public(row), "approvals": given, "status": status}

    def finish(self, held_id: str, result: dict) -> None:
        self._run(
            "UPDATE held SET status = 'done', result = ? WHERE id = ?",
            (json.dumps(result, ensure_ascii=False, default=str)[:20000], held_id),
        )


_HELD_STORES: dict[str, HeldActions] = {}


def held_store() -> HeldActions:
    path = str(Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "held_actions.db")
    if path not in _HELD_STORES:
        _HELD_STORES[path] = HeldActions(path)
    return _HELD_STORES[path]


_collected: ContextVar[list[dict] | None] = ContextVar("mizan_held_in_run", default=None)


@contextmanager
def collecting_held() -> Iterator[list[dict]]:
    """Collect the actions held while this block runs (shared with child tasks)."""
    found: list[dict] = []
    token = _collected.set(found)
    try:
        yield found
    finally:
        _collected.reset(token)


SHOWN_CHARS = 1500  # what fits on an approval card in a chat app


def shown(params: dict, limit: int = SHOWN_CHARS) -> dict:
    """The parameters as the person will read them before deciding, whether
    they fit whole, and the SHA-256 an approval of them is bound to."""
    text = json.dumps(params, indent=1, sort_keys=True, ensure_ascii=False, default=str)
    return {
        "text": text if len(text) <= limit else text[:limit],
        "complete": len(text) <= limit,
        "params_sha256": params_digest(params),
    }


def hold_action(
    context: ApprovalContext, tool: str, params: dict, reason: str = "", *, needs: int = 1
) -> str:
    held_id = held_store().hold(context, tool, params, reason, needs=needs)
    found = _collected.get()
    if found is not None:
        view = shown(params)
        found.append(
            {
                "id": held_id,
                "tool": tool,
                "reason": reason,
                "shown": view["text"],
                "complete": view["complete"],
                "params_sha256": view["params_sha256"],
                "needs": needs,
            }
        )
    return held_id


@contextmanager
def unattended(owner_id: str, session_id: str, origin: str) -> Iterator[ApprovalContext]:
    """Bind a deferred approval context for a run no one is watching."""
    context = ApprovalContext(
        owner_id,
        session_id,
        "ask",
        deferred=True,
        origin=origin,
        unproven=origin in UNPROVEN_CHANNELS,
    )
    with bind_approvals(context):
        yield context


def client_context(owner_id: str, session_id: str, mode: str, origin: str) -> ApprovalContext:
    """A chat message sent from a client that answers held actions after the run
    (AG-UI interrupts): the person's mode decides what needs them, as on the web, and
    what they allowed "always" in this chat still holds; nothing is asked mid-run."""
    context = ApprovalContext(
        owner_id, session_id, mode, deferred=True, attended=True, origin=origin
    )
    try:
        context.always |= kept_grants(owner_id, session_id)
    except (OSError, sqlite3.Error) as error:
        # As in chat_context: unreadable grants mean more held actions, never fewer.
        logger.warning("Earlier 'always' grants could not be read for this chat: %s", error)
    return context
