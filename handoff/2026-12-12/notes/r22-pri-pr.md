## Wide Research

A table of items by columns, researched on the web by helpers, every cell checked by MIZAN against the page's own sentence and graded (hasan: in the page's words; da'if: the helper's reading). Quran and hadith text never comes from a helper or a page. Details: `docs/wide-research.md`.

### Review fixes
- Fourth review: without the Quran and hadith sources a non-text cell keeps only its own short sentence (superseded by the fifth review: the clause holding the value, 80 characters, no Arabic script); a bare surah name is a name unless it has the word surah, an ayah number or the article; ordinary Hindi, Urdu and English are no longer taken for an ayah (96 ordinary sentences: 19 flagged before, 3 after; the Quran's own translations still 150 of 150); a number is hasan only when it is the number nearest a word of its column, otherwise the helper's reading (30 labelled cells: 0 wrong hasan, none dropped); spellings of Quran read like Quran.
- Fifth review: with the sources off a yes-or-no cell keeps the sentence that names its item and any other cell only the clause holding its value (80 characters; an ayah in the value's own clause is the known limit); Hindi "सूरह यूसुफ" style surah names and Devanagari spellings of the Quran are read through a transliteration, with no name list; a bare number in another unit ("8,000 employees") is not a Funding value (30 labelled cells: 0 wrong hasan, 13 right hasan).
- Known limits (documented): scripture column names no measure reads (Sunnat, Fatwa, Fiqh and others), over-refused names (Text, Meaning, Prayer, Company mission ...) that the card names so they can be renamed, Roman Urdu translations of some ayahs.

### Checks
ruff, `mypy backend/`, test_wide + sidq + iqtibas + hadith_index + fihris + api_reference + tadbir, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`, and under hybrid orchestration.
