"""Taqwim: an iCalendar feed read into a window of occurrences (docs/calendar.md)."""

from __future__ import annotations

import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from taqwim import ics

KARACHI = ZoneInfo("Asia/Karachi")
UTC_ZONE = ZoneInfo("UTC")


def feed(*events: str, extra: str = "") -> bytes:
    body = "\n".join(
        ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//test//test//EN", *filter(None, [extra])]
        + [f"BEGIN:VEVENT\nDTSTAMP:20261201T000000Z\n{item.strip()}\nEND:VEVENT" for item in events]
        + ["END:VCALENDAR", ""]
    )
    return body.replace("\n", "\r\n").encode()


def test_a_weekly_series_skips_its_exdate_and_moves_its_moved_instance():
    data = feed(
        """UID:standup@x
DTSTART;TZID=Asia/Karachi:20261207T100000
DTEND;TZID=Asia/Karachi:20261207T103000
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE;TZID=Asia/Karachi:20261214T100000
SUMMARY:Standup""",
        """UID:standup@x
RECURRENCE-ID;TZID=Asia/Karachi:20261221T100000
DTSTART;TZID=Asia/Karachi:20261221T120000
DTEND;TZID=Asia/Karachi:20261221T123000
SUMMARY:Standup (moved)""",
    )
    found, skipped = ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert skipped == 0
    assert [(item.start, item.title) for item in found] == [
        ("2026-12-07T05:00:00Z", "Standup"),
        ("2026-12-21T07:00:00Z", "Standup (moved)"),
        ("2026-12-28T05:00:00Z", "Standup"),
    ]
    assert all(not item.all_day and item.uid == "standup@x" for item in found)


def test_a_daily_event_keeps_its_wall_clock_time_across_the_dst_change():
    # London leaves summer time at 02:00 on 25 Oct 2026: 09:00 is 08:00Z, then 09:00Z.
    data = feed(
        """UID:walk@x
DTSTART;TZID=Europe/London:20261024T090000
DTEND;TZID=Europe/London:20261024T100000
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Walk"""
    )
    found, _ = ics.read(data, date(2026, 10, 20), date(2026, 10, 30), UTC_ZONE)
    assert [(item.start, item.end) for item in found] == [
        ("2026-10-24T08:00:00Z", "2026-10-24T09:00:00Z"),
        ("2026-10-25T09:00:00Z", "2026-10-25T10:00:00Z"),
        ("2026-10-26T09:00:00Z", "2026-10-26T10:00:00Z"),
    ]


def test_all_day_events_keep_their_dates_and_an_exclusive_end():
    data = feed(
        "UID:eid@x\nDTSTART;VALUE=DATE:20261224\nSUMMARY:Holiday",
        "UID:trip@x\nDTSTART;VALUE=DATE:20261228\nDTEND;VALUE=DATE:20261231\nSUMMARY:Trip",
    )
    found, _ = ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert [(item.start, item.end, item.all_day) for item in found] == [
        ("2026-12-24", "2026-12-25", True),
        ("2026-12-28", "2026-12-31", True),
    ]


def test_a_floating_time_is_read_in_the_persons_zone_and_a_calendar_zone_wins():
    floating = feed("UID:f@x\nDTSTART:20261210T090000\nDURATION:PT1H\nSUMMARY:Floating")
    found, _ = ics.read(floating, date(2026, 12, 1), date(2026, 12, 31), KARACHI)
    assert (found[0].start, found[0].end) == ("2026-12-10T04:00:00Z", "2026-12-10T05:00:00Z")
    # A calendar-wide X-WR-TIMEZONE (Google's exports) is the zone of its floating times.
    named = feed(
        "UID:g@x\nDTSTART:20261210T090000\nDURATION:PT1H\nSUMMARY:Named",
        extra="X-WR-TIMEZONE:America/New_York",
    )
    found, _ = ics.read(named, date(2026, 12, 1), date(2026, 12, 31), KARACHI)
    assert found[0].start == "2026-12-10T14:00:00Z"


def test_cancelled_events_and_events_outside_the_window_are_left_out():
    data = feed(
        "UID:a@x\nDTSTART:20261210T090000Z\nSTATUS:CANCELLED\nSUMMARY:Cancelled",
        "UID:b@x\nDTSTART:20270510T090000Z\nSUMMARY:Far away",
        "UID:c@x\nDTSTART:20261211T090000Z\nSUMMARY:Kept",
    )
    found, _ = ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert [item.title for item in found] == ["Kept"]


