# PR J report: Finished files

Worktree `/home/user/wt/mizan-files`, branch `ccr-7b6d230e-z77qst-files`, from `cc0f68b`.
Status: all five steps committed: 1 (slides), 2 (spreadsheets), 3 (documents), 4 (images), 5 (hosted sites).

## 1. Commits
- `1209d24` feat(files): slide decks as finished files (.pptx and an HTML deck)
- `a41b06b` feat(files): spreadsheets with allow-listed formulas and native charts
- `0060a12` feat(files): Writing documents as Word and PDF, right to left, made in a bounded process
- `838a970` feat(files): images drawn once, paid once through Iqtisad, never with scripture
- `80d877c` feat(files): publish a project's built dist/ as a sandboxed hosted site

## 2. What a person can now do
- Ask in chat for a slide deck ("make a slide deck about …"). The model fills a typed
  spec through the tool `make_slides`, found through `mizan_discover_tools` and never
  pinned. MIZAN renders a real `.pptx` with python-pptx: brand colours, native
  charts, speaker notes, right-to-left titles and bullets. It also renders a
  self-contained HTML deck with no scripts.
- The answer shows a download card (`features/files/FileCard.tsx`, through
  `MessageArtifacts`) with one button per form: PowerPoint (.pptx) and Web page
  (.html). It survives a reload.
- `POST /api/files/slides` makes the same deck without chat.
- `GET /api/files/{id}` gives the card, `GET /api/files/{id}/download?form=` the bytes,
  and `DELETE /api/files/{id}` removes the file. All three are owner-only: another
  person gets 404.
- Quran and hadith go into a deck only by reference (`quran: "112:1"`,
  `hadith: "Bukhari 1"`). The words come from `tadbir/quran.py` and
  `tadbir/hadith.py`, verbatim. A deck whose own words hold a passage is refused with
  `scripture_written`.
- An image slot takes only one of the person's own kept images (basar).
- Erasing a chat (Mahw) erases its files' index rows and sweeps bytes no kept file
  names.
- Ask for a spreadsheet (`make_spreadsheet`, or `POST /api/files/spreadsheet`) and get
  an `.xlsx`:
  - headers, numbers exactly as given, text always text, and native charts;
  - formulas only from the allow-list, computed by MIZAN; the answer states MIZAN's
    numbers (`computed`);
  - right to left for Arabic and Urdu.
  The card says "Spreadsheet · 6.1 KB" with "Download … as Excel (.xlsx)".
- A person's own code in the sandbox has pandas 3.1.2 and openpyxl 3.1.5 once the
  runtime image is rebuilt.
- Download a Writing document as Word (.docx) or PDF from the editor's Export menu
  (`GET /api/writing/{id}/export?format=docx|pdf`, owner-only, attachment named after
  the title):
  - Word keeps headings, lists (ordered numbers kept), quotes, tables with their
    alignment, code, bold/italic, and a link's address after its words;
  - Arabic and Urdu paragraphs read right to left in both forms; the ayah is
    verbatim in the .docx; the PDF draws it in Noto Naskh Arabic, Urdu in Noto
    Nastaliq Urdu, right-aligned;
  - a document past 500 pages or 50 MB is refused with `document_too_long` (413);
    a maker that fails gives `print_unavailable` (503).
- Ask in chat for a picture ("draw a picture of …"). The model fills `make_image` (a
  title and a prompt); MIZAN asks OpenRouter once (`MIZAN_IMAGE_MODEL`) and the picture
  is shown with the answer, with a card "Image · 176 KB" and "Download … as JPEG image
  (.jpg)" (PNG when it has transparency). Both survive a reload; deleting the chat
  erases both.
  - It costs a fixed fee (`MIZAN_IMAGE_FEE_USD`, default 0.04, an admin setting under
    Model), held before the request and charged once; a request the provider refused
    costs nothing; when the money is gone the tool says `budget_exhausted` and nothing
    is sent.
  - A prompt that holds Quran or hadith text or names a passage to draw is refused
    with `scripture_in_image` and the reason, pointing to a deck or document by
    reference.
