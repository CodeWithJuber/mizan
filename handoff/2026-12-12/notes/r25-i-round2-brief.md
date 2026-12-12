# Brief: PR I (Wide Research), finish the second review round

You take over from a builder that stopped (usage limit) after committing the first of four fixes.
Worktree: `/home/user/wt/mizan-wide`, tip `6dc8074` ("bind each value to its page's own sentence
about the item"), clean tree. Read
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-common.md` (machine
rules), then the section "# Re-review of 930ae66" at the end of
`.../scratchpad/review-i-report.md` (the four findings R1 to R4, with probes in
`.../scratchpad/iprobe/tree2/tests/`), the end of `.../scratchpad/r22-pri-report.md`, and
`git -C /home/user/wt/mizan-wide show --stat 6dc8074` to see what R1 already did. Decisions: this
branch's numbers will be renumbered later; record new ones as D-0310 onwards.

## Check R1 first

Read `6dc8074` against R1 as written below. If any part is missing, finish it test first before R2.

R1 (BLOCK): a value must be bound to its quote. MIZAN takes the page's whole sentence around the
match (its own sentence split on the fetched text) and keeps that as the quote, so a fragment or a
single word is never evidence. Text, date and url cells: the folded value, or its distinctive words
(names, numbers), must be inside that sentence. Number cells: the number must be in the sentence (the
usual written forms; say which you accept); otherwise the cell is not verified. Yes/no cells and the
helper's own readings are never counted as checked: graded as the helper's reading with the sentence
shown, or supported only when MIZAN's existing NLI check (`ahl_dhikr.judge`, its existing rules)
entails it. The summary line and the CSV/spreadsheet tell apart values in the page's own words, the
helper's readings, and values not verified. A sentence about another item on the same page does not
support this row. The reviewer's `WEAK_*` probes must now fail.

## R2 (BLOCK): Quran and hadith text can still reach a cell through the web path

- A companies table with a column "Relevant ayah" (or verse, hadith, dua, surah, tafsir, in English,
  Roman Urdu, Urdu or Arabic) reads as not about the deen, so helpers go to the web. Read each column
  on its own (name plus description) with the `deen` and `ruling` facets and Qasd's intent as well as
  the whole request; a column that asks for scripture is never sent to a helper: it is filled only from
  MIZAN's own sources by reference, or left empty with the reason, as a deen table's cells are.
- Items that name a surah ("Al-Fatiha", "Al-Ikhlas", "Al-Baqarah 255") are not recognised by
  `quran.parse_reference`. Use the surah index MIZAN already has (the source's own names, with the
  usual Latin spellings folded) so such an item is a reference; with a neutral request it must not go
  to the web as an ordinary name.
- `plan.scripture()` misses English translations with no reference (the Basmala, Ayat al-Kursi,
  "Actions are judged by intentions…"). In `check_row`, a value that Iqtibas reads as an edition's
  words or that the hadith index finds as a narration is scripture: never kept in the helper's
  wording; replaced by the source text with its reference, or dropped with the reason. If neither
  index can decide, refuse any helper cell in a column read as Quran or hadith. Keep failing closed
  when the indexes or facet models are not loaded.
- Combined test: a helper returns its own English wording of an ayah with a web link in a neutral
  table; the cell is not kept.

## R3 (should-fix): non-Latin column names collide

`plan.py` `_key` keys every non-Latin column name to "column". Key by a Unicode-aware slug or by
position, with a test of two Arabic-script and two Devanagari columns, and make sure stored runs from
before the change still load.

## R4 (should-fix, money wording): the estimate is not an upper bound; the cap is

Either tie the run's cap to the estimate (min of the cap and the estimate with a stated margin) or
have the card say both plainly: "about $X" for the estimate and "never more than $Y" for the cap,
administrators included. Test the card's words and that spend cannot pass the stated maximum.

## Rules beyond the common file

No word list where the code already has an evidence model or a source index for the job. Outside
text never chooses an action. Quran and hadith text only from the source. One commit per finding.

## Checks

ruff, the format check, `PYTHONPATH=backend:. mypy backend/`, your wide test files in hybrid mode
(pytest runs of at most 5 files, `MIZAN_DATA_DIR` in the scratchpad, once more with
`/proc/mizan-nope`), frontend typecheck, lint, Vitest, build and size if the page changed,
`forge precommit`. Docs in the same change.

Append "## Review fixes (second review)" to `.../scratchpad/r22-pri-report.md`: per finding, the rule
chosen, the tests that failed first, what the rule cannot catch, and check output tails.
