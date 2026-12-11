# Finished files (Sina'ah - صناعة)

A person asks for a file and gets a real one to download: a slide deck now; a
spreadsheet, a Word or PDF document, an image and a hosted site are the later steps of
this work. `backend/sinaah/`, the `make_slides` tool, the `/api/files/*` routes in
`backend/api/main.py`, and the card under the answer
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
`image_not_found`, `hadith_not_found`, `not_a_reference`.

## Quran and hadith only from the source

A file's Quran and hadith text comes only from MIZAN's sources (`tadbir/quran.py`,
`tadbir/hadith.py`), by reference: a slide names `quran: "2:153"` (a range such as
`"112:1-4"` too) or `hadith: "Bukhari 1"`, and MIZAN inserts the Arabic, its
translation, the reference and where to read it, exactly as the source gives them. A
hadith comes with its grade.

Before anything is rendered, `sinaah/scripture.refuse_written` reads every line the
model wrote (titles, bullets, notes, chart labels, alt text) and refuses the whole spec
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
| `GET /api/files/{id}` | The card: title, `format` (`slides`), chat, time, `content_type`, `size`, `filename`, `forms` (its own first), `sizes` |
| `GET /api/files/{id}/download?form=pptx\|html` | The bytes, `Content-Disposition: attachment` with the title as the name, `Cache-Control: private, no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff` |
| `DELETE /api/files/{id}` | `{removed: true\|false}` |

The security-headers middleware keeps a route's own `Content-Security-Policy` and
`Referrer-Policy`, so a download's stricter policy is not replaced by the app's.

## In the chat

When `make_slides` saves a file during a chat, the answer carries its id like any
artifact. Under the answer, `MessageArtifacts` asks `GET /api/files/{id}` once and shows
a card: what was made and its size ("Slide deck · 44.5 KB") and one download button per
form ("Download … as PowerPoint (.pptx)", "… as Web page (.html)"). The bytes are
fetched with the person's own credentials and saved under the server's name; a failed
download says why and that the Files page has it too. Finished files stay out of the
artifacts panel (`utils/artifacts.ts`).
