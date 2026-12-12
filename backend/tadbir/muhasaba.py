"""Muhasaba (محاسبة): MIZAN reviews its recent answers and corrects what it can prove wrong.

On a schedule, MIZAN re-reads the answers the language model gave in words
(not those MIZAN verified) and checks what it can check itself:

- arithmetic stated as ``expression = value``, recomputed exactly;
- Quran and hadith text quoted with a reference, compared with the text
  MIZAN reads from its authentic source.

When it finds a mistake it posts a correction (Tawbah) in the same chat,
marked as MIZAN's own review. A user turns this off with the chat preference
``muhasaba: off``. Each answer is reviewed once.
"""

from __future__ import annotations

import asyncio
import contextvars
import copy
import hashlib
import json
import logging
import re
from collections import OrderedDict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from . import calc, fahm, hadith, iqtibas, muqabala, quran
from .express import phrase

logger = logging.getLogger("mizan.muhasaba")

_STATED = re.compile(r"=\s*\**\s*(-?\d[\d,]*(?:\.\d+)?)")


# A Markdown list marker opening a line ("- ", "* ", "+ ", "1. "): structure, not a sign.
_LIST_MARK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def computable(text: str) -> bool:
    """Whether the text states an equation MIZAN can compute: every side of an
    ``=`` is a number or an expression. Such a claim is settled by computing it
    (Sidq), never by asking a source."""
    for line in (text or "").splitlines():
        sides = [side.strip(" *`.") for side in _LIST_MARK.sub("", line).split("=")]
        if len(sides) < 2 or not all(sides):
            continue
        try:
            for side in sides:
                # A side is a whole expression or a plain number, nothing else.
                expression = calc.find_expression(side) or side
                if len(expression.strip()) < len(side.strip()) - 1:
                    raise calc.CalcError("not an expression")
                calc.evaluate(calc.normalize(expression))
        except calc.CalcError:
            continue
        return True
    return False


def arithmetic(text: str) -> list[dict]:
    """``expression = value`` claims whose value MIZAN computes differently."""
    findings = []
    for line in (text or "").splitlines():
        line = _LIST_MARK.sub("", line)
        for match in _STATED.finditer(line):
            # The expression is what stands right before this "=".
            left = line[: match.start()].rstrip(" *`")
            segment = re.split(r"[=,;:]|\band\b|\bso\b|\baur\b", left, flags=re.I)[-1]
            expression = calc.find_expression(segment[-200:])
            if not expression or not re.search(r"[+\-*/^%!×÷]", expression):
                continue
            try:
                value = calc.evaluate(calc.normalize(expression))
            except calc.CalcError:
                continue
            claimed = match.group(1).replace(",", "")
            correct = calc.render(value).split(" ")[0]
            if _agrees(claimed, value):
                continue
            findings.append(
                {
                    "kind": "arithmetic",
                    "expression": expression.strip(),
                    "claimed": claimed,
                    "correct": correct,
                }  # fmt: skip
            )
    return findings[:5]


def _agrees(claimed: str, value: calc.Number) -> bool:
    try:
        stated = float(claimed)
        exact = float(value)
    except (TypeError, ValueError, OverflowError):
        return False
    if "." in claimed:
        places = len(claimed.split(".")[1])
        return round(exact, places) == round(stated, places)
    return claimed == calc.render(value).split(" ")[0] or (
        abs(exact) > 1e15 and abs(stated - exact) <= abs(exact) * 1e-12
    )


def _cited_lines(text: str) -> list[tuple[Any, list[int], bool]]:
    """Each reference the text gives, with the Arabic lines that follow it and whether the
    reference is a bare number in brackets (``(9:30)``: it may be a time, a page, a score).

    A reference names a number, so a verse's own words are never read as one;
    each Arabic line belongs to the reference given most recently above it, or
    on the same line."""
    groups: list[tuple[Any, list[int], bool]] = []
    for index, line in enumerate(text.splitlines()):
        said = quran.citation(line)
        found, bare = said if said is not None else (hadith.parse_reference(line), False)
        if found is not None:
            groups.append((found, [], bare))
        if muqabala.fold_arabic(line) and groups:
            groups[-1][1].append(index)
    return [(reference, lines, bare) for reference, lines, bare in groups if lines]


