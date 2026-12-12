# M6c report: Calendar (ICS, CalDAV), to-dos, prayer holds, Hijri day labels

Worktree `/home/user/wt/mizan-calendar`, branch `ccr-7b6d230e-z77qst-calendar`, from `origin/main` at
`a18b97f`. Nothing is pushed, merged or opened as a PR.

## Status: stopped before committing, on the brief's stop rule

The e2e check "a to-do is added with a reminder, ticked done and gone from the open list"
(`frontend/e2e/calendar.spec.ts:72`) failed with the same message, `locator.check: Clicking the
checkbox did not change its state`, on three runs. After runs 2 and 3 I changed the page and
thought each failure had a different cause. Run 4 failed with the same message, so I cannot
show those causes were really different. The rule says: if the same check fails twice for the
same reason, stop and report. So I stopped:

- I made no fourth change and ran no more e2e.
- I made no commits and did not run `forge precommit`.
- I did not run `forge handoff "M6c done"`, because M6c is not done.

Everything is in the worktree and still uncommitted: 23 changed files, and the new files listed
under "Files" below.

### What run 4 shows (evidence, `frontend/test-results/…-desktop/`)

- **Network, from the trace (`trace.zip`, `0-trace.network`):**
  - `POST /api/todos` 201 at 28.756Z
  - `PATCH /api/todos/t2` with body `{"done":true}`, 200 in 4 ms, at 28.837Z
  - `GET /api/todos?limit=100&done=false` at 28.848Z, 11 ms after the PATCH
- **Page at the failure (`error-context.md`):** the To-dos list holds only "Pay the electricity
  bill". "Renew passport" is gone, as the test expects.
- **Run log (`scratchpad/m6c/e2e.log`):** the same failure on mobile. The other 6 tests pass:
  - the week/agenda test on desktop and on phone, with axe
  - the no-place test on desktop and on phone
  - the smoke test, with `/automations/calendar`, on desktop and on phone

So the page did what the test asks: it sent the PATCH with `{done:true}` and removed the item
once the refetch came back. `check()` reads the box's state after its click. Against the mock,
which answers in about 4 ms, the item may already be gone, and its state can no longer be read
as checked. The test's later assertions (the PATCH body, the item gone) are the real
requirement.

**Proposed fix, not applied:** in the test, replace `await box.check()` with `await box.click()`.
Keep `expect((await done).postDataJSON()).toEqual({ done: true })` and the assertion that the
item is gone. The app code would not change. The page changes from runs 2 and 3 can stay:
- the optimistic tick (`setQueryData`)
- `<label htmlFor>` naming the box

This is a hypothesis backed by the trace, but not yet verified by a passing run. The lead
should decide whether to apply it.

### Someone else edited this worktree while I was checking it

`CalendarPage.tsx` changed after my last frontend gate run (10:28:19 UTC), and I did not change
it. The file times show what happened:

- **10:34:52:** `frontend/src/pages/CalendarPage.tsx` changed. The to-do code now has a
  `ticked` state (`setTicked(...)` in `change`) and awaits `queryClient.invalidateQueries` in
  its `finally`.
- **10:35:48:** `frontend/dist-e2e/` was rebuilt, which is a Playwright webServer build.
- **10:37:** a `vitest run` was running in `frontend/`.

I could not tell which session did this: the process had exited before I traced it. It may be
the lead, since the session's working directory moved to this worktree's `frontend/`.

I touched nothing after I saw it. So the gate results above and below describe the page
**before** that edit. Only the `forge verify` run overlapped the edit, which is why it reports
"the code changed while the tests ran".

## Gates (state now, each run once in this segment)

| Gate | Result | Evidence |
|---|---|---|
| `ruff check backend/ tests/ && ruff format --check backend/ tests/` | pass | "All checks passed!", "608 files already formatted" |
| `PYTHONPATH=backend:. mypy backend/` | pass | "Success: no issues found in 357 source files" |
| targeted pytest, normally | pass | 243 passed, 1 skipped (`scratchpad/m6c/pytest-normal.log`) |
| targeted pytest, `MIZAN_DATA_DIR=/proc/mizan-nope` | pass | 243 passed, 1 skipped (`scratchpad/m6c/pytest-nope.log`) |
| frontend `npm run typecheck && lint && test && build && size` | pass | see below (`scratchpad/m6c/fe-gates.log`, exit 0) |
| `forge verify`, fresh `MIZAN_DATA_DIR` | **NOT VERIFIED (INCOMPLETE), exit 1**, though every suite passed | `scratchpad/m6c/forge-verify.log` |
| Playwright e2e (calendar, smoke) | 6 of 8 pass, to-do test fails on both projects | `scratchpad/m6c/e2e.log` |

