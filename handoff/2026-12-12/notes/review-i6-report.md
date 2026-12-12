# Sixth review of MIZAN PR I (Wide Research), 38c1ae0..13281e9 (5ee180f fdb0861 13281e9)

## VERDICT: ALLOW (no spec clause unmet; limits and low findings below)

Probes: S/i6/p.py, q.py, r.py (S = scratchpad). "Off" = MIZAN_IQTIBAS=off, MIZAN_HADITH_INDEX=off, empty data dir. Code read: backend/wide/plan.py (lone_sentence, _around, _where, _CLAUSE_BREAK, elsewhere), backend/tadbir/quran.py (translit, _skeleton, _devanagari_number), backend/wide/scripture_words.py.

## 1. Yes-no cell: FIXED
plan.py lone_sentence picks the sentence by `_speaks_of(item, sentence)`; no sentence names it -> None -> `sources_not_loaded` at the check_row call (plan.py ~889).
- Ayah first, then "Stripe is a private company." -> quote "Stripe is a private company." (previous BLOCK probe, now fine). Ayah after, ayah on both sides: same.
- "Allah is the Light ... earth. It is a private company." (pronoun only) -> found False, note not_verified. "It is a private company." alone -> same. Never sentences[0].
- Two sentences name the item, first one scripture-like ("Stripe is the Light of the heavens and the earth, the lamp is in a glass. Stripe is a private company."): quote = "Stripe is the Light of the heavens and the earth" (48 chars). The first naming sentence wins. That is the stated limit (scripture that itself names the item), bounded to one clause of at most 80 characters. Real case: item "Ibrahim", page "Mention in the Book Ibrahim; indeed he was a man of truth..." -> quote "Mention in the Book Ibrahim" (27 chars). Low, accepted.

## 2. Value's own clause: FIXED within the bound
CLAUSE_LETTERS = 80 (plan.py ~630); breaks at `, ; — – :` ` - ` and the Arabic comma (not inside 9,400, "15 March, 2010", `https://`).
- 79/80-character sentence incl. period: kept whole (<= 80). 81+: a word-boundary window around the value ("Stripe raised 2010"). Bound is on the clause, <= 80 in every probe, never over.
- No separators, long: windowed around the value; kept ("...2010 dollars and many many ..." about 80).
- `; Allah is the Light ...` and `، Allah is the Light ...` (Latin text + Arabic comma): quote "Stripe raised 2010 dollars". url cell with comma/em dash: same, ayah cut.
- Urdu-script sentence: dropped `scripture` (Arabic script never kept). Pure Arabic: `sources_not_loaded`.
- Same clause as the value ("... 2010 dollars and Allah is the Light of the heavens and the earth.", 77 chars): kept. Documented limit, bounded at 80.
- Date "15 March 2010" and "2010": kept hasan. Date "15 March, 2010" in one probe (comma inside the date): dropped `sources_not_loaded`, fail-closed, no leak.
- Low note: window cut for yes-no falls back to `clause.strip()[:80]` which can cut mid-word; harmless.

