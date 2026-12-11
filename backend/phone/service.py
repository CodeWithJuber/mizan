"""What MIZAN does with a phone: link the person's own, text, reply, call.

Every paid text or call is admitted by Iqtisad before Twilio is asked
(``charge_fee``), refunded when Twilio surely did not act (``settle_fee``), and
leaves a Sakk ``phone`` receipt holding HMAC digests of the number and the
words, never the number or the words. Nothing here logs a number, a code or
a message."""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from phone import numbers, store, twilio
from phone.config import Config

logger = logging.getLogger("mizan.phone")

CHANNEL = "sms"
RESEND_AFTER = timedelta(seconds=60)

# Tests replace this with ``httpx.MockTransport``: there is no Twilio account here.
TRANSPORT: httpx.AsyncBaseTransport | None = None


class PhoneError(RuntimeError):
    """A typed refusal for the person (``code``), with the HTTP status a route gives."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def config() -> Config:
    return Config.from_env()


def client(cfg: Config) -> twilio.Client:
    return twilio.Client(cfg, transport=TRANSPORT)


def _receipt(owner: str, action: str, e164: str, words: str, cost: float, **extra: Any) -> None:
    """A Sakk receipt: digests of the number and the words, the price, never content."""
    try:
        from security import sakk

        mac = sakk.store().mac
        fields: dict[str, Any] = {
            "action": action,
            "number": mac(owner, e164),
            "cost_usd": round(float(cost), 6),
            **extra,
        }
        if words:
            fields["words"] = mac(owner, words)
        sakk.record(owner, "phone", fields, f"phone · {action} · {numbers.mask(e164)}")
    except Exception:  # noqa: BLE001 - the action happened; the receipt is best effort
        logger.warning("[PHONE] receipt not written")


def charge(owner: str, usd: float, what: str, *, admin: bool) -> str:
    """Admit and record a fee, or ``PhoneError('budget_exhausted')``."""
    from api import iqtisad

    try:
        return str(iqtisad.charge_fee(owner, usd, what, admin=admin))
    except iqtisad.BudgetExhausted as exc:
        raise PhoneError(
            "budget_exhausted",
            f"Your spending limit leaves no room for this (${usd:.4f}); {exc}",
            402,
        ) from None


def refund(owner: str, fee: str, usd: float = 0.0) -> None:
    from api import iqtisad

    iqtisad.settle_fee(owner, fee, usd)


def _refused(error: numbers.NumberRefused) -> PhoneError:
    return PhoneError(error.code, str(error), 400)


# Twilio's refusals that are about the number, not about Twilio or this server.
_TWILIO_STATUS = {"invalid_number": 400, "opted_out": 409}


def _twilio_refused(error: twilio.TwilioError, e164: str) -> PhoneError:
    if error.code == "opted_out":
        # The carrier keeps this phone's STOP; keep it here too, so no one is charged again.
        store.opt_out(e164)
    return PhoneError(error.code, str(error), _TWILIO_STATUS.get(error.code, 502))


def _ready_for_texts(cfg: Config) -> None:
    if not cfg.texts():
        raise PhoneError(
            "phone_off", "Texts are not set up on this MIZAN (an administrator turns them on)", 503
        )


def within_daily(owner: str, cfg: Config) -> None:
    if store.used_today(owner) >= cfg.daily_limit:
        raise PhoneError(
            "daily_limit",
            f"You have used today's {cfg.daily_limit} texts and calls; try again tomorrow",
            429,
        )


def status(owner: str) -> dict[str, Any]:
    cfg = config()
    mine = store.linked(owner)
    waiting = store.pending_sent(owner)
    return {
        **cfg.public(),
        "number_display": numbers.display(cfg.number) if cfg.number else "",
        "linked": (
            {
                "number": mine["number"],
                "display": numbers.display(mine["number"]),
                "linked": mine["linked"],
            }
            if mine
            else None
        ),
        "code_waiting": bool(waiting and datetime.now(UTC) - waiting < store.CODE_TTL),
        "used_today": store.used_today(owner),
    }


# ── linking the person's own phone ───────────────────────────────────────


def _code_text(code: str) -> str:
    return (
        f"{code} is your MIZAN code. It links this phone to your MIZAN account and works "
        "for 10 minutes. If you did not ask for it, ignore this text."
    )


async def start_link(owner: str, raw: str, region: str | None = None, *, admin: bool) -> dict:
    """Text a 6-digit code to the number the person says is theirs."""
    cfg = config()
    _ready_for_texts(cfg)
    try:
        e164 = numbers.allowed(raw, region)
    except numbers.NumberRefused as error:
        raise _refused(error) from None
    if e164 == cfg.number:
        raise PhoneError("own_number", "That is MIZAN's own number; enter your phone's", 400)
    if store.opted_out(e164):
        raise PhoneError(
            "opted_out",
            f"This phone replied STOP to MIZAN's number: text START to "
            f"{numbers.display(cfg.number) or 'it'} first",
            409,
        )
    last = store.pending_sent(owner)
    if last is not None and datetime.now(UTC) - last < RESEND_AFTER:
        raise PhoneError("too_soon", "A code was just sent; wait a minute before asking again", 429)
    within_daily(owner, cfg)
    code = f"{secrets.randbelow(10**6):06d}"
    body = _code_text(code)
    parts, _ = numbers.segments(body)
    cost = parts * float(cfg.sms_usd or 0)
    fee = charge(owner, cost, "phone:code", admin=admin)
    row = store.text_add(
        owner, chat_id="", kind="code", e164=e164, body="", segments=parts, cost_usd=cost, fee=fee
    )
    store.pending_put(owner, e164, code)
    try:
        sent = await client(cfg).send_sms(e164, body)
    except twilio.TwilioError as error:
        if error.sent is False:
            refund(owner, fee)
            store.text_update(owner, row, status="failed", cost_usd=0.0)
            store.drop_pending(owner)
        else:
            store.text_update(owner, row, status="unknown")
        raise _twilio_refused(error, e164) from None
    store.text_update(owner, row, sid=sent["sid"], status=sent["status"] or "sent")
    _receipt(owner, "link_code", e164, "", cost)
    return {"sent": True, "to": numbers.mask(e164), "expires_in": int(store.CODE_TTL.seconds)}


def confirm_link(owner: str, code: str) -> dict:
    result, e164 = store.pending_check(owner, code)
    if result == "none":
        raise PhoneError("no_code", "No code is waiting: ask for one first", 404)
    if result == "expired":
        raise PhoneError("code_expired", "That code has expired: ask for a new one", 410)
    if result == "locked":
        raise PhoneError("too_many_tries", "Too many wrong codes: ask for a new one", 429)
    if result == "wrong":
        raise PhoneError("wrong_code", "That code is not right: check the text and try again", 400)
    from gateway.store import store as bab

    links = bab()
    # Bab's own link: inbound texts from this phone are turns of one MIZAN chat.
    links.redeem(links.new_code(owner, CHANNEL), CHANNEL, store.digest(e164), store.digest(e164))
    _receipt(owner, "linked", e164, "", 0.0)
    return status(owner)


def add_contact(owner: str, name: str, raw: str, region: str | None = None) -> dict[str, Any]:
    """A contact the person typed: a name they may say in a chat, and its number."""
    clean = " ".join(str(name or "").split())
    if not clean or len(clean) > 60 or _number_like(clean):
        raise PhoneError("invalid_name", "Give the contact a name of 1 to 60 characters", 400)
    if not region:
        mine = store.linked(owner)
        region = numbers.region(mine["number"]) if mine else None
    try:
        e164 = numbers.allowed(raw, region)
    except numbers.NumberRefused as error:
        raise _refused(error) from None
    try:
        return dict(store.contact_add(owner, clean, e164))
    except ValueError as error:
        taken = "already" in str(error)
        raise PhoneError(
            "contact_exists" if taken else "too_many_contacts", str(error), 409
        ) from None


# ── texts to others ──────────────────────────────────────────────────────

# The person's own words; MIZAN adds who sent it and how to stop (D-0089).
MAX_TEXT = 480
SIGNATURE = "\n- {name}, sent with MIZAN. Reply STOP to opt out."


def compose(owner: str, text: Any) -> str:
    """The text exactly as it is sent: the person's words, signed with their name."""
    words = str(text or "").strip()
    if not words:
        raise PhoneError("empty_text", "There is nothing to send", 400)
    if len(words) > MAX_TEXT:
        raise PhoneError("text_too_long", f"A text holds at most {MAX_TEXT} characters", 400)
    name = store.name_get(owner)
    if not name:
        raise PhoneError(
            "name_missing",
            "Texts and calls carry your name: set it on Settings → Phone first",
            409,
        )
    return words + SIGNATURE.format(name=name)


