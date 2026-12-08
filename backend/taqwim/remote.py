"""The calendar's outbound calls: an ICS feed, and one CalDAV calendar collection.

Both go only through ``net_guard``: https to a public address, checked by a request
hook as each request is made and again by the pinned transport as it connects, so
a name cannot answer the check with a public address and the connection with a
private one (DNS rebinding). Nothing is read from the environment (no proxy, no
``.netrc``). Every call is bounded to :data:`SECONDS` and :data:`MAX_BYTES`.

An ICS redirect is followed (at most :data:`MAX_REDIRECTS`), each new address
checked like the first; a CalDAV redirect is refused, since the request carries
the person's password. MIZAN's own small client replaces the ``caldav`` package,
which builds an HTTP session that resolves names itself (D-0047).

Errors are :class:`FetchError` with a message safe to show: it never holds the
address (a private feed's address is its secret), the password or the answer.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote, urlsplit
from xml.parsers import expat
from zoneinfo import ZoneInfo

import httpx2

from connectors import net_guard

from . import ics, reader

MAX_BYTES = 5 * 1024 * 1024
SECONDS = 15.0
MAX_REDIRECTS = 3
USER_AGENT = "MIZAN-calendar/1"
_REDIRECTS = {301, 302, 303, 307, 308}
_CALENDAR_DATA = "urn:ietf:params:xml:ns:caldav calendar-data"
_UNREADABLE = "The calendar server's answer could not be read"


class FetchError(Exception):
    """A call that did not give a calendar; ``message`` is safe to show the person."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Fetched:
    status: str  # ok | not_modified
    body: bytes = b""
    etag: str = ""
    last_modified: str = ""


def https_url(url: str) -> str:
    """The address as MIZAN fetches it (``webcal://`` is https), or FetchError."""
    text = str(url or "").strip()
    if text.lower().startswith("webcal://"):
        text = "https://" + text[len("webcal://") :]
    parts = urlsplit(text)
    if parts.scheme.lower() != "https" or not parts.hostname:
        raise FetchError("A calendar address must start with https:// (or webcal://)")
    if parts.username or parts.password:
        raise FetchError("Put the username and password in their own fields, not the address")
    if len(text) > 2000:
        raise FetchError("This calendar address is too long")
    try:
        httpx2.URL(text)  # what the client would refuse later, refused here and plainly
    except httpx2.InvalidURL:
        raise FetchError("This calendar address is not a valid web address") from None
    return text


def host_of(url: str) -> str:
    """All of an address that is ever shown: its host (the rest may be a secret)."""
    try:
        return (urlsplit(https_url(url)).hostname or "").lower()
    except FetchError:
        return ""


def _transport() -> Any:
    return net_guard.pinned_transport()


async def _check(request: httpx2.Request) -> None:
    """Every request, redirects included: https, to a public address."""
    if request.url.scheme != "https":
        raise net_guard.BlockedDestination("https only")
    await net_guard.check_url(str(request.url), require_https=True)


def _client(login: httpx2.BasicAuth | None = None) -> httpx2.AsyncClient:
    client = httpx2.AsyncClient(
        transport=_transport(),
        follow_redirects=False,
        timeout=httpx2.Timeout(SECONDS),
        headers={"User-Agent": USER_AGENT},
        event_hooks={"request": [_check]},
    )
    if login is not None:
        client.auth = login
    return client


async def _body(response: httpx2.Response) -> bytes:
    """The answer's bytes, refused once they pass MAX_BYTES (never buffered past it)."""
    declared = response.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BYTES:
        raise FetchError("The calendar is larger than 5 MB")
    chunks: list[bytes] = []
    received = 0
    async for chunk in response.aiter_bytes():
        received += len(chunk)
        if received > MAX_BYTES:
            raise FetchError("The calendar is larger than 5 MB")
        chunks.append(chunk)
    return b"".join(chunks)


async def _guarded(call: Any) -> Any:
    """Run one bounded exchange; every failure becomes a FetchError safe to show."""
    try:
        async with asyncio.timeout(SECONDS):
            return await call()
    except FetchError:
        raise
    except net_guard.BlockedDestination:
        raise FetchError(
            "That address is not on the public internet, so MIZAN will not fetch it"
        ) from None
    except (TimeoutError, httpx2.TimeoutException):
        raise FetchError(f"The calendar took longer than {SECONDS:g} s to answer") from None
    except httpx2.InvalidURL:  # not an HTTPError: a redirect's Location the client cannot parse
        raise FetchError("This calendar address is not a valid web address") from None
    except httpx2.HTTPError:
        raise FetchError("MIZAN could not reach the calendar address") from None