Notes on the gates:

- **Targeted pytest** covered these 11 files:
  - `test_taqwim_{ics,remote,calendar,tools}`
  - `test_approval_categories`, `test_unattended_approvals`, `test_dynamic_tool_catalog`
  - `test_muraqabah`, `test_api_reference`, `test_amanah`, `test_shahid`

  No backend or test Python file has changed since these runs (checked by mtime).
- **Frontend gates:**
  - tsc is clean.
  - oxlint: 157 warnings against a cap of 162, none in a calendar file. The colour ratchet is
    1526 of 1526.
  - Vitest: 34 files, 259 tests, 18 of them new in `features/calendar/logic.spec.ts`.
  - The build passes.
  - size-limit: every budget holds, and the Calendar page chunk is **7.24 kB** gzip against a
    budget of 10 kB.
- **e2e setup:** the pinned Chromium (1255) is missing here, so I ran e2e through a temporary,
    untracked `frontend/playwright.m6c.config.ts`. It imports the repo config and sets:
  - `executablePath: /opt/pw-browsers/chromium`
  - its own ports: mock 18765, preview 14173
  - `reuseExistingServer: false`

  The repo's `playwright.config.ts` is unchanged. Delete the temporary config and
  `frontend/test-results/` before committing. I kept both for now as evidence.
- **`forge verify`:**
  - Every suite passed: `pytest -q` (the full backend suite), `npm test` in `frontend/` and
    `npm test` in `vscode-extension/`. Packages 3/3 covered, 381 symbols checked.
  - The verdict was "NOT VERIFIED — INCOMPLETE: the code changed while the tests ran", because
    of the concurrent `CalendarPage.tsx` edit above. My own ruff and mypy run at the same time
    writes only ignored caches.
  - The full suite also writes `backend/.vault.key` and `data/mizan_owned.sqlite3` into the
    tree even with `MIZAN_DATA_DIR` set. Both are gitignored, and this is pre-existing
    behaviour, not M6c's.
  - Its "possible hallucination" list is noise: Python keywords and builtins, plus "Qura" and
    "Karachi" from the docs and tests.
  - It needs one rerun on a quiet tree once the other editor is done.

## What was built

**Backend: `backend/taqwim/`** (not `calendar/`, see D-0051)

- `ics.py`: icalendar 7.3.2 plus recurring-ical-events 3.8.2.
  - The window is 7 days back and 60 days ahead.
  - Cancelled events and series too costly to expand are left out.
  - Event text is bounded and plain.
- `remote.py`:
  - `fetch_ics`: conditional GET, `webcal://` read as https, 5 MB and 15 s limits, at most 3
    redirects, each one checked again.
  - `CalDav`: REPORT calendar-query and PUT with `If-None-Match: *`. It never follows a
    redirect, and refuses XML that has a DOCTYPE.
  - Both run on httpx2 with `net_guard`'s pinned transport.
- `store.py`: a per-person SQLite file at `private/<sha256(owner)>/calendar.sqlite3`, with
  `secure_delete`. The address and the CalDAV credentials are sealed with `connectors.secrets`.
- `service.py`:
  - sources: at most 5 each
  - refresh on demand after 30 minutes
  - the events window, with each day's Hijri date (`waqt.to_hijri`, Umm al-Qura) and the
    prayer holds from `muraqabah.quiet_windows`, only when the person has set a place
  - to-dos, and their reminders

**Tools: `skills/builtin/taqwim_calendar.py`**

- The tools are `calendar_read`, `calendar_add_event` and `todo_add`. They are found through
  `mizan_discover_tools` and never pinned.
- `approvals.ALWAYS_ASK` includes `calendar_add_event` and `todo_add`.
- `calendar_read` is in `READ_ONLY_TOOLS` and in Amanah's `_UNTRUSTED`.
- A wiring line is added in `agents/base.py`.

**Muraqabah:** a new `once` trigger kind for to-do reminders. The reminder holds only the title,
and a date-only to-do is reminded at 09:00 local time.

**API routes in `api/main.py`:**

- `GET` and `POST /api/calendar/sources`
- `POST /api/calendar/sources/{id}/refresh` and `DELETE /api/calendar/sources/{id}`
- `GET /api/calendar/events` and `DELETE /api/calendar/events/{id}`
- `GET` and `POST /api/todos`
- `PATCH` and `DELETE /api/todos/{id}`

`docs/api-reference.md` and `docs/openapi.json` are regenerated: 408 routes in 74 areas.

**Frontend:**

