"""What a share link shows: a frozen copy of a chat, one answer or a file.

A snapshot is built field by field from what the chat stored, never copied whole:
each message's text, its images (by kept id), the plain-words tool steps of its run,
its sources, its Isnad grades, the Truth Gate's corrections (Sidq) and what MIZAN's
sources said (Ahl al-Dhikr). Everything else an answer carries (tool inputs and
results, the model's usage and prompts, memory recalled from other chats, Amanah's
findings, hidden reasoning) is left out because nothing here reads it. Every string
passes through Satr before it is kept, so a key or token in an answer is covered, and
every capability link (a dev-server preview, another share link, a panel invite:
``security/capability_links.py``) loses its code. A builder counts what it hid
(``hidden``), so the person is told before the link is made.

Satr changes no Arabic: a Quran or hadith passage stays exactly as the chat stored
it (it came from the source), and no model ever sees a snapshot.

Kinds are open: ``KINDS`` names them, and a new kind (a deck, a site) adds a builder
here that returns ``{"kind", "title", ...}`` and a branch in the public view.
"""

from __future__ import annotations

import bisect
import json
import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from typing import Any

from security import capability_links, satr

logger = logging.getLogger("mizan.sharing")

KINDS = ("chat", "message", "file")
MAX_MESSAGES = 500  # the latest ones of a long chat; the rest are counted as omitted
# The whole public answer (UTF-8 JSON): words, steps, sources and checks together, since
# Isnad, Ahl and Sidq repeat the answer's words.
MAX_BYTES = 1_000_000
_ROOM = 4_000  # what the public view adds around the messages (title, kind, time taken)
MAX_STEPS = 30
MAX_ITEMS = 50  # claims, sources, corrections per answer
TITLE_CHARS = 120
_SHA = re.compile(r"^[0-9a-f]{64}$")
_WEB = re.compile(r"^https?://", re.I)

# Tool names in plain words. A tool's inputs never leave: "Searched the web", not what for.
_STEP_WORDS = {
    "web_search": "Searched the web",
    "web_browse": "Read a web page",
    "web_read": "Read a web page",
    "http_get": "Read a web page",
    "http_post": "Sent a request to a web address",
    "shahid_read": "Opened a page in a browser",
    "shahid_submit": "Submitted a form in a browser",
    "python_exec": "Ran Python code",
    "bash": "Ran a command",
    "workspace_run": "Ran a command",
    "workspace_read": "Read a file",
    "read_file": "Read a file",
    "workspace_write": "Changed a file",
    "workspace_edit": "Changed a file",
    "write_file": "Changed a file",
    "workspace_glob": "Looked through files",
    "workspace_grep": "Looked through files",
    "list_files": "Looked through files",
    "workspace_create": "Made a project",
    "workspace_verify": "Checked the project",
    "recall_memory": "Looked in memory",
    "query_knowledge": "Looked in the knowledge base",
    "subtask": "Asked a helper agent",
    "delegate_task": "Asked a helper agent",
    "hf_repos": "Read from Hugging Face",
    "hf_files": "Read from Hugging Face",
    "hf_preview": "Read from Hugging Face",
    "hf_import": "Read from Hugging Face",
}
# Bookkeeping, not work the reader would recognise.
_QUIET = {
    "todo",
    "todo_write",
    "compact_context",
    "record_decision",
    "skill_write",
    "mizan_discover_tools",
    "read_result",
    "activate_skill",
    "read_skill_file",
}


_hidden: ContextVar[list[int] | None] = ContextVar("share_hidden", default=None)


@contextmanager
def _counting() -> Iterator[list[int]]:
    """Counts the values ``_text`` hides while it is open."""
    tally = [0]
    token = _hidden.set(tally)
    try:
        yield tally
    finally:
        _hidden.reset(token)