## 3. Hindi surah names: FIXED
quran.py `_devanagari_number` (consonant skeleton against SURAHS' own Latin names, ambiguous skeletons removed, no hand list).
- named_surah: सूरह/सूरा यूसुफ 12, मरयम/मरियम 19, इब्राहीम/इब्राहिम 14, लुक़मान/लुकमान 31, अल-बकरा 2, बकरा 2, फ़ातिहा 1, यासीन 36, ताहा 20, नूर 24, रहमान 55, कौसर 108, "सूरह यूसुफ 12:4" -> (12, 4). plan.reading on such items -> "deen".
- Bare names (यूसुफ, मरयम, इब्राहीम, लुकमान, ताहा) -> None. People list [इब्राहीम, सारा, जॉन], [यूसुफ, मरयम, लुक़मान, ताहा], [राम, श्याम], [Yusuf, Maryam] -> reading None (no 409). Maryam Mirzakhani in Devanagari -> None. "सूरह" alone, "सूरह हुसैन", "सूरह सारा", "सूरह कमल" -> None.
- कुरान, कुरआन, क़ुरान, कुरान शरीफ, कुरान की आयत, कुरान मजीद read as Quran column word. Ordinary: किरण, कराना, करान, कुरुक्षेत्र not read.
- "सूरह" before a non-surah word that happens to sound like one: "सूरह राम" -> 30 (Rum), "सूरह जॉन" -> 72 (Jinn), "सूरह दुकान" -> 44. Fail-closed, only after the explicit context word; low.
- Misses (low, not named by the spec): "सूरह तौबा" -> None (Tawbah). "सूरह कमल" None is correct.
- Over-reads as Quran column word (fail-closed, column only): कुर्सी, कुरकुरे. Low.
- No hand-written name list added: confirmed in the diff (only a letter table plus skeleton against SURAHS).

## 4. Wrong-unit number: FIXED for the named case
`elsewhere()` in `_stands_for` (plan.py ~510): a bare number followed by an informative non-column word, with a rival number in the sentence, is not the column's.
- "Stripe funding: 8,000 employees and $9.4 billion raised." value 8000 -> daif (reading), quote "8,000 employees and $9.4 billion raised." (not hasan). Value 9.4e9 -> found, daif (no column description; not dropped).
- Lone "Stripe has 8,000 employees." Funding 8000 -> daif (no rival). "Stripe raised 8,000 dollars in funding." -> hasan (correct, kept).
- Currency in another script/word: "8,000 रुपये and 9 employees", "8,000 rupees and 5 employees", "euros", "yuan": daif, found True (a correct figure downgraded, never dropped). "8,000 million dollars, 9 offices": dropped not_verified (scale word, pre-existing behaviour). "8,000 USD, 5 employees": daif.
- Nothing correct dropped in my probes. Cost: a right number with a non-listed currency word and a second number is da'if rather than hasan; acceptable fail-down.

## 5. Earlier closed items: hold
Diff touches only plan.py, quran.py, scripture_words.py (plus docs, tests). run.py, main.py, amanah, approvals untouched. Probes: free-text cell with no sources -> `sources_not_loaded`; number/date/url cells keep no ayah from the next sentence (probes above); ruling referral and Amanah/quote-in-page tests pass in the suite (scripture_columns output for ruling unchanged by code path). The `flagged` note appeared for a no-separator filler page (Amanah neutralize of my repeated filler) and is the existing fence.

## Test changes (git diff 38c1ae0..HEAD -- tests/)
- Renamed `..._arabic_or_long_keeps_no_arabic_quote`: Arabic half still asserts drop `sources_not_loaded`. The long half moved from "dropped" to `found True and len(quote) <= CLAUSE_LETTERS`. Justified by the new spec (windowed clause, not a drop). Weak point: it does not assert the quote still holds the value or omits the filler; the separate `test_a_long_clause_is_cut_to_a_window_around_the_value` does assert "2010" in the quote. Verdict: justified, not a loosening to pass.
- New tests cover yes-no ayah-first/after/both, pronoun-only drop, clause `;`/`,`/em dash, Hindi names with and without context, people list (no 409), Devanagari Quran spellings, wrong-unit numbers. UNIT_CELLS only asserts the wrong ones are daif; the "right" rows assert found True only (not hasan), so correctness of hasan for right units rests on my probe above. Minor.
- The previous review's gap (yes-no ayah-first, Hindi सूरह यूसुफ) is now tested.

## Gates
- ruff check backend tests/test_wide.py: All checks passed. ruff format --check on touched files: 7 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success: no issues found in 378 source files.
- pytest tests/test_wide.py + sidq + iqtibas + hadith_index + fihris + api_reference, fresh MIZAN_DATA_DIR, under the flock: 338 passed in 33.62 s.

## Findings, ranked (none blocking)
1. Low: scripture text that itself names the item or sits in the value's clause is kept, <= 80 chars (documented limit).
2. Low: "सूरह तौबा" not read as a surah; "सूरह राम/जॉन" over-read as Rum/Jinn (after explicit context word).
3. Low: कुर्सी, कुरकुरे column names over-read as Quran (fail-closed).
4. Low: correct number with a non-listed currency word plus a second number is da'if, not hasan.
