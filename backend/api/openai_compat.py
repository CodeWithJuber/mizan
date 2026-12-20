"""An OpenAI-compatible front for MIZAN chats: any IDE or agent that speaks the Chat
Completions API (Cursor, Continue, Cline, Zed, Aider, Open WebUI, the ``openai`` SDK)
can use MIZAN with base URL ``<server>/api/openai/v1`` and a MIZAN API key.

Each request runs the web chat's own turn (``_chat_turn``), so every gate applies, as
for AG-UI (D-0001). This module reads the request and turns the chat stream's frames,
through AG-UI's ``Translator`` (the one place frames are parsed), into OpenAI chunks
(docs/openai-api.md).
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from api import agui

# Request and chat ids are derived from the person and the messages: the same request
# resent after a network failure is never answered twice.
NAMESPACE = uuid.UUID("0c4f8a52-6d1e-4b7a-9f3c-5e2d8b1a7c64")
PREFIX = "mizan"


class CompletionRequest(BaseModel):
    """The fields MIZAN reads; anything else a client sends (temperature, stop, …) is
    accepted and ignored, as MIZAN chooses its own model settings."""

    model_config = ConfigDict(extra="ignore")

    model: str = Field(PREFIX, min_length=1, max_length=120)
    messages: list[dict[str, Any]] = Field(..., min_length=1, max_length=500)
    stream: bool = False
    n: int = 1
    tools: list[Any] | None = None
    functions: list[Any] | None = None
    tool_choice: Any = None


class Refused(ValueError):
    """A request MIZAN does not take, with the status and code to answer it."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


@dataclass
class Turn:
    chat_id: str
    text: str
    agent_id: str | None
    request_id: uuid.UUID


def _text(content: Any) -> str:
    """A message's words: a string, or the text parts of a list (images refused)."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    words = []
    for part in content:
        kind = part.get("type") if isinstance(part, dict) else None
        if kind == "text" and isinstance(part.get("text"), str):
            words.append(part["text"])
        elif kind in ("image_url", "input_image", "input_audio", "file"):
            raise Refused(400, "content_unsupported", "Send text only; attach files in the app")
    return "\n".join(words)


def _digest(value: Any) -> str:
    blob = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def agent_of(model: str) -> str | None:
    """``mizan`` is the person's default agent; ``mizan/<agent id>`` names one."""
    if model == PREFIX:
        return None
    name = model.removeprefix(PREFIX + "/")
    if name == model or not agui.THREAD.fullmatch(name):
        raise Refused(404, "model_not_found", f"Unknown model {model!r}; GET /models lists them")
    return name


def read(
    request: CompletionRequest,
    user_id: str,
    chat_header: str | None,
    idempotency_key: str | None = None,
) -> Turn:
    if request.tools or request.functions or request.tool_choice not in (None, "none"):
        raise Refused(
            400,
            "tools_unsupported",
            "MIZAN runs its own tools; it cannot call the client's. For an IDE's agent "
            "mode, connect MIZAN's MCP server instead.",
        )
    if request.n != 1:
        raise Refused(400, "n_unsupported", "MIZAN gives one answer per request (n = 1)")
    last = request.messages[-1]
    if not isinstance(last, dict) or last.get("role") != "user":
        raise Refused(400, "last_message_not_user", "The last message must be the user's")
    text = _text(last.get("content")).strip()
    if not text:
        raise Refused(400, "empty_message", "The last user message has no text")
    if chat_header is not None:
        if not agui.THREAD.fullmatch(chat_header):
            raise Refused(400, "chat_id_invalid", "X-Mizan-Chat-Id: letters, digits, - and _")
        chat_id = chat_header
    else:
        # shortcut: a conversation is known by its system message and first user message,
        # so an edited or branched history continues the stored chat; a client that
        # needs branches sends X-Mizan-Chat-Id.
        system = [m.get("content") for m in request.messages if m.get("role") == "system"]
        first = next(m.get("content") for m in request.messages if m.get("role") == "user")
        seed = f"{user_id}|{_digest(system[:1])}|{_digest(first)}"
        chat_id = "oai-" + uuid.uuid5(NAMESPACE, seed).hex
    # The same messages are often a new request (an IDE's fixed system prompt, Regenerate):
    # only the client's own Idempotency-Key marks a retry of one request.
    if idempotency_key is None:
        request_id = uuid.uuid4()
    elif 0 < len(idempotency_key) <= 200 and idempotency_key.isprintable():
        request_id = uuid.uuid5(NAMESPACE, f"{user_id}|{chat_id}|{idempotency_key}")
    else:
        raise Refused(
            400, "idempotency_key_invalid", "Idempotency-Key: 1 to 200 printable characters"
        )
    return Turn(chat_id, text, agent_of(request.model), request_id)


