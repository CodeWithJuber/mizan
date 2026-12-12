"""My knowledge: files a person uploads once and MIZAN reads in their chats.

A file belongs to one scope: ``me`` (every chat of the person), ``agent:<id>`` (only
chats with that agent) or ``project:<id>`` (only chats on that project). Its text is
read from the file and nothing in it is ever run: plain text, Markdown and CSV are
decoded; a Word file is unzipped to ``word/document.xml`` alone, refused if it declares
a DOCTYPE or an entity; a PDF's text layer is read page by page in Qira'ah's reader process
(``perception/qiraah.read_pdf_pages``: CPU and time limits, one at a time per person), never
in the API's own process. The text is
cut into overlapping passages (``knowledge.ingest.chunk_content``) kept with their page
and offset, and found again as recall is (``memory.dhikr.about``): a passage is about
the question only when it holds more than half of the information of the question's
distinctive words (above an average word of general language, Lughah's corpora), then
ranked by BM25 (``core.adaptive``). Sharing only common words with a file finds
nothing. Passages reach the model fenced by Amanah as data (``agents/base.py``).

Limits per person: ``MIZAN_MY_KNOWLEDGE_FILES`` files and ``MIZAN_MY_KNOWLEDGE_MB``
megabytes of originals; at most ``TEXT_CHARS`` characters of text in all (retrieval
reads every in-scope passage's words, ~50 µs a passage, so it stays well under a
second); one file at most ``FILE_BYTES`` and ``FILE_CHARS`` characters of text (the
rest is not read, and the file says so).
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import re
import sqlite3
import time
import uuid
import zipfile
from typing import Any
from xml.etree import ElementTree  # noqa: S405 - only after DOCTYPE/ENTITY are refused

from core.adaptive import bm25_scores, tokenize
from personal import store

FILE_BYTES = 20 * 1024 * 1024
FILE_CHARS = 1_000_000
TEXT_CHARS = 3_000_000
DOCX_XML_BYTES = 40 * 1024 * 1024
PASSAGES = 4
CHUNK = 1000
OVERLAP = 100

_SCOPE = re.compile(r"^(me|agent:[A-Za-z0-9_.-]{1,80}|project:[A-Za-z0-9_.-]{1,80})$")
_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DECLARATIONS = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_OTHER_ENCODING = re.compile(
    rb"""\s*<\?xml[^>]*\sencoding\s*=\s*["'](?!utf-?8["'])""", re.IGNORECASE
)
# Every control and line-breaking character, so a name stays one line wherever it is shown.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")


class KnowledgeError(Exception):
    """A typed refusal: ``code`` for the API envelope, ``status`` its HTTP status."""

    def __init__(self, code: str, status: int, message: str):
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message


def limits() -> dict[str, int]:
    def number(key: str, default: int, low: int, high: int) -> int:
        try:
            return max(low, min(high, int(os.getenv(key, "") or default)))
        except ValueError:
            return default

    return {
        "files": number("MIZAN_MY_KNOWLEDGE_FILES", 100, 1, 10_000),
        "mb": number("MIZAN_MY_KNOWLEDGE_MB", 100, 1, 10_000),
        "chars": TEXT_CHARS,
    }


def scope_of(scope: str) -> str:
    scope = (scope or "").strip()
    if not _SCOPE.match(scope):
        raise KnowledgeError("bad_scope", 422, "A file belongs to me, agent:<id> or project:<id>")
    return scope


def _name(name: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = " ".join(_CONTROL.sub(" ", base).split())[:200]
    return base or "file"


def one_line(name: object) -> str:
    """A file name as one plain line (rows saved before names were cleaned too)."""
    return _name(str(name or ""))


# ── reading a file ────────────────────────────────────────────────────────


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            try:
                entry = archive.getinfo("word/document.xml")
            except KeyError:
                raise KnowledgeError(
                    "unreadable_file", 415, "This zip is not a Word document"
                ) from None
            if entry.file_size > DOCX_XML_BYTES:
                raise KnowledgeError("unreadable_file", 415, "This Word document is too large")
            xml = archive.read(entry)
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError):
        raise KnowledgeError("unreadable_file", 415, "This Word document is damaged") from None
    # No document type, so no entity can be declared or expanded, in any encoding: only
    # UTF-8 is read (a BOM or a declaration of another encoding, or NUL bytes, are refused),
    # so the check below sees the same bytes the parser does.
    if (
        xml.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00"))
        or b"\x00" in xml
        or _OTHER_ENCODING.match(xml.removeprefix(b"\xef\xbb\xbf"))
    ):
        raise KnowledgeError("unreadable_file", 415, "This Word document is not saved as UTF-8")
    if _DECLARATIONS.search(xml):
        raise KnowledgeError("unreadable_file", 415, "This Word document declares entities")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 - declarations refused above
    except ElementTree.ParseError:
        raise KnowledgeError("unreadable_file", 415, "This Word document is damaged") from None
    paragraphs = []
    for paragraph in root.iter(f"{_WORD_NS}p"):
        parts = []
        for node in paragraph.iter():
            if node.tag == f"{_WORD_NS}t" and node.text:
                parts.append(node.text)
            elif node.tag == f"{_WORD_NS}tab":
                parts.append("\t")
            elif node.tag in (f"{_WORD_NS}br", f"{_WORD_NS}cr"):
                parts.append("\n")
        paragraphs.append("".join(parts))
    return "\n".join(paragraphs)


