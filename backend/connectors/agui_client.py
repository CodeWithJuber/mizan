"""Outside AG-UI agents as connectors (transport ``agui``, docs/agui.md).

An agent built with LangGraph, CrewAI, Mastra, the Microsoft Agent Framework or any
other AG-UI 1.0 server becomes one tool for MIZAN's agents, ``mcp__<name>__run``: each
call is one AG-UI run, sent as a single POST whose answer is an SSE stream of events.
There is no session to keep. What the outside agent receives is only the message
MIZAN's agent writes (never the chat's history) and a thread id per MIZAN chat, so a
server that keeps its own threads continues the conversation. MIZAN offers it none
of its own tools. Its words come back as a connector tool's result: Satr covers secrets
in them and Amanah reads them as outside text (``amanah.untrusted``: every ``mcp__``
tool). The request goes through net_guard's pinned transport (https and public
addresses only, re-checked on every request, no redirects), like a remote MCP server.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

import httpx2
from ag_ui.core import Event, EventType, Message, ResumeEntry, RunAgentInput, UserMessage
from pydantic import TypeAdapter, ValidationError

from connectors import naming, net_guard

TOOL = "run"
SYNTHETIC = "agui_run"
MESSAGE_CHARS = 20_000
MAX_BYTES = 4_000_000  # of the event stream read from one run
MAX_EVENTS = 20_000
MAX_RESULT_CHARS = 20_000
REASON_CHARS = 500
_EVENTS: TypeAdapter[Any] = TypeAdapter(Event)
_KNOWN = frozenset(kind.value for kind in EventType)


class AguiError(Exception):
    def __init__(self, message: str, code: str = "agui_error"):
        super().__init__(message)
        self.code = code


def tool(server: dict) -> dict:
    """The one tool an AG-UI agent gives MIZAN's agents. It changes things wherever the
    outside agent does, so it is never read-only: it asks first unless the person allows it."""
    description = (
        f"[{server['name']} AG-UI agent] Ask this outside agent to do something and read "
        "its answer. It sees only `message`, never this chat, so put in everything it needs "
        "to know. If it stopped to ask the person (interrupts), ask them, then call again "
        "with their answers in `resume`."
    )
    return {
        "name": TOOL,
        "exposed": naming.tool_name(server["slug"], TOOL),
        "description": description[: naming.MAX_DESCRIPTION],
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "maxLength": MESSAGE_CHARS,
                    "description": "What to ask the outside agent, with all it needs to know",
                },
                "resume": {
                    "type": "array",
                    "maxItems": 20,
                    "description": "The person's answers to the interrupts of the last run",
                    "items": {
                        "type": "object",
                        "properties": {
                            "interrupt_id": {"type": "string"},
                            "approved": {"type": "boolean"},
                            "reason": {"type": "string", "maxLength": REASON_CHARS},
                        },
                        "required": ["interrupt_id", "approved"],
                    },
                },
            },
        },
        "read_only": False,
        "destructive": False,
        "idempotent": False,
        "synthetic": SYNTHETIC,
    }


def thread_id(user_id: str, session_id: str, server_id: str) -> str:
    """One outside thread per person, MIZAN chat and connector; the ids never leave."""
    digest = hashlib.sha256(f"{user_id}\n{session_id}\n{server_id}".encode()).hexdigest()
    return f"mizan-{digest[:32]}"


def run_input(thread: str, arguments: Any) -> RunAgentInput:
    """The AG-UI run for one call. Raises AguiError when the arguments are not the tool's
    schema (a model's arguments are never trusted to be) or ask for nothing."""
    if not isinstance(arguments, dict):
        raise AguiError("The arguments must be an object", "invalid_arguments")
    message = arguments.get("message")
    if message is not None and not isinstance(message, str):
        raise AguiError("message must be text", "invalid_arguments")
    text = (message or "").strip()
    if len(text) > MESSAGE_CHARS:
        raise AguiError(f"message is longer than {MESSAGE_CHARS} characters", "invalid_arguments")
    given = arguments.get("resume")
    if given is not None and not isinstance(given, list):
        raise AguiError("resume must be a list of answers", "invalid_arguments")
    answers: list[ResumeEntry] = []
    answered: set[str] = set()
    for item in (given or [])[:20]:
        target = item.get("interrupt_id") if isinstance(item, dict) else None
        if not isinstance(target, str) or not target.strip():
            raise AguiError("each resume answer needs an interrupt_id", "invalid_arguments")
        if target in answered:
            continue  # one answer per question: the first stands
        answered.add(target)
        approved = item.get("approved") is True
        reason = item.get("reason")
        payload = {"approved": approved} | (
            {"reason": reason[:REASON_CHARS]} if isinstance(reason, str) and reason else {}
        )
        answers.append(
            ResumeEntry(interrupt_id=item["interrupt_id"], status="resolved", payload=payload)
        )
    if not text and not answers:
        raise AguiError(
            "Give the outside agent a message (or answers in resume)", "invalid_arguments"
        )
    messages: list[Message] = (
        [UserMessage(id=str(uuid.uuid4()), role="user", content=text)] if text else []
    )
    return RunAgentInput(
        thread_id=thread,
        run_id=str(uuid.uuid4()),
        state=None,
        messages=messages,
        tools=[],
        context=[],
        forwarded_props={},
        resume=answers or None,
    )


class _Run:
    """What one run said, read from its events in order."""

    def __init__(self) -> None:
        self.texts: dict[str, list[str]] = {}
        self.tools: list[str] = []
        self.interrupts: list[dict] = []
        self.error: tuple[str, str] | None = None
        self.finished = False

    def read(self, event: Any) -> None:
        kind = str(getattr(event.type, "value", event.type))
        if kind == "TEXT_MESSAGE_START" and getattr(event, "role", "assistant") == "assistant":
            self.texts.setdefault(event.message_id, [])
        elif kind == "TEXT_MESSAGE_CONTENT" and event.message_id in self.texts:
            self.texts[event.message_id].append(event.delta)
        elif kind == "TEXT_MESSAGE_CHUNK" and getattr(event, "delta", None):
            key = event.message_id or "chunk"
            if getattr(event, "role", None) in (None, "assistant"):
                self.texts.setdefault(key, []).append(event.delta)
        elif kind in ("TOOL_CALL_START", "TOOL_CALL_CHUNK") and getattr(
            event, "tool_call_name", None
        ):
            self.tools.append(str(event.tool_call_name))
        elif kind == "RUN_ERROR":
            self.error = (str(event.message), str(event.code or "agui_run_error"))
        elif kind == "RUN_FINISHED":
            self.finished = True
            outcome = getattr(event, "outcome", None)
            for item in getattr(outcome, "interrupts", None) or []:
                self.interrupts.append(
                    {
                        "interrupt_id": item.id,
                        "reason": item.reason,
                        "message": str(item.message or "")[:2000],
                    }
                )

    def result(self, run: RunAgentInput) -> dict:
        answer = "\n\n".join("".join(parts) for parts in self.texts.values() if parts).strip()
        if self.error is not None:
            message, code = self.error
            return {"error": f"The outside agent failed: {message}"[:500], "code": code}
        if not self.finished:
            return {
                "error": "The outside agent stopped before finishing its run",
                "code": "agui_incomplete",
            }
        out: dict[str, Any] = {
            "content": answer[:MAX_RESULT_CHARS] or "(the outside agent wrote no answer)",
            "thread_id": run.thread_id,
            "run_id": run.run_id,
        }
        if self.tools:
            out["its_tools"] = list(dict.fromkeys(self.tools))[:50]
        if self.interrupts:
            out["interrupts"] = self.interrupts
            out["status"] = "waiting for the person"
        return out


async def run(
    server: dict,
    arguments: dict,
    headers: dict,
    *,
    user_id: str,
    session_id: str,
    timeout: float,
) -> dict:
    """One AG-UI run of an outside agent: its answer, the tools it says it used, and
    what it stopped to ask the person. Raises AguiError."""
    url = str(server.get("url") or "")
    request = run_input(thread_id(user_id, session_id, str(server["id"])), arguments)
    try:
        await net_guard.check_url(url, require_https=True)
    except net_guard.BlockedDestination as exc:
        raise AguiError(str(exc), "blocked_destination") from None
    body = request.model_dump_json(by_alias=True, exclude_none=True)
    seen = _Run()
    async with httpx2.AsyncClient(
        transport=net_guard.pinned_transport(),
        follow_redirects=False,
        timeout=httpx2.Timeout(timeout, connect=min(timeout, 15.0)),
        event_hooks={"request": [net_guard.connector_request_hook(url)]},
    ) as client:
        try:
            async with client.stream(
                "POST",
                url,
                content=body,
                headers={
                    **headers,
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                },
            ) as response:
                if response.status_code != 200:
                    raise AguiError(
                        f"The outside agent answered HTTP {response.status_code}",
                        f"agui_http_{response.status_code}",
                    )
                kind = response.headers.get("content-type", "")
                if not kind.startswith("text/event-stream"):
                    raise AguiError(
                        "The outside agent did not answer with an AG-UI event stream",
                        "agui_not_a_stream",
                    )
                await _read(response, seen)
        except net_guard.BlockedDestination as exc:
            # The address changed to a private one, or a request left the agent's origin.
            raise AguiError(str(exc), "blocked_destination") from None
        except httpx2.HTTPError as exc:
            raise AguiError(
                f"The outside agent could not be reached: {type(exc).__name__}"
            ) from None
    return seen.result(request)


async def _lines(response: httpx2.Response):
    """The stream's lines, counted in bytes as they arrive: a line that never ends cannot
    grow past MAX_BYTES (``aiter_lines`` would keep buffering it)."""
    received, pending = 0, b""
    async for chunk in response.aiter_bytes():
        received += len(chunk)
        if received > MAX_BYTES:
            raise AguiError("The outside agent's answer is too long", "agui_too_long")
        pending += chunk
        *whole, pending = pending.split(b"\n")
        for line in whole:
            yield line.rstrip(b"\r").decode("utf-8", errors="replace")
    if pending:
        yield pending.rstrip(b"\r").decode("utf-8", errors="replace")


async def _read(response: httpx2.Response, seen: _Run) -> None:
    events, data = 0, []
    async for line in _lines(response):
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
            continue
        if line or not data:
            continue  # comments, event names and ids; a blank line ends an event
        events += 1
        if events > MAX_EVENTS:
            raise AguiError("The outside agent sent too many events", "agui_too_long")
        _event(seen, data)
        data = []
        if seen.error is not None or seen.finished:
            return
    if data:  # the last event, with no blank line after it
        _event(seen, data)


def _event(seen: _Run, data: list[str]) -> None:
    try:
        raw = json.loads("\n".join(data))
    except json.JSONDecodeError:
        raise AguiError(
            "The outside agent sent an event that is not JSON", "agui_bad_event"
        ) from None
    if not isinstance(raw, dict) or raw.get("type") not in _KNOWN:
        return  # an event of a later AG-UI version: skipped, as AG-UI clients do
    try:
        event = _EVENTS.validate_python(raw)
    except ValidationError:
        raise AguiError(
            f"The outside agent sent a {raw['type']} event AG-UI 1.0 does not accept",
            "agui_bad_event",
        ) from None
    seen.read(event)