def _text(value: Any, limit: int = 0) -> str:
    masked, links = capability_links.mask(str(value or ""))
    text = str(satr.cover_text(masked))
    tally = _hidden.get()
    if tally is not None:
        before = len(satr.MARKER.findall(masked))
        tally[0] += links + max(0, len(satr.MARKER.findall(text)) - before)
    return text[:limit] if limit else text


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode())


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def step_words(tool: str) -> str:
    """One tool in plain words. A connector's tool says only that an app was used: its
    server and tool names are the person's own setup."""
    if tool.startswith("mcp__"):
        return "Used a connected app"
    return _STEP_WORDS.get(tool) or _text("Used " + tool.replace("_", " ").strip(), 80)


def steps_from_record(record: dict | None, chat_id: str) -> list[dict]:
    """The run's own tool calls (Katib's record) as plain-words steps, repeats grouped.
    Only a run of this chat counts; a sub-agent's calls are its own."""
    if not isinstance(record, dict) or record.get("session") != chat_id:
        return []
    steps: list[dict] = []
    for step in record.get("steps") or []:
        if not isinstance(step, dict) or step.get("kind") != "tool" or step.get("nested"):
            continue
        tool = str(step.get("tool") or "")
        if not tool or tool in _QUIET:
            continue
        label, ok = step_words(tool), step.get("ok") is not False
        if steps and steps[-1]["label"] == label and steps[-1]["ok"] == ok:
            steps[-1]["count"] += 1
        elif len(steps) < MAX_STEPS:
            steps.append({"label": label, "count": 1, "ok": ok})
    return steps


def _images(metadata: dict) -> list[dict]:
    found = []
    for item in metadata.get("images") or []:
        if isinstance(item, dict) and _SHA.match(str(item.get("sha") or "")):
            media = "image/png" if item.get("media_type") == "image/png" else "image/jpeg"
            found.append({"sha": str(item["sha"]), "media_type": media})
    return found[:8]


def _sources(usage: dict) -> list[dict]:
    """Links the answer stands on: Deep research's sources and the pages Ahl al-Dhikr
    read. Only http(s) addresses; never the person's own settled knowledge (``ilm``)."""
    found: list[dict] = []
    research = usage.get("research")
    if isinstance(research, dict):
        for item in research.get("sources") or []:
            if isinstance(item, dict):
                found.append(item)
    ahl = usage.get("ahl")
    if isinstance(ahl, dict):
        for group in ("supported", "contradicted"):
            for item in ahl.get(group) or []:
                if isinstance(item, dict) and item.get("source") != "ilm":
                    found.append(item)
    kept: list[dict] = []
    seen: set[str] = set()
    for item in found:
        url = str(item.get("url") or "")
        if not _WEB.match(url) or url in seen or len(kept) >= MAX_ITEMS:
            continue
        seen.add(url)
        kept.append({"title": _text(item.get("title") or url, 200), "url": _text(url, 2000)})
    return kept


def _isnad(value: Any) -> dict | None:
    if not isinstance(value, dict) or not isinstance(value.get("ledger"), list):
        return None
    counts = _dict(value.get("counts"))
    grades = ("sahih", "hasan", "daif", "mawdu")
    ledger = [
        {
            "text": _text(claim.get("text"), 2000),
            "kind": "quote" if claim.get("kind") == "quote" else "sentence",
            "grade": claim.get("grade"),
            "support": [_text(item, 300) for item in (claim.get("support") or [])[:5]],
        }
        for claim in value["ledger"][:MAX_ITEMS]
        if isinstance(claim, dict) and claim.get("grade") in grades
    ]
    supported = value.get("supported")
    return {
        "counts": {grade: int(counts.get(grade) or 0) for grade in grades},
        "claims": int(value.get("claims") or len(ledger)),
        "supported": float(supported) if isinstance(supported, int | float) else None,
        "ledger": ledger,
    }