def test_outside_text_is_bounded_plain_text():
    long_title = "x" * 1000
    data = feed(
        f"UID:a@x\nDTSTART:20261210T090000Z\nSUMMARY:{long_title}\nLOCATION:Room\\n 1\n"
        "DESCRIPTION:line one\\nline two"
    )
    found, _ = ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert len(found[0].title) == ics.TITLE_CHARS
    assert found[0].location == "Room 1"
    assert found[0].notes == "line one\nline two"


def test_a_series_too_costly_to_expand_is_left_out_and_the_rest_read_quickly():
    data = feed(
        "UID:flood@x\nDTSTART:20261201T000000Z\nDURATION:PT1S\nRRULE:FREQ=SECONDLY\nSUMMARY:Flood",
        "UID:minutes@x\nDTSTART:20200101T000000Z\nDURATION:PT1S\nRRULE:FREQ=MINUTELY\nSUMMARY:M",
        "UID:old@x\nDTSTART:19000101T000000Z\nDURATION:PT1S\nRRULE:FREQ=HOURLY\nSUMMARY:Old",
        "UID:birthday@x\nDTSTART;VALUE=DATE:19500105\nRRULE:FREQ=YEARLY\nSUMMARY:Birthday",
        "UID:daily@x\nDTSTART:19000101T090000Z\nDURATION:PT1H\nRRULE:FREQ=DAILY\nSUMMARY:Daily",
    )
    started = time.perf_counter()
    found, skipped = ics.read(data, date(2026, 12, 1), date(2027, 2, 7), KARACHI)
    assert time.perf_counter() - started < 10
    assert skipped == 3
    titles = {item.title for item in found}
    assert titles == {"Birthday", "Daily"}
    assert len([item for item in found if item.title == "Daily"]) == 68


def test_a_broken_event_is_left_out_and_the_rest_read():
    data = feed(
        "UID:good@x\nDTSTART:20261203T090000Z\nDURATION:PT1H\nSUMMARY:Good",
        "UID:start@x\nDTSTART:garbage\nSUMMARY:Bad start",
        "UID:step@x\nDTSTART:20261203T090000Z\nRRULE:FREQ=DAILY;INTERVAL=99999999999999999999\n"
        "SUMMARY:Bad step",
        "UID:until@x\nDTSTART:20261203T090000Z\nRRULE:FREQ=DAILY;UNTIL=zzz\nSUMMARY:Bad until",
    )
    found, skipped = ics.read(data, date(2026, 12, 1), date(2027, 2, 7), KARACHI)
    assert [item.title for item in found] == ["Good"]
    assert skipped == 3


def test_one_source_keeps_at_most_its_bound(monkeypatch):
    monkeypatch.setattr(ics, "MAX_OCCURRENCES", 5)
    data = feed("UID:d@x\nDTSTART:20261201T090000Z\nDURATION:PT1H\nRRULE:FREQ=DAILY\nSUMMARY:D")
    found, _ = ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert [item.start[:10] for item in found] == [f"2026-12-0{day}" for day in range(1, 6)]


@pytest.mark.parametrize(
    "data", [b"", b"hello", b"<html>not a calendar</html>", b"BEGIN:VEVENT\r\n"]
)
def test_anything_else_is_refused_without_echoing_it(data):
    with pytest.raises(ics.IcsError) as refused:
        ics.read(data, date(2026, 12, 1), date(2027, 1, 31), KARACHI)
    assert "html" not in str(refused.value) and "hello" not in str(refused.value)


def test_an_event_written_reads_back_the_same():
    start = datetime(2026, 12, 9, 15, 0, tzinfo=KARACHI)
    end = datetime(2026, 12, 9, 16, 0, tzinfo=KARACHI)
    data = ics.event("one@mizan", "Meet Ali; bring notes, please", start, end)
    found, _ = ics.read(data, date(2026, 12, 1), date(2026, 12, 31), UTC_ZONE)
    assert [(item.uid, item.title, item.start, item.end) for item in found] == [
        (
            "one@mizan",
            "Meet Ali; bring notes, please",
            "2026-12-09T10:00:00Z",
            "2026-12-09T11:00:00Z",
        )
    ]


def test_the_window_is_a_week_back_and_sixty_days_ahead():
    assert ics.window(date(2026, 12, 8)) == (date(2026, 12, 1), date(2027, 2, 7))
