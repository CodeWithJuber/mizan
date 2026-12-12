# Re-review J5 of MIZAN PR J, range 047baad..b122bd5 (worktree /home/user/wt/mizan-files)

## VERDICT: BLOCK (narrow) for shipping with pictures off

Finding 2 (explicit references) is closed. The single-request stall of finding 1 is closed. Two things remain:
1. The strict reading has no concurrency bound anywhere, so a few concurrent checks still stall the loop for seconds.
2. The new timing tests are flaky and failed in the gate run.

Probes are in the scratchpad: j5_loop.py, j5_conc.py, j5_forms.py, j5_parse.py. Logs are j5_ruff.log, j5_mypy.log, j5_pytest.log.

## 1. Finding 1 (event loop): single request CLOSED, concurrency NOT bounded

Method: a 10 ms ticker task around `muhasaba.scripture(strict=True)` with the 9:30 double installed (`tests/finished_files.with_ayah_930`). The same probe gave 21.7 s at 80 KB on 047baad.

| Shape | Size | Check | Longest loop pause |
|---|---|---|---|
| "(9:30) <Arabic>" | 80 KB | 0.81 s | 56 ms |
| "Quran 2:255 <Arabic>" | 80 KB | 1.57 s | 77 ms |
| plain Arabic | 80 KB | 1.22 s | 42 ms |
| dense Arabic | 80 KB | 0.92 s | 91 ms |
| "(9:30) <Arabic>" | 1M chars | 15.6 s | 0.47 s |
| "Quran 2:255 <Arabic>" | 1M chars | 11.9 s | 0.47 s |
| plain Arabic | 1M chars | 19.2 s | 0.92 s |
| dense Arabic | 1M chars | 18.9 s | 0.94 s |
| "12:30 " | 1M chars | 0.01 s | 5 ms |

- A 1M-char Arabic file is 2 MB of UTF-8, above the Writing cap `MAX_BYTES = 1_000_000` (`backend/writing/store.py:26`). The real worst case is about 500k chars, about 8 to 10 s.
- The remaining 0.5 to 0.9 s pauses are the GIL held by long C-level regex and string calls inside the worker thread. The claim "about 0.5 s" is accurate; plain Arabic is 0.9 s.

**Concurrency: no bound.**
- `_off` (`backend/tadbir/muhasaba.py:~221`) calls bare `asyncio.to_thread`, which uses the default executor (min(32, cpu+4) = 8 threads here).
- There is no semaphore, per-person limit or global limit in `muhasaba.scripture`, in `api/main.py:_quote_check` (7512), in `GET /api/writing/{id}/quotes` (7545), in `export_writing` (7557), or in `sinaah/service.py:check_site_scripture` (171, loops over files serially).
- Nothing is cached, so every GET of `/quotes` re-reads the whole document.
- `writing/printer.py` has a Semaphore, but only for the printer process.
- Probe `j5_conc.py` runs N concurrent strict checks of 400k-char plain Arabic, plus a loop ticker and a small `to_thread(lambda: 1)` standing in for another request's thread work:

| N | Each check | Longest loop stall | Small `to_thread` latency |
|---|---|---|---|
| 1 | about 7 s | about 0.9 s | not measured |
| 2 | 15.7 s | 1.59 s | 0.5 s |
| 4 | 31.9 s | 1.64 s | 1.0 s |
| 8 | 64 s | 5.3 s | 11.9 s |

- Failing scenario: one signed-in person (or a few) sends 8 GETs to `/quotes` on one 500 KB-Arabic Writing document. The loop stalls 5 s at a time, every other request that uses `to_thread` waits up to 12 s, and the checks take about 64 s each. The same holds for publish or export.
- The threads serialise on the GIL, so more threads do not make it faster, only worse for everyone else.
- The commit's own measured numbers are single-request only.
- Fix: a process-wide `asyncio.Semaphore(1 or 2)` around the strict reading, plus a per-person cap, or cache by text hash. A semaphore around `_off` is about 5 lines.

## 2. Finding 2 (explicit references): CLOSED

Probe `j5_forms.py` ran the half-altered text "قل ربي الله كتاب الله نبي لم رسول ولم عبد" under each form, as a separate line, strict, with the 9:30 double.

Refused (1 finding), exact text clean (0):
- "Quran 9:30", "Surah At-Tawbah 9:30", "Q 9:30", "Q. 9:30", "Qur'an 9:30" (ASCII apostrophe), "Quran ٩:٣٠", "القرآن ٩:٣٠"
- "سورة التوبة ٣٠", "سورة التوبة 30", "سورة التوبة: ٣٠"
- "٩:٣٠", "9:30" (the half-altered text on the next line refuses; on the same line it publishes, as before), "(٩:٣٠)", "(9:30)", "[9:30]", "﴿9:30﴾"
- "Tawbah 9:30", "Surah 9 verse 30", "Quran, Surah 9, Ayah 30", "(Quran 9:30)"

Bare "(9:30)" cases:
- Urdu prose: publishes.
- Arabic prose ("أوقات العمل (9:30) صباحا" plus a line): publishes.
- Exact ayah: publishes.
- Half-altered: refuses.

