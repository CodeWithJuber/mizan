"""Taqwim: a person's calendars, MIZAN's own calendar and their to-dos (docs/calendar.md).

The routes in ``api/main.py`` and the agent tools in ``skills/builtin/taqwim_calendar.py``
both come here; every function takes the owner first and touches only that person's
file (``store.py``). Errors are :class:`CalendarError`, whose message is safe to show
and whose ``status`` is the HTTP status the routes answer with.

A source is read for the days around today (``ics.window``) when it is added, and
again on demand once :data:`REFRESH_SECONDS` have passed (an ICS feed conditionally,
with its ETag and Last-Modified); a failed read keeps the events last read and says
why beside the source (D-0073).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import sqlite3
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from datetime import time as clock_time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from automation import muraqabah
from connectors import secrets as sealed
from tadbir import waqt

from . import ics, reader, remote, store

logger = logging.getLogger("mizan.taqwim")

MAX_SOURCES = store.MAX_SOURCES
REFRESH_SECONDS = 30 * 60
MAX_DAYS = 90  # of one events request
EVENT_DAYS = 14  # the longest event MIZAN adds
NAME_CHARS = 80
UNREADABLE = "MIZAN could not read this calendar"
NOTES_CHARS = 4000
REMINDER_HOUR = 9  # a to-do due on a day is recalled at 09:00 where the person is
REMINDER_TITLE = "To-do due"
LOCAL_NAME = "MIZAN"
HIJRI_METHOD = (
    "Umm al-Qura (the calendar of Saudi Arabia), computed by hijridate. Where a month "
    "begins with a local sighting of the moon, the date may differ by a day."
)
# An all-day event is a date wherever the person is: its cache keys are widened by
# the largest UTC offsets, then read exactly in the zone asked for.
_DAY_SLACK = timedelta(hours=14)


class CalendarError(Exception):
    """A request MIZAN refuses; ``message`` is safe to show the person."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _clock() -> float:
    """Seconds for the refresh interval (replaced in tests)."""
    return time.time()


def _today() -> date:
    return datetime.now(UTC).date()


# ── Time zones and moments ─────────────────────────────────────────────


def zone_named(name: str) -> ZoneInfo:
    text = str(name or "").strip()
    try:
        if not text or len(text) > 64:
            raise ValueError(text)
        return ZoneInfo(text)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise CalendarError("Unknown time zone; use a name such as Asia/Karachi") from None


def place(owner: str) -> muraqabah.Place | None:
    """The person's place from Muraqabah (Automations → Watchers), if they set one."""
    try:
        return muraqabah.default_store().place(owner)
    except (OSError, sqlite3.Error, TypeError, ValueError):
        logger.warning("Muraqabah's place could not be read")
        return None


def person_zone(owner: str, tz: str | ZoneInfo | None = None) -> ZoneInfo:
    """The zone asked for, else the person's place's, else UTC."""
    if isinstance(tz, ZoneInfo):
        return tz
    if tz:
        return zone_named(tz)
    found = place(owner)
    return found.zone if found else ZoneInfo("UTC")


def parse_moment(
    text: Any, zone: ZoneInfo, field: str, *, naive_ok: bool = False
) -> tuple[datetime, bool]:
    """(the moment, whether it was a date alone). A date alone is its midnight in
    ``zone``; a time needs its offset unless ``naive_ok`` (then it is read in zone)."""
    value = str(text or "").strip()
    try:
        if len(value) == 10:
            day = date.fromisoformat(value)
            return datetime.combine(day, clock_time(), zone), True
        moment = datetime.fromisoformat(value)
    except ValueError:
        raise CalendarError(
            f"{field} is not a date (YYYY-MM-DD) or a date and time (YYYY-MM-DDTHH:MM+05:00)"
        ) from None
    if moment.tzinfo is None:
        if not naive_ok:
            raise CalendarError(
                f"Give {field} with its time zone, such as 2026-12-20T10:00:00+05:00"
            )
        moment = moment.replace(tzinfo=zone)
    return moment, False


