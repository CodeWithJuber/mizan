# M6c brief: Calendar and personal to-dos (MIZAN)

Worktree: create `/home/user/wt/mizan-calendar` on branch `ccr-7b6d230e-z77qst-calendar` from the latest `origin/main`. Install any new npm packages into the worktree's own `frontend/`, so `package-lock.json` changes. Read `CLAUDE.md`, `AGENTS.md` and `DESIGN.md`. Do not push.

## ForgeKit loop (CLI v2.6.0)
- Run `forge substrate "<task>" --json` before editing.
- Record each choice with `forge decide "<decision> — <reason>"`: the calendar view library, the ICS refresh interval, write confirmation.
- Run `forge precommit` before each commit.
- `forge verify` must PASS (with `MIZAN_DATA_DIR` set to a fresh temp dir).
- Run `forge docs sync`.
- Finish with `forge handoff "M6c done" --next "review + PR"`.
- Never run `forge sync` or `forge doctor --fix`.

## Libraries (checked 7 Dec 2026; re-check versions before pinning)
- `caldav` 3.7.0: Apache-2.0 or GPL-3.0, choose Apache-2.0.
- `icalendar` 7.3.2: BSD-2.
- `hijridate`: check whether MIZAN already uses it for Hijri dates (grep `hijri`). If not, reuse what Muraqabah uses.

The calendar view is picked by the tech-selector rule: verify live (npm, GitHub health, licence) and name at least two candidates. Candidates:
- FullCalendar (MIT core): heavy, so lazy-load it;
- Schedule-X: check its licence and health;
- a plain week/agenda view of your own, with the date library MIZAN already has (grep `date-fns`/`dayjs` in `frontend/package.json`).

Prefer the smallest that does week, agenda and month on a phone. Record the pick with `forge decide`.

## Reuse
- **Secrets:** `connectors/secrets.py` `seal`/`unseal`, for CalDAV passwords.
- **Outbound HTTP:** `net_guard`, used by the ICS fetch and CalDAV. The address must be global and pinned, with no redirects to private addresses. Find how other outbound fetches use it.
- **Muraqabah:** `prayer_times`, `quiet_windows` and reminders (`backend/automation/muraqabah.py` ~231/248). These give the prayer holds and the to-do reminders.
- **Tools:** the approvals system. Writes ask the person, following the `tool_category` / `ALWAYS_ASK` pattern in `security/approvals.py` and how `workspace_pull_request` is always asked.
- **Tool catalogue:** new tools are found through `mizan_discover_tools`. Never pin them into every request (`tests/test_dynamic_tool_catalog.py`).

## Build (tests first)
1. **Sources.** Stored per person in `private/<sha256(owner)>/calendar.sqlite3`, at most 5 sources each.
   - **ICS URL:**
     - read-only, https only, fetched through `net_guard` with a 5 MB / 15 s bound;
     - refreshed every 30 minutes on demand, with ETag / If-Modified-Since;
     - parsed with icalendar, and recurring events expanded within a window of today −7 to +60 days (check how icalendar 7 expands RRULE, or whether `recurring-ical-events` is needed; check that library's licence and health first).
   - **CalDAV account:** URL, username and sealed password, https only and pinned.
     - Read events in the same window.
     - Write only through the confirmed path in step 3.
2. **Personal to-dos.** Title (≤ 300), optional due (date or datetime with timezone), notes (≤ 4,000), done, created and updated.
   - A due to-do can have a reminder, which creates a Muraqabah reminder holding only the title.
   - Routes for every user, owner-checked, paginated: `/api/calendar/sources*`, `/api/calendar/events?from=&to=` (merged from all sources, ≤ 90 days per request), `/api/todos*`.
   - Regenerate the API reference.
3. **Agent tools.**
   - `calendar_read {from, to}` is a read: it returns the person's events as data, Amanah-fenced, because event titles and notes are outside text.
   - `calendar_add_event {title, start, end, source_id?}` and `todo_add {title, due?}` are writes, so they ask the person in every permission mode, are held when unattended, and are refused with no approval context. Test all three modes.
   - A CalDAV write happens only after that approval, and a Sakk receipt is written.
   - Without a CalDAV source, `calendar_add_event` adds to a MIZAN-local calendar.
4. **Display.**
   - `/automations/calendar` shows the week view (default on desktop) and agenda (default on a phone), plus a to-do list beside it.
   - **Prayer times:** shown as quiet blocks from Muraqabah's own computation for the person's place. If no place is set, nothing is shown, with a "Set your place" link.
   - **Hijri dates:** shown under the Gregorian date in each day header. A Hijri date is a calculation, so label the method used.
   - Empty and error states, theme tokens (colour ratchet), keyboard access, and the mobile layout.
   - Vitest specs for the utils: event layout, the time-zone edges around DST, all-day events, and Hijri labels.
5. **Docs.**
   - `docs/calendar.md`: sources, what is fetched and stored, read-only ICS, write confirmation, prayer holds and the Hijri method.
   - CHANGELOG [Unreleased].
   - A Key Files line in CLAUDE.md.

## Security (an independent reviewer checks these)
- **SSRF:** `net_guard`, pinned, https only, no private address through redirects or rebinding. Test it.
- **Credentials:** sealed, never returned or logged.
- **Writes:** only after the person's approval, held when unattended, with receipts.
- **Outside text:** event text is fenced as data, and no event text reaches a tool's arguments on its own.
- **Ownership:** owner checks everywhere, tested with two users.
- **Erasure:** deleting a source erases its cached events.

## Gates
- `ruff check backend/ tests/ && ruff format --check backend/ tests/`
- `PYTHONPATH=backend:. mypy backend/` from the repo root
- Targeted pytest: new tests plus the approvals, dynamic catalogue, Muraqabah and api_reference tests, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`
- In frontend/: `npm run typecheck && npm run lint && npm test && npm run build && npm run size`
- `forge verify` PASS

## Commits and report
- Conventional commits ending with the two trailer lines:
  ```
  Co-Authored-By: (attribution trailer)
  Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
  ```
- No credential-shaped literals in tests: build them at run time.
- Stage specific files.
- Write `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6c-report.md`, then reply with its path and a 10-line summary.
