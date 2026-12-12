# Fifth review of MIZAN PR I (Wide Research), range 892aa8e..HEAD (9d848d9 9a73366 d4c8d67 df1ace8 38c1ae0)

## VERDICT: BLOCK (two narrow spec misses: yes-no quote under N1, and the Hindi surah name; both small fixes)

Probes are in `S/i5/*.py` (S = the scratchpad). "Off" = MIZAN_IQTIBAS=off, MIZAN_HADITH_INDEX=off, empty data dir (`sources_ready()` False). "Loaded" = real Quran editions, hadith books, Fihris from `S/i4data3`. The old tree for comparison is `S/i5/oldtree` (892aa8e).

## Items

### N1 (indexes off): MOSTLY FIXED, two residues
Fixed: `plan.py` `lone_sentence` + the `check_row` branch (plan.py ~816). Probe `n1.py`, all four cell types, ayah (English), Roman-Urdu ayah and hadith in the NEXT sentence: the quote is the value's own sentence only (38 chars, no ayah). Arabic script in the sentence or in the value: dropped `scripture`. 241 chars: dropped `sources_not_loaded`; 239 and 240 kept (bound is `LONE_SENTENCE = 240`, off by one in nobody's favour). Date cells with the ayah around: dropped `not_verified` (my date sentence was loosely worded; no leak either way).

