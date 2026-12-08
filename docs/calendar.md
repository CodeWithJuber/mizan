# Calendar and to-dos

A person's own calendars, MIZAN's calendar and their to-dos on one page, Automations →
**Calendar** (`/automations/calendar`), and three agent tools. Each day shows its Hijri
date under the Gregorian one and, when the person has set a place, the prayer times as
quiet blocks. `backend/taqwim/` (taqwim = calendar; not `calendar/`, which would shadow
Python's own module, D-0075), `backend/skills/builtin/taqwim_calendar.py`,
`frontend/src/pages/CalendarPage.tsx`.

## Sources

| Kind | What MIZAN does | Writes |
|------|-----------------|--------|
| **ICS feed** (`ics`) | Reads an iCalendar file from an `https://` or `webcal://` address (Google's "secret address in iCal format", Outlook's published calendar, a school or masjid feed) | Never: read-only |
| **CalDAV calendar** (`caldav`) | Reads one calendar collection with a time-range `REPORT` (Fastmail, iCloud with an app password, Nextcloud, Radicale…) | Only an event the person allowed (below) |
| **MIZAN's calendar** (`local`) | Events MIZAN added for the person, kept on the server | Only an event the person allowed; deleted from the page |

At most **5** sources per person (409 beyond). A source is read once when it is added
and kept only if that read works, so an address that cannot be read is never saved.

### What is fetched

- **Only https to a public address**, through `net_guard` (`docs/connectors.md`): each
  request is checked by a hook as it is made and again by the pinned transport as it
  connects, so a name cannot pass the check with a public address and connect to a
  private one (DNS rebinding). No proxy or `.netrc` is read from the environment. A
  username or password written into the address is refused: they have their own fields.
- **Bounded:** 15 s and 5 MB per call (`remote.SECONDS`, `remote.MAX_BYTES`).
- **Redirects:** an ICS feed's are followed at most 3 times, each new address checked
  like the first (plain http or a private address is refused). A CalDAV redirect is
  refused, since the request carries the person's password.
- **CalDAV** through MIZAN's own small client (`remote.CalDav`, D-0071), not the
  `caldav` package, whose HTTP session resolves names itself: `REPORT` calendar-query
  with a time range at Depth 1, basic auth. The answer is read by expat with a
  document type declaration refused by the parser itself, in whatever encoding the
  answer is written, so no entity is ever declared or expanded.
- **An address an HTTP client cannot parse** (`https://0177.0.0.1/`, fullwidth digits)
  is refused as not a valid web address, without repeating it.
- **The days read:** 7 days back to 60 days ahead of today (`ics.window`). Recurring
  events (RRULE, RDATE, EXDATE and moved instances) are expanded within that window by
  recurring-ical-events (LGPL-3.0-or-later, imported unmodified, listed in `NOTICE`,
  D-0072) after icalendar 7 parses the file. A series that would cost too much to
  expand (`FREQ=SECONDLY`, minute by minute, hourly since decades) is left out before
  anything is expanded and counted beside the source, as is an event whose start or
  rule cannot be read (`DTSTART:garbage`, an `INTERVAL` of twenty digits); one source
  keeps at most 2,000 occurrences. A floating time (no zone) is read in the person's
  place's zone.
- **Read apart from the server** (`taqwim/reader.py`, D-0078): no estimate made before
  expanding catches every costly rule (one no day satisfies, `BYMONTH=2;BYMONTHDAY=30`,
  sends the expansion on to the year 9999: about 3 s of CPU per event, from a few
  bytes). So a feed, and a CalDAV answer with all its events, is expanded by a fresh
  Python process (`python -E -B -m taqwim.reader`, no environment but `PATH`) that
  limits itself to 10 s of CPU, 1 GiB of address space (Linux) and no file writes
  before it reads anything, and is killed after 20 s of wall time; the server only
  waits on its pipe (and parses a CalDAV answer's XML off the event loop). At most 2
  readers run at once and one per person, so one person's feeds never take every slot;
  a read that waits 30 s for its slot is refused with "try again in a minute". Past a bound, the read fails with "too large
  or too complex" and the source keeps the events it had. A read of more than 10,000
  events is refused before any process starts.
- **One source never breaks the others:** a read that fails in a way MIZAN did not
  foresee keeps that source's events and shows "MIZAN could not read this calendar"
  beside it (only the error's type is logged: a message may hold the address).
- **When:** on demand, never by a background loop (D-0073). Reading the calendar
  (the page or `calendar_read`) reads a source again once 30 minutes have passed since
  it was last read, or when the day has changed. An ICS feed is asked with
  `If-None-Match`/`If-Modified-Since`; a 304 keeps what was read. **Read again** on the
  page forces it. A read that fails keeps the events last read and shows the error
  beside the source.

### What is stored

One SQLite file per person, `$MIZAN_DATA_DIR/private/<sha256(owner)>/calendar.sqlite3`
(`secure_delete` on):

- the source's kind, name and **host** (the only part of the address ever shown or
  returned), its last read, error and the number of events left out;
- the **address, sealed** with the connectors key (`connectors/secrets.py`): a private
  feed's address is its secret. A CalDAV username and password are sealed together and
  **never returned or logged**; errors never hold the address, the password or the
  server's answer;
- the occurrences read for the window: title (≤ 300 characters), place (≤ 300) and notes
  (≤ 2,000) as plain text with control characters removed, start and end (UTC for a
  timed event; dates, end exclusive, for an all-day one);
- MIZAN's own events (at most 5,000) and the person's to-dos (at most 1,000).

**Removing a source** (`DELETE /api/calendar/sources/{id}`, or **Remove** on the page)
erases its sealed address and password and every event read from it in the same
transaction; the answer says how many events were erased.

## Writes are asked first

`calendar_add_event` and `todo_add` are in `approvals.ALWAYS_ASK` (D-0074): asked in
every permission mode, never covered by "Always", **held** for the person when the run
is unattended (a watcher, a schedule), refused when there is no one to ask. Each call
is a Sakk receipt (`held`, `declined`, `done` or `error`).

- `calendar_add_event` with no `source_id` adds to **MIZAN's calendar** (D-0077), so the
  approval card always names where the event goes; with a CalDAV source's id it is
  written there (`PUT <uid>.ics` with `If-None-Match: *`, so an existing event is never
  overwritten) and cached; an ICS feed is refused as read-only. An event lasts at most
  14 days; a date alone is an all-day event.
- `todo_add` adds a to-do (title, notes, due date or date and time, reminder).
- `calendar_read` is a read (`READ_ONLY_TOOLS`): never asked.

All three are found through `mizan_discover_tools`, never pinned into a chat's tools.

### Outside text

An event's title, place and notes come from whoever wrote the feed. `calendar_read` is
in Amanah's untrusted tools (`tadbir/amanah.py`, `docs/amanah.md`): every string in its
result is scanned and fenced as data, and an instruction found in it is neutralised and
taints the run, so any change the model then chooses waits for the person. No event
text becomes a tool's argument on its own: the two writing tools are always shown to
the person with their exact parameters before they run.

## To-dos

`GET /api/todos?done=&limit=&offset=` (at most 200 a page, open first by due time),
`POST /api/todos`, `PATCH /api/todos/{id}`, `DELETE /api/todos/{id}`. The page's own
add and tick are the person's actions and need no approval; the agent's `todo_add` does.

`due` is a date (`2026-12-20`) or a moment with its offset (`2026-12-20T10:00:00+05:00`).
**Remind** makes a Muraqabah reminder (`docs/muraqabah.md`, trigger `once`, priority
`always`) titled "To-do due" that holds **only the to-do's title**: at the due time, or
at 09:00 in the person's zone for a date alone. It is held during salah like every
notice, moves when the due time changes (and fires at the new time even if the old one
had fired), and goes when the to-do is done, deleted or loses its due date. A reminder time already past is refused.

A to-do keeps one reminder id for its whole life (D-0079): a reminder that fired, or was
turned off, is made again under the same id when it is wanted again. So:

- **Done**, reminder turned off, or due date cleared: what still waits is dropped (a
  notice held during salah is not delivered after it); a reminder already posted to the
  Muraqabah chat stays there.
- **Deleted**: the reminder, its notices and the chat messages it posted go, taken out
  of the person's own Muraqabah chat before the to-do is removed. If that cannot be
  done the to-do stays and the answer is `503`; deleting again finishes the job.
  Copies already sent to Telegram, WhatsApp or a phone cannot be called back.

## Prayer holds and Hijri dates

- **Prayer holds** are Muraqabah's quiet windows (`muraqabah.quiet_windows`: 5 minutes
  before each adhan to 20 after; Friday's Dhuhr is Jumu'ah, 30 before to 60 after),
  computed on the server by adhanpy for the person's place, method and Asr school.
  They are shown, not stored. **With no place set, none is shown**, and the page links
  to **Set your place** (Automations → Watchers).
- **Hijri dates** are Umm al-Qura (the calendar of Saudi Arabia), computed by hijridate
  through `tadbir/waqt.py`, the same as MIZAN's date answers. The page says so under the
  calendar: where a month begins with a local sighting of the moon, the date may differ
  by a day. A day outside hijridate's Umm al-Qura table (before 1 August 1924 or after 16 November
  2077, that is 1343–1500 AH) has none.

