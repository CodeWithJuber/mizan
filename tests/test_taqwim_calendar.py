"""Taqwim: a person's calendars and to-dos through the API, each person's alone.

The network is replaced here (``remote`` is tested in test_taqwim_remote.py): an
ICS feed or a CalDAV calendar answers what each test says.
"""

from __future__ import annotations

import secrets
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from automation import muraqabah
from tadbir import waqt
from taqwim import remote, service, store

KARACHI = muraqabah.known_city("Karachi")


def ics_feed(*events: tuple[str, str, str]) -> bytes:
    """(uid, UTC start as YYYYMMDDTHHMMSSZ or a YYYYMMDD date, title) → an ICS feed."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//t//t//EN"]
    for uid, start, title in events:
        timing = (
            [f"DTSTART;VALUE=DATE:{start}"]
            if len(start) == 8
            else [f"DTSTART:{start}", "DURATION:PT1H"]
        )
        lines += ["BEGIN:VEVENT", f"UID:{uid}", "DTSTAMP:20261201T000000Z", *timing,
                  f"SUMMARY:{title}", "END:VEVENT"]  # fmt: skip
    lines.append("END:VCALENDAR")
    return ("\r\n".join(lines) + "\r\n").encode()


def soon(days: int, hour: int = 9) -> str:
    moment = datetime.now(UTC).replace(hour=hour, minute=0, second=0, microsecond=0)
    return (moment + timedelta(days=days)).strftime("%Y%m%dT%H%M%SZ")


class Feeds:
    """What each ICS address answers, and every fetch made."""

    def __init__(self) -> None:
        self.answers: dict[str, list] = {}
        self.calls: list[dict] = []

    async def fetch(self, url, *, etag="", last_modified=""):
        self.calls.append({"url": url, "etag": etag, "last_modified": last_modified})
        answer = self.answers[url]
        item = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def feeds(monkeypatch):
    found = Feeds()
    monkeypatch.setattr(remote, "fetch_ics", found.fetch)
    return found


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    from connectors import secrets as sealed

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    sealed.reset_cache()
    store.reset()
    muraqabah._STORES.clear()
    yield tmp_path
    sealed.reset_cache()
    store.reset()
    muraqabah._STORES.clear()


@pytest.fixture
def api(data_dir, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth

    auth = MizanAuth(secrets.token_hex(32), data_dir=str(data_dir / "users"))
    alice = auth.create_user("alice", secrets.token_urlsafe(16), roles=["user"])
    bob = auth.create_user("bob", secrets.token_urlsafe(16), roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    headers = {
        u.username: {"Authorization": "Bearer " + auth.create_token(u)} for u in (alice, bob)
    }
    return TestClient(main.app), headers, alice, bob


def private_dir(owner: str) -> Path:
    import hashlib
    import os

    root = Path(os.environ["MIZAN_DATA_DIR"]) / "private"
    return root / hashlib.sha256(owner.encode()).hexdigest()


def week(start_offset: int = -1, days: int = 7) -> dict:
    first = date.today() + timedelta(days=start_offset)
    return {
        "from": first.isoformat(),
        "to": (first + timedelta(days=days)).isoformat(),
        "tz": "UTC",
    }


# ── Sources ─────────────────────────────────────────────────────────────


def test_a_feed_is_added_read_and_shown_without_its_address(api, feeds):
    client, headers, alice, bob = api
    url = "https://cal.example/ical/private-token-123/basic.ics"
    feeds.answers[url] = [remote.Fetched("ok", ics_feed(("a@x", soon(1), "Dentist")), '"v1"')]
    added = client.post(
        "/api/calendar/sources", json={"kind": "ics", "url": url, "name": "Family"},
        headers=headers["alice"],
    )  # fmt: skip
    assert added.status_code == 201, added.text
    source = added.json()
    assert source["name"] == "Family" and source["host"] == "cal.example"
    assert source["kind"] == "ics" and source["writable"] is False and source["events"] == 1
    assert "private-token" not in added.text and "url" not in source
    listed = client.get("/api/calendar/sources", headers=headers["alice"]).json()
    assert [item["id"] for item in listed["sources"]] == [source["id"]] and listed["limit"] == 5
    events = client.get("/api/calendar/events", params=week(), headers=headers["alice"]).json()
    assert [(item["title"], item["source"], item["kind"]) for item in events["events"]] == [
        ("Dentist", "Family", "ics")
    ]
    # Bob sees none of it and cannot touch it.
    assert client.get("/api/calendar/sources", headers=headers["bob"]).json()["sources"] == []
    bobs = client.get("/api/calendar/events", params=week(), headers=headers["bob"]).json()
    assert bobs["events"] == []
    assert (
        client.delete(f"/api/calendar/sources/{source['id']}", headers=headers["bob"]).status_code
        == 404
    )
    refreshed = client.post(f"/api/calendar/sources/{source['id']}/refresh", headers=headers["bob"])
    assert refreshed.status_code == 404
    # The address is a secret (a private feed's address opens it): sealed on disk.
    raw = b"".join(path.read_bytes() for path in private_dir(alice.id).glob("calendar.sqlite3*"))
    assert b"private-token-123" not in raw


def test_a_caldav_password_is_sealed_and_never_returned(api, monkeypatch):
    client, headers, alice, _bob = api
    word = secrets.token_urlsafe(18)
    seen = []

    class Server:
        def __init__(self, url, username, secret):
            seen.append((url, username, secret))

        async def events(self, start, end, zone, *, owner=""):
            return [], 0

    monkeypatch.setattr(remote, "CalDav", Server)
    added = client.post(
        "/api/calendar/sources",
        json={
            "kind": "caldav",
            "url": "https://dav.example/cal/home/",
            "username": "alice@example",
            "password": word,
        },  # fmt: skip
        headers=headers["alice"],
    )
    assert added.status_code == 201, added.text
    assert seen == [("https://dav.example/cal/home/", "alice@example", word)]
    assert word not in added.text and "alice@example" not in added.text
    assert added.json()["writable"] is True and added.json()["host"] == "dav.example"
    assert word not in client.get("/api/calendar/sources", headers=headers["alice"]).text
    raw = b"".join(path.read_bytes() for path in private_dir(alice.id).glob("calendar.sqlite3*"))
    assert word.encode() not in raw and b"alice@example" not in raw


def test_a_caldav_source_needs_its_username_and_password(api):
    client, headers, _alice, _bob = api
    missing = client.post(
        "/api/calendar/sources", json={"kind": "caldav", "url": "https://dav.example/cal/"},
        headers=headers["alice"],
    )  # fmt: skip
    assert missing.status_code == 400 and "username" in missing.json()["detail"]


def test_a_source_that_cannot_be_read_is_not_saved(api, feeds):
    client, headers, _alice, _bob = api
    feeds.answers["https://cal.example/gone.ics"] = [
        remote.FetchError("The calendar address answered 404")
    ]
    feeds.answers["https://cal.example/page.ics"] = [remote.Fetched("ok", b"<html>hi</html>")]
    for url, words in (
        ("https://cal.example/gone.ics", "answered 404"),
        ("https://cal.example/page.ics", "not an iCalendar"),
        ("http://cal.example/plain.ics", "https://"),
    ):
        refused = client.post(
            "/api/calendar/sources", json={"kind": "ics", "url": url}, headers=headers["alice"]
        )
        assert refused.status_code == 400 and words in refused.json()["detail"]
    assert client.get("/api/calendar/sources", headers=headers["alice"]).json()["sources"] == []


def test_a_feed_with_a_broken_event_is_added_with_the_rest(api, feeds):
    client, headers, _alice, _bob = api
    url = "https://cal.example/mixed.ics"
    data = ics_feed(("a@x", soon(1), "Dentist")).replace(
        b"END:VCALENDAR",
        b"BEGIN:VEVENT\r\nUID:b@x\r\nDTSTART:garbage\r\nSUMMARY:Broken\r\nEND:VEVENT\r\n"
        b"END:VCALENDAR",
    )
    feeds.answers[url] = [remote.Fetched("ok", data)]
    added = client.post(
        "/api/calendar/sources", json={"kind": "ics", "url": url}, headers=headers["alice"]
    )
    assert added.status_code == 201, added.text
    assert added.json()["events"] == 1 and added.json()["skipped"] == 1


async def test_one_source_failing_keeps_the_others_readable(data_dir, feeds, monkeypatch):
    feeds.answers["https://cal.example/a.ics"] = [
        remote.Fetched("ok", ics_feed(("a@x", soon(1), "Kept")))
    ]
    feeds.answers["https://cal.example/b.ics"] = [
        remote.Fetched("ok", ics_feed(("b@x", soon(2), "Other")))
    ]
    clock = [1_000_000.0]
    monkeypatch.setattr(service, "_clock", lambda: clock[0])
    await service.add_source("alice", kind="ics", url="https://cal.example/a.ics")
    broken = await service.add_source("alice", kind="ics", url="https://cal.example/b.ics")
    read = service._read

    async def failing(row, *args, **kwargs):
        if row["id"] == broken["id"]:
            raise RuntimeError("a fault MIZAN did not foresee")
        return await read(row, *args, **kwargs)

    monkeypatch.setattr(service, "_read", failing)
    clock[0] += 31 * 60
    start = datetime.now(UTC) - timedelta(days=1)
    shown = await service.events("alice", start, start + timedelta(days=7), tz="UTC")
    assert sorted(e["title"] for e in shown["events"]) == ["Kept", "Other"]  # kept as read
    status = {item["id"]: item["error"] for item in shown["sources"]}
    assert status[broken["id"]] == "MIZAN could not read this calendar"
    assert "foresee" not in str(shown)


def test_at_most_five_sources_each(api, feeds):
    client, headers, _alice, _bob = api
    for index in range(6):
        feeds.answers[f"https://cal.example/{index}.ics"] = [remote.Fetched("ok", ics_feed())]
    for index in range(5):
        made = client.post(
            "/api/calendar/sources", json={"kind": "ics", "url": f"https://cal.example/{index}.ics"},
            headers=headers["alice"],
        )  # fmt: skip
        assert made.status_code == 201
    sixth = client.post(
        "/api/calendar/sources", json={"kind": "ics", "url": "https://cal.example/5.ics"},
        headers=headers["alice"],
    )  # fmt: skip
    assert sixth.status_code == 409 and "5" in sixth.json()["detail"]
    assert len(feeds.calls) == 5  # the sixth was refused before anything was fetched


async def test_a_feed_is_refetched_after_30_minutes_with_its_validators(
    data_dir, feeds, monkeypatch
):
    url = "https://cal.example/team.ics"
    feeds.answers[url] = [
        remote.Fetched("ok", ics_feed(("a@x", soon(1), "Review")), '"v1"', "Tue, 08 Dec 2026"),
        remote.Fetched("not_modified"),
        remote.FetchError("MIZAN could not reach the calendar address"),
    ]
    clock = [1_000_000.0]
    monkeypatch.setattr(service, "_clock", lambda: clock[0])
    source = await service.add_source("alice", kind="ics", url=url)
    start = datetime.now(UTC) - timedelta(days=1)
    end = start + timedelta(days=7)
    first = await service.events("alice", start, end, tz="UTC")
    assert len(feeds.calls) == 1 and [e["title"] for e in first["events"]] == ["Review"]
    clock[0] += 29 * 60
    await service.events("alice", start, end, tz="UTC")
    assert len(feeds.calls) == 1  # fresh: nothing fetched
    clock[0] += 2 * 60
    second = await service.events("alice", start, end, tz="UTC")
    assert feeds.calls[1] == {"url": url, "etag": '"v1"', "last_modified": "Tue, 08 Dec 2026"}
    assert [e["title"] for e in second["events"]] == ["Review"]  # 304 keeps what was read
    clock[0] += 31 * 60
    third = await service.events("alice", start, end, tz="UTC")
    assert [e["title"] for e in third["events"]] == ["Review"]  # a failure keeps them too
    [status] = third["sources"]
    assert status["id"] == source["id"] and "could not reach" in status["error"]


async def test_deleting_a_source_erases_its_cached_events(data_dir, feeds):
    url = "https://cal.example/a.ics"
    feeds.answers[url] = [
        remote.Fetched("ok", ics_feed(("a@x", soon(1), "A"), ("b@x", soon(2), "B")))
    ]
    kept_url = "https://cal.example/b.ics"
    feeds.answers[kept_url] = [remote.Fetched("ok", ics_feed(("c@x", soon(3), "C")))]
    gone = await service.add_source("alice", kind="ics", url=url)
    await service.add_source("alice", kind="ics", url=kept_url)
    assert await service.remove_source("alice", gone["id"]) == {"removed": True, "events_erased": 2}
    with sqlite3.connect(private_dir("alice") / "calendar.sqlite3") as conn:
        rows = conn.execute("SELECT title FROM occurrences ORDER BY title").fetchall()
    assert rows == [("C",)]
    assert await service.remove_source("alice", gone["id"]) is None
    assert await service.remove_source("bob", "anything") is None


# ── Events, Hijri days and prayer holds ────────────────────────────────


@pytest.mark.parametrize(
    "query, words",
    [
        ({"from": "2026-12-01", "to": "2027-03-15"}, "90 days"),
        ({"from": "2026-12-10", "to": "2026-12-01"}, "after"),
        ({"from": "soon", "to": "2026-12-01"}, "date"),
        ({"from": "2026-12-01T09:00:00", "to": "2026-12-02T09:00:00"}, "time zone"),
        ({"from": "2026-12-01", "to": "2026-12-02", "tz": "Mars/Base"}, "time zone"),
    ],
)
def test_the_events_range_is_checked(api, query, words):
    client, headers, _alice, _bob = api
    refused = client.get("/api/calendar/events", params=query, headers=headers["alice"])
    assert refused.status_code == 400 and words in refused.json()["detail"]


def test_each_day_carries_its_hijri_date_and_the_prayer_holds_for_the_persons_place(api):
    client, headers, alice, _bob = api
    query = {"from": "2026-12-11", "to": "2026-12-13", "tz": "Asia/Karachi"}
    unplaced = client.get("/api/calendar/events", params=query, headers=headers["alice"]).json()
    assert unplaced["place"] is None
    assert [day["prayers"] for day in unplaced["days"]] == [[], []]
    assert "Umm al-Qura" in unplaced["hijri_method"]
    assert [day["hijri"]["text"] for day in unplaced["days"]] == [
        waqt.hijri_text(waqt.to_hijri(date(2026, 12, 11))),
        waqt.hijri_text(waqt.to_hijri(date(2026, 12, 12))),
    ]
    muraqabah.default_store().set_place(alice.id, KARACHI)
    placed = client.get("/api/calendar/events", params=query, headers=headers["alice"]).json()
    assert placed["place"] == {"label": "Karachi", "tz": "Asia/Karachi"}
    friday, saturday = placed["days"]
    assert [p["name"] for p in friday["prayers"]] == ["fajr", "jumuah", "asr", "maghrib", "isha"]
    assert [p["name"] for p in saturday["prayers"]] == ["fajr", "dhuhr", "asr", "maghrib", "isha"]
    windows = muraqabah.quiet_windows(KARACHI, date(2026, 12, 12))
    expected = [(start.astimezone(UTC), end.astimezone(UTC)) for _n, start, end in windows]
    shown = [
        (datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"]))
        for p in saturday["prayers"]
    ]
    assert shown == expected
    # Another person's place is theirs alone.
    bobs = client.get("/api/calendar/events", params=query, headers=headers["bob"]).json()
    assert bobs["place"] is None


# ── To-dos ──────────────────────────────────────────────────────────────


def test_todos_are_validated_paginated_and_private(api):
    client, headers, _alice, _bob = api
    too_long = client.post("/api/todos", json={"title": "x" * 301}, headers=headers["alice"])
    assert too_long.status_code == 422
    blank = client.post("/api/todos", json={"title": "   "}, headers=headers["alice"])
    assert blank.status_code == 400
    notes = client.post(
        "/api/todos", json={"title": "Read", "notes": "n" * 4001}, headers=headers["alice"]
    )
    assert notes.status_code == 422
    naive = client.post(
        "/api/todos", json={"title": "Call", "due": "2026-12-20T10:00:00"}, headers=headers["alice"]
    )
    assert naive.status_code == 400 and "time zone" in naive.json()["detail"]
    made = [
        client.post(
            "/api/todos",
            json={"title": f"Task {n}", "due": f"2027-01-0{n}"},
            headers=headers["alice"],
        ).json()  # fmt: skip
        for n in range(1, 6)
    ]
    timed = client.post(
        "/api/todos", json={"title": "Timed", "due": "2027-01-01T10:00:00+05:00", "notes": "bring id"},
        headers=headers["alice"],
    ).json()  # fmt: skip
    assert timed["due"] == "2027-01-01T05:00:00Z" and timed["due_kind"] == "time"
    assert made[0]["due"] == "2027-01-01" and made[0]["due_kind"] == "date" and not made[0]["done"]
    page = client.get(
        "/api/todos", params={"limit": 2, "offset": 1}, headers=headers["alice"]
    ).json()
    assert page["total"] == 6 and page["limit"] == 2 and page["offset"] == 1
    assert [item["title"] for item in page["todos"]] == ["Timed", "Task 2"]
    done = client.patch(
        f"/api/todos/{made[0]['id']}", json={"done": True}, headers=headers["alice"]
    )
    assert done.status_code == 200 and done.json()["done"] is True
    open_only = client.get("/api/todos", params={"done": "false"}, headers=headers["alice"]).json()
    assert made[0]["id"] not in [item["id"] for item in open_only["todos"]]
    # Bob cannot read, change or delete Alice's to-dos.
    assert client.get("/api/todos", headers=headers["bob"]).json()["total"] == 0
    for method in ("patch", "delete"):
        call = getattr(client, method)
        kwargs = {"json": {"done": True}} if method == "patch" else {}
        assert (
            call(f"/api/todos/{timed['id']}", headers=headers["bob"], **kwargs).status_code == 404
        )
    assert client.delete(f"/api/todos/{timed['id']}", headers=headers["alice"]).status_code == 200
    assert client.get("/api/todos", headers=headers["alice"]).json()["total"] == 5


def test_a_reminder_is_a_muraqabah_reminder_holding_only_the_title(api):
    client, headers, alice, bob = api
    due = (datetime.now(UTC) + timedelta(days=2)).replace(microsecond=0)
    made = client.post(
        "/api/todos",
        json={
            "title": "Pay the electricity bill",
            "due": due.isoformat(),
            "notes": "account 1234",
            "remind": True,
        },  # fmt: skip
        headers=headers["alice"],
    )
    assert made.status_code == 201, made.text
    todo = made.json()
    assert todo["remind"] is True and todo["reminder_at"] == due.strftime("%Y-%m-%dT%H:%M:%SZ")
    [watcher] = muraqabah.default_store().watchers(alice.id)
    assert watcher["task"] == "remind:Pay the electricity bill" and "1234" not in str(watcher)
    assert watcher["trigger"]["kind"] == "once" and watcher["priority"] == "always"
    assert datetime.fromisoformat(watcher["next_due"]) == due
    assert muraqabah.default_store().watchers(bob.id) == []
    later = due + timedelta(days=1)
    moved = client.patch(
        f"/api/todos/{todo['id']}", json={"due": later.isoformat()}, headers=headers["alice"]
    ).json()
    [watcher] = muraqabah.default_store().watchers(alice.id)
    assert datetime.fromisoformat(watcher["next_due"]) == later and moved["remind"] is True
    client.patch(f"/api/todos/{todo['id']}", json={"done": True}, headers=headers["alice"])
    assert muraqabah.default_store().watchers(alice.id) == []
    client.patch(f"/api/todos/{todo['id']}", json={"done": False}, headers=headers["alice"])
    [again] = muraqabah.default_store().watchers(alice.id)
    assert again["id"] == watcher["id"]  # one reminder for the to-do's whole life
    client.delete(f"/api/todos/{todo['id']}", headers=headers["alice"])
    assert muraqabah.default_store().watchers(alice.id) == []


def _post_reminder(owner: str, title: str) -> str:
    """Fire the to-do's reminder now and post it to the Muraqabah chat as the server
    does: the posted message's text."""
    import asyncio
    from unittest.mock import AsyncMock

    import api.main as main

    store = muraqabah.default_store()
    [watcher] = [w for w in store.watchers(owner) if w["task"] == "remind:" + title]
    asyncio.run(muraqabah.fire(store, watcher, datetime.now(UTC), AsyncMock(), AsyncMock()))
    asyncio.run(muraqabah.deliver_waiting(store, datetime.now(UTC), main._watcher_deliver))
    return f"**{watcher['title']}**\n\n{title}"


