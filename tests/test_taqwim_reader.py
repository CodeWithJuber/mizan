"""Taqwim: a calendar is read in a process of its own, bounded in CPU, memory and time
(docs/calendar.md), so a feed that would cost minutes to read cannot hold the server."""

from __future__ import annotations

import asyncio
import time
from datetime import date
from zoneinfo import ZoneInfo

import pytest

from taqwim import ics, reader

KARACHI = ZoneInfo("Asia/Karachi")
WINDOW = (date(2026, 12, 1), date(2027, 2, 7))
# No day satisfies this rule (30 February), so the expansion library scans on to the
# year 9999 looking for one: about 3 s of CPU per event, from a few bytes.
NEVER = (
    "DTSTART:20261201T090000Z\nDURATION:PT1H\nRRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30\n"
    "SUMMARY:Never"
)


def feed(*events: str) -> bytes:
    body = "\n".join(
        ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//test//test//EN"]
        + [f"BEGIN:VEVENT\nDTSTAMP:20261201T000000Z\n{item.strip()}\nEND:VEVENT" for item in events]
        + ["END:VCALENDAR", ""]
    )
    return body.replace("\n", "\r\n").encode()


async def test_reading_apart_gives_what_reading_here_gives():
    data = feed(
        "UID:a@x\nDTSTART:20261203T090000Z\nDURATION:PT1H\nRRULE:FREQ=WEEKLY;COUNT=3\n"
        "SUMMARY:Standup\nLOCATION:Room 1\nDESCRIPTION:line one\\nline two",
        "UID:b@x\nDTSTART;VALUE=DATE:20261225\nSUMMARY:Holiday",
        "UID:c@x\nDTSTART:20000101T000000Z\nDURATION:PT1S\nRRULE:FREQ=SECONDLY\nSUMMARY:Flood",
    )
    assert await reader.read_one(data, *WINDOW, KARACHI) == ics.read(data, *WINDOW, KARACHI)


async def test_a_rule_that_never_matches_is_stopped_by_the_cpu_bound(monkeypatch):
    monkeypatch.setattr(reader, "CPU_SECONDS", 2)
    data = feed(*(f"UID:n{index}@x\n{NEVER}" for index in range(20)))  # ~1 minute of CPU
    started = time.monotonic()
    with pytest.raises(ics.IcsError) as refused:
        await reader.read_one(data, *WINDOW, KARACHI)
    assert time.monotonic() - started < 8
    assert "too large or too complex" in str(refused.value)


async def test_the_server_keeps_answering_while_a_calendar_is_read(monkeypatch):
    monkeypatch.setattr(reader, "CPU_SECONDS", 2)
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    ticker = asyncio.create_task(tick())
    try:
        with pytest.raises(ics.IcsError):
            await reader.read_one(feed(f"UID:n@x\n{NEVER}"), *WINDOW, KARACHI)
    finally:
        ticker.cancel()
    assert ticks >= 15  # ~2 s of reading, and the event loop ran all through it


async def test_a_reader_past_its_wall_clock_is_killed(monkeypatch):
    started: list[asyncio.subprocess.Process] = []
    spawn = asyncio.create_subprocess_exec

    async def watched(*args, **kwargs):
        process = await spawn(*args, **kwargs)
        started.append(process)
        return process

    monkeypatch.setattr(reader, "WALL_SECONDS", 0.01)
    monkeypatch.setattr(reader.asyncio, "create_subprocess_exec", watched)
    with pytest.raises(ics.IcsError) as refused:
        await reader.read_one(
            feed("UID:a@x\nDTSTART:20261203T090000Z\nSUMMARY:A"), *WINDOW, KARACHI
        )
    assert "took longer than" in str(refused.value)
    assert len(started) == 1 and started[0].returncode is not None  # killed and reaped


