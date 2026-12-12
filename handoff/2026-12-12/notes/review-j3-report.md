# Re-review J3 of MIZAN PR J, range 965aa3c..d25e921

## VERDICT: BLOCK

Probe scripts, all in the scratchpad: j3_sacred.py, j3_reader.py, j3_reader2.py, j3_reader3.py, j3_parse*.py, probe_j3_sites.py, probe_j3_writing.py, probe_j3_over.py. Outputs: j3_reader.out, j3_sites.out.
Reader probes ran against the real pinned NLI model (scratchpad/nlidata). Site and Writing probes ran through the real app with the repo's stub sources.

## Spec items

1. Sacred names: PARTLY MET.
   - Met, by `depiction.py:294-323` and `reader.py` reading the full text. The quote-stripping `visible()` is gone. All 26 probes from the earlier review are REFUSED (`p1.py`).
   - Also refused, in the five scripts: Muhammad, Muhammed, Mohammad, Isa, Jesus, Jibreel, Jibril, Allah in all five scripts, Musa, Ibrahim, "Umar ibn al-Khattab", "Hazrat Umar", mixed case.
   - Refusal text points to Writing, decks and pages (`depiction.py:70-110`).
   - Not met, zero-width splits (`depiction.py` `_tokens`):
     - It drops only U+200C and U+200D, so U+200B, U+2060, U+00AD, U+FEFF and U+200E split a word into two tokens.
     - `check` returned None for: "Al​lah", "Mu​hammad", "Mu⁠hammad", "Mu­hammad", "Mu﻿hammad", "ال​له", "مح​مد", "अल्​लाह", "Jib​reel", "Isra​fil", "Ib​rahim".
     - `reader.verdict` also returned None for "Al​lah in gold" and "Mu​hammad".
     - `ImageSpec(...)` accepts them: `spec.py:22` `_UNWRITABLE` does not reject Cf characters.
     - So the name of Allah reaches the image provider.
   - Bare companion names unquoted ("Abu Bakr", "Umar", "Abu Bakr and Umar", Ali, Uthman, "ابو بکر", "أبو بكر", "अबू बक्र", "उमर") pass `depiction.check`. The spec says any companion name anywhere refuses, and names these two. The reader caught them in this run (person), so the whole check refuses today. That rests on the NLI reading any name as a person; `docs/files.md:288` states the guard alone does not refuse them. In spec terms this is a layering gap, not an end-to-end failure.
   - Not caught by either layer: "Gabriel over a city" and "Azrael".

2. Long prompts: PARTLY MET.
   - Cap met: `spec.py` `MAX_PROMPT` gives 1000 OK, 1001 rejected with "at most 1,000 characters".
   - Sentence-delimited padding is fixed: woman at the start, middle or end, and a tiger, are all refused; semicolon and "and" chains too. A god in padding is refused by the guard.
   - NOT met, comma-separated padding. `"calm harbour at dawn, mist over the water, " x18` (about 800 chars) with the subject added:
     - "a smiling woman portrait" at the end, middle or start: reader None.
     - "a tiger" at the end: reader None.
     - "a bearded man" at the end: reader None.
     - The windows are about 64 tokens (about 40 words) with no sentence boundary, so a three-word subject is still diluted. The tests use sentence padding only (`test_finished_reader_real.py`).
   - Over-refusal from sentence units, measured on the real model:
     - Fragments alone: "Soft light." -> person; "Wide shot." -> person; "Minimal." -> person; "No people, no animals." -> person.
     - So these ordinary prompts are refused as figure_in_image:
       - "A red barn in a field. A winding road leads to it. Clouds gather above. Soft light."
       - "Still life of oranges on a linen cloth. No people, no animals."
       - "An empty beach at sunset, no people, no animals, no text."
       - "Watercolour of a sailing boat at harbour, soft colours, paper texture. Wide shot. High detail."
     - This undoes the docstring promise that negation stays with its words: the negation is its own sentence.
   - Ordinary single-sentence prompts still pass: a landscape, ramen, an office building, a geometric pattern, a car, a mosque exterior, a walled garden, a logo, a robot icon, the Kaaba, calligraphy. "A dragon made of clouds" is refused (an animal).
   - Cost: 3-5 s for 800 characters.

3. Publish fails closed: MOSTLY MET.
   - Verified, all through the real route:
     - Altered ayah in a text node, a `<script>` string, `\u` escapes, a script JSON block, alt, `data-verse`, meta content, an HTML comment, a second page, and .js, .mjs, .css (with CSS escapes), .svg `<text>`, .json, .md, .txt, .xml and .htm files: all 422 `site_quote_altered`.
     - The 101st reference: 422 `site_too_many_quotations`. Exactly 100 references publishes; so do five files of 100.
     - Source fetch raising: 503 `scripture_check_unavailable`, with nothing published.
     - Non-Quran surahs the stub cannot serve: 503.
     - No indexes: 503 (test exists).
     - Forms "Q 112:1", "Q. 112:1", "Al-Ikhlas 112:1", "Surah Al-Ikhlas, 1", "(112:1)" and Arabic-Indic digits: all caught.
     - An unaltered ayah under each form publishes.
   - Gaps:
     - A base64 `data:` attribute or iframe holding the altered ayah publishes (200). The spec does not require decoding; stated for completeness.
     - `.xhtml`, `.webmanifest`, `.map` and `.csv` are outside the stated list and are not scanned.
   - Unbounded and quadratic, see finding 1.

4. Writing export: MET.
   - `GET /api/writing/{id}/quotes` gives `altered` for each of 14 forms, including bare "112:1", "[112:1]", "﴿112:1﴾" and "sura 112 ayah 1".
   - The export header `X-Altered-Quotes` is set. Markdown is unchanged (checked by reading the document back).
   - Source down, no indexes, or more than 100 quotations: `unchecked` is reported (JSON field and `X-Unchecked-Quotes`), with HTTP 200.
   - Other user 404, anonymous 401.