def _decoded(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = ""
        if text and "\x00" not in text:
            return text
        if not data.strip():
            return ""
    raise KnowledgeError(
        "unreadable_file", 415, "MIZAN reads PDF, Word (.docx), Markdown, CSV and plain text"
    )


def read(name: str, data: bytes) -> tuple[str, list[tuple[int | None, str]]]:
    """(kind, [(page, text)]) of a file that is not a PDF: its text, read and never run.
    A PDF is read by :func:`read_file`, in Qira'ah's reader process, never here."""
    lower = name.lower()
    if data.startswith(b"%PDF-"):
        raise KnowledgeError(
            "unreadable_file", 415, "A PDF is read in MIZAN's reader process (read_file)"
        )
    if data.startswith(b"PK\x03\x04"):
        return "docx", [(None, _docx(data))]
    text = _decoded(data)
    if lower.endswith((".md", ".markdown")):
        kind = "markdown"
    elif lower.endswith((".csv", ".tsv")):
        kind = "csv"
    else:
        kind = "text"
    return kind, [(None, text)]


async def read_file(owner: str, name: str, data: bytes) -> tuple[str, list[tuple[int | None, str]]]:
    """(kind, [(page, text)]): any file read and never run. A PDF goes to the reader
    process of Qira'ah (limited CPU and memory, a slot per person), a Word file is
    unzipped to its text alone, the rest is decoded."""
    if not data.startswith(b"%PDF-"):
        return await asyncio.to_thread(read, name, data)
    from perception import qiraah

    try:
        pages, _cut, _count = await qiraah.read_pdf_pages(name, data, owner=owner, chars=FILE_CHARS)
    except qiraah.DocumentError as exc:
        status = 429 if exc.code == "document_busy" else 415
        raise KnowledgeError("unreadable_file", status, str(exc)) from None
    return "pdf", [(number, text) for number, text in pages]


def _passages(pages: list[tuple[int | None, str]]) -> tuple[list[tuple[Any, int, str]], int, bool]:
    """([(page, start, text)], characters kept, whether the text was cut)."""
    from knowledge.ingest import chunk_content

    out: list[tuple[Any, int, str]] = []
    kept = 0
    cut = False
    for page, raw in pages:
        text = _CONTROL.sub("", raw or "").replace("\r\n", "\n")
        text = re.sub(r"\n{3,}", "\n\n", text)
        if kept + len(text) > FILE_CHARS:
            text, cut = text[: max(0, FILE_CHARS - kept)], True
        kept += len(text)
        cursor, reached = 0, -1
        for chunk in chunk_content(text, CHUNK, OVERLAP):
            if not chunk.strip():
                continue
            start = text.find(chunk, cursor)
            if start < 0:
                start = max(cursor, 0)
            if start + len(chunk) <= reached:
                continue  # a tail already inside the passage before it
            out.append((page, start, chunk))
            reached = start + len(chunk)
            cursor = start + 1
        if cut:
            break
    return out, kept, cut


# ── the store ─────────────────────────────────────────────────────────────


def _file(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "scope": row["scope"],
        "name": row["name"],
        "kind": row["kind"],
        "sha": row["sha"],
        "size": row["size"],
        "chars": row["chars"],
        "chunks": row["chunks"],
        "truncated": bool(row["truncated"]),
        "status": row["status"],
        "error": row["error"],
        "created": row["created"],
        "updated": row["updated"],
    }


def _index(conn: sqlite3.Connection, file_id: str, passages: list[tuple[Any, int, str]]) -> None:
    conn.execute("DELETE FROM chunks WHERE file_id = ?", (file_id,))
    conn.executemany(
        "INSERT INTO chunks (id, file_id, seq, page, start, text, terms) VALUES (?,?,?,?,?,?,?)",
        [
            (f"{file_id}-{seq}", file_id, seq, page, start, text, " ".join(tokenize(text)))
            for seq, (page, start, text) in enumerate(passages)
        ],
    )


def _room(conn: sqlite3.Connection, size: int, chars: int) -> None:
    """Refuse a file the person's limits leave no room for."""
    allowed = limits()
    files, held, text = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(size), 0), COALESCE(SUM(chars), 0) FROM files"
    ).fetchone()
    if files >= allowed["files"]:
        raise KnowledgeError(
            "knowledge_full", 413, f"You keep {allowed['files']} files at most: remove one first"
        )
    if size > FILE_BYTES or held + size > allowed["mb"] * 1024 * 1024:
        raise KnowledgeError(
            "knowledge_full",
            413,
            f"Your files may hold {allowed['mb']} MB in all, one file "
            f"{FILE_BYTES // (1024 * 1024)} MB: remove a file or upload a smaller one",
        )
    if text + chars > TEXT_CHARS:
        raise KnowledgeError(
            "knowledge_full",
            413,
            f"Your files may hold {TEXT_CHARS:,} characters of text in all: remove a file",
        )


