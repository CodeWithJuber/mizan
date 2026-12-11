# Writing

A person's own documents, written in an editor in the web app, with MIZAN's help on a
selected passage. MIZAN **suggests**; the person accepts or rejects each suggestion in
the editor. The server never changes a document by itself. Library → Writing
(`/library/writing`) in the web app; `backend/writing/`, the `/api/writing*` routes in
`backend/api/main.py`. "Documents" (`docs/documents.md`) is something else: invoices
MIZAN reads.

## What is stored, and where

- **One SQLite file per person**:
  `$MIZAN_DATA_DIR/private/<sha256(owner)>/writing.sqlite3` (`writing/store.py`), beside
  the person's other private stores. Nothing is created until the person makes a
  document; reading an empty store creates nothing.
- **A document** is `id` (uuid), `title` (≤ 200 characters), `markdown`, `created`,
  `updated` (UTC ISO time with microseconds), and `source`: null, or
  `{chat_id, message_id}` when it was saved from a chat answer.
- **Markdown is the only stored form** (D-0048). The editor (TipTap 3 with
  `@tiptap/markdown`) reads and writes Markdown; versions, the export and a chat answer
  saved as a document are Markdown too. No editor JSON or HTML is ever stored.
- **What the editor keeps.** The editor saves its own Markdown back on the first
  change, so it has a node for every block a stored document can hold: headings,
  lists, quotes, code, links, GitHub-style pipe tables and images
  (`features/writing/extensions.ts`: StarterKit, TableKit, Image, Markdown with
  `gfm`). There is no button to make a table or an image; a document that holds one, a
  saved chat answer for instance, keeps it. The first save writes a table in the
  editor's own layout: each cell padded to its column's width, with a blank line more
  before and after it. A second save changes nothing (`extensions.spec.ts`). Pasted
  HTML with a `data:` image is not taken in.
- **Limits**: 1,000,000 bytes of Markdown (UTF-8) per document (413 `too_large`), 500
  documents per person (409 `document_limit`).
- **Versions**: before a save changes the text, the text it replaces is kept as a
  version, at most once every five minutes of saving; before a restore, always. The
  last 50 per document are kept. `GET /api/writing/{id}/versions` lists them newest
  first (id, time, length, a 160-character preview);
  `POST /api/writing/{id}/versions/{version_id}/restore` makes one the text again, so a
  restore can itself be undone from the same list.
- **Satr is not applied** to a stored document (D-0051): it is the person's own writing,
  and changing it silently would corrupt it. Instead no route logs a document's words:
  a failure is logged by the document id and the error's class only.
- An unwritable data folder answers 503 `store_unavailable`, and nothing is changed.
- Deleting a document (`DELETE /api/writing/{id}`) deletes its versions with it.

## Saving: two tabs never overwrite each other silently

`PATCH /api/writing/{id}` (`{title?, markdown?}`) must carry `If-Match` with the
`updated` time the editor read (428 `if_match_required` without it). When the document
was saved elsewhere since, nothing is saved: 409 `edited_elsewhere` with the newer
`updated`. The editor saves 1.5 s after the person stops typing, one save at a time. On
a 409 it stops saving, keeps every word, and shows **Edited elsewhere: reload or keep
yours**:

- **Reload theirs** loads the newer text into the editor.
- **Keep mine** saves the person's text over it, with the newer `updated` as `If-Match`.

Opening a document saves nothing. Leaving the page sends what is not saved yet, and
closing the tab with unsaved words asks first.

## Every route checks the owner

Every route reads the caller's own store, so another person's document id is 404 ("No
such document of yours"), the same answer as an id that does not exist. The list
(`GET /api/writing?limit=&offset=`, at most 200 a page) gives id, title and `updated`
only, last changed first, with `total`.

## Export, and how the HTML is cleaned

`GET /api/writing/{id}/export?format=md|html|docx|pdf` downloads the document as an
attachment (`filename*=UTF-8''…` keeps a title in any script). The editor's **Export**
menu offers all four. Before a Word or PDF export the editor lists any passage given under a
Quran or hadith reference that differs from MIZAN's source (`GET /api/writing/{id}/quotes`,
`X-Altered-Quotes`), with the source's text, and you choose to replace it or export as it is;
the words are never changed for you (`docs/files.md`).

