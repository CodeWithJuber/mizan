"""A scripted call for the person: MIZAN's words, a few questions, the answers as text.

The model writes what the call says and asks; the person allows it on a card that
shows the number, every word, the questions, the longest length and its most cost
(``place_call`` is in ``approvals.ALWAYS_ASK``). Twilio fetches the call's words
from MIZAN (TwiML): the first words say an AI assistant is calling on behalf of the
person and that nothing is recorded, then ``<Say>`` the script, then each question
in a ``<Gather input="speech">``. Nothing is recorded (D-0088): the callee's spoken
answers come back as text and are kept in the person's own file, which Mahw erases
with the chat. Calls ring only from 08:00 to 21:00 where the phone is, never an
emergency, premium-rate or shared-cost number, never with the Quran or a hadith in
the words. The money for the longest call is admitted before dialing and settled
once, by the minutes Twilio reports. Nothing here logs a number or the words."""

from __future__ import annotations

import logging
import math
import secrets
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from phone import numbers, service, store, twilio
from phone.config import Config
from phone.service import PhoneError

logger = logging.getLogger("mizan.phone")

VOICE_PATH = "/api/public/twilio/voice"
MAX_SCRIPT = 600
MAX_QUESTIONS = 3
MAX_QUESTION = 200
MAX_ANSWER = 500
RING_SECONDS = 30
# English only for now: Twilio's default voice speaks it on every account. Another
# language needs a voice the owner chose for it (docs/phone.md, Next).
LANGUAGES = ("en-US", "en-GB", "en-IN", "en-AU")
TERMINAL = frozenset({"completed", "busy", "failed", "no-answer", "canceled"})
# After a call's longest length, its report has this long to come before MIZAN asks
# Twilio how the call went; a call Twilio cannot tell about yet is asked again later.
REPORT_GRACE = timedelta(minutes=10)
ASK_AGAIN = timedelta(minutes=30)
HANGUP = '<?xml version="1.0" encoding="UTF-8"?>\n<Response><Hangup /></Response>'


def now() -> datetime:
    """The time the quiet hours are read against (tests set it)."""
    return datetime.now(UTC)


def disclosure(name: str) -> str:
    """The call's first words: who is calling, for whom, and that nothing is recorded."""
    return (
        f"Hello. This is an AI assistant calling on behalf of {name}, using MIZAN. "
        f"This call is not recorded; your spoken answers are written down for {name}."
    )


def closing(name: str, asked: bool) -> str:
    if asked:
        return f"Thank you. I will pass your answers to {name}. Goodbye."
    return "Thank you. Goodbye."


# ── before anyone is asked ───────────────────────────────────────────────


def _ready_for_calls(cfg: Config) -> None:
    if not cfg.calls():
        raise PhoneError(
            "calls_off", "Calls are not set up on this MIZAN (an administrator turns them on)", 503
        )


def _words(value: Any, limit: int, *, empty: str, long: str, what: str) -> str:
    words = " ".join(str(value or "").split())
    if not words:
        raise PhoneError(empty, f"There is no {what} to say", 400)
    if len(words) > limit:
        raise PhoneError(long, f"A call's {what} holds at most {limit} characters", 400)
    return words


def _questions(raw: Any) -> list[str]:
    if raw is None or raw == "":
        return []
    items = [raw] if isinstance(raw, str) else list(raw) if isinstance(raw, list | tuple) else []
    found = [" ".join(str(item or "").split()) for item in items]
    found = [item for item in found if item]
    if len(found) > MAX_QUESTIONS:
        raise PhoneError(
            "too_many_questions", f"A call asks at most {MAX_QUESTIONS} questions", 400
        )
    for item in found:
        if len(item) > MAX_QUESTION:
            raise PhoneError(
                "question_too_long", f"A question holds at most {MAX_QUESTION} characters", 400
            )
    return found


def _language(raw: Any) -> str:
    chosen = str(raw or "").strip() or LANGUAGES[0]
    for known in LANGUAGES:
        if chosen.casefold() == known.casefold():
            return known
    raise PhoneError("unsupported_language", f"A call speaks one of: {', '.join(LANGUAGES)}", 400)


