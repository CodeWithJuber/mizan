# Finished files (Sina'ah - صناعة)

A person asks for a file and gets a real one to download: a slide deck or a
spreadsheet made in the chat, or one of their Writing documents as Word or PDF (see
below); an image and a hosted site are the later steps of this work. `backend/sinaah/`, the `make_slides` and `make_spreadsheet` tools, the
`/api/files/*` routes in `backend/api/main.py`, and the card under the answer
(`frontend/src/features/files/FileCard.tsx`).

## The model fills a spec; MIZAN renders the file

The model never writes file code (no python-pptx calls, no HTML, no formulas). It fills
a **typed spec** (`sinaah/spec.py`, Pydantic, `extra="forbid"`), and MIZAN checks it and
renders the file on the server:

- Every string is bounded and refused when it holds a control character; every number
  is finite. Unknown keys are refused, so a spec cannot smuggle markup or code.
- Numbers are written as given: a whole number as its digits, any other number in
  Python's shortest exact form (`1234567.89`, `0.000123`), never rounded for display.
- What a deck may hold: a title (≤ 200 characters) and subtitle (≤ 300), a language tag
  (`lang`, default `en`), 1 to 40 slides. Each slide: a title, up to 12 bullets of
  ≤ 300 characters, speaker notes (≤ 3,000), and at most one of these: a chart, an
  image, a Quran passage, a hadith.
- A chart is native (editable in PowerPoint): `bar`, `column`, `line` or `pie`, 1 to 50
  categories (≤ 60 characters each), 1 to 6 series of exactly one value per category; a
  pie has one series.
- An image slot names a picture the person already has in MIZAN by its SHA-256 (a chat
  image kept by Basar, `docs/basar.md`) and its alt text. Another person's picture, or
  one that does not exist, is refused with `image_not_found`; the model never supplies
  image bytes.

A spec MIZAN will not render is refused with a typed code and a message the model and
the person can act on: `invalid_spec` (the tool) or 422 (the route), `scripture_written`,
`image_not_found`, `hadith_not_found`, `not_a_reference`, `formula_cycle`,
`formula_too_large`.

## Quran and hadith only from the source

A file's Quran and hadith text comes only from MIZAN's sources (`tadbir/quran.py`,
`tadbir/hadith.py`), by reference: a slide names `quran: "2:153"` (a range such as
`"112:1-4"` too) or `hadith: "Bukhari 1"`, and MIZAN inserts the Arabic, its
translation, the reference and where to read it, exactly as the source gives them. A
hadith comes with its grade.

Before anything is rendered, `sinaah/scripture.refuse_written` reads every line the
model wrote (titles, bullets, notes, chart labels, alt text, a workbook's headers, text
cells and formulas) and refuses the whole spec
with `scripture_written` when:

- it uses letters only the mushaf writes (`muqabala.MUSHAF_ONLY`);
- it gives Arabic under a Quran or hadith reference, as Muhasaba reads a quote;
- a run of at least four consecutive Arabic words is the Quran's own text, once Iqtibas
  has read the editions (`iqtibas.available()`; until then only the first two rules
  apply).

The refusal names where it found the passage and says to give the reference instead.
When a source cannot be read, no file is made (503 `quran_unavailable` or
`hadith_unavailable`).

## Slide decks

`make_slides` (a tool found through `mizan_discover_tools`; an edit to the person's own
store, so it runs in `auto` and `auto_edits`, is asked in `ask`, refused in `plan`, and
goes ahead unattended) and `POST /api/files/slides` render one deck spec into two forms:

- **PowerPoint (`.pptx`)**, by python-pptx: 16:9, a plain theme from MIZAN's brand
  tokens (near-white page, near-black text, the gold as a short rule under each title),
  bullets as real bullets, charts as native charts, speaker notes in the notes pane,
  pictures fitted to the slide with their alt text. Right-to-left titles and bullets
  (Arabic, Urdu) are right-aligned and marked `rtl`, with the rule mirrored.
- **A web page (`.html`)**: one self-contained file, no scripts and nothing fetched
  (styles inline, pictures as `data:` images), every word escaped, `dir="auto"` on every
  block, a chart as a captioned table with its numbers, the speaker notes in a folded
  row, light and dark, readable on a phone and printable one slide a page. Served with
  `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:;
  sandbox`, so a deck opened in the browser can run nothing.

## Spreadsheets

`make_spreadsheet` (found and approved like `make_slides`) and
`POST /api/files/spreadsheet` render one workbook spec into an **Excel file (`.xlsx`)**
with openpyxl (`sinaah/sheets.py`):