def held_note(held: list[dict]) -> str:
    if not held:
        return ""
    count = len(held)
    things = "action" if count == 1 else "actions"
    return (
        f"\n\n({count} {things} held for your approval: decide in the MIZAN app's chat or "
        "Settings → Oversight. Nothing held has run.)"
    )


class Stream:
    """The chat stream's frames as OpenAI ``chat.completion.chunk`` deltas."""

    def __init__(self, turn: Turn, model: str):
        self.model = model
        self.id = f"chatcmpl-{turn.request_id.hex}"
        self.created = int(time.time())
        self.translator = agui.Translator(turn.chat_id, self.id)
        self.usage: dict = {}
        self.error: tuple[str, str] | None = None

    def chunk(self, delta: dict, finish: str | None = None) -> str:
        body = {
            "id": self.id,
            "object": "chat.completion.chunk",
            "created": self.created,
            "model": self.model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }
        return f"data: {json.dumps(body, ensure_ascii=False)}\n\n"

    def deltas(self, raw: str) -> list[str]:
        """Words to send for one frame of the chat stream."""
        kind, payload = agui._frame(raw)
        if kind == "chat_complete" and isinstance(payload.get("usage"), dict):
            self.usage = payload["usage"]
        out = []
        for event in self.translator.frame(raw):
            name = type(event).__name__
            if name == "TextMessageContentEvent":
                out.append(event.delta)
            elif name == "MessagesSnapshotEvent":
                # The checked answer differs from what streamed (Sidq corrected a number
                # or quote, Amanah took words out): the client keeps the checked one.
                out.append(
                    "\n\n---\nMIZAN checked this answer and corrected it:\n\n"
                    + (self.translator.final or "")
                )
            elif name == "RunErrorEvent":
                self.error = (event.code or "run_failed", event.message)
        return out

    def answer(self, held: list[dict]) -> str:
        """The whole checked answer, for a request that did not ask to stream."""
        final = self.translator.final
        text = final if final is not None else "".join(self.translator.streamed)
        return text + held_note(held)

    def tokens(self) -> dict:
        given = int(self.usage.get("input_tokens") or self.usage.get("prompt_tokens") or 0)
        said = int(self.usage.get("output_tokens") or self.usage.get("completion_tokens") or 0)
        return {"prompt_tokens": given, "completion_tokens": said, "total_tokens": given + said}

    def completion(self, held: list[dict]) -> dict:
        return {
            "id": self.id,
            "object": "chat.completion",
            "created": self.created,
            "model": self.model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": self.answer(held)},
                    "finish_reason": "stop",
                }
            ],
            "usage": self.tokens(),
        }


def error_body(code: str, message: str, status: int) -> dict:
    """OpenAI's error shape, which its SDKs read (``error.message``)."""
    return {
        "error": {
            "message": message,
            "type": "invalid_request_error",
            "code": code,
            "status": status,
        }
    }


def models(agents: list[Any]) -> dict:
    created = int(time.time())
    listed = [{"id": PREFIX, "object": "model", "created": created, "owned_by": "mizan"}]
    listed += [
        {
            "id": f"{PREFIX}/{agent.id}",
            "object": "model",
            "created": created,
            "owned_by": "mizan",
            "name": str(getattr(agent, "name", agent.id)),
        }
        for agent in agents
    ]
    return {"object": "list", "data": listed}
