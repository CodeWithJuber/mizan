# Documents

A person uploads an invoice; MIZAN reads it into fields in the background and checks
them before they are trusted. A model reads the document and **proposes** each value
with the words it read it from; MIZAN decides whether the proposal stands. What does
not pass waits for the person, who corrects it or confirms it. Library → Documents
(`/library/documents`) in the web app; `backend/documents/`.

## What happens to a file

1. **Upload** (`POST /api/documents`, multipart `file`). The kind is read from the
   file's own bytes, never from its name alone: PDF (`%PDF-`), PNG/JPEG/WebP/GIF
   (Pillow), or UTF-8 text (`.csv` kept as CSV). Anything else is refused with 415 and
   says what MIZAN reads. At most 20 MB (413); an empty file is 422; uploads share the
   chat's per-person limit (`MIZAN_CHAT_PER_MINUTE`, 429).
2. **Kept once.** One SQLite file per person,
   `$MIZAN_DATA_DIR/private/<sha256(owner)>/documents.sqlite3`, and the original bytes
   in `…/documents/<sha256 of the file>`. The same bytes uploaded again return the
   first document (`duplicate: true`) and queue nothing.
3. **Queued** on MIZAN's task queue (`docs/task-queue.md`) with the idempotency key
   `document:<owner>:<document id>`, `retry_safe` (each attempt rewrites the same row),
   three attempts, ten minutes each. The key names the row, not the file, so a file
   deleted and uploaded again is read again. If the queue cannot take it, the document
   is `failed` ("use Read it again"), never left waiting; a row left `received` by a
   crash is queued when the same file is uploaded again.
4. **Text.** A PDF's text layer (PyMuPDF, the `knowledge` extra), or the CSV/text
   itself: source `document`. A PDF with no text (a scan) fails with "upload the page
   as an image". An image is copied out by the person's own agent's model (Lisan task
   `transcribe`, Basar's image pipeline: re-encoded, no EXIF): source `model`.
5. **Extraction.** The text, Amanah-guarded as outside data (an instruction inside it
   is neutralised and fenced), goes to the person's default agent's model (Lisan task
   `extract`, their budget through Iqtisad, their consent bound) with
   `documents.invoice.INSTRUCTION`: one JSON object, every value `{value, quote}`. The
   reply must parse (NaN and Infinity refused) and follow `invoice.JSON_SCHEMA`
   (jsonschema; keys outside the schema are dropped); if not, the attempt fails and the
   queue tries again. One attempt reads a document at a time (another returns `busy`),
   and every way an attempt ends (an error, a model that cannot be reached, the time
   limit, a restart) leaves `failed` with the reason, never `extracting` for ever. With
   no default agent to read it, the document fails and says so.
6. **Checks** (`documents.invoice.check`), every one kept with its outcome:

   | Check | Passes when |
   |-------|-------------|
   | vendor / date / total is given | the field has a value |
   | *field* is in the document | its quote is in the text (whitespace and case folded) **and** its value is in its quote: a number as a number in any common writing (`1,234.50`, `1.234,50`, `914,55`, `١٢٣٫٥٠`), a date in either day/month order or with a month name, text of at least two letters or digits; a subtotal, tax or total's quote must also **name** it (hold a word) and hold at most three numbers, so a bare number or a whole table never grounds one; a currency must be a three-letter code written as a word in the quote, or `€`/`£`/`₹` (`$` and `¥` name several currencies and ground none) |
   | line *n*: quantity × unit price = amount | within one cent |
   | the lines add up to the subtotal | within half a cent per line (each line is rounded to the cent), at least one cent; a line with no amount fails it |
   | subtotal + tax = total | within one cent; with no subtotal, **the lines + tax = total** |
   | the total is checked against the subtotal or the lines | fails when the reading gave neither: a total with nothing to add up to it is never valid on its quote alone |
   | the total is more than zero | |
   | the date is a real day, not in the future | one day of grace for time zones |
   | the currency is a three-letter code | `^[A-Z]{3}$` |
   | read from the document's own text | always **fails** for a model-transcribed image: MIZAN cannot check a transcription against the file itself |

   A number that is not finite, is a trillion or more, or is written with an exponent
   (`1e30`) is not read as a number: its checks fail rather than overflow. All pass →
   `validated`; any fails → `needs_review`.

Statuses: `received` → `extracting` → `validated` | `needs_review` | `failed` (with
`error` in words).

## Review

- `PATCH /api/documents/{id}` with `fields`: the person's corrections are checked
  again with the same rules (a number that is NaN or infinite, or a value over 400
  characters, is refused with 422). A corrected value that is not in its quoted words still
  fails grounding, so the document stays to review: MIZAN does not pretend the person's
  value is the document's.
- `POST /api/documents/{id}/confirm` (optionally with corrected `fields`): the person
  confirms; the document is `validated`, `reviewed_by` names them, and any check that
  failed stays listed beside it.
- `POST /api/documents/{id}/retry`: a `failed` document is read again (409 otherwise),
  under a fresh idempotency key; 503 (and the document stays `failed`) if the queue
  cannot take it.
- `GET /api/documents` (newest first, `limit`/`offset`), `GET /api/documents/{id}`
  (fields, checks and the first 20,000 characters of the text), `GET
  /api/documents/{id}/file` (the original as a download, `nosniff`, never rendered in
  MIZAN's origin), `DELETE /api/documents/{id}` (the row and the original).

Every route is the person's own: an id that is not theirs is 404. The worker reads a
document as the owner its task names; that task is made only in code, and
`POST /api/queue/tasks` drops `kind`, `owner` and `document` from its metadata, so no
request can make the worker read a document as someone else.

## Limits and what is not built

- One schema, `invoice`. Other document types would add a schema and its checks.
- Excel (`.xlsx`) is not read: it needs the `openpyxl` dependency, not added.
- A scanned PDF is refused rather than rendered page by page; upload the page as an
  image.
- Line items can be corrected but not added or removed in the web app.
- Grounding proves a value is written in the document beside a word, not that the word
  is the right label: a total quoted from "Subtotal: 871.00" still grounds. The sums
  usually catch it (subtotal + tax = total fails).
- `1.234` is read as one point two three four (three-decimal currencies such as KWD
  write it so), never as 1234; accounting negatives in parentheses, `(100.00)`, are
  read as positive. Both fail a check rather than pass a wrong one.