def _known(owner: str, scope: str, data: bytes) -> dict | None:
    """The file already kept in the scope with these bytes; refuses when the person's
    limits leave no room for another, before anything is read."""
    sha = hashlib.sha256(data).hexdigest()
    with store.connect(owner) as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE scope = ? AND sha = ?", (scope, sha)
        ).fetchone()
        if row is not None:
            return _file(row)
        _room(conn, len(data), 0)
    return None


async def add_file(owner: str, scope: str, name: str, data: bytes) -> tuple[dict, bool]:
    """:func:`add` for any file, a PDF included (read in Qira'ah's reader process)."""
    scope = scope_of(scope)
    name = _name(name)
    known = await asyncio.to_thread(_known, owner, scope, data)
    if known is not None:
        return known, False
    parsed = await read_file(owner, name, data)
    return await asyncio.to_thread(add, owner, scope, name, data, parsed)


def add(
    owner: str,
    scope: str,
    name: str,
    data: bytes,
    parsed: tuple[str, list[tuple[int | None, str]]] | None = None,
) -> tuple[dict, bool]:
    """Keep a file in the scope: (the file, whether it is new). The same bytes in the
    same scope are kept once: the first file is returned. ``parsed``: the file already
    read by :func:`read_file` (a PDF is never read here)."""
    scope = scope_of(scope)
    name = _name(name)
    sha = hashlib.sha256(data).hexdigest()
    known = _known(owner, scope, data)
    if known is not None:
        return known, False
    # Read outside the lock: a large file must not hold up anyone else's upload.
    kind, pages = parsed or read(name, data)
    passages, chars, cut = _passages(pages)
    if not passages:
        raise KnowledgeError(
            "empty_file",
            422,
            "MIZAN found no text in this file"
            + (
                " (a scanned PDF has none: its text must be typed or copied)"
                if kind == "pdf"
                else ""
            ),
        )
    with store.lock, store.connect(owner) as conn:
        row = conn.execute(
            "SELECT * FROM files WHERE scope = ? AND sha = ?", (scope, sha)
        ).fetchone()
        if row is not None:
            return _file(row), False
        _room(conn, len(data), chars)
        original = store.originals(owner) / sha
        if not original.exists():
            original.write_bytes(data)
        now = time.time()
        file_id = uuid.uuid4().hex[:16]
        conn.execute(
            "INSERT INTO files (id, scope, name, kind, sha, size, chars, chunks, truncated, "
            "status, error, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (file_id, scope, name, kind, sha, len(data), chars, len(passages), int(cut),
             "ready", None, now, now),
        )  # fmt: skip
        _index(conn, file_id, passages)
        stored = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        return _file(stored), True


def get(owner: str, file_id: str) -> dict | None:
    if not store.exists(owner):
        return None
    with store.connect(owner) as conn:
        row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    return _file(row) if row else None