def _no_scripture(texts: list[str]) -> None:
    """The Quran and hadith are never synthesised: not their words, not a passage in
    Arabic, not a reference read aloud before a translation."""
    from imtihan.ibrah import holds_scripture
    from tadbir.ahl_dhikr import cites_scripture

    for text in texts:
        if holds_scripture(text) or cites_scripture(text):
            raise PhoneError(
                "scripture",
                "MIZAN never speaks the Quran or a hadith in a call: leave the passage out, "
                "or share it in writing instead",
                400,
            )


def _local_times(e164: str, at: datetime) -> str:
    shown = []
    for zone in numbers.zones(e164):
        try:
            shown.append(at.astimezone(ZoneInfo(zone)).strftime("%H:%M"))
        except (KeyError, ValueError):
            continue
    return " or ".join(dict.fromkeys(shown)) or "unknown"


def _callable(e164: str) -> None:
    at = now()
    if not numbers.callable_now(e164, at):
        start, end = numbers.CALL_HOURS
        raise PhoneError(
            "quiet_hours",
            f"It is {_local_times(e164, at)} where this phone is: MIZAN calls only from "
            f"{start:02d}:00 to {end:02d}:00 there. Ask again in those hours.",
            409,
        )


def prepare(
    owner: str, to: Any, script: Any, questions: Any, language: Any, *, admin: bool
) -> dict[str, Any]:
    """Everything about a call before anyone is asked: who, every word, the most it
    costs. Raises ``PhoneError`` for any reason it would not be placed."""
    cfg = service.config()
    _ready_for_calls(cfg)
    said = _words(script, MAX_SCRIPT, empty="empty_script", long="script_too_long", what="script")
    asked = _questions(questions)
    spoken = _language(language)
    _no_scripture([said, *asked])
    name = store.name_get(owner)
    if not name:
        raise PhoneError(
            "name_missing",
            "Texts and calls carry your name: set it on Settings → Phone first",
            409,
        )
    e164, contact = service.recipient(owner, to)
    service.may_reach(owner, e164, cfg)
    _callable(e164)
    minute = float(cfg.call_minute_usd or 0)
    most = round(cfg.call_max_minutes * minute, 6)
    service.fits(owner, most, "phone:call", admin=admin)
    return {
        "number": e164,
        "display": numbers.display(e164),
        "name": contact,
        "on_behalf": name,
        "disclosure": disclosure(name),
        "script": said,
        "questions": asked,
        "language": spoken,
        "max_minutes": cfg.call_max_minutes,
        "minute_usd": minute,
        "max_cost_usd": most,
    }


def card(prepared: dict[str, Any]) -> str:
    """What the approval card says: the number, every word, the most it costs."""
    who = prepared["display"] + (f" ({prepared['name']})" if prepared["name"] else "")
    asks = prepared["questions"]
    questions = (
        " It asks: " + " ".join(f"{n}) “{q}”" for n, q in enumerate(asks, 1)) + "."
        if asks
        else " It asks nothing."
    )
    return (
        f"Call {who} from MIZAN's number for {prepared['on_behalf']}. "
        f"It first says: “{prepared['disclosure']}” Then: “{prepared['script']}”.{questions} "
        "The call is not recorded; spoken answers are written down for you. "
        f"At most {prepared['max_minutes']} minutes, up to ${prepared['max_cost_usd']:.4f} "
        f"(${prepared['minute_usd']:.4f} a minute, charged by the minutes it lasts). "
        "A call is always asked first, in every mode."
    )


def preview(prepared: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "phone_call",
        "to": prepared["display"],
        "name": prepared["name"],
        "disclosure": prepared["disclosure"],
        "script": prepared["script"],
        "questions": list(prepared["questions"]),
        "language": prepared["language"],
        "max_minutes": prepared["max_minutes"],
        "minute_usd": prepared["minute_usd"],
        "max_cost_usd": prepared["max_cost_usd"],
    }


# ── placing it ───────────────────────────────────────────────────────────


def _address(cfg: Config, ref: str, tail: str = "") -> str:
    return f"{cfg.public_url}{VOICE_PATH}/{ref}{tail}"


