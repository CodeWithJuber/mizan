"""Headless runs: one task sent to a MIZAN server, its answer back, nothing interactive.

``mizan run "<task>"`` (backend/cli.py) uses this. It speaks to a running server over the
same streaming route the web chat uses (``POST /api/chat/stream``, Server-Sent Events)
with a token (``MIZAN_TOKEN``, Bearer) or an API key (``MIZAN_API_KEY``), so the run goes
through every gate the web chat's does: the person's agent, permission mode, approvals,
spending limits, Waqf, receipts.

No one is there to answer a question, so an approval the run asks for is answered Deny,
with that as the reason (the agent reads it and goes another way), and a question
(elicitation) is left to time out. Choose the mode accordingly: ``plan`` reads only,
``auto`` acts within the person's rules. Many runs can go in parallel from a shell; each
is its own chat unless ``session`` names one.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

NO_ONE = "headless run: no one is here to approve it; go another way or say what is needed"


@dataclass
class Outcome:
    ok: bool
    answer: str = ""
    session: str = ""
    usage: dict = field(default_factory=dict)
    error: dict = field(default_factory=dict)
    denied: list[str] = field(default_factory=list)  # approvals answered Deny
    tools: list[str] = field(default_factory=list)  # tools the run started

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "answer": self.answer,
            "session_id": self.session,
            "usage": self.usage,
            "error": self.error,
            "denied": self.denied,
            "tools": self.tools,
        }


def credentials() -> dict[str, str]:
    if os.getenv("MIZAN_TOKEN"):
        return {"Authorization": f"Bearer {os.environ['MIZAN_TOKEN']}"}
    if os.getenv("MIZAN_API_KEY"):
        return {"X-API-Key": os.environ["MIZAN_API_KEY"]}
    raise ValueError("Set MIZAN_TOKEN or MIZAN_API_KEY (a key from Settings → Account)")


def base_url(url: str) -> str:
    url = url.rstrip("/").removesuffix("/api")
    if not url.startswith(("https://", "http://")):
        raise ValueError("The server's URL starts with https:// (or http:// for a local one)")
    return url


def run(
    task: str,
    *,
    url: str,
    session: str | None = None,
    project: str | None = None,
    agent: str | None = None,
    mode: str | None = None,
    timeout: float = 900.0,
    transport: httpx.BaseTransport | None = None,
    on_text: Callable[[str], None] | None = None,
) -> Outcome:
    """Send one task and read its stream to the end, or until ``timeout`` seconds pass.

    Raises ``ValueError`` (no credential, a wrong URL) and ``httpx.HTTPError`` when the
    server cannot be reached or breaks the connection. A refusal (a rejected credential
    too), a failed run or the time running out is an ``Outcome`` with ``ok`` false."""
    root = base_url(url)
    deadline = time.monotonic() + timeout
    headers = {**credentials(), "Content-Type": "application/json"}
    chat = session or f"headless-{uuid.uuid4().hex[:16]}"
    body: dict[str, Any] = {"session_id": chat, "request_id": str(uuid.uuid4()), "content": task}
    if project:
        body["workspace_id"] = project
    if agent:
        body["agent_id"] = agent
    if mode:
        body["permission_mode"] = mode
    outcome = Outcome(ok=False, session=chat)
    pieces: list[str] = []
    # The client's timeout bounds each wait; the deadline bounds the whole run, so a stream
    # that keeps sending never runs past it.
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=30.0), transport=transport) as client:
        with client.stream(
            "POST",
            f"{root}/api/chat/stream",
            json=body,
            headers={**headers, "Accept": "text/event-stream"},
        ) as response:
            if response.status_code != 200:
                response.read()
                outcome.error = {"status": response.status_code, "detail": response.text[:500]}
                return outcome
            try:
                found = _read(response, deadline, outcome, pieces, on_text, client, root, headers)
            except (TimeoutError, httpx.TimeoutException):
                outcome.error = {"code": "timeout", "message": f"no answer within {timeout:g} s"}
                outcome.answer = "".join(pieces)
                return outcome
            if found:
                return outcome
    outcome.error = outcome.error or {"message": "the stream ended without an answer"}
    outcome.answer = "".join(pieces)
    return outcome


def _read(
    response: httpx.Response,
    deadline: float,
    outcome: Outcome,
    pieces: list[str],
    on_text: Callable[[str], None] | None,
    client: httpx.Client,
    root: str,
    headers: dict[str, str],
) -> bool:
    """Read the stream into ``outcome``; True once the run answered or failed."""
    event = ""
    for line in response.iter_lines():
        if time.monotonic() >= deadline:
            raise TimeoutError
        if line.startswith("event: "):
            event = line[7:].strip()
            continue
        if not line.startswith("data: "):
            continue
        try:
            data = json.loads(line[6:])
        except ValueError:
            continue
        kind = event or str(data.get("type") or "")
        if kind == "chat_stream":
            piece = str(data.get("chunk") or "")
            pieces.append(piece)
            if on_text is not None:
                on_text(piece)
        elif kind == "tool_start":
            outcome.tools.append(str(data.get("name") or ""))
        elif kind == "approval_request":
            approval = str(data.get("approval_id") or "")
            outcome.denied.append(str(data.get("tool") or ""))
            client.post(
                f"{root}/api/chat/approvals/{approval}",
                json={"decision": "deny", "reason": NO_ONE},
                headers=headers,
            )
        elif kind == "chat_complete":
            outcome.ok = bool(data.get("success", True))
            outcome.answer = str(data.get("response") or "".join(pieces))
            outcome.usage = dict(data.get("usage") or {})
            return True
        elif kind == "error":
            outcome.error = {
                k: v for k, v in data.items() if k in {"code", "message", "error_code"}
            } or {"message": str(data)[:500]}
            outcome.answer = "".join(pieces)
            return True
    return False