def _muraqabah_chat(owner: str) -> list[str]:
    import asyncio

    import api.main as main

    messages = asyncio.run(main.memory.get_messages(muraqabah.session_id(owner), limit=50))
    return [str(message["content"]) for message in messages]


def _todo_with_reminder(client, headers, title: str) -> dict:
    due = (datetime.now(UTC) + timedelta(days=2)).replace(microsecond=0)
    made = client.post(
        "/api/todos", json={"title": title, "due": due.isoformat(), "remind": True},
        headers=headers["alice"],
    )  # fmt: skip
    assert made.status_code == 201, made.text
    return made.json()


def test_deleting_a_todo_takes_its_sent_reminder_with_it(api):
    client, headers, alice, _bob = api
    rent = _todo_with_reminder(client, headers, "Pay the rent Zx7")
    books = _todo_with_reminder(client, headers, "Return the books Zx7")
    rent_text = _post_reminder(alice.id, "Pay the rent Zx7")
    books_text = _post_reminder(alice.id, "Return the books Zx7")
    assert rent_text in _muraqabah_chat(alice.id) and books_text in _muraqabah_chat(alice.id)
    # Done is not deleted: the reminder that already went out stays in the chat.
    client.patch(f"/api/todos/{rent['id']}", json={"done": True}, headers=headers["alice"])
    assert rent_text in _muraqabah_chat(alice.id)
    gone = client.delete(f"/api/todos/{rent['id']}", headers=headers["alice"])
    assert gone.status_code == 200, gone.text
    chat = _muraqabah_chat(alice.id)
    assert rent_text not in chat and books_text in chat  # only the deleted to-do's
    store = muraqabah.default_store()
    assert all("Pay the rent" not in notice["text"] for notice in store.notices(alice.id))
    listed = client.get("/api/todos", headers=headers["alice"]).json()["todos"]
    assert [item["id"] for item in listed] == [books["id"]]