async def fetch_ics(url: str, *, etag: str = "", last_modified: str = "") -> Fetched:
    """GET an ICS feed, conditionally when its validators are known."""
    address = https_url(url)
    headers = {"Accept": "text/calendar, text/plain;q=0.5"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    async def call() -> Fetched:
        nonlocal address
        async with _client() as client:
            for _ in range(MAX_REDIRECTS + 1):
                async with client.stream("GET", address, headers=headers) as response:
                    if response.status_code in _REDIRECTS and response.headers.get("location"):
                        address = https_url(str(response.url.join(response.headers["location"])))
                        continue
                    if response.status_code == 304:
                        return Fetched("not_modified")
                    if response.status_code != 200:
                        raise FetchError(f"The calendar address answered {response.status_code}")
                    return Fetched(
                        "ok",
                        await _body(response),
                        response.headers.get("etag", "")[:200],
                        response.headers.get("last-modified", "")[:100],
                    )
        raise FetchError("The calendar address redirected too many times")

    result: Fetched = await _guarded(call)
    return result


_REPORT = """<?xml version="1.0" encoding="utf-8"?>
<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
<d:prop><d:getetag/><c:calendar-data/></d:prop>
<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">
<c:time-range start="{start}" end="{end}"/>
</c:comp-filter></c:comp-filter></c:filter>
</c:calendar-query>"""


class CalDav:
    """One CalDAV calendar collection the person pasted (no discovery in v1)."""

    def __init__(self, url: str, username: str, password: str) -> None:
        self.url = url.rstrip("/") + "/"
        self._auth = httpx2.BasicAuth(username, password)

    async def _exchange(
        self, method: str, url: str, headers: dict, content: bytes
    ) -> tuple[int, bytes]:
        address = https_url(url)

        async def call() -> tuple[int, bytes]:
            async with (
                _client(self._auth) as client,
                client.stream(method, address, headers=headers, content=content) as response,
            ):
                if response.status_code in _REDIRECTS:
                    raise FetchError("The calendar address has moved; add the address it moved to")
                if response.status_code in (401, 403):
                    raise FetchError("The calendar server refused the username or password")
                return response.status_code, await _body(response)

        result: tuple[int, bytes] = await _guarded(call)
        return result

    async def events(
        self, start: date, end: date, zone: ZoneInfo, *, owner: str = ""
    ) -> tuple[list[ics.Occurrence], int]:
        """The events of [start, end): a calendar-query REPORT with a time range."""
        body = _REPORT.format(start=f"{start:%Y%m%d}T000000Z", end=f"{end:%Y%m%d}T000000Z")
        status, data = await self._exchange(
            "REPORT",
            self.url,
            {"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
            body.encode(),
        )
        if status not in (200, 207):
            raise FetchError(f"The calendar server answered {status}")
        texts = await asyncio.to_thread(_calendar_data, data)  # up to 5 MB, off the loop
        # Read apart from the server (taqwim.reader); one that is not a calendar is counted.
        return await reader.read_many(
            [text.encode() for text in texts], start, end, zone, owner=owner
        )

    async def add(self, uid: str, body: bytes) -> None:
        """Create one event; never replaces one (``If-None-Match: *``)."""
        status, _ = await self._exchange(
            "PUT",
            self.url + quote(uid, safe="@-_.") + ".ics",
            {"If-None-Match": "*", "Content-Type": "text/calendar; charset=utf-8"},
            body,
        )
        if status == 412:
            raise FetchError("An event with this name is already in that calendar")
        if status not in (200, 201, 204):
            raise FetchError(f"The calendar server answered {status}")


def _calendar_data(data: bytes) -> list[str]:
    """Each ``calendar-data`` of a multistatus answer. The parser itself refuses a
    document type declaration, in whatever encoding the answer is written, so no
    entity is ever declared, let alone expanded: what is read is never more than the
    answer's own bytes."""
    found: list[str] = []
    text: list[str] | None = None

    def refuse(*_args: Any) -> None:
        raise FetchError(_UNREADABLE)

    def opened(name: str, _attributes: Any) -> None:
        nonlocal text
        if name == _CALENDAR_DATA:
            text = []

    def closed(name: str) -> None:
        nonlocal text
        if name == _CALENDAR_DATA and text is not None:
            if "".join(text).strip():
                found.append("".join(text))
            text = None

    def characters(value: str) -> None:
        if text is not None:
            text.append(value)

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.StartElementHandler = opened
    parser.EndElementHandler = closed
    parser.CharacterDataHandler = characters
    parser.buffer_text = True
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, ValueError, LookupError):  # an encoding expat cannot read
        raise FetchError(_UNREADABLE) from None
    return found
