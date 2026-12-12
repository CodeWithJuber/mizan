# M6c: libraries checked by the lead on 8 Dec 2026 (this file overrides the brief's "Libraries" section)

## Python (PyPI JSON, 8 Dec 2026)
- icalendar 7.3.2: BSD-2-Clause, released 2026-11-20. Needs only python-dateutil, tzdata and typing-extensions. **Use it** to parse and write iCalendar.
- recurring-ical-events 3.8.2: LGPL-3.0-or-later, released 2026-04-30. Needs icalendar <8,>=6.1, python-dateutil, tzdata and x-wr-timezone.
  - It is the standard way to expand RRULE/RDATE/EXDATE in a time window. First check whether icalendar 7.3.2 can expand recurrences itself; if it cannot, use this.
  - LGPL-3.0-or-later as an imported, unmodified library is compatible with MIZAN's AGPL-3.0-or-later. List it with its licence wherever the repo lists third-party licences (NOTICE / REUSE / LICENSES, as other dependencies are).
- caldav 3.7.0: GPL-3.0-or-later OR Apache-2.0, released 2026-10-29. **Do not use it.**
  - Its DAVClient builds its own niquests Session in `__init__` (davclient.py ~191). niquests does its own DNS resolution, honours HTTP(S)_PROXY / ALL_PROXY and `.netrc`, and there is no hook that routes every request through `net_guard`'s pinned transport. That breaks the brief's SSRF requirement (no internal address after a DNS rebind).
  - It would also add six new packages: niquests, lxml, dnspython, pyyaml, calendaring-config and icalendar-searcher.
  - **Instead:** write a small CalDAV client over httpx through `net_guard`, for one calendar collection URL the person pastes (v1 needs no discovery):
    - `REPORT` with a `calendar-query` and `time-range` (Depth: 1) to read;
    - `PUT <uid>.ics` with `If-None-Match: *` to create an event;
    - basic auth from the sealed password;
    - https only, redirects refused or re-checked.

    Record this with `forge decide`.
- hijridate is already a dependency (pyproject `hijridate>=2.6.0,<3`), used in `backend/tadbir/waqt.py`. Reuse waqt's conversion for the Hijri day labels; do not add another Hijri library. adhanpy is already there for prayer times (Muraqabah).

## Calendar view (npm, 8 Dec 2026). The frontend has no date library yet (no date-fns/dayjs/luxon in package.json).
- **FullCalendar 7:** `@fullcalendar/core` and `@fullcalendar/react` 7.1.5, MIT, Nov 2026. The React adapter's peer is `temporal-polyfill ^1.0.7`. The view packages (`daygrid`, `timegrid`, `list`) on npm are still 6.1.22, so check in their package.json how v7 ships its views before relying on it. It is heavy and would need lazy-loading on the route.
- **Schedule-X 4:** `@schedule-x/calendar` 4.9.2, MIT, Nov 2026, but `@schedule-x/react` 4.1.0 was last changed in Jan 2026. It depends on **preact** and `@preact/signals` plus `temporal-polyfill` 0.3.2, which brings a second UI runtime into a React app.
- **A plain view of your own:**
  - week grid on desktop, agenda list on a phone, and a simple month grid;
  - built with `Intl.DateTimeFormat` plus date-fns 4.4.0 (MIT, May 2026) and its `@date-fns/tz` for time zones (check its version and licence);
  - display only, with no drag or drop needed in v1.
- **Choose with evidence:** measure each candidate's route-chunk size with `npm run size` / the build output, check the phone layout, and record the pick and the numbers with `forge decide`.
  - The lead's expectation is that the plain view wins on size and runtime count. Prove or disprove it; don't assume it.
