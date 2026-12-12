"""Saved prompts: a person's own reusable messages, each with a name (a slug, offered
after "/" in the composer) and text that may hold variables written ``{{name}}``.

Filling is one pass: each variable is replaced by its value as written, so a value
holding ``{{x}}`` is never read as another variable. A prompt is the person's own
words, sent as their message; nothing in it is run.
"""

from __future__ import annotations

import re
import sqlite3
import time
import uuid

from personal import store

MAX_TEXT = 8000
MAX_PROMPTS = 200
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_VARIABLE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]{0,39})\s*\}\}")


class PromptError(Exception):
    def __init__(self, code: str, status: int, message: str):
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message


def variables(text: str) -> list[str]:
    return list(dict.fromkeys(match.group(1) for match in _VARIABLE.finditer(text or "")))


def fill(text: str, values: dict[str, str]) -> str:
    missing = [name for name in variables(text) if not str(values.get(name, "")).strip()]
    if missing:
        raise PromptError("prompt_values_missing", 422, "Fill in: " + ", ".join(missing))
    return _VARIABLE.sub(lambda match: str(values[match.group(1)]), text)


def _reserved() -> set[str]:
    from api.commands import COMMANDS

    return {name.lstrip("/").lower() for name in COMMANDS}


def _checked(name: str, text: str) -> tuple[str, str]:
    name = (name or "").strip()
    if not _NAME.match(name):
        raise PromptError(
            "bad_prompt_name",
            422,
            "A name is 1 to 48 small letters, digits and hyphens, starting with a letter or digit",
        )
    if name in _reserved():
        raise PromptError("reserved_name", 422, f"/{name} is one of MIZAN's own commands")
    text = (text or "").strip()
    if not text:
        raise PromptError("empty_prompt", 422, "A saved prompt needs text")
    if len(text) > MAX_TEXT:
        raise PromptError(
            "prompt_too_long", 422, f"A saved prompt holds {MAX_TEXT} characters at most"
        )
    from security import satr

    if satr.secrets_in(text):
        raise PromptError(
            "prompt_has_secret",
            422,
            "This prompt holds a password, key or token: take it out and use a {{variable}}",
        )
    return name, text


def _prompt(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "text": row["text"],
        "variables": variables(row["text"]),
        "created": row["created"],
        "updated": row["updated"],
    }


def add(owner: str, name: str, text: str) -> dict:
    name, text = _checked(name, text)
    now = time.time()
    prompt_id = uuid.uuid4().hex[:16]
    with store.lock, store.connect(owner) as conn:
        if conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] >= MAX_PROMPTS:
            raise PromptError("prompts_full", 413, f"You keep {MAX_PROMPTS} prompts at most")
        try:
            conn.execute(
                "INSERT INTO prompts (id, name, text, created, updated) VALUES (?,?,?,?,?)",
                (prompt_id, name, text, now, now),
            )
        except sqlite3.IntegrityError:
            raise PromptError("prompt_name_taken", 409, f"You already have /{name}") from None
        return _prompt(conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone())


def get(owner: str, prompt_id: str) -> dict | None:
    if not store.exists(owner):
        return None
    with store.connect(owner) as conn:
        row = conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone()
    return _prompt(row) if row else None


def update(owner: str, prompt_id: str, *, name: str | None, text: str | None) -> dict | None:
    current = get(owner, prompt_id)
    if current is None:
        return None
    name, text = _checked(
        current["name"] if name is None else name, current["text"] if text is None else text
    )
    with store.lock, store.connect(owner) as conn:
        try:
            changed = conn.execute(
                "UPDATE prompts SET name = ?, text = ?, updated = ? WHERE id = ?",
                (name, text, time.time(), prompt_id),
            ).rowcount
        except sqlite3.IntegrityError:
            raise PromptError("prompt_name_taken", 409, f"You already have /{name}") from None
        if not changed:
            return None
        return _prompt(conn.execute("SELECT * FROM prompts WHERE id = ?", (prompt_id,)).fetchone())


def remove(owner: str, prompt_id: str) -> bool:
    if not store.exists(owner):
        return False
    with store.lock, store.connect(owner) as conn:
        return bool(conn.execute("DELETE FROM prompts WHERE id = ?", (prompt_id,)).rowcount > 0)


def listing(owner: str, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
    if not store.exists(owner):
        return [], 0
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    with store.connect(owner) as conn:
        total = conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0]
        rows = conn.execute(
            "SELECT * FROM prompts ORDER BY name LIMIT ? OFFSET ?", (limit, offset)
        ).fetchall()
    return [_prompt(row) for row in rows], int(total)