def range_of(
    owner: str, start: str | None, end: str | None, tz: str | None, *, naive_ok: bool = False
) -> tuple[datetime, datetime, ZoneInfo]:
    """A checked [start, end) of at most MAX_DAYS; a week from today when none is given."""
    zone = person_zone(owner, tz)
    if start:
        first, _ = parse_moment(start, zone, "from", naive_ok=naive_ok)
    else:
        first = datetime.combine(datetime.now(zone).date(), clock_time(), zone)
    last = parse_moment(end, zone, "to", naive_ok=naive_ok)[0] if end else first + timedelta(days=7)
    if last <= first:
        raise CalendarError("to must be after from")
    if last - first > timedelta(days=MAX_DAYS):
        raise CalendarError(f"A request may cover at most {MAX_DAYS} days")
    return first, last, zone


def _keys(start: str, end: str, all_day: bool) -> tuple[str, str]:
    """UTC text keys an occurrence is found by (widened for an all-day one)."""
    if not all_day:
        return start, end
    first = datetime.combine(date.fromisoformat(start), clock_time(), UTC) - _DAY_SLACK
    last = datetime.combine(date.fromisoformat(end), clock_time(), UTC) + _DAY_SLACK
    return ics.utc_text(first), ics.utc_text(last)


def _keyed(occurrence: ics.Occurrence) -> dict:
    data = occurrence.to_dict()
    data["start_key"], data["end_key"] = _keys(occurrence.start, occurrence.end, occurrence.all_day)
    return data


def _span(row: dict, zone: ZoneInfo) -> tuple[datetime, datetime]:
    if row["all_day"]:
        return (
            datetime.combine(date.fromisoformat(row["start"]), clock_time(), zone),
            datetime.combine(date.fromisoformat(row["end"]), clock_time(), zone),
        )
    return datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"])


# ── Sources ─────────────────────────────────────────────────────────────


def _unsealed_address(row: dict) -> str:
    address = sealed.unseal(row["url"])
    if not isinstance(address, str) or not address:
        raise remote.FetchError(
            "MIZAN cannot open this calendar's saved address (the server's key changed); "
            "remove it and add it again"
        )
    return address


def _caldav(row: dict, address: str) -> remote.CalDav:
    secret = sealed.unseal(row.get("secret") or "")
    if not isinstance(secret, dict) or not secret.get("username"):
        raise remote.FetchError(
            "MIZAN cannot open this calendar's saved password (the server's key changed); "
            "remove it and add it again"
        )
    return remote.CalDav(address, str(secret["username"]), str(secret.get("password", "")))


async def _read(
    row: dict, start: date, end: date, zone: ZoneInfo, *, conditional: bool, owner: str
) -> tuple[list[dict] | None, int, dict]:
    """(occurrences, or None when the feed did not change; left out; validators)."""
    address = _unsealed_address(row)
    if row["kind"] == "caldav":
        found, skipped = await _caldav(row, address).events(start, end, zone, owner=owner)
        return [_keyed(item) for item in found], skipped, {}
    if conditional:
        fetched = await remote.fetch_ics(
            address, etag=row.get("etag", ""), last_modified=row.get("last_modified", "")
        )
    else:
        fetched = await remote.fetch_ics(address)
    if fetched.status == "not_modified":
        return None, int(row.get("skipped") or 0), {}
    found, skipped = await reader.read_one(fetched.body, start, end, zone, owner=owner)
    validators = {"etag": fetched.etag, "last_modified": fetched.last_modified}
    return [_keyed(item) for item in found], skipped, validators


async def _refresh(owner: str, row: dict, *, force: bool = False) -> None:
    """Read a source again when it is stale (or forced); a failure keeps its events."""
    today = _today()
    anchor = today.isoformat()
    fresh = row["anchor"] == anchor and _clock() - float(row["checked"] or 0) < REFRESH_SECONDS
    if fresh and not force:
        return
    start, end = ics.window(today)
    zone = person_zone(owner)
    try:
        # A 304 keeps what was read for today's window only; another day reads it all.
        found, skipped, validators = await _read(
            row, start, end, zone, conditional=row["anchor"] == anchor, owner=owner
        )
    except (remote.FetchError, ics.IcsError) as exc:
        message = exc.message if isinstance(exc, remote.FetchError) else str(exc)
        await asyncio.to_thread(store.mark, owner, row["id"], checked=_clock(), error=message)
        return
    except Exception as exc:  # noqa: BLE001 - one source must never break the others' events
        # The type only: a message may hold the address, and a feed's address is its secret.
        logger.error("Reading a calendar source failed: %s", type(exc).__name__)
        await asyncio.to_thread(store.mark, owner, row["id"], checked=_clock(), error=UNREADABLE)
        return
    status: dict[str, Any] = {
        "checked": _clock(), "refreshed": store.now_text(), "error": "", "skipped": skipped,
        "anchor": anchor, **validators,
    }  # fmt: skip
    await asyncio.to_thread(store.mark, owner, row["id"], found, **status)


