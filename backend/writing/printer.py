"""A document made into a Word file or a PDF, in a process of its own (docs/writing.md).

The .docx is written by :mod:`writing.word`. For the PDF, PyMuPDF (already MIZAN's PDF reader) lays out the document's HTML with its Story engine:
HarfBuzz shapes every line, a paragraph whose first strong letter is Arabic-script is
set right to left (the export's ``dir="auto"``), and the fonts come inside the library
(Noto Naskh Arabic for Arabic and Urdu, Charis SIL for Latin text), so the server needs
no installed font. The HTML is the export's, made for print: an image is its words (no
picture is fetched) and a link shows its address. The PDF holds no script, action or
attachment.

Either costs seconds of CPU for a long document (a megabyte of Markdown is about 6 s of
python-docx, which would hold the interpreter's lock and stall every other request), and
laying out costs memory its size alone does not bound, so the server never makes either
itself: :func:`made` hands the title and Markdown to a fresh interpreter (``python -m
writing.printer``) that limits its own CPU time and address space before it reads
anything, stops at :data:`MAX_PAGES` and :data:`MAX_BYTES`, and is killed when the wall
clock runs out (the pattern of ``taqwim/reader.py``). At most :data:`PARALLEL` run at
once, one per person.
"""

from __future__ import annotations

import asyncio
import contextlib
import html as html_text
import io
import json
import os
import sys
import weakref
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

CPU_SECONDS = 30
WALL_SECONDS = 60.0
MEMORY_BYTES = 1024 * 1024 * 1024
MAX_PAGES = 500
MAX_BYTES = 50 * 1024 * 1024
PARALLEL = 2
QUEUE_SECONDS = 30.0
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_MAGIC = {"pdf": b"%PDF-", "docx": b"PK\x03\x04"}
TOO_LONG, TOO_LARGE = 3, 4  # the printer's exit codes for a refusal

_BACKEND = Path(__file__).resolve().parents[1]
_PAGE_MARGIN = 54  # points: three quarters of an inch
_CSS = """
body { font-size: 11pt; line-height: 1.45; }
h1 { font-size: 20pt; } h2 { font-size: 16pt; } h3 { font-size: 13pt; }
h4, h5, h6 { font-size: 11pt; }
pre, code { font-family: monospace; font-size: 9.5pt; }
pre { background-color: #f3f3f3; padding: 6pt; }
blockquote { margin-left: 14pt; margin-right: 14pt; color: #444444; }
th, td { border: 0.5pt solid #bbbbbb; padding: 3pt 6pt; }
th { font-weight: bold; }
"""


class PrintError(Exception):
    """The document could not be made; the message says why, for the person."""


class TooLong(PrintError):
    pass


class Unavailable(PrintError):
    pass


class _Gates:
    def __init__(self) -> None:
        self.total = asyncio.Semaphore(PARALLEL)
        self.people: dict[str, list[Any]] = {}  # owner -> [lock, waiting]


_gates: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _Gates] = weakref.WeakKeyDictionary()


@contextlib.asynccontextmanager
async def _slot(owner: str) -> AsyncIterator[None]:
    """One of the PARALLEL slots and the person's own one, waited for at most
    QUEUE_SECONDS."""
    loop = asyncio.get_running_loop()
    gates = _gates.get(loop) or _gates.setdefault(loop, _Gates())
    person = gates.people.setdefault(owner, [asyncio.Lock(), 0])
    person[1] += 1
    try:
        async with contextlib.AsyncExitStack() as held:
            try:
                async with asyncio.timeout(QUEUE_SECONDS):
                    await held.enter_async_context(person[0])
                    await held.enter_async_context(gates.total)
            except TimeoutError:
                raise Unavailable(
                    "MIZAN is making other documents just now; try again in a minute"
                ) from None
            yield
    finally:
        person[1] -= 1
        if person[1] == 0:
            gates.people.pop(owner, None)


