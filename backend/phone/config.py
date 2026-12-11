"""The administrator's Twilio settings, read when they are used (live settings)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

DEFAULT_CALL_MAX_MINUTES = 5
DEFAULT_DAILY_LIMIT = 20


def _price(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value >= 0 else None


def _whole(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.getenv(name, "").strip() or default)
    except ValueError:
        value = default
    return max(low, min(high, value))


def _e164(raw: str) -> str:
    from phone.numbers import NumberRefused, normalise

    if not raw.strip():
        return ""
    try:
        return str(normalise(raw))
    except NumberRefused:
        return ""


@dataclass(frozen=True)
class Config:
    enabled: bool
    account_sid: str
    auth_token: str = field(repr=False)
    number: str
    messaging_service_sid: str
    sms_usd: float | None
    call_minute_usd: float | None
    call_max_minutes: int
    daily_limit: int
    public_url: str

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            enabled=os.getenv("MIZAN_PHONE", "off").strip().lower() == "on",
            account_sid=os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
            auth_token=os.getenv("TWILIO_AUTH_TOKEN", "").strip(),
            number=_e164(os.getenv("MIZAN_PHONE_NUMBER", "")),
            messaging_service_sid=os.getenv("MIZAN_PHONE_MESSAGING_SERVICE_SID", "").strip(),
            sms_usd=_price("MIZAN_PHONE_SMS_USD"),
            call_minute_usd=_price("MIZAN_PHONE_CALL_MINUTE_USD"),
            call_max_minutes=_whole(
                "MIZAN_PHONE_CALL_MAX_MINUTES", DEFAULT_CALL_MAX_MINUTES, 1, 30
            ),
            daily_limit=_whole("MIZAN_PHONE_DAILY_LIMIT", DEFAULT_DAILY_LIMIT, 0, 500),
            public_url=os.getenv("MIZAN_PUBLIC_URL", "").strip().rstrip("/"),
        )

    def _account(self) -> bool:
        return bool(self.enabled and self.account_sid and self.auth_token)

    def texts(self) -> bool:
        """Texts can be sent: an account, a sender and a price to charge."""
        return bool(
            self._account()
            and (self.number or self.messaging_service_sid)
            and self.sms_usd is not None
        )

    def calls(self) -> bool:
        """Calls can be placed: a number to call from, a per-minute price, and
        MIZAN's public address for Twilio to fetch the call's words from."""
        return bool(
            self._account()
            and self.number
            and self.call_minute_usd is not None
            and self.public_url.startswith("https://")
        )

    def settles(self) -> bool:
        """Calls already placed can be settled: the account to ask Twilio how they
        went and the price to bill them at, even when no new call can be placed
        (no number to call from, no public address)."""
        return bool(self._account() and self.call_minute_usd is not None)

    def missing(self) -> list[str]:
        """Which settings an administrator still has to fill (names only)."""
        if not self.enabled:
            return ["MIZAN_PHONE"]
        names = [
            name
            for name, present in (
                ("TWILIO_ACCOUNT_SID", self.account_sid),
                ("TWILIO_AUTH_TOKEN", self.auth_token),
                ("MIZAN_PHONE_NUMBER", self.number or self.messaging_service_sid),
                ("MIZAN_PHONE_SMS_USD", self.sms_usd is not None),
                ("MIZAN_PHONE_CALL_MINUTE_USD", self.call_minute_usd is not None),
                ("MIZAN_PUBLIC_URL", self.public_url.startswith("https://")),
            )
            if not present
        ]
        return names

    def public(self) -> dict[str, Any]:
        """What a signed-in person may see: never the account or its token."""
        return {
            "enabled": self.enabled,
            "texts": self.texts(),
            "calls": self.calls(),
            "number": self.number,
            "sms_usd": self.sms_usd,
            "call_minute_usd": self.call_minute_usd,
            "call_max_minutes": self.call_max_minutes,
            "daily_limit": self.daily_limit,
        }
