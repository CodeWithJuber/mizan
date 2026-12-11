"""Twilio's REST API (2010-04-01) and its webhook signature, over httpx (D-0202).

Three resources are used: ``Messages.json`` to send a text, ``Calls.json`` to
place a call and ``Calls/{sid}.json`` to ask how a call went when its report never
came. The account SID is checked before it goes into a URL, and no answer longer
than ``MAX_ANSWER`` bytes is read. Twilio signs every webhook with ``X-Twilio-Signature``: base64 of
HMAC-SHA1, keyed with the account's auth token, over the full URL Twilio called
followed by each POST field's name and value, sorted by name
(https://www.twilio.com/docs/usage/security). Nothing here logs the token, a
number or a message."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from phone.config import Config

logger = logging.getLogger("mizan.phone")

API = "https://api.twilio.com/2010-04-01"
TIMEOUT = httpx.Timeout(15.0, connect=10.0)
# Two letters, then 32 hexadecimal digits, which Twilio's own pages write in either
# case: refusing upper case would stop every text and leave calls charged at their most.
ACCOUNT_SID = re.compile(r"AC[0-9a-fA-F]{32}")
CALL_SID = re.compile(r"CA[0-9a-fA-F]{32}")
MAX_ANSWER = 64 * 1024  # Twilio's answers are a few KB; a longer one is not read

# Twilio error codes MIZAN says in plain words (https://www.twilio.com/docs/api/errors).
_CODES = {
    21610: "opted_out",
    21211: "invalid_number",
    21614: "invalid_number",
    21408: "region_not_enabled",
    21215: "region_not_enabled",
    13227: "region_not_enabled",
    20003: "auth_failed",
    20404: "not_found",
    21606: "sender_not_capable",
    21612: "sender_not_capable",
    30034: "sender_not_registered",
}
_MESSAGES = {
    "opted_out": "This number has replied STOP to texts from MIZAN's number",
    "invalid_number": "Twilio does not accept this number",
    "region_not_enabled": "Twilio is not allowed to reach this country from this account",
    "auth_failed": "Twilio refused MIZAN's account settings (check the SID and auth token)",
    "bad_account": (
        "MIZAN's Twilio account SID is not one (AC and 32 hexadecimal characters): "
        "check System settings → Phone"
    ),
    "not_found": "Twilio does not know this account or resource",
    "sender_not_capable": "MIZAN's number cannot send to this number",
    "sender_not_registered": "MIZAN's number is not registered for texts to this country",
    "twilio_error": "Twilio refused the request",
    "unreachable": "Twilio did not answer in time; MIZAN cannot tell whether it was sent",
}


class TwilioError(RuntimeError):
    """A typed refusal. ``sent`` is False when Twilio surely did not act,
    None when MIZAN cannot tell (never retried: it may have been sent)."""

    def __init__(self, code: str, *, status: int = 0, twilio_code: int | None = None):
        super().__init__(_MESSAGES.get(code, _MESSAGES["twilio_error"]))
        self.code = code
        self.status = status
        self.twilio_code = twilio_code
        self.sent: bool | None = None if code == "unreachable" else False


# ── the webhook signature ────────────────────────────────────────────────


def _pairs(params: Mapping[str, Any]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for name, value in params.items():
        values = value if isinstance(value, list | tuple) else [value]
        pairs.extend((str(name), str(item)) for item in values)
    # Unix-style case-sensitive order by name; a repeated name keeps its values' order.
    return sorted(pairs, key=lambda pair: pair[0])


def signature(token: str, url: str, params: Mapping[str, Any]) -> str:
    data = url + "".join(name + value for name, value in _pairs(params))
    digest = hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def variants(url: str) -> list[str]:
    """The URL as Twilio may have signed it: without user name and password,
    with and without the scheme's default port (voice drops it, SMS keeps it)."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    default = {"https": 443, "http": 80}.get(parts.scheme)
    port = parts.port
    found = []
    for chosen in (port, None, default):
        netloc = host if chosen is None else f"{host}:{chosen}"
        found.append(urlunsplit((parts.scheme, netloc, parts.path, parts.query, "")))
    return list(dict.fromkeys(found))


