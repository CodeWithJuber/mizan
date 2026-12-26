#!/usr/bin/env python3
"""Live check of the client contract against a running MIZAN, with a real model:
what an IDE such as Barq does (docs/api-testing.md, Client tools and Approvals).

    MIZAN_LIVE_USER=... MIZAN_LIVE_PASS=... python scripts/client_contract_live.py URL

Four chats in ask mode, each on its own temporary project folder:

- allow: the card comes, Allow once, the client writes the file, the run says so.
- deny: Deny with a reason; no file is written and nothing else is asked.
- withdraw: the client gives the card up (DELETE); the run ends, nothing is pending.
- gone: the client closes the stream at the card; the server ends the wait itself.

Prints one JSON report and exits 1 when a check fails. Point it at a local or test
server only: every chat is a real model run.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

RUN_SECONDS = 300
ATTEMPTS = 3
FILES = {"allow": "hello.txt", "deny": "bye.txt", "withdraw": "maybe.txt", "gone": "gone.txt"}
GONE_SECONDS = 150  # the server's 60 s after the reader goes, and the run ending
TOOLS = [
    {
        "name": "write_file",
        "description": "Create or replace a file in the open project.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path inside the project"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
        "read_only": False,
    },
    {
        "name": "read_file",
        "description": "Read a file in the open project.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "read_only": True,
    },
]


def sign_in(client: httpx.Client) -> None:
    user, password = os.environ["MIZAN_LIVE_USER"], os.environ["MIZAN_LIVE_PASS"]
    answer = client.post("/api/auth/login", json={"username": user, "password": password})
    answer.raise_for_status()
    client.headers["Authorization"] = "Bearer " + answer.json()["token"]


def run_tool(project: Path, name: str, arguments: dict) -> tuple[str, bool]:
    """The client's own guarded run of one of its tools: inside the project only."""
    target = (project / str(arguments.get("path", ""))).resolve()
    if not target.is_relative_to(project.resolve()):
        return "Refused: the path is outside the open project.", True
    if name == "write_file":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(arguments.get("content", "")), encoding="utf-8")
        return f"Wrote {target.relative_to(project.resolve())}", False
    if name == "read_file" and target.is_file():
        return target.read_text(encoding="utf-8")[:20_000], False
    return f"No such file or tool: {name}", True


def body(content: str) -> dict:
    return {
        "session_id": f"contract-{uuid.uuid4().hex[:12]}",
        "request_id": str(uuid.uuid4()),
        "content": content,
        "permission_mode": "ask",
        "client_tools": TOOLS,
        "workspace": {"name": "contract-demo"},
    }


def events(response: httpx.Response):
    for line in response.iter_lines():
        if line.startswith("data: "):
            yield json.loads(line[6:])


def chat(client: httpx.Client, project: Path, file: str, on_card) -> dict:
    """One chat; ``on_card(approval)`` answers the card and says whether to keep reading."""
    seen: dict = {"types": [], "cards": [], "resolved": [], "tool_calls": [], "answer": ""}
    started = time.monotonic()
    prompt = f"Create a file named {file} in the open project containing exactly: hi"
    with client.stream("POST", "/api/chat/stream", json=body(prompt), timeout=RUN_SECONDS) as r:
        r.raise_for_status()
        for event in events(r):
            kind = event.get("type")
            seen["types"].append(kind)
            if kind == "approval_request":
                seen["cards"].append(
                    {k: event.get(k) for k in ("tool", "input", "expires_in", "expires_at")}
                )
                if not on_card(event):
                    break
            elif kind == "run_info":
                seen["orchestration"] = event.get("orchestration")
                seen["model"] = event.get("model")
            elif kind == "approval_resolved":
                seen["resolved"].append({k: event.get(k) for k in ("decision", "expired")})
            elif kind == "client_tool_call":
                output, failed = run_tool(project, event["name"], event.get("input") or {})
                seen["tool_calls"].append(event["name"])
                client.post(
                    f"/api/chat/client-tools/{event['call_id']}",
                    json={"output": output, "is_error": failed},
                ).raise_for_status()
            elif kind == "chat_complete":
                seen["answer"] = str(event.get("response", ""))[:400]
    seen["seconds"] = round(time.monotonic() - started, 1)
    seen["file_written"] = (project / file).is_file()
    return seen


