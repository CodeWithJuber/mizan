# M6c review (calendar, to-dos): security

Worktree /home/user/wt/review-m6c, `git diff a18b97f..HEAD`. Probes in scratchpad/probe/ (nothing written to the worktree).

## VERDICT: BLOCK

One blocking finding (CPU exhaustion from a tiny feed, which the "costly series left out" guard does not catch). Two should-fix findings bypass or break stated invariants.

## Findings

### 1. BLOCKING: an unsatisfiable RRULE makes parsing run for minutes, outside any time bound
`backend/taqwim/ics.py:100-142` (`series_cost`/`_drop_costly`), `backend/taqwim/service.py:207` (`asyncio.to_thread(ics.read…)`), `backend/taqwim/remote.py:224` (CalDAV: `ics.read` called synchronously).
- The estimate counts steps only from DTSTART to the window end, and treats a rule as cheap when that is small. A rule that never matches, e.g. `RRULE:FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30` with a recent DTSTART, passes the guard, and dateutil then scans to year 9999.
- Measured (`probe/res.py`, `probe/res2.py`): 1 such event = 2.9 s; 20 events (a 2 KB feed) = 53.4 s CPU; so the 5 MB cap allows hours. `FREQ=WEEKLY` with a 1970 DTSTART, same shape: 1.1 s each.
- The 15 s `asyncio.timeout` covers only the download. Parsing happens afterwards: in a thread for ICS (a thread cannot be cancelled, and pure-Python CPU work holds the GIL, so the whole server slows down); synchronously inside the event loop for CalDAV (`probe/loop.py`: `ics.read took 7.1` for 3 events inside `CalDav.events`, a coroutine), which freezes every request.
- Repro: any signed-in user POSTs `/api/calendar/sources` `{kind:"ics", url:<their own https feed with 20-40 VEVENTs of that RRULE>}`. Each add and each 30-minute refresh repeats it, 5 sources per user. A CalDAV server returning the same in `calendar-data` does it inside the event loop.
- Other measured costs inside the guard: 20,000 tiny recurring events (1.6 MB) = 17.5 s and 709 MB RSS; 40,000 plain events (2.5 MB) = 5.7 s / 282 MB; the `SERIES_*`/`TOTAL_STEPS` limits do not bound event count or wall time (`many_events`: 1.8 MB, 20.6 s, 890 MB).
- Fix direction: run the parse in a killable worker (subprocess with a CPU/wall limit and RLIMIT_AS), or bound it by a deadline; cap VEVENT count before expansion; treat a rule that has no occurrence in the first N steps as costly; never call `ics.read` on the loop in `remote.py`.
- The tests do not cover this case (no test for an unsatisfiable rule or an event-count bound).

### 2. should-fix: the DOCTYPE/ENTITY refusal is bypassed by non-UTF-8 XML
`backend/taqwim/remote.py:41,250`. The check is a byte regex for `<!DOCTYPE`/`<!ENTITY`. An answer in UTF-16 (BOM or declared) has no such ASCII bytes but expat parses it (`probe/xmlprobe2.py`: UTF-8 refused; the same document in UTF-16 PARSED, entity expanded to 3,000,000 chars from ~700 bytes). Expat 2.9.0 here caps the amplification (n=9 was refused by expat itself), and external entities are not loaded, so the damage is bounded; but "no DOCTYPE or entities" is false, and the expanded text also escapes the 5 MB bound and goes to `ics.read` (finding 1). On an image with expat < 2.4 this is a billion-laughs. Fix: refuse any body whose first bytes are not UTF-8/ASCII-compatible (or decode as UTF-8 strictly first), or use a parser that disallows DTDs (defusedxml is a new dependency; `XMLParser` with `forbid_dtd` via a custom expat handler is not).

### 3. should-fix: one malformed event breaks the whole source, and later every events request
`backend/taqwim/ics.py:199,204` (`_drop_costly` and `_occurrence` are outside the try; only the library call is wrapped). `DTSTART:garbage`, or `RRULE:...UNTIL=zzz`, or `INTERVAL=99999999999999999999` raises `icalendar BrokenCalendarProperty`, not `IcsError`. Callers catch only `FetchError`/`IcsError` (`service.py:226,271`, `main.py:7050` `_taqwim`):
- `POST /api/calendar/sources` answers 500 instead of a refusal (`probe/svc.py`).
- A feed that turns malformed after being added: once the source is 30 min stale, `service.events` (`gather` of `_refresh`) raises for EVERY call, so `/api/calendar/events` and `calendar_read` fail for all of that person's calendars until the source is removed (`probe/svc2.py`: "events RAISES BrokenCalendarProperty"). `calendar_read`'s `_call` also lets it escape.
- Fix: widen the `ics.read` try to cover `_drop_costly` and `_occurrence`, and catch per event; make `_refresh` catch `Exception` for a source and store the error.