def valid(token: str, urls: Iterable[str], params: Mapping[str, Any], given: str | None) -> bool:
    """Whether ``given`` is Twilio's signature of one of ``urls`` with these fields.
    No token, or no signature, is never valid; compared in constant time."""
    if not token or not given:
        return False
    supplied = given.strip().encode()
    matched = False
    for url in urls:
        for candidate in variants(url):
            # Every candidate is compared, so the time does not say which one matched.
            matched |= hmac.compare_digest(signature(token, candidate, params).encode(), supplied)
    return matched


# ── the REST client ──────────────────────────────────────────────────────


class Client:
    def __init__(self, config: Config, *, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self._transport = transport

    def _account(self) -> str:
        """The account SID, only in the shape Twilio gives one (it goes into the URL)."""
        sid = str(self.config.account_sid or "")
        if not ACCOUNT_SID.fullmatch(sid):
            raise TwilioError("bad_account")  # nothing was sent
        return sid

    async def _post(self, resource: str, form: dict[str, str]) -> dict[str, Any]:
        return await self._request("POST", resource, form)

    async def _request(
        self, method: str, resource: str, form: dict[str, str] | None = None
    ) -> dict[str, Any]:
        url = f"{API}/Accounts/{self._account()}/{resource}"
        try:
            async with (
                httpx.AsyncClient(
                    transport=self._transport, timeout=TIMEOUT, follow_redirects=False
                ) as client,
                client.stream(
                    method, url, data=form, auth=(self.config.account_sid, self.config.auth_token)
                ) as response,
            ):
                raw = await _bounded(response)
        except httpx.HTTPError as exc:
            # The request may have reached Twilio: say so, never send it again.
            logger.warning("[PHONE] Twilio %s not answered (%s)", resource, type(exc).__name__)
            raise TwilioError("unreachable") from None
        try:
            body = json.loads(raw) if raw is not None else {}
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        if response.status_code >= 300:
            code_number = body.get("code") if isinstance(body.get("code"), int) else None
            code = _CODES.get(code_number or 0, "twilio_error")
            logger.warning(
                "[PHONE] Twilio %s refused: HTTP %s, code %s",
                resource,
                response.status_code,
                code_number,
            )
            raise TwilioError(code, status=response.status_code, twilio_code=code_number)
        return body

    async def send_sms(self, to: str, body: str, *, status_callback: str = "") -> dict[str, Any]:
        form = {"To": to, "Body": body}
        if self.config.messaging_service_sid:
            form["MessagingServiceSid"] = self.config.messaging_service_sid
        else:
            form["From"] = self.config.number
        if status_callback:
            form["StatusCallback"] = status_callback
        answer = await self._post("Messages.json", form)
        try:
            parts = int(answer.get("num_segments") or 1)
        except (TypeError, ValueError):
            parts = 1
        return {
            "sid": str(answer.get("sid") or ""),
            "status": str(answer.get("status") or ""),
            "segments": parts,
        }

    async def place_call(
        self, to: str, *, url: str, status_callback: str, time_limit: int, timeout: int = 30
    ) -> dict[str, Any]:
        form = {
            "To": to,
            "From": self.config.number,
            "Url": url,
            "Method": "POST",
            "StatusCallback": status_callback,
            "StatusCallbackEvent": "completed",
            "StatusCallbackMethod": "POST",
            # Twilio ends the call itself at the length MIZAN admitted the money for.
            "TimeLimit": str(int(time_limit)),
            "Timeout": str(int(timeout)),
        }
        answer = await self._post("Calls.json", form)
        return {"sid": str(answer.get("sid") or ""), "status": str(answer.get("status") or "")}

    async def call_status(self, sid: str) -> dict[str, Any]:
        """How a call went: its status and length in seconds (Twilio's ``duration``)."""
        if not CALL_SID.fullmatch(sid or ""):
            raise TwilioError("not_found")
        answer = await self._request("GET", f"Calls/{sid}.json")
        try:
            duration = max(0, int(answer.get("duration") or 0))
        except (TypeError, ValueError):
            duration = 0
        return {"status": str(answer.get("status") or "").strip().lower(), "duration_s": duration}


async def _bounded(response: httpx.Response) -> bytes | None:
    """The answer's bytes, or None once it passes ``MAX_ANSWER`` (not read further)."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > MAX_ANSWER:
            return None
        chunks.append(chunk)
    return b"".join(chunks)