def until_asked(run) -> dict:
    """A chat whose model used no changing tool (small models sometimes write the call out
    as text) tested nothing: run it again, at most ATTEMPTS times, and say how many."""
    for attempt in range(1, ATTEMPTS + 1):  # noqa: B007 - attempts is reported
        seen = run()
        if seen["cards"]:
            break
    return {**seen, "attempts": attempt}


def decide(client: httpx.Client, decision: str, reason: str = ""):
    def answer(card: dict) -> bool:
        client.post(
            f"/api/chat/approvals/{card['approval_id']}",
            json={"decision": decision, **({"reason": reason} if reason else {})},
        ).raise_for_status()
        return True

    return answer


def withdraw(client: httpx.Client):
    def answer(card: dict) -> bool:
        client.delete(f"/api/chat/approvals/{card['approval_id']}").raise_for_status()
        return True

    return answer


def pending(client: httpx.Client) -> list:
    return client.get("/api/chat/approvals").json()["pending"]


def gone(client: httpx.Client, project: Path) -> dict:
    """Close the stream at the card, then watch the server end the wait on its own."""
    seen = chat(client, project, FILES["gone"], lambda card: False)
    left = time.monotonic()
    waiting = pending(client)
    while pending(client) and time.monotonic() - left < GONE_SECONDS:
        time.sleep(2)
    return {
        **seen,
        "pending_after_close": [{k: p.get(k) for k in ("tool", "expires_at")} for p in waiting],
        "pending_at_end": len(pending(client)),
        "seconds_until_none_pending": round(time.monotonic() - left, 1),
    }


def asked_once(cards: list[dict]) -> bool:
    """Another file may be asked for; the call the person did not allow may not."""
    calls = [(card["tool"], json.dumps(card["input"], sort_keys=True)) for card in cards]
    return len(calls) == len(set(calls))


def checks(report: dict) -> dict:
    allow, deny, give_up, closed = (report[k] for k in ("allow", "deny", "withdraw", "gone"))
    return {
        "allow: card shown": bool(allow["cards"]),
        "every card is for the client's own tool, none makes a server project": all(
            str(c["tool"]).startswith("client__")
            for k in ("allow", "deny", "withdraw", "gone")
            for c in report[k]["cards"]
        ),
        "allow: file written by the client": allow["file_written"],
        "allow: resolved allow": {"decision": "allow", "expired": None} in allow["resolved"],
        "deny: card shown": bool(deny["cards"]),
        "deny: no file, never written": not deny["file_written"]
        and "write_file" not in deny["tool_calls"],
        "deny: the same call is not asked twice": asked_once(deny["cards"]),
        "withdraw: the same call is not asked twice": asked_once(give_up["cards"]),
        "deny: resolved deny, not expired": {"decision": "deny", "expired": None}
        in deny["resolved"],
        "withdraw: no file": not give_up["file_written"],
        "withdraw: resolved expired": any(r["expired"] for r in give_up["resolved"]),
        "withdraw: nothing pending": not pending_now(report),
        "gone: card was pending after close": bool(closed["pending_after_close"]),
        "gone: none pending at the end": closed["pending_at_end"] == 0,
        "every card says when it expires": all(
            c["expires_at"]
            for k in ("allow", "deny", "withdraw", "gone")
            for c in report[k]["cards"]
        ),
    }


def pending_now(report: dict) -> list:
    return report.get("_pending_now", [])


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8899"
    with httpx.Client(base_url=url, timeout=30) as client, tempfile.TemporaryDirectory() as tmp:
        sign_in(client)
        folders = {name: Path(tmp, name) for name in ("allow", "deny", "withdraw", "gone")}
        for folder in folders.values():
            folder.mkdir()
        answers = {
            "allow": decide(client, "allow"),
            "deny": decide(client, "deny", "Not in this project"),
            "withdraw": withdraw(client),
        }
        report: dict = {
            name: until_asked(
                lambda name=name, answer=answer: chat(client, folders[name], FILES[name], answer)
            )
            for name, answer in answers.items()
        }
        report["_pending_now"] = pending(client)
        report["gone"] = until_asked(lambda: gone(client, folders["gone"]))
    report["checks"] = checks(report)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0 if all(report["checks"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