def _sidq(value: Any) -> dict | None:
    if not isinstance(value, dict):
        return None
    groups = {
        group: [
            {"kind": _text(item.get("kind"), 40), "detail": _text(item.get("detail"), 600)}
            for item in (value.get(group) or [])[:MAX_ITEMS]
            if isinstance(item, dict)
        ]
        for group in ("corrected", "removed", "flagged")
    }
    if not any(groups.values()):
        return None
    return {"mode": "flag" if value.get("mode") == "flag" else "strict", **groups}


def _ahl(value: Any) -> dict | None:
    if not isinstance(value, dict) or not isinstance(value.get("checked"), int):
        return None

    def items(group: str) -> list[dict]:
        kept = []
        for item in (value.get(group) or [])[:MAX_ITEMS]:
            if not isinstance(item, dict) or item.get("source") == "ilm":
                continue
            url = str(item.get("url") or "")
            kept.append(
                {
                    "claim": _text(item.get("claim"), 1000),
                    "verdict": "contradicted" if group == "contradicted" else "supported",
                    "says": _text(item.get("says"), 1000),
                    "title": _text(item.get("title"), 200),
                    "url": _text(url, 2000) if _WEB.match(url) else "",
                    "source": "wikipedia" if item.get("source") == "wikipedia" else "web",
                }
            )
        return kept

    supported, contradicted = items("supported"), items("contradicted")
    referral = _text(value.get("referral"), 600)
    if not (supported or contradicted or referral):
        return None
    return {
        "checked": int(value["checked"]),
        "supported": supported,
        "contradicted": contradicted,
        "unknown": int(value.get("unknown") or 0),
        **({"referral": referral} if referral else {}),
    }


def message_view(message: dict, steps: list[dict]) -> dict:
    """One stored message as the reader sees it: only the fields named here."""
    metadata = _dict(message.get("metadata"))
    role = "assistant" if message.get("role") == "assistant" else "user"
    view: dict[str, Any] = {
        "role": role,
        "text": _text(message.get("content")),
        "at": str(message.get("created_at") or "")[:40],
    }
    images = _images(metadata)
    if images:
        view["images"] = images
    if role == "assistant":
        usage = _dict(metadata.get("usage"))
        if steps:
            view["steps"] = steps
        for key, value in (
            ("sources", _sources(usage)),
            ("isnad", _isnad(usage.get("isnad"))),
            ("sidq", _sidq(usage.get("sidq"))),
            ("ahl", _ahl(usage.get("ahl"))),
        ):
            if value:
                view[key] = value
    return view


def shown(message: dict) -> bool:
    """A user or assistant message with words or images in it."""
    if message.get("role") not in {"user", "assistant"}:
        return False
    metadata = _dict(message.get("metadata"))
    return bool(str(message.get("content") or "").strip() or _images(metadata))


def _stream_id(message: dict) -> str:
    """The id an answer streamed under (``metadata.message_id``), or ''."""
    stream = _dict(message.get("metadata")).get("message_id")
    return stream if isinstance(stream, str) else ""


def run_of(message: dict) -> str:
    """The Katib run record an answer names (``usage.run_record``), or ''."""
    metadata = _dict(message.get("metadata"))
    usage = _dict(metadata.get("usage"))
    run = usage.get("run_record")
    return run if isinstance(run, str) and re.fullmatch(r"[0-9a-f]{32}", run) else ""


def title_from(messages: list[dict], given: str = "") -> str:
    """The person's own name for the link, else the first line of the first question."""
    named = " ".join(given.split())
    if named:
        return _text(named, TITLE_CHARS)
    for message in messages:
        if message.get("role") == "user" and str(message.get("content") or "").strip():
            first = str(message["content"]).strip().splitlines()[0]
            return _text(first, TITLE_CHARS)
    return "Shared chat"


_FOLDED = ("steps", "sources", "isnad", "sidq", "ahl")


