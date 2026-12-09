"""Qira'ah (قراءة, reading): documents attached to a chat message, read on MIZAN's server.

A PDF is read from its text layer (PyMuPDF); plain text, Markdown and CSV are read as
UTF-8. The kind comes from the file's own bytes, never from its name. A PDF with no text
layer (a scan) is refused in plain words: there is no OCR yet. Word, Excel and PowerPoint
files are refused too, since no library MIZAN has reads them.

The text reaches the model as outside data: each document in Amanah's fence, so Amanah
reads it as pasted material (an instruction inside it taints the run and the model is told
not to follow it) and Fahm never reads it as the person's own words (it never maps to an
action). Each document is cut to ``MODEL_CHARS`` with a note the model reads. The chat
message keeps only each document's id (the SHA-256 of its bytes), name and kind; the text
is kept per owner beside Basar's images and erased with the chat by Mahw. Like an image, a
document is read with the turn it was sent in and the turn right after.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

MAX_DOCUMENTS = 4
MAX_BYTES = 10 * 1024 * 1024  # an attached file
MODEL_CHARS = 30_000  # of one document given to the model
MAX_PAGES = 1000  # of a PDF read for its text
_SHA = re.compile(r"^[0-9a-f]{64}$")
_KIND_NAMES = {"pdf": "PDF", "text": "text", "markdown": "Markdown", "csv": "CSV"}
_MARKDOWN = (
    re.compile(r"^#{1,6}\s+\S", re.MULTILINE),  # a heading
    re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S", re.MULTILINE),  # a list item
    re.compile(r"^```", re.MULTILINE),  # a code fence
    re.compile(r"\[[^\]\n]+\]\([^)\s]+\)"),  # a link
    re.compile(r"(\*\*|__)[^\s*_][^\n]*?\1"),  # strong emphasis
    re.compile(r"^\|.+\|\s*$", re.MULTILINE),  # a table row
    re.compile(r"^>\s", re.MULTILINE),  # a quote
)


class DocumentError(ValueError):
    """A file MIZAN cannot read as a document; the message says why in plain words."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Document:
    sha: str
    name: str
    kind: str
    text: str
    cut: bool
    pages: int = 0

    def meta(self) -> dict:
        """What the chat message keeps: an id, the name and the kind, never the text."""
        return {
            "id": self.sha,
            "name": self.name,
            "kind": self.kind,
            "chars": len(self.text),
            "cut": self.cut,
            **({"pages": self.pages} if self.pages else {}),
        }