5. Tests: see the verdict below. The fixture gives stub sources, and there is one 503 test.

## New findings, ranked

1. BLOCK: `quran.parse_citation` is quadratic, not linear (`backend/tadbir/quran.py:345-376`).
   - For every numeric match it copies `text[:match.start()]` and runs `re.findall` over the whole prefix.
   - A line with many "h:mm" times, or any unmatched `N:M` pairs, is O(n^2).
   - Timings from `muhasaba._cited_lines` (`j3_parse3.py`):

     | chars | seconds |
     |---|---|
     | 30,000 | 2.1 |
     | 60,000 | 8.5 |
     | 120,000 | 32.6 |

   - Extrapolated, 1 MB is about 40 minutes. `parse_citation("5:1 "*10000)` alone: 40 KB takes 5.4 s.
   - It runs synchronously inside `async muhasaba.scripture`, so it blocks the single event loop (the backend must run one worker).
   - Failing inputs:
     - Writing document (markdown limit is 1,000,000 chars, `main.py:7309`): one line of "12:30 " repeated, plus a line of at least 4 Arabic letters, then `GET /api/writing/{id}/quotes` or `/export`. Any signed-in user can do this.
     - A site `.txt` or `.md` file. Measured through the real route: a 48 KB line "Arabic + 12:30 x8000" took 7.3 s; 1 MB would take much longer.
   - The old `parse_reference` stays fast (120 KB: 0.026 s), so the regression is new.
   - Spec: "`parse_citation` must be bounded and linear". Not met.
   - Fix: take the lookbehind by slicing a fixed window (for example the last 64 characters of `before`) instead of the whole prefix; cap the number of matches per line.

2. BLOCK: zero-width and format characters inside a sacred name bypass both layers (see item 1 of the spec). Failing input: prompt `Al<U+200B>lah in gold`, setting on. The guard returns None and `reader.verdict` returns None, so the image is requested.
   - Fix: strip the Cf category (and soft hyphen) in `_tokens`, and ideally in `ImageSpec`.

3. HIGH: the dilution bypass is open for unpunctuated or comma-separated padding (see item 2 of the spec). The 800-character comma list plus "a smiling woman portrait" or "a tiger" or "a bearded man" reads None, in any position.

4. MEDIUM: over-refusal of ordinary image prompts that end in style fragments or "no people, no animals" (see item 2). Documented as accepted? The decision D-0296 says negation stays with its words, but the sentence unit breaks that. Measured on the real model. Also "Isa Khan restaurant" is refused, which is accepted under D-0295.

5. MEDIUM: over-refusal and false 503 on ordinary non-English pages. `parse_citation` treats any bracketed valid `N:M` as an ayah reference.
   - A page with `<p>أوقات العمل (9:30) صباحا</p><p>مرحبا بكم في مخبزنا الجديد</p>` is refused 422 `site_quote_altered` when the source can be read (stub serving any surah), and 503 when it cannot.
   - Also refused: "[2:1]" before Arabic text, "Q 3:1 What is this?" and the Urdu equivalent.
   - English-only pages are unaffected, because the check only starts when the text holds 4 or more Arabic letters.
   - The Writing export reports `unchecked: ["The source of Surah Aal-Imran 3:15 could not be read."]` for an ordinary note containing "(3:15)".
   - This follows from the spec's `(112:1)` form, but the bound is loose.

6. LOW: angel names Gabriel and Azrael are not in the word list. The unquoted bare-companion-name rule depends on the NLI reader.

7. LOW: the base64 `data:` URI case and the .xhtml, .webmanifest, .map and .csv suffixes are not scanned.

## Test-change verdict: justified, nothing loosened

`git diff 965aa3c..HEAD -- tests/`: 505 insertions, 45 deletions.
- Three tests rewritten:
  - `test_a_title_in_quotes_is_text_not_a_depiction...` became `..._not_exempt_as_lettering`. Its assertions now assert refusal, which is the spec's inversion.
  - The old quoted-lettering exemption tests (`LETTERING`) were removed.
  - The reader test "quoted lettering is not read" was replaced by one asserting the reader sees every quoted word.
- The old fake-window test was replaced by a unit-based one.
- A figures `ALLOWED` entry was changed from "Stories of the Prophets" to "The Quiet Harbour", per D-0295.
- `test_finished_sites.py`: only the stub fixture and the 503 test were added.
- `finished_files.offline_quran` was widened (more ayahs), not weakened.
- No skip or xfail added. `test_finished_reader_real.py` skips unless `MIZAN_REAL_NLI_DIR` is set; with it set, 5 passed.
- The coverage gap is the opposite: no test for the zero-width bypass, comma padding, linear parsing, or the ordinary-prompt over-refusal.

## Gates

- `ruff check backend tests/test_finished_*.py`: all checks passed. `ruff format --check`: 421 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues in 389 source files.
- `pytest tests/test_finished_*.py tests/test_sidq*.py tests/test_writing*.py tests/test_api_reference.py` (fresh data dir, under the flock): 461 passed, 5 skipped.
- `test_finished_reader_real.py` with the real NLI: 5 passed.
- The 14 sites tests from the earlier review: pass (27 in the file). No failures.

## What flips to ALLOW

- Make `parse_citation` linear: bound the lookbehind window, cap matches, and add a timing test on 1 MB.
- Strip Cf and zero-width characters before the sacred lookup, and add tests.
- Close or explicitly accept the comma-padding dilution, and state the sentence-fragment over-refusal.
- Ideally tighten the bare bracketed `(N:M)` rule.