async def test_more_events_than_the_bound_are_refused_before_anything_is_read(monkeypatch):
    monkeypatch.setattr(reader, "MAX_EVENTS", 3)
    spawned: list[tuple] = []

    async def never(*args, **kwargs):
        spawned.append(args)
        raise AssertionError("no reader should start")

    monkeypatch.setattr(reader.asyncio, "create_subprocess_exec", never)
    one = feed(*(f"UID:e{index}@x\nDTSTART:20261203T090000Z\nSUMMARY:E" for index in range(4)))
    with pytest.raises(ics.IcsError) as refused:
        await reader.read_one(one, *WINDOW, KARACHI)
    assert "more than 3 events" in str(refused.value)
    # A CalDAV answer is one calendar per event: the bound counts them all together.
    two = feed("UID:a@x\nDTSTART:20261203T090000Z\nSUMMARY:A")
    with pytest.raises(ics.IcsError):
        await reader.read_many([two, two, two, two], *WINDOW, KARACHI)
    assert spawned == []


async def test_a_batch_reads_each_calendar_and_counts_one_it_cannot_read():
    first = feed("UID:a@x\nDTSTART:20261210T090000Z\nDURATION:PT1H\nSUMMARY:Later")
    second = feed("UID:b@x\nDTSTART:20261203T090000Z\nDURATION:PT1H\nSUMMARY:Sooner")
    found, skipped = await reader.read_many([first, b"<html>no</html>", second], *WINDOW, KARACHI)
    assert [item.title for item in found] == ["Sooner", "Later"]  # in time order, across all
    assert skipped == 1
    assert await reader.read_many([], *WINDOW, KARACHI) == ([], 0)


async def test_what_a_reader_cannot_read_is_said_without_echoing_it():
    with pytest.raises(ics.IcsError) as refused:
        await reader.read_one(b"<html>secret page</html>", *WINDOW, KARACHI)
    assert "not an iCalendar" in str(refused.value) and "secret" not in str(refused.value)


async def test_one_person_reads_one_calendar_at_a_time_and_cannot_starve_others(monkeypatch):
    monkeypatch.setattr(reader, "CPU_SECONDS", 2)
    monkeypatch.setattr(reader, "PARALLEL", 2)
    hostile = feed(*(f"UID:n{index}@x\n{NEVER}" for index in range(5)))
    plain = feed("UID:a@x\nDTSTART:20261203T090000Z\nDURATION:PT1H\nSUMMARY:Dentist")
    attacks = [
        asyncio.create_task(reader.read_one(hostile, *WINDOW, KARACHI, owner="mallory"))
        for _ in range(4)
    ]
    await asyncio.sleep(0.2)  # mallory's reads are queued first
    started = time.monotonic()
    found, _ = await reader.read_one(plain, *WINDOW, KARACHI, owner="alice")
    assert [item.title for item in found] == ["Dentist"]
    assert time.monotonic() - started < 1.5  # one of mallory's reads at a time, never both slots
    for attack in attacks:
        attack.cancel()
    await asyncio.gather(*attacks, return_exceptions=True)


async def test_waiting_for_a_reader_is_bounded(monkeypatch):
    monkeypatch.setattr(reader, "CPU_SECONDS", 2)
    monkeypatch.setattr(reader, "PARALLEL", 1)
    monkeypatch.setattr(reader, "QUEUE_SECONDS", 0.3)
    busy = asyncio.create_task(
        reader.read_one(feed(f"UID:n@x\n{NEVER}"), *WINDOW, KARACHI, owner="mallory")
    )
    await asyncio.sleep(0.1)
    started = time.monotonic()
    with pytest.raises(ics.IcsError) as refused:
        await reader.read_one(
            feed("UID:a@x\nDTSTART:20261203T090000Z"), *WINDOW, KARACHI, owner="alice"
        )
    assert time.monotonic() - started < 1.5
    assert "try again" in str(refused.value)
    busy.cancel()
    await asyncio.gather(busy, return_exceptions=True)
    assert reader._gate().people == {}  # nothing kept for people no longer reading


@pytest.mark.parametrize(
    "line", [b"BEGIN:VEVENT\r\n", b"begin:vevent\n", b"BEGIN:VEVENT \r\n", b"BEGIN:VEVENT\r"]
)
def test_events_are_counted_however_their_lines_end(line):
    assert reader.event_count(b"BEGIN:VCALENDAR\r\n" + line * 3 + b"END:VCALENDAR\r\n") == 3
    folded = b"BEGIN:VCALENDAR\r\nBEGIN:VEV\r\n ENT\r\nSUMMARY:BEGIN:VEVENT\r\n"
    assert reader.event_count(folded) == 1
