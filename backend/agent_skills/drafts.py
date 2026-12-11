"""The person's skill drafts and saved recorded skills (docs/skill-recorder.md).

One store per person, ``private/<sha256(owner)>/skill_drafts.sqlite3``: ``drafts`` holds
what the recorder made, each with the chat its run belongs to (Mahw erases a chat's
drafts); ``skills`` holds a saved skill's recipe (its steps and inputs), pinned to the
SKILL.md body it was saved as, so replay never runs a skill whose text changed since.
A draft is not a skill: the loader never sees it until the person presses Save.
Every connection sets ``secure_delete``, so an erased draft's bytes are overwritten.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from agent_skills import recorder

MAX_DRAFTS = 100
_LOCK = threading.Lock()


class DraftError(Exception):
    """A change the store refuses (``code`` for the caller, ``message`` for people)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _folder(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "private"
    return root / hashlib.sha256(owner.encode()).hexdigest()


def path(owner: str) -> Path:
    return _folder(owner) / "skill_drafts.sqlite3"


def _connect(owner: str) -> sqlite3.Connection:
    folder = _folder(owner)
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "skill_drafts.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA secure_delete = ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS drafts (
            id TEXT PRIMARY KEY, chat TEXT NOT NULL DEFAULT '', created REAL NOT NULL,
            updated REAL NOT NULL, data TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS drafts_chat ON drafts(chat);
        CREATE INDEX IF NOT EXISTS drafts_created ON drafts(created);
        CREATE TABLE IF NOT EXISTS skills (
            name TEXT PRIMARY KEY, digest TEXT NOT NULL, saved REAL NOT NULL,
            data TEXT NOT NULL);
        """
    )
    return conn


def shown(draft: dict) -> dict:
    """A draft as the person reviews it: with its SKILL.md and what Amanah found in it."""
    description, body = recorder.render(draft)
    return {
        **draft,
        "preview": {"description": description, "body": body},
        "findings": recorder.findings(draft),
    }


def _row(row: Any) -> dict:
    data = json.loads(row["data"])
    return {**data, "id": row["id"], "created": row["created"], "updated": row["updated"]}


def create(owner: str, draft: dict) -> dict:
    now = time.time()
    made = {key: value for key, value in draft.items() if key not in {"preview", "findings"}}
    chat = str((made.get("source") or {}).get("chat") or "")
    with _LOCK, _connect(owner) as conn:
        (count,) = conn.execute("SELECT count(*) FROM drafts").fetchone()
        if count >= MAX_DRAFTS:
            raise DraftError(
                "too_many_drafts", f"You have {MAX_DRAFTS} drafts; save or delete some first."
            )
        draft_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO drafts (id, chat, created, updated, data) VALUES (?,?,?,?,?)",
            (draft_id, chat, now, now, json.dumps(made, ensure_ascii=False)),
        )
    return shown({**made, "id": draft_id, "created": now, "updated": now})


def get(owner: str, draft_id: str) -> dict | None:
    if not path(owner).exists():
        return None
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
    return shown(_row(row)) if row is not None else None


def page(owner: str, *, limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
    if not path(owner).exists():
        return [], 0
    with _connect(owner) as conn:
        (total,) = conn.execute("SELECT count(*) FROM drafts").fetchone()
        rows = conn.execute(
            "SELECT * FROM drafts ORDER BY created DESC, id LIMIT ? OFFSET ?",
            (max(1, min(100, limit)), max(0, offset)),
        ).fetchall()
    return [shown(_row(row)) for row in rows], int(total)


def _rename(value: Any, old: str, new: str) -> Any:
    if isinstance(value, list):
        return [_rename(item, old, new) for item in value]
    if not isinstance(value, dict):
        return value
    if value.get("$") == "param" and value.get("name") == old:
        return {**value, "name": new}
    if value.get("$") == "literal":
        return value
    return {key: _rename(item, old, new) for key, item in value.items()}


def _inline(value: Any, parameter: dict) -> Any:
    """A parameter removed: its uses keep the value the person said in that run."""
    if isinstance(value, list):
        return [_inline(item, parameter) for item in value]
    if not isinstance(value, dict):
        return value
    if value.get("$") == "param" and value.get("name") == parameter["name"]:
        example = str(parameter.get("example") or "")
        case = value.get("case")
        return {"lower": example.lower(), "upper": example.upper(), "title": example.title()}.get(
            str(case), example
        )
    if value.get("$") == "literal":
        return value
    return {key: _inline(item, parameter) for key, item in value.items()}


def _references(value: Any) -> set[int]:
    if isinstance(value, list):
        return {step for item in value for step in _references(item)}
    if not isinstance(value, dict):
        return set()
    if value.get("$") in {"result", "held", "from_result"}:
        return {int(value.get("step") or 0)}
    return {step for item in value.values() for step in _references(item)}


def _shift(value: Any, removed: int) -> Any:
    if isinstance(value, list):
        return [_shift(item, removed) for item in value]
    if not isinstance(value, dict):
        return value
    if (
        value.get("$") in {"result", "held", "from_result"}
        and int(value.get("step") or 0) > removed
    ):
        return {**value, "step": int(value["step"]) - 1}
    if value.get("$") == "literal":
        return value
    return {key: _shift(item, removed) for key, item in value.items()}


def _check_words(value: str) -> None:
    """Refuse words a skill may not keep: what MIZAN's sources match as Quran or hadith
    text (named), and Arabic-script words the Quran check could not read (said so,
    claiming nothing about them)."""
    matched, read = recorder.reading(value)
    if matched:
        raise DraftError(
            "scripture",
            f"These words match {matched}, and a skill never keeps that text: give its "
            "reference (for example 94:6) and MIZAN quotes it from its source each time.",
        )
    if not read:
        raise DraftError("unchecked", UNCHECKED_EDIT)


UNCHECKED_EDIT = (
    "MIZAN could not check these Arabic words against the Quran right now, so a skill "
    "cannot keep them as written; use other words here, or try again later."
)


def _changed(draft: dict, changes: dict) -> dict:
    """The draft with the person's edits; refuses what would break it or make a change
    step run without asking."""
    made = dict(draft)
    if changes.get("name") is not None:
        name = recorder.slug(str(changes["name"]))
        if not name or len(name) > 64:
            raise DraftError("bad_name", "Use lowercase letters, digits and single hyphens.")
        made["name"] = name
    for field, limit in (("description", 1024), ("when_to_use", 500)):
        if changes.get(field) is not None:
            value = " ".join(str(changes[field]).split())
            if field == "description" and not value:
                raise DraftError("bad_description", "A skill needs a one-line description.")
            _check_words(value)
            made[field] = value[:limit]
    parameters = [dict(p) for p in made.get("parameters") or []]
    steps = [dict(s) for s in made.get("steps") or []]
    for change in changes.get("parameters") or []:
        name = str(change.get("name") or "")
        found = next((p for p in parameters if p["name"] == name), None)
        if found is None:
            raise DraftError("no_such_input", f"This draft has no input named {name}.")
        if change.get("remove"):
            if not found.get("example"):
                raise DraftError(
                    "input_needed", f"The input {name} has no recorded value to keep instead."
                )
            _check_words(str(found["example"]))  # kept instead, it would be a literal
            parameters.remove(found)
            for step in steps:
                step["arguments"] = _inline(step["arguments"], found)
            continue
        if change.get("label") is not None:
            label = " ".join(str(change["label"]).split())[:80]
            _check_words(label)
            found["label"] = label or found["label"]
        if change.get("rename") is not None:
            new = str(change["rename"]).strip()
            if not recorder._IDENT.match(new) or any(p["name"] == new for p in parameters):
                raise DraftError("bad_input_name", f"{new!r} cannot name an input here.")
            for step in steps:
                step["arguments"] = _rename(step["arguments"], name, new)
            found["name"] = new
    for change in sorted(changes.get("steps") or [], key=lambda c: -int(c.get("n") or 0)):
        number = int(change.get("n") or 0)
        found = next((s for s in steps if s["n"] == number), None)
        if found is None:
            raise DraftError("no_such_step", f"This draft has no step {number}.")
        if change.get("remove"):
            if any(number in _references(s["arguments"]) for s in steps if s["n"] > number):
                raise DraftError(
                    "step_needed", f"A later step uses step {number}'s result; remove that first."
                )
            steps.remove(found)
            for step in steps:
                if step["n"] > number:
                    step["n"] -= 1
                step["arguments"] = _shift(step["arguments"], number)
            continue
        if change.get("asks_first") is not None:
            # A step that changes something always asks; a read may be made to ask too.
            found["asks_first"] = found.get("effect") != "read" or bool(change["asks_first"])
    if not steps:
        raise DraftError("no_steps", "A skill needs at least one step.")
    made["parameters"], made["steps"] = parameters, steps
    return made


def update(owner: str, draft_id: str, changes: dict) -> dict | None:
    if not path(owner).exists():
        return None
    with _LOCK, _connect(owner) as conn:
        row = conn.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)).fetchone()
        if row is None:
            return None
        draft = _changed(_row(row), changes)
        now = time.time()
        stored = {k: v for k, v in draft.items() if k not in {"id", "created", "updated"}}
        conn.execute(
            "UPDATE drafts SET updated = ?, data = ? WHERE id = ?",
            (now, json.dumps(stored, ensure_ascii=False), draft_id),
        )
    return shown({**draft, "updated": now})


def delete(owner: str, draft_id: str) -> bool:
    if not path(owner).exists():
        return False
    with _LOCK, _connect(owner) as conn:
        return conn.execute("DELETE FROM drafts WHERE id = ?", (draft_id,)).rowcount > 0


def save(owner: str, draft_id: str) -> dict | None:
    """Write the draft as the person's skill (user scope) and keep its recipe; the draft
    leaves the drafts. A skill Amanah finds an instruction in is held until trusted."""
    from agent_skills import installer, loader

    draft = get(owner, draft_id)
    if draft is None:
        return None
    description, body = recorder.render(draft)
    matched = recorder.scripture(f"{description}\n{body}")
    if matched:
        # Every part was checked as it was made; this is the last look before writing.
        raise DraftError(
            "scripture",
            f"This skill's text holds words that match {matched}; a skill keeps only references.",
        )
    name = str(draft["name"])
    with _LOCK:
        try:
            installer.write_skill(owner, name, description, body)
        except installer.InstallError as exc:
            if "already installed" in str(exc):
                raise DraftError(
                    "name_taken", f"You already have a skill named {name}; rename this one."
                ) from None
            raise DraftError("not_saved", str(exc)[:200]) from None
        skill = next((s for s in loader.user_skills(owner) if s.name == name), None)
        if skill is None:
            raise DraftError("not_saved", "The skill was not written; try again.")
        recipe = {
            key: draft[key]
            for key in (
                "name",
                "description",
                "when_to_use",
                "source",
                "request",
                "parameters",
                "steps",
            )
        }
        with _connect(owner) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO skills (name, digest, saved, data) VALUES (?,?,?,?)",
                (name, skill.digest, time.time(), json.dumps(recipe, ensure_ascii=False)),
            )
            conn.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
    return {"name": name, "digest": skill.digest, "held": loader.held(owner, skill)}


def recipe(owner: str, name: str) -> dict | None:
    if not path(owner).exists():
        return None
    with _connect(owner) as conn:
        row = conn.execute("SELECT * FROM skills WHERE name = ?", (name,)).fetchone()
    return {**json.loads(row["data"]), "digest": row["digest"]} if row is not None else None


def recipes(owner: str) -> list[dict]:
    """Every saved recorded skill of this person, newest first."""
    if not path(owner).exists():
        return []
    with _connect(owner) as conn:
        rows = conn.execute("SELECT * FROM skills ORDER BY saved DESC").fetchall()
    return [{**json.loads(row["data"]), "digest": row["digest"]} for row in rows]


def saved_from(owner: str, session: str) -> int:
    """How many saved skills were recorded from this chat's runs."""
    return sum(
        1
        for item in recipes(owner)
        if session and (item.get("source") or {}).get("chat") == session
    )


def forget_chat(owner: str, session: str) -> int:
    """Mahw: the chat's drafts. A skill the person saved from it stays theirs (Mahw's
    receipt says so); it no longer names the chat."""
    if not session or not path(owner).exists():
        return 0
    with _LOCK, _connect(owner) as conn:
        removed = conn.execute("DELETE FROM drafts WHERE chat = ?", (session,)).rowcount
        for row in conn.execute("SELECT name, data FROM skills").fetchall():
            data = json.loads(row["data"])
            source = data.get("source") or {}
            if source.get("chat") == session:
                data["source"] = {key: value for key, value in source.items() if key != "chat"}
                conn.execute(
                    "UPDATE skills SET data = ? WHERE name = ?",
                    (json.dumps(data, ensure_ascii=False), row["name"]),
                )
    return int(removed)
