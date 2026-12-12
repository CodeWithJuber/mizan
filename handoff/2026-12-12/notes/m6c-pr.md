## What and why

M6c of the work inspired by Odysseus. The concepts are rebuilt the MIZAN way, and no code is copied. It adds **Calendar and to-dos**: each person can see their calendars and to-dos together in one week or agenda, with each day's Hijri date and, once they have set a place, the prayer times held free (`docs/calendar.md`, Automations → Calendar).

- **Sources** (`backend/taqwim/`): up to 5 per person.
  - **ICS feeds** (`https://` or `webcal://`) are read-only.
  - **CalDAV calendars** go through MIZAN's own small client (`remote.CalDav`): a time-range `REPORT`, and `PUT` with `If-None-Match: *`. The `caldav` package is not used because it opens its own HTTP session, which resolves names itself and reads proxy settings and `.netrc`, so its requests could not be held to a checked, pinned address (D-0071).
  - **Every fetch goes through `net_guard`:** https only, public addresses only, pinned against DNS rebinding. An ICS redirect is re-checked, at most 3 times; a CalDAV redirect is refused. Each fetch is bounded to 15 s and 5 MB.
  - **Secrets.** The address and any CalDAV password are sealed with the connectors key, and only the host is ever shown.
  - **Storage and refresh.** Events are kept per person in `private/<sha256(owner)>/calendar.sqlite3` (`secure_delete`), and removing a source erases its events. A source is read when it is added, then again on demand once 30 minutes have passed, never by a background loop. An ICS re-read is conditional, using the feed's ETag and Last-Modified (D-0073).
- **Recurrences.** icalendar 7.3 parses the feed and recurring-ical-events 3.8.2 expands its repeats (LGPL-3.0-or-later, imported unmodified, listed in `NOTICE`; D-0072).
- **A feed cannot hold the server** (`taqwim/reader.py`, D-0078).
  - **The danger.** A rule no day satisfies, such as `FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30`, sends the expansion library on to the year 9999: about 3 s of CPU per event. The review measured 53 s for a 2 KB feed. No estimate made before expanding can catch every such rule.
  - **The answer: every feed is expanded in a fresh Python process.** It is started as `python -E -B -m taqwim.reader` with only `PATH` in its environment. It limits itself to 10 s of CPU, 1 GiB of address space and no file writes, and is killed after 20 s.
  - At most 2 readers run at once, and one per person, so one person's feeds can never take every slot. A read waits at most 30 s for a slot and then says to try again in a minute.
  - A read of more than 10,000 events is refused before any process starts.
- **Odd input fails plainly.**
  - A CalDAV answer is read by expat with any document type declaration refused by the parser itself, in any encoding (UTF-16 and UTF-32 included), off the event loop.
  - An event whose start or rule cannot be read is left out and counted ("left out" on the page).
  - One calendar failing never breaks the others.
  - An address the HTTP client cannot parse is refused without echoing it.
- **To-dos:** title, due date or time, notes and done, at `/api/todos*`.
  - **Remind** makes a Muraqabah `once` watcher (priority `always`) titled "To-do due", holding only the to-do's title.
  - It fires at the due time, or at 09:00 where the person is for a date alone, and is held during salah like every notice.
  - It moves with the due time and goes when the to-do is done, deleted or loses its date. A reminder time already past is refused.
- **Days:** each day's Umm al-Qura date (`tadbir/waqt.py`), with the method stated. When the person has set a place, Muraqabah's quiet windows show as prayer holds; with no place, there are none, and the page links to where to set one.
- **Agent tools,** found through `mizan_discover_tools` and never pinned:
  - `calendar_read` is a read whose event text Amanah treats as outside text.
  - `calendar_add_event` and `todo_add` are in `approvals.ALWAYS_ASK`: asked in every mode, held when unattended, each with a Sakk receipt (D-0074).
  - An event that names no calendar goes to MIZAN's own local calendar, never to a CalDAV calendar by default (D-0077).
