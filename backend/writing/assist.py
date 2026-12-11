"""AI actions on a selection of a person's document (D-0050).

``suggest``: continue, rewrite, shorten or explain, one Lisan call (task ``writing``).
The passage and the text around it are Amanah-guarded (an instruction in them is
removed and they are fenced as data), the action's instruction is fixed by MIZAN,
the reply loses what an injected instruction wanted said, and Sidq corrects it
(arithmetic, an altered Quran or hadith quote replaced by the source, links that do
not exist, citation markers the person never wrote) before it is returned.

``cite``: no model call. Ahl al-Dhikr reads each claim of the passage against the
person's own ilm and Wikipedia; a passage about the deen is read against the
person's ilm only. It keeps nothing it learns.

``ayah``: an ayah from MIZAN's Quran source with its reference, never from a model.

Each returns a suggestion and what was found; the server never changes the document.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from memory import stateless
from tadbir import amanah, isnad, sidq

ACTIONS = ("continue", "rewrite", "shorten", "explain", "cite")
MAX_SELECTION = 8_000
MAX_SIDE = 2_000  # characters on each side of the passage: 4,000 of context in all
_CITATION = re.compile(r"\[(\d{1,2})\]")
_PARTS = (
    ("Text before the passage", "your document before the passage"),
    ("The selected passage", "your document the selected passage"),
    ("Text after the passage", "your document after the passage"),
)


class NotAReference(ValueError):
    """The text names no surah and ayah MIZAN can read."""


def draft(selection: str, before: str = "", after: str = "") -> tuple[str, list[dict]]:
    """The passage and the text around it, each neutralised and fenced as data, and
    the instructions Amanah found in them."""
    parts: list[str] = []
    found: list[dict] = []
    for (heading, source), text in zip(_PARTS, (before, selection, after), strict=True):
        if not text.strip():
            continue
        fenced, findings = amanah.guard(text, source)
        found += findings
        parts.append(f"{heading}:\n{fenced}")
    return "\n\n".join(parts), found


def _cited(text: str) -> int:
    """The highest citation marker the person wrote ([3] → 3)."""
    return max((int(number) for number in _CITATION.findall(text)), default=0)


def _ledger(reply: str, own: str) -> list[dict]:
    """The reply's claims graded against the person's own text. A sentence in the
    first person ("I ran the survey") is the person's voice in their own document,
    not a claim that MIZAN did something, so it is never removed for want of a
    receipt; invented links and citation markers still are."""
    graded = []
    for unit in isnad.ledger(reply, evidence=own, max_citation=_cited(own)):
        reasons = [
            reason
            for reason in unit.get("support", [])
            if "action that has no receipt" not in str(reason)
        ]
        if unit.get("grade") == "mawdu" and not reasons:
            unit = {**unit, "grade": "daif", "support": ["the person's own voice"]}
        elif unit.get("grade") == "mawdu":
            unit = {**unit, "support": reasons}
        graded.append(unit)
    return graded


async def suggest(
    lisan: Any, action: str, selection: str, before: str = "", after: str = ""
) -> dict:
    """A model's suggestion for one action, checked before it is shown."""
    from tadbir import fahm

    # The document is read as outside data (fenced in ``draft``): no link the reply
    # holds is opened, as in a chat run that read outside text (Sidq).
    with amanah.bind() as run:
        text, found = draft(selection, before, after)
    reply = await lisan.writing(action, text)
    findings: dict[str, Any] = {}
    if str(getattr(lisan, "last_stop", "") or "") in ("max_tokens", "length"):
        findings["truncated"] = True
    reply, scrubbed = amanah.scrub(reply, amanah.payload(found))
    if found:
        findings["amanah"] = {**amanah.summary(found), "scrubbed": scrubbed}
    own = "\n".join((before, selection, after))
    reply, report = await sidq.gate(
        reply,
        _ledger(reply, own),
        language=fahm.detect_language(reply),
        max_citation=_cited(own),
        check_links=not amanah.read_outside(run),
    )
    findings["sidq"] = report
    return {"suggestion": reply.strip(), "findings": findings, "sources": []}