# Consecutive words an Arabic passage given with no reference must share with
# an ayah before it is read as a quote of that ayah.
LEAST_SHARED = 4
MAX_PASSAGES = 4  # unreferenced passages read against the source per answer
# A strict check (a page about to be published) reads every reference and every
# unreferenced passage of a text up to this many, and refuses a text with more rather than
# skipping the rest.
STRICT_LIMIT = 100


# A strict reading of a long text is CPU work in a worker thread, and the threads share the
# interpreter's lock: more of them do not finish sooner, they only hold up everyone else (eight
# 400,000-character checks took 64 s each and stalled the loop 5 s). So at most
# ``MAX_READINGS`` run at once on the server and ``MAX_PER_OWNER`` per person; another is
# refused at once with ``Busy`` (the routes answer 429 ``scripture_busy``), never queued. A text
# under ``SMALL`` characters is not counted. A finished reading is kept for its reader by the
# SHA-256 of the text (and the Quran text it was read against), so a retry of the same file
# costs nothing; never for another person, whom an instant answer would tell that someone
# checked that exact text lately.
MAX_READINGS = 2
MAX_PER_OWNER = 1
SMALL = 2_000
KEPT_READINGS = 32
_active = 0
_owners: dict[str, int] = {}
_kept: OrderedDict[tuple[str, str, int], tuple[Any, list[dict]]] = OrderedDict()


class Busy(RuntimeError):
    """Too many strict readings are running (server-wide or for this person): try again soon."""

    code = "scripture_busy"

    def __init__(self, whole_server: bool):
        super().__init__(
            "MIZAN is already checking the quotations of other files"
            if whole_server
            else "MIZAN is already checking the quotations of another of your files"
        )
        self.whole_server = whole_server


@contextmanager
def admitted(owner: str, size: int = SMALL) -> Iterator[None]:
    """One strict reading, counted while it runs (the loop is single-threaded, so the counts
    need no lock); ``Busy`` when the server or this person is at the bound."""
    global _active
    if size < SMALL:
        yield
        return
    if _owners.get(owner, 0) >= MAX_PER_OWNER:
        raise Busy(False)
    if _active >= MAX_READINGS:
        raise Busy(True)
    _active += 1
    _owners[owner] = _owners.get(owner, 0) + 1
    try:
        yield
    finally:
        _active -= 1
        _owners[owner] -= 1
        if _owners[owner] <= 0:
            del _owners[owner]


class SourceDown(RuntimeError):
    """A strict check could not read the source of a quoted passage: it proves nothing."""

    def __init__(self, label: str):
        super().__init__(f"the source of {label} could not be read")
        self.label = label


class TooManyQuotations(RuntimeError):
    """A strict check was asked about more quotations than ``STRICT_LIMIT``."""

    def __init__(self, count: int):
        super().__init__(f"{count} quotations, more than the {STRICT_LIMIT} a check reads")
        self.count = count


def _label(reference: Any) -> str:
    return str(getattr(reference, "label", reference))


_sources: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "muhasaba_sources", default=None
)


@contextmanager
def sources() -> Iterator[None]:
    """Each source text read once while bound (one answer's checks)."""
    token = _sources.set({})
    try:
        yield
    finally:
        _sources.reset(token)


async def _source(reference: Any) -> tuple[str, str]:
    """(label, Arabic text) of a Quran or hadith reference from MIZAN's source."""
    known = _sources.get()
    key = repr(reference)
    if known is not None and key in known:
        cached: tuple[str, str] = known[key]
        return cached
    if isinstance(reference, quran.Reference):
        data = await quran.fetch(reference, "en")
        source = "\n".join(ayah["arabic"] for ayah in data.get("ayahs", []))
    else:
        data = await hadith.fetch(reference, "en")
        source = str(data.get("arabic") or "")
    found = (str(data.get("reference", "")), source)
    if known is not None:
        known[key] = found
    return found