- `pages/CalendarPage.tsx` holds:
  - a week grid on desktop: overlapping events side by side, grey prayer holds with a longer
    Jumu'ah block, Hijri dates under the Gregorian ones
  - an agenda on the phone
  - an event detail panel, where an event in MIZAN's own calendar can be deleted and a feed's
    events are read-only
  - to-dos
  - calendar sources: add an ICS feed or a CalDAV calendar, refresh, remove
- `features/calendar/logic.ts` with its specs.
- The route `/automations/calendar` and its tab.
- e2e coverage: the mock in `mock-server.mjs`, `calendar.spec.ts`, and a smoke entry.

**Docs:**

- `docs/calendar.md` (new)
- `CLAUDE.md`, `README.md`, `CHANGELOG.md`
- `docs/muraqabah.md`, `docs/amanah.md`, `docs/agentic-coding.md`
- `NOTICE`, with a new LGPL section for recurring-ical-events and x-wr-timezone

**Dependencies:**

- added to `pyproject.toml` and `backend/requirements.txt`: icalendar 7.3.2, recurring-ical-events
  3.8.2 and x-wr-timezone 2.0.1
- no new frontend runtime package

## Decisions (`.forge/decisions.md`)

- **D-0047:** CalDAV goes through MIZAN's own small client over httpx2 with `net_guard`'s
  pinned transport, not the `caldav` 3.7.0 package. That package's niquests session resolves
  DNS itself and honours proxy env and `.netrc`, and it would add 6 packages.
- **D-0048:** recurring-ical-events 3.8.2 expands recurrences, because icalendar 7.3.2 has no
  expansion API. It is LGPL, imported unmodified, and listed in NOTICE.
- **D-0049:** an ICS source refreshes on demand at most every 30 minutes, conditionally, and
  never from a background loop. A failed refresh keeps the last events and shows the error.
- **D-0050:** `calendar_add_event` and `todo_add` are in `ALWAYS_ASK`. `calendar_read` is
  read-only and Amanah treats its text as untrusted.
- **D-0051:** the package is `backend/taqwim/`. With `PYTHONPATH=backend`, a `calendar` package
  would shadow the standard library's `calendar`.
- **D-0052:** the view is MIZAN's own week and agenda built on `Intl.DateTimeFormat`, with no
  calendar library. Measured on 8 Dec 2026, gzip of minified JS:

  | Option | JS | CSS | New packages |
  |---|---|---|---|
  | MIZAN's own (CalendarPage route chunk) | 7.2 kB (23.0 kB raw) | none | 0 |
  | FullCalendar 7.1.5 (core + react) | 89.4 kB | 3.8 kB | 6 |
  | Schedule-X 4.9.2 | 71.8 kB | 5.6 kB | 8 |
  | date-fns 4.4.0 + @date-fns/tz 1.5.0 helpers | +7.5 kB | none | 2 (not needed) |

- **D-0053:** `calendar_add_event` with no `source_id` writes to MIZAN's own local calendar.
  A CalDAV write needs the calendar's id named, and an ICS feed is refused.

## Security items and their tests

- **SSRF:** `tests/test_taqwim_remote.py`
  - `test_only_https_to_a_public_address_is_fetched`
  - `test_a_redirect_is_checked_again_and_private_or_plain_http_is_refused`
  - `test_a_public_redirect_is_followed_a_few_times_only`
  - `test_the_real_transport_refuses_a_name_that_rebinds_to_a_private_address`
  - `test_pinned_transport_is_the_one_used_by_default`
  - `test_caldav_is_https_to_a_public_address_only`
  - `test_caldav_never_follows_a_redirect_with_the_password`
  - also `test_a_feed_over_five_megabytes_is_refused`, `test_a_slow_feed_is_given_up_on` and
    `test_caldav_refuses_xml_with_a_doctype`
- **Credentials:**
  - `test_taqwim_calendar.py::test_a_caldav_password_is_sealed_and_never_returned`
  - `test_a_feed_is_added_read_and_shown_without_its_address`
  - `test_taqwim_remote.py::test_only_the_host_of_an_address_is_ever_shown`
  - `test_caldav_errors_say_what_happened_without_the_secret`
  - `test_an_error_answer_names_its_status_only`

  Test credentials are built at run time, for example with `secrets.token_urlsafe`.
- **Writes:** `tests/test_taqwim_tools.py`
  - `test_writes_ask_in_every_mode_and_reading_never_does`
  - `test_with_no_one_to_ask_a_write_changes_nothing`
  - `test_an_unattended_run_holds_a_write_for_its_owner`
  - `test_an_allowed_write_adds_to_the_local_calendar_with_a_receipt` (a Sakk receipt)
  - `test_a_caldav_write_happens_only_after_allow`
  - `test_an_ics_feed_is_never_written_to`
  - `test_todo_add_adds_a_todo_after_allow`
  - `test_taqwim_remote.py::test_caldav_creates_an_event_only_where_none_has_its_name`
