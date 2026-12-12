# M6c re-review (commit a8df71d, diff d234f66..a8df71d)

## VERDICT: ALLOW (with two should-fix items and notes)

Finding 1 (CPU/memory DoS) is closed: a hostile feed can no longer hold the server process's CPU or memory beyond small, measured bounds. What remains is fairness (A) and two unhandled exceptions that give a 500 to the person who supplied the hostile input (B, C). None is a server compromise or a loop freeze.

## Findings (most severe first)

### A. should-fix: the 2-reader gate is global and FIFO, with no wait bound and no per-owner limit
`backend/taqwim/reader.py:~104-122` (`_gate`, `async with _gate()`; `WALL_SECONDS` applies only after the gate is held), `backend/taqwim/service.py:259-300` (`add_source` checks the count BEFORE reading and keeps nothing on failure, so the 5-source cap never bounds attempts).
- Repro (`probe2/b.py`): 6 hostile reads (5 events of `FREQ=DAILY;BYMONTH=2;BYMONTHDAY=30`, 5.6 KB) queued, then one benign read of a 1-event feed: the benign read returned after 30.3 s (6 x 10.1 s CPU kill / 2 slots). Any signed-in user can POST `/api/calendar/sources` in parallel with their own hostile https feed; every request burns 10 CPU-s in a child, and every other user's refresh, add and `calendar_read` waits behind them. Queued requests also hold a 5 MB body and a ~7 MB JSON request each (the request is built before the gate), so memory in the parent grows with queue length.
- Not a server freeze (the loop stays free, children are killed), but it is a calendar-wide denial of service by one account.
- Fix direction: a per-owner limit on concurrent reads (e.g. 1 per owner, 429/"busy" when exceeded) and a bound on the gate wait (`asyncio.timeout` around the acquire); build the request after the gate; remember a source that failed as too costly so a re-add of the same address is not re-read (or rate-limit adds per owner).

### B. should-fix: fix 4 is incomplete on the redirect path (and fix 2's encoding catch misses LookupError)
- `backend/taqwim/remote.py:157`: `response.url.join(response.headers["location"])` runs BEFORE `https_url`. `Location: https://0177.0.0.1/`, `https://１２７.０.０.１/`, `https://[::1/`, a NUL, or a 70 kB host make `join` raise `httpx2.InvalidURL`, which is not an `httpx2.HTTPError` (checked: `issubclass(httpx2.InvalidURL, httpx2.HTTPError)` is False), so it escapes `_guarded` (`remote.py:125-139`). `add_source` (`service.py:271-275`) catches only FetchError/IcsError, so a hostile feed answering 302 gives a 500 on add. `_refresh` is safe now (generic catch, type only logged).
- `backend/taqwim/remote.py:278`: `parser.Parse` on `<?xml version="1.0" encoding="x-nope"?>...` raises `LookupError` ("unknown encoding"), not ExpatError/ValueError (probe2/c.py "bogus enc"). From `CalDav.events` this reaches `add_source` as a 500. No secret is in the message.
- Fix direction: add `httpx2.InvalidURL` to `_guarded`'s except; add `LookupError` to the expat except (or catch `Exception` there and raise FetchError).

### C. note: expat parse runs on the event loop
`remote.py` `_calendar_data` (called from `CalDav.events`, not in a thread). Measured on this machine: 4.9 MB of `<b></b>` = 0.14 s, 7 MB of 1M-deep nesting = 0.33 s, 100k `calendar-data` = 0.07 s; 5 MB text 0.02 s. Bounded by the 5 MB cap, so not a freeze, but each hostile CalDAV answer blocks all requests for ~0.1-0.3 s. Fix direction: `asyncio.to_thread` (GIL still shared, but handlers yield).

### D. note: net_guard
- `::127.0.0.1` / `::a00:1` (IPv4-compatible, ::/96) pass `_public` (stdlib `is_global` True). Pre-existing; Linux does not route them to IPv4, so not exploitable here.
- `64:ff9b:1::/48` (RFC 8215 local-use NAT64) is refused only because Python 3.13's `is_global` says False; `_embedded_ipv4` does not cover it. On an older 3.11/3.12 patch release that predates that stdlib change it could pass. Add the /48 to the NAT64 refusal explicitly.
- Nothing legitimate is wrongly blocked: `64:ff9b::808:808` and `::ffff:0:8.8.8.8` pass; `64:ff9b::7f00:1`, `::a00:7`, `::c0a8:1`, `::a9fe:a9fe`, `::ffff:0:127.0.0.1`, `::ffff:10.0.0.1`, 6to4 and Teredo forms are refused.

### E. note: event count and the limits are pre-filters only
`reader.event_count` misses `BEGIN:VEVENT ` (trailing space) and bare-CR line endings (the child then parses 0 events or refuses the file; probe2/a.py: 3 MB, 3.3 s and 0.8 s). Harmless, because the child's CPU/AS limits are the real bound. A 9,900-event 5 MB weekly feed takes 8.6 s of the 10 s CPU budget, and 3,000 daily-forever events are refused as too complex; those are the intended trade-offs, but a loaded or slower host could turn near-limit legitimate feeds into "too complex". `RLIMIT_AS` is Linux-only, and on Windows `import resource` would fail in the child, so every read would say "too complex" (the project targets Linux/macOS).

## Checked and holding
- Callers: the only production caller of `ics.timed` is `reader.main`; `ics.read` has no production caller (grep of backend/, scripts/). `service._read` uses `reader.read_one`; `CalDav.events` uses `reader.read_many`.
- Child bounds (probe2/a.py, d.py, e.py): `_limit` runs first in `main`, before stdin is read. The unsatisfiable-RRULE feed (40 events) was killed at 10.1 s and refused with the fixed message; 9,900 fat weekly events (5.3 MB) finished at 441 MB RSS under AS 1 GiB; a 5 MB single line 1.1 s; 300k properties 6.7 s; 60,000 tiny CalDAV calendars 1.8 s / 33 MB; 10,001 events refused before spawning (0.0 s). `ps` after the runs: no leftover `taqwim.reader` process. `finally` kills and awaits the child (reaped), also on cancellation; a dead parent leaves a child that gets EOF and is CPU-capped anyway.
- Output trust: nonzero return (SIGXCPU, MemoryError, crash mid-write) is refused before parsing; `_answer` checks types strictly (`type() is`), the field set, the error count, and truncates rows; failures all map to the fixed `TOO_COSTLY` message with no child text.
- Parent work before spawn: `event_count`, base64 and JSON on 5 MB are linear and take milliseconds (the 10,001-event refusal took 0.0 s).
- Expat: DOCTYPE refused in every form tried (plain, with internal subset, after a comment, external subset only, parameter entity, in UTF-16), undefined entity refused, empty/truncated refused; real answers parse (plain, UTF-8 BOM, CDATA, default namespace, UTF-16, ISO-8859-1, koi8-r); a calendar-data in another namespace is ignored.
- NAT64 change: see D.
- Errors: no message echoes a feed address or password (`https_url`, `_guarded`, `_refresh` logs only the type, reader messages fixed).
- Tests: `tests/test_taqwim_{reader,remote,calendar,ics}.py` 81 passed here; the reader tests really spawn the child (CPU bound set to 2 s, wall-kill, count refusal before spawn, batch behaviour).

## What would flip to BLOCK
Nothing found now. Fix A (per-owner concurrency/wait bound) and B (InvalidURL, LookupError) before or soon after merge; if A is judged accepted risk for a small deployment, say so in docs/calendar.md.

Probes: /tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/probe2/ (a.py to e.py; run with `cd backend && PYTHONPATH=. python3 <probe>`).