### 4. should-fix: `httpx2.InvalidURL` escapes
`https://0177.0.0.1/` and `https://１２７.０.０.１/` pass `https_url`, then `fetch_ics` raises `InvalidURL` (not an `httpx2.HTTPError`), not `FetchError`: 500, and the message holds the address, which is logged by the unhandled-error path. Not an SSRF (never connects), but it echoes a feed address into error handling. Add `httpx2.InvalidURL` to `_guarded`.

### 5. note: NAT64 / IPv4-translated addresses count as public
`net_guard._public` (existing code, now reused): `64:ff9b::7f00:1` and `::ffff:0:127.0.0.1` pass `is_global` and the connect is attempted (`probe/ssrf.py` answers "could not reach", not "not on the public internet"). On a NAT64 network this reaches internal IPv4. Reject 64:ff9b::/96 and ::ffff:0:0/96 with a private embedded address.

### 6. note: reminders
- A spent `once` watcher stays (next_due None) until its to-do is deleted or done, holding the title and one of `MAX_WATCHERS = 30` slots (`muraqabah.py:458`).
- Watchers DB deletes are not `secure_delete`; a fired reminder also leaves a notice and a chat message with the title that deleting the to-do does not remove. The calendar file itself erases (checked: after `remove_source`, event text is not in the sqlite file).

## Checked and holding
1. SSRF: `probe/ssrf.py` over 26 forms: 127.0.0.1, ::1, ::ffff:127.0.0.1, ::ffff:7f00:1, decimal 2130706433, 0x7f000001, 127.1, localhost., 169.254.169.254, 2002:7f00:1::, 10/8 with port, 0.0.0.0, ::, fe80::1%25eth0, userinfo, `host#@127.0.0.1`, 100.64/10, 192.0.0.8, webcal://127.0.0.1: all refused (only items 4 and 5 above differ). The pinned backend re-resolves at connect (rebinding test exists and passes). ICS redirects re-checked (hook + `https_url`), max 3.
2. CalDAV never follows a redirect, and the Basic auth is sent only to the CalDAV URL (`probe/auth.py`: REPORT to cal.example carried `Basic`; a 307 to evil.example produced the "moved" error and NO second request; the PUT goes to `self.url + uid.ics`, same host; the ICS client has `auth None`). Your change `client.auth = login` is equivalent to the constructor argument here: httpx2 applies it per request and there is no redirect following.
3. Body size: counted on decoded bytes, so a gzip bomb stops at 5 MB (plus one chunk).
4. Credentials: address and password are sealed; `routes` return `store._source` (host only); raw sqlite shows the host but not the path/token; errors are fixed strings; no logger touches them; Sakk gets digests.
5. Ownership: second user gets None/404/empty for refresh, remove, add_event to another's source (`probe/svc.py`); each owner has its own file; watcher calls are owner-scoped.
6. Writes: `ALWAYS_ASK` has both tools; `needs_approval` returns True before the unattended/mode checks (approvals.py:285), base.py:3585 refuses with no approval context; `calendar_read` is READ_ONLY and in Amanah `_UNTRUSTED`; the approval prompt shows the tool params, so feed text cannot change what is added without the person seeing the card. ICS refused for writes; CalDAV PUT uses `If-None-Match: *`.
8. Frontend: event text is rendered as React text nodes; no `href`, no innerHTML in CalendarPage.tsx/logic.ts.
- Tests: `pytest tests/test_taqwim_*.py tests/test_muraqabah.py` 100 passed, also with `MIZAN_DATA_DIR=/proc/mizan-nope` (100 passed); `mypy backend/` Success on 357 files. The tests pass but none of them exercises findings 1 to 4.

## What flips this to ALLOW
Finding 1 fixed with a bound on parse wall time/CPU that covers both the ICS thread and the CalDAV path (and a test with the unsatisfiable-rule feed), and findings 2 and 3 fixed or explicitly accepted.