_PARAGRAPH_BREAK = re.compile(r"(\n[ \t]*\n)")
# A fenced code block's opening or closing line (also inside a list item, so indented).
_FENCE = re.compile(r"[ \t]*(`{3,}|~{3,})(.*)")
# Arabic script (as tadbir/muqabala.py reads it): a paragraph holding it may be an ayah
# or a hadith, which is never shown in part.
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
# Words that give a passage as the Quran or a hadith, in English, Roman Urdu or Hindi:
# also every word Sidq's reference readers need to find a reference (a surah, Quran or
# ayah word, a named ayah), so a passage they read as cited is never cut. Each starts a
# word (`_readers` puts them behind one ``\b``) except ``kursi`` ("ayatulkursi").
_LATIN_WORDS = (
    r"(?:qur'?[aā]n|koran|ayahs?|aa?yaa?t|surah?|surat|soorah"
    r"|hadiths?|hadees|hadis|hadeeth|ahadith|ahadees|riwayat|narrat(?:ed|ion|or)"
    r"|pbuh|peace be upon him|sallallahu"
    r"|(?:allah|god|the prophet|messenger of allah)\s{1,3}(?:says|said))\b"
)
_HINDI_WORDS = "हदीस|आयत|क़ुरआन|कुरआन|कुरान|सूरह|सूरा|सूरत"
# Whitespace is read as one space, so every quantifier over it is bounded (``\s{0,3}``):
# an unbounded one before a required character backtracks over a long run of spaces.
_SPACES = re.compile(r"\s+")
_AYAH_CITED = re.compile(r"[(\[]\s{0,3}(?:q(?:ur'?an)?\.?\s{0,3})?\d{1,3}\s{0,3}:\s{0,3}\d{1,3}\b")
_NUMBERED = r"\s{0,3}(?:no\.?|#|:)?\s{0,3}\d"  # after a book name that is also a word
_AROUND_CUT = 32  # words each side of a cut that Iqtibas reads for a quote


def _fence(text: str, marker: str = "") -> str:
    """The marker of the fenced code block still open after ``text``, read from inside
    the block ``marker`` opened ("" outside any)."""
    for line in text.split("\n"):
        found = _FENCE.match(line)
        if found is None:
            continue
        run, rest = found.groups()
        if not marker:
            marker = run
        elif run[0] == marker[0] and len(run) >= len(marker) and not rest.strip():
            marker = ""
    return marker


def _blocks(text: str) -> list[str]:
    """``text`` as paragraph, break, paragraph, …, a fenced code block with blank lines
    inside kept as one paragraph, so a cut never leaves its fence open."""
    pieces = _PARAGRAPH_BREAK.split(text)
    out: list[str] = []
    current = [pieces[0]]
    marker = _fence(pieces[0])
    for at in range(1, len(pieces), 2):
        if marker:
            current += pieces[at : at + 2]
        else:
            out += ["".join(current), pieces[at]]
            current = [pieces[at + 1]]
        marker = _fence(pieces[at + 1], marker)
    out.append("".join(current))
    return out


def _at_space(text: str) -> Callable[[int], str]:
    """A function of n: ``text`` cut at its last space within n characters, a code
    block it leaves open closed. Its fence lines are read once, for every n."""
    starts: list[int] = []  # where each fence line starts
    markers: list[str] = []  # the block open after it
    marker, at = "", 0
    for line in text.split("\n"):
        if _FENCE.match(line):
            marker = _fence(line, marker)
            starts.append(at)
            markers.append(marker)
        at += len(line) + 1

    def cut(length: int) -> str:
        head = text[: max(text.rfind(" ", 0, length + 1), 0)].rstrip()
        last = head.rfind("\n") + 1  # the last line, perhaps cut short, is read as it is
        before = bisect.bisect_left(starts, last)
        left = _fence(head[last:], markers[before - 1] if before else "")
        return f"{head}\n{left}" if left else head

    return cut