def test_a_done_todo_drops_its_reminder_still_waiting(api):
    client, headers, alice, _bob = api
    todo = _todo_with_reminder(client, headers, "Call the plumber")
    store = muraqabah.default_store()
    [watcher] = store.watchers(alice.id)
    import asyncio
    from unittest.mock import AsyncMock

    asyncio.run(muraqabah.fire(store, watcher, datetime.now(UTC), AsyncMock(), AsyncMock()))
    [waiting] = store.notices(alice.id)
    assert waiting["status"] == "pending"
    client.patch(f"/api/todos/{todo['id']}", json={"done": True}, headers=headers["alice"])
    assert store.notices(alice.id) == []  # never delivered for a to-do already done


def test_a_todo_whose_reminder_cannot_be_erased_stays(api, monkeypatch):
    import sqlite3

    client, headers, alice, _bob = api
    todo = _todo_with_reminder(client, headers, "Renew the passport")

    def refused(self, owner, watcher_id):
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patched:
        patched.setattr(muraqabah.Store, "erase", refused)
        failed = client.delete(f"/api/todos/{todo['id']}", headers=headers["alice"])
    assert failed.status_code == 503
    listed = client.get("/api/todos", headers=headers["alice"]).json()
    assert [item["id"] for item in listed["todos"]] == [todo["id"]]  # nothing half-done
    assert client.delete(f"/api/todos/{todo['id']}", headers=headers["alice"]).status_code == 200
    assert muraqabah.default_store().watchers(alice.id) == []