def _index() -> iqtibas.Quotes | None:
    """The Quran's text as quotes are read (Iqtibas's, from the editions Fihris
    downloads), or None before it is read: then nothing is claimed of a
    passage given without a reference."""
    quotes = iqtibas.available()
    return quotes if quotes is not None and quotes.mushaf else None


def _quranic(
    index: iqtibas.Quotes | None, reference: Any, text: str, lines: list[int], bare: bool
) -> bool:
    """Whether the Arabic after a reference is to be read as a quotation of it. A reference
    that names the Quran or a surah ("Quran 9:30", "Q 9:30", "Surah At-Tawbah 9:30"), and a
    hadith, always cites what follows it: altered text under it is found, whatever it
    says. Only a bare number in brackets ("(9:30)": a time, a page) needs the words beside it
    to read as the ayah's: Iqtibas finds a span of them in the Quran, or at least a third of
    them (and two) are words of the cited ayah. Without the Quran text it is read as cited."""
    if not bare or index is None or not isinstance(reference, quran.Reference):
        return True
    every = text.splitlines()
    run = [
        word.folded
        for stretch in muqabala.stretches("\n".join(every[i] for i in lines if i < len(every)))
        for word in stretch.words
    ]
    if not run:
        return False
    if index.runs(run, LEAST_SHARED):
        return True
    cited = index.ayah_words(reference.surah, reference.start, reference.end)
    shared = sum(word in cited for word in run)
    return shared >= 2 and 3 * shared >= len(run)


async def _off(strict: bool, work: Any, *args: Any) -> Any:
    """``work(*args)`` in a worker thread when the check is strict (reading a long text is
    CPU work that must not stall the loop other people are served on), else inline."""
    return await asyncio.to_thread(work, *args) if strict else work(*args)


def _body(text: str, lines: list[int]) -> str:
    every = text.splitlines()
    return "\n".join(every[i] for i in lines if i < len(every))


async def _read(body: str, reference: Any, strict: bool = False) -> tuple[str, str, dict] | None:
    """The quote check of this part of a text against the reference's source. An
    unreadable source is None, or ``SourceDown`` when ``strict``."""
    try:
        label, source = await _source(reference)
    except Exception as exc:  # noqa: BLE001 - an unreachable source proves nothing
        logger.debug("Muhasaba could not read the source: %s", exc)
        if strict:
            raise SourceDown(_label(reference)) from exc
        return None
    if not source:
        if strict:
            raise SourceDown(_label(reference))
        return None
    quoted = "\n".join(f"> {line}" for line in source.splitlines() if line.strip())
    return label, source, await _off(strict, muqabala.quote_check, body, quoted)


async def scripture(
    text: str, *, strict: bool = False, index: iqtibas.Quotes | None = None, owner: str = ""
) -> list[dict]:
    """Quoted Quran or hadith text that differs from MIZAN's source.

    A passage given under a reference is checked against that reference (not
    the answer's first). An Arabic passage given with no reference that shares
    at least ``LEAST_SHARED`` consecutive words with an ayah, and is mostly
    that ayah (more than half of its words, and they more than half of the
    passage), is checked against the ayah (or consecutive ayahs) it quotes;
    MIZAN finds them in its own Quran text (``iqtibas``).

    ``strict`` is for a text about to be published: every reference and every unreferenced
    passage is read (more than ``STRICT_LIMIT`` raises ``TooManyQuotations``), a source
    that cannot be read raises ``SourceDown``, and ``index`` (the Quran text the caller
    holds) is read against when given. A strict reading is bounded (``admitted``: ``Busy``
    past ``MAX_READINGS`` at once, ``MAX_PER_OWNER`` for ``owner``) and kept for a retry."""
    if not strict:
        return await _scripture(text, False, index)
    quotes = index or _index()
    key = None
    if quotes is not None:
        digest = hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()
        key = (owner, digest, id(quotes))
        kept = _kept.get(key)
        if kept is not None and kept[0] is quotes:
            _kept.move_to_end(key)
            return copy.deepcopy(kept[1])
    with admitted(owner, len(text)):
        found = await _scripture(text, True, index)
    if key is not None and quotes is not None:
        _kept[key] = (quotes, copy.deepcopy(found))
        while len(_kept) > KEPT_READINGS:
            _kept.popitem(last=False)
    return found