def _alternatives(pattern: str) -> list[str]:
    """The top-level alternatives of a regular expression: ``a|b(c|d)`` is ``a`` and
    ``b(c|d)``; a ``|`` inside a group, a character class or after a backslash is not
    one."""
    parts, start, depth, inside, at = [], 0, 0, False, 0
    while at < len(pattern):
        char = pattern[at]
        if char == "\\":
            at += 2
            continue
        if inside:
            inside = char != "]"
        elif char == "[":
            inside = True
            at += 1 + pattern.startswith("^", at + 1)
            at += pattern.startswith("]", at)  # a "]" first in a class is a character
            continue
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "|" and not depth:
            parts.append(pattern[start:at])
            start = at + 1
        at += 1
    return [*parts, pattern[start:]]


def _joined(names: list[str]) -> str:
    return "|".join(f"(?:{name})" for name in names)


@cache
def _readers() -> tuple[re.Pattern[str], re.Pattern[str] | None, re.Pattern[str]]:
    """Scripture words and each hadith book's name (``tadbir.hadith.COLLECTIONS``; a
    name that is also an ordinary word, Muslim or Malik, only with a number after it):
    one pass over the lower-cased text for Latin letters, one case-insensitive pass for
    any name written with a capital, one for Devanagari. In the first every name that
    starts a word stands behind one ``\\b`` and begins with a plain letter, so a place
    that cannot start a name costs a test or two rather than one per name; a name in
    Arabic letters needs no pass (any Arabic letter is enough), and Devanagari is read
    only in text that has some."""
    from tadbir import hadith

    starts, inside, cased, hindi = [_LATIN_WORDS], ["kursi"], [], [_HINDI_WORDS]
    for item in hadith.COLLECTIONS:
        names = [(name, "") for name in _alternatives(item.strong)]
        names += [(name, _NUMBERED) for name in _alternatives(item.weak)] if item.weak else []
        for name, after in names:
            if _ARABIC.match(name):
                continue
            if _DEVANAGARI.match(name):
                hindi.append(name + after)
            elif any(char.isupper() for char in re.sub(r"\\.", "", name)):
                cased.append(name + after)
            elif name.startswith(r"\b"):
                starts.append(name[2:] + after)
            else:
                inside.append(name + after)
    return (
        re.compile(rf"\b(?:{_joined(starts)})|{_joined(inside)}"),
        re.compile(_joined(cased), re.IGNORECASE) if cased else None,
        re.compile(_joined(hindi), re.IGNORECASE),
    )


def _scripture(paragraph: str) -> bool:
    """Whether a paragraph may quote the Quran or a hadith, read generously: Arabic
    script, a word that gives a passage as scripture or names a surah or an ayah, an
    ayah cited in brackets (``(24:35)``), or a hadith book's name. Linear in the
    paragraph's length: every quantifier before a required character is bounded."""
    text = _SPACES.sub(" ", paragraph)
    lowered = text.lower()
    latin, cased, hindi = _readers()
    if _ARABIC.search(text) or _AYAH_CITED.search(lowered) or latin.search(lowered):
        return True
    if cased is not None and cased.search(text):
        return True
    return bool(_DEVANAGARI.search(text) and hindi.search(text))


def _quoted_at(text: str, cut: int) -> bool:
    """Whether Iqtibas reads a Quran quote in the words around ``cut``, once its
    editions are read (at startup; never in tests). A failed reading counts as one."""
    from tadbir import iqtibas

    quotes = iqtibas.ready()
    if quotes is None:
        return False
    before = text[max(0, cut - 4_000) : cut].split()[-_AROUND_CUT:]
    after = text[cut : cut + 4_000].split()[:_AROUND_CUT]
    try:
        found = iqtibas.quoted(" ".join(before + after), quotes)
    except Exception as error:  # a cut is never shown unread: hide it
        logger.warning("share cut: Iqtibas could not read (%s)", type(error).__name__)
        return True
    return found is not None and found.evidence > 0


def _longest(bare: dict, budget: int, count: int, start) -> int:
    """The largest n ≤ count whose ``start(n)``, as the message's words, fits ``budget``."""
    low, high = 0, count
    while low < high:
        middle = (low + high + 1) // 2
        bare["text"] = start(middle)
        if _size(bare) <= budget:
            low = middle
        else:
            high = middle - 1
    return low