async def place(
    owner: str,
    *,
    chat_id: str,
    to: Any,
    script: Any,
    questions: Any,
    language: Any,
    admin: bool,
    shown: str | None = None,
) -> dict[str, Any]:
    """Place one call the person allowed. Every check runs again here: a held call
    may be allowed hours later, at night, or after the money is gone, and what is said
    must be what its card showed."""
    prepared = prepare(owner, to, script, questions, language, admin=admin)
    service.as_shown(prepared, shown)
    cfg = service.config()
    e164, most = prepared["number"], prepared["max_cost_usd"]
    ref = secrets.token_urlsafe(18)
    fee = service.charge(owner, most, "phone:call", admin=admin)
    try:
        call_id = store.call_add(
            owner,
            chat_id=chat_id,
            ref=ref,
            e164=e164,
            name=prepared["name"],
            on_behalf=prepared["on_behalf"],
            script=prepared["script"],
            questions=prepared["questions"],
            language=prepared["language"],
            reserved_usd=most,
            fee=fee,
            due=now()
            + timedelta(seconds=RING_SECONDS + prepared["max_minutes"] * 60)
            + REPORT_GRACE,
        )
    except store.Unavailable:
        service.refund(owner, fee)
        raise
    try:
        placed = await service.client(cfg).place_call(
            e164,
            url=_address(cfg, ref),
            status_callback=_address(cfg, ref, "/status"),
            time_limit=prepared["max_minutes"] * 60,
            timeout=RING_SECONDS,
        )
    except twilio.TwilioError as error:
        if error.sent is False:
            service.refund(owner, fee)
            store.call_update(
                owner, call_id, status="failed", cost_usd=0.0, charged=1, ended=store.now_text()
            )
        else:
            # Twilio may have placed it: the status it reports settles the money.
            store.call_update(owner, call_id, status="unknown")
        service.receipt(
            owner, "call", e164, prepared["script"], most if error.sent is None else 0.0,
            outcome=error.code,
        )  # fmt: skip
        raise service.twilio_refused(error, e164) from None
    store.call_update(owner, call_id, sid=placed["sid"], status=placed["status"] or "queued")
    service.receipt(
        owner, "call", e164, prepared["script"], most, max_minutes=prepared["max_minutes"]
    )
    return {
        "placed": True,
        "call_id": call_id,
        "to": prepared["display"],
        "name": prepared["name"],
        "status": placed["status"] or "queued",
        "max_minutes": prepared["max_minutes"],
        "max_cost_usd": most,
        "answers": "The callee's answers are kept as text on Settings → Phone, under calls.",
    }


# ── the call's words (TwiML) and what Twilio reports ─────────────────────


def _document(root: ET.Element) -> str:
    # ElementTree escapes every word the model or the person wrote.
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _say(parent: ET.Element, words: str, language: str) -> None:
    ET.SubElement(parent, "Say", {"language": language}).text = words


def _ask_or_close(root: ET.Element, cfg: Config, ref: str, call: dict[str, Any], step: int) -> None:
    asked = list(call["questions"])
    language = str(call["language"])
    if step < len(asked):
        gather = ET.SubElement(
            root,
            "Gather",
            {
                "input": "speech",
                "action": _address(cfg, ref, f"/answer/{step}"),
                "method": "POST",
                "language": language,
                "speechTimeout": "auto",
                "timeout": "6",
                # An empty answer still calls back, so the next question is asked.
                "actionOnEmptyResult": "true",
            },
        )
        _say(gather, asked[step], language)
        return
    _say(root, closing(str(call["on_behalf"]), bool(asked)), language)
    ET.SubElement(root, "Hangup")


def _found(ref: str) -> tuple[str, dict[str, Any]] | None:
    where = store.call_of(ref)
    if where is None:
        return None
    owner, call_id = where
    call = store.call_row(owner, call_id)
    return (owner, call) if call is not None else None


def start(cfg: Config, ref: str) -> str:
    """The call's first words: the disclosure, the script, the first question."""
    found = _found(ref)
    if found is None:
        return HANGUP  # unknown, or erased by Mahw while it rang
    _, call = found
    root = ET.Element("Response")
    _say(root, disclosure(str(call["on_behalf"])), str(call["language"]))
    _say(root, str(call["script"]), str(call["language"]))
    _ask_or_close(root, cfg, ref, call, 0)
    return _document(root)