Residue 1 (BLOCK, narrow): a yes-no cell keeps the AYAH as its quote when the helper's quote starts with it.
- `plan.py` `lone_sentence`: for `yes-no` the chosen sentence is simply `sentences[0]` of the kept span (`kind == "yes-no" or in_sentence(...)`).
- Failing input (`yn.py`, off): column Public, yes-no, value False, helper quote = page = "Allah is the Light of the heavens and the earth. Stripe is a private company."
- Result: `found=True, grade daif, note reading, quote = "Allah is the Light of the heavens and the earth."`. The stored quote is the scripture sentence and not the one about the item. The same with the Roman-Urdu Basmala or a hadith first (probe `n1.py` shows yes-no/*/before keeps 48, 69, 119 characters of scripture).
- Spec clause broken: "a yes-no cell keeps at most the one sentence holding its value ... otherwise dropped". With the ayah after the item sentence it is fine (quote = "Stripe is a private company.").
- Fix: for yes-no choose the sentence `_speaks_of(item, ...)`, or drop to `sources_not_loaded` when the first sentence is not about the item.

Residue 2 (should-fix, documented limit): ayah text in the SAME sentence as the value is kept, up to 240 characters.
- Off; number, value 2010; page "Stripe raised 2010 dollars in funding; Allah is the Light of the heavens and the earth." -> found, hasan, quote contains the ayah (also with ", and", Roman Urdu, and a hadith: 91 to 162 chars). Same for url ("... ; Say, He is Allah, the One, Allah, the Eternal Refuge.").
- The spec literally allows "the one sentence holding its value", so this is the accepted bound, not a block. Severity: low-medium. A cheap improvement is to cut the sentence at the clause around the value, or to drop the text and keep the link.
- A short scripture sentence that itself holds the value ("Stripe: Verily, with hardship there is ease ... Stripe has 2 offices.") was kept only as its own sentence ("Stripe has 2 offices."). Where the scripture sentence IS the value's sentence (the value inside an ayah) my probes ended `not_verified` (column word missing), so I could not make a leak there; rate it the same low severity as residue 2.

### Bare surah names: MOSTLY FIXED, one named case missed (BLOCK, narrow)
`quran.named_surah` (quran.py ~263-285), probes `sur.py`, `sur2.py`.
- Start is not blocked for: [Ibrahim, Sara, John], [Yusuf, Maryam, Luqman, Taha] (`plan.reading` is None), Taha Hussein, Yusuf Islam, Maryam Mirzakhani, Luqman Hakim, Al-Hadid Steel, Al-Noor Foundation, Al-Masjid, Al-Qaeda, Muhammad Ali.
- Read as scripture: "Surah Yusuf", "surat yusuf", "Sura Maryam", "Al-Kahf 18:10", "Yusuf 12:4", "Yusuf 4", "Maryam 19", "Taha 20", "Al-Fatiha", "Alfatihah", "Al-Baqarah", "سورة يوسف", "سورہ مريم". `plan.reading(...)` is "deen" for these.
- MISSED: "सूरह यूसुफ" (spec names it): `named_surah` -> None, `plan.reference` -> None, `plan.reading` -> None, so a Hindi table of surah items is researched on the web. Also "सूरह मरयम", "सूरह इब्राहीम", "सूरह अल-बकरा", "सूरह लुक़मान", "सूरह यूसुफ 12:4" through `named_surah` (only `parse_reference` finds the last). Found: सूरह फ़ातिहा, यासीन, बकरा. The cause is the Hindi name table (no Hindi spelling of Yusuf, Maryam and others), not the new context rule; 892aa8e had the same gap. The test added for `सूरह यासीन` passes, so the spec's own example is untested.
- Al-Hadid alone ("Al-Hadid") reads as the surah (the "Al-" rule), as the spec asks; "Al-Hadid Steel" does not.

### Hindi and Urdu over-refusal: FIXED, recall held
- Own sentences (not from the repo's seeds), loaded: Hindi 0/10 flagged (the old tree flagged 2/10); Urdu 0/8 (old 0/8); English 2/5 flagged ("The light of the shop window showed the way for the travellers at night." and "The earth was covered with snow and the heavens were grey all week." - both written with scripture words on purpose; fail-closed).
- Recall, loaded: 80 random ayahs per edition verbatim in Hindi, Urdu, English: 80/80 each (old 80/80). With every 4th word dropped, and with the ends trimmed: Hindi 78/80 and 80/80 (old 80/80 and 80/80), Urdu 80/80 both. A 2-in-80 recall drop in Hindi, in a measure that is loose by construction; I rate it acceptable.
- Real ayahs by my own wording: Urdu 2:255, 103, Hindi 2:255, 103, Arabic 112, English 24:35, Bukhari 1 in English and Urdu: caught. NOT caught (same as the old tree): my own Hindi wording of 112, a Roman-Urdu Kursi, a Hindi hadith 1 wording. Old tree also missed Urdu 112 (new catches it). These are loose retellings, not a regression.
- Not run: nothing needed the network; every check used `S/i4data3`.

### Numbers: correct ones are kept; some wrong ones are still hasan
`num.py` (loaded).
- Funding examples: "Stripe has raised $9.4 billion." / "taken in $9.4B" / "received $9.4B" / "Stripe, founded in 2010, has raised ..." all kept, da'if (reading) with no column description; hasan with "raised a total of ... in funding", "funding total is", or "Total raised" described. Wrong values: Funding=2010 for the "founded in 2010" sentence is da'if; Funding=8000 for "has raised $9.4 billion and has 8,000 employees" is da'if; Revenue=95B for "valuation is $95B, and its revenue is $14B" is da'if. Nothing correct is dropped.
- Still hasan when the wrong number is NEAREST the column word (your probe), all `found=True, hasan`: Funding=8000 for "Stripe funding: 8,000 employees and $9.4 billion raised."; Funding=8000 for "Stripe raised funds while its 8,000 employees worked; total $9.4 billion."; Revenue=95B for "Stripe revenue, valued at $95B, was $14B."; Employees=14 for "Stripe employees: 14 offices and 8,000 staff." This is the proximity rule's limit (contrived sentences, ambiguous to a person too). Severity: low. The builder's "no wrong hasan" test (`NUMBER_CELLS`) is a list the builder chose, so it proves only that list.
- Nothing is dropped as `not_verified` when the sentence names the item and holds the number (my first batch had no item name in the sentence, a bad probe, ignore it).

### Column names (Quran spellings): FIXED for Latin, partial elsewhere
`cols.py`, loaded and off alike. Read as scripture: Quran, Qur'an, Koran, Qoran, Quraan, Kuran, Kur'an, Kuraan, Qu'ran, Qurʼan, القرآن, क़ुरआन. Not read: Qur-an (hyphen splits it), Coran, Corán, कुरान. Ordinary names kept: Kernel, Karen, Cure, Korean, Kiran, Karan, Quarantine, Quorum, Qatar, Kuwait, Karma, Coronavirus, नाम, देश, शहर, कंपनी, पता. Over-reads: Text, Meaning, Mission statement, Night, Quran Inc, Quran Street (as before, fail-closed). `कुरान` is a spelling of "Quran" that is missed (was missed in the previous review too). Sunnah, Sunnat, Scripture, Fiqh, Fatwa, Dhikr, Duas, तफसीर, सिरत are still missed (out of this spec). `scripture_columns` for 28 deen and ruling column names: identical output to the old tree (ruling stays ruling).

## Regressions against earlier closed items
The diff touches only `plan.py`, `scripture_words.py`, `fihris.py`, `quran.py`, docs, tests, changelog. `run.py`, `main.py`, `amanah`, `approvals` are untouched.
- Ruling referral: unchanged code; the ruling column kinds are identical to the old tree (`rul.py`); the test passes.
- Amanah fencing, no run from page text, cost cap: untouched, tests pass.
- Quote checked against its page (`placed`): unchanged; `lone_sentence` only shortens a verified quote to one of its own sentences.
- Free-text cells with no sources: still `sources_not_loaded` (plan.py ~793); the existing tests pass.
- `Index.held` (fihris) replaces `covered`; `covered` is kept as a wrapper, the fihris test suite passes.

## Test changes (`git diff 892aa8e..HEAD -- tests/`)
Verdict: justified, with two notes.
- Funding=2010 for "founded in 2010": `not_verified` drop -> `found True, daif, reading`. Matches the new spec ("a doubtful number is kept as da'if"). Not loosened without cause.
- Surah spelling tests now use "Surah X" for bare names: matches the new rule; "Yasin", "Fatiha", "Ikhlas" move to the "ordinary name" list. Justified.
- Loosened: the surah test no longer compares the whole `Reference(surah, None, None)`, only `.surah`, so "Yusuf 12:4" can pass. Acceptable, but it no longer asserts that a bare name gives a whole-surah reference.
- New N1 tests use the sentence and the ayah as two sentences, so they cannot see residue 1 (yes-no, ayah first) or residue 2 (ayah in the same sentence). The yes-no N1 case puts the ayah AFTER the value sentence.
- `test_a_wrong_number_is_never_graded_hasan` asserts `len(right_hasan) >= 13` and the wrong list is the builder's own: weak as a measure.

## New findings, ranked
1. (BLOCK, narrow) yes-no cell with the sources off stores the page's ayah as its quote: `plan.py` `lone_sentence` yes-no branch takes `sentences[0]`. Input: quote/page "Allah is the Light of the heavens and the earth. Stripe is a private company." -> quote is the ayah.
2. (BLOCK, narrow, spec-named) "सूरह यूसुफ" (and Hindi Maryam, Ibrahim, Luqman, al-Baqarah) is not read as a surah: `quran.named_surah`/`plan.reference` -> None.
3. (should-fix) Ayah text in the value's own sentence is kept with the indexes off (up to 240 chars): "Stripe raised 2010 dollars in funding; Allah is the Light of the heavens and the earth."
4. (low) Nearest-word wrong numbers stay hasan: Funding=8000 for "Stripe funding: 8,000 employees and $9.4 billion raised."
5. (low) कुरान, Qur-an, Coran not read as Quran; Hindi recall dropped 80 -> 78 of 80 on a loose copy.

## Gates (worktree /home/user/wt/mizan-wide, HEAD 38c1ae0)
- `ruff check backend tests/test_wide.py`: All checks passed. `ruff format --check` on the touched files: 8 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success: no issues found in 378 source files.
- `pytest tests/test_wide.py tests/test_sidq*.py tests/test_iqtibas*.py tests/test_hadith_index*.py tests/test_fihris*.py tests/test_api_reference.py` (fresh MIZAN_DATA_DIR, under the flock): 301 passed in 47.01 s.

## What flips this to ALLOW
Fix 1 (for yes-no keep the sentence that names the item, else drop `sources_not_loaded`) and 2 (read the Hindi spelling of the surah names, or at least "सूरह <name>" with the Hindi word as the context, even when the name is unknown), each with a failing-first test; 3 to 5 may ship as documented limits.
