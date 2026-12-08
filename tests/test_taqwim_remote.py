"""Taqwim's outbound calls: an ICS feed and one CalDAV calendar, only through net_guard.

Every request is https to a public address checked when it is made and pinned when
it connects (no DNS rebinding), and a redirect is checked again or refused.
"""

from __future__ import annotations

import asyncio
import base64
import secrets
import socket
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx2
import pytest

from connectors import net_guard
from taqwim import ics, remote

PUBLIC = "93.184.216.34"
KARACHI = ZoneInfo("Asia/Karachi")
FEED = (
    b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//t//EN\r\nBEGIN:VEVENT\r\nUID:a@x\r\n"
    b"DTSTAMP:20261201T000000Z\r\nDTSTART:20261210T090000Z\r\nDURATION:PT1H\r\n"
    b"SUMMARY:Dentist\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


@pytest.fixture
async def dns(monkeypatch):
    """Names resolve as the test says: private.example is inside a network."""
    monkeypatch.delenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS", raising=False)
    answers: dict[str, list[str]] = {"private.example": ["10.0.0.7"]}
    asked: list[str] = []

    async def getaddrinfo(host, port, **kwargs):
        asked.append(host)
        found = answers.get(host) or [PUBLIC]
        address = found.pop(0) if len(found) > 1 else found[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", getaddrinfo)
    return answers, asked


def served(monkeypatch, handler):
    """Requests answered by ``handler`` instead of the network (the checks still run)."""
    seen: list[httpx2.Request] = []

    async def wrapped(request):
        seen.append(request)
        result = handler(request)
        return await result if asyncio.iscoroutine(result) else result

    monkeypatch.setattr(remote, "_transport", lambda: httpx2.MockTransport(wrapped))
    return seen


# ── ICS ─────────────────────────────────────────────────────────────────


async def test_a_feed_is_fetched_and_its_validators_kept(monkeypatch, dns):
    seen = served(
        monkeypatch,
        lambda request: httpx2.Response(
            200,
            content=FEED,
            headers={"ETag": '"v1"', "Last-Modified": "Tue, 08 Dec 2026 10:00:00 GMT"},
        ),
    )
    got = await remote.fetch_ics("webcal://cal.example/feed.ics")
    assert (got.status, got.body, got.etag) == ("ok", FEED, '"v1"')
    assert str(seen[0].url) == "https://cal.example/feed.ics"  # webcal is read over https
    assert "if-none-match" not in seen[0].headers


async def test_an_unchanged_feed_answers_304_and_nothing_is_read(monkeypatch, dns):
    def handler(request):
        assert request.headers["if-none-match"] == '"v1"'
        assert request.headers["if-modified-since"] == "Tue, 08 Dec 2026 10:00:00 GMT"
        return httpx2.Response(304)

    served(monkeypatch, handler)
    got = await remote.fetch_ics(
        "https://cal.example/feed.ics", etag='"v1"', last_modified="Tue, 08 Dec 2026 10:00:00 GMT"
    )
    assert (got.status, got.body) == ("not_modified", b"")


@pytest.mark.parametrize(
    "url",
    [
        "http://cal.example/feed.ics",
        "ftp://cal.example/feed.ics",
        "https://user:"
        + secrets.token_urlsafe(6)
        + "@cal.example/feed.ics",  # a login in the address
        "https://127.0.0.1/feed.ics",
        "https://[::1]/feed.ics",
        "https://169.254.169.254/latest/meta-data",
        "https://10.1.2.3/feed.ics",
        "https://private.example/feed.ics",
        "file:///etc/passwd",
        "not a link",
    ],
    # The same id in every xdist worker: the login is made at run time.
    ids=lambda url: "login-in-address" if "@" in url else url,
)
async def test_only_https_to_a_public_address_is_fetched(monkeypatch, dns, url):
    seen = served(monkeypatch, lambda request: httpx2.Response(200, content=FEED))
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics(url)
    assert seen == []  # nothing was sent anywhere
    assert "pw" not in refused.value.message and "169.254" not in refused.value.message


async def test_a_redirect_is_checked_again_and_private_or_plain_http_is_refused(monkeypatch, dns):
    targets = iter(["https://private.example/feed.ics", "http://cal.example/plain.ics"])
    seen = served(
        monkeypatch,
        lambda request: httpx2.Response(302, headers={"Location": next(targets)}),
    )
    with pytest.raises(remote.FetchError):
        await remote.fetch_ics("https://cal.example/a.ics")
    with pytest.raises(remote.FetchError):
        await remote.fetch_ics("https://cal.example/b.ics")
    assert [request.url.host for request in seen] == ["cal.example", "cal.example"]


async def test_a_public_redirect_is_followed_a_few_times_only(monkeypatch, dns):
    def handler(request):
        if request.url.path == "/final.ics":
            return httpx2.Response(200, content=FEED)
        return httpx2.Response(301, headers={"Location": "/final.ics"})

    served(monkeypatch, handler)
    assert (await remote.fetch_ics("https://cal.example/old.ics")).body == FEED
    served(monkeypatch, lambda request: httpx2.Response(302, headers={"Location": "/again"}))
    with pytest.raises(remote.FetchError) as looped:
        await remote.fetch_ics("https://cal.example/again")
    assert "redirect" in looped.value.message


async def test_the_real_transport_refuses_a_name_that_rebinds_to_a_private_address(dns):
    answers, asked = dns
    # The check sees a public address; the connection would then be made to a private one.
    answers["rebind.example"] = [PUBLIC, "10.0.0.7"]
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics("https://rebind.example/feed.ics")
    assert asked.count("rebind.example") == 2  # checked, then checked again at connect
    assert "public" in refused.value.message


async def test_a_feed_over_five_megabytes_is_refused(monkeypatch, dns):
    big = b"x" * (remote.MAX_BYTES + 1)
    served(monkeypatch, lambda request: httpx2.Response(200, content=big))
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics("https://cal.example/huge.ics")
    assert "5 MB" in refused.value.message


async def test_a_slow_feed_is_given_up_on(monkeypatch, dns):
    monkeypatch.setattr(remote, "SECONDS", 0.2)

    async def slow(request):
        await asyncio.sleep(5)
        return httpx2.Response(200, content=FEED)

    served(monkeypatch, slow)
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics("https://cal.example/slow.ics")
    assert "took longer" in refused.value.message


async def test_an_error_answer_names_its_status_only(monkeypatch, dns):
    served(monkeypatch, lambda request: httpx2.Response(404, content=b"secret page text"))
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics("https://cal.example/private-abc/feed.ics")
    assert "404" in refused.value.message
    assert "private-abc" not in refused.value.message and "secret" not in refused.value.message


def test_only_the_host_of_an_address_is_ever_shown():
    assert remote.host_of("https://calendar.example.com/ical/private-token/basic.ics") == (
        "calendar.example.com"
    )


# ── CalDAV ──────────────────────────────────────────────────────────────


def multistatus(*bodies: bytes) -> bytes:
    parts = "".join(
        "<d:response><d:href>/cal/e{0}.ics</d:href><d:propstat><d:prop>"
        '<d:getetag>"{0}"</d:getetag><c:calendar-data>{1}</c:calendar-data>'
        "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>".format(
            index, body.decode().replace("&", "&amp;").replace("<", "&lt;")
        )
        for index, body in enumerate(bodies)
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?><d:multistatus xmlns:d="DAV:" '
        f'xmlns:c="urn:ietf:params:xml:ns:caldav">{parts}</d:multistatus>'
    ).encode()


def credentials() -> tuple[str, str]:
    return "alice", secrets.token_urlsafe(12)


async def test_caldav_reads_the_window_with_a_time_range_report(monkeypatch, dns):
    user, password = credentials()
    other = (
        FEED.replace(b"a@x", b"b@x")
        .replace(b"Dentist", b"Lecture")
        .replace(b"20261210T090000Z", b"20261212T090000Z")
    )

    def handler(request):
        assert request.method == "REPORT"
        assert request.headers["depth"] == "1"
        expected = base64.b64encode(f"{user}:{password}".encode()).decode()
        assert request.headers["authorization"] == f"Basic {expected}"
        body = request.content.decode()
        assert '<c:time-range start="20261201T000000Z" end="20270207T000000Z"/>' in body
        return httpx2.Response(207, content=multistatus(FEED, other))

    served(monkeypatch, handler)
    client = remote.CalDav("https://dav.example/cal/", user, password)
    found, skipped = await client.events(date(2026, 12, 1), date(2027, 2, 7), KARACHI)
    assert skipped == 0
    assert [item.title for item in found] == ["Dentist", "Lecture"]


@pytest.mark.parametrize(
    "status, words", [(401, "username or password"), (403, "username or password"), (404, "404")]
)
async def test_caldav_errors_say_what_happened_without_the_secret(monkeypatch, dns, status, words):
    user, password = credentials()
    served(monkeypatch, lambda request: httpx2.Response(status))
    with pytest.raises(remote.FetchError) as refused:
        await remote.CalDav("https://dav.example/cal/", user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )
    assert words in refused.value.message and password not in refused.value.message


async def test_caldav_never_follows_a_redirect_with_the_password(monkeypatch, dns):
    user, password = credentials()
    seen = served(
        monkeypatch,
        lambda request: httpx2.Response(301, headers={"Location": "https://elsewhere.example/"}),
    )
    with pytest.raises(remote.FetchError) as refused:
        await remote.CalDav("https://dav.example/cal/", user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )
    assert [request.url.host for request in seen] == ["dav.example"]
    assert "moved" in refused.value.message


async def test_caldav_refuses_xml_with_a_doctype(monkeypatch, dns):
    user, password = credentials()
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaa">]>'
        b'<d:multistatus xmlns:d="DAV:">&a;</d:multistatus>'
    )
    served(monkeypatch, lambda request: httpx2.Response(207, content=bomb))
    with pytest.raises(remote.FetchError):
        await remote.CalDav("https://dav.example/cal/", user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-16-be", "utf-32"])
async def test_caldav_refuses_a_doctype_in_any_encoding(monkeypatch, dns, encoding):
    user, password = credentials()
    bomb = (
        f'<?xml version="1.0" encoding="{encoding}"?>'
        '<!DOCTYPE x [<!ENTITY a "aaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        '<d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:response>'
        "<c:calendar-data>&b;</c:calendar-data></d:response></d:multistatus>"
    ).encode(encoding)
    served(monkeypatch, lambda request: httpx2.Response(207, content=bomb))
    with pytest.raises(remote.FetchError) as refused:
        await remote.CalDav("https://dav.example/cal/", user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )
    assert "could not be read" in refused.value.message


async def test_caldav_reads_an_answer_in_another_encoding(monkeypatch, dns):
    user, password = credentials()
    answer = multistatus(FEED).decode().replace('encoding="utf-8"', 'encoding="utf-16"')
    served(monkeypatch, lambda request: httpx2.Response(207, content=answer.encode("utf-16")))
    found, skipped = await remote.CalDav("https://dav.example/cal/", user, password).events(
        date(2026, 12, 1), date(2027, 2, 7), KARACHI
    )
    assert found and skipped == 0


async def test_caldav_reads_its_events_apart_from_the_server(monkeypatch, dns):
    from taqwim import reader

    monkeypatch.setattr(reader, "CPU_SECONDS", 2)
    user, password = credentials()
    never = (
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\nBEGIN:VEVENT\r\nUID:n@x\r\n"
        b"DTSTART:20261201T090000Z\r\nRRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30\r\n"
        b"SUMMARY:Never\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    served(monkeypatch, lambda request: httpx2.Response(207, content=multistatus(*[never] * 5)))
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    ticker = asyncio.create_task(tick())
    try:
        with pytest.raises(ics.IcsError):
            await remote.CalDav("https://dav.example/cal/", user, password).events(
                date(2026, 12, 1), date(2027, 2, 7), KARACHI
            )
    finally:
        ticker.cancel()
    assert ticks >= 15  # the event loop was never held by the read


@pytest.mark.parametrize("url", ["https://0177.0.0.1/feed.ics", "https://１２７.０.０.１/feed.ics"])
async def test_an_address_that_cannot_be_parsed_is_refused_without_echoing_it(url):
    with pytest.raises(remote.FetchError) as refused:
        remote.https_url(url)
    assert "127" not in refused.value.message and "0177" not in refused.value.message
    with pytest.raises(remote.FetchError):
        await remote.fetch_ics(url)


async def test_a_redirect_to_an_address_that_cannot_be_parsed_is_refused(monkeypatch, dns):
    served(
        monkeypatch,
        lambda request: httpx2.Response(302, headers={"location": "https://0177.0.0.1/a.ics"}),
    )
    with pytest.raises(remote.FetchError) as refused:
        await remote.fetch_ics("https://cal.example/feed.ics")
    assert "0177" not in refused.value.message


async def test_an_address_the_client_refuses_mid_call_is_a_plain_refusal():
    async def call():
        raise httpx2.InvalidURL("Invalid IPv4 address: '0177.0.0.1'")

    with pytest.raises(remote.FetchError) as refused:
        await remote._guarded(call)
    assert "0177" not in refused.value.message


async def test_caldav_refuses_an_encoding_no_one_knows(monkeypatch, dns):
    user, password = credentials()
    answer = multistatus(FEED).replace(b'encoding="utf-8"', b'encoding="x-nope"')
    served(monkeypatch, lambda request: httpx2.Response(207, content=answer))
    with pytest.raises(remote.FetchError):
        await remote.CalDav("https://dav.example/cal/", user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )


@pytest.mark.parametrize("url", ["http://dav.example/cal/", "https://private.example/cal/"])
async def test_caldav_is_https_to_a_public_address_only(monkeypatch, dns, url):
    user, password = credentials()
    seen = served(monkeypatch, lambda request: httpx2.Response(207, content=multistatus()))
    with pytest.raises(remote.FetchError):
        await remote.CalDav(url, user, password).events(
            date(2026, 12, 1), date(2027, 2, 7), KARACHI
        )
    assert seen == []


async def test_caldav_creates_an_event_only_where_none_has_its_name(monkeypatch, dns):
    user, password = credentials()
    body = ics.event(
        "new@mizan",
        "Visit",
        datetime(2026, 12, 9, 15, tzinfo=KARACHI),
        datetime(2026, 12, 9, 16, tzinfo=KARACHI),
    )

    def handler(request):
        assert request.method == "PUT"
        assert str(request.url) == "https://dav.example/cal/new@mizan.ics"
        assert request.headers["if-none-match"] == "*"
        assert request.headers["content-type"].startswith("text/calendar")
        assert request.content == body
        return httpx2.Response(201)

    served(monkeypatch, handler)
    await remote.CalDav("https://dav.example/cal", user, password).add("new@mizan", body)
    served(monkeypatch, lambda request: httpx2.Response(412))
    with pytest.raises(remote.FetchError):
        await remote.CalDav("https://dav.example/cal/", user, password).add("new@mizan", body)


async def test_pinned_transport_is_the_one_used_by_default(monkeypatch):
    made = []
    monkeypatch.setattr(net_guard, "pinned_transport", lambda **kw: made.append(kw) or "pinned")
    assert remote._transport() == "pinned" and made == [{}]