- **Outside text:**
  - `test_taqwim_tools.py::test_calendar_read_gives_the_persons_own_events_as_outside_text`:
    the text is fenced and Amanah-scanned.
  - `test_taqwim_ics.py::test_outside_text_is_bounded_plain_text`
  - Event text reaches no tool's arguments on its own: `calendar_read` is a read tool, and a
    write needs the person's approval of the exact parameters.
  - Reading calendar text does not by itself taint a run. Only an Amanah finding taints it, as
    with every untrusted tool, and `docs/calendar.md` says so.
- **Ownership:** alice and bob in `test_taqwim_calendar.py`:
  - `test_a_feed_is_added_read_and_shown_without_its_address`: bob sees no sources and no
    events, and cannot delete or refresh alice's source.
  - `test_todos_are_validated_paginated_and_private`
  - `test_a_local_event_is_shown_and_removed_by_its_owner_only`
  - `test_deleting_a_source_erases_its_cached_events`: `remove_source("bob", …)` returns None.
  - The place in the prayer test is checked per person.
- **Erasure:** `test_taqwim_calendar.py::test_deleting_a_source_erases_its_cached_events`. The
  store uses `secure_delete`.
- **Data dir:** `test_an_unwritable_data_directory_is_a_clear_503`, and the whole targeted
  suite passes again with `/proc/mizan-nope`.

## To finish (for the lead or a resumed builder)

1. Agree who owns the worktree now: someone edited `CalendarPage.tsx` at 10:34:52. Then decide
   on the e2e fix above (`check()` to `click()` in `calendar.spec.ts:90`), which may now be
   replaced by that edit's `ticked` state. Then rerun:

   ```
   cd frontend && npx playwright test -c playwright.m6c.config.ts e2e/calendar.spec.ts e2e/smoke.spec.ts -g "calendar|Hijri|to-do|no place|every main page"
   ```

2. Delete `frontend/playwright.m6c.config.ts` and `frontend/test-results/`.
3. Rerun all five frontend gates, because the page and spec changed, then `forge verify` with a
   fresh `MIZAN_DATA_DIR` on a quiet tree.
4. Run `forge precommit`, then make two commits, staging specific files, each with the two
   trailer lines:
   - `feat(calendar): ICS and CalDAV sources, to-dos, prayer holds and Hijri days`: the backend,
     tests, dependencies, NOTICE, API docs, the docs, CHANGELOG, CLAUDE.md, README and
     `.forge/decisions.md`.
   - `feat(frontend): calendar page with week and agenda views`: CalendarPage,
     `features/calendar`, the router, `utils/muraqabah.ts`, `.size-limit.json` and the e2e mock,
     spec and smoke files.
5. Run `forge docs sync`, then `forge handoff "M6c done" --next "review + PR"`.

## Open items

- `docs/architecture.md` and `docs/diagrams/` do not show Taqwim yet. The diagram sources cite
  lines at a pinned commit, so they are better updated after the merge.
- The web page has no form to add an event. Only the always-asked `calendar_add_event` tool adds
  one, from a chat. You can remove events (MIZAN's own) and sources from the page.
- No live CalDAV server was used. CalDAV is tested against an `httpx2` mock transport and a
  rebinding check on the real pinned transport.

## Candidate lessons (for the main session to decide; learned in this run)

- `frontend/test-results/` is not in `.gitignore`. A local e2e run leaves traces that `git add`
  of a directory would pick up.
- `frontend/playwright.config.ts` hardcodes its ports and the pinned Chromium build. To run e2e
  beside another builder, or where Chromium 1255 is missing, you need a separate config that
  imports it, as here.
- Playwright `check()` on a list item that disappears once ticked races a fast mock. Assert the
  request and the item's removal instead of the box's state. This is a hypothesis from run 4's
  trace, not yet confirmed by a passing run.

## Files

New files:

- `backend/taqwim/__init__.py`, `ics.py`, `remote.py`, `store.py`, `service.py`
- `backend/skills/builtin/taqwim_calendar.py`
- `tests/test_taqwim_ics.py`, `test_taqwim_remote.py`, `test_taqwim_calendar.py`,
  `test_taqwim_tools.py`
- `docs/calendar.md`
- `frontend/src/pages/CalendarPage.tsx`
- `frontend/src/features/calendar/logic.ts` and `logic.spec.ts`
- `frontend/e2e/calendar.spec.ts`
- temporary: `frontend/playwright.m6c.config.ts`

Changed files: see `git diff --stat` in the worktree (23 files, +1424 −11).
