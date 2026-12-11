"""Qira'ah (قراءة, reading): documents attached to a chat message, read on MIZAN's server.

A PDF is read from its text layer (PyMuPDF); plain text, Markdown and CSV are read as
UTF-8. The kind comes from the file's own bytes, never from its name. A PDF with no text
layer (a scan) is refused in plain words: there is no OCR yet. Word, Excel and PowerPoint
files are refused too, since no library MIZAN has reads them.

A file is outside input, and what it costs to read is not what its size says: a ZIP of a
few KB unpacks to gigabytes, and a PDF of a few KB can draw one form inside another until
parsing takes days. So a ZIP is named from its list of members and never unpacked, a text
is classified by patterns that run in linear time on the part the model reads, and a PDF
is parsed in a process of its own (``python -m perception.qiraah``) that limits its own CPU
time and memory before it reads anything and is killed when its wall clock runs out, as a
calendar feed is read (``taqwim/reader.py``): at most :data:`PARALLEL` at once and one of
them per person, waiting for a slot bounded too.

The text reaches the model and never Fahm. :func:`bind` holds the turn's documents (the
turn they were sent in and the next, as Basar holds images), and :func:`attach` adds them,
each in Amanah's fence with its file name inside, to the model loop's request and to the
prompts of Lisan's tasks that write (a program, an answer); the tasks that choose an
action (:data:`OWN_WORDS`) read the person's words alone, as they read pasted text. Fahm,
Tadbir's recipes, Qasd's learning, the learner's capture and "remember" are given the
person's words only, so a document never maps to an action; Amanah scans the attached
text, so an instruction inside a document still taints the run. An answer that read a
document depends on it, so nothing keyed by the request's words alone keeps it or gives it
back (Hifz, Talaqqi, Athar: :func:`current`). Each document is cut to ``MODEL_CHARS`` with
a note the model reads. The chat message keeps only each document's id (the SHA-256 of its
bytes), name and kind; the text is kept per owner beside Basar's images once the message is
saved, and erased with the chat by Mahw.
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import hashlib
import io
import json
import os
import re
import secrets
import sys
import weakref
import zipfile
from collections.abc import AsyncIterator, Iterator, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

MAX_DOCUMENTS = 4
MAX_BYTES = 10 * 1024 * 1024  # an attached file
MODEL_CHARS = 30_000  # of one document given to the model
MAX_PAGES = 300  # of a PDF read for its text
CPU_SECONDS = 5  # of one PDF's reader process
WALL_SECONDS = 8.0
MEMORY_BYTES = 1024 * 1024 * 1024
PARALLEL = 2  # PDF readers at once, per event loop; one of them per person
QUEUE_SECONDS = 30.0  # the longest a PDF waits for its reader
# Lisan's tasks that read the person's words alone: those that choose an action or its
# arguments or read the form asked for (engine.py gives them ``amanah.clean_message`` for
# the same reason), Deep research's plan (its angles are what the sub-agents search for),
# and the recap of a long run, whose request keeps its documents.
OWN_WORDS = frozenset(
    {"plan_steps", "fill_arguments", "browse_steps", "form_checks", "research_plan", "recap"}
)
_SHA = re.compile(r"^[0-9a-f]{64}$")
_KIND_NAMES = {"pdf": "PDF", "text": "text", "markdown": "Markdown", "csv": "CSV"}
_BACKEND = Path(__file__).resolve().parents[1]
_BUSY = "MIZAN is reading other PDFs just now. Send the message again in a minute."
_OPENDOCUMENT = {"content.xml", "META-INF/manifest.xml"}  # members every OpenDocument has
# Each pattern is tried at line starts or at one character it needs, and every repeat is
# bounded or kept to one line, so classifying is linear in the text's length: ``\s`` would
# cross line ends and an unbounded run would rescan the rest of the text from each start.
_MARKDOWN = (
    re.compile(r"^#{1,6}[ \t]+\S", re.MULTILINE),  # a heading
    re.compile(r"^[ \t]{0,12}(?:[-*+]|\d{1,9}[.)])[ \t]+\S", re.MULTILINE),  # a list item
    re.compile(r"^```", re.MULTILINE),  # a code fence
    re.compile(r"\[[^\[\]\n]{1,500}\]\([^()\s]{1,2000}\)"),  # a link
    re.compile(r"(\*\*|__)[^\s*_][^\n]{0,500}?\1"),  # strong emphasis
    re.compile(r"^\|[^\n]{0,4000}\|[ \t]*$", re.MULTILINE),  # a table row
    re.compile(r"^>[ \t]", re.MULTILINE),  # a quote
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


def _mimetype(archive: zipfile.ZipFile) -> str:
    """An OpenDocument's ``mimetype`` member, which its standard stores uncompressed and
    first: read only so, and only its first 100 bytes. A compressed member is never
    unpacked, since what it unpacks to is unbounded (a few KB of bzip2 is terabytes)."""
    info = archive.getinfo("mimetype")
    if info.compress_type != zipfile.ZIP_STORED or info.file_size > 100:
        return ""
    with archive.open(info) as member:
        return member.read(100).decode("ascii", "replace")


def _office(raw: bytes) -> str | None:
    """The office program that wrote these bytes (with its article), if one did, decided
    from the archive's list of members alone."""
    if raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "an older Word, Excel or PowerPoint"
    if not raw.startswith(b"PK\x03\x04"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = set(archive.namelist()[:5000])
            mimetype = _mimetype(archive) if "mimetype" in names else ""
    except (zipfile.BadZipFile, OSError, ValueError, KeyError, NotImplementedError):
        return "a ZIP"
    if "word/document.xml" in names:
        return "a Word"
    if "xl/workbook.xml" in names:
        return "an Excel"
    if "ppt/presentation.xml" in names:
        return "a PowerPoint"
    if mimetype.startswith("application/vnd.oasis.opendocument") or _OPENDOCUMENT <= names:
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


def _read_text(shown_name: str, raw: bytes) -> Document:
    """A file that is not a PDF: refused when it is an office file, an archive or an
    image, else read as UTF-8 text and classified on the part the model reads."""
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
    shown, cut = _cut(text)
    return Document(hashlib.sha256(raw).hexdigest(), shown_name, _text_kind(shown), shown, cut)


async def read(name: str, raw: bytes, *, owner: str = "") -> Document:
    """Read one attached file as a document, or say in plain words why it cannot be.
    ``owner``: whose message it came with (a PDF waits for that person's reader)."""
    shown_name = clean_name(name)
    if not raw:
        raise DocumentError("document_unreadable", f"{shown_name} is empty.")
    if len(raw) > MAX_BYTES:
        raise DocumentError(
            "document_too_large",
            f"{shown_name} is larger than {MAX_BYTES // (1024 * 1024)} MB. "
            "Attach a smaller file or paste the part you need.",
        )
    if not raw.startswith(b"%PDF-"):
        return await asyncio.to_thread(_read_text, shown_name, raw)
    sha = await asyncio.to_thread(lambda: hashlib.sha256(raw).hexdigest())
    text, cut, pages = await _read_pdf(shown_name, raw, owner)
    return Document(sha, shown_name, "pdf", text, cut, pages)


# ── a PDF, in a process of its own ───────────────────────────────────────


@dataclass
class _Gates:
    total: asyncio.Semaphore
    people: dict[str, list] = field(default_factory=dict)  # owner -> [lock, users]


_gates: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Gates] = weakref.WeakKeyDictionary()


