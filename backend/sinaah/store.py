"""Finished files kept per owner: bytes content-addressed under
``private/<sha256(owner)>/files/<sha256>.<form>``, indexed as an artifact of kind
``file`` whose content names each form (``api/artifacts.py``), so the Files page
and the chat read them where they read every artifact.

A file is never changed after it is made. Deleting the artifact (by its owner,
or Mahw erasing its chat) and then ``sweep`` removes bytes no artifact names.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import threading
from pathlib import Path

from . import FORMS

_MB = 1024 * 1024
MAX_FILE_BYTES = int(float(os.getenv("MIZAN_FILE_MAX_MB", "25")) * _MB)
MAX_OWNER_BYTES = int(float(os.getenv("MIZAN_FILES_MAX_MB", "500")) * _MB)

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class TooLarge(ValueError):
    code = "file_too_large"


class Missing(LookupError):
    """No such file of this owner, or not in that form."""


def _lock(owner: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(owner, threading.Lock())


def folder(owner: str) -> Path:
    from memory import mahw

    return Path(mahw.private_dir(owner)) / "files"


def _used(owner: str) -> int:
    root = folder(owner)
    if not root.is_dir():
        return 0
    return sum(path.stat().st_size for path in root.iterdir() if path.is_file())


def room(owner: str) -> int:
    """How many more bytes the owner's files may take."""
    with _lock(owner):
        return max(0, MAX_OWNER_BYTES - _used(owner))


def _write(path: Path, data: bytes) -> None:
    if path.exists():
        return  # content-addressed: the same bytes are kept once
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".part-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def put(
    owner: str,
    *,
    title: str,
    kind: str,
    session_id: str,
    forms: dict[str, tuple[bytes, str]],
) -> dict:
    """Keep a file in its forms (form -> (bytes, download name)); the first form
    is the file's own type. Returns what the chat and the API show of it."""
    from api import artifacts

    if not forms or any(form not in FORMS for form in forms):
        raise ValueError("unknown form")
    for form, (data, _name) in forms.items():
        if len(data) > MAX_FILE_BYTES:
            raise TooLarge(
                f"The {form} would be {len(data) // 1024} KB; a file may be at most "
                f"{MAX_FILE_BYTES // 1024} KB."
            )
    index: dict[str, dict] = {}
    for form, (data, name) in forms.items():
        index[form] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "content_type": FORMS[form],
            "size": len(data),
            "filename": name,
        }
    primary = next(iter(index))
    root = folder(owner)
    with _lock(owner):
        root.mkdir(parents=True, exist_ok=True)
        new = sum(
            entry["size"]
            for form, entry in index.items()
            if not (root / f"{entry['sha256']}.{form}").exists()
        )
        if _used(owner) + new > MAX_OWNER_BYTES:
            raise TooLarge(
                f"Your files would take more than {MAX_OWNER_BYTES // _MB} MB; delete "
                "some on the Files page first."
            )
        for form, (data, _name) in forms.items():
            _write(root / f"{index[form]['sha256']}.{form}", data)
        made = artifacts.create_file_artifact(
            user_id=owner,
            session_id=session_id,
            title=title,
            content_type=index[primary]["content_type"],
            size=index[primary]["size"],
            content=json.dumps({"kind": kind, "primary": primary, "forms": index}),
        )
    return card(
        {
            "id": made["id"],
            "title": title,
            "session_id": session_id,
            "created_at": made["created_at"],
        },
        {"kind": kind, "primary": primary, "forms": index},
    )


def card(row: dict, content: dict) -> dict:
    """What the chat, the API and the Files page show of a file: never where its
    bytes are kept."""
    forms, primary = content["forms"], content["primary"]
    ordered = sorted(forms, key=lambda form: form != primary)
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": "file",
        "format": content["kind"],
        "session_id": row["session_id"],
        "created_at": row.get("created_at", ""),
        "content_type": forms[primary]["content_type"],
        "size": forms[primary]["size"],
        "filename": forms[primary]["filename"],
        "forms": ordered,
        "sizes": {form: forms[form]["size"] for form in ordered},
    }


def entry(owner: str, file_id: str) -> dict:
    """The owner's file as ``card`` shows it, with its primary form and the index
    of its kept forms; ``Missing`` otherwise."""
    from api import artifacts

    found = artifacts.get_artifact(user_id=owner, artifact_id=file_id)
    if found is None or found["kind"] != "file":
        raise Missing(file_id)
    try:
        content = json.loads(found["content"])
        shown = card(found, content)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Missing(file_id) from None
    return {**shown, "primary": content["primary"], "index": content["forms"]}


def read(owner: str, file_id: str, form: str) -> bytes:
    """The bytes of one form of the owner's file, checked against its digest."""
    known = entry(owner, file_id)["index"].get(form)
    if not isinstance(known, dict) or form not in FORMS:
        raise Missing(f"{file_id}.{form}")
    path = folder(owner) / f"{known['sha256']}.{form}"
    try:
        data = path.read_bytes()
    except OSError:
        raise Missing(f"{file_id}.{form}") from None
    if hashlib.sha256(data).hexdigest() != known["sha256"]:
        raise Missing(f"{file_id}.{form}")
    return data


def remove(owner: str, file_id: str) -> bool:
    """Delete the owner's file and the bytes no other file of theirs names."""
    from api import artifacts

    entry(owner, file_id)
    removed = artifacts.delete_artifact(user_id=owner, artifact_id=file_id)
    sweep(owner)
    return bool(removed)


def _named(owner: str, db_path: str | None) -> set[str] | None:
    """``<sha256>.<form>`` of every form the owner's file artifacts name; None
    when the index cannot be read (then nothing may be removed)."""
    from api import artifacts

    path = db_path or artifacts._db_path()
    if not Path(path).exists():
        return None
    try:
        conn = sqlite3.connect(path)
    except sqlite3.Error:
        return None
    try:
        rows = conn.execute(
            "SELECT v.content FROM artifacts a JOIN artifact_versions v "
            "ON v.artifact_id = a.id AND v.version = a.current_version "
            "WHERE a.user_id = ? AND a.kind = 'file'",
            (owner,),
        ).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    named: set[str] = set()
    for (content,) in rows:
        try:
            forms = json.loads(content)["forms"]
        except (ValueError, KeyError, TypeError):
            continue
        for form, known in forms.items() if isinstance(forms, dict) else ():
            if isinstance(known, dict) and isinstance(known.get("sha256"), str):
                named.add(f"{known['sha256']}.{form}")
    return named


def sweep(owner: str, db_path: str | None = None) -> int:
    """Remove the owner's kept bytes that no file artifact names; their count.
    An unreadable index removes nothing: kept bytes no one names are harmless,
    bytes removed in error are lost."""
    root = folder(owner)
    if not root.is_dir():
        return 0
    with _lock(owner):
        named = _named(owner, db_path)
        if named is None:
            return 0
        removed = 0
        for path in root.iterdir():
            if path.is_file() and path.name not in named:
                path.unlink(missing_ok=True)
                removed += 0 if path.name.startswith(".part-") else 1
    return removed
