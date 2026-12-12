## What and why

This PR is M6a of the work inspired by Odysseus. The concepts are rebuilt the MIZAN way, and no code is copied. It adds **Writing**: each person's own documents, with an editor, versions, exports and AI actions that only ever suggest (`docs/writing.md`). "Documents" already means invoice reading (`backend/documents/`), so this feature is named Writing, and nothing collides.

- **Store** (`backend/writing/store.py`).
  - Each person has their own SQLite file at `private/<sha256(owner)>/writing.sqlite3`, holding documents and their versions.
  - Limits: the last 50 versions per document, up to 1,000,000 UTF-8 bytes of Markdown per document, a title of up to 200 characters, and 500 documents per person.
  - An unwritable data directory answers 503 `store_unavailable`.
  - The stored text is the person's own writing, so Satr doesn't rewrite it, but it never reaches a log (D-0051).
- **Routes**, for every user (`/api/writing*`).
  - **Ownership:** every route reads only the caller's own file, so another person's document is 404.
  - **The document routes:** list (paginated, `limit` ≤ 200), create, get, `PATCH`, delete, versions and restore. Restore saves the current text as a version first.
  - **`PATCH`** needs `If-Match` with the last `updated`: 428 without it, and 409 `edited_elsewhere` when it is stale.
  - **Export:**
    - **Markdown:** downloaded as stored.
    - **HTML:** rendered by markdown-it-py with raw HTML off, then cleaned by an nh3 allowlist.
      - No script, style, iframe, form or event attributes.
      - Links only `http`, `https` and `mailto`; host-relative `//host` addresses are dropped.
      - Sent as an attachment with `nosniff` and `default-src 'none'`.
- **AI actions on a selection** (`POST /api/writing/{id}/assist`).
  - **Model actions:** `continue`, `rewrite`, `shorten` and `explain` are one Lisan call each (task `writing`), charged through Iqtisad; an exhausted budget answers as chat does.
  - **Fencing:**
    - The selection is fenced as data by Amanah, and so are the text before and after it.
    - The action's instruction comes only from server code, so an injected "ignore the above" changes nothing.
    - Amanah's findings come back with the suggestion.
  - **Sidq checks every suggestion before it is returned.** An altered Quran or hadith quote is replaced by the source text, and wrong arithmetic is corrected.
  - **`cite` makes no model call.** It asks the person's own `ilm`, then Wikipedia (no web search), and only `ilm` for a selection about the deen. It keeps nothing it learns (see below).
  - **Always a suggestion.** The editor shows it as a word diff to accept or reject, and the server never changes a document by itself.
- **Insert an ayah** (`POST /api/writing/insert/quran`). The text comes from MIZAN's Quran source, quoted exactly with its reference, with no model call; an invalid reference is 422.
- **Deep research → document** (`POST /api/writing/from-chat`).
  - It copies an answer from the caller's own chat with its research sources and Isnad grades. Another person's chat, or a message from another chat, is 404.
  - "Save as document" sits under answers that have research.
- **Frontend.**
  - Library → Writing (`/library/writing`) and the editor (`/library/writing/:docId`), loaded with its route only.
  - **Editor:** TipTap 3.35.2 with `@tiptap/markdown`, tables (`@tiptap/extension-table`) and images (`@tiptap/extension-image`), all MIT and pinned exactly.
  - **Saving:** autosave every 1.5 s with `If-Match`.
  - **Panels:** versions, exports, and an AI action menu reachable by keyboard.
  - **Findings and sources:** shown in a foldable muted row, as chat shows them. A source that isn't a web address is text, never a link.
  - The entry bundle is unchanged, and the editor route has a budget of its own (180 kB).

**Open questions, answered in `docs/writing.md` by these defaults until you decide:**
1. **Saved from a chat.** A document saved from a chat is the person's own copy, like a download: erasing the chat (Mahw) doesn't erase it, and the document remembers which chat it came from.
2. **What "Find sources" asks.** It asks the person's own `ilm` and Wikipedia, but no web search (chat also runs one), and never Wikipedia for a question about the deen.

## How it was checked

On the branch with today's main merged in (Dependabot updates and M5a):

- **Backend:**
  - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`: clean.
  - `PYTHONPATH=backend:. mypy backend/`: no issues in 356 files.
  - `tests/test_writing*.py`, `test_api_reference.py` and `test_cookbook.py`: 78 passed.
  - The writing and API-reference tests again with `MIZAN_DATA_DIR=/proc/mizan-nope`: 40 passed.
- **Frontend:**
  - `npm run typecheck` passes.
  - `npm run lint` passes, with colour classes at 1,526 of 1,526 allowed.
  - Vitest: 274 passed.
  - `npm run build` succeeds.
  - `npm run size`: the entry is unchanged, the Writing list is 1.57 of 4 kB, and the Writing editor 176.77 of 180 kB.
  - oxlint 1.95 (#38): this branch adds no warnings over main.
- **`forge verify --base origin/main`: PASS.** pytest, the frontend tests and the VS Code extension tests all pass, over 42 changed files.
- **The secret scan's generic rule:** 0 hits over the range.
- **Decisions:** Writing's decisions are D-0047 to D-0055, after main's, with every reference renumbered. The API reference is regenerated (409 routes).

- **Independent review: ALLOW.**
  - **What it ran.**
    - All 25 writing tests, normally and with an unwritable data directory.
    - Its own probes:
      - as a second user, every document route and `from-chat` gave 404;
      - 27 hostile exports came out inert: `<script>`, `onerror`, `javascript:` in case/tab/entity forms, `data:`, SVG, form, meta, iframe and style;
      - every size limit was hit at its edge;
      - junk and out-of-range ayah references gave 422.
  - **Should-fix items, fixed with tests that failed first:**
    - **A source link that skipped the http/https check** (`a956eba`). The server also keeps only web addresses.
    - **Tables and images lost on the first autosave** (`46e9d1f`). A round-trip test now saves a document holding a heading, lists, code, a link, a quote, a table and an image, then reads it back; a second save changes nothing. The route budget went from 175 to 180 kB for `prosemirror-tables`.
  - **Notes fixed:**
    - Host-relative `//host` links are no longer kept in the HTML export (`10b2f27`).
    - "Find sources" no longer stores claims in `ilm`: nothing could ever see or erase them (`efda8f0`).
  - **Notes left, documented:**
    - Sidq is only as strict as `MIZAN_TRUTH_GATE`, as in chat.
    - Quran text is right to left through `dir="auto"` and the Arabic font stack.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`docs/writing.md`, new; the API reference regenerated).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (TipTap 3.35.2 packages, MIT; nh3 and markdown-it-py, as listed in the PR's dependency files).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