async def _scripture(text: str, strict: bool, index: iqtibas.Quotes | None) -> list[dict]:
    if len(await _off(strict, muqabala.fold_arabic, text)) < 4:
        return []
    findings: list[dict] = []
    read: set[int] = set()  # lines whose Arabic was read as a quote of a reference
    # reading a long text is CPU work: a strict check (a page, a document) does all of it in
    # worker threads so one hostile file never stalls the loop other people are served on
    quotes = index or _index()
    groups = await _off(strict, _groups, text, quotes, strict)
    for reference, indexes, body in groups:
        result = await _read(body, reference, strict)
        if result is None:
            continue
        label, source, check = result
        quoted = [indexes[i] for i in check.get("lines", []) if i < len(indexes)]
        read.update(quoted)
        if check["status"] not in {"differs", "close"}:
            continue
        findings.append(_finding(label, source, check, quoted or indexes))
    return findings + await _unreferenced(text, read, strict=strict, index=index)


def _groups(
    text: str, quotes: iqtibas.Quotes | None, strict: bool
) -> list[tuple[Any, list[int], str]]:
    """The references of a text to read, each with its Arabic lines and their text. A
    strict check reads them all (more than ``STRICT_LIMIT`` raises ``TooManyQuotations``);
    a bare number in brackets is dropped unless the Arabic beside it reads as Quranic."""
    cited = _cited_lines(text)
    if strict and len(cited) > STRICT_LIMIT:
        raise TooManyQuotations(len(cited))
    return [
        (reference, indexes, _body(text, indexes))
        for reference, indexes, bare in (cited if strict else cited[:4])
        if _quranic(quotes, reference, text, indexes, bare)
    ]


def _finding(label: str, source: str, check: dict, lines: list[int], **extra: Any) -> dict:
    return {
        "kind": "quote",
        "reference": label,
        "source": source[:3000],
        "status": check["status"],
        "changed": check.get("changed", []),
        "lines": lines,
        **extra,
    }  # fmt: skip


def _place(stretch: muqabala.Stretch, index: iqtibas.Quotes) -> quran.Reference | None:
    """The ayah, or consecutive ayahs, around the longest run of at least
    ``LEAST_SHARED`` words of the stretch that MIZAN's Quran text holds."""
    found = [word.folded for word in stretch.words]
    place = index.passage(found, LEAST_SHARED, quran.MAX_AYAHS)
    return None if place is None else quran.Reference(*place)


def _mostly(check: dict, stretch: muqabala.Stretch) -> bool:
    """A passage is a quote of the ayahs when most of its words are theirs and
    most of their words are in it: a formula that shares a phrase with an ayah
    (لا إله إلا الله محمد رسول الله and 37:35) is not given as that ayah."""
    matched = int(check.get("matched", 0))
    return 2 * matched > len(stretch.words) and 2 * matched > int(check.get("words", 0))


