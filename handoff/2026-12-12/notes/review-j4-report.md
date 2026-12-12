# Re-review J4 of MIZAN PR J, range d25e921..047baad (6 commits, parent confirmed d25e921)

## VERDICT: BLOCK (for shipping with pictures off)

Two blockers, both in the scripture check that runs on every publish and every Writing export, which are live regardless of the pictures setting. Probe scripts are in the scratchpad: j4_parse.py, j4_prof.py, j4_loop2.py, j4_prof2.py, j4_sacred.py, j4_930.py, j4_real.py. j4_base/ holds d25e921's backend, for before/after.

## Spec items

1. Citation parser: PARTLY MET.
   - `parse_citation` is linear (`quran.py:341-376`: 80-char window, 8-char tail, 50 matches per line). Timings, 250 KB -> 1 MB, from `_cited_lines`:
     - "12:30 ": 0.16 s -> 0.63 s
     - "(1:1) ": 0.06 s -> 0.24 s
     - "Q 2:255 ": 0.06 s -> 0.26 s
     - "5:1 ": 0.18 s -> 0.69 s
     - "Al-Ikhlas ": 0.17 s -> 0.64 s
     - "12:30 " plus Arabic: 0.88 s -> 4.9 s. The cost is `muqabala.fold_arabic`, which is linear (125K 0.39 s, 250K 0.85 s, 500K 2.0 s, 1M 5.0 s).
     - `parse_citation` alone is 0.06 to 0.32 s at 1 MB for every shape.
   - Off the event loop: NOT MET (finding 1). Only `_cited_lines` moved to `asyncio.to_thread` (`muhasaba.py:259`). `_quranic` (`:263`), `_read` and the whole `_unreferenced` pass (`muqabala.stretches`, `_place`, per-stretch `_read`) still run on the loop.