def clean_name(name: str) -> str:
    """The file's name as shown: its last path part, no control characters, 120 at most."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[:120] or "document"


# ── what kind of file it is, from its bytes ───────────────────────────────


def _office(raw: bytes) -> str | None:
    """The office program that wrote these bytes (with its article), if one did."""
    if raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "an older Word, Excel or PowerPoint"
    if not raw.startswith(b"PK\x03\x04"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = set(archive.namelist()[:5000])
            mimetype = (
                archive.read("mimetype")[:100].decode("ascii", "replace")
                if "mimetype" in names
                else ""
            )
    except (zipfile.BadZipFile, OSError, ValueError, KeyError):
        return "a ZIP"
    if "word/document.xml" in names:
        return "a Word"
    if "xl/workbook.xml" in names:
        return "an Excel"
    if "ppt/presentation.xml" in names:
        return "a PowerPoint"
    if mimetype.startswith("application/vnd.oasis.opendocument"):
        return "an OpenDocument"
    return "a ZIP"


def _image(raw: bytes) -> bool:
    return (
        raw.startswith(b"\x89PNG\r\n\x1a\n")
        or raw.startswith(b"\xff\xd8\xff")
        or raw[:6] in (b"GIF87a", b"GIF89a")
        or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP")
    )


def _text_kind(text: str) -> str:
    """csv, markdown or text, by what the text holds."""
    lines = [line for line in text.splitlines() if line.strip()][:30]
    if len(lines) >= 2:
        for delimiter in (",", ";", "\t", "|"):
            if not all(delimiter in line for line in lines):
                continue
            try:
                widths = {len(row) for row in csv.reader(lines, delimiter=delimiter)}
            except csv.Error:
                continue
            if len(widths) == 1 and widths.pop() >= 2:
                # A Markdown table also has one width; its separator row says so.
                if delimiter == "|" and any(set(line.strip()) <= set("|-: ") for line in lines):
                    break
                return "csv"
    if sum(1 for pattern in _MARKDOWN if pattern.search(text)) >= 2 or _MARKDOWN[0].search(text):
        return "markdown"
    return "text"


# ── reading ──────────────────────────────────────────────────────────────


def _cut(text: str) -> tuple[str, bool]:
    return (text[:MODEL_CHARS], True) if len(text) > MODEL_CHARS else (text, False)


def _read_pdf(raw: bytes) -> tuple[str, bool, int]:
    try:
        import pymupdf
    except ImportError:
        raise DocumentError(
            "document_unreadable",
            "This server cannot read PDFs (its PyMuPDF package is not installed). "
            "Paste the text into the message instead.",
        ) from None
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise DocumentError(
                    "document_unreadable",
                    "This PDF is locked with a password. Save an unlocked copy and attach that.",
                )
            pages = pdf.page_count
            parts: list[str] = []
            size = 0
            for number in range(min(pages, MAX_PAGES)):
                text = pdf[number].get_text()
                parts.append(text)
                size += len(text)
                if size > MODEL_CHARS:
                    break  # the rest would be cut anyway
    except DocumentError:
        raise
    except Exception:  # noqa: BLE001 - a broken file is the person's to know, in words
        raise DocumentError(
            "document_unreadable", "This PDF could not be opened. It may be damaged."
        ) from None
    text = "\n\n".join(part.strip() for part in parts if part.strip())
    if not text.strip():
        raise DocumentError(
            "document_scanned",
            "This PDF has no text in it, only pictures of pages (a scan). MIZAN cannot read "
            "scans yet: paste its text into the message, or attach the pages as images.",
        )
    shown, cut = _cut(text)
    return shown, cut or size > MODEL_CHARS or pages > MAX_PAGES, pages


def read(name: str, raw: bytes) -> Document:
    """Read one attached file as a document, or say in plain words why it cannot be."""
    shown_name = clean_name(name)
    if not raw:
        raise DocumentError("document_unreadable", f"{shown_name} is empty.")
    if len(raw) > MAX_BYTES:
        raise DocumentError(
            "document_too_large",
            f"{shown_name} is larger than {MAX_BYTES // (1024 * 1024)} MB. "
            "Attach a smaller file or paste the part you need.",
        )
    sha = hashlib.sha256(raw).hexdigest()
    if raw.startswith(b"%PDF-"):
        text, cut, pages = _read_pdf(raw)
        return Document(sha, shown_name, "pdf", text, cut, pages)
    program = _office(raw)
    if program == "a ZIP":
        raise DocumentError(
            "document_unreadable",
            f"{shown_name} is a ZIP archive. Attach the files inside it instead.",
        )
    if program:
        raise DocumentError(
            "document_unsupported",
            f"{shown_name} is {program} file, and MIZAN cannot read those yet. "
            "Save it as PDF, or paste its text into the message.",
        )
    if _image(raw):
        raise DocumentError(
            "document_unreadable",
            f"{shown_name} is an image. Attach it with Attach images so the model can see it.",
        )
    body = raw.removeprefix(b"\xef\xbb\xbf")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = ""
    if not text.strip() or "\x00" in text:
        raise DocumentError(
            "document_unreadable",
            f"MIZAN cannot read {shown_name}. It reads PDF, plain text, Markdown and CSV "
            "saved as UTF-8.",
        )
    kind = _text_kind(text)
    shown, cut = _cut(text)
    return Document(sha, shown_name, kind, shown, cut)


def for_model(documents: Sequence[Document]) -> str:
    """The documents as the model reads them: each fenced as outside data by Amanah,
    with a note when it was cut."""
    from tadbir import amanah

    blocks = []
    for doc in documents[:MAX_DOCUMENTS]:
        kind = _KIND_NAMES.get(doc.kind, doc.kind)
        note = (
            f"\n[MIZAN: this document was cut; only its first {MODEL_CHARS:,} characters "
            "are given here. Say so if the answer may need the rest.]"
            if doc.cut
            else ""
        )
        blocks.append(
            f"Attached document {doc.name} ({kind}):\n"
            + amanah.fence(doc.text + note, f"the attached document {doc.name}")
        )
    return "\n\n".join(blocks)


# ── kept per user, beside Basar's images ─────────────────────────────────


def _root(owner: str) -> Path:
    from perception import basar

    root: Path = basar._root(owner)
    return root / "documents"


def _path(owner: str, sha: str) -> Path:
    return _root(owner) / f"{sha}.txt"


def store(owner: str, doc: Document) -> None:
    path = _path(owner, doc.sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = f"{doc.kind}\n{int(doc.cut)}\n{doc.pages}\n{doc.name}\n"
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(meta + doc.text, encoding="utf-8")
    temporary.replace(path)


def load(owner: str, sha: str) -> Document | None:
    """One of the owner's own kept documents; another person's never resolves."""
    if not _SHA.match(sha or ""):
        return None
    path = _path(owner, sha)
    try:
        kind, cut, pages, name, text = path.read_text(encoding="utf-8").split("\n", 4)
    except (OSError, ValueError):
        return None
    return Document(sha, name, kind, text, cut == "1", int(pages or 0))


def erase(owner: str, shas: Sequence[str]) -> int:
    removed = 0
    for sha in shas:
        if not _SHA.match(sha or ""):
            continue
        path = _path(owner, sha)
        if path.exists():
            path.unlink()
            removed += 1
    return removed