- **The page** (`pages/CalendarPage.tsx`, `features/calendar/logic.ts`): MIZAN's own week grid on wide screens and an agenda on a phone, with no calendar library. It is 7.3 kB gzipped, against 72–89 kB for Schedule-X or FullCalendar (D-0076).
- **`net_guard`: a security fix for every pinned fetch.** It now refuses an IPv6 address carrying a non-public IPv4 through NAT64 (`64:ff9b::/96`) or IPv4 translation (`::ffff:0:0:0/96`). It also refuses every local-use NAT64 (`64:ff9b:1::/48`) and IPv4-compatible (`::/96`) address. On a network that routes NAT64, `64:ff9b::a00:7` reaches 10.0.0.7. The Inbox's mail hosts are covered too, since `public_address` is the same rule.

### Merged with main (Inbox, Writing)

- **Decisions renumbered.** The branch's decisions are now D-0071 to D-0078. Main already used D-0047 to D-0054, for Writing. Every reference the branch added was updated.
- **One `once` trigger.**
  - Inbox (#61) and Calendar both added a Muraqabah `once` trigger. The merged one keeps the Inbox's shipped rules:
    - not offered as a watcher kind of its own;
    - a time naming no zone is read as UTC;
    - described as "once at … UTC";
    - never fires again after it fired;
    - a past time is refused.
  - Two assertions in the Calendar's own test changed to match: a zone-less time, and the description's wording.
  - One new behaviour, test first: a `once` watcher given a new moment (`Store.update` with a new trigger) is a new reminder, so a to-do whose reminder fired and whose due time is then moved later is reminded again. Under the Inbox's "fired, never again" rule it would have stayed silent.
- **Regenerated:** the API reference (437 routes) and CLAUDE.md's route count.
- **A test made stable.** A Calendar test built a login into a parametrized URL at run time, so its id differed between xdist workers. It now has a fixed id.

### Review

- **The independent security review said BLOCK** (`m6c-review`):
  1. The unbounded RRULE expansion above.
  2. The DTD refusal could be bypassed with UTF-16.
  3. One broken event made a whole source fail.
  4. `httpx2.InvalidURL` escaped as a 500.
  5. NAT64 addresses counted as public.
  6. Reminders: a note.
- **Findings 1 to 5 were fixed test-first** (`a8df71d`).
- **The re-review said ALLOW,** with two should-fix items, both fixed (`0f31bef`):
  - the reader slots were first come, first served with no wait bound, so now there is one reader per person and a 30 s wait;
  - a redirect to an unparseable address, and an XML encoding no codec knows, now fail plainly.
- **Finding 6 is left as documented,** because each item is small and bounded:
  - a spent `once` watcher keeps its title and one of the 30 watcher slots until its to-do is done or deleted;
  - the watchers database has no `secure_delete`;
  - a reminder that already went out stays in the Muraqabah chat after its to-do is deleted.

## How it was checked

On the merged tree:

- **Lint and types:**
  - `ruff check backend/ tests/ scripts/` passes, and `ruff format --check backend/ nlp/ tests/` (647 files) passes;
  - `PYTHONPATH=backend:. mypy backend/` finds no issues in 371 files.
- **pytest** on the Calendar, Muraqabah, Inbox, Writing, connector, approvals, API reference and tool catalog suites (`-n 2`): 396 passed, and the same with `MIZAN_DATA_DIR=/proc/mizan-nope`.
- **Frontend:**
  - `npm run typecheck`;
  - `npm run lint` (colour ratchet 1526 of 1526);
  - `npm test` (333 passed);
  - `npm run build`;
  - `npm run size` (Calendar 7.3 of 10 kB);
  - Playwright `calendar.spec.ts` and `writing.spec.ts` on desktop and phone, against the merged mock server.
- **The reviewer's probes, re-run after the fixes:**
  - 20 impossible rules: refused at 10 s, and the server kept answering;
  - 20,000 events: refused before reading;
  - a DOCTYPE in UTF-16: refused;
  - a source that turns bad: the others keep working.
- **ForgeKit and secrets:** `forge precommit`; `forge verify --base origin/main` PASS; the generic-rule secret scan over the range finds nothing.

## Checklist

- [x] The tests, lint and typecheck pass locally.
- [x] A change in behaviour updates its document under `docs/`: `calendar.md`, `muraqabah.md`, `api-reference.md`.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution. Test credentials are made at run time.
- [x] New third-party code or data is listed with its licence (`NOTICE`: recurring-ical-events and x-wr-timezone, LGPL-3.0-or-later).
- [x] I have signed the CLA.
- [x] If an AI tool wrote part of this, the description says which: written with Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
