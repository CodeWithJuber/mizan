"""iCalendar (RFC 5545) read into a window of occurrences, and one event written.

icalendar 7 parses; it has no occurrence expansion, so recurring-ical-events
expands RRULE/RDATE/EXDATE and moved instances (RECURRENCE-ID) within the window,
after x-wr-timezone has applied a calendar-wide ``X-WR-TIMEZONE``. A floating time
(no zone) is read in the person's own zone. Every timed occurrence is kept in UTC;
an all-day one keeps its dates (the end exclusive, as iCalendar has it).

A feed is outside text and may be hostile: a series whose expansion would cost too
much (``FREQ=SECONDLY``, a minute-by-minute rule, an hourly one begun decades ago)
is left out before anything is expanded, as is an event whose start or rule cannot be
read, and one source keeps at most :data:`MAX_OCCURRENCES` occurrences. No estimate
catches every costly rule, so the server reads a feed through :mod:`taqwim.reader`,
in a process bounded in CPU, memory and time.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

MAX_OCCURRENCES = 2000  # of one source, in one window
SERIES_OCCURRENCES = 2000  # a series estimated to repeat more often in the window is left out
SERIES_STEPS = 500_000  # rule steps from a series' first start to the window's end
TOTAL_STEPS = 2_000_000  # of every series in one feed
TITLE_CHARS = 300
PLACE_CHARS = 300
NOTES_CHARS = 2000
DAYS_BEFORE = 7
DAYS_AFTER = 60

# The shortest period of each frequency, so the estimate is never too low.
_PERIOD_SECONDS = {
    "SECONDLY": 1,
    "MINUTELY": 60,
    "HOURLY": 3600,
    "DAILY": 86400,
    "WEEKLY": 7 * 86400,
    "MONTHLY": 28 * 86400,
    "YEARLY": 365 * 86400,
}
_EXPANDING = ("BYMONTH", "BYWEEKNO", "BYYEARDAY", "BYMONTHDAY", "BYDAY", "BYHOUR",
              "BYMINUTE", "BYSECOND")  # fmt: skip
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class IcsError(ValueError):
    """The bytes are not an iCalendar file MIZAN can read."""


@dataclass(frozen=True)
class Occurrence:
    uid: str
    start: str  # UTC ISO ("…Z") for a timed event, YYYY-MM-DD for an all-day one
    end: str
    all_day: bool
    title: str
    location: str
    notes: str

    def to_dict(self) -> dict:
        return asdict(self)


def window(today: date) -> tuple[date, date]:
    """The days read from every source: a week back, sixty days ahead (end exclusive)."""
    return today - timedelta(days=DAYS_BEFORE), today + timedelta(days=DAYS_AFTER + 1)


def clean(value: Any, limit: int) -> str:
    """Outside text as one bounded line of plain text (notes keep their lines)."""
    text = _CONTROL.sub(" ", str(value or ""))
    if limit <= PLACE_CHARS:
        text = " ".join(text.split())
    return text.strip()[:limit]


def utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rules(component: Any) -> list[Any]:
    found = component.get("RRULE")
    if found is None:
        return []
    return list(found) if isinstance(found, list) else [found]


def _first_day(component: Any) -> date | None:
    try:
        value = component.get("DTSTART").dt
    except AttributeError:
        return None
    return value.date() if isinstance(value, datetime) else value


def series_cost(component: Any, start: date, end: date) -> tuple[int, int]:
    """(occurrences in the window, rule steps from its first start) a recurring
    event may cost, both over-estimated; (0, 0) for one that does not repeat."""
    first = _first_day(component)
    occurrences = steps = 0
    for rule in _rules(component):
        freq = (rule.get("FREQ") or [""])[0]
        period = _PERIOD_SECONDS.get(str(freq).upper())
        if period is None:
            continue  # recurring-ical-events skips a rule it cannot read
        try:
            interval = max(1, int((rule.get("INTERVAL") or [1])[0]))
        except (TypeError, ValueError):
            interval = 1
        spread = math.prod(max(1, len(rule.get(part) or [])) for part in _EXPANDING)
        span = (end - start).days * 86400
        occurrences += (span // (period * interval) + 1) * spread
        if first is not None:
            since = max(0, (end - first).days) * 86400
            steps += (since // (period * interval) + 1) * spread
    return occurrences, steps


def _drop_costly(calendar: Any, start: date, end: date) -> int:
    """Leave out every series too costly to expand (and its moved instances), and every
    event whose start or rule cannot be read (icalendar reads a property only when it
    is used, so a broken one raises here rather than when the file is parsed)."""
    series: set[str] = set()  # a costly series goes with its moved instances (same UID)
    broken: set[int] = set()  # a broken event goes alone
    total = 0
    for component in calendar.walk("VEVENT"):
        uid = str(component.get("UID", ""))
        try:
            occurrences, steps = series_cost(component, start, end)
        except Exception:  # noqa: BLE001 - outside text: any broken property is the same
            broken.add(id(component))
            continue
        if not occurrences:
            continue
        if occurrences > SERIES_OCCURRENCES or steps > SERIES_STEPS or total + steps > TOTAL_STEPS:
            if uid:
                series.add(uid)
            else:
                broken.add(id(component))
        else:
            total += steps
    if series or broken:
        calendar.subcomponents = [
            item
            for item in calendar.subcomponents
            if not (
                item.name == "VEVENT" and (id(item) in broken or str(item.get("UID", "")) in series)
            )
        ]
    return len(series) + len(broken)


def _moment(value: date | datetime, zone: ZoneInfo) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=zone)
    return datetime(value.year, value.month, value.day, tzinfo=zone)


def _occurrence(component: Any, zone: ZoneInfo) -> tuple[datetime, Occurrence] | None:
    if str(component.get("STATUS", "")).upper() == "CANCELLED":
        return None
    try:
        start = component.get("DTSTART").dt
    except AttributeError:
        return None
    try:
        end = component.get("DTEND").dt
    except AttributeError:
        end = None
    all_day = not isinstance(start, datetime)
    if all_day:
        if isinstance(end, datetime) or end is None or end <= start:
            end = start + timedelta(days=1)
        start_text, end_text = start.isoformat(), end.isoformat()
    else:
        start = _moment(start, zone)
        end = _moment(end, zone) if isinstance(end, datetime) else start
        if end < start:
            end = start
        start_text, end_text = utc_text(start), utc_text(end)
    uid = (
        clean(component.get("UID", ""), 300)
        or hashlib.sha256(f"{start_text}{component.get('SUMMARY', '')}".encode()).hexdigest()[:32]
    )
    return _moment(start, zone), Occurrence(
        uid=uid,
        start=start_text,
        end=end_text,
        all_day=all_day,
        title=clean(component.get("SUMMARY", ""), TITLE_CHARS) or "(no title)",
        location=clean(component.get("LOCATION", ""), PLACE_CHARS),
        notes=clean(component.get("DESCRIPTION", ""), NOTES_CHARS),
    )


def timed(
    data: bytes, start: date, end: date, zone: ZoneInfo
) -> tuple[list[tuple[datetime, Occurrence]], int]:
    """(each occurrence with its start, unsorted; events left out). An event that is
    too costly or cannot be read is left out and counted; only a file that is not an
    iCalendar at all is refused."""
    import icalendar
    import recurring_ical_events

    try:
        calendar = icalendar.Calendar.from_ical(data)
    except Exception as exc:  # noqa: BLE001 - any parse failure is the same answer
        raise IcsError("This is not an iCalendar (.ics) file MIZAN can read") from exc
    if calendar.name != "VCALENDAR":
        raise IcsError("This is not an iCalendar (.ics) file MIZAN can read")
    skipped = _drop_costly(calendar, start, end)
    try:
        found = recurring_ical_events.of(calendar, skip_bad_series=True).between(start, end)
    except Exception as exc:  # noqa: BLE001 - a feed the library cannot expand
        raise IcsError("MIZAN could not read the events in this calendar") from exc
    occurrences: list[tuple[datetime, Occurrence]] = []
    for component in found:
        try:
            item = _occurrence(component, zone)
        except Exception:  # noqa: BLE001 - one unreadable instance, not the whole feed
            skipped += 1
            continue
        if item is not None:
            occurrences.append(item)
    return occurrences, skipped


def read(data: bytes, start: date, end: date, zone: ZoneInfo) -> tuple[list[Occurrence], int]:
    """(occurrences that start before ``end`` and end after ``start``, events left out).

    This runs the expansion here, unbounded in time: the server reads a feed through
    :mod:`taqwim.reader`, which runs it in a process of its own."""
    occurrences, skipped = timed(data, start, end, zone)
    occurrences.sort(key=lambda pair: pair[0])
    return [occurrence for _when, occurrence in occurrences[:MAX_OCCURRENCES]], skipped


def event(uid: str, title: str, start: date | datetime, end: date | datetime) -> bytes:
    """One VEVENT in its own VCALENDAR, as a CalDAV server takes it."""
    import icalendar

    calendar = icalendar.Calendar()
    calendar.add("prodid", "-//MIZAN//Taqwim//EN")
    calendar.add("version", "2.0")
    item = icalendar.Event()
    item.add("uid", uid)
    item.add("dtstamp", datetime.now(UTC))
    item.add("dtstart", start.astimezone(UTC) if isinstance(start, datetime) else start)
    item.add("dtend", end.astimezone(UTC) if isinstance(end, datetime) else end)
    item.add("summary", clean(title, TITLE_CHARS))
    calendar.add_component(item)
    data: bytes = calendar.to_ical()
    return data