async def add_source(
    owner: str, *, kind: str, url: str, name: str = "", username: str = "", password: str = ""
) -> dict:
    """Read a calendar once and keep it; nothing is kept when it cannot be read."""
    kind = str(kind or "").strip().lower()
    if kind not in ("ics", "caldav"):
        raise CalendarError("A calendar is an ICS feed (ics) or a CalDAV calendar (caldav)")
    try:
        address = remote.https_url(url)
    except remote.FetchError as exc:
        raise CalendarError(exc.message) from None
    username, word = str(username or "").strip(), str(password or "")
    if kind == "caldav" and (not username or not word):
        raise CalendarError("A CalDAV calendar needs its username and password")
    if len(username) > 200 or len(word) > 1000:
        raise CalendarError("The username or password is too long")
    if await asyncio.to_thread(store.source_count, owner) >= MAX_SOURCES:
        raise CalendarError(f"You can add at most {MAX_SOURCES} calendars; remove one first", 409)
    today = _today()
    host = remote.host_of(address)
    row: dict[str, Any] = {
        "kind": kind,
        "name": ics.clean(name, NAME_CHARS) or host,
        "host": host,
        "url": sealed.seal(address),
        "anchor": today.isoformat(),
    }
    if kind == "caldav":
        row["secret"] = sealed.seal({"username": username, "password": word})
    start, end = ics.window(today)
    try:
        found, skipped, validators = await _read(
            row, start, end, person_zone(owner), conditional=False, owner=owner
        )
    except remote.FetchError as exc:
        raise CalendarError(exc.message) from None
    except ics.IcsError as exc:
        raise CalendarError(str(exc)) from None
    row.update(validators, checked=_clock(), refreshed=store.now_text(), skipped=skipped)
    try:
        return await asyncio.to_thread(store.add_source, owner, row, found or [])
    except store.SourceLimit:
        raise CalendarError(
            f"You can add at most {MAX_SOURCES} calendars; remove one first", 409
        ) from None


async def refresh_source(owner: str, source_id: str) -> dict | None:
    row = await asyncio.to_thread(store.source_row, owner, source_id)
    if row is None:
        return None
    await _refresh(owner, row, force=True)
    return await asyncio.to_thread(store.public_source, owner, source_id)


def sources(owner: str) -> dict:
    return {"sources": store.sources(owner), "limit": MAX_SOURCES}


async def remove_source(owner: str, source_id: str) -> dict | None:
    erased = await asyncio.to_thread(store.remove_source, owner, str(source_id)[:64])
    return None if erased is None else {"removed": True, "events_erased": erased}


# ── Events ──────────────────────────────────────────────────────────────


def _event(row: dict, *, kind: str, source: str, source_id: str, event_id: str) -> dict:
    return {
        "id": event_id,
        "kind": kind,
        "source": source,
        "source_id": source_id,
        "uid": row["uid"],
        "title": row["title"],
        "start": row["start"],
        "end": row["end"],
        "all_day": bool(row["all_day"]),
        "location": row.get("location", ""),
        "notes": row.get("notes", ""),
    }


def _cached_event(row: dict) -> dict:
    digest = hashlib.sha256(f"{row['source_id']}\n{row['uid']}\n{row['start']}".encode())
    return _event(
        row, kind=row["kind"], source=row["source"], source_id=row["source_id"],
        event_id=digest.hexdigest()[:16],
    )  # fmt: skip


def _local_event(row: dict) -> dict:
    return _event(row, kind="local", source=LOCAL_NAME, source_id="local", event_id=row["id"])