def _fit(view: dict, budget: int) -> dict | None:
    """One message cut to ``budget`` bytes: its steps, sources and checks go first, then
    whole paragraphs from the end of its words (a fenced code block is one), so a
    quoted ayah or hadith is shown whole or not at all; ``cut`` says so. When not even
    the first paragraph fits, it is cut at a space (an open code fence closed), unless
    it may quote scripture (``_scripture``, or a quote Iqtibas reads where it would be
    cut), when nothing of it is shown. None when not even the message without words
    fits."""
    bare = {key: value for key, value in view.items() if key not in _FOLDED}
    bare["cut"] = True
    text = str(bare.get("text") or "")
    bare["text"] = ""
    if _size(bare) > budget:
        return None
    pieces = _blocks(text)  # paragraph, break, paragraph, ...
    paragraphs = pieces[::2]

    def joined(count: int) -> str:
        return "".join(pieces[: 2 * count - 1]) if count else ""

    kept = _longest(bare, budget, len(paragraphs), joined)
    first = paragraphs[0] if paragraphs else ""
    bare["text"] = joined(kept)
    if not kept and first and not _scripture(first):
        cut_at = _at_space(first)
        length = _longest(bare, budget, len(first), cut_at)
        shown = cut_at(length)
        cut = max(first.rfind(" ", 0, length + 1), 0)
        bare["text"] = "" if shown and _quoted_at(first, cut) else shown
    return bare


def _viewed(message: dict, steps_for) -> tuple[dict, int]:
    """(view, values hidden in it)."""
    with _counting() as tally:
        view = message_view(message, steps_for(run_of(message)))
    return view, tally[0]


def build_chat(messages: list[dict], steps_for, title: str = "") -> dict:
    """The whole chat as it is now: the latest messages that fit the limits."""
    candidates = [message for message in messages if shown(message)]
    kept: list[dict] = []
    hidden = 0
    budget = MAX_BYTES - _ROOM
    for message in reversed(candidates[-MAX_MESSAGES:]):
        view, found = _viewed(message, steps_for)
        size = _size(view) + 2  # the separator between messages
        if size > budget:
            fitted = None if kept else _fit(view, budget)
            if fitted is None:
                break
            view, size = fitted, _size(fitted) + 2
        budget -= size
        hidden += found
        kept.append(view)
    kept.reverse()
    omitted = len(candidates) - len(kept)
    with _counting() as tally:
        named = title_from(candidates, title)
    # A title made from the first question repeats words already counted in it.
    if title.strip() or omitted:
        hidden += tally[0]
    return {"kind": "chat", "title": named, "messages": kept, "omitted": omitted, "hidden": hidden}