async def made(form: str, title: str, markdown: str, *, owner: str = "") -> bytes:
    """The document as ``form`` ("docx" or "pdf") bytes; TooLong or Unavailable when it
    cannot be made."""
    if form not in MEDIA_TYPES:
        raise ValueError(f"no such form: {form}")
    request = json.dumps({"title": title or "", "markdown": markdown or ""}).encode()
    async with _slot(owner):
        # -E: no PYTHON* variable reaches it; the environment holds no secret either.
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-E", "-B", "-m", "writing.printer", form, str(CPU_SECONDS),
            str(MEMORY_BYTES), str(MAX_PAGES), str(MAX_BYTES), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            cwd=str(_BACKEND), env={"PATH": os.defpath},
        )  # fmt: skip
        try:
            # What the printer writes is bounded by MAX_BYTES (it refuses past it).
            output, _ = await asyncio.wait_for(process.communicate(request), WALL_SECONDS)
        except TimeoutError:
            raise Unavailable(
                f"This document took longer than {WALL_SECONDS:g} s to make"
            ) from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode == TOO_LONG:
        raise TooLong(f"This document is longer than {MAX_PAGES} pages, the most MIZAN prints")
    if process.returncode == TOO_LARGE:
        raise TooLong(
            f"This document makes a file larger than {MAX_BYTES:,} bytes, the most MIZAN sends"
        )
    if process.returncode != 0 or not output.startswith(_MAGIC[form]):
        raise Unavailable("This document could not be made into a file on this server right now")
    return output


# ── The maker process ─────────────────────────────────────────────────────


def printable(markdown: str) -> str:
    """The export's sanitised HTML made for paper: an image as its words, a link
    followed by its address (when its words are not the address already)."""
    from markdown_it import MarkdownIt

    from . import export

    printer = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])

    def image(self: Any, parsed: Sequence[Any], idx: int, options: Any, env: Any) -> str:
        alt = self.renderInlineAsText(parsed[idx].children or [], options, env)
        return f"<em>{html_text.escape(f'Image: {alt}'.rstrip(': '))}</em>"

    def link_open(self: Any, parsed: Sequence[Any], idx: int, options: Any, env: Any) -> str:
        env.setdefault("links", []).append((str(parsed[idx].attrGet("href") or ""), idx))
        return str(self.renderToken(parsed, idx, options, env))

    def link_close(self: Any, parsed: Sequence[Any], idx: int, options: Any, env: Any) -> str:
        closed = str(self.renderToken(parsed, idx, options, env))
        if not env.get("links"):
            return closed
        address, opened = env["links"].pop()
        words = "".join(piece.content for piece in parsed[opened + 1 : idx])
        if address.lower().startswith(("http://", "https://", "mailto:")) and words != address:
            return f"{closed} ({html_text.escape(address)})"
        return closed

    printer.add_render_rule("image", image)
    printer.add_render_rule("link_open", link_open)
    printer.add_render_rule("link_close", link_close)
    return export.clean(printer.render(markdown or "", {}))


class _Refused(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


def lay_out(title: str, markdown: str, max_pages: int, max_bytes: int) -> bytes:
    import pymupdf

    story = pymupdf.Story(html=printable(markdown), user_css=_CSS)
    out = io.BytesIO()
    writer = pymupdf.DocumentWriter(out)
    paper = pymupdf.paper_rect("a4")
    frame = paper + (_PAGE_MARGIN, _PAGE_MARGIN, -_PAGE_MARGIN, -_PAGE_MARGIN)
    pages, more = 0, 1
    while more:
        if pages == max_pages:
            raise _Refused(TOO_LONG)
        device = writer.begin_page(paper)
        more, _filled = story.place(frame)
        story.draw(device)
        writer.end_page()
        pages += 1
    writer.close()
    document = pymupdf.open(stream=out.getvalue(), filetype="pdf")
    document.set_metadata({"title": title, "creator": "MIZAN", "producer": "MIZAN"})
    data = document.tobytes(garbage=3, deflate=True)
    if len(data) > max_bytes:
        raise _Refused(TOO_LARGE)
    return bytes(data)


def _limit(cpu_seconds: int, memory_bytes: int) -> None:
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform.startswith("linux"):  # macOS does not enforce an address-space limit
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))


def main(argv: list[str]) -> int:
    form, cpu, memory, pages, most = argv[0], *map(int, argv[1:5])
    _limit(cpu, memory)
    request = json.loads(sys.stdin.buffer.read())
    title, markdown = str(request["title"]), str(request["markdown"])
    try:
        if form == "docx":
            from . import word

            data = word.docx(title, markdown)
            if len(data) > most:
                raise _Refused(TOO_LARGE)
        else:
            data = lay_out(title, markdown, pages, most)
    except _Refused as refused:
        return refused.code
    sys.stdout.buffer.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