def test_a_date_reminder_is_at_nine_in_the_morning_where_the_person_is(api):
    client, headers, alice, _bob = api
    day = date.today() + timedelta(days=3)
    todo = client.post(
        "/api/todos",
        json={
            "title": "Eid gifts",
            "due": day.isoformat(),
            "remind": True,
            "tz": "Asia/Karachi",
        },  # fmt: skip
        headers=headers["alice"],
    ).json()
    nine = datetime(day.year, day.month, day.day, 9, tzinfo=KARACHI.zone).astimezone(UTC)
    assert (
        todo["reminder_at"] == nine.strftime("%Y-%m-%dT%H:%M:%SZ") and todo["tz"] == "Asia/Karachi"
    )


@pytest.mark.parametrize(
    "body, words",
    [
        ({"title": "No date", "remind": True}, "due"),
        ({"title": "Past", "due": "2020-01-01T10:00:00+00:00", "remind": True}, "passed"),
    ],
)
def test_a_reminder_needs_a_due_time_still_to_come(api, body, words):
    client, headers, alice, _bob = api
    refused = client.post("/api/todos", json=body, headers=headers["alice"])
    assert refused.status_code == 400 and words in refused.json()["detail"]
    assert muraqabah.default_store().watchers(alice.id) == []


# ── The local calendar ──────────────────────────────────────────────────