def _day(day: date, where: muraqabah.Place | None) -> dict:
    try:
        hijri = waqt.to_hijri(day)
        hijri_day: dict | None = {
            "day": hijri.day, "month": hijri.month, "year": hijri.year,
            "month_name": waqt.MONTHS[hijri.month - 1], "text": waqt.hijri_text(hijri),
        }  # fmt: skip
    except waqt.OutOfRange:
        hijri_day = None
    prayers: list[dict] = []
    if where is not None:
        try:
            prayers = [
                {"name": name, "start": ics.utc_text(start), "end": ics.utc_text(end)}
                for name, start, end in muraqabah.quiet_windows(where, day)
            ]
        except Exception:  # noqa: BLE001 - a place adhanpy cannot compute: no holds shown
            logger.warning("Prayer times could not be computed for a calendar day")
    return {"date": day.isoformat(), "hijri": hijri_day, "prayers": prayers}


def days(
    start: datetime, end: datetime, zone: ZoneInfo, where: muraqabah.Place | None
) -> list[dict]:
    found: list[dict] = []
    day = start.astimezone(zone).date()
    while datetime.combine(day, clock_time(), zone) < end and len(found) <= MAX_DAYS:
        found.append(_day(day, where))
        day += timedelta(days=1)
    return found


async def events(
    owner: str, start: datetime, end: datetime, tz: str | ZoneInfo | None = None
) -> dict:
    """Every event of [start, end) from the person's calendars and MIZAN's own, with
    each day's Hijri date and, where the person set a place, its prayer holds."""
    zone = person_zone(owner, tz)
    rows = await asyncio.to_thread(store.source_rows, owner)
    await asyncio.gather(*(_refresh(owner, row) for row in rows))
    low = ics.utc_text(start - _DAY_SLACK)
    high = ics.utc_text(end + _DAY_SLACK)
    cached = await asyncio.to_thread(store.occurrences, owner, low, high)
    local = await asyncio.to_thread(store.local_events, owner, low, high)
    found: list[tuple[datetime, dict]] = []
    for row, shown in [(row, _cached_event(row)) for row in cached] + [
        (row, _local_event(row)) for row in local
    ]:
        first, last = _span(row, zone)
        if first < end and (last > start or first >= start):
            found.append((first, shown))
    found.sort(key=lambda pair: (pair[0], not pair[1]["all_day"], pair[1]["title"]))
    where = place(owner)
    window_start, window_end = ics.window(_today())
    return {
        "from": ics.utc_text(start),
        "to": ics.utc_text(end),
        "tz": zone.key,
        "events": [shown for _first, shown in found],
        "sources": await asyncio.to_thread(store.sources, owner),
        "covered": {"from": window_start.isoformat(), "to": window_end.isoformat()},
        "days": days(start, end, zone, where),
        "place": {"label": where.label, "tz": where.tz} if where else None,
        "hijri_method": HIJRI_METHOD,
    }


def _event_times(start: str, end: str | None, zone: ZoneInfo) -> tuple[Any, Any, bool]:
    """(start, end, all day): two dates (end exclusive) or two moments."""
    first, first_is_date = parse_moment(start, zone, "start", naive_ok=True)
    if not end:
        last, last_is_date = (
            (first + timedelta(days=1), True)
            if first_is_date
            else (first + timedelta(hours=1), False)
        )
    else:
        last, last_is_date = parse_moment(end, zone, "end", naive_ok=True)
    if first_is_date != last_is_date:
        raise CalendarError("start and end must both be dates, or both dates with times")
    if first_is_date and last <= first:
        last = first + timedelta(days=1)  # a one-day event given as the same date twice
    if last <= first:
        raise CalendarError("end must be after start")
    if last - first > timedelta(days=EVENT_DAYS):
        raise CalendarError(f"An event MIZAN adds may last at most {EVENT_DAYS} days")
    if first_is_date:
        return first.date(), last.date(), True
    return first.astimezone(UTC), last.astimezone(UTC), False