def _first(fields: Mapping[str, list[str]], name: str) -> str:
    values = fields.get(name) or [""]
    return str(values[0])


def answered(cfg: Config, ref: str, step: int, fields: Mapping[str, list[str]]) -> str:
    """Keep the callee's answer to question ``step`` as words, then ask the next."""
    found = _found(ref)
    if found is None:
        return HANGUP
    owner, call = found
    asked = list(call["questions"])
    if 0 <= step < len(asked):
        speech = " ".join(_first(fields, "SpeechResult").split())[:MAX_ANSWER]
        if speech:
            try:
                confidence: float | None = max(0.0, min(1.0, float(_first(fields, "Confidence"))))
            except ValueError:
                confidence = None
            # Keyed by (call, step): Twilio retrying the same answer keeps it once.
            store.answer_add(owner, str(call["id"]), step, asked[step], speech, confidence)
        store.call_update(owner, str(call["id"]), step=step + 1)
    root = ET.Element("Response")
    _ask_or_close(root, cfg, ref, call, max(0, step + 1))
    return _document(root)


def billed(duration_s: int, cfg: Config, reserved: float) -> float:
    """Every started minute at the call price, never above what was admitted."""
    minutes = math.ceil(max(0, duration_s) / 60)
    return round(min(float(reserved), minutes * float(cfg.call_minute_usd or 0)), 6)


def ended(cfg: Config, ref: str, fields: Mapping[str, list[str]]) -> None:
    """Twilio's status report: the call's state, and once it is over, its cost."""
    status = _first(fields, "CallStatus").strip().lower()[:20]
    try:
        duration = max(0, int(_first(fields, "CallDuration") or 0))
    except ValueError:
        duration = 0
    found = _found(ref)
    if found is None:
        _settle_erased(cfg, ref, status, duration)
        return
    owner, call = found
    if status not in TERMINAL:
        if status:
            store.call_update(owner, str(call["id"]), status=status)
        return
    if not store.claim_charge(owner, str(call["id"])):
        return  # already settled: Twilio retried the report
    cost = billed(duration, cfg, float(call["reserved_usd"] or 0))
    service.refund(owner, str(call["fee"]), cost)
    store.call_update(
        owner,
        str(call["id"]),
        status=status,
        duration_s=duration,
        cost_usd=cost,
        ended=store.now_text(),
    )
    service.receipt(
        owner, "call_ended", str(call["number"]), "", cost, duration_s=duration, outcome=status
    )


def _settle_erased(cfg: Config, ref: str, status: str, duration: int) -> None:
    """A call whose chat Mahw erased while it rang: only its fee is left to settle."""
    debt = store.owed(ref)
    if debt is None or status not in TERMINAL or not store.paid(ref):
        return
    owner = str(debt["owner_id"])
    service.refund(owner, str(debt["fee"]), billed(duration, cfg, float(debt["reserved_usd"])))


async def sweep(cfg: Config | None = None) -> int:
    """Calls past their longest length with no report: ask Twilio how each went and
    settle it, so no call stays charged at its most. Returns how many were settled.
    It runs after new calls are turned off too (their reports no longer reach MIZAN);
    with the phone off or no call price, the calls wait until it is back."""
    cfg = cfg or service.config()
    if not cfg.settles():
        return 0
    settled = 0
    client = service.client(cfg)
    for debt in store.owed_due(now()):
        ref, sid = str(debt["ref"]), str(debt["sid"])
        try:
            told = await client.call_status(sid)
        except twilio.TwilioError as error:
            logger.warning("[PHONE] call not settled yet (%s)", error.code)
            store.owed_later(ref, now() + ASK_AGAIN)
            continue
        if told["status"] not in TERMINAL:
            store.owed_later(ref, now() + ASK_AGAIN)
            continue
        ended(cfg, ref, {"CallStatus": [told["status"]], "CallDuration": [str(told["duration_s"])]})
        settled += 1
    return settled
