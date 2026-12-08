"""A chat answer as a new document (D-0041): the answer's words, the research
sources it was written from and each claim's Isnad grade, in Markdown."""

from __future__ import annotations

import re
from typing import Any

from .assist import _link, _web

GRADE_NAMES = {"sahih": "Sahih", "hasan": "Hasan", "daif": "Da'if", "mawdu": "Mawdu'"}
MAX_SOURCES = 50
MAX_CLAIMS = 100


class NotAnAnswer(ValueError):
    """The message is not an answer of MIZAN's with words in it."""


def _flat(text: Any) -> str:
    return " ".join(str(text or "").split())


def _sources(research: Any) -> list[str]:
    items = research.get("sources") if isinstance(research, dict) else None
    lines = []
    for item in items if isinstance(items, list) else []:
        url = str(item.get("url") or "") if isinstance(item, dict) else ""
        if _web(url):
            lines.append(f"- {_link(_flat(item.get('title')) or url, url)}")
    return lines[:MAX_SOURCES]


def _grades(summary: Any) -> list[str]:
    ledger = summary.get("ledger") if isinstance(summary, dict) else None
    lines = []
    for unit in ledger if isinstance(ledger, list) else []:
        if not isinstance(unit, dict) or unit.get("grade") not in GRADE_NAMES:
            continue
        claim = _flat(unit.get("text"))
        if claim:
            lines.append(f"- {GRADE_NAMES[unit['grade']]}: {claim}")
    return lines[:MAX_CLAIMS]


def document(messages: list[dict], message_id: str) -> tuple[str, str] | None:
    """(title, Markdown) for the answer ``message_id`` names; None when the chat has
    no such message. The title is the request the answer replied to."""
    index = next(
        (
            i
            for i, item in enumerate(messages)
            if message_id
            in (str(item.get("id")), str((item.get("metadata") or {}).get("message_id") or ""))
        ),
        None,
    )
    if index is None:
        return None
    answer = messages[index]
    text = str(answer.get("content") or "").strip()
    if answer.get("role") != "assistant" or not text:
        raise NotAnAnswer(message_id)
    metadata = answer.get("metadata")
    usage = metadata.get("usage") if isinstance(metadata, dict) else None
    usage = usage if isinstance(usage, dict) else {}
    parts = [text]
    sources = _sources(usage.get("research"))
    if sources:
        parts.append("## Sources\n\n" + "\n".join(sources))
    grades = _grades(usage.get("isnad"))
    if grades:
        parts.append("## Isnad\n\n" + "\n".join(grades))
    asked = next(
        (
            str(m.get("content") or "")
            for m in reversed(messages[:index])
            if m.get("role") == "user"
        ),
        "",
    )
    first = next((line for line in (asked or text).splitlines() if line.strip()), "")
    title = re.sub(r"^[#>*\-\s]+", "", first).strip()
    return title or "From a chat", "\n\n".join(parts)