async def add_event(
    owner: str, *, title: str, start: str, end: str | None = None,
    source_id: str | None = None, tz: str | None = None,
) -> dict:  # fmt: skip
    """Add one event: to the person's CalDAV calendar named by ``source_id``, else to
    MIZAN's own calendar. Callers ask the person first (the agent tool always asks)."""
    title = ics.clean(title, ics.TITLE_CHARS)
    if not title:
        raise CalendarError("Give the event a title")
    zone = person_zone(owner, tz)
    first, last, all_day = _event_times(start, end, zone)
    start_text = first.isoformat() if all_day else ics.utc_text(first)
    end_text = last.isoformat() if all_day else ics.utc_text(last)
    start_key, end_key = _keys(start_text, end_text, all_day)
    uid = f"{uuid.uuid4().hex}@mizan"
    occurrence = {
        "uid": uid, "start": start_text, "end": end_text, "all_day": all_day, "title": title,
        "location": "", "notes": "", "start_key": start_key, "end_key": end_key,
    }  # fmt: skip
    target = str(source_id or "").strip()
    if target and target != "local":
        row = await asyncio.to_thread(store.source_row, owner, target[:64])
        if row is None:
            raise CalendarError("No such calendar", 404)
        if row["kind"] != "caldav":
            raise CalendarError(
                "That calendar is a read-only ICS feed; MIZAN cannot add events to it"
            )
        try:
            server = _caldav(row, _unsealed_address(row))
            await server.add(uid, ics.event(uid, title, first, last))
        except remote.FetchError as exc:
            raise CalendarError(exc.message, 502) from None
        await asyncio.to_thread(store.add_occurrence, owner, row["id"], occurrence)
        shown = dict(occurrence, source=row["name"], kind="caldav", source_id=row["id"])
        return {"calendar": row["name"], "event": _cached_event(shown)}
    try:
        kept = await asyncio.to_thread(store.add_local, owner, occurrence)
    except store.SourceLimit:
        raise CalendarError(
            f"MIZAN's calendar holds at most {store.MAX_LOCAL_EVENTS} events", 409
        ) from None
    return {"calendar": LOCAL_NAME, "event": _local_event(kept)}


async def remove_local_event(owner: str, event_id: str) -> bool:
    return await asyncio.to_thread(store.remove_local, owner, str(event_id)[:64])


# ── To-dos ──────────────────────────────────────────────────────────────


def _due(
    value: Any, zone: ZoneInfo, *, naive_ok: bool
) -> tuple[str | None, str | None, str | None]:
    """(due as shown, "date" or "time", the key to-dos are ordered by)."""
    if value is None or not str(value).strip():
        return None, None, None
    moment, is_date = parse_moment(value, zone, "due", naive_ok=naive_ok)
    if is_date:
        return moment.date().isoformat(), "date", ics.utc_text(moment)
    text = ics.utc_text(moment)
    return text, "time", text


def _reminder_at(due: str, kind: str, zone: ZoneInfo) -> datetime:
    if kind == "date":
        moment = datetime.combine(date.fromisoformat(due), clock_time(REMINDER_HOUR), zone)
    else:
        moment = datetime.fromisoformat(due)
    return moment.astimezone(UTC)


def _watch(owner: str, title: str, moment: datetime, watcher_id: str | None) -> str:
    """A Muraqabah reminder holding only the to-do's title: its id.

    A to-do keeps one reminder id for life (D-0079): a reminder that fired or was
    cancelled is made again under it, so deleting the to-do later finds every
    message its reminders posted.
    """
    watchers = muraqabah.default_store()
    trigger = {"kind": "once", "at": ics.utc_text(moment)}
    if watcher_id and watchers.update(
        owner, watcher_id, trigger=trigger, task=muraqabah.REMIND + title
    ):
        return watcher_id
    try:
        made = watchers.add(
            owner, REMINDER_TITLE, trigger, muraqabah.REMIND + title, "always",
            watcher_id=watcher_id or None,
        )  # fmt: skip
    except ValueError as exc:
        raise CalendarError(str(exc)) from None
    return str(made["id"])


def _unwatch(owner: str, watcher_id: str | None) -> None:
    """The reminder is no longer wanted: what still waits goes, what it posted stays."""
    if watcher_id:
        muraqabah.default_store().cancel(owner, watcher_id)


def _erase_reminder(owner: str, watcher_id: str | None) -> None:
    """The to-do is going: its reminder, its notices and the messages they posted go."""
    if watcher_id:
        muraqabah.default_store().erase(owner, watcher_id)


def _todo(row: dict) -> dict:
    return {
        key: row.get(key)
        for key in ("id", "title", "notes", "due", "due_kind", "tz", "done", "remind",
                    "reminder_at", "created", "updated")
    }  # fmt: skip


def _title(value: Any) -> str:
    title = ics.clean(value, ics.TITLE_CHARS)
    if not title:
        raise CalendarError("Give the to-do a title")
    return title