def listing(
    owner: str, scope: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    if not store.exists(owner):
        return [], 0
    limit, offset = max(1, min(int(limit), 200)), max(0, int(offset))
    where, params = ("WHERE scope = ?", [scope_of(scope)]) if scope else ("", [])
    with store.connect(owner) as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM files {where}", params).fetchone()[0]  # noqa: S608
        rows = conn.execute(
            f"SELECT * FROM files {where} ORDER BY created DESC, id LIMIT ? OFFSET ?",  # noqa: S608
            [*params, limit, offset],
        ).fetchall()
    return [_file(row) for row in rows], int(total)


def usage(owner: str) -> dict:
    files = size = chars = 0
    if store.exists(owner):
        with store.connect(owner) as conn:
            files, size, chars = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(size), 0), COALESCE(SUM(chars), 0) FROM files"
            ).fetchone()
    return {"files": int(files), "bytes": int(size), "chars": int(chars), "limits": limits()}


def scopes_used(owner: str) -> list[str]:
    if not store.exists(owner):
        return []
    with store.connect(owner) as conn:
        return [row[0] for row in conn.execute("SELECT DISTINCT scope FROM files ORDER BY scope")]


def _original(owner: str, file_id: str) -> tuple[sqlite3.Row, bytes] | None:
    if not store.exists(owner):
        return None
    with store.connect(owner) as conn:
        row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        return None
    try:
        return row, (store.originals(owner) / row["sha"]).read_bytes()
    except OSError:
        raise KnowledgeError(
            "original_missing", 409, "The file's original is gone: upload it again"
        ) from None


def _failed(owner: str, file_id: str, message: str) -> None:
    with store.lock, store.connect(owner) as conn:
        conn.execute(
            "UPDATE files SET status = 'failed', error = ?, updated = ? WHERE id = ?",
            (message, time.time(), file_id),
        )


async def reindex_file(owner: str, file_id: str) -> dict | None:
    """Read the kept original again (a PDF in Qira'ah's reader process) and rebuild the
    file's passages; None when the person has no such file."""
    found = await asyncio.to_thread(_original, owner, file_id)
    if found is None:
        return None
    row, data = found
    try:
        parsed = await read_file(owner, row["name"], data)
    except KnowledgeError as refused:
        await asyncio.to_thread(_failed, owner, file_id, refused.message)
        raise
    return await asyncio.to_thread(reindex, owner, file_id, parsed)


def reindex(
    owner: str,
    file_id: str,
    parsed: tuple[str, list[tuple[int | None, str]]] | None = None,
) -> dict | None:
    """Rebuild the file's passages from its kept original (``parsed``: already read)."""
    found = _original(owner, file_id)
    if found is None:
        return None
    row, data = found
    try:
        _kind, pages = parsed or read(row["name"], data)
        passages, chars, cut = _passages(pages)
    except KnowledgeError as refused:
        _failed(owner, file_id, refused.message)
        raise
    with store.lock, store.connect(owner) as conn:
        _index(conn, file_id, passages)
        conn.execute(
            "UPDATE files SET chars = ?, chunks = ?, truncated = ?, status = 'ready', "
            "error = NULL, updated = ? WHERE id = ?",
            (chars, len(passages), int(cut), time.time(), file_id),
        )
        return _file(conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone())


def _erase(
    owner: str, conn: sqlite3.Connection, rows: list[sqlite3.Row]
) -> tuple[int, int, list[str]]:
    """Delete the files' rows and passages, and each original no other file shares:
    (files, passages, the erased texts)."""
    texts: list[str] = []
    passages = 0
    for row in rows:
        texts.extend(
            chunk[0]
            for chunk in conn.execute("SELECT text FROM chunks WHERE file_id = ?", (row["id"],))
        )
        passages += conn.execute("DELETE FROM chunks WHERE file_id = ?", (row["id"],)).rowcount
        conn.execute("DELETE FROM files WHERE id = ?", (row["id"],))
        if conn.execute("SELECT 1 FROM files WHERE sha = ?", (row["sha"],)).fetchone() is None:
            (store.folder_path(owner) / "knowledge" / row["sha"]).unlink(missing_ok=True)
    return len(rows), passages, texts


def _checked(
    owner: str, kind: str, scope: str, files: int, passages: int, texts: list[str]
) -> dict:
    """Mahw's receipt: 20-character pieces of the erased text searched for in the
    person's store file itself (``secure_delete`` must leave none) and in the files
    kept (the same words in a file kept explain themselves)."""
    from memory import mahw

    probes = mahw.pieces(texts)
    kept_text = ""
    raw = b""
    if store.exists(owner):
        with store.connect(owner) as conn:
            kept_text = "\n".join(row[0] for row in conn.execute("SELECT text FROM chunks"))
        try:
            raw = store.database(owner).read_bytes()
        except OSError:
            raw = b""
    flat = " ".join(kept_text.split())  # as ``mahw.pieces`` reads the erased text
    explained = [piece for piece in probes if piece in flat]
    traces = sum(1 for piece in probes if piece not in flat and piece.encode() in raw)
    return dict(
        mahw.record(
            owner,
            kind,
            scope,
            {"files": files, "chunks": passages},
            len(probes),
            traces,
            {"my knowledge": traces} if traces else {},
            [f"{len(explained)} piece(s) also in files you kept"] if explained else [],
        )
    )