## The page

A week (desktop default) or a two-week agenda (phone default), the to-do list and the
sources beside it. Times are shown in the browser's zone with wall-clock positions, so
a day on which the clocks change keeps 09:00 at 09:00; an all-day event is a date
wherever the person is. Overlapping events sit side by side. The view is MIZAN's own
(`features/calendar/logic.ts`, `Intl.DateTimeFormat`), no calendar library: 7.2 kB
gzipped against 72–89 kB for Schedule-X or FullCalendar (D-0076), budgeted at 10 kB in
`frontend/.size-limit.json`.

## API

| Route | |
|-------|---|
| `GET /api/calendar/sources` | Your sources (`{sources, limit}`), each with `host`, never the address |
| `POST /api/calendar/sources` | `{kind, url, name?, username?, password?}` → 201; read once first |
| `POST /api/calendar/sources/{id}/refresh` | Read it again now |
| `DELETE /api/calendar/sources/{id}` | Remove it and erase its events (`events_erased`) |
| `GET /api/calendar/events?from=&to=&tz=` | Events of `[from, to)` (≤ 90 days; default a week from today) with `days` (Hijri date, prayer holds), `place`, `covered` (the window read) and `hijri_method` |
| `DELETE /api/calendar/events/{id}` | Delete one of MIZAN's own events |
| `GET`/`POST /api/todos`, `PATCH`/`DELETE /api/todos/{id}` | To-dos (above) |

Every route is the signed-in person's own: another person's source, event or to-do is
404. An unwritable data directory answers 503 "Calendar storage is unavailable".