async def _unreferenced(
    text: str, read: set[int], *, strict: bool = False, index: iqtibas.Quotes | None = None
) -> list[dict]:
    """Quotes of the Quran given with no reference that differ from the ayah."""
    index = index or _index()
    if index is None:
        if strict and await _off(strict, _has_run, text):
            raise SourceDown("the Quran text")
        return []
    findings: list[dict] = []
    passages = 0
    for stretch, reference in await _off(strict, _placed, text, index):
        if passages >= (STRICT_LIMIT if strict else MAX_PASSAGES):
            if strict:
                raise TooManyQuotations(passages + 1)
            break
        if read.intersection(stretch.lines) or reference is None:
            continue
        passages += 1
        # only the stretch's own text is read: a line that holds many of them (one hostile
        # line) is never read again for each
        result = await _read(text[stretch.start : stretch.end], reference, strict)
        if result is None or not _mostly(result[2], stretch):
            continue
        read.update(stretch.lines)
        label, source, check = result
        if check["status"] in {"differs", "close"}:
            findings.append(_finding(label, source, check, list(stretch.lines), unreferenced=True))
    return findings


def _has_run(text: str) -> bool:
    return any(len(st.words) >= LEAST_SHARED for st in muqabala.stretches(text))


def _placed(
    text: str, index: iqtibas.Quotes
) -> list[tuple[muqabala.Stretch, quran.Reference | None]]:
    """Each stretch of Arabic with the ayah it quotes, None for a stretch too short or that
    MIZAN's Quran text does not hold (one pass over the text)."""
    return [
        (stretch, _place(stretch, index) if len(stretch.words) >= LEAST_SHARED else None)
        for stretch in muqabala.stretches(text)
    ]


async def mushaf_script(text: str, reported: Iterable[int] = ()) -> list[dict]:
    """Arabic written in the mushaf's script that is not the Quran's text.

    A stretch of Arabic carrying a mark only the mushaf writes (alif wasla,
    the Quranic signs: ``muqabala.MUSHAF_ONLY``) looks like the Quran. Each of
    its words with a mushaf mark (those, or the superscript alif) that is not
    the Quran's where it stands (not in a run of ``LEAST_SHARED`` words, or a
    whole stretch, that MIZAN's Quran text holds in order, nor part of a
    passage that matches its source) is reported. Lines already reported as
    an altered quote (``reported``) are not read again. Without MIZAN's Quran
    text nothing is claimed."""
    index = _index()
    if index is None or not muqabala.MUSHAF_ONLY.search(text):
        return []
    skip = set(reported)
    findings: list[dict] = []
    passages = 0
    for stretch in muqabala.stretches(text):
        if skip.intersection(stretch.lines) or not muqabala.MUSHAF_ONLY.search(
            text[stretch.start : stretch.end]
        ):
            continue
        marked = [bool(muqabala.MUSHAF_MARKS.search(word.written)) for word in stretch.words]
        covered = index.covered([word.folded for word in stretch.words], LEAST_SHARED)
        loose = [i for i, word in enumerate(stretch.words) if marked[i] and not covered[i]]
        if not loose:
            continue
        # A spelling the two scripts write differently (أَقْصَا, أَقْصَى) is
        # not held by the text MIZAN searches: a passage that is the Quran's
        # is read against its source before anything is said.
        reference = _place(stretch, index) if passages < MAX_PASSAGES else None
        if reference is not None:
            passages += 1
            result = await _read(_body(text, list(stretch.lines)), reference)
            if result is not None and result[2]["status"] in {"matches", "excerpt"}:
                continue
        shown = stretch.words[loose[0] : loose[-1] + 1]
        words = " ".join(word.written for word in shown[:12]) + (" …" if len(shown) > 12 else "")
        findings.append({"kind": "mushaf_script", "text": words, "lines": list(stretch.lines)})
        if len(findings) >= 5:
            break
    return findings


async def review(text: str) -> list[dict]:
    return arithmetic(text) + await scripture(text)


