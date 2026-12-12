# Review J6 of MIZAN PR J, range b122bd5..a892d07 (worktree /home/user/wt/mizan-files)

## VERDICT: ALLOW for shipping with pictures off

The J5 blockers are closed: concurrency is bounded and the timing tests are stable. The remaining findings are non-blocking follow-ups. Probes are in the scratchpad (j6_*.py).

## 1. Cap (backend/tadbir/muhasaba.py, `admitted` ~L160-185, `scripture` ~L320-340)
- Global 2 and per person 1 work. Probe j6_two.py with 400k chars: 4 owners gave 2 ok and 2 Busy (loop stall 0.5 s, other to_thread 0.51 s; J5 had 5.3 s and 11.9 s at 8 readings). The same owner twice gave 1 ok and 1 Busy.
- A publish takes one slot per file in turn (`backend/sinaah/service.py:186`), not per publish. A second publish by the same person gets a 429 and nothing is published (route test passes).
- Slots are released on exception and on cancellation (try/finally; tests assert nothing leaks).
- F1 (low/medium), small-text bypass. Texts under `SMALL` = 2,000 chars are not counted. Probe j6_small.py: 1000 concurrent distinct 1,999-char texts took 22 s wall, held the loop 0.49 s and delayed other to_thread work up to 8.7 s. A 200-file sequential publish took 4.4 s with a 0.06 s loop pause. The cache answers repeats, so it takes many distinct texts, but a rate limit, not this cap, is what stops it.
- F2 (low), cancelled work continues. Probe j6_cancel2.py: a cancelled request frees its slot (muhasaba.py `admitted` finally) while the worker thread finishes its current chunk. Six cancels left 2.7 CPU s with no slot held. I found no disconnect-cancel or timeout middleware in api/main.py, so this is not reachable over plain HTTP today.
- F4 (docs), docs/files.md says lock pauses are "bounded by the two-reading cap". The cap limits how many run, not the pause: 2 x 400k still pauses the loop 0.5 s.

## 2. Cache (muhasaba.py `_kept`, KEPT_READINGS = 32)
- Bounded: 32 entries. Probe j6_cache.py measured 383 B for one huge altered passage, 59 KB for 100 groups, 45 KB for 100 short groups, so at most about 2 MB in total.
- Key is (sha256(text), id(quotes)), and the entry holds `quotes`, so a reloaded Quran index misses and an id cannot be reused. `SourceDown` is raised, never cached, so a degraded read is not kept. Hits return a deepcopy.
- F3 (low). The cache is global across people, for an identical text only. A hit is instant and is served even when the server is full, while a miss gets 429. So someone who holds the exact text can tell whether it was checked lately. A person who sends 32 distinct texts evicts others' entries (performance only). There is no TTL, so a changed hadith source is not seen until eviction or restart.

## 3. Parse fixes (quran.py `_NUMERIC` L212, `_QURAN_SPELLED` L355, `citation` L369)
Probe j6_forms.py with the half-altered text (HALF) and the exact text: every form below gave 1 finding for HALF on the next line and on the same line, and 0 for the exact text.
- Quran 9:30. | Qur’an 9:30 | Qurʾan 9:30 | Qur'ān 9:30 | QUR’AN 9:30 | Surah At-Tawbah 9:30. | Quran 9:30, | Quran 9:30) | Quran 9:30; | (Quran 9:30) | Quran, 9:30 | Quran 9 : 30 | Al-Quran 9:30 | Al-Qur’an 9:30 | Quran 9:30: ! ? … | The Qur’an, 9:30. | Quran 9:30-31
No false refusals (0 findings for ordinary Arabic after the line, and parse_citation returns None): "The shop opens at 9:30.", "Chapter 9:30.", "Meeting at 9:30.", "Version 9:30.", "Ratio 9:30.5". "Quran class at 9:30." refuses, the same as before the stop was allowed (a Quran word plus a number). The pattern changes the image-prompt `_named` check too (sinaah/scripture.py:291), which now also reads "Quran ... 9:30." as naming a passage. That is stricter, and pictures are off.

## 4. Regressions
All previous-round suites pass (invisible characters, angel names, clause units, no sources -> 503, every text file scanned, export leaves the words unchanged, bare "(9:30)" needs Quranic words). The dilution of a bare "(9:30)" is documented as a known limit (docs/files.md), unchanged and non-blocking.

## 5. Timing stability
`tests/test_finished_strict.py` + `tests/test_finished_busy.py`, three runs in a row (the host had other load): 54 passed in 53.4 s, 54 passed in 52.8 s, 54 passed in 49.5 s. No flake. The tests now assert the loop is never held 2 s and compare CPU seconds (best of two, 8x for 4x the text), so they have a wide margin.

## 6. Gates
- ruff check: all checks passed. ruff format --check: 423 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues in 389 source files.
- pytest (every tests/test_finished_*.py + test_sidq + test_writing + test_quranic_faculties + test_api_reference, fresh MIZAN_DATA_DIR, under flock): 800 passed, 16 skipped, 0 failed in 258 s.

## What would turn an ALLOW into a BLOCK
A deployment where rate limits do not stop hundreds of concurrent distinct small requests (F1), or any path that cancels handlers on disconnect (F2). Neither was found.