def add_todo(
    owner: str, *, title: str, notes: str = "", due: Any = None, remind: bool = False,
    tz: str | None = None, naive_ok: bool = False,
) -> dict:  # fmt: skip
    title = _title(title)
    zone = person_zone(owner, tz)
    due_text, due_kind, due_sort = _due(due, zone, naive_ok=naive_ok)
    if store.todo_count(owner) >= store.MAX_TODOS:
        raise CalendarError(f"You can keep at most {store.MAX_TODOS} to-dos", 409)
    values: dict[str, Any] = {
        "title": title, "notes": ics.clean(notes, NOTES_CHARS), "due": due_text,
        "due_kind": due_kind, "due_sort": due_sort, "tz": zone.key, "remind": 0,
    }  # fmt: skip
    if remind:
        if due_text is None or due_kind is None:
            raise CalendarError("A reminder needs a due date or time")
        moment = _reminder_at(due_text, due_kind, zone)
        if moment <= datetime.now(UTC):
            raise CalendarError("That reminder time has passed")
        values.update(
            remind=1,
            reminder_at=ics.utc_text(moment),
            watcher_id=_watch(owner, title, moment, None),
        )
    try:
        return _todo(store.add_todo(owner, values))
    except BaseException:
        try:
            _erase_reminder(owner, values.get("watcher_id"))
        except Exception:  # noqa: BLE001 - the save's own error is what the caller sees
            logger.warning("A reminder made for an unsaved to-do was not removed")
        raise


def update_todo(owner: str, todo_id: str, changes: dict) -> dict | None:
    """Change a to-do; its reminder moves with its due time and goes once it is done."""
    current = store.todo(owner, str(todo_id)[:64])
    if current is None:
        return None
    values: dict[str, Any] = {}
    if "title" in changes:
        values["title"] = _title(changes["title"])
    if "notes" in changes:
        values["notes"] = ics.clean(changes["notes"], NOTES_CHARS)
    zone = zone_named(changes["tz"]) if changes.get("tz") else zone_named(current["tz"])
    values["tz"] = zone.key
    if "due" in changes:
        values["due"], values["due_kind"], values["due_sort"] = _due(
            changes["due"], zone, naive_ok=False
        )
    elif changes.get("tz") and current["due_kind"] == "date":
        values["due_sort"] = _due(current["due"], zone, naive_ok=False)[2]
    if "done" in changes:
        values["done"] = 1 if changes["done"] else 0
    merged = {**current, **values}
    remind = bool(changes["remind"]) if "remind" in changes else bool(current["remind"])
    if remind and not merged["due"]:
        if changes.get("remind"):
            raise CalendarError("A reminder needs a due date or time")
        remind = False  # the due date was cleared: nothing to recall
    values["remind"] = 1 if remind else 0
    moment = _reminder_at(merged["due"], merged["due_kind"], zone) if remind else None
    values["reminder_at"] = ics.utc_text(moment) if moment else None
    asked = changes.get("remind") or "due" in changes
    if moment and moment <= datetime.now(UTC) and asked and not merged["done"]:
        raise CalendarError("That reminder time has passed")
    title = str(values.get("title", current["title"]))
    if moment and moment > datetime.now(UTC) and not merged["done"]:
        values["watcher_id"] = _watch(owner, title, moment, current.get("watcher_id"))
    else:
        # The id stays with the to-do (D-0079): a later delete still finds what it posted.
        _unwatch(owner, current.get("watcher_id"))
    found = store.update_todo(owner, current["id"], values)
    return _todo(found) if found else None


def remove_todo(owner: str, todo_id: str) -> dict | None:
    """Delete a to-do and its reminder, the messages it posted included.

    The reminder goes first: if that fails the to-do stays, so the delete can be
    tried again (as removing an Inbox account does).
    """
    current = store.todo(owner, str(todo_id)[:64])
    if current is None:
        return None
    _erase_reminder(owner, current.get("watcher_id"))
    if store.remove_todo(owner, current["id"]) is None:
        return None
    return {"removed": True}


def list_todos(owner: str, done: bool | None = None, limit: int = 50, offset: int = 0) -> dict:
    limit = max(1, min(200, int(limit)))
    offset = max(0, int(offset))
    rows, total = store.todos(owner, done=done, limit=limit, offset=offset)
    return {"todos": [_todo(row) for row in rows], "total": total, "limit": limit, "offset": offset}
