# PR J: Finished files (slides, spreadsheets, documents, images, hosted sites)

Worktree `/home/user/wt/mizan-files`, branch `ccr-7b6d230e-z77qst-files`, ports 8778/4188.
Read `r22-common.md` first; its rules bind you.

## What a person gets
Ask for a deck, a spreadsheet, a Word or PDF document, an image, or a website, and get a real file
they can download, open in Office, and share. Not only text in the chat.

## The rule that keeps this safe
The model never writes the file's code. It fills a **typed spec** (Pydantic: a deck = slides of
title/bullets/notes/image refs/chart data; a workbook = sheets of typed cells, formulas from an
allow-list, charts; a document = Writing's own document), MIZAN validates it and renders it on the
server with a library. Numbers in a spec that MIZAN computed stay as computed. A spec never holds
Quran or hadith text written by the model: such passages are inserted from the source
(`tadbir/quran.py`, `tadbir/hadith.py`) by reference, as Writing already does.

## Order (commit each step working; if time runs out, stop after a finished step)
1. **Slides.** Deck spec → `.pptx` (candidate python-pptx) and a self-contained HTML deck (no
   external scripts; for viewing and for PR K's share link). A tool `make_slides` + a route
   `POST /api/files/slides`. Plain theme from the brand tokens; speaker notes; image slots fed by
   step 4 or the person's images.
2. **Spreadsheets.** Workbook spec → `.xlsx` with formulas and native charts (candidate openpyxl).
   Formulas from an allow-list (SUM, AVERAGE, MIN, MAX, COUNT, ROUND, IF, simple arithmetic; no
   external links, no macros, no DDE: a cell starting `=`, `+`, `-`, `@` from outside text is
   written as text, to stop formula injection). Tool `make_spreadsheet`. Also add pandas and openpyxl
   to the sandbox image (`docker/workspace-runtime-requirements.txt` + the version assert in
   `docker/Dockerfile.workspace-runtime`) so code in a project can read and write them.
3. **Documents.** Writing (`backend/writing/export.py`) exports `.docx` (candidate python-docx) and
   `.pdf` (pick live between a pure-Python renderer and one needing system libraries; it must run in
   the backend image, `docker/Dockerfile.backend.prod`). Arabic and Urdu right-to-left text must come
   out right: test it with a real ayah from the source.
4. **Images.** Image generation through a provider MIZAN already routes (check `providers.py` and
   OpenRouter's live model list for image models; pick live, write the alternative). Admitted by
   Iqtisad before the call (a fixed fee per image: `charge_fee`), kept per owner like chat images
   (`perception/basar.py` storage: owner-only, EXIF stripped). A prompt holding Quran or hadith text
   (Iqtibas/`muqabala.quoted_runs` reading) is refused with the reason. Tool `make_image`.
5. **Hosted sites.** A project's built `dist/` (from the Code page) is **published by the person** as
   an immutable, content-addressed snapshot, served at `/sites/<capability>/` with
   `Content-Security-Policy: sandbox allow-scripts allow-forms allow-popups` (never
   `allow-same-origin`, so it cannot read MIZAN's storage), `X-Robots-Tag: noindex` unless the person
   chooses otherwise, a size cap (`MIZAN_SITE_MAX_MB`), revocable, listed on the project. Follow the
   preview route's CSP pattern (`/api/workspaces/preview/...` in `api/workspace_sessions.py`). Each
   publish and unpublish is a Sakk receipt; account deletion and project deletion remove it.

## Where files go
Every generated file is stored per owner and listed where PR E's Files page reads
(`/api/files`; read PR E's work read-only at `/home/user/wt/mizan-longtasks` to see its store; if it
reads `api/artifacts.py`, add binary files there with a content type and size; otherwise write the
exact hook into your report). The chat answer links the file with a download button; the card
component is yours (`features/files/FileCard.tsx`), its line in `ChatMessage.tsx` (PR B's) goes in the report.

## Tests (first)
Each spec renders and re-opens with the same library (pptx slide count and titles, xlsx formulas and
chart present, docx paragraphs, PDF text extract with RTL order); formula injection from outside text
is written as text; a spec with a model-written ayah is rejected while a by-reference ayah renders
verbatim from the source; image fee charged once and refused when money is gone; a site is served
with the sandbox CSP and no `allow-same-origin`, another person cannot revoke it, a revoked site is
404; size caps. Playwright (desktop, phone, axe): make a deck from the mock server, download it.

## Docs
`docs/files.md` (new: what each file type can hold, the limits), `docs/writing.md`, `docs/iqtisad.md`
(image fee), `docs/coding-workspaces.md` (publishing), CHANGELOG, CLAUDE.md, API reference, NOTICE.
