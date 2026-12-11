"""The phone tools' gate, before anyone is asked: what the card shows, and who may
be reached at all.

A text or a call goes only to a number the person typed in this chat (their
messages and their answers to MIZAN's questions, never text they pasted, a page,
a file or a tool's result) or to a contact of theirs they named in it. A call or
text the owner allowed from a held card was checked when it was held, so only the
rest is checked again (``granted``). Everything else (the number's kind, STOP, the
daily limit, money) is checked here and again when it is sent.

The card is sealed into the call (``service.SHOWN``: a digest of the number, every
word and the price), so what is sent is what the person was shown: when any of it
differs at send time (a contact edited, the name or a price changed), nothing is
sent and the person is asked again (D-0093)."""

from __future__ import annotations

import re
from typing import Any, cast

from phone import numbers, service, store

TOOLS = frozenset({"send_sms", "place_call"})

NOT_GIVEN = (
    "MIZAN texts and calls only a number you typed in this chat or a contact you named "
    "in it, never one from a page, a file or pasted text: say who, in your own words"
)

CHANGED = (
    "What this would send changed since you were shown it (the number, the words or the "
    "price), so it was not sent: MIZAN asks you again with what it would send now"
)

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹०१२३४५६७८९", "0123456789" * 3)
# Phone-like runs in the person's words: digits with spaces, dots, dashes, brackets.
_SPANS = re.compile(r"\+?\d[\d ().-]{1,}\d")
# Labelled outside text ("Page: …", "E-mail: …"): taken out whatever its length,
# where Amanah takes out only 30 characters or more: to the end of the label's line,
# or, for a label alone on its line ("Message:" then the text below it), up to the
# next blank line. Fences and ``>`` blocks are taken out at any length already; a
# plain paste, a short quote or a "Phone: …" line cannot be told from the person's
# own words, and the card is the guard.
_LABELLED = re.compile(
    r"(?im)\b(?:tool\s+)?(?:output|result|page|e-?mail|message|review|text|document|"
    r"content|article|transcript|comment|post)\s*:(?:[ \t\r]*$(?:\n[ \t\r]*\S[^\n]*)*|[^\n]*)"
)


def own_words() -> str:
    """The person's own words in this request: their messages in the chat and their
    answers to MIZAN's questions, with every pasted or fenced region taken out."""
    from tadbir import amanah, tabayyun

    inquiry = tabayyun.current()
    if inquiry is None:
        return ""
    parts = [inquiry.task]
    for turn in inquiry.history:
        if isinstance(turn, dict) and turn.get("role") == "user":
            content = turn.get("content")
            if isinstance(content, str):
                parts.append(content)
    parts.extend(inquiry.answers)
    kept = []
    for part in parts:
        for region in amanah.pasted(part):
            part = part.replace(region, " ")
        kept.append(_LABELLED.sub(" ", part))
    return "\n".join(kept).translate(_DIGITS)


def _said_name(name: str, words: str) -> bool:
    folded = " ".join(name.split()).casefold()
    return (
        bool(folded)
        and re.search(
            r"(?<!\w)" + re.escape(folded) + r"(?!\w)", " ".join(words.split()).casefold()
        )
        is not None
    )


def _typed_number(e164: str, words: str) -> bool:
    where = {numbers.region(e164) or None, None}
    for span in _SPANS.findall(words):
        for region in where:
            try:
                if numbers.normalise(span, region) == e164:
                    return True
            except numbers.NumberRefused:
                continue
    return False


def given(prepared: dict[str, Any]) -> bool:
    """Whether the person themselves gave this recipient in this request."""
    words = own_words()
    if not words:
        return False
    if prepared.get("name"):
        return _said_name(str(prepared["name"]), words)
    return _typed_number(str(prepared["number"]), words)


def _prepare(owner: str, tool_name: str, params: dict, *, admin: bool) -> dict[str, Any]:
    if tool_name == "place_call":
        from phone import calls

        return cast(
            dict[str, Any],
            calls.prepare(
                owner,
                params.get("to"),
                params.get("script"),
                params.get("questions"),
                params.get("language"),
                admin=admin,
            ),
        )
    return cast(
        dict[str, Any],
        service.prepare_text(owner, params.get("to"), params.get("text"), admin=admin),
    )


def _card(tool_name: str, prepared: dict[str, Any]) -> str:
    if tool_name == "place_call":
        from phone import calls

        return str(calls.card(prepared))
    return str(service.text_card(prepared))


def check(
    owner: str, tool_name: str, params: dict, *, granted: bool, admin: bool
) -> tuple[dict | None, str, str]:
    """(refusal, the card's words, the card's seal) for a phone tool; (None, "", "")
    for any other. A call the owner allowed is refused (``changed_since_shown``) when
    what it would send now is not what its card showed."""
    if tool_name not in TOOLS:
        return None, "", ""
    try:
        prepared = _prepare(owner, tool_name, params, admin=admin)
    except service.PhoneError as error:
        return {"error": str(error), "code": error.code}, "", ""
    except store.Unavailable:
        refusal = {"error": "Phone storage is unavailable; try again later", "code": "unavailable"}
        return refusal, "", ""
    if not granted and not given(prepared):
        return {"error": NOT_GIVEN, "code": "recipient_not_given"}, "", ""
    card, seal = _card(tool_name, prepared), service.seal(prepared)
    if granted and not service.same_seal(params.get(service.SHOWN), seal):
        return {"error": CHANGED, "code": "changed_since_shown"}, card, seal
    return None, card, seal


def preview(owner: str, tool_name: str, params: dict, *, admin: bool) -> dict | None:
    """The structured card (number, words, price) sent with the approval prompt."""
    try:
        prepared = _prepare(owner, tool_name, params, admin=admin)
    except (service.PhoneError, store.Unavailable):
        return None
    if tool_name == "place_call":
        from phone import calls

        return cast(dict, calls.preview(prepared))
    return cast(dict, service.text_preview(prepared))
