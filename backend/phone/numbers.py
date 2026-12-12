"""Phone numbers: one E.164 form, the numbers MIZAN never dials or texts, the
callee's local hours, masking for the screen, and SMS segment counting.

All number knowledge comes from ``phonenumbers`` (Google's libphonenumber
metadata), already used by Bab's WhatsApp channel."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import phonenumbers
from phonenumbers import PhoneNumberType, timezone

CALL_HOURS = (8, 21)  # from 08:00 up to (not including) 21:00, the callee's time

_REFUSED_TYPES = {
    PhoneNumberType.PREMIUM_RATE: "premium_rate",
    PhoneNumberType.SHARED_COST: "shared_cost",
}
_MESSAGES = {
    "invalid_number": "This is not a phone number MIZAN can use (write it with its country "
    "code, e.g. +44 …)",
    "premium_rate": "MIZAN never calls or texts premium-rate numbers",
    "shared_cost": "MIZAN never calls or texts shared-cost numbers",
    "emergency": "MIZAN never calls or texts emergency numbers: call them yourself",
}


class NumberRefused(ValueError):
    def __init__(self, code: str):
        super().__init__(_MESSAGES.get(code, _MESSAGES["invalid_number"]))
        self.code = code


def _parse(raw: str, region: str | None) -> phonenumbers.PhoneNumber:
    text = str(raw or "").strip()
    if not text or len(text) > 40:
        raise NumberRefused("invalid_number")
    try:
        parsed = phonenumbers.parse(text, (region or "").upper() or None)
    except phonenumbers.NumberParseException:
        raise NumberRefused("invalid_number") from None
    if not phonenumbers.is_valid_number(parsed):
        raise NumberRefused("invalid_number")
    return parsed


def normalise(raw: str, region: str | None = None) -> str:
    """The number in E.164 (``+923001234567``), or ``NumberRefused``. A number
    without its country code needs the region it was written in."""
    return phonenumbers.format_number(_parse(raw, region), phonenumbers.PhoneNumberFormat.E164)


def _emergency(raw: str, region: str | None) -> bool:
    text = re.sub(r"[\s().-]", "", str(raw or ""))
    if not text:
        return False
    if text.startswith("+"):
        try:
            parsed = phonenumbers.parse(text, None)
        except phonenumbers.NumberParseException:
            return False
        where = phonenumbers.region_code_for_number(parsed) or ""
        national = str(parsed.national_number)
        return bool(where) and phonenumbers.connects_to_emergency_number(national, where)
    if region:
        return phonenumbers.connects_to_emergency_number(text, str(region).upper())
    # Where it was written is unknown: a short number that reaches emergency services
    # in any country is refused as one (it is no valid full number anyway).
    return (
        len(text) <= 6
        and text.isdigit()
        and any(
            phonenumbers.connects_to_emergency_number(text, where)
            for where in phonenumbers.SUPPORTED_SHORT_REGIONS
        )
    )


def allowed(raw: str, region: str | None = None) -> str:
    """The E.164 number when MIZAN may call or text it; ``NumberRefused`` for an
    emergency, premium-rate or shared-cost number, or one that is not valid."""
    if _emergency(raw, region):
        raise NumberRefused("emergency")
    parsed = _parse(raw, region)
    kind = _REFUSED_TYPES.get(phonenumbers.number_type(parsed))
    if kind:
        raise NumberRefused(kind)
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def region(e164: str) -> str:
    try:
        return phonenumbers.region_code_for_number(phonenumbers.parse(e164, None)) or ""
    except phonenumbers.NumberParseException:
        return ""


def zones(e164: str) -> list[str]:
    """The time zones a number may ring in (one for most; several for a US mobile)."""
    try:
        found = timezone.time_zones_for_number(phonenumbers.parse(e164, None))
    except phonenumbers.NumberParseException:
        return []
    return [zone for zone in found if zone and zone != "Etc/Unknown"]


def callable_now(e164: str, now: datetime) -> bool:
    """Whether it is between 08:00 and 21:00 for the callee, in every zone the
    number may be in. A number whose zone is unknown is never called."""
    found = zones(e164)
    if not found:
        return False
    for name in found:
        try:
            local = now.astimezone(ZoneInfo(name))
        except (ZoneInfoNotFoundError, ValueError):
            return False
        if not CALL_HOURS[0] <= local.hour < CALL_HOURS[1]:
            return False
    return True


def display(e164: str) -> str:
    try:
        return phonenumbers.format_number(
            phonenumbers.parse(e164, None), phonenumbers.PhoneNumberFormat.INTERNATIONAL
        )
    except phonenumbers.NumberParseException:
        return ""


def mask(e164: str) -> str:
    """``+92 ••• ••• 567``: enough for a person to recognise their own number,
    never the number itself (for lists and receipts)."""
    try:
        parsed = phonenumbers.parse(e164, None)
    except phonenumbers.NumberParseException:
        return "•••"
    return f"+{parsed.country_code} ••• ••• {str(parsed.national_number)[-3:]}"


def found_in(text: str, region: str | None) -> set[str]:
    """Every valid number written in these words, in E.164."""
    found: set[str] = set()
    if not text:
        return found
    for match in phonenumbers.PhoneNumberMatcher(text, (region or "ZZ").upper()):
        found.add(phonenumbers.format_number(match.number, phonenumbers.PhoneNumberFormat.E164))
    return found


# ── SMS segments (GSM 03.38 and UCS-2, as carriers bill them) ────────────

_GSM_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
_GSM_EXTENDED = set("^{}\\[~]|€\f")


def segments(text: str) -> tuple[int, str]:
    """(how many SMS segments the text takes, the encoding): GSM-7 holds 160
    septets in one segment and 153 in each of several; anything outside it
    makes the whole text UCS-2, 70 UTF-16 units in one and 67 in each of several."""
    septets = 0
    for char in text:
        if char in _GSM_BASIC:
            septets += 1
        elif char in _GSM_EXTENDED:
            septets += 2
        else:
            units = len(text.encode("utf-16-le")) // 2
            return (1 if units <= 70 else -(-units // 67)), "UCS-2"
    return (1 if septets <= 160 else -(-septets // 153)), "GSM-7"