async def test_a_local_event_is_shown_and_removed_by_its_owner_only(api):
    client, headers, alice, _bob = api
    start = (datetime.now(UTC) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    added = await service.add_event(
        alice.id,
        title="Visit Nana",
        start=start.isoformat(),
        end=(start + timedelta(hours=1)).isoformat(),
    )
    assert added["calendar"] == "MIZAN" and added["event"]["kind"] == "local"
    event_id = added["event"]["id"]
    events = client.get("/api/calendar/events", params=week(0), headers=headers["alice"]).json()
    assert [(e["title"], e["kind"], e["source"]) for e in events["events"]] == [
        ("Visit Nana", "local", "MIZAN")
    ]
    assert (
        client.delete(f"/api/calendar/events/{event_id}", headers=headers["bob"]).status_code == 404
    )
    assert (
        client.delete(f"/api/calendar/events/{event_id}", headers=headers["alice"]).status_code
        == 200
    )
    events = client.get("/api/calendar/events", params=week(0), headers=headers["alice"]).json()
    assert events["events"] == []


def test_an_unwritable_data_directory_is_a_clear_503(api, monkeypatch):
    client, headers, _alice, _bob = api
    monkeypatch.setenv("MIZAN_DATA_DIR", "/proc/mizan-nope")
    store.reset()
    listed = client.get("/api/todos", headers=headers["alice"])
    assert listed.status_code == 503 and "storage" in listed.json()["detail"]