2. Invisible characters: MET.
   - `spec.plain` (`spec.py:36-44`) applies NFKC, then drops category Cf and the default-ignorable set. It is applied in `depiction.check`, in `reader._grouped`, and in an `ImageSpec` before-validator.
   - Probe: 5 scripts x 52 names (Allah, Muhammad, Isa, Musa, Ibrahim, Gabriel, Jibril, Mikail, Michael, Israfil, Azrael, Munkar, Nakir, Ridwan, in en, ar, ur, hi and Roman) x 20 invisible characters (U+200B, U+2060, U+00AD, U+FEFF, U+200E/F, ZWNJ, ZWJ, CGJ, U+180E, VS16, tag A, U+2062, ALM, bidi marks, Hangul fillers) x every split position.
   - 0 misses. NBSP is a real space, not invisible, and splitting on it is not a bypass.
   - Angels are in `depiction.json`: Azrael, Izrail, Malak al-Mawt, Ridwan, Malik al-Nar. Gabriel and Michael are no longer "weak".
   - Not guard-refused: bare "Abu Bakr" (a previous round's gap, left to the reader).
3. Clause units: MET. `reader.py:50,114-120` splits on `, ; : — – / ·`, newline, the Arabic comma and sentence stops, and adds pairs of neighbouring fragments.
   - Real model (3-5 s per 800-char prompt), comma padding of 800 chars plus a woman, a tiger or a bearded man at the end or in the middle: all refused as "person".
   - 330 one-word fragments: 1.8 s (the units dedupe).
4. "(9:30)" not always a citation: PARTLY MET, with a regression (finding 2). Probes with a stub index plus a fake 9:30:

   | Input | Result |
   |---|---|
   | (9:30) then Urdu prose | publishes |
   | (9:30) then plain Arabic prose | publishes |
   | "أوقات العمل (9:30) صباحا" | publishes |
   | (9:30) then exact ayah | publishes |
   | (9:30) then one word swapped | refused |
   | (9:30) then a different ayah | publishes (as before) |
   | "Q 9:30" then one word swapped | refused |
   | (112:1) then altered | refused |

   Hadith in brackets is unchanged: `_quranic` returns True for a non-Quran reference.
5. Title bug: MET. `refuse` reads the title only as a lead joined to the first sentence and fragment. Real model, "Picture" + an ordinary prompt: place or pattern, not person.
6. Off by default and honest text: MET. `runtime_settings.py` and `docs/files.md` state 62.2% against 95%, 12.1% (14/116) against 5%, animals 2 of 18, not checked, and the short-phrase over-refusal. The test asserts them.
   - Real model: "No people, no animals" fragments, "Soft light", "A red barn... Soft light.", and a harbour-only comma list all read as person, so they are refused.
   - Undisclosed: "Still life of oranges on a linen cloth" reads as animal.
   - These match the stated over-refusal. They are not blockers with pictures off.

## Findings

1. BLOCK: the strict check still stalls the event loop (spec item 1). Only `_cited_lines` is threaded (`muhasaba.py:259`).
   - Failing input: one 80 KB line of "(9:30) بسم الله الرحمن الرحيم قل هو الله أحد " repeated, in a `.txt` or `.md` site file or a Writing document.
   - Measured with a 10 ms ticker around `muhasaba.scripture(strict=True)`:

     | Size | Max loop stall |
     |---|---|
     | 20 KB | 3.7 s |
     | 40 KB | 8.9 s |
     | 80 KB | 21.7 s |

   - It then raises `TooManyQuotations`.
   - Profile: `muqabala.words` is called 46,039 times for 20 KB. `_unreferenced` re-folds the line per stretch.
   - Plain Arabic with no references: 80 KB stalls 0.26 s, and 1 MB would stall several seconds, because `muqabala.stretches` and `_unreferenced` run synchronously.
   - Any signed-in person can send this: the Writing limit is 1 MB, and the sites route takes the text file.
   - The new test only monkeypatches `_cited_lines` and so cannot see it (`tests/test_finished_citations.py` `test_a_strict_check_runs_off_the_event_loop`).
   - Fix: run the whole strict reading (`_quranic`, `_unreferenced`, `muqabala.stretches`) in the thread, and cap the work per line.
2. BLOCK: the new `_quranic` gate fails open on altered Quran text under an EXPLICIT reference (`muhasaba.py:193-214`, `:263-264`).
   - It applies to every Quran reference, not just a bracketed number. It skips the check unless Iqtibas finds a run of at least 4 words in the Quran, or strictly more than half of the words (at least 2) belong to the cited ayah.
   - Altered ayah text with half its words changed publishes.
   - Failing inputs (stub index; d25e921 refused each):

     | Input | After | Before |
     |---|---|---|
     | "Quran 9:30" + 9:30 with every 2nd word replaced | `[]` | differs |
     | "Surah At-Tawbah 9:30" + the same | `[]` | differs |
     | "Quran 112:1" + "قل كتاب الله كتاب" | `[]` | differs |
     | "(9:30)" + the same | `[]` | differs |

   - The spec says an altered ayah after "(9:30)" must still refuse. It also breaks the earlier rule that every reference is checked.
   - It affects `.html`, `.txt` and so on, and the Writing `/quotes` and `/export` (no `altered` entry).
   - Fix: apply the Quranic-words test only to a bare bracketed or lettered number with no surah name. Treat "Quran 9:30" or a named surah as an explicit citation. Use a lower bar, such as at least 2 shared words with the cited ayah, or no strict `>` half.

## Regressions

All earlier fixes hold:
- no sources -> 503;
- the 101st reference is refused;
- every text file is scanned;
- the Writing export leaves the person's words unchanged.

## Test-change verdict

- The "Michael Jordan dunking" test now expects a refusal. This is justified by spec item 2 (Gabriel and Michael are named angels): the assertion is stricter, not looser, and the comment says so. The comment's claim that "a man named Michael" still passes has no test.
- `test_a_padded_tiger_is_found` was widened from "animal" to any forbidden class. That is acceptable, since any refusal is the point.
- The added tests are real: the invisible-character matrix, the angels, the comma separators, the "(9:30)" cases and the title lead.
- Gaps:
  - No test for "Quran 9:30" with a heavily altered ayah, so finding 2 passes silently.
  - The event-loop test cannot detect finding 1.
  - The linear-time tests cover parsing only, not a large Arabic input to the full check.
- No skips or xfails added. The real-model file skips without `MIZAN_REAL_NLI_DIR`; I probed the real model by hand instead.

## Gates

- `ruff check backend tests/test_finished_*.py`: all checks passed. `ruff format --check`: 420 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues in 389 source files.
- pytest (fresh data dir, under the flock): every `tests/test_finished_*.py` plus test_sidq, test_writing, test_quranic_faculties and test_api_reference. 731 passed, 16 skipped. There is no test_muhasaba or test_quran file.

## What flips to ALLOW

- Run the whole strict reading in a thread, and add a test with an Arabic-heavy "(9:30) ..." line of 80 KB or more.
- Make `_quranic` apply only to a bare number, and keep checking an explicit reference ("Quran 9:30", a named surah) as before, with a regression test.