def _number_like(value: str) -> bool:
    return sum(char.isdigit() for char in value) >= 3


def recipient(owner: str, to: Any) -> tuple[str, str]:
    """(E.164 number, contact name or "") for a number or one of the person's contacts.
    A number written without its country code is read in the person's own phone's
    country, when they linked one."""
    raw = " ".join(str(to or "").split())[:80]
    if not raw:
        raise PhoneError("recipient_missing", "Say who to text: a number or a contact", 400)
    if _number_like(raw):
        mine = store.linked(owner)
        try:
            return numbers.allowed(raw, numbers.region(mine["number"]) if mine else None), ""
        except numbers.NumberRefused as error:
            raise _refused(error) from None
    contact = store.contact_named(owner, raw)
    if contact is None:
        raise PhoneError("no_such_contact", "You have no contact by that name", 404)
    try:
        # Checked again: the rules may have changed since the contact was saved.
        return numbers.allowed(contact["number"]), str(contact["name"])
    except numbers.NumberRefused as error:
        raise _refused(error) from None


def _may_reach(owner: str, e164: str, cfg: Config) -> None:
    if e164 == cfg.number:
        raise PhoneError("own_number", "That is MIZAN's own number", 400)
    if store.opted_out(e164):
        raise PhoneError(
            "opted_out",
            "This phone replied STOP to MIZAN's number: it is not texted or called",
            409,
        )
    within_daily(owner, cfg)


