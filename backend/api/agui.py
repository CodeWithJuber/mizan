"""AG-UI: a MIZAN chat turn spoken in the Agent-User Interaction protocol 1.0.

``POST /api/agui`` (and ``/api/agui/{agent_id}``) takes AG-UI's ``RunAgentInput`` and
runs the web chat's own turn, so every gate applies (D-0001). This module reads the
input, translates the chat stream's frames into AG-UI events, and turns the actions
the run held for the person into the run's interrupts; the client's next run answers
them in ``resume`` (docs/agui.md).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from ag_ui.core import (
    PROTOCOL_VERSION,
    AssistantMessage,
    BaseEvent,
    CustomEvent,
    FunctionCall,
    Interrupt,
    MessagesSnapshotEvent,
    ReasoningEndEvent,
    ReasoningMessageContentEvent,
    ReasoningMessageEndEvent,
    ReasoningMessageStartEvent,
    ReasoningStartEvent,
    ResumeEntry,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunFinishedInterruptOutcome,
    RunStartedEvent,
    StateSnapshotEvent,
    StepFinishedEvent,
    StepStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCall,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
    ToolMessage,
)

# Request ids come from (person, thread, message): the same AG-UI message resent, in a
# retry or a resume run that carries it again, is never answered twice.
NAMESPACE = uuid.UUID("5f1d2c3a-8b7e-4e0a-9c61-2a7d4b9e0f13")
THREAD = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
# Plan mode needs the web's "Approve plan and run" button, which AG-UI has no word for.
MODES = frozenset({"auto", "auto_edits", "ask"})
# What a client may set through forwardedProps; anything else is the client's own.
PROPS = ("agent_id", "permission_mode", "workspace_id", "thinking", "stateless", "timezone")
REASON_CHARS = 500
RESULT_CHARS = 3000
# The chat's final receipt; how each claim was checked (Isnad, Sidq, Ahl al-Dhikr, …)
# is in its usage, as on the web.
CHECKS = ("completion_status", "answer_delivered", "task_verified")


@dataclass
class Message:
    id: str
    text: str
    images: list[dict] = field(default_factory=list)


@dataclass
class Turn:
    thread_id: str
    run_id: str
    message: Message | None
    resume: list[ResumeEntry]
    props: dict[str, Any]


def read_input(run: RunAgentInput) -> Turn:
    """What this run asks of MIZAN: the newest user message (MIZAN keeps the chat's
    history itself), the answers to earlier interrupts, and the props MIZAN reads.
    Raises ValueError with a message for the person."""
    if not THREAD.fullmatch(run.thread_id):
        raise ValueError("threadId must be 1-100 letters, digits, '-' or '_' (it names the chat)")
    message = None
    last = run.messages[-1] if run.messages else None
    if last is not None and last.role == "user":
        message = _user_message(last)
    props = run.forwarded_props if isinstance(run.forwarded_props, dict) else {}
    chosen = {key: props[key] for key in PROPS if props.get(key) is not None}
    mode = chosen.get("permission_mode")
    if mode is not None and mode not in MODES:
        raise ValueError("permission_mode must be auto, auto_edits or ask")
    # One answer per interrupt: the first stands (a repeat would decide nothing new).
    answers: list[ResumeEntry] = []
    for entry in run.resume or []:
        if all(entry.interrupt_id != kept.interrupt_id for kept in answers):
            answers.append(entry)
    return Turn(run.thread_id, run.run_id, message, answers, chosen)


def _user_message(last: Any) -> Message:
    content = last.content
    if isinstance(content, str):
        return _with_text(Message(last.id, content.strip()))
    texts: list[str] = []
    images: list[dict] = []
    for part in content:
        kind = getattr(part, "type", "")
        if kind == "text":
            texts.append(str(part.text))
        elif kind == "image":
            source = part.source
            if getattr(source, "type", "") != "data":
                raise ValueError("Send an image as data, not a link: MIZAN does not fetch it")
            images.append({"media_type": source.mime_type, "data": source.value})
        else:
            raise ValueError(f"MIZAN reads text and images; this message holds {kind or 'other'}")
    return _with_text(Message(last.id, "\n".join(texts).strip(), images))


def _with_text(message: Message) -> Message:
    if not message.text:
        raise ValueError("The user message has no words; say what to do with it")
    return message


def request_id(owner: str, thread_id: str, message_id: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{owner}\n{thread_id}\n{message_id}")


def decision(entry: ResumeEntry) -> tuple[str, str, str | None]:
    """(allow | deny, the person's reason, the fingerprint they saw). Anything but a
    plain yes is a no: a held action runs only when the person said so."""
    payload = entry.payload
    if entry.status != "resolved":
        return "deny", "", None
    if payload is True:
        return "allow", "", None
    if not isinstance(payload, dict):
        return "deny", "", None
    reason = payload.get("reason")
    said = reason.strip()[:REASON_CHARS] if isinstance(reason, str) else ""
    seen = payload.get("params_sha256")
    seen = seen if isinstance(seen, str) else None
    return ("allow" if payload.get("approved") is True else "deny"), said, seen


class Held:
    """The actions this run held for the person, read when it ends."""

    def __init__(self) -> None:
        self.items: list[dict] = []

    @contextmanager
    def collect(self) -> Iterator[None]:
        from security.approvals import collecting_held

        with collecting_held() as found:
            self.items = found
            yield


def interrupt(item: dict, tool_call_id: str | None) -> Interrupt:
    """One held action as an AG-UI interrupt: the exact parameters to read, and the
    answer that allows it (``{"approved": true}``, optionally with their fingerprint)."""
    from security.approvals import HELD_TTL

    tool = str(item.get("tool") or "an action")
    reason = str(item.get("reason") or "")
    lines = [f"{tool} needs your approval" + (f": {reason}" if reason else "")]
    if item.get("shown"):
        lines.append(str(item["shown"]) + ("" if item.get("complete", True) else "\n…"))
    if int(item.get("needs") or 1) > 1:
        lines.append("An administrator must allow it too.")
    return Interrupt(
        id=str(item["id"]),
        reason="tool_call",
        message="\n".join(lines),
        tool_call_id=tool_call_id,
        response_schema={
            "type": "object",
            "properties": {
                "approved": {"type": "boolean"},
                "reason": {"type": "string", "maxLength": REASON_CHARS},
                "params_sha256": {"type": "string", "const": item.get("params_sha256")},
            },
            "required": ["approved"],
        },
        expires_at=(datetime.now(UTC) + HELD_TTL).isoformat(),
    )


def _frame(raw: str) -> tuple[str, dict]:
    kind, data = "", []
    for line in raw.splitlines():
        if line.startswith("event: "):
            kind = line[7:].strip()
        elif line.startswith("data: "):
            data.append(line[6:])
    try:
        payload = json.loads("\n".join(data)) if data else {}
    except json.JSONDecodeError:
        payload = {}
    return kind, payload if isinstance(payload, dict) else {}


def _without_ids(payload: dict) -> dict:
    return {
        key: value
        for key, value in payload.items()
        if key not in ("type", "session_id", "message_id", "request_id")
    }


class Translator:
    """The chat stream's frames, in order, as AG-UI events. Every message, tool call,
    step and reasoning span it opens is closed before the run finishes (the AG-UI
    client rejects a run that leaves one open)."""

    def __init__(self, thread_id: str, run_id: str, history: list | None = None):
        self.thread_id, self.run_id = thread_id, run_id
        self.history = list(history or [])
        self.message_id = ""
        self.text_open = False
        self.streamed: list[str] = []
        self.reasoning: str | None = None
        self.spans = 0
        self.step: str | None = None
        self.calls: dict[str, dict] = {}
        self.final: str | None = None
        self.ended = False  # RUN_ERROR or RUN_FINISHED was sent

    def started(self) -> list[BaseEvent]:
        return [
            RunStartedEvent(
                thread_id=self.thread_id, run_id=self.run_id, protocol_version=PROTOCOL_VERSION
            )
        ]

    def frame(self, raw: str) -> list[BaseEvent]:
        if self.ended:
            return []
        kind, payload = _frame(raw)
        handlers: dict[str, Callable[[dict], list[BaseEvent]]] = {
            "status": self._on_status,
            "chat_stream": self._on_chat_stream,
            "thinking": self._on_thinking,
            "tool_start": self._on_tool_start,
            "tool_result": self._on_tool_result,
            "todo": self._on_todo,
            "error": self._on_error,
            "chat_complete": self._on_chat_complete,
        }
        if kind in handlers:
            return handlers[kind](payload)
        if kind in ("", "typing", "tool_use"):
            return []  # tool_use names a call tool_start describes in full
        return [CustomEvent(name=f"mizan.{kind}", value=_without_ids(payload))]

    # ── the chat stream's events ────────────────────────────────────────

    def _on_status(self, payload: dict) -> list[BaseEvent]:
        phase = payload.get("phase")
        if not isinstance(phase, str) or not phase or phase == self.step:
            return []
        events: list[BaseEvent] = self._end_step()
        self.step = phase
        return [*events, StepStartedEvent(step_name=phase)]

    def _on_chat_stream(self, payload: dict) -> list[BaseEvent]:
        chunk = payload.get("chunk")
        if not isinstance(chunk, str) or not chunk:
            return []
        events = self._end_reasoning() + self._open_text(payload)
        self.streamed.append(chunk)
        return [*events, TextMessageContentEvent(message_id=self.message_id, delta=chunk)]

    def _on_thinking(self, payload: dict) -> list[BaseEvent]:
        content = str(payload.get("content") or "").strip()
        if not content:
            return []
        events: list[BaseEvent] = []
        if self.reasoning is None:
            self.spans += 1
            self.reasoning = f"{payload.get('message_id') or self.run_id}-reasoning-{self.spans}"
            events += [
                ReasoningStartEvent(message_id=self.reasoning),
                ReasoningMessageStartEvent(message_id=self.reasoning, role="reasoning"),
            ]
        phase = payload.get("phase")
        line = f"{phase}: {content}\n" if isinstance(phase, str) and phase else f"{content}\n"
        return [*events, ReasoningMessageContentEvent(message_id=self.reasoning, delta=line)]

    def _on_tool_start(self, payload: dict) -> list[BaseEvent]:
        call_id = str(payload.get("call_id") or uuid.uuid4().hex)
        if call_id in self.calls:
            return []
        name = str(payload.get("name") or "tool")
        args = json.dumps(payload.get("input") or {}, ensure_ascii=False, default=str)
        self.calls[call_id] = {"name": name, "args": args, "input": payload.get("input")}
        return [
            ToolCallStartEvent(tool_call_id=call_id, tool_call_name=name),
            ToolCallArgsEvent(tool_call_id=call_id, delta=args),
            ToolCallEndEvent(tool_call_id=call_id),
        ]

    def _on_tool_result(self, payload: dict) -> list[BaseEvent]:
        call_id = str(payload.get("call_id") or uuid.uuid4().hex)
        events: list[BaseEvent] = []
        if call_id not in self.calls:
            events = self._on_tool_start({"call_id": call_id, "name": payload.get("name")})
        summary = payload.get("summary")
        content = str(summary) if summary else ("done" if payload.get("ok", True) else "failed")
        self.calls[call_id]["result"] = content
        return [
            *events,
            ToolCallResultEvent(
                message_id=f"{call_id}-result", tool_call_id=call_id, content=content, role="tool"
            ),
        ]

    def _on_todo(self, payload: dict) -> list[BaseEvent]:
        todos = payload.get("todos")
        return [StateSnapshotEvent(snapshot={"todos": todos if isinstance(todos, list) else []})]

    def _on_error(self, payload: dict) -> list[BaseEvent]:
        self.ended = True
        message = payload.get("message") or payload.get("error") or "The run did not finish"
        code = payload.get("code") or payload.get("error_code") or "run_failed"
        return [RunErrorEvent(message=str(message), code=str(code))]

    def _on_chat_complete(self, payload: dict) -> list[BaseEvent]:
        final = str(payload.get("response") or "")
        self.final = final
        events: list[BaseEvent] = self._end_reasoning()
        streamed = "".join(self.streamed)
        if self.text_open:
            events.append(TextMessageEndEvent(message_id=self.message_id))
            self.text_open = False
        elif final:
            events += self._open_text(payload)
            events += [
                TextMessageContentEvent(message_id=self.message_id, delta=final),
                TextMessageEndEvent(message_id=self.message_id),
            ]
            self.text_open, streamed = False, final
        if streamed != final:
            # Sidq corrected it, Nazm reshaped it, or Amanah took words out after they
            # streamed: the checked answer replaces what the client already showed.
            events.append(MessagesSnapshotEvent(messages=self._snapshot(final)))
        checks = {key: payload[key] for key in CHECKS if payload.get(key) is not None}
        events.append(
            CustomEvent(
                name="mizan.answer",
                value={
                    "message_id": self.message_id or payload.get("message_id"),
                    "agent": payload.get("agent"),
                    "checks": checks,
                    "usage": payload.get("usage") or {},
                    "workspace_id": payload.get("workspace_id"),
                    "artifacts": payload.get("artifacts") or [],
                    "images": payload.get("images") or [],
                },
            )
        )
        return events

    # ── held actions decided in this run (resume) ───────────────────────

    def decided(self, held_id: str, choice: str, outcome: dict | None) -> list[BaseEvent]:
        """One answered interrupt: the held action as a tool call, and what came of it."""
        outcome = outcome or {}
        tool = str(outcome.get("tool") or "held_action")
        status = outcome.get("status")
        if not outcome:
            content = "Nothing is waiting under this id: already decided, expired or not yours."
        elif status == "denied":
            content = "Denied: it did not run."
        elif status == "waiting":
            content = (
                f"Allowed; it runs once {outcome.get('waiting_for') or 'the other'} allows it too."
            )
        elif status == "done":
            content = json.dumps(outcome.get("result"), ensure_ascii=False, default=str)
            content = content[:RESULT_CHARS]
        else:
            content = str(outcome.get("error") or "It could not be decided.")
        call_id = f"held-{held_id}"
        self.calls[call_id] = {
            "name": tool,
            "args": json.dumps({"held": held_id}),
            "result": content,
        }
        return [
            ToolCallStartEvent(tool_call_id=call_id, tool_call_name=tool),
            ToolCallArgsEvent(
                tool_call_id=call_id, delta=json.dumps({"held": held_id, "decision": choice})
            ),
            ToolCallEndEvent(tool_call_id=call_id),
            ToolCallResultEvent(
                message_id=f"{call_id}-result", tool_call_id=call_id, content=content, role="tool"
            ),
        ]

    # ── the end ─────────────────────────────────────────────────────────

    def finish(self, held: list[dict]) -> list[BaseEvent]:
        if self.ended:
            return []
        events = self._end_reasoning()
        if self.text_open:
            events.append(TextMessageEndEvent(message_id=self.message_id))
            self.text_open = False
        events += self._end_step()
        self.ended = True
        if held:
            interrupts = [interrupt(item, self._call_for(item)) for item in held if item.get("id")]
            return [
                *events,
                RunFinishedEvent(
                    thread_id=self.thread_id,
                    run_id=self.run_id,
                    outcome=RunFinishedInterruptOutcome(type="interrupt", interrupts=interrupts),
                ),
            ]
        return [*events, RunFinishedEvent(thread_id=self.thread_id, run_id=self.run_id)]

    def failed(self, message: str = "The run could not complete") -> list[BaseEvent]:
        if self.ended:
            return []
        self.ended = True
        return [RunErrorEvent(message=message, code="agui_failed")]

    # ── helpers ─────────────────────────────────────────────────────────

    def _open_text(self, payload: dict) -> list[BaseEvent]:
        if self.text_open:
            return []
        if not self.message_id:
            self.message_id = str(payload.get("message_id") or uuid.uuid4())
        self.text_open = True
        return [TextMessageStartEvent(message_id=self.message_id, role="assistant")]

    def _end_reasoning(self) -> list[BaseEvent]:
        if self.reasoning is None:
            return []
        span, self.reasoning = self.reasoning, None
        return [ReasoningMessageEndEvent(message_id=span), ReasoningEndEvent(message_id=span)]

    def _end_step(self) -> list[BaseEvent]:
        if self.step is None:
            return []
        step, self.step = self.step, None
        return [StepFinishedEvent(step_name=step)]

    def _call_for(self, item: dict) -> str | None:
        """The tool call this run made that was held, by tool and exact parameters."""
        from security.approvals import params_digest

        for call_id, call in reversed(self.calls.items()):
            given = call.get("input")
            if (
                call.get("name") == item.get("tool")
                and isinstance(given, dict)
                and params_digest(given) == item.get("params_sha256")
            ):
                return call_id
        return None

    def _snapshot(self, final: str) -> list:
        """The client's messages, then this run's tool calls, their results and the
        checked answer."""
        messages = list(self.history)
        calls = [(call_id, call) for call_id, call in self.calls.items() if call.get("name")]
        if calls:
            messages.append(
                AssistantMessage(
                    id=f"{self.message_id}-tools",
                    role="assistant",
                    tool_calls=[
                        ToolCall(
                            id=call_id,
                            type="function",
                            function=FunctionCall(name=call["name"], arguments=call["args"]),
                        )
                        for call_id, call in calls
                    ],
                )
            )
            messages += [
                ToolMessage(
                    id=f"{call_id}-result",
                    role="tool",
                    tool_call_id=call_id,
                    content=str(call["result"]),
                )
                for call_id, call in calls
                if "result" in call
            ]
        messages.append(AssistantMessage(id=self.message_id, role="assistant", content=final))
        return messages