- A workbook has a title, a language tag and 1 to 10 sheets; at most 100,000 cells in
  all, counted before any cell is read. A sheet has a name (Excel's rules: 1 to 31
  characters, none of `[ ] : * ? / \`), 1 to 50 column headers (shown bold on a quiet
  fill, the first row frozen) and up to 2,000 rows of no more cells than headers.
- A cell is a number (written exactly as given), `true`/`false`, text (≤ 1,000
  characters), empty (`null`) or a formula, `{"formula": "=SUM(B2:B9)"}`.
- **Text is always text.** A text cell that starts with `=`, `+`, `-` or `@` (or a tab
  or carriage return) is written as a string with Excel's quote prefix, so it stays
  text when edited and never runs as a formula: outside text such as
  `=HYPERLINK("http://…")` can never become one.
- **Formulas come from an allow-list** (`sinaah/formulas.py`): `SUM`, `AVERAGE`, `MIN`,
  `MAX`, `COUNT`, `ROUND`, `IF`; numbers, `TRUE`/`FALSE`, quoted text (≤ 100
  characters); cells and ranges of the formula's own sheet; `+ - * / ^`, a sign, the
  comparisons `= <> < > <= >=`, parentheses. No other function (`HYPERLINK`,
  `WEBSERVICE`, `INDIRECT` …), no other sheet or workbook (`!`, `[`, `'`), no DDE (`|`),
  no arrays, no names; ranges only inside the five functions that take them; at most
  300 characters and 20 levels of nesting. The model's text is read by a character
  loop and a hand-written parser, never a regular expression, and what is written
  into the file is MIZAN's own spelling of the parsed formula.
- **MIZAN computes every formula itself** as a spreadsheet would (blank and text cells
  left out of ranges, `ROUND` half away from zero, `#DIV/0!`, `#VALUE!`, `#NUM!`, numbers
  shown to 15 significant digits), in dependency order, reading only the sheet's own
  cells, at most 1,000,000 cell reads per workbook (`formula_too_large` beyond). A
  circular reference is refused with `formula_cycle`, naming the cells. The tool's
  result and the route's answer carry `computed` (sheet → cell → value, the first 200
  cells of each sheet), so the answer states the numbers MIZAN computed. The file is
  marked to compute on opening (`fullCalcOnLoad`).
- A sheet may have one **native chart** (`bar`, `column`, `line`, `pie`) of its own
  columns, named by header (`categories`, 1 to 6 `series`, optionally only the first
  `rows`), placed beside the table in the brand's chart colours.
- A workbook in a right-to-left language (`ar`, `ur`, `fa`, `he` …) or with a
  right-to-left title has its sheets right to left.
- The file holds no macro, external link, connection or DDE: openpyxl writes none and
  nothing in the spec can ask for one.

The sandbox image (`docker/Dockerfile.workspace-runtime`) pins pandas 3.1.2 and openpyxl
3.1.5 (with et-xmlfile 2.0.0) and checks their versions when built, so a person's own
code can read and write tables and `.xlsx` files there too.

## Documents: Word and PDF from Writing

A person's own document in Writing downloads as `.docx` or `.pdf` from the editor's
Export menu (`GET /api/writing/{id}/export?format=docx|pdf`). The document is theirs, so
nothing is checked for scripture: an ayah they inserted with **Insert an ayah** is the
source's text, and the `.docx` keeps it to the code point. Arabic and Urdu read right to
left in both forms, and both are made in a bounded process of their own. How each is
made, its limits and its error codes are in `docs/writing.md` (Export). These downloads
are not kept as files: each export is made fresh from the document as it is.

## Where files are kept

- The bytes of each form are kept per person, content-addressed:
  `$MIZAN_DATA_DIR/private/<sha256(owner)>/files/<sha256>.<form>` (`sinaah/store.py`),
  written atomically, each checked against its SHA-256 when read.
- Each file is an artifact of kind `file` in the artifacts store (`api/artifacts.py`)
  with its title, chat, `content_type` and `size`, so the Files list reads it like any
  other artifact. Its content is the index of its forms (hash, type, size, name), never
  the bytes. A file is never changed once made (a new version is refused with 409
  `file_immutable`); asking again makes a new file.
- Limits: `MIZAN_FILE_MAX_MB` (default 25) per file and `MIZAN_FILES_MAX_MB` (default
  500) per person; over either, 413 `file_too_large` and nothing is kept.
- **Erasing.** Deleting a file (`DELETE /api/files/{id}`) removes its artifact and every
  byte no other file of the person names. Mahw (`DELETE /api/chat/{id}`) erases the
  chat's artifacts and then the bytes no kept file names (`removed.files` in its
  receipt). When the artifacts store cannot be read, no byte is removed. The files
  live inside the person's `private/` folder, so erasing an account's `private/`
  folder erases them too.

## Routes

All for the signed-in person, about their own files only; another person's file, or an
id that is not a file, is 404 `file_not_found`.

| Route | What it does |
|-------|--------------|
| `POST /api/files/slides` | `{spec}` → 201 with the file's card |
| `POST /api/files/spreadsheet` | `{spec}` → 201 with the file's card and `computed` |
| `GET /api/files/{id}` | The card: title, `format` (`slides`, `spreadsheet`), chat, time, `content_type`, `size`, `filename`, `forms` (its own first), `sizes` |
| `GET /api/files/{id}/download?form=pptx\|html\|xlsx` | The bytes, `Content-Disposition: attachment` with the title as the name, `Cache-Control: private, no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff` |
| `DELETE /api/files/{id}` | `{removed: true\|false}` |

The security-headers middleware keeps a route's own `Content-Security-Policy` and
`Referrer-Policy`, so a download's stricter policy is not replaced by the app's.

## In the chat

When `make_slides` or `make_spreadsheet` saves a file during a chat, the answer carries
its id like any artifact. Under the answer, `MessageArtifacts` asks `GET /api/files/{id}` once and shows
a card: what was made and its size ("Slide deck · 44.5 KB") and one download button per
form ("Download … as PowerPoint (.pptx)", "… as Web page (.html)", "… as Excel
(.xlsx)"). The bytes are
fetched with the person's own credentials and saved under the server's name; a failed
download says why and that the Files page has it too. Finished files stay out of the
artifacts panel (`utils/artifacts.ts`).