def _gate() -> _Gates:
    loop = asyncio.get_running_loop()
    gates = _gates.get(loop)
    if gates is None:
        gates = _gates[loop] = _Gates(asyncio.Semaphore(PARALLEL))
    return gates


@contextlib.asynccontextmanager
async def _slot(owner: str) -> AsyncIterator[None]:
    """Hold one of the PARALLEL readers, and the person's own one, waiting at most
    QUEUE_SECONDS for both."""
    gates = _gate()
    person = gates.people.setdefault(owner, [asyncio.Lock(), 0])
    person[1] += 1
    try:
        async with contextlib.AsyncExitStack() as held:
            try:
                async with asyncio.timeout(QUEUE_SECONDS):
                    await held.enter_async_context(person[0])
                    await held.enter_async_context(gates.total)
            except TimeoutError:
                raise DocumentError("document_busy", _BUSY) from None
            yield
    finally:
        person[1] -= 1
        if person[1] == 0:
            gates.people.pop(owner, None)


def _too_costly(shown_name: str) -> DocumentError:
    return DocumentError(
        "document_unreadable",
        f"{shown_name} is too large or too complex for MIZAN to read. Save a simpler copy "
        "of the pages you need as PDF, or paste their text into the message.",
    )


def _answer(output: bytes, shown_name: str) -> tuple[str, bool, int]:
    """What the reader process printed, checked before it is believed."""
    try:
        answer = json.loads(output)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise _too_costly(shown_name)
    code, message = answer.get("code"), answer.get("message")
    if code in ("document_unreadable", "document_scanned") and isinstance(message, str):
        raise DocumentError(code, message[:500])
    text, cut, pages = answer.get("text"), answer.get("cut"), answer.get("pages")
    if code is not None or not (isinstance(text, str) and type(cut) is bool and type(pages) is int):
        raise _too_costly(shown_name)
    shown, over = _cut(text)
    return shown, cut or over, pages