- **`md`**: the Markdown as stored.
- **`html`** (D-0049): markdown-it-py (CommonMark, `html=False`, so raw HTML in the
  document is shown as text, never passed through) renders it. Then nh3 `clean()` with
  an explicit allowlist of tags and attributes is a second wall: no `script`, `style`,
  `iframe`, `svg`, `object` or any event attribute, and links only to `http`, `https`
  and `mailto`. A link or image address that names a host with no scheme (`//host`,
  or `\\host`, which browsers read the same way) loses its address and keeps its words:
  on a served page it would take the page's scheme, but a saved file opened from disk
  reads it as `file://host`. The page is served with `Content-Security-Policy: default-src 'none';
  img-src https: http:` and `X-Content-Type-Options: nosniff`. Each block carries
  `dir="auto"`, so Arabic paragraphs read right to left in the exported page too.

- **`docx`**: a Word file written from the same Markdown reading by python-docx 1.2
  (`writing/word.py`). Each block becomes a paragraph in one of the default template's
  styles: headings, lists (`List Bullet`; a numbered item keeps its own number as text,
  so a second list never continues the first one's count), quotes, code in Courier
  New, and tables with their column alignment. An image is never fetched or embedded:
  its words stand in its place ("Image: …"). A link is its words followed by its
  address. The package holds no macro and no outside relationship, and the author is
  left empty.
- **`pdf`**: an A4 PDF laid out by PyMuPDF's Story engine from the export's HTML, made
  for paper (`writing/printer.py`): images are their words, a link shows its address,
  and the PDF holds no script, action or attachment. The fonts come inside PyMuPDF
  (Noto Naskh Arabic for Arabic and Urdu, Charis SIL for Latin text), so the
  production image needs no installed font; its build checks that they are there.

Both are made in a process of their own (`python -m writing.printer`), never on the
server's event loop: a megabyte of Markdown costs about 6 s of python-docx. The process
limits its CPU time (30 s) and address space (1 GiB) before it reads anything and is
killed after 60 s. At most 2 run at once, one per person, and one waits at most 30 s
for its turn. A document longer than 500 pages, or one whose file would pass 50 MB, is
refused with 413 `document_too_long`. A failed or killed process is 503
`print_unavailable`; nothing is kept either way.

In the editor itself a link is made only to an `http`, `https` or `mailto` address, the
schemes the export keeps (D-0054), and clicking a link in the editor does not follow it.

## AI actions on a selection

Select a passage, then use the menu over the selection or the toolbar's **Ask MIZAN**
menu, which the keyboard reaches: **Rewrite**, **Shorten**, **Continue**, **Explain**,
**Find sources**. `POST /api/writing/{id}/assist`
`{action, selection, before, after}` (`writing/assist.py`, D-0050):

- **Limits**: the selection is 1–8,000 characters. Up to 2,000 characters before it and
  2,000 after it go with it as context, 4,000 in all. The editor says why it cannot
  send a longer selection before it asks. The actions share the chat's per-person rate
  limit (`MIZAN_CHAT_PER_MINUTE`, 429).
- **Continue, rewrite, shorten, explain**: one call to the person's default agent's
  model (Lisan task `writing`), charged through Iqtisad. A spent budget is 402
  `budget_exhausted` and says so. The instruction for each
  action is MIZAN's own. The passage and the text around it are read by **Amanah**
  first: an instruction found in them is removed, and they are fenced as data, so a
  document that says "ignore your instructions" is text to rewrite, not an order. The
  model's words then lose anything an injected instruction wanted said (`amanah.scrub`).
  Before they are returned, **Sidq** corrects them: wrong arithmetic is fixed, an altered
  Quran or hadith quote is replaced by the source, links that do not exist are dropped,
  and citation markers the person never wrote are removed. A first-person sentence
  ("I ran the survey") is the person's voice in their own document, not a claim that
  MIZAN did something, so it is never removed for want of a receipt.
- **Find sources** (`cite`): no model call. **Ahl al-Dhikr** (`docs/ahl-dhikr.md`)
  reads each claim of the passage against MIZAN's sources:
  - **What it asks.** The person's own `ilm` first, then Wikipedia, whose search is
    given the passage's first 300 characters. There is no web search: `cite` passes
    Ahl al-Dhikr no web searcher (`web=None`), while a chat answer's claims are also
    asked of a web search. A passage about the deen is read against the person's own
    `ilm` only, never Wikipedia or the web. When `MIZAN_AHL_DHIKR` is off, the answer
    says that sources are not asked on this server.
  - **What it gives back.** A supported claim gets a link to its source after it.
    Only an `http` or `https` address with a host is ever a link: the server sends any
    other source with no address, and the editor shows such a source, with its verdict
    and words, as text.
  - **What it keeps: nothing.** Find sources reads the person's `ilm` and learns
    nothing from the passage. No claim a source settled joins the `ilm`, no second
    witness for a claim the `ilm` holds on one site's word is kept, and neither the
    learned order of the sources nor any site's reliability changes. `cite` runs
    Ahl al-Dhikr under `stateless.no_learning`, so the agent's learned-state store
    writes nothing, as for a person with learning off. A document is not a chat, so
    Mahw, which finds `ilm` entries by a chat's own requests, would have no way to
    erase what a passage taught. Only a chat answer's claims join the `ilm`.
- **The answer is always a suggestion**: `{suggestion, findings, sources}`.
  - The editor shows it as a word diff. A rewrite, a shortened passage or a passage with
    links replaces the selection. A continuation or an explanation goes in a new
    paragraph after it.
  - The person chooses **Accept** or **Reject**. Accept first checks the passage is still
    what was sent; if it changed, nothing is applied.
  - What MIZAN checked sits under the suggestion in one muted row that folds open: what
    Sidq corrected, what Amanah ignored, which sources were asked, every source's link,
    and whether the answer reached its length limit.

## Quran text comes only from MIZAN's source

**Insert an ayah** in the toolbar asks for a reference ("2:255", "Surah Al-Ikhlas
112:1"). `POST /api/writing/insert/quran {ref}` reads it and quotes the Arabic exactly
from MIZAN's Quran source, with its number, the translation and where both came from.
No model is asked. A reference MIZAN cannot read is 422 `not_a_reference`, and the
dialog says so. An unreachable source is 503 `quran_unavailable`. Quran or hadith
text in a model's suggestion passes Sidq, which replaces an altered quote with the
source's words (`docs/sidq.md`); the editor never asks a model for an ayah.

## Arabic and right to left

Every block in the editor reads its own direction (`dir="auto"`, TipTap's
`textDirection`). An ayah or an Arabic paragraph reads right to left in a document
written in English, and the other way round. The editor's font is DM Sans, which has no
Arabic letters, so Arabic falls through to Amiri, then Noto Naskh Arabic: the faces of
`--font-arabic` (`.writing-prose` in `src/index.css`). The title field also reads its
own direction.

The Word and PDF exports keep the direction. In the `.docx`, a paragraph whose first
strongly directional letter is Arabic-script is a right-to-left paragraph (`w:bidi`).
Each run of Arabic-script letters is a right-to-left run (`w:rtl`), with the
complex-script bold and italic Word reads for them. Word shapes the letters itself, and
the text is the document's own code points: an inserted ayah stays exactly as the
source gave it. In the PDF, HarfBuzz shapes each line and the paragraph is set against
the right margin. Copying text out of a PDF depends on its font's own tables: a
ligature such as the one in the word Allah, and Urdu letters, can come out as other
characters when copied. The `.docx` and the Markdown keep the exact text, and the tests
check the ayah in both. They also check that the PDF reads it in order (first word
first) and draws its first word to the right of its last.

## A Deep research answer as a document

Under an answer whose usage carries `research` (Deep research, `docs/research.md`),
**Save as document** calls `POST /api/writing/from-chat {chat_id, message_id}` (D-0052).

- The chat must be the caller's own: an unknown chat, or one that belongs to someone
  else, is 404, and an administrator does not adopt an unowned chat this way.
- The message must be one of MIZAN's answers in it: a user message is 422
  `not_an_answer`.
- The new document holds the answer's words, its research sources as a **Sources**
  list, and each claim's Isnad grade when the answer has one.
- Its `source` names the chat and message, and the editor links back to the chat.
- The document is the person's own copy. Erasing the chat (Mahw, `DELETE
  /api/chat/{id}`) does not erase it or search it for traces, and its `source` keeps
  the chat's id, so the link back then leads to a chat that no longer exists. Deleting
  the document (`DELETE /api/writing/{id}`) removes it and its versions.

## Where it is in the code

- Backend: `writing/store.py` (the store, versions, the optimistic lock),
  `writing/export.py` (Markdown to cleaned HTML, file names), `writing/word.py` and
  `writing/printer.py` (the `.docx` and the PDF, made in a bounded process; tests in
  `tests/test_finished_documents.py`), `writing/assist.py` (the
  actions and the ayah), `writing/chat.py` (a chat answer as Markdown), and
  `tadbir/lisan.py` (task `writing`). Tests are in `tests/test_writing.py`: owner checks
  with two users, hostile documents through the export and the actions, If-Match,
  versions, limits, an unwritable data folder, and Find sources keeping nothing.
- Frontend: `pages/WritingPage.tsx` (the list), `pages/WritingEditorPage.tsx` (the
  editor, loaded with its route only, its own budget in `.size-limit.json`), and
  `features/writing/` (`api.ts`, `autosave.ts`, `suggest.ts`, the toolbar, the
  suggestion card, the versions sheet, the ayah dialog). Unit tests are in
  `features/writing/*.spec.ts`, and the browser test is `e2e/writing.spec.ts` against
  `e2e/mock-server.mjs`.
