# Fourth review of MIZAN PR I (Wide Research), range 53d48e2..892aa8e

## VERDICT: BLOCK (one narrow blocker, N1; everything else is should-fix or a documented limit)

Probes live in `S/i4/*.py` (S = the scratchpad). "Loaded" means the real Quran editions, hadith books and Fihris from `S/i4data3`, read through `run._warm_indexes()` (it returned True). "Unloaded" means MIZAN_IQTIBAS=off and MIZAN_HADITH_INDEX=off with an empty data dir (`plan.sources_ready()` False).

## Third-review findings

### B1 (no indexes): PARTLY FIXED, see N1
- `plan.check_row` (plan.py ~717) now drops every text cell when `not sources_ready()` and the column is not scripture-asking (note `sources_not_loaded`).
- Probe `vals.py unloaded`, columns Notes, Sunnat, سنت and Summary, with English and Roman Urdu translations, altered and exact ayah and hadith, paraphrase and Hindi: all `found=False`, `sources_not_loaded`. A "Verse" column: `scripture`. Fixed for free text under any column name.
- A numeric column is still kept. With the sources unloaded its quote carries the page's ayah text (N1).

### B2 (one-word and non-Latin names): MOSTLY FIXED (`scripture_words.py`)
Read as scripture: Verse, Ayah, Ayat, Hadith, Dua, Surah, Tafsir, Tafseer, Hadees, hadis, Quran, Sura, Verses, Ahadith, آیت, حدیث, دعا, سورة, آية, الحديث, تفسير, دعاء, قرآن, نماز, سورہ, आयत, सूरह, हदीस, दुआ, सुन्नत, क़ुरआन.

Stated misses confirmed, plus others (`cols.py`): Sunnah, Sunnat, Scripture, Qur'an, Koran, Fiqh, Fatwa, Dhikr, Duas, صلاة, سنت, سنة, فتویٰ, तफसीर, तफ़सीर, कुरान. (With the sources loaded, "Scripture" and "Sunnah" may be read by the texts measure; I did not re-measure that.)

Does a missed name still let altered scripture through? Probe `vals.py loaded` and `vals2.py`, column Sunnat / Notes / Summary (a missed or neutral name), real editions. The result is the same under a neutral name and a missed one, so the name now adds little.
- Caught as `scripture`:
  - exact English ayah (24:35, Kursi)
  - ayah with "Light" changed to "Sun"
  - Kursi altered
  - short ayah ("with hardship comes ease")
  - Arabic, exact and altered
  - Hindi and Urdu script translations
  - exact hadith (Bukhari 1, 13, 52)
  - "dislikes" for "likes"
  - Bukhari 52 reworded
  - Roman Urdu Basmala (`vals.py`) and a Roman Urdu "Sabr" sentence