async def _run_reader(
    shown_name: str, raw: bytes, owner: str, *extra: str, cpu: int = CPU_SECONDS,
    wall: float = WALL_SECONDS,
) -> bytes:  # fmt: skip
    """Run the reader process on ``raw`` under its limits and return what it printed."""
    async with _slot(owner):
        try:
            # -E: no PYTHON* variable reaches it; the environment holds no secret either.
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-E", "-B", "-m", "perception.qiraah", str(cpu),
                str(MEMORY_BYTES), *extra, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                cwd=str(_BACKEND), env={"PATH": os.defpath},
            )  # fmt: skip
        except OSError:  # no process to be had just now (a limit on processes or memory)
            raise DocumentError("document_busy", _BUSY) from None
        try:
            # What the reader writes is bounded by what it reads: the characters asked for.
            output, _ = await asyncio.wait_for(process.communicate(raw), wall)
        except TimeoutError:
            raise _too_costly(shown_name) from None
        finally:
            if process.returncode is None:  # past its time, or this request was cancelled
                process.kill()
                await process.wait()
    if process.returncode != 0:  # past its CPU or memory bound, or failed
        raise _too_costly(shown_name)
    return output


async def _read_pdf(shown_name: str, raw: bytes, owner: str) -> tuple[str, bool, int]:
    return _answer(await _run_reader(shown_name, raw, owner), shown_name)


# What My knowledge keeps of a PDF (personal/knowledge.py): its pages one by one, far more
# text than a chat turn gives the model, so a longer wall clock and CPU allowance.
KNOWLEDGE_CPU_SECONDS = 20
KNOWLEDGE_WALL_SECONDS = 25.0
KNOWLEDGE_MAX_PAGES = 2000


async def read_pdf_pages(
    name: str, raw: bytes, *, owner: str, chars: int
) -> tuple[list[tuple[int, str]], bool, int]:
    """A PDF's text page by page, ``[(page number, text)]`` up to ``chars`` characters,
    whether it was cut and the page count; read in the same hardened process as an
    attached PDF (limited CPU and memory, killed at its wall clock, a slot per person)."""
    shown_name = clean_name(name)
    if not raw.startswith(b"%PDF-"):
        raise DocumentError("document_unreadable", f"{shown_name} is not a PDF.")
    if len(raw) > 4 * MAX_BYTES:
        raise _too_costly(shown_name)
    chars = max(1, min(int(chars), 2_000_000))
    output = await _run_reader(
        shown_name, raw, owner, f"pages:{chars}:{KNOWLEDGE_MAX_PAGES}",
        cpu=KNOWLEDGE_CPU_SECONDS, wall=KNOWLEDGE_WALL_SECONDS,
    )  # fmt: skip
    try:
        answer = json.loads(output)
    except ValueError:
        answer = None
    if not isinstance(answer, dict):
        raise _too_costly(shown_name)
    code, message = answer.get("code"), answer.get("message")
    if code in ("document_unreadable", "document_scanned") and isinstance(message, str):
        raise DocumentError(code, message[:500])
    listed, cut, count = answer.get("pages_text"), answer.get("cut"), answer.get("pages")
    if code is not None or not (
        isinstance(listed, list) and type(cut) is bool and type(count) is int
    ):
        raise _too_costly(shown_name)
    pages: list[tuple[int, str]] = []
    for item in listed:
        if not (isinstance(item, list) and len(item) == 2):
            raise _too_costly(shown_name)
        number, text = item
        if type(number) is not int or not isinstance(text, str):
            raise _too_costly(shown_name)
        pages.append((number, text))
    return pages, cut, count