def remove(owner: str, file_id: str) -> dict | None:
    """Erase one file (its text, passages and original) and return Mahw's receipt;
    None when the person has no such file."""
    if not store.exists(owner):
        return None
    with store.lock:
        with store.connect(owner) as conn:
            row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
            if row is None:
                return None
            files, passages, texts = _erase(owner, conn, [row])
        return _checked(owner, "knowledge_file", row["name"], files, passages, texts)


def forget_scope(owner: str, scope: str) -> int:
    """Erase every file of an agent or project scope (the agent or project is gone)."""
    scope = scope_of(scope)
    if not store.exists(owner):
        return 0
    with store.lock:
        with store.connect(owner) as conn:
            rows = conn.execute("SELECT * FROM files WHERE scope = ?", (scope,)).fetchall()
            if not rows:
                return 0
            files, passages, texts = _erase(owner, conn, rows)
        _checked(owner, "knowledge_scope", scope, files, passages, texts)
    return files


# ── finding passages ─────────────────────────────────────────────────────


def retrieve(owner: str, query: str, scopes: list[str], limit: int = PASSAGES) -> list[dict]:
    """The passages of the person's files in these scopes that speak of the query, best
    first: each with its file, scope, page and words, cited under the answer."""
    from tadbir.ahl_dhikr import average_information, information

    wanted = [scope for scope in dict.fromkeys(scopes) if _SCOPE.match(scope or "")]
    asked = set(tokenize(query or ""))
    if not wanted or not asked or not store.exists(owner):
        return []
    marks = ",".join("?" * len(wanted))
    with store.connect(owner) as conn:
        rows = conn.execute(
            "SELECT chunks.id, chunks.terms FROM chunks JOIN files ON files.id = chunks.file_id "  # noqa: S608
            f"WHERE files.scope IN ({marks}) AND files.status = 'ready'",
            wanted,
        ).fetchall()
    if not rows:
        return []
    terms = [row[1].split() for row in rows]
    sets = [set(words) for words in terms]
    used = set().union(*sets)
    floor = average_information()
    distinctive = {
        word: information(word) for word in asked if word in used and information(word) > floor
    }
    needed = sum(distinctive.values())
    if needed <= 0:
        return []
    held = [sum(value for word, value in distinctive.items() if word in words) for words in sets]
    chosen = [index for index, value in enumerate(held) if 2 * value > needed]
    if not chosen:
        return []
    scores = bm25_scores(list(distinctive), terms)
    best = sorted(chosen, key=lambda index: (held[index], scores[index]), reverse=True)[:limit]
    ids = [rows[index][0] for index in best]
    with store.connect(owner) as conn:
        found = {
            row["id"]: row
            for row in conn.execute(
                "SELECT chunks.id, chunks.file_id, chunks.page, chunks.start, chunks.text, "  # noqa: S608
                "files.name, files.scope FROM chunks JOIN files ON files.id = chunks.file_id "
                f"WHERE chunks.id IN ({','.join('?' * len(ids))})",
                ids,
            )
        }
    return [_passage(found[chunk_id]) for chunk_id in ids if chunk_id in found]


def _passage(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "file": row["name"],
        "file_id": row["file_id"],
        "scope": row["scope"],
        "page": row["page"],
        "start": row["start"],
        "passage": row["text"],
    }


def passage(owner: str, chunk_id: str) -> dict | None:
    """A cited passage read back, word for word; None when it is no longer kept."""
    if not store.exists(owner):
        return None
    with store.connect(owner) as conn:
        row = conn.execute(
            "SELECT chunks.id, chunks.file_id, chunks.page, chunks.start, chunks.text, "
            "files.name, files.scope FROM chunks JOIN files ON files.id = chunks.file_id "
            "WHERE chunks.id = ?",
            (chunk_id,),
        ).fetchone()
    if row is None:
        return None
    found = _passage(row)
    found["text"] = found.pop("passage")
    return found