- Kept as hasan (missed):
  - hadith paraphrase: "No one is a true believer until he wants for his brother what he wants for himself." Not caught under any column name.
  - Roman Urdu/Hindi translations of ayat: Fatiha ("Tamam tareefein Allah ke liye hain ..."), Asr ("Zamane ki qasam ..."), Kursi ("Allah ke siwa koi ma'bood nahi ..."), Ikhlas ("Aap kahiye ke Allah ek hai ..."), Roman-Hindi Kursi, and a Roman Urdu 24:35. 5 of 7 not caught, kept as hasan. (B2/B4's own example, the Basmala, is caught.)
  - French translation of Ikhlas (no edition in that language).
- The docs state the Roman Urdu limit ("can still be missed"). It is a documented limit of an open-ended check, not a regression. I rate it should-fix: it is not an altered ayah or hadith, but a translation text graded "in the page's own words".

### B3 (surah names): FIXED for the listed spellings; one harmful side effect (see S2)
Fatiha, Yasin, Maryam, Al-Fateha, Alfatihah are read. "Sad", "Qaf", "Hud" and "Nas" with no article are not.

### B4 (translation Fihris finds as an ayah): FIXED for the verbatim translations I tried (English, Hindi, Urdu script). Over-reads Hindi (S1).

### F3-F6 (the earlier lesser findings): item 5 (a column decides only itself) is FIXED.
- `scripture_columns` and `work()` leave the column out of the brief. The ruling-only table gives a 409 `wide_deen`, and nothing queues.
- Item 6 is only PARTLY FIXED. See S3 and S4.

## New findings, most severe first

### N1 (BLOCK, narrow): with no indexes, a numeric (or date, url, yes-no) cell keeps the page's own scripture text as its stored quote
- Where: `plan.check_row` skips the `sources_not_loaded` drop for non-text columns. `plan.evidence` returns the helper's whole quoted span, up to 3 sentences / 1,000 characters. `scripture(kept.quote)` is blind to English wording when the indexes are off.
- Failing input (`vals.py unloaded`):
  - column Funding, type number, value 2010
  - page "Stripe raised 2010 dollars in funding. Allah is the Light of the heavens and the earth. The example of His light is like a niche within which is a lamp; the lamp is within glass."
  - quote = both sentences
  - Result: `found=True, grade hasan`, and the stored quote contains the ayah.
  - The same holds for the altered ayah and for a hadith, whose quote is also kept.
- Rule broken: "If the sources are not loaded, no helper text that could be scripture is kept". The stored quote is text chosen by the helper and shown in the cell, and the card says "numbers, dates and links may stay".
- Fix: when `not ready`, keep a non-text cell only with the single sentence that holds the value, or drop the quote and show only the link. Add a failing-first test with the indexes off.

### S1 (should-fix, usability): ordinary Hindi sentences are read as scripture
`plan._an_ayah_says` flags 4 of 6 ordinary Devanagari company sentences, for example "कंपनी की स्थापना 2010 में हुई थी।", "स्ट्राइप का मुख्यालय दिल्ली में है।" and "इसके संस्थापक पैट्रिक और जॉन कॉलिसन हैं।". Urdu: 1 of 3. Arabic and Roman: 0. English: 1 of 15 ("The light of the lamp shows the way for the travellers ..."). Result: on the web path, Hindi text cells are mostly dropped as `scripture`. The column names "नाम" and "देश" also read as scripture. Fail-closed, but a Hindi table is nearly empty. The 14 ordinary lines measured in the docs were English.

### S2 (should-fix): a bare "Ibrahim", "Yusuf", "Maryam", "Luqman" or "Taha" among the items makes the whole table "about the deen" and it cannot start
`plan.reading` (`reference(item)`) for items [Ibrahim, Sara, John] with columns Birthplace and Occupation gives kind `deen`. Every column is left for your own sources, and `/start` returns 409 `wide_deen` because no column is text-from-source. The message is generic and does not name the item. One Yusuf in 50 employees blocks the run, and the person has no way to override it except renaming the item. The docs call it a stated false positive. It is safe, but the card should name the item. "Ibrahim Lincoln", "Muhammad Ali", "Ahmed", "Noor" and "Hud" are fine.

### S3 (should-fix): the number-column rule drops common correct cells
Sentence needs an informative word of the column's name or description (`_column_in`). Dropped as `not_verified`:
- Funding (no description) with "Stripe has raised $9.4 billion", "taken in $9.4B", "received $9.4B"
- Price with "costs $20 per month"
- Population with "3 million inhabitants"
- Hindi "9.4 अरब डॉलर जुटाए" for Funding
- Headcount with "8,000 employees", unless the description says "Number of employees"

Kept: Revenue, Employees, Founded, Valuation, Market cap, Rating, Stars. The docs say to describe the column. Acceptable as fail-closed, but the "Funding" and "raised" case is the textbook one.

### S4 (should-fix): wrong numbers are still kept, the same as in the third review's F2
Column word anywhere in the sentence plus any number in it. All come back `found=True, hasan`:
- Funding=2010 for "Stripe, founded in 2010, has raised $9.4 billion."
- Funding=8000 for "... raised $9.4 billion and has 8,000 employees."
- Revenue=95B for "revenue was $14B and its valuation is $95B."

"Funding=2010" for plain "founded in 2010" is fixed. Text: "by" and "Elon Musk" are not verified (fixed); "Go" is dropped (a short word). A text value on a multi-item sentence is kept: HQ=Boston from "Stripe ... San Francisco; Plaid is in Boston.", and Founders=Apple from "former Apple intern".

### S5 (should-fix): over-refused column names
Of 128 ordinary names I tried (`cols.py`), 12 were read as scripture and refused: Company mission, Quote of the CEO, Prayer room, Meaning, Faith, Text, Faith-based, Prayer, Mission statement, Allah, Night, Religious affiliation (9%). Text "refused" means no helper cell, the card names the column, and the rename route works. Tolerable for a fail-closed rule, but "Text", "Meaning" and "Mission statement" are common names, and the Hindi names "नाम" and "देश" count too. The builder's own measure (7 of 206) is lower than mine, so my list is harsher. The rename path keeps this from being a block.

### N6 (note)
- `_public` now runs `scripture_columns` (Qasd per column, about 41 ms for 12 columns) on every run read. A list of 100 runs would cost a few seconds if serialized.
- The ruling-only card message (`scripture_columns_message`) has no scholar referral; the run's final answer does (`run.summary`, test at test_wide.py:1216).

## Earlier closed items on the final tree
- Ruling referral: kept. `summary` adds it for `deen.kind == ruling` or any `ruling` column; the test asserts `outcome["result"].endswith(referral)`.
- Amanah fencing, no run started from page text, the cost cap and quote-vs-page checking: untouched by the diff apart from the cell flow; the existing tests pass (239).
- Cost cap and the Start-time estimate wording: `run.py` and `main.py` unchanged in those parts.

## Test-change verdict: justified, nothing loosened without cause
`git diff 53d48e2..892aa8e -- tests/` removes only these lines:
- The number-format test now uses its own column with a description ("raised, margin, tower ...") so it tests only the written forms, since the column rule has its own new tests.
- The no-Quran-text Arabic test expects `sources_not_loaded` for free text. That is the new rule, not a weakening; the "belief" cell is still `not_kept`.
- The ruling-start test: `deen` is now None and the ruling column is named on the card, `wide_deen` 409 and an empty queue are still asserted, and the referral moved to the run result test.
- The two `reading` tests become `reading is None` plus `scripture_columns == {...}` (the column now decides only itself).
- The `founders` assertion became NOT_LOADED when no sources are read; the fixture also loads Fihris.
No assertion was dropped that is not covered elsewhere.

## Gates (worktree /home/user/wt/mizan-wide, tree 892aa8e)
- `ruff check backend tests/test_wide.py`: All checks passed. `ruff format --check`: 6 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success: no issues found in 378 source files.
- `pytest tests/test_wide.py tests/test_sidq*.py tests/test_iqtibas*.py tests/test_hadith_index*.py tests/test_fihris*.py tests/test_api_reference.py` (fresh MIZAN_DATA_DIR, under the flock): 239 passed in 47 s.

## What flips this to ALLOW
Fix N1: with the Quran and hadith sources not ready, keep a non-text cell's quote only as the single sentence that holds the value (or drop the quote text), and test it with the indexes off. S1 to S5 may ship with the documented limits.