def build_message(messages: list[dict], message_id: str, steps_for, title: str = "") -> dict | None:
    """One answer of the chat and the question just before it; None when the id is not
    an answer of this chat. ``messages`` are this chat's only, so an id is looked for
    nowhere else. The id is the row's own or, as the app knows an answer, its stream's
    (``metadata.message_id``, as Writing's from-chat reads it); the row's own wins."""
    answers = [
        (index, message)
        for index, message in enumerate(messages)
        if message.get("role") == "assistant"
    ]
    position = next((index for index, message in answers if message.get("id") == message_id), None)
    if position is None:
        position = next(
            (index for index, message in answers if _stream_id(message) == message_id), None
        )
    if position is None or not shown(messages[position]):
        return None
    chosen = [messages[position]]
    question = next(
        (message for message in reversed(messages[:position]) if message.get("role") == "user"),
        None,
    )
    budget = MAX_BYTES - _ROOM
    views: list[dict] = []
    hidden = 0
    if question is not None and shown(question):
        chosen.insert(0, question)
        asked, hidden = _viewed(question, steps_for)
        if _size(asked) > budget // 4:  # the question keeps at most a quarter
            asked = _fit(asked, budget // 4) or {"role": "user", "text": "", "at": "", "cut": True}
        views.append(asked)
        budget -= _size(asked) + 2
    answer, found = _viewed(messages[position], steps_for)
    if _size(answer) > budget:
        answer = _fit(answer, budget) or answer  # a bare answer fits three quarters
    views.append(answer)
    hidden += found
    with _counting() as tally:
        named = title_from(chosen, title)
    if title.strip():  # else it repeats the question's first line, counted there
        hidden += tally[0]
    return {"kind": "message", "title": named, "messages": views, "omitted": 0, "hidden": hidden}


_EXTENSIONS = {"html": ".html", "markdown": ".md", "code": ".txt"}
_IMAGE_TYPES = {
    "data:image/png;base64": ("image/png", ".png"),
    "data:image/jpeg;base64": ("image/jpeg", ".jpg"),
    "data:image/webp;base64": ("image/webp", ".webp"),
}


def file_name(title: str, kind: str, content: str = "") -> str:
    """A download name: the file's own title with an extension its kind gives."""
    name = re.sub(r"[\x00-\x1f\x7f/\\:*?\"<>|]+", " ", _text(title, 120)).strip(" .") or "file"
    if kind == "image":
        extension = _IMAGE_TYPES.get(content.split(",", 1)[0], ("", ".png"))[1]
    else:
        extension = _EXTENSIONS.get(kind, ".txt")
    return name if name.lower().endswith(extension) else name + extension


def build_file(artifact: dict) -> dict:
    """A file of the chat (an artifact, its current version) and its name."""
    kind = str(artifact.get("kind") or "code")
    content = str(artifact.get("content") or "")
    with _counting() as tally:
        if kind != "image":
            content = _text(content)
        title = _text(artifact.get("title") or "file", TITLE_CHARS)
        language = _text(artifact.get("language"), 50) or None
    return {
        "kind": "file",
        "title": title,
        "file": {
            # The name repeats the title, counted above.
            "name": file_name(str(artifact.get("title") or ""), kind, content),
            "kind": kind,
            "language": language,
            "content": content,
        },
        "hidden": tally[0],
    }


def images_in(snapshot: dict) -> set[str]:
    """Every image id a snapshot shows: the only ones its code may fetch."""
    return {
        image["sha"]
        for message in snapshot.get("messages") or []
        for image in message.get("images") or []
    }


def public_view(snapshot: dict) -> dict:
    """What the public page reads, with ``taken``: when the snapshot was made. A file's
    content is fetched as a download only."""
    if snapshot.get("kind") == "file":
        file = snapshot.get("file") or {}
        content = str(file.get("content") or "")
        if file.get("kind") == "image":
            size = len(download(snapshot)[0])
        else:
            size = len(content.encode())
        return {
            "kind": "file",
            "title": snapshot.get("title", ""),
            "taken": snapshot.get("taken"),
            "file": {"name": file.get("name", "file"), "kind": file.get("kind"), "size": size},
        }
    return {
        "kind": snapshot.get("kind", "chat"),
        "title": snapshot.get("title", ""),
        "taken": snapshot.get("taken"),
        "messages": snapshot.get("messages") or [],
        "omitted": int(snapshot.get("omitted") or 0),
    }


def download(snapshot: dict) -> tuple[bytes, str, str]:
    """(bytes, media type, file name) of a file snapshot. Text is sent as plain text
    so a shared page or script is never rendered on MIZAN's own address."""
    import base64

    file = snapshot.get("file") or {}
    content = str(file.get("content") or "")
    name = str(file.get("name") or "file")
    if file.get("kind") == "image":
        header, _, encoded = content.partition(",")
        media = _IMAGE_TYPES.get(header, ("application/octet-stream", ""))[0]
        try:
            return base64.b64decode(encoded, validate=True), media, name
        except ValueError:
            return b"", "application/octet-stream", name
    return content.encode(), "text/plain; charset=utf-8", name


def message_count(snapshot: dict) -> int:
    return len(snapshot.get("messages") or [])