def correction(findings: list[dict], language: str) -> str:
    lines = [f"**{phrase('muhasaba_head', language)}**", ""]
    for finding in findings:
        if finding["kind"] == "arithmetic":
            lines.append(
                "- "
                + phrase(
                    "muhasaba_arithmetic",
                    language,
                    expression=finding["expression"],
                    correct=finding["correct"],
                    claimed=finding["claimed"],
                )
            )
        else:
            lines.append("- " + phrase("muhasaba_quote", language, reference=finding["reference"]))
            lines.extend(f"> {line}" for line in finding["source"].splitlines() if line.strip())
    lines += ["", f"_{phrase('muhasaba_tail', language)}_"]
    return "\n".join(lines)


def _reviewable(metadata: dict) -> bool:
    usage = metadata.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    if metadata.get("muhasaba") or usage.get("orchestrator") == "mizan":
        return False
    status = metadata.get("completion_status") or usage.get("completion_status")
    return status != "verified_by_mizan" and metadata.get("status", "complete") == "complete"


async def run(memory: Any, *, hours: float = 24, limit: int = 300) -> dict:
    """Review the recent unreviewed answers in ``memory``; returns what was found."""
    since = (datetime.now(UTC) - timedelta(hours=hours)).isoformat()
    conn = memory._get_conn()
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS muhasaba_reviews (message_id TEXT PRIMARY KEY, "
            "reviewed_at TEXT NOT NULL, findings INTEGER NOT NULL)"
        )
        rows = conn.execute(
            "SELECT m.id, m.session_id, m.content, m.metadata, m.created_at FROM agent_messages m "
            "LEFT JOIN muhasaba_reviews r ON r.message_id = m.id "
            "WHERE m.role = 'assistant' AND m.created_at >= ? AND r.message_id IS NULL "
            "ORDER BY m.created_at LIMIT ?",
            (since, limit),
        ).fetchall()
        conn.commit()
    finally:
        memory._release_conn(conn)
    reviewed = corrected = 0
    for message_id, session_id, content, raw, created_at in rows:
        try:
            metadata = json.loads(raw or "{}")
        except ValueError:
            metadata = {}
        findings: list[dict] = []
        if _reviewable(metadata) and content:
            owner = await memory.session_owner(session_id)
            if owner and not await _opted_out(memory, owner):
                findings = await review(content)
        if findings:
            # Correct in the language the user asked in, not the answer's script.
            asked = _question(memory, session_id, created_at)
            language = fahm.detect_language(asked or content)
            correction_id = await memory.save_message(
                session_id,
                "assistant",
                correction(findings, language),
                metadata={
                    "muhasaba": True,
                    "corrects": metadata.get("message_id") or message_id,
                    "findings": findings,
                    "status": "complete",
                    "completion_status": "verified_by_mizan",
                    "task_verified": True,
                    "answer_delivered": True,
                },
            )
            corrected += 1
            _mark(memory, correction_id, 0)  # MIZAN's own correction needs no review
        _mark(memory, message_id, len(findings))
        reviewed += 1
    if corrected:
        logger.info("[MUHASABA] Reviewed %s answers, corrected %s", reviewed, corrected)
    return {"reviewed": reviewed, "corrected": corrected}


def _question(memory: Any, session_id: str, before: str) -> str:
    conn = memory._get_conn()
    try:
        row = conn.execute(
            "SELECT content FROM agent_messages WHERE session_id = ? AND role = 'user' "
            "AND created_at <= ? ORDER BY created_at DESC LIMIT 1",
            (session_id, before),
        ).fetchone()
    finally:
        memory._release_conn(conn)
    return str(row[0]) if row else ""


def _mark(memory: Any, message_id: str, findings: int) -> None:
    conn = memory._get_conn()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO muhasaba_reviews VALUES (?, ?, ?)",
            (message_id, datetime.now(UTC).isoformat(), findings),
        )
        conn.commit()
    finally:
        memory._release_conn(conn)


async def _opted_out(memory: Any, owner: str) -> bool:
    try:
        preferences = await memory.get_chat_preferences(owner)
    except Exception:  # noqa: BLE001
        return False
    return any(
        item.get("key") == "muhasaba" and str(item.get("value", "")).strip().lower() == "off"
        for item in preferences
    )