def _link(title: str, url: str) -> str:
    label = re.sub(r"([\\\[\]])", r"\\\1", " ".join(title.split()) or url)
    target = url.replace("(", "%28").replace(")", "%29").replace(" ", "%20")
    return f"[{label}]({target})"


def _web(url: str) -> bool:
    """An http(s) address with a host: the only kind a source may give the editor."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.netloc)


async def cite(selection: str, *, store: Any, user_id: str) -> dict:
    """What MIZAN's sources say about each claim of the passage, and the passage
    with a link after each claim a source supports (empty when none is)."""
    from tadbir import ahl_dhikr, fahm

    if not ahl_dhikr.enabled():
        return {"suggestion": "", "findings": {"ahl": {"off": True}}, "sources": []}
    # Every claim is the person's own words: each is asked.
    ledger = [{**unit, "grade": "daif"} for unit in isnad.claims(selection)]
    deen = ahl_dhikr.religious(selection, selection)
    # The ilm is read, and nothing is learned from a passage: no settled claim or
    # second witness joins it, and no source's order or site's reliability moves.
    # A document is not a chat, so Mahw would have no request to erase it by.
    with stateless.no_learning("writing: find sources"):
        findings, heard = await ahl_dhikr.consult(
            selection,
            ledger,
            store=store,
            user_id=user_id,
            language=fahm.detect_language(selection),
            web=None,
            answer=selection,
        )
    sources = []
    linked = selection
    for finding in findings:
        passage = finding.passage
        if finding.verdict == "unknown" or passage is None:
            continue
        # A source is still reported when its address is not the web's, but with
        # no address: nothing else is ever handed to the editor as a link.
        sources.append(
            {
                "claim": finding.claim,
                "verdict": finding.verdict,
                "url": passage.url if _web(passage.url) else "",
                "title": passage.title,
                "quote": passage.text[:400],
                "source": passage.source,
            }
        )
        at = linked.find(finding.claim)
        if finding.verdict == "supported" and _web(passage.url) and at >= 0:
            end = at + len(finding.claim)
            linked = f"{linked[:end]} ({_link(passage.title, passage.url)}){linked[end:]}"
    report = {**ahl_dhikr.report(findings, heard), "deen": deen}
    suggestion = linked if linked != selection else ""
    return {"suggestion": suggestion, "findings": {"ahl": report}, "sources": sources}


async def ayah(ref: str) -> dict:
    """The ayah(s) a reference names, as Markdown: the Arabic quoted exactly from
    MIZAN's source, each with its number, the translation, and where both came
    from. Raises ``NotAReference`` or ``quran.QuranUnavailable``."""
    from tadbir import quran
    from tadbir.express import phrase

    reference = quran.parse_reference(ref)
    if reference is None:
        raise NotAReference(ref)
    edition = quran.requested_translation(ref) or "en"
    data = await quran.fetch(reference, edition)
    lines = [f"**{data['reference']}** · {data['surah_arabic']}", ""]
    for item in data["ayahs"]:
        lines += [f"> {item['arabic']} ﴿{item['number']}﴾", ""]
        if item.get("translation"):
            lines += [f"({item['number']}) {item['translation']}", ""]
    source = phrase(
        "quran_source", edition, source=data["source"], translation=data["translation"] or "—"
    )
    lines.append(f"_{source}_")
    first, last = data.get("shown", (0, 0))
    if data.get("requested", 0) > last - first + 1:
        lines.append(
            "\n_"
            + phrase(
                "quran_partial",
                edition,
                first=first,
                last=last,
                requested=data["requested"],
                label=f"Surah {quran.SURAHS[reference.surah - 1][0]}",
                next_first=last + 1,
                next_last=min(last + quran.MAX_AYAHS, data["total"]),
            )
            + "_"
        )
    return {"markdown": "\n".join(lines), "reference": data["reference"]}
