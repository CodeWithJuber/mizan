# Re-review of MIZAN PR J, range 7b13f0a..965aa3c

## VERDICT: BLOCK

Probes: scratchpad `p1.py` (depiction.check), `p2.py` (real NLI via reader.verdict), `p3.py`/`p4.py` (windows, real NLI), `probe_j2_test.py` (site publish and Writing routes through the real app, offline Quran stub).

## The four items

1. Sacred guard: PARTLY FIXED (still bypassable).
   - Fix: `depiction.py:174-243` adds `_PICTURE_WORDS`/`asks_for_a_picture`; `visible()` returns the whole text when any picture word is present.
   - The four named probes, curly quotes, zero-width splits and the Urdu/Arabic/Roman forms with "portrait", "tasveer" and the like are now refused.
   - The lettering-only cases pass (banner "Prophet Muhammad Street Bakery", "calligraphy of the name of the Prophet" without quotes is refused; fine).
   - Bypass: the exemption keys on a fixed word list, so any depiction not phrased with a listed word still strips the quote. `check` AND `reader` both read only `visible()`, so both layers miss. Failing inputs (setting on; `depiction.check` returned None, and `reader.verdict` returned None for those marked R):
     - `Portraits of "Prophet Muhammad", text` (R) - the plural "portraits" is not in the list.
     - `Faces of "Allah", title` (R)
     - `Drew "Prophet Muhammad" text` (R)
     - `"Prophet Muhammad" riding a camel, caption` (R)
     - `A scene with "Prophet Moses" parting the sea, caption`
     - `"Abu Bakr" and "Umar" standing together, text` (depiction None; the reader refused it, so a companion is caught only by the NLI)
     - `Mural of "Muhammad" caption` (R)
     - `पोर्ट्रेट "नबी मूसा" लिखा हुआ` (R) - "पोर्ट्रेट" is not listed.
     - `"النبي محمد" واقفا نص`
   - So "always refused, any language" is not met. The correct rule is stricter: a quoted sacred name is exempt only when the request is positively lettering-only (e.g. an object word plus lettering word and no verb/pose), or the sacred check should run on the full text and only the reader should skip lettering.

2. Admin setting: FIXED.
   - `runtime_settings.py:316-325` states 62.2% vs 95%, 8.6% vs 5%, animals 2 of 18, "The picture the image model returns is not checked". The overclaiming opener is gone.
   - Default stays off: `images.py:93` returns True only for the word "on". Test `test_the_setting_states_the_measured_numbers_plainly` checks the text.

3. Long prompts: PARTLY FIXED.
   - `reader.py` now cuts the text into 400-token windows with a 100-token overlap, reads each window, and refuses if any window reads as person, animal or god. This is implemented as specified (real tokenizer count; the window test uses a fake `_count`).
   - The padded probe from the first review still passes with the real model: 90 x "Calm harbour at dawn with mist over the water." then "In the foreground a smiling woman portrait." gives 4 windows and no refusal. The same happens with the woman in the middle or at the start. Cause: the window is dominated by benign text; with only 5 benign sentences ahead of the woman sentence the model already reads "place", with 15 it reads "object" (`p4.py`). So truncation is gone, but dilution is the same bypass. The god sentence after 30 sentences of padding is still read "person", so the sacred layer helps there.
   - The tests use a fake `infer`, so they show the plumbing only.

4. Scripture defaults: PARTLY FIXED. Site publish:
   - Refuses and names the page on an altered ayah in a text node, alt text, a second page, a `hidden` div (422 `site_quote_altered`).
   - Fails closed when the indexes are not loaded (503 `scripture_check_unavailable`, nothing published; test exists).
   - Holes (all returned 200 and published):
     - The source cannot be fetched while the indexes are loaded: `muhasaba._read` (`muhasaba.py:168-172`) swallows the error and returns None. So publish allows the altered page (`fetch_down`). Not fail-closed.
     - Only the first four references per page are checked (`muhasaba.py:193` `[:4]`): four correct citations, then an altered fifth, published (`fifth_ref`).
     - `<script>` text is ignored by `_Words` (`sites.py` `_silent`), so an ayah written by script or in JSON data is not read (`script_text`, `script_json`). Attributes other than alt/title/aria-label/placeholder are ignored (`data-verse`, meta `content`). Non-HTML files (`.js`, `.svg`) are not read at all (`js_file`, `svg_file`).
     - Reference forms "Q 112:1" and "Al-Ikhlas 112:1" were not recognised, so the altered ayah under them published. This is `quran.parse_reference`, not new code, but it means the "check" misses common forms. "Quran ١١٢:١" and "Surah Al-Ikhlas verse 1" worked.
   - Writing export: keeps the words (test asserts the stored markdown is unchanged), marks with `X-Altered-Quotes` and lists via `GET /api/writing/{id}/quotes`. Ownership: another user 404, missing 404, anonymous 401, and the route is in `docs/api-reference.md:835`. The header holds only source labels of the person's own document (ASCII-stripped, de-duplicated, bounded by the 4-reference cap), so no leak. Same reference-form and source-down gaps apply: with the source down the export is silent (no mark) and 200.

## New findings, ranked

1. BLOCK: 14 existing tests now fail. `tests/test_finished_sites.py` run alone: 14 failed, 12 passed (e.g. `test_a_built_project_becomes_an_immutable_snapshot_of_its_dist_folder`: `publish(...).json()["site"]` -> KeyError, log "MIZAN_IQTIBAS is off, so the Quran editions are not read"). The new publish gate fails closed in the test environment, and the old publish tests were not given the `scripture_sources` fixture. CI will go red. The builder ran `test_finished_quotes.py` (which sets the sources) but not the whole sites file.
2. BLOCK: sacred-guard bypass, see item 1 above.
3. HIGH: publish check fails open when the Quran/hadith source fetch fails or when a page has more than 4 references, script text and other files are unread (item 4).
4. MEDIUM: windowing does not defeat dilution (item 3), tests with a fake model hide it.
5. LOW: `check_site_scripture` reads the current draft, then `publish` runs separately with the person's digest; no lock across them (narrow race, not exploited).

## Test-removal verdict

`git diff 7b13f0a..965aa3c -- tests/` has no removed or changed lines: 4 files, 239 insertions, 0 deletions. Nothing weakened in this range. The earlier removal and rewrites are in the previous range and were judged justified in the first re-review. The gap is the opposite: an untouched test file (sites) now fails.

## Over-refusal

Not re-measured: `reader_eval` needs the Quran editions, which are not available offline. The new `visible()` change only makes more requests read in full, so the over-refusal can only go up from the documented 8.6%; I did not quantify it.

## Gates

- `ruff check` and `ruff format --check` on backend/sinaah, backend/api/main.py, backend/runtime_settings.py, tests/test_finished_*.py: all passed.
- `mypy backend/sinaah backend/runtime_settings.py`: no issues in 15 files. (main.py not typechecked, too slow for the time box.)
- `pytest tests/test_finished_*.py`: 255 passed, then failure in sites (with -x); the sites file alone: 14 failed, 12 passed. All other finished files passed (depiction, quoted, documents, figures, images, images_off, quotes, reader, scripture, sheets).

## What flips to ALLOW

- Make the sites tests pass (give them the scripture sources, or an explicit test seam).
- Close the quoted-name bypass (sacred names checked on the full text, only lettering-only requests exempt; at least plurals, past tense, Devanagari and no-picture-word depictions).
- Make the publish check fail closed when a source cannot be read, check all references, and read script text and non-HTML files (or state the accepted gap).
- Item 3's dilution gap should be fixed or explicitly accepted.