def _fits(owner: str, usd: float, what: str, *, admin: bool) -> None:
    from api import iqtisad

    refusal = iqtisad.fee_fits(owner, usd, what, admin=admin)
    if refusal is not None:
        raise PhoneError(
            "budget_exhausted",
            f"Your spending limit leaves no room for this (${usd:.4f}); {refusal}",
            402,
        )


def prepare_text(owner: str, to: Any, text: Any, *, admin: bool) -> dict[str, Any]:
    """Everything about a text before anyone is asked: who, what exactly, how much.
    Raises ``PhoneError`` for any reason it would not be sent."""
    cfg = config()
    _ready_for_texts(cfg)
    body = compose(owner, text)
    e164, name = recipient(owner, to)
    _may_reach(owner, e164, cfg)
    parts, encoding = numbers.segments(body)
    cost = round(parts * float(cfg.sms_usd or 0), 6)
    _fits(owner, cost, "phone:text", admin=admin)
    return {
        "number": e164,
        "display": numbers.display(e164),
        "name": name,
        "body": body,
        "segments": parts,
        "encoding": encoding,
        "cost_usd": cost,
    }


def text_card(prepared: dict[str, Any]) -> str:
    """What the approval card says: the number, the whole text, the price."""
    who = prepared["display"] + (f" ({prepared['name']})" if prepared["name"] else "")
    parts = prepared["segments"]
    return (
        f"Text {who} from MIZAN's number: “{prepared['body']}” — "
        f"{parts} {'part' if parts == 1 else 'parts'}, ${prepared['cost_usd']:.4f}. "
        "A text is always asked first, in every mode."
    )


def text_preview(prepared: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "phone_text",
        "to": prepared["display"],
        "name": prepared["name"],
        "text": prepared["body"],
        "segments": prepared["segments"],
        "encoding": prepared["encoding"],
        "cost_usd": prepared["cost_usd"],
    }


async def send_text(owner: str, *, chat_id: str, to: Any, text: Any, admin: bool) -> dict:
    """Send one text the person allowed. Every check runs again here: a held text
    may be allowed hours later."""
    prepared = prepare_text(owner, to, text, admin=admin)
    e164, body, cost = prepared["number"], prepared["body"], prepared["cost_usd"]
    fee = charge(owner, cost, "phone:text", admin=admin)
    row = store.text_add(
        owner,
        chat_id=chat_id,
        kind="out",
        e164=e164,
        body=body,
        segments=prepared["segments"],
        cost_usd=cost,
        fee=fee,
        name=prepared["name"],
    )
    try:
        sent = await client(config()).send_sms(e164, body)
    except twilio.TwilioError as error:
        if error.sent is False:
            refund(owner, fee)
            store.text_update(owner, row, status="failed", cost_usd=0.0)
        else:
            store.text_update(owner, row, status="unknown")
        _receipt(owner, "text", e164, body, cost if error.sent is None else 0.0, outcome=error.code)
        raise _twilio_refused(error, e164) from None
    store.text_update(owner, row, sid=sent["sid"], status=sent["status"] or "sent")
    _receipt(owner, "text", e164, body, cost, segments=prepared["segments"])
    return {
        "sent": True,
        "to": prepared["display"],
        "name": prepared["name"],
        "segments": prepared["segments"],
        "cost_usd": cost,
        "status": sent["status"] or "sent",
    }


def unlink(owner: str) -> bool:
    from gateway.store import store as bab

    mine = store.linked(owner)
    removed = store.unlink(owner)
    bab().unlink(CHANNEL, owner)
    if mine:
        _receipt(owner, "unlinked", mine["number"], "", 0.0)
    return bool(removed)