def _pdf_pages(raw: bytes, chars: int, max_pages: int) -> tuple[list[tuple[int, str]], int, bool]:
    """The text layer of a PDF page by page, run inside the reader process: ([(number,
    text)], the page count, whether text or pages were left unread)."""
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
            parts: list[tuple[int, str]] = []
            size = 0
            for number in range(min(pages, max_pages)):
                text = pdf[number].get_text()
                parts.append((number + 1, text))
                size += len(text)
                if size > chars:
                    break  # the rest would be cut anyway
    except DocumentError:
        raise
    except Exception:  # noqa: BLE001 - a broken file is the person's to know, in words
        raise DocumentError(
            "document_unreadable", "This PDF could not be opened. It may be damaged."
        ) from None
    if not any(text.strip() for _, text in parts):
        raise DocumentError(
            "document_scanned",
            "This PDF has no text in it, only pictures of pages (a scan). MIZAN cannot read "
            "scans yet: paste its text into the message, or attach the pages as images.",
        )
    return parts, pages, size > chars or pages > max_pages


def _parse_pdf(raw: bytes) -> tuple[str, bool, int]:
    """The text layer of a PDF, run inside the reader process."""
    parts, pages, over = _pdf_pages(raw, MODEL_CHARS, MAX_PAGES)
    text = "\n\n".join(part.strip() for _, part in parts if part.strip())
    shown, cut = _cut(text)
    return shown, cut or over, pages


def _parse_pdf_pages(raw: bytes, chars: int, max_pages: int) -> dict:
    """The pages of a PDF for My knowledge, at most ``chars`` characters in all."""
    parts, pages, over = _pdf_pages(raw, chars, max_pages)
    kept: list[list] = []
    used = 0
    for number, text in parts:
        text = text.strip()
        if not text:
            continue
        if used + len(text) > chars:
            text, over = text[: max(0, chars - used)], True
        if text:
            kept.append([number, text])
        used += len(text)
        if used >= chars:
            break
    return {"pages_text": kept, "cut": over, "pages": pages}


def _limit(cpu_seconds: int, memory_bytes: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform.startswith("linux"):  # macOS does not enforce an address-space limit
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))


def main(argv: list[str]) -> int:
    """The reader process: a PDF's bytes on stdin, its text or why not as JSON on stdout."""
    _limit(int(argv[0]), int(argv[1]))
    # Whatever the parser prints goes where its errors go (nowhere), never into the answer.
    answer_to = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    raw = sys.stdin.buffer.read(4 * MAX_BYTES + 1)
    try:
        if len(argv) > 2 and argv[2].startswith("pages:"):
            _, chars, max_pages = argv[2].split(":")
            answer: dict = _parse_pdf_pages(raw, int(chars), int(max_pages))
        else:
            text, cut, pages = _parse_pdf(raw)
            answer = {"text": text, "cut": cut, "pages": pages}
    except DocumentError as exc:
        answer = {"code": exc.code, "message": str(exc)}
    with answer_to:
        answer_to.write(json.dumps(answer))
    return 0


# ── the documents of the current turn ─────────────────────────────────────


def for_model(documents: Sequence[Document]) -> str:
    """The documents as the model reads them: each fenced as outside data by Amanah, its
    file name inside the fence (a name is chosen by whoever made the file), with MIZAN's
    own note after it when it was cut."""
    from tadbir import amanah

    blocks = []
    for number, doc in enumerate(documents[:MAX_DOCUMENTS], 1):
        kind = _KIND_NAMES.get(doc.kind, doc.kind)
        note = (
            f"\n[MIZAN: document {number} was cut; only its first {MODEL_CHARS:,} characters "
            "are given here. Say so if the answer may need the rest.]"
            if doc.cut
            else ""
        )
        blocks.append(
            f"Attached document {number} ({kind}):\n"
            + amanah.fence(f"File name: {doc.name}\n\n{doc.text}", "an attached document")
            + note
        )
    return "\n\n".join(blocks)


_turn: ContextVar[tuple[tuple[Document, ...], str]] = ContextVar(
    "mizan_qiraah_turn", default=((), "")
)


@contextlib.contextmanager
def bind(documents: Sequence[Document]) -> Iterator[None]:
    """The documents read with this turn, fenced once so every reading of the turn
    gives the model the same text."""
    shown = tuple(documents)[:MAX_DOCUMENTS]
    token = _turn.set((shown, for_model(shown) if shown else ""))
    try:
        yield
    finally:
        _turn.reset(token)


def current() -> tuple[Document, ...]:
    return _turn.get()[0]


def attach(text: str) -> str:
    """``text`` as the model reads it this turn: with the turn's documents after it."""
    block = _turn.get()[1]
    return f"{text}\n\n{block}" if block else text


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
    # A name of its own: two messages carrying one file at once never share it.
    temporary = path.with_name(f"{doc.sha}.{secrets.token_hex(8)}.tmp")
    try:
        temporary.write_text(meta + doc.text, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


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


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