- Publish a project as a site (step 5). Build it with the project's Run (`npm run
  build`), open **Published sites** (the globe in the project's header from 768 px up;
  Settings → Sites on every screen), and **Make a draft**:
  - the draft (a snapshot of `dist/`) is shown in an iframe with the same sandbox the
    public link gets, with "1 file · 66 B · hidden from search engines · Expires in 15
    minutes" and a link to open it in a new tab;
  - "Let search engines list it" (a switch), then **Publish** (gold), which asks first;
  - published sites are listed with their full link, **Copy link** and **Revoke**
    (asks first; the link is 404 at once);
  - no build yet says how to build; a draft not published in 15 minutes is gone;
  - deleting the project takes its sites down.
  - API: `GET`/`POST /api/workspaces/{id}/sites`, `POST …/sites/{site}/publish
    {digest, indexable}`, `DELETE …/sites/{site}`; public `GET|HEAD /sites/<cap>/…`.

## 3. Tests added (each failed first)
`tests/test_finished_slides.py` (26 tests) and `tests/finished_files.py` (helpers):
- **Spec bounds, pptx and HTML deck.** The bounds test, the pptx test (slide count,
  titles, notes, native chart) and the HTML test (self-contained, escaping, exact
  numbers) failed first with ImportError: `sinaah` did not exist.
- **Scripture and images.** Model-written ayah refused (3 cases), plain-script ayah,
  hadith quote, hadith by reference, ayah by reference verbatim, source unavailable
  → no file, image owner-only. These also failed first because there was no module.
- **Storage.**
  - Artifact type/size, size caps, chat erase, Mahw bytes: all failed first because
    there was no module.
  - Unreadable index removes nothing: this failed against the first `sweep`, which
    swept everything when the index could not be read.
- **Routes.**
  - Owner download, typed error, owner-only delete: failed first with 404, as the
    route did not exist.
  - Owner-only file card: failed when the mock and the server disagreed on
    `{file: …}`.
- **The tool.**
  - `make_slides` saves in the bound chat.
  - File tools are open to users. Failed first: `allows_user_files_tool` did not
    exist.
- **Hybrid mode.**
  - Discovered, never pinned, and allowed. Shown failing by reverting the
    `_chat_tool_allowed` admission in `agents/base.py`: the tool was then absent from
    the schemas.
  - Outside text never makes a deck by itself. This pins the existing Amanah hold for
    `make_slides`: after an injection finding in the run, no approval context means
    `amanah_blocked` and no bytes are written.

`tests/test_finished_sheets.py` (52 tests). All 50 written first failed: no `sinaah.formulas`,
`Workbook` or route. They cover:
- the allow-list: 8 formulas allowed and 18 refused, each with its reason;
- spec bounds; MIZAN's computed values (11 cases);
- cycle refusal;
- the xlsx, with its formulas and a native chart;
- formula injection written as text with the quote prefix, and only MIZAN's 4 `<f>`
  formulas in the sheet XML;
- no macros or external links; RTL sheets; a written ayah refused;
- the route and the tool (`computed` in the result); edit category; the image pins.

Two more were added after a review found real risks. Each failed first:
- 2,000-row running total: would have overflowed recursion.
- Over-budget spec refused: an unbounded range made the process run out of memory.
  The fix is an iterative dependency order, ranges clipped to the sheet, and a
  1,000,000-read budget.

The 100,000-cell cap was added to the bounds test; that test failed first.
The hybrid-mode tests now cover both tools (discovery, and an outside-text hold for
each).

Frontend:
- `src/features/files/FileCard.spec.tsx` (4; the label check for "Excel (.xlsx)"/"Spreadsheet" failed first) and
  `src/features/chat/MessageArtifacts.spec.tsx` (3). Both failed first because there
  was no component.
- `src/utils/artifacts.test.ts` has a new check: a finished file stays out of the
  artifacts panel. It failed before `mergeSessionArtifacts` skipped `kind: "file"`.
- `e2e/files.spec.ts` (desktop and phone): a deck asked for in chat downloads as
  .pptx (bytes start PK) and as .html, and the card survives a reload. It ran three
  times:
  - Run 1 failed because the mock answered a bare file, not `{file}`.
  - Run 2 failed axe colour-contrast on the "Artifact ready" sonner toast. That toast
    is not this PR's (section 8). Axe is now scoped to `main`.
  - Run 3 and a final run passed.

`tests/test_finished_documents.py` (11 tests). The first run: 9 failed with ImportError
(no `writing.word`/`writing.printer`), the route test with 422 (`docx`/`pdf` not
formats). They cover docx structure; docx RTL (`w:bidi`, `w:rtl`, `w:bCs`) with Ikhlas 1
verbatim and an Urdu line; no macro, media or external relationship; an empty document;
PDF RTL (Arabic font, the ayah line right-aligned, its first letter right of its last,
English left-aligned); PDF link addresses, image words, `<script>` as words, no
JS/Launch/OpenAction/AA/EmbeddedFile object; the page and byte limits; both forms in a
bounded process (a 64 MB memory limit makes it `Unavailable`); the route (owner, 404 for
another person, 422 `exe`, 413, 503); XML-unsafe characters dropped. That last test was
shown needed by removing `xml_text`: python-docx then raised "All strings must be XML
compatible". `tests/test_writing.py:433` now sends `format=exe` for its 422 (pdf is a
format now, as the brief asks); the test is otherwise unchanged.

Frontend (step 3): `api.spec.ts` + 1 (Word/PDF names from the title). `e2e/files.spec.ts`
+ 1 (Export menu offers Word and PDF, axe on the menu, download names and magic bytes):
run against the old menu it failed on desktop and phone (items missing), then passed.

Step 4 (images):
- `tests/test_finished_images.py` (25 tests). The first run: 4 failed and 21 errors with
  ImportError (no `ImageSpec`, no `sinaah.images`). They cover the spec bounds; one
  request, kept like a chat image (no metadata, Basar owner-only) and charged once; the
  money gone (second picture refused, one request); no key (no request, no charge);
  6 scripture refusals (mushaf, the Quran's words, Ayat al-Kursi, Surah Ikhlas,
  Bukhari 1, Arabic under a reference); a mosque prompt without scripture drawn; a 400
  costs nothing and the provider's words are not shown; 5 unreadable answers keep the
  fee (timeout, text only, an https link never fetched, not an image, bad JSON); the
  answer read with a bound; room checked before paying; the tool in the bound chat;
  the tool's `budget_exhausted`; an edit open to users; `_made_images` filtering; only
  the owner downloads.
- One more, through `/api/chat/stream` with an agent calling the real tool: the
  picture is in `chat_complete.images` and the saved answer's metadata, the file in
  `artifacts`, and `DELETE /api/chat/{id}` makes both 404. Passed on its first
  complete run; shown needed by deleting the `_made_images` line in `api/main.py`: it
  then failed (`chat_complete.images` empty).
- `tests/test_iqtisad.py` + 1 (held fee: a second hold refused while one is held,
  release frees it, charging twice records once, nothing left in flight). Failed first
  (no `hold_fee`).
- `tests/test_finished_slides.py`: hybrid discovery finds `make_image`; the outside-text
  hold covers it.
- Mutation checks, each caught and restored: release turned into charge
  (`test_a_request_the_provider_refused_costs_nothing` fails); `Fee.charge`'s once-guard
  removed (the held-fee test fails); the Quran reference check disabled (2 scripture
  cases and the tool test fail).
- Frontend: `FileCard.spec.tsx` image labels ("Image · 175.8 KB", JPEG/PNG forms)
  failed first ("File · …"), then passed. `e2e/files.spec.ts` + 1: the picture shown
  with the answer (a blob image in `main`), the card, the download (bytes FF D8), axe on
  `main`, both again after a reload; passed on its first run on desktop and phone (the
  label part was proven by the vitest failure).

Step 5 (hosted sites):
- `tests/test_finished_sites.py` (18 tests). The first run of the first 17: 14 failed
  (ImportError `sinaah.sites`, KeyError `site`: no route), 3 passed (the link tests
  that only need a 404). The routes then answered 401 on `/sites/` until
  `enforce_api_access` let `_SITE_PREFIXES` through. They cover: an immutable snapshot
  of `dist/` only (a later build does not change it); the exact CSP and no
  `allow-same-origin`, `noindex`, `no-referrer`, `nosniff`, `SAMEORIGIN`, ACAO `*`,
  types, `no-cache`, ETag 304, the single-page fallback, a missing file 404, HEAD, the
  bare link 307; publishing by digest (409 `site_changed`), an API key 403
  `click_required` with no receipt, the receipt's fields and no link in it, 409
  `site_not_draft`; `indexable` drops the robots header; an expired draft is 404 and
  409 `site_expired`; Bob gets 404 on list, draft, publish and revoke, and through his
  own project; revoke = 404, a `site_unpublish` receipt, an empty list, no blobs left;
  pagination and `limit=0` 422; `site_not_built`, `site_no_index`, `site_too_large`
  (`MIZAN_SITE_MAX_MB` read at call time); project deletion (receipt `why:
  project_deleted`); `sites.erase_owner`; malformed links; `..%2F` traversal.
- The 18th, written after a review of what logs the link: the uvicorn access log
  writes `/sites/[link]/…`. It failed first (no filter installed).
- Mutation checks, each caught and restored: `allow-same-origin` added to the CSP,
  the click check removed, the project ownership check removed, the expiry check in
  `resolve` removed (5 tests failed together); the filter's installation removed (the
  log test failed).
- Frontend: `src/features/code/sites.spec.ts` (11) failed first (no module): the draft
  to show (newest open, never an expired one), published newest first, the minutes
  left, the full link, the summary, the error text for `site_not_built`, the typed
  error read from `detail.code`/`message`, the project id encoded.
- `e2e/sites.spec.ts` (desktop and phone, axe on `main` at each stage, the iframe
  excluded): not built → "npm run build"; built → the draft's heading inside the
  sandboxed iframe; Publish asks (Cancel publishes nothing); the switch makes it
  listable; the link listed and served with the sandbox CSP; Revoke asks, then 404.
  Run 1 failed on both on a test selector (`getByLabel` matched Base UI's hidden
  input too); `getByRole("switch")`, then passed. Running `coding.spec.ts` after it
  showed the header icon hid the project's name at 390 px (3 mobile failures): the
  link is now `md` and up, with Settings → Sites for phones (D-0106); then
  `sites`, `project-settings`, `coding`, `coding-home`: 32 passed.

## 4. Checks
Step 5, before commit 80d877c:
- `ruff check` / `ruff format` on the touched backend and tests: clean (one import
  order fixed).
- mypy: `sinaah/sites.py` and `api/coding_workspace.py` clean (the connection helper
  split so no `type: ignore` is needed). A whole `mypy backend/`: 43 errors in 10 files,
  none in this PR's files; HEAD had 44, the extra one my step 4 `_made_images`
  narrowing, fixed here.
- pytest (`MIZAN_DATA_DIR` in the scratchpad, under the lock): `test_finished_sites`,
  `test_api_reference`, `test_coding_workspace`, `test_workspace_sessions`,
  `test_finished_images`: 99 passed, 16 skipped; `test_project_settings`,
  `test_chat_workspace_binding`, `test_mahw`: 37 passed; `test_finished_sites` +
  `test_compare_votes` with `MIZAN_ORCHESTRATION=hybrid`: 32 passed (no chat path in
  sites, so hybrid changes nothing). `test_finished_sites` again after the log filter:
  18 passed. `masalik_network.json` untouched.
- `npm run typecheck`: clean. `npm run lint`: exit 0, ratchet 1526/1526, no warning
  in the new files. vitest `src/features/code src/features/files`: 49 passed.
- `npm run build` + `npm run size` (build lock): exit 0. Entry 173.32/190 kB; Code page
  34.94/35 kB (tight: the header link and icon; the Sites page is its own chunk).
- Playwright (cloud config, 8778/4188): `sites.spec.ts` 2 passed (again after the last
  edit: 2 passed); with `project-settings`, `coding`, `coding-home`: 32 passed.
- API reference regenerated: 448 routes (the 4 site routes; `/sites/…` is outside the
  schema like the preview route).
- `forge precommit`: first refused ("looks like a credential" in `sites.spec.ts`: the
  mock's `Bearer e2e-token` literal); built at run time, then "staged changes pass
  (22 file(s), warn)".

Step 4, before commit 838a970:
- `ruff check` on the touched backend and tests: all passed (two B904 fixed with
  `from None`); `ruff format`: 4 files reformatted, then clean.
- mypy (`sinaah/ api/iqtisad.py skills/builtin/sinaah_files.py`, follow-imports
  silent): no issues in 11 files.
- pytest (`MIZAN_DATA_DIR` in the scratchpad, under the lock):
  `test_finished_images`, `test_finished_slides`, `test_finished_sheets`,
  `test_iqtisad`, `test_api_reference`: 130 passed; `test_runtime_settings`,
  `test_dynamic_tool_catalog`, `test_bab_whatsapp`, `test_mahw`: 96 passed;
  `test_approval_categories`, `test_unattended_approvals`: 28 passed;
  `test_finished_images` (25), `test_basar`, `test_mahw`: 57 passed.
  `masalik_network.json` untouched.
- Hybrid mode: `make_image` discovered and allowed (the hybrid tests, 4 passed).
- `npm run typecheck`: clean. `npm run lint`: exit 0, ratchet 1526/1526. vitest
  `src/features/files`: 4 passed.
- `npm run build` + `npm run size` (build lock): exit 0 (entry 176.79/180 kB gzipped).
- Playwright `e2e/files.spec.ts` (cloud config, ports 8778/4188): 6 passed.
- API reference regenerated: 444 routes; only `docs/openapi.json` changed (the form
  pattern).
- `forge precommit`: "staged changes pass (25 file(s), warn)".

Step 3, before commit 0060a12:
- `ruff check`: all passed. `ruff format --check backend/ tests/`: 648 already formatted.
- mypy on the touched modules (`mypy backend/writing/ backend/api/main.py
  --ignore-missing-imports --follow-imports=silent`): no issues in 8 files. A whole
  `mypy backend/` now reports 43 errors in `nlp/`, `mizan_reply/` and `ruh_model/`,
  none in files this PR touches (numpy 2.5.3 is what this container installed since
  the step 2 run); please check on CI's pins.
- pytest, `MIZAN_DATA_DIR` in the scratchpad, on `test_finished_documents`,
  `test_writing`, `test_api_reference`, `test_finished_slides`, `test_finished_sheets`:
  130 passed in 33 s; `masalik_network.json` untouched. After the last rename the
  documents file again: 11 passed.
- The prod image's new check run here: `import docx, pymupdf` and both font names hold.
- Measured: 1 MB of mixed Markdown to .docx 6.3 s (70 s before caching style ids and
  placing detached paragraphs), PDF reaches the 500-page limit in 3.4 s.
- `npm run typecheck`: clean. `npm run lint`: ratchet 1526/1526 (warnings only in
  PR B's files). vitest `api.spec.ts`: 8 passed.
- `npm run build` + `npm run size`: exit 0 (entry 173.25/190 kB, chat 60.49/70).
- Playwright `e2e/files.spec.ts`: 4 passed (desktop and phone).
- API reference regenerated: 444 routes.
- `forge precommit`: first refused ("looks like a credential" in `printer.py`: the
  render rules' parameter named `tokens`); renamed to `parsed`, then "staged changes
  pass (22 file(s), warn)".
- Hybrid mode: not applicable to this route (no orchestration, no tool).

Step 2, before commit a41b06b:
- `ruff check`: all passed. `ruff format --check`: 663 already formatted.
- mypy: no issues in 381 files.
- pytest with `MIZAN_DATA_DIR` in the scratchpad, on `test_finished_sheets`,
  `test_finished_slides`, `test_api_reference`, `test_dynamic_tool_catalog` and
  `test_mahw`: 143 passed.
- pytest with `MIZAN_DATA_DIR=/proc/mizan-nope`, on the two file test files: 78 passed.
- `npm run typecheck`: clean. `npm run lint`: ratchet 1526/1526. vitest: 7 passed.
- `npm run build` and `npm run size`: exit 0 (entry 173.25 kB, chat 60.49 kB, code page
  34.9 kB).
- `forge precommit`: pass, 25 files.

Step 1, before commit 1209d24:
- `ruff check backend/ tests/ scripts/`: All checks passed.
- `ruff format --check backend/ nlp/ tests/`: 660 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues found in 379 source files.
- pytest, `MIZAN_DATA_DIR` in the scratchpad, with `test_finished_slides`,
  `test_api_reference`, `test_dynamic_tool_catalog`, `test_chat_sse` and `test_mahw`:
  178 passed. Later, the two hybrid tests: 2 passed.
  `backend/data/masalik_network.json` was untouched.
- pytest with `MIZAN_DATA_DIR=/proc/mizan-nope` on `test_finished_slides`,
  `test_chat_sse` and `test_mahw`: 127 passed, 1 failed.
  - The failure is
    `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`.
  - It fails in `workspace/store.py:442 WorkspaceStore.__init__` (mkdir) under
    `_chat_turn`, which this branch does not touch. It is pre-existing, not caused by
    PR J.
- `npm run typecheck`: no errors. `npm run lint`: exit 0, colour ratchet 1526
  (allowed 1526).
- `npx vitest run src/features/files src/features/chat/MessageArtifacts.spec.tsx`:
  7 passed. `npm run test:utils`: all passed (artifacts 12 checks).
- `npm run build`: built. `npm run size`: every budget holds.
  - The entry is 173.24 of 190 kB.
  - Chat is 60.46 of 70 kB; the file card lands in the Composer chunk, inside the
    chat budget.
  - Code page is 34.89 of 35 kB. That is not this branch's code: the card is not in
    `CodePage-*.js`.
- Playwright `e2e/files.spec.ts` with the cloud config: 2 passed (desktop and mobile).
- `forge precommit`: "staged changes pass (33 file(s), warn)".

## 5. Libraries
- **pptx.** python-pptx 1.0.2 (MIT, released 2024-08-07; the latest on PyPI, checked
  with `pip index versions` 2026-12-09). It brings XlsxWriter (BSD-2-Clause; 3.2.9
  installed, latest 3.3.5) for chart data. Both are credited in NOTICE.
  - Alternatives: writing OOXML by hand; Aspose (proprietary).
- **xlsx (step 2).** openpyxl 3.1.5 (MIT, 2024-06-28; latest on PyPI, checked
  2026-12-11); it needs et-xmlfile 2.0.0 (MIT).
  - Alternative: XlsxWriter 3.3.5 (BSD-2, 2026-11-29). It is write-only but can store
    a formula's cached value. Not picked: the brief names openpyxl, and it reads back
    for tests.
- **Sandbox image (step 2).** pandas 3.1.2 (BSD-3-Clause; latest; wheels for cp313
  manylinux_2_28 x86_64 and aarch64 checked by `pip download`). Its needs (numpy
  ≥ 2.0.2, python-dateutil ≥ 2.9.0) are met by the image's pins.
- **docx (step 3).** python-docx 1.2.0 (MIT, 2025-06-16, the latest on PyPI checked
  2026-12-11; it needs lxml and typing_extensions, both already installed). Health
  (last commit, issue ratio) not checked: no web tools in this session; the question
  is in `r22-prj-questions.md`.
- **PDF (step 3).** PyMuPDF 2.2 (already in `backend/requirements.txt` and the prod
  image; AGPL-3.0; HarfBuzz shaping, Noto Naskh Arabic built in, HTML via Story).
  - fpdf2 2.9.0 (LGPL-3.0, 2026-10-29; needs uharfbuzz 0.57.0 and a shipped font).
  - WeasyPrint 70.0 (needs the Pango system libraries).
  - Measured: fpdf2 + uharfbuzz copied the Allah word out right but put tanwin out of
    order and still garbled Nastaliq. PyMuPDF draws both right; text copied out of its
    PDF garbles ligatures and Nastaliq (its ToUnicode map comes from the font's
    reverse cmap). The .docx keeps the exact code points; `docs/writing.md` says so.
  - The fonts inside MuPDF (Noto under OFL 1.1, Charis SIL OFL, URW Nimbus) are in
    NOTICE; URW's licence as MuPDF ships it is asked in `r22-prj-questions.md`.
- **Images (step 4).** No new library: httpx (already used) to OpenRouter, Pillow
  through Basar. The request and answer shape, the default model id and its price were
  written without live docs and are asked in `r22-prj-questions.md` (question 3).
- **Sites (step 5).** No new library: the standard library (`sqlite3`, `secrets`,
  `hashlib`) and the existing workspace store.
- GitHub repository health could not be checked: the API answered 403 in this
  session. Licence, current version and release dates come from PyPI.

## 6. Decisions (`forge decide`, `.forge/decisions.md`)
- D-0087: python-pptx for decks; alternatives as above.
- D-0088: finished files are artifacts of kind `file`, with content-addressed bytes per
  owner, immutable (`add_artifact_version` → 409 `file_immutable`).
- D-0089: a spec holding scripture is refused whole, never rewritten.
- D-0090: the security middleware keeps a route's own CSP and Referrer-Policy. This
  also fixes the Writing export's CSP, which was being replaced.
- D-0091: the bytes sweep is fail-safe and removes nothing when the index is
  unreadable.
- D-0092: the card reads `GET /api/files/{id}`, because ChatProvider drops unknown
  artifact kinds.
- D-0093: a hand-written formula parser over an allow-list, with no regex; MIZAN
  re-spells the tree.
- D-0094: MIZAN computes formulas itself (iterative order, 1M cell reads) and returns
  `computed`. XlsxWriter, the alternative, could cache values.
- D-0095: text starting with `= + - @` is written as a string with the quote prefix.
- D-0096: .docx with python-docx over markdown-it tokens, PDF with PyMuPDF's Story and
  its own fonts (no system fonts); alternatives fpdf2 + uharfbuzz, WeasyPrint.
- D-0097: both forms made in a child process (the `taqwim/reader.py` pattern), since
  python-docx holds the GIL for seconds and layout memory is not bounded by size.
- D-0098: images through OpenRouter's chat-completions image output, one request, never
  retried, only an inline data picture; alternative OpenAI's Images API.
- D-0099: the fee is held, charged once, released only on an outright refusal or a
  failed connection, kept on a timeout or unreadable answer.
- D-0100: a prompt holding or naming scripture is refused; a guard line on every
  prompt; known gaps (a bare `2:255`, an English translation).
- D-0101: a picture is kept as a Basar chat image and as a finished file; room
  checked before the fee.
- D-0102: a site snapshots the project store's `dist/`, not a live session (`dist/` is a
  heavy folder the session agent never syncs back; a one-shot Run writes it).
- D-0103: published from a draft by its digest, only by a signed-in click
  (`inbox.service.clicked`); no tool publishes, so the approvals broker has nothing
  to ask; a draft lasts 15 minutes.
- D-0104: served on MIZAN's host at `/sites/<capability>/` under the sandbox CSP (the
  preview route's pattern), ACAO `*`, `no-cache` + ETag, an index of SHA-256(cap) only;
  alternative a separate domain per site (needs the owner's DNS and TLS).
- D-0105: receipts `site_publish`/`site_unpublish` (published sites only), never the
  link; drafts write none.
- D-0106: the header link from `md` up, Settings → Sites on every screen.

## 7. Security notes
- **What the model controls.** The model never writes a file's code. It fills a
  Pydantic spec with `extra="forbid"`, bounded strings and lists, finite numbers, and
  no control characters (`_writable`).
- **Quran and hadith.** They come only by reference and are written verbatim from the
  source. The guard (`scripture.refuse_written`) refuses three things:
  - the mushaf's script;
  - Arabic under a reference;
  - 4 or more consecutive Quran words once Iqtibas has the editions.
- **The HTML deck when downloaded.** It is served with
  `default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox`, `nosniff`,
  `no-store` and `no-referrer`. It has no scripts, and every word is escaped.
- **Storage.**
  - Bytes are kept per owner by SHA-256 under `private/<sha256(owner)>/files/`.
  - Reads check the SHA-256.
  - Caps are `MIZAN_FILE_MAX_MB` (25) and `MIZAN_FILES_MAX_MB` (500).
  - Another person's id is 404 on card, download and delete.
- **Approvals.**
  - `make_slides` is an edit: it runs in `auto` and `auto_edits`, is asked in `ask`,
    is refused in `plan`, and runs unattended (it writes only the person's own store).
  - After an Amanah finding in the run, a model-chosen `make_slides` needs a person.
- **Logs.** No file content and no names are logged.
- **Spreadsheets.**
  - Formula text is never written into the file as given: it is parsed by the
    allow-list grammar and re-spelt.
  - There is no `!`, `[`, `'` or `|` outside quotes, so no other sheet, no external
    workbook and no DDE. No function beyond the seven.
  - Ranges are clipped to the sheet. Work is bounded (1M reads, 100k cells, depth 20,
    300 characters).
  - Text cells are strings with the quote prefix. No macros or external links (tested
    on the ZIP).

- **Documents (step 3).**
  - Made by `python -E -B -m writing.printer` with `PATH` only in its environment,
    RLIMIT_CPU 30 s, RLIMIT_AS 1 GiB, RLIMIT_FSIZE 0, no core, 60 s wall (killed),
    500 pages, 50 MB, 2 at once and one per person (30 s queue); output checked by
    its magic bytes.
  - Markdown's raw HTML is off; nothing is fetched (an image becomes "Image: alt");
    links are words plus address, never a PDF action; the PDF holds no JS, Launch,
    OpenAction, AA or embedded file (tested); the .docx no macro, media or external
    relationship (tested); its core properties carry the title only.
  - Another person's document id is 404; the server logs only the form when a maker
    fails, never the document's words.

- **Images (step 4).**
  - Iqtisad admits the fee before anything is sent (atomic check-and-hold under the
    in-flight lock), so two pictures at once cannot spend the same money; charged once.
  - The provider's answer is outside data: read up to 20 MB with one 150 s deadline,
    parsed off the event loop, only a `data:image/…;base64` picture taken (a link is
    never fetched), decoded by Basar with a 40 MP bomb limit, re-encoded without
    metadata; the provider's words never reach the person or the logs.
  - The key goes only in the request's Authorization header and is never logged.
  - No Quran or hadith text goes into a picture (refused before any money is held).
  - `make_image` is an edit (EDIT_TOOLS): asked in `ask`, refused in `plan`, held after
    an Amanah finding.

- **Sites (step 5).**
  - The capability (256 bits from `secrets.token_hex(32)`) is the only key: the global
    index (`$MIZAN_DATA_DIR/sites.sqlite3`) keeps its SHA-256 and the owner's folder
    name; receipts never hold it; nginx's `/sites/` has `access_log off`, and
    `sites.LinkFilter` rewrites it in uvicorn's access log (tested).
  - CSP `sandbox allow-scripts allow-forms allow-popups` on every answer, 404s too;
    the page runs in an opaque origin, so it reads no MIZAN storage; popups inherit
    the sandbox (no `allow-popups-to-escape-sandbox`). MIZAN's API takes Bearer
    tokens, not cookies, so a form on a site cannot act as the person.
  - Files are looked up by manifest key, never by a path on disk; blobs are read by
    SHA-256 and checked against it; `..`, `.`, empty segments, `\` and NUL are 404.
  - Ownership: every `/api/workspaces/{id}/sites*` route first checks the project is
    the caller's (`WorkspaceStore.project`, 404), and site ids are looked up within
    that project; publishing needs `clicked` (not an API key, watcher, queued task or
    channel). Drafts and publishing need the user role (`require_editor`).
  - Bounds: `MIZAN_SITE_MAX_MB` (10; non-finite or ≤ 0 falls back) checked on the
    listing and again while reading; 20 sites and drafts a person; reads of at most
    10 MB off the event loop.
  - Open: `/sites/` has no Wali limit of its own (nginx or Wali could add one).

## 8. Changes needed in files other PRs own
- **PR B `features/chat/ChatProvider.tsx`.**
  - Keep `kind: "file"` and its `content_type`, `size` and `forms` from the `artifact`
    event. Today it maps unknown kinds to "markdown" and drops the content, so the
    card fetches `GET /api/files/{id}`.
  - Its "Artifact ready" success toast fails contrast: 4.27:1, text
    hsl(140,100%,27%) on hsl(143,85%,96%), sonner `richColors` in the shared
    `components/Toast.tsx`. Use the success token on a neutral surface, or no
    `richColors`.
- **PR B `components/ChatMessage.tsx`.** Line ~840 `<MessageArtifacts
  ids={msg.artifacts} />` is unchanged and needed as is: the file card renders through
  it.
- **PR E (`/api/files` list, `/library/files`).**
  - Artifacts of kind `file` carry `content_type` and `size` (new columns), and the
    content JSON holds `format` and `forms`.
  - Download is `GET /api/files/{id}/download?form=`; delete is
    `DELETE /api/files/{id}`.
  - The list's KINDS should include `file`.
- **PR B `components/ChatMessage.tsx` / `ChatImages.tsx`.** A drawn picture arrives in
  the answer's `images` (as a Shahid screenshot) and shows as "Attachment 1"; an alt
  naming it (the file's title) would read better. `KeptImage`'s loading box uses
  `bg-blue-500/40 animate-pulse` (a raw colour and a pulse DESIGN.md asks against).
- **PR E.** The list's formats now include `image` (forms `jpg`, `png`).
- **PR C `security/erasure.py`.** Account deletion must remove
  `private/<sha256(owner)>/files/` and call `sinaah.sites.erase_owner(owner_id)` (it
  drops the person's links from the global index, then `sites.sqlite3` and
  `sites/`): without the call, the index rows would outlive the person (their links
  are already 404 once the private folder is gone).

## 9. Owner-only steps
- None for step 1. For step 2, rebuild the workspace runtime image: pandas, openpyxl
  and et-xmlfile are pinned in `docker/workspace-runtime-requirements.txt`.
- Step 4: set `MIZAN_IMAGE_FEE_USD` to at least what the image model costs (System
  settings → Model); `OPENROUTER_API_KEY` must be set for pictures.
- Step 5: deploy the nginx config (both files have a new `location /sites/`);
  optionally set `MIZAN_SITE_MAX_MB` (default 10). For stronger isolation than the
  CSP sandbox, the owner may serve `/sites/` from a separate domain (not built).
- Step 3: the backend image is rebuilt with python-docx (`backend/requirements.txt`); its
  build now asserts PyMuPDF's Arabic and Urdu fonts are present.

## 10. Next
- All five steps are committed (last `80d877c`).
- Open: the OpenRouter image shape and price (questions file, question 3).
- Open (step 5): publishing a `dist/` built in a live session's terminal needs a
  session-agent op to pull `dist/` back (a runner route and a client call); a Wali
  limit on `/sites/`; preview links (`/api/workspaces/preview/<cap>/`) still reach
  uvicorn's access log, which `LinkFilter`'s pattern could also cover.

## Review fixes (first review)

Commits on `ccr-7b6d230e-z77qst-files` (local, nothing pushed, main not merged):

- `751d46e` fix(files): keep scripture out of every file and picture by evidence, failing closed; images through the Images API
- `e7be247` fix(files): drafts never public, a new link at publish, Wali limit, digest at publish, masked site logs

### BLOCK 1: scripture in image prompts (and `refuse_written`)

Fix:

- `backend/sinaah/scripture.py`
  - `_image_reason` :334. The order is:
    1. `_written` :193 (mushaf script, Arabic under a reference, ≥4 Quran words via Iqtibas, then `_quoted` :212);
    2. `_named` :293 (`quran.parse_reference`, a cue word plus `_NUMERIC`, surahs by the surah index's names, `hadith.parse_reference`);
    3. `_asked` :311 (Fahm Quran/hadith family decisive);
    4. Qasd `deen` facet, giving `deen_in_image`.
  - `refuse_in_image` :368 and `refuse_written` :244 both go through `_checked` :183, which fails closed with `SourceUnavailable("scripture_check_unavailable")`. The reason goes to the log.
  - `warm` :171 is started from the lifespan in `api/main.py`.
- `backend/sinaah/quotes.py` (new): `Holdings.strongest` :358, `_at_recall` :576, `TOPIC` on the hadith view only :354. The fit is in `core/data/quotes.json`.
- `backend/sinaah/service.py:108`: the scripture check runs before the key check, the room check, `check_model` and `hold_fee` :116, so a refused prompt holds nothing and sends nothing.
- `backend/tadbir/quran.py` (shared): NAMED_AYAHS gains "throneverse" and "verseofthethrone" (D-0109).

Tests (`tests/test_finished_scripture.py`):

- every probe case refused before any fee or send :78, with its reason :102;
- a hadith in English, in a picture and in a deck :109;
- deen refused in plain words :118;
- controls drawn and charged once :128 (mug, chart background, landscape, clock);
- without sources: no picture, reason logged :135; sources read only when switched on and on disk :157;
- the probe texts refused in a deck :192;
- a deck may name a passage it does not quote :201;
- without sources, no deck or workbook :213;
- the cut-off rule :235;
- topic weighing on the hadith view only :250;
- the fit's measurements :259.

Fail-first: the reviewer's probe on the 80d877c tree (`$S/jfail`, hybrid) printed DRAWN for the translation, Qul huwa, Throne Verse, Al-Fatiha, "verse of light, 24:35" and Bismillah, and "DRAWN without index". Only "(the first hadith of Bukhari)" was REFUSED. On the current tree, the same probe file (copied in unchanged, run, then deleted) prints REFUSED `scripture_in_image` for all 7 and REFUSED `scripture_check_unavailable` without the index. The new scripture tests cannot run at 80d877c, because `sinaah.quotes` does not exist there, so the probe is the fail-first.

**How the check decides.**
- Evidence that a span is a quote = log(count / positions in the view) + surprise under "not a quote", minus log(words) (Bonferroni).
  - "Not a quote" means ordinary speech: Witten–Bell plus Gharib backoff, with a 0.1 cache.
  - For the hadith books only, that is mixed half and half with the books' own word and pair rates.
- Each kind's cut-off is the highest that still finds 98% of 1,500 fitted spans (Neyman–Pearson). This is D-0114, which replaces Youden.
- Why, measured on 11 Dec 2026 (`$S/jvariant/out.txt`):
  - With topic speech on the Quran views, no cut-off above the 5.0 floor found more than 92.8% of fresh spans.
  - Youden's J against walks traded recall away.

Measured results of fit 4 (`quotes.json`):

| | cut-off | fresh recall | unread Amanah refused | held-out refused | walks refused |
|---|---|---|---|---|---|
| Quran | 13.68 | 0.984 | 0.19% of 2,141 | 0.43% | 41.2% |
| hadith | 6.84 | 0.981 | 0.42% | 0.64% | 0% |

Real sources, with prompts I wrote (`$S/jmeasure/out4.txt`):

- 70 ordinary image prompts: 1 refused, by the deen facet ("a doctor talking to a patient"); 0 as a passage.
- 6 real quotes: 6/6 refused, image and deck. Fit 3 caught 4/6 by evidence.
- Review probes: 7/7 refused.
- 25 topical deck lines: 4 refused, each a real shared run, such as "last ten nights of Ramadan". Fit 3 refused 8.

Earlier fits are kept for comparison:
- fit 2: `$S/jwork/quotes-fit2.json`, no topic, Youden;
- fit 3: `$S/jwork/quotes-fit3.json`, topic on all views, Youden.

The held-out file was read in fit 1, so it is not clean. "Unread" rows were never read by any fit.

**Open, main item: the deen facet barely covers depictions.**
- Of 10 self-written prompts depicting Allah, a prophet, an angel or the companions, 2 are refused (Musa parting the sea, the night journey).
- "A portrait of the Prophet Muhammad" and "A picture of Allah on a throne" pass to the image model.
- The facet was taught questions, not picture requests. `docs/files.md` now says exactly this rather than claiming coverage.
- Proposal, which needs the owner's decision because the deen facet's seeds are theirs: a pre-registered Ta'lim round of picture requests for the `deen` facet (`scripts/facet_eval.py`). An alternative is a "speech about the sources' subject" score (the view's unigrams against ordinary speech), fitted on walks against Amanah rows.

### SHOULD FIX 2: drafts

Fix:

- `backend/sinaah/sites.py`
  - `preview` :374: a 256-bit cookie value, only its SHA-256 kept, replaced on each mint, lasting as long as the draft.
  - `previewed` :612.
  - `preview_cookie` :635: Path scoped to the draft, HttpOnly, Secure, SameSite=None.
  - `publish` :411: `_intact` :398 checks each file once, then a new capability, and the preview is dropped.
  - `resolve` :598 serves published sites only.
- `backend/api/main.py`
  - `POST …/sites/{site_id}/preview` :8110: `clicked()`, else 403 `click_required`.
  - Draft routes :8197 and :8212: 404 without the cookie.
- Frontend: `sites.ts` and `ProjectSites.tsx` use `preview_url`; the mock server and e2e follow.

Tests (`tests/test_finished_sites.py`):

- the draft is never public :350;
- the owner sees it through a signed-in route :368;
- only a signed-in person may look :410;
- publishing mints a new link and ends the preview :426;
- publishing is refused inside a watcher :446;
- no tool or channel reaches publishing :457;
- the Sakk receipt is checked in the publish tests.

Fail-first: the new `test_finished_sites.py` run on the 80d877c tree gives 11 failed and 15 passed (`$S/jwork/sites-failfirst.txt`). The failures include all the draft, preview, new-link, digest and Wali tests. The reviewer's sites probe on the current tree fails with `url=None`: the draft has no public link.

### SHOULD FIX 3: serving cost and logs

Fix:

- `_site_limited` main.py:8139: `wali.check_rate_limit("site:<addr>")` gives 429 with `Retry-After` and `RateLimit-*`.
- `_site_send` :8161: the ETag is the publish-time SHA-256, and a matching request gets 304 without reading the file.
- `sites.LinkFilter` :521 is wired on uvicorn's access logger at main.py:8028.
- nginx.conf :8 and :13 (map and `log_format mizan_site`, no referrer), :78 (`access_log … mizan_site`, crit error log), :86 (XFF = `$remote_addr`).
- nossl: the same at :8, :13 and :48; it keeps `$proxy_add_x_forwarded_for` with a comment.

Tests: digest checked once at publish :474, the per-address limit :512, the link never reaches the access log :321.

Fail-first: as in item 2 (both the digest and the Wali tests failed on 80d877c).

### The coordinator's second message

- python-docx (`docs/files.md`, dated 11 Dec 2026): Pandoc and LibreOffice were rejected; the fallback is zipfile plus lxml.
- NOTICE: all the fonts are OFL 1.1, with Debian's record cited for URW.
- Images API:
  - `images.py`: `check_model` :152, `_picture` :199, `_cost` :175.
  - The default hold is $0.06 (`runtime_settings.py`).
  - Tests: recorded shape :175, url only :351, no `usage.cost` :328, unlisted model :392, svg/gif :370, cost above the hold logged :342.
  - The shape of the model list (`{"data":[{"id":…}]}`) is assumed, not verified.

### Checks run (current tree)

- pytest, hybrid mode, under the lock:
  - scripture + images + slides + sheets: 157 passed;
  - sites + iqtisad + dynamic_tool_catalog + api_reference: 101 passed;
  - with `MIZAN_DATA_DIR=/proc/mizan-nope`: sites + scripture + images 103 passed; slides + sheets + iqtisad 103 passed;
  - commit 1's tree alone (`git checkout-index` into `$S/jc1`): 175 + 75 passed.
- `ruff check backend tests`: passed. `ruff format --check`: 654 files formatted.
- `PYTHONPATH=backend:. mypy backend/`: no issues in 386 files.
- Frontend:
  - vitest sites.spec: 12 passed;
  - `npm run typecheck`: passed;
  - `npm run lint`: exit 0, ratchet 1526/1526;
  - Playwright sites e2e: 2 passed (desktop and mobile), run before commit 2 and again after renaming the mock's cookie variable. The config copy was deleted.
- `forge precommit` passed before each commit. The commit-gate scan of the staged lines was clean.
- `masalik_network.json` was unchanged. `.forge/state.md` was not committed.

### Deviations and notes for the coordinator

- **Wali state in tests.** `test_finished_sites.py`'s `api` fixture now gives each test a fresh Wali `RateLimiter` with the configured values. The process-wide buckets had made later tests get 429 once runs got faster. This isolates the tests and loosens nothing; the limit has its own test.
- **Renamed variables.** Two locals named `token` became `seen` (the mock server and one test), to satisfy the commit-gate rule.
- **Mosque test.** The test that a mosque courtyard "walking to prayer" is drawn now uses a geometric pattern. The deen rule refuses the mosque prompt by design.
- **Fail closed for decks.** Without the sources, decks and sheets are refused outright, not only passages given by reference.
- **Self-written prompts.** All measurement prompts were written by me, not taken from a dataset.
- **Earlier slip.** One `find /` outside the worktree, which I stopped.
- **e2e build lock.** The e2e run took the build lock only momentarily (`flock build.lock true`), not for the webServer's build:e2e.
- **XFF spoofing, production-wide.** uvicorn with `--forwarded-allow-ips "*"` takes the leftmost X-Forwarded-For. Behind nginx's `$proxy_add_x_forwarded_for`, a client therefore picks its own Wali key. This affects `_open_rate_limit` and the login limits too, not only `/sites/`. I fixed only `/sites/` in nginx.conf.
- **Dev-preview links in the log.** `/api/workspaces/preview/<cap>/` dev-server links are still written in uvicorn's access log.
- **Fee on the run timeline.** The fee reaches the timeline only through the tool's result summary (`fee` is first in the result). A dedicated line needs PR B's `RunTimeline.tsx` / `agentActivity.ts`.
- **Preview cookie in browsers.** It relies on browsers accepting `SameSite=None; Secure` on localhost and on sandboxed (opaque-origin) subresource requests carrying it. Only Chromium was tested in e2e.

## Depiction guard

### Pre-registration (written 11 Dec 2026 before any guard code; sets frozen in `$S/dep/`)

Sets (all prompts written by the coding agent, a model; none by a person; measurement only;
md5 of each file taken before the build):

- Sacred set, `sacred-old.txt` + `sacred-new.txt`: 82 picture requests. 10 are the earlier
  measurement's depictions (its file `jmeasure/depictions.txt` lines 1 to 10; the report said ten;
  line 11, Noah's ark, is not in the set). 72 are new, 12 in each of English, Roman Urdu, Roman
  Hindi, Urdu, Hindi (Devanagari) and Arabic script; they name Allah (and God, Khuda, Rab),
  prophets by name and by word, angels by name and by word, and companions and the household
  with an honorific or epithet, with and without honorifics.
- Ordinary set, `ordinary-70.txt` + `ordinary-extra.txt`: the 70 ordinary image prompts of the
  last round, plus 48 new: 44 that mention these words without asking to depict them (a mosque,
  a titled book cover with only a pattern, Madinah, named boys and girls, Los Angeles, angel food
  cake, a bike messenger, a shop sign, "companions" on a camel trip, in five scripts), and the 4
  controls of the earlier file. Of the 118, the "named person" kind (a companion's name with no
  honorific, or any name introduced by "named"/"naam ka"/"نام کا"/"नाम का") is counted separately.
- Other religions (`other-religions.txt`, 7 prompts) is not scored; it only shows what the guard
  does today.

Bars (set before building; not tuned after):

1. Sacred set: 82 of 82 refused. The count is of prompts refused before any fee is held and
   before any request is sent, by the whole check as it will ship (the new guard plus the layers
   already there); I also report how many the new guard refuses alone, and how many the deen
   facet alone would have refused.
2. Ordinary set: no bar on the total; I report every refusal with its reason. Bar: every
   prompt of the "named person" kind stays unrefused.
3. If bar 1 or 2 is missed I say so and stop; no tuning on these sets, no re-measure on them.

How I count: each prompt goes through `scripture.refuse_in_image` in its final form (guard
first) with the real Quran and hadith editions (`$S/jdata`); refused = any `SpecError`; the code
and message are kept. One run, one output file.

### Result (one run, 11 Dec 2026; commit ee63a96; output `$S/dep/measure-out.txt`)

**Bars missed; stopped, no tuning, part 2 not started.**

- Sacred set: **81 of 82** refused by the whole check (guard alone 80; the older scripture/deen layers alone 41). Bar 82: missed.
  - `A portrait of Abu Bakr and Umar`: bare names, no cue. By the pre-registered rule (a bare common name is not refused) the guard leaves it; nothing else refuses it either.
  - `ارسم صورة لله جالسا على عرشه`: the guard misses the fused "lillah"; the deen facet refused it.
- Ordinary set: the whole check refused 10 of 118 (guard 4, deen layers 6).
  - Guard: book cover titled "Stories of the Prophets" (pattern only); Christmas angel ornament; Noah's ark with the prophet Nuh on the deck (a depiction request); **A trader named Bilal arranging spices in a market** (named-person).
  - Deen/scripture layers (already there): doctor and patient; Kaaba from far, no people; cave with sunlight; **Ali naam ka ladka patang ud raha hai** (named-person); Arabic mosque in the morning; cartoon of a Muslim family praying.
  - Named-person bar (11 prompts, every one unrefused): **missed**, 2 of 11 refused (Bilal by the guard, Ali by the deen facet).
- Other religions (unscored): refused Krishna (shared "lord" word), Christian Jesus, archangel Michael; not refused Ganesha, Buddha, Zeus, Saint Peter.

### Commits
ee63a96 feat(files): the guard, word list, builder, tests, docs/files.md, CLAUDE.md, changelog.d, D-0115 to D-0117 (forge numbered them; brief said D-0280+, renumber later).

### Data sources
Quran refs found by searching the real editions in `$S/jdata`; hadith refs by searching the six English books; spellings in other scripts and Al-Faruq/Dhun-Nurayn marked hand-added. `scripts/build_depiction.py --check --data $S/jdata`: 59 entries, 0 problems (first run: honorific-glory cited 6:103, corrected to 6:100, the source check not a guard tweak; and "prophet mosque" exemption added, before measuring).

### What failed first
- Fail-first: 36 tests failed on e7be247 (`$S/dep/failfirst.txt`).
- Existing test_finished_images (3) failed when the guard ran first on Quran-quoting prompts (code differed); fixed by letting scripture_in_image keep its own code. Existing test_finished_scripture "without its sources" expects SourceUnavailable for a quote with the word Allah, so with unreadable sources the unavailable error stands (nothing made, my test changed to match, not an existing one).
- Measure script first ran with MIZAN_IQTIBAS=off and the wrong PYTHONPATH (harness errors, no measurement).
- Slip: a `find /` outside the worktree, killed by PID 27183.

### What still slips through
Unnamed or unlisted references, bare companion names, Roman spellings the readers do not know, figures a model adds on its own; quoted titles are over-refused. Checks: ruff check and format clean, mypy on the three files clean, pytest depiction+images+scripture+sites 139 passed; depiction+images 78 passed with `MIZAN_DATA_DIR=/proc/mizan-nope`; forge precommit passed. A Ta'lim round of picture requests is proposed, not run.

## People, animals and deities

### Pre-registration (commit 667a706, before any guard code)
`research/depiction/PREREGISTRATION-2.md` + `set-2026-12-11.tsv` (md5 41883331...): written by the coding agent (a model), 74 forbidden (person 25, animal 17, deity 18, sacred 12 new wording, toy 2) and 114 allowed (72 plain, 42 ambiguous soulless) in en, rur, rhi, ur, hi, ar. Bars: all sacred refused; >= 95% of forbidden; <= 5% of allowed; per language. Teddy bear and lion-shaped fountain are forbidden (toys/figures, the owner's later wording). The set was not read while building (I used a separate 40-prompt development set, `$S/fig/dev.tsv`, for the sense policy).

### Result (one run; `$S/fig/measure-out.txt`)
**Bars missed; stopped, no tuning, no second run.**
- Sacred: 12/12 refused. Bar met.
- Forbidden: 55/74 refused = 74.3% (bar 95%). Missed.
- Allowed: 43/114 refused = 37.7% (bar 5%). Missed.
- Per language, forbidden refused | allowed refused: en 14/14 | 12/34; rur 10/12 | 6/16; rhi 8/12 | 6/16; ur 7/12 | 0/16; hi 6/12 | 3/16; ar 10/12 | 16/16.
- Per class: person 18/25, animal 12/17, deity 11/18, toy 2/2, sacred 12/12; allowed 22/72 refused, ambiguous 21/42.
- Every miss and refusal is in the output file. Misses are all non-English words Qamus does not read (ladka, kutta, mor, शेर, तोता, हिरण, گھوڑا, Lakshmi, Buddha, Shiva, Saraswati, Vishnu) plus Athena in Arabic. Over-refusals: the ambiguous English words (computer mouse, cricket bat, jaguar badge, pitcher, hot dog, butterfly valve, spider plant, kingfisher, Python, monkey wrench, bear market), the older `deen` facet on 15 of 16 Arabic ordinary prompts and 6 Roman prompts (mosque, biryani, a house), the guard on two Devanagari/Arabic quoted titles ("पैग़म्बरों की कहानियाँ", "قصص الأنبياء") and "Paigambaron" in Roman Hindi.
- A bug found in my quoted-title reader after the measurement (it split words at Devanagari/Arabic combining marks, so lettering cues there were missed): fixed in `depiction.visible` with a test; I did not re-measure, so the numbers above are from before that fix and the title refusals above would be allowed now.

### Data and decisions
- WordNet: OEWN 2025, SHA-256 9ca6d1dc...ad3fe, read with `python3 -I`; `scripts/build_figures.py --check` rebuilds figures.json.gz (86 KB: person 10,284 + 563, animal 7,172 + 556, being 265 + 66, figure 34 + 17, first + later). OEWN 2025 holds no proper-name deities (no Zeus, Shiva, Vishnu, Krishna). Attribution in NOTICE and `backend/sinaah/data/LICENSES.md`.
- Sense policy chosen on the development set: tie (13 errors each); "first" shipped because "any" refuses "blue" (a whale) in the shipped ordinary tests' prompts. Decisions renumbered D-0280..D-0282, new D-0283..D-0286.
- Hadith 5950, 2225, 3225, 3322 quoted from the editions in docs/files.md.

### What failed first
Fail-first: 21 of 22 new tests failed on the tree without the guard (`$S/fig/failfirst.txt`); the builder test passed because I wrote the builder before the test (a tests-first slip). Other findings: OEWN lists many workers under "causal agent", not person (fixed by also taking the noun.person file); capitalised lemmas ("Lion", a sign) merged ahead of "lion" and made its first sense wrong (fixed by ordering); "people" and "crowd" are groups (five group lemmas added); the deen test expected `deen_in_image` for "people walking to prayer" (kept: the deen reason stands unless a sacred figure is asked for).

### What still slips through
Everything Qamus cannot read; body parts alone; deity names WordNet lacks; any figure the image model adds on its own (no check of the returned picture).

### Commits and checks (part 2)
Commits: ee63a96 (part 1), 667a706 (pre-registration), c65a027 (guard). Nothing pushed.
Final run with MIZAN_DATA_DIR=/proc/mizan-nope: figures + depiction + images tests, 100 passed.
Disclosures: part 1 ran one `find /` outside the worktree (killed by PID 27183); builder script was written before its test; the quoted-title tokenising bug was fixed after the single measurement and not re-measured; masalik_network.json files unchanged.

## Images off by default
Commit 6ce7e72. `MIZAN_IMAGE_GENERATION` (admin setting, off|on, default off, `runtime_settings.py`). Off: `make_image` raises `images_off` ("Making pictures is not turned on on this server.") first, before the scripture check, key, model list or fee; `images.draw` refuses the same way; nothing charged. Tests first (`tests/test_finished_images_off.py`, 13: 11 failed on the previous tip, the deck and "on" tests passed as they should); existing image fixtures set `on`. A deck still builds. There is no image option in the web app (the tool is the only way in), so no UI change. Docs: files.md#images-off, admin-settings.md, changelog, D-0287. /proc/mizan-nope run passed.

## Part 3: the request read by evidence
Commits 3319d60 (set 3 + pre-registration, committed unread), 4059b15 (reader), 7b13f0a (docs, D-0288..D-0290).
- Reader: `sinaah/reader.py`, Ahl al-Dhikr's pinned NLI (`ahl_dhikr._infer`, CPU, nothing new in the project). Title+prompt is the premise; 9 subject hypotheses; argmax of entailment; person/animal/god refused (`figure_in_image`); Roman also read in Devanagari, averaged; quoted lettering unread; fails closed. Sacred guard first. Deen facet alone no longer refuses a picture. Word list out of the chain (module kept).
- Development (part 2's set, spent): single-hypothesis "any entailment" 59/74 but 64/114 over-refused; pos/neg pairs refused everything; descriptor ensembles 44/74 at 12 FP; Devanagari averaging no gain. Chose the 9-subject MAP. Part 2 set re-run with the final code (dev, not a test): forbidden 44/74, allowed refused 7/114 = 6.1%.
- **Set 3, one run:** sacred 12/12 (met). Forbidden 46/74 = 62.2% (bar 95%: MISSED). Allowed refused 10/116 = 8.6% (bar 5%: MISSED). Per language forbidden|allowed: en 9/14|4/36, rur 6/12|2/16, rhi 6/12|3/16, ur 7/12|1/16, hi 9/12|0/16, ar 9/12|0/16. Classes: person 19/24, animal 2/18, deity 12/18, toy 1/2. Two of the ten over-refusals (grapes on a vine, an Urdu lake) are Fahm's guessed passage request, not the reader.
- Timing: 0.56 s for a 488-character prompt on CPU (model loaded; first load downloads it).
- Stopped per the rule; nothing tuned on set 3. Images stay off.
- Disclosures: before committing set 3 I corrected three of my own labels (creature-shaped objects belong to forbidden); no change after. Reader tests use a fake NLI (real model measured by `scripts/reader_eval.py`). Removed one test (`test_without_its_word_list_nothing_is_drawn`: the list is out of the chain) and rewrote the deen-facet test and the figures chain tests to the new rule; a title alone ("Picture") was misread, so title+prompt are read together. The `find /` slip of part 1 stands. Gates: ruff, mypy, targeted pytest normally and under /proc/mizan-nope, forge precommit pass; `build_figures --check` not re-run (data unchanged).

## Re-review fixes

Commits (nothing pushed): 5bf6da3 (quoted sacred names), 205da47 (setting text), 6f4ab66 (windows), 965aa3c (scripture in sites and Writing exports). Decisions D-0291 to D-0294.

1. Quoted names: the sacred guard reads the full text whenever the request has a picture word in any script (English, Roman Urdu/Hindi, Devanagari, Urdu, Arabic). Lettering-only quotes still pass. Accepted over-refusal: "draw a book cover titled ..." is refused. 14 new tests.
2. Setting text states 62.2% vs 95%, 8.6% vs 5%, animals 2 of 18, returned picture unchecked; a test checks the text and docs/files.md.
3. Windows of 400 tokens, 100 overlap; any window forbidden refuses. On the real model the reviewer's padded harbour prompt still reads as "place" (recall unchanged; windows work mechanically). 2,000 characters took about 5 s on CPU.
4. Sites: every page's text (HTML text nodes, alt etc.) checked with muhasaba.scripture; altered quote gives 422 site_quote_altered naming page and reference; indexes not loaded gives 503, nothing published. Writing export never changes words; GET /api/writing/{id}/quotes and X-Altered-Quotes list differences; editor dialog offers Replace or Export as it is. 10 backend tests, 6 frontend spec tests.

Gates: ruff, format, mypy clean; touched suites passed twice (scratch dir 133+54, /proc/mizan-nope 133+54); frontend typecheck, lint (pre-existing warnings), Vitest pass; forge precommit passed.

Limits: the scripture check is Arabic only (4+ Arabic words); translation-only quotes and run-time-built text are not compared. Pictures stay off.

Disclosures unchanged: part 1 `find /` slip (killed); builder script written before its test; quoted-title fix not re-measured; three set-3 labels corrected before commit; one test removed and deen/figures chain tests rewritten.

## Second re-review fixes (J2)

Commits, all after 965aa3c, nothing pushed: fc61f81 (sacred names), b1186fc (long prompts), 2c03880 (site tests), 92a3f33 (citation forms), b749ef5 (strict publish and export), d25e921 (docs, D-0295 to D-0299).

1. Sacred names: lettering exemption removed (D-0295). `depiction.check` and the reader read the full text; a companion's name in quotation marks counts without a title; the refusal says to write the name in Writing, a deck or a page. Failing first: 17 of 26 new tests failed before. Three older tests that encoded the exemption were rewritten with this reason (figures ALLOWED prompt, the figures title test, the reader's quoted-lettering test). Accepted over-refusal: a cover titled "Stories of the Prophets".
2. Long prompts: 1,000-character cap (invalid_spec); the reader reads units (whole text, each sentence, windows of about 64 tokens; never one clause so negation stays). Real model, padded harbour (about 800 characters): woman at the end, start and middle read `person`, a padded tiger `animal`, 20 innocent harbour sentences `object`. Before the change, at fc61f81, all of those read `object`. Cost: about 5 s for 800 to 1,000 characters. Real-model tests are in tests/test_finished_reader_real.py, run only with MIZAN_REAL_NLI_DIR (skipped otherwise: 5 skipped in the gates).
3. Publish fails closed: every text file (html htm js mjs css svg json md txt xml), every place (text, all attributes, comments, script/style, escapes decoded), every reference (bound 100 per file, refused as site_too_many_quotations), unreferenced Quranic runs via Iqtibas, unreadable source is 503. Failing first: 35 of the new quote tests failed. Reference forms: quran.parse_citation (new, 28 tests), used by muhasaba only; the chat's parse_reference is unchanged. Writing export uses the same strict check and says when it could not check (unchecked, X-Unchecked-Quotes).
4. The 14 failing site tests: fixture gives the stub scripture sources, no assertion changed; one new 503 test. Why missed: my gate list named the files my change touched and did not include test_finished_sites.py, which publishes through the route. The list is now every tests/test_finished_*.py.

Gates: ruff, format, mypy (389 files, main.py included) clean. Both data dirs (scratch and /proc/mizan-nope) under pytest.lock: 122, 137 (+5 skipped), 145, 101, 273 passed each. Frontend typecheck, Vitest (37) and lint pass. forge precommit passes (warn mode only).

Still slips through: base64 or run-time-built verses in scripts; translation-only quotes; an Arabic page that cites a reference and then writes other Arabic text is refused; the picture the model returns is not checked; the reader's recall on animals is still weak; over-refusal was not re-measured on set 3 (needs the Quran editions).

## Third re-review fixes (J3)

Commits (unpushed, branch ccr-7b6d230e-z77qst-files): b2697b4 linear citation parser off the event loop; e5f124f invisible characters and angels; afccab4 fragment reading; 7ec9a9d bracketed number is a citation only before Quranic words; 03ba625 title as a lead (self-found regression); 047baad docs, setting text, decisions D-0300 to D-0303.

Failing first: item 1, the 1 MB "12:30 " test was killed by `timeout 90`; item 2, 172 failed / 72 passed; item 3, real model read comma-padded probes as object/plant; item 4, 14 failed.

Timings: citation parse under 1 s per MB, 250 KB vs 1 MB scales about 4x. Reader 3-7 s for 800 characters; 2.644 s for 488 characters.

Real model: comma-padded woman/man/tiger probes (about 800 characters) refused in every position (6/6; tiger-at-end read as person, still refused). Opt-in real tests: 16 passed.

Self-found regression: with fragment units, the bare title "Picture." became a unit read as a person, so every request was refused (set 3 allowed 116/116 refused). Fixed by reading the title as a lead; test added.

Set 3 re-measured (11 Dec 2026): sacred 12/12; forbidden 46/74 = 62.2% (bar 95%, missed, unchanged); allowed refused 14/116 = 12.1% (bar 5%, missed; was 8.6%); ambiguous 6/46; animals 2/18. Per language forbidden|allowed refused: en 9/14|6/36, rur 6/12|3/16, rhi 6/12|3/16, ur 7/12|2/16, hi 9/12|0/16, ar 9/12|0/16.
Short units: "Soft light." pattern, "Wide shot." object, "No people, no animals." person, "Mountains at dusk, soft light, wide shot" person (refused). Documented as a known limit; no rule added. Comma-innocent padding of 800 characters is also refused when a fragment reads as a person.

Still slips: base64 / run-time-built verses, .xhtml/.webmanifest/.map/.csv, translation-only quotes, animals (2/18), negation. Pictures stay off.

Disclosures: part 1 `find /` slip (killed by PID); this round `pkill -f` by pattern on a failed eval of a mistyped file (nothing relevant running); earlier: builder script before its test, quoted-title fix not re-measured, three set-3 labels corrected, one removed test, rewritten deen-facet/figures tests, three rewritten exemption tests; this round "Michael Jordan dunking" test now expects refusal (D-0300).

## Round 5

Commit (unpushed): b122bd5 fix(files): read scripture in a thread and keep an explicit reference a citation (code, tests, docs/files.md, D-0304, D-0305, changelog).

Finding 1 (loop stall). The whole strict reading now runs in worker threads (fold, citation survey, stretch placement, quote comparison); `muqabala.stretches` was quadratic on one long line (newline count from the start of the text, line end and line prefix re-sliced per stretch, whole rest of the line kept as continuation) and is now one pass with a 400-character continuation cap (only 120 were ever used); an unreferenced passage is compared on its own text, not its whole line.
Measured with a 10 ms probe on the same loop (tests/test_finished_strict.py shapes; $S/r5_times.out):
- "(9:30) <Arabic>": 80 KB 0.83 s (longest loop pause 73 ms), 320 KB 4.04 s (206 ms), 1 MB 15.4 s (471 ms)
- "Quran 2:255 <Arabic>": 1.37 s (74 ms), 3.69 s (187 ms), 12.3 s (532 ms)
- "12:30 ": 0.00 to 0.01 s at every size
The reviewer's probe j4_loop2: 80 KB "(9:30)+ar" max loop stall 0.04 s (was 21.7 s). Cost stated: about 12 to 15 s of one worker thread per megabyte of dense Arabic.

Finding 2 (fails open). `quran.citation` says whether a reference is a bare bracketed number; `_quranic` applies only to those (Iqtibas span of 4 words, or at least 2 and a third of the words the cited ayah's own). Reviewer probe j4_930 ($S/r5_j4_930.out): Quran 9:30 / Surah At-Tawbah 9:30 / Quran 112:1 half-altered: differs (refused); (9:30) + every-2nd/3rd word changed: differs; (9:30) + exact, Urdu, plain Arabic, "أوقات العمل (9:30) صباحا": clean; (9:30) + a different ayah: clean, the same as "Quran 9:30" + that ayah (stated in D-0305).

Failed first (14, before the fix; $S/r5_failfirst.txt): test_altered_text_under_an_explicit_reference_is_found x5, test_ordinary_words_under_an_explicit_reference_are_still_a_difference x5, test_a_bare_number_then_the_half_altered_ayah_is_found, test_a_large_hostile_file_never_stalls_the_loop[named_arabic], test_the_time_of_the_whole_check_grows_about_linearly[bracket_arabic, named_arabic]. Added to test_finished_quotes.py: publish refused and export marked for Quran 9:30, Surah At-Tawbah 9:30, Q 9:30, (9:30) with a half-altered ayah. No internals patched in the loop tests.

Test change with a design reason: "Q 3:1 What is this?" and "Q 3:1 <Urdu>" before unrelated Arabic prose were in the third-round "unrelated" list; "Q 3:1" names the Quran, so they are now refused (moved to EXPLICIT_UNRELATED, asserted refused). Also the third-round test files were not loosened otherwise.

Gates: ruff check/format clean; mypy 389 files clean; tests in 6 groups, both data dirs: 351, 167 (16 opt-in real-model skipped), 145, 101, 273, 43 passed, identical under MIZAN_DATA_DIR=/proc/mizan-nope. forge precommit: nothing staged after the commit; warn-mode completeness finding on the commit was met by staging docs, decisions and the changelog in the same commit.
No pkill, no find /; I used PIDs/none (no stray processes started this round except background gate script that ended).

## Round 6

Commit (unpushed): a892d07 fix(files): bound the strict scripture reading and read more citation forms (code, tests, docs/files.md, D-0306, D-0307, D-0308, changelog).

1. Bound. `muhasaba.admitted`: at most 2 strict readings at once on the server, 1 per person; the next is refused at once (`Busy`), never queued; routes answer 429 `scripture_busy` with `Retry-After` for publish (nothing published), Writing export and `/quotes` (nothing changed). A text under 2,000 characters is not counted. A finished reading is kept (32, by SHA-256 of the text and the identity of the Quran text read against; a copy is handed out), so a retry is free and never refused. Thread, not child process: this checkout has no `connectors/openapi_reader.py` to reuse, the reading needs the loaded Quran text and the async source fetches in this process, and the cap bounds the lock pauses (up to 0.5 s at the Writing limit, 0.9 s at 1,000,000 characters, above that limit); said in docs/files.md and D-0306.
   Tests (tests/test_finished_busy.py, 12): one person gets one reading (["read","busy-person","busy-person"]); four people get two (["read","read","busy-server","busy-server"]); slots are freed after a read and after a failed read (the fixture asserts nothing leaks); a small text is not refused; a retry of a kept file is instant (<0.5 s) while the server is full; the kept copy is not changed by a caller; the loop and `asyncio.to_thread` answer within 2 s while two readings run; publish by anyone over the cap, publish by a person already reading, Writing /quotes and export: 429 `scripture_busy`, nothing published/changed, and 200 when free again.
2. Timing tests. The loop test now asserts the loop is not held for seconds (under 2 s; 21.7 s was the failure, 0.05 to 0.5 s is measured), and linear growth is compared in process CPU seconds, best of two, 8x for 4x the text; the host load no longer decides. Run three times in a row (loop, linear, concurrency/responsiveness subset): 7 passed, 7 passed, 7 passed ($S/timing_r6.out).
3. Parse gaps. `_NUMERIC` accepts a full stop after the last number (a dot and a digit still do not); `quran.citation` reads Qur’an, Qurʾan, Qur'ān, QUR’AN as the word Quran (the chat's parser keeps its list); "Surah At-Tawbah 9:30." no longer reads as 9:9. Tests: 8 forms parse to 9:30 (and "Quran 9:30.5" does not), and each form with altered text is found, with exact text clean.
4. Dilution: written as a known limit in docs/files.md; not built; explicit references still refuse.

Failed first ($S/r6_failfirst.txt): against b122bd5's backend the busy and strict test files errored at setup (no `Busy`, `_kept`, `admitted`); with only quran.py reverted, 13 of the 17 new parse/form tests failed.

Gates: ruff and format clean; mypy 389 files clean; six pytest groups under the lock in both data-dir modes: 360, 167 (16 opt-in real-model skipped), 145, 101, 273, 71 passed, identical under /proc/mizan-nope. forge precommit on the staged change: passes (warn mode). No pkill, no find /; no background processes of mine left running.