"Q 3:1" followed by unrelated Arabic: refused (1 finding). I agree it should refuse. "Q" plus a number is an explicit Quran citation, the text beneath it is a quotation by form, and d25e921 refused it. A false refusal costs one edit. A silent pass of an altered ayah costs more. The test change that moves it to `EXPLICIT_UNRELATED` is correct and documented.

Bare-number bypasses. These are weaker than before the change and all need heavy alteration:
- **Dilution.** `muhasaba.py:_quranic` (about 215-228) takes the share over all Arabic lines up to the next reference, with a floor of one third. The ayah-double 9:30 with every third word replaced (longest shared run 2) is refused alone (12 words, 8 shared). Add two repeated filler sentences of ordinary Arabic after it and "(9:30)\n<altered> <filler>" publishes: shared falls under a third and no 4-word run exists. The explicit form still refuses with any padding. d25e921 refused the bare form too.
  - A single changed word keeps a run of at least 4 words and is still found, either by the bracket path or by the unreferenced pass.
  - The bypass needs at least every third word changed, which is a rewrite, not a quote. Low severity, but it is a real hole in the "a third of the words" rule. A fix would score the best window rather than the whole group.
- **Interleaving.** Alternating each altered word with an ordinary Arabic line after "(9:30)" publishes.
- **Reference on every line.** One word per line publishes.
- Splitting a quote across consecutive lines does not help the attacker: the run is built from all the group's lines (refused).

Pre-existing, not a regression (same on d25e921, checked with `j5_parse.py` against `j4_base`):
- "Quran 9:30." (trailing full stop) and "Qur’an 9:30" (curly apostrophe) are not read as a citation at all. A heavily altered ayah under them publishes unless it has a 4-word run.
- "Surah At-Tawbah 9:30." parses as 9:9, the wrong ayah.
- These are common ways to write the reference. Worth a follow-up, not a gate.

## 3. Regressions

All hold (full suites below):
- Invisible characters, angel names, clause units, title lead: the depiction and reader tests pass unchanged.
- No sources: `_unreferenced` raises `SourceDown` when a run exists and no index (`muhasaba.py:~335`). `_quranic` returns True with no index, so everything is read as cited. The 503 tests pass.
- Every reference is checked: `_groups` raises `TooManyQuotations` above `STRICT_LIMIT` in strict mode.
- Every text file is scanned.
- Writing export leaves the words unchanged: the new test asserts `markdown` is byte-equal after `/export`.
- `muqabala.stretches` rewrite (one pass). Read by hand, no off-by-one found for line numbers, line start or end, or the `presented` test. `_read` in `_unreferenced` now reads only `text[stretch.start:stretch.end]` and not the whole line. Its output is still gated by `_mostly`.
- Minor: the continuation is now sliced at 400 characters before `.strip()` (`muqabala.py:~427`). A stop mid-ayah followed by more than 400 spaces and then other words no longer yields the "continued" difference. It was `[:120]` before. Negligible.

## 4. Test changes

- The stand-in is acceptable. `DOUBLE_930` is the words of Al-Ikhlas 112:1-3, with the vowelled form for `quran.fetch`. The comment states it is a double and that "the real 9:30 is not in these tests". It lives only in tests (`tests/finished_files.py` and the new test files) and is installed only by monkeypatch. No scripture is invented or altered in product code.
- The altered strings (`HALF`) are deliberate test inputs for altered text.
- Moving the two "Q 3:1" cases from UNRELATED to the new `EXPLICIT_UNRELATED` (refuse) is correct, and the reason is explained.
- Coverage of finding 2 is real (explicit forms, exact clean, ordinary words, bare cases).
- **Flaky.** The loop-pause assertion `pause < 0.25` at 80 KB and 320 KB sits on the real pause. Measured here: 0.26 to 0.41 s at 320 KB for bracket_arabic and named_arabic.
  - In the gate run, 3 tests failed: `test_a_large_hostile_file_never_stalls_the_loop[bracket_arabic]` (0.30 s) and `test_the_time_of_the_whole_check_grows_about_linearly[bracket_arabic]` (0.39 s and 0.26 s on a rerun).
  - A rerun of the file alone passed once (26/26) and failed once.
  - The machine had other load (load average about 2 on 4 CPUs), but the test still has no margin. The linear check also compares wall times (`big < small*6`), which depends on load.
  - Each timing test runs the full check under a ticker, so it only passes when the host is quiet.
- No test covers concurrency, so finding 1's remaining gap is invisible to the suite.
- No skips or xfails added.

## 5. Gates (fresh MIZAN_DATA_DIR, under the flock)

- `ruff check backend tests/test_finished_*.py tests/finished_files.py`: all checks passed. `ruff format --check`: 422 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues found in 389 source files.
- pytest, every `tests/test_finished_*.py` plus test_sidq, test_writing, test_quranic_faculties and test_api_reference (there is no test_muhasaba or test_quran file): **760 passed, 16 skipped, 3 failed** in 142 s. All 3 failures are the new timing tests above (`test_finished_strict.py`). Nothing else failed.

## What flips to ALLOW

- Bound the strict reading (a process-wide semaphore of 1 or 2, with a per-person cap or a cache by text hash) and add a concurrency test.
- Give the new timing tests a margin (a pause threshold of 1 s, or a CPU-time comparison instead of wall time) so they stop failing under load.
- The dilution hole for a bare "(9:30)" and the "Quran 9:30." and "Qur’an" parse gaps are non-blocking follow-ups.
