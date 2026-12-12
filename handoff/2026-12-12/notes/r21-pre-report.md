# PR E run 1: long tasks with a result

- **Worktree:** `/home/user/wt/mizan-longtasks`
- **Branch:** `ccr-7b6d230e-z77qst-longtasks`
- **Commit:** `6d17a80e7eace9bacd8873b0f31cf0ab2682244d`, "feat(tasks): tasks home, library files and documents in chat". It is one commit of 43 files, kept local: nothing was pushed and no PR was opened.

The cloud config copy `frontend/playwright.cloud.config.ts` and the folders `frontend/dist-e2e` and `frontend/test-results` were deleted and never committed. `.forge/state.md` was not committed (it is gitignored).

## What was built (file:line)

### 1. Tasks home at `/tasks`

- **Page:** `frontend/src/pages/TasksHome.tsx`.
  - A labelled task box ("What should MIZAN do?") with Start as the one gold action. Start goes to `/chat?new=1` and carries the task in router state.
  - Three groups, "Needs you", "Working" and "Done", each with its count. Every row links to `/chat/<id>`, and Done rows show their outcome (Finished, Failed, Stopped or Interrupted).
  - Loading, error and empty states. The empty state reads "No tasks yet. Describe one above and press Start." There is also a "Show more" button.
- **Grouping logic:** `frontend/src/features/tasks/logic.ts`, built from the sessions list and Standup's `live`/`recent`. Katib's statuses map to words: `complete`→Finished, `failed`/`raised`→Failed, `stopped`→Stopped, `interrupted`→Interrupted.
- **Task sent once:** `frontend/src/features/chat/ChatPage.tsx:27-71`. It reads the pending task once, starts a new session, and sends after the session id changes. Refs are used instead of setState in effects.
- **Route and way in:**
  - `frontend/src/app/router.tsx:154` adds the route.
  - `router.tsx:206` adds a "Your tasks" link in the Automations header.
  - That link goes through a new optional `actions` prop in `frontend/src/app/SectionLayout.tsx`.

### 2. Files at `/library/files`

- **API:** `GET /api/files` at `backend/api/main.py:7434`, with the pure merge logic in `backend/api/files.py`.
  - It lists artifacts (with their versions) and Writing documents, merged newest first by parsed time. A plain string sort would be wrong, because artifacts carry second precision and Writing microseconds.
  - It pages with `limit` (1–100), `offset` (0–5000) and `next_offset`.
  - `chat_open` is true only while the chat exists and is the caller's.
  - If the Writing store is unreadable, it lists artifacts only and sets `documents_unavailable: true`.
- **Store change:** `backend/writing/store.py` gains `listing(..., sources=False)`; the default behaviour is unchanged.
- **Previews:** they use the routes that already check the owner (`GET /api/artifacts/{id}`, `/versions` and `GET /api/writing/{id}`). No new content route was added.
- **Page:** `frontend/src/pages/FilesPage.tsx`, with helpers in `frontend/src/features/files/logic.ts`, plus the Library tab and route at `router.tsx:174` and `:187`.
  - A paginated list.
  - Previews through `ArtifactPreview`: text, Markdown, code, image, and HTML in an iframe sandboxed without `allow-same-origin`.
  - A Version picker and a Preview/Source toggle (a fieldset).
  - One gold Download action.
  - "Open the chat it came from", shown only when `chat_open` is true, and "Open in Writing" for documents.
  - Loading, error and empty states (the empty state has an "Open a chat" link).

### 3. Documents in a chat (Qira'ah)

- **Reader:** `backend/perception/qiraah.py`.
  - The kind is decided from the bytes, never the file name.
  - PDF is read through its text layer with PyMuPDF, which was already a dependency (`pyproject.toml:81`).
  - Text, Markdown and CSV are read as UTF-8.
  - Limits: 10 MB each and 4 a message.
  - Refusals are typed:
    - Word, Excel, PowerPoint, OpenDocument and older Office files → 415 `document_unsupported`;
    - a PDF with no text layer → 422 `document_scanned`;
    - plus `document_unreadable` and `document_too_large`.
  - `for_model` fences each document with `amanah.fence` and cuts it at 30,000 characters, with a note the model reads.
  - The text is kept per owner under `media/<owner>/documents/<sha>.txt`.
- **Chat side** (`backend/api/main.py`):
  - `DocumentIn` at :1050 and `StreamChatMessage.documents` (`max_length=4`) at :1080.
  - `_prepare_documents` at :2741: refusals happen before anything runs.
  - `_user_metadata` at :2770: the message keeps only `id`/`name`/`kind`, never the text.
  - `_earlier_documents` at :2780: a document is read this turn and the next.
  - The fenced text is added to the task at :3334, after the command and skill are resolved.
- **Erasing:** `backend/memory/mahw.py:502-576` (`_attached`, `_document_ids`, `qiraah.erase`) erases a chat's documents, unless another of the owner's chats still carries the same file. The receipt reports `removed["documents"]`.
- **Frontend:**
  - `frontend/src/utils/chatDocuments.ts`: kinds, at most 4 per kind, and 36 MB in all.
  - `ChatProvider.tsx` sends `documents: [{name, data}]` and keeps `documents` on the message.
  - `types.ts`.
  - `components/ChatDocuments.tsx` shows chips with the name and the kind word.
  - `components/ChatAttachments.tsx` gives a file icon and a labelled remove button.
  - `utils/chatFailure.ts` treats the four document codes as refusals made before anything ran, so the plain sentence shows.

### 4. Save as document under any answer

- `frontend/src/features/chat/ChatThread.tsx` drops the `hasResearch` condition, so the button shows under any finished answer of your own chat.
- `backend/writing/chat.py:115-118` adds the "## Sources asked" section (from `usage.ahl`) and the "## Checks" section (from `usage.sidq`).

### Mock server and e2e

- **Mock server:** `frontend/e2e/mock-server.mjs`.
  - New route `GET /api/files`.
  - The stream now echoes `documents` metadata.
  - PK bytes (a Word file) get a 415 `document_unsupported`.
- **Spec:** `frontend/e2e/tasks-files.spec.ts`, 8 tests on desktop and phone, with axe on the Tasks home, its empty state and Files.

### Docs

- New: `docs/tasks-and-files.md`.
- Updated:
  - `docs/basar.md`: new "Documents in a chat" section;
  - `docs/mahw.md`, `docs/writing.md` and `docs/api-testing.md`;
  - `CLAUDE.md`: 440 routes, the routes line, and a Key Files entry;
  - `CHANGELOG.md` under `[Unreleased]` (this repository has no `changelog.d/`).
- Regenerated: `docs/api-reference.md` and `docs/openapi.json` (440 routes).

## Test map: each test was seen failing before its fix

**pytest**

- `tests/test_qiraah.py`, 13 test functions (16 cases):
  - Unit tests: a PDF read from its text layer, a scan, kind from the bytes, Office refused, image/binary/empty/large refused, the cut with its note, the fence, and owner-only storage.
  - API tests: a document reaches the model and the message keeps its id and name; the next message still reads it and the one after does not; a refusal comes before anything runs; at most 4 documents; deleting the chat erases it.
  - All failed before `qiraah.py` existed (import error).
- `tests/test_files.py`, 5 tests:
  - merging by time rather than by spelling;
  - newest first and paginated;
  - **another person's files are never listed and read as 404**;
  - an erased chat is not offered;
  - an unreadable documents store still lists the artifacts.
  - All failed before the route existed (404).
- `tests/test_writing.py::test_an_answer_saved_as_a_document_keeps_the_sources_asked_and_the_checks`: it failed, then passed.

**Vitest**

- `features/tasks/logic.spec.ts`. This spec was corrected to Katib's real statuses (`complete`, `stopped`, …); it failed against the first mapping, then passed.
- `features/files/logic.spec.ts`.
- `utils/chatDocuments.spec.ts`.
- `utils/chatFailure.test.ts` gains the document codes.

**Playwright**

- `e2e/tasks-files.spec.ts`. The first run had 14 passing and 2 failing:
  - The task-box test found its text twice in the page, because the chat's heading takes the task as its title.
  - The locator now counts the text inside `.chat-message-container` exactly once, before and after the answer.
  - That is still the check that the task was sent as one message, and the stream count is still asserted to be 1.

## Checks (tails)

**Backend** (output in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-pre-checks/`)

- `ruff check backend/ tests/ scripts/`: "All checks passed!", exit 0.
- `ruff format --check backend/ nlp/ tests/`: "655 files already formatted", exit 0.
- `PYTHONPATH=backend:. mypy backend/`: "Success: no issues found in 374 source files", exit 0.
  - The first run found 2 errors in my new files: an `Optional.get` in `files.py:47` and an `Any` return in `qiraah.py:266`. Both were fixed and the run is clean.
- pytest, under `pytest.lock`, on `test_qiraah`, `test_files`, `test_writing`, `test_basar`, `test_mahw*`, `test_artifacts`, `test_chat_sse`, `test_dynamic_tool_catalog` and `test_api_reference`:
  - Normal run: "247 passed in 85.24s", exit 0.
  - With `MIZAN_DATA_DIR=/proc/mizan-nope`: "1 failed, 246 passed". The one failure is the known main failure, `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`. It raises `FileNotFoundError: '/proc/mizan-nope/workspaces'` in the workspace store, which this change does not touch.
  - Note on timing: the mypy fixes in `files.py`/`qiraah.py` (two equivalent typing rewrites) landed while the first pytest run had already started. The second run imported them.

**Frontend** (`cd frontend`)

- `npm run typecheck`: exit 0.
- `npm run lint`: exit 0.
  - 154 oxlint warnings against a cap of 162; none is new. The two that appear in files I touched, `ChatPage.tsx:135` (role region) and `ChatAttachments.tsx:9` (setState in effect), were already there before this change.
  - Colour ratchet: "Raw palette colour classes: 1522 (allowed 1522)". I lowered the max to 1522.
- `npm test`: "Test Files 52 passed (52), Tests 383 passed (383)".
- `npm run test:utils`: all checks passed, exit 0.
- `npm run build`, under `build.lock`: "✓ built", exit 0.
- `npm run size`: exit 0. The app shell entry is 171.22 kB of a 190 kB limit; the Writing editor is 176.77 of 180 kB; styles are 33.8 of 40 kB.
- Playwright, under `e2e.lock` with ports 8774/4184, on `tasks-files`, `smoke` and `writing`, desktop and phone: "41 passed, 1 skipped (2.4m)", exit 0.
  - The skip is the smoke spec's own phone-only test on desktop.
- Not run locally, as the orchestration rules leave them to CI: the full pytest suite and the other e2e specs.

**ForgeKit**

- `forge precommit`: "staged changes pass (43 file(s), warn)".
- `forge docs sync --base HEAD~1`: the only flags on the docs I touched are the English words "itself" and "response", which are false positives.
- `forge handoff`: written.

## Decisions recorded (`.forge/decisions.md`)

- **D-0087:** document text reaches the model through `amanah.fence`, not `amanah.guard`.
  - `guard` neutralises an instruction before `scan_message` can see it, and it cannot taint a run outside `bind()`.
- **D-0088:** documents travel inline in the stream request, as Basar's images do, not through an upload route.
- **D-0089:** each document is cut at 30,000 characters, with a note the model reads.
- **D-0090:** there is no command-menu entry for Tasks in PR E.
  - The only slash menu is the Composer's, and the sidebar is `AppSidebar`; both are PR B's files.
  - The way in is a "Your tasks" link in the Automations header.
- **D-0091:** "Documents you saved" means Writing documents, not the invoices in Documents.
- **D-0092:** the Tasks home is a top-level `/tasks`, because `/automations/tasks` is already the queue's task list.
- **D-0093:** Office files are refused twice: by name in the composer, and by their bytes on the server.
- **D-0094:** the composer keeps one message's attachments under 36 MB together, because base64 grows them and nginx refuses bodies over 50 MB.

## Departures from the brief

- **`frontend/src/features/chat/Composer.tsx` (PR B's file): only the attach control changed.**
  - The type lists now come from `utils/chatDocuments.ts`.
  - Office files get a toast ("MIZAN cannot read {name} yet"); unknown or oversized files get "Choose an image, a PDF, text, Markdown or CSV file, or audio, under 10 MB".
  - `mergeAttachments` replaces the images-only merge.
  - The menu label is now "Attach images, documents or audio", and `accept` is widened.
  - This comes to about 20 lines, with no other change.
- **`amanah.fence` instead of `amanah.guard`** for document text; accepted by the coordinator.
- **No command-menu entry**; accepted by the coordinator.
- **`/tasks` rather than `/automations/tasks`** (D-0092).
- **`ChatPage.tsx`** (not on any PR's list) takes the pending task from router state, using the same two-step pattern as the code home.
- **`ChatThread.tsx` no longer reads `hasResearch`.** The helper stays in `features/writing/api.ts` and is still tested by `api.spec.ts`, but it is unused now; I left it in place.

## Run 2 items moved by the coordinator

- To PR J: slides, spreadsheets, docx/pdf output and site hosting.
- To PR K: share links.
- Not done here and not reassigned: reading Office files and OCR for scans. Today both are refused in plain words.

## Open items

1. **Tasks entry in the command menu and the sidebar.** It needs PR B's `Composer.tsx` slash menu and `AppSidebar.tsx`.
2. **Mahw's trace search.** It does not yet search kept document text for 20-character pieces. The file itself is erased with the chat.
3. **nginx body limit.** Four 10 MB documents plus images can reach nginx's 50 MB limit once base64 is counted. The client caps a message at 36 MB in all, and the server still accepts each part up to 10 MB.
4. **Orphaned document files.** Documents stored before a later refusal (for example a 409 for a run still going) stay on disk until the chat is erased, as Basar's images do.
5. **An old name in `writing.spec.ts`.** It still says "Deep research answer" in a comment and a test name. I left it unchanged, since it still passes.

## Review fixes (review of 6d17a80: BLOCK) — commit `29624b20fe49c6ec2644f198b6e6979a53c89e5a`

The review is `review-e-report.md`; its probes are in `eprobe/`. Every finding below has a test in
`tests/test_qiraah.py` that was run against 6d17a80's code first. The fail-first logs are in
`r21-pre-checks/`: `review-fail-first.log` (19 failed, 10 passed, 18 errors), `review-fail-first-m4.log`
(18 failed), `review-fail-first-m4b.log` and `review-fail-first-s2.log` (after a test-bug fix, 2 failed,
4 passed). Where a test failed on old code only because a new API did not exist yet (`await read`,
`bind`, `attach`, `PARALLEL`), I say so; where it failed on the property, I give the old value.

| Finding | Fix (file:line) | Test | Seen failing on 6d17a80 |
|---|---|---|---|
| **M1** ZIP bomb | `qiraah.py:122` `_mimetype` reads `mimetype` only when stored (not compressed) and ≤ 100 bytes, through `archive.open(info).read(100)`; `:133` `_office` decides from `namelist()` and catches `NotImplementedError` | `test_a_zip_bomb_is_refused_without_unpacking_it` (a ZIP of a few hundred KB whose member is 256 MB; peak RSS must grow < 64 MB), `test_an_opendocument_file_is_named_from_its_members_alone` | property: `grew_mb: 397` (assert 397 < 64) |
| **M2** unbounded PDF in the shared pool | `qiraah.py:316` `_read_pdf`: `python -E -B -m perception.qiraah` child (`:394` `main`, `:384` `_limit`: RLIMIT_CPU 5 s, AS 1 GiB, FSIZE 0, CORE 0), killed in `finally` at 8 s wall, non-zero exit or a timeout = `document_unreadable`; `:269` `_slot`: 2 readers at once per event loop and one per person, 30 s queue, then 503 `document_busy`; 300 pages; the child answers on a dup of fd 1 while its fd 1 points at stderr so parser output cannot corrupt the JSON. Mirrors `taqwim/reader.py` (D-0098) | `test_a_pdf_that_never_finishes_parsing_is_refused_in_seconds_and_leaves_no_reader` (eprobe's nested-XObject PDF < 4 KB: refused < 15 s, no child left), `test_pdf_readers_are_bounded_in_number_so_a_few_messages_cannot_take_the_server`, and the honest-PDF tests (`test_a_pdf_is_read_from_its_text_layer_whatever_its_name`, `test_a_scanned_pdf_says_so_in_plain_words`) | property: "still running after 40 s"; the concurrency test failed on the missing `PARALLEL` |
| **M3** quadratic patterns | `qiraah.py:72` `_MARKDOWN`: `^[ \t]*`-style anchors, bounded repeats (`{0,12}`, `{1,500}`, `{0,4000}`); `:226` classifies the cut text only | `test_a_text_file_built_against_the_patterns_is_classified_in_linear_time` (1 MB of `[`, 1 MB of newlines + `x`, `**a` and table repeats; each read and each `_text_kind` < 2 s) | property: "still running after 60 s" |
| **M4** a document maps to an action | the text never enters the task: `main.py:3459` `qiraah.bind(read_now)` beside `basar.bind`; `qiraah.py:444` `bind` / `:459` `attach`; `agents/base.py:4477` the model loop's request = `qiraah.attach(task)`; `:4838`, `:5440` Amanah scans read the attached text; `tadbir/lisan.py:271` Lisan's prompts get it except `OWN_WORDS` (`qiraah.py:63`: plan_steps, fill_arguments, browse_steps, form_checks, recap); Hifz (`hifz.py:77,115,546`), Talaqqi (`talaqqi.py:137,197`) and Athar (`athar.py:391,441`) neither keep nor give back while one is bound | `test_a_document_never_maps_to_an_action_and_still_reaches_the_model` × {hybrid, mizan} × {code, arithmetic, schedule, remember} × {"Summarize this document.", "Is document ka khulasa likho"} = 16 cases, through `POST /api/chat/stream` with a real agent: no tool call, no note, no watcher, the model's request holds the document, the saved user message is the ask alone. Plus `test_the_turns_documents_go_with_the_text_the_model_reads_and_nowhere_else`, `test_lisan_writes_with_the_document_but_maps_and_learns_from_the_persons_words`, `test_an_answer_that_read_a_document_is_neither_kept_nor_given_back_by_its_words`, `test_a_program_kept_without_the_document_is_not_given_back_with_it`. The helper-only test at old `:107` is gone | property, 12 of 16: hybrid and mizan ran `workspace_run` with `print(1234 * 5678)` or the `os.listdir` code, and built a "MIZAN project" (`workspace_create`) from the schedule sentence. **The 4 "remember" cases passed on 6d17a80** once the test's own bug (`UserRecord.user_id` → `.id`) was fixed: Fahm already reads pasted regions out of the person's words, so no note was kept even before. They stay as guards |
| **S1** orphaned texts | `main.py:2765` `_read_documents` reads and checks all first, stores nothing; `:3331` `_keep_documents` runs after `memory.save_message` (D-0099) | `test_a_refused_message_leaves_none_of_its_documents_on_disk` (eprobe `orphan_probe.py`'s case: a readable text then a scanned PDF, 422) | property: the text file was left in `media/…/documents/` |
| **S2** training capture and `qasd.learn` | follows from M4: `agents/base.py` capture keeps `prompt=task`, now the person's words; `engine.py:612` learns from them | `test_training_candidates_keep_the_persons_words_and_never_the_documents[hybrid,mizan]`, `test_lisan_writes_with_the_document_but_maps_and_learns_from_the_persons_words` | property, both modes: the captured prompt held the fenced document (`review-fail-first-s2.log`) |
| **S3** file name outside the fence | `qiraah.py:415` `for_model`: `amanah.fence(f"File name: {name}\n\n{text}")` | `test_the_file_name_reaches_the_model_inside_the_fence` | property: assert False (no fenced region held the name) |
| **S4** Mahw's trace search | `mahw.py:579` loads the erased documents' text before erasing; `:779` probes up to `DOCUMENT_PROBES` (200, `:46`) pieces of it beside the messages' 400 | `test_erasing_a_chat_looks_for_copies_of_its_documents_too` | property: traces 0 (assert 0 > 0) |
| **S5** 36 MB on the server | `main.py:2741` `MAX_ATTACHMENT_BYTES`, `:2753` `_check_attachments` from the base64 length before decoding, 413 `attachments_too_large`; called at `:2995` before images or documents are read (D-0100); `frontend/src/utils/chatFailure.ts` shows its sentence (and `document_busy`'s) | `test_a_messages_files_together_are_bounded_on_the_server_too`; `chatFailure.test.ts` | property: 400 instead of 413; Vitest: "a document MIZAN cannot read (document_busy) is a refusal…" failed first |
| **Nit** shared temporary name | `qiraah.py:479` `store`: `<sha>.<16 hex>.tmp`, `replace`, `unlink(missing_ok=True)` in `finally` | `test_two_stores_of_one_document_never_share_a_temporary_file` | property: both stores used `….1048.tmp` |

Doc and comment now true: `docs/basar.md` "Documents in a chat" (items 1–7 rewritten), the
`qiraah.py` docstring, the `main.py:3459` comment, `docs/mahw.md`, `docs/tasks-and-files.md`,
CLAUDE.md's Qira'ah entry, the CHANGELOG `[Unreleased]` entry.

**Timings against the fixed reader** (`review-timing/timing.py`, the reviewer's inputs):

Run on this 4-CPU host (load average about 3 from other sessions' tests), 11:42 UTC. "RSS grew"
is the change in the process's peak RSS across the call.

| Input (the review's) | Before (review) | Now |
|---|---|---|
| ZIP, deflate, 256 MB `mimetype` member (261,050 B) | RSS +397 MB (fail-first) | `document_unreadable`, 0.00 s, RSS +0 MB |
| ZIP, bzip2, 1 GB member (919 B) | about twice the member in RSS (review: 200 MB member, +400 MB) | `document_unreadable`, 0.00 s, RSS +0 MB |
| PDF, nested XObjects, 10^7 draws (2,380 B) | 24.7 s in a shared thread | `document_unreadable`, 5.03 s (CPU limit), no child left |
| PDF, nested XObjects, 12 levels, 10^11 draws (3,268 B) | about 3 days | `document_unreadable`, 5.08 s, no child left |
| PDF, Flate stream to 200 MB (204,292 B) | 0.44 s | 0.63 s (`document_scanned`: no text) |
| Honest one-page PDF | | read in 0.21 s |
| 1 MB of `[` | quadratic: days at 10 MB | read, 0.00 s |
| 1 MB of newlines + `x` | quadratic | read, 0.01 s |
| 10 MB of `[` (the upload limit) | | read, 0.02 s |

Raw output: `review-timing/timing.log`.

**Checks**

All logs in `r21-pre-checks/`.

- `ruff check backend/ tests/ scripts/`: "All checks passed!"; `ruff format --check backend/ nlp/
  tests/`: "655 files already formatted".
- `PYTHONPATH=backend:. mypy backend/`: first run 1 error, `athar.py:65` "Returning Any from function
  declared to return bool" (my `_reading` delegated to `hifz._reading`); now reads `qiraah.current()`
  itself. Re-run: "Success: no issues found in 374 source files" (`review-mypy2.log`).
- pytest under `pytest.lock`, `-n 4 --dist loadscope`, on the 29 files the change reaches
  (`test_qiraah`, `test_files`, `test_writing`, `test_basar`, `test_mahw`, `test_chat_sse`,
  `test_tadbir`, `test_api_reference`, `test_dynamic_tool_catalog`, `test_athar`, `test_talaqqi`,
  `test_khatimah`, `test_learner`, `test_amanah`, `test_siyaq`, `test_research`,
  `test_learning_auto`, `test_tadqiq`, `test_tadrib_student`, `test_teacher_calls`,
  `test_documents`, `test_iqtisad`, `test_sidq`, `test_tabayyun`, `test_fahm_context`,
  `test_chat_usage`, `test_muqabala`, `test_personal_agents`, `test_taqwim_reader`):
  - normal: "885 passed, 3 skipped in 79.43s" (`review-suites-normal2.log`);
  - `MIZAN_DATA_DIR=/proc/mizan-nope`: "1 failed, 884 passed, 3 skipped" (`review-suites-proc2.log`);
    the failure is the known one on main,
    `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`
    (`FileNotFoundError: '/proc/mizan-nope/workspaces'`).
  - The first data-dir run stopped at collection on test ids built from ZIP bytes (open item 7).
- `tests/test_qiraah.py` alone: 47 passed.
- Frontend: `npm run typecheck` exit 0; `npm run lint` exit 0, ratchet "1522 (allowed 1522)";
  `npx vitest run` 52 files, 383 tests passed; `npm run test:utils` passed; `npm run build` under
  `build.lock` "✓ built", exit 0; `npm run size` exit 0 (app shell 171.21 of 190 kB).
- Playwright under `e2e.lock` (ports 8774/4184), `tasks-files` + `smoke`, desktop and phone: two
  runs, "34 passed, 1 skipped, 1 failed" each, a different `tasks-files` test each time, same
  symptom (open item 6). The config copy and `dist-e2e` were removed after each run.
- `forge precommit`: first refused ("staged added lines look like a credential in
  tests/test_qiraah.py": a variable named `secret` holding a made-up patient note); renamed to
  `record`; then "✓ staged changes pass (17 file(s), warn)".
- `forge docs sync`: the only flags on the docs I touched are the English words "runs" and
  "material" (false positives).
- `forge verify --base origin/main`: the first run was INCOMPLETE: "pytest -q" (the whole suite, one
  process) passed its 10-minute default while other sessions shared the CPUs, and I renamed the
  office test's ids during it (`review-forge-verify.log`). Re-run on a quiet tree with the budget
  earlier builders used, `MIZAN_DATA_DIR=<fresh scratch dir> FORGE_VERIFY_TIMEOUT_MS=3600000 flock
  pytest.lock forge verify --base origin/main`: `tests: ✓ pass (pytest -q, npm test (frontend), npm
  test (vscode-extension))`, `packages: 3/3 covered (1 excluded)`, `symbols checked: 269`,
  provenance run `9dfa9fed-2bb8-4d70-b875-0101b7a11049`, **PASS**, exit 0
  (`review-forge-verify2.log`). Its "possible hallucination" list (Files, owner, isinstance,
  frozenset, …) is Python builtins and words from docs.
- `forge handoff`: written after the commit.

**Decisions:** D-0095 (the channel; supersedes D-0087's placement in the task string), D-0096
(`OWN_WORDS`), D-0097 (the reuse gates), D-0098 (the PDF child mirrored from taqwim), D-0099
(store after save), D-0100 (36 MiB on the server).

**Superseded open items:** 2 (Mahw's trace search), 3 (the server-side bound) and 4 (orphaned
document files) above are fixed here.

**Open items from this round**

1. Basar's images still store before the message is saved (`_prepare_images`); S1's order is not
   applied to them, as the brief said to leave Basar alone.
2. The training capture keeps the person's words as the prompt, but the answer may restate the
   document. Gating the capture while a document is read is a possible follow-up.
3. Nested sub-agent runs (`subtask`, `delegate_task`) also receive the bound documents, as they
   receive Basar's images.
4. `taqwim/reader.py` and `qiraah._read_pdf` are two copies of one bounded-process pattern; one
   shared helper could replace both.
5. A Katib rerun carries no documents (it replays the person's words).
6. **A flaky e2e race in `ChatPage.tsx` (pre-existing; not changed here).** Two full runs of
   `tasks-files` + `smoke` each had one failure, in a different `tasks-files` test each time
   (`review-e2e.log`: mobile "Files previews a web page…"; `review-e2e2.log`: desktop "the Tasks
   home groups runs…"); run 1's run passed all 41. Both have the same symptom: after clicking a
   link to `/chat/chat-cut` from another page, the chat opens (heading "Invoices", "Check the
   three invoices", the sidebar's Chat link is `/chat/chat-cut`) but the address stays `/chat`.
   Likely cause, from the code: on mount, `ChatPage`'s second effect (`src/features/chat/ChatPage.tsx:50-61`,
   from main, not from PR E) sees `hasChat` false and `param !== sessionId` and calls
   `navigate("/chat", {replace: true})` while the first effect's `switchSession(param)` is in
   flight; when the switch lands before that navigation is applied, the effect re-runs with
   `param === sessionId` and does nothing, and the router then applies `/chat` with nothing left
   to correct it. The same path is the sidebar's chat links from any other page, so people can
   meet it (a reload then opens a new chat). This round's only frontend change is two codes in
   `chatFailure.ts`, which cannot reach navigation. A fix would keep the URL while a switch to
   the URL's own chat is pending (a ref set in the first effect, checked in the second); I did
   not make it here because it is outside the review's findings and `ChatPage`'s URL sync is
   main's code. CI's Playwright has `retries: 0`, so this can fail a main run until fixed.
7. Fixed while checking: `test_office_files_are_refused_with_a_plain_sentence` (from run 1) took
   its pytest ids from ZIP bytes that hold the time they were built, so two xdist workers
   collecting a second apart disagreed ("Different tests were collected between gw2 and gw3",
   `review-suites-proc.log`). It now has named ids (`word`, `excel`, `powerpoint`,
   `older-office`).

## Re-review fixes (re-review of 29624b2) — commit `14e538c` (pasted by the lead from the builder's reply; the harness refused the builder's own write)

Each item has a test that was seen failing first. Logs are in the `rr/` folder of the scratchpad.

| Item | Fix (file:line) | Test | Seen failing |
|---|---|---|---|
| Open item 6, the ChatPage race | `frontend/src/features/chat/ChatPage.tsx:41` adds an `opening` ref. The param effect sets it to the URL's chat while the switch is pending (`:48`). The URL-follow effect reads it (`:65`) and does not move the address until `sessionId` is that chat. Cleared when the switch lands or fails (`:50`, `:67`). To detect a failure, `ChatProvider.tsx:214` `switchSession` now resolves `Promise<boolean>`: false only when `loadChatHistory` calls `onMissing` (a 404), true otherwise (`:1235-1242`) | New `frontend/src/features/chat/ChatPage.spec.tsx` (real ChatProvider, mocked `authFetch`, router navigations held until the switch has landed). `:111` opening a chat from another page keeps its address; `:137` a chat the server does not know ends at `/chat` | `rr/chatpage-1-before.log`: both race cases failed. `rr/chatpage-2-guard-only.log`: the failed-switch case ended at `/chat/chat-gone`. `rr/chatpage-3-after.log`: 12 passed |
| e2e, five in a row | Test data only: `frontend/e2e/tasks-files.spec.ts:38` `mine()` adds the project name and, from the second repeat on, the repeat index | Tasks home and Files cases, `--repeat-each 5`, desktop and phone, ports 8774/4184 | `rr/e2e-repeat5.log`: 20 passed. `rr/e2e-full.log`: tasks-files + smoke, 35 passed, 1 skipped |
| N-1 | `backend/api/main.py:2998` `_read_documents` now runs before `:3000` `_prepare_images` (D-0104) | `tests/test_qiraah.py:588` | `rr/fail-first-n124.log` |
| N-2 | `backend/tadbir/lisan.py:264` `ask(..., purpose=None)`; `:273` uses `purpose or task or <caller>`. `plan_steps` passes `purpose=` at `:698`, `fill_arguments` at `:729` (D-0101: `task=` would also route to Wazn's cheapest model) | `tests/test_qiraah.py:902` | `rr/fail-first-n124.log` |
| N-3 | No code change; coverage test | `tests/test_qiraah.py:830`, hybrid/mizan × injected/plain, a real unattended run | `rr/n3-mutant.log` |
| N-4 | `backend/perception/qiraah.py:64` `OWN_WORDS` adds `research_plan` (D-0102) | `tests/test_qiraah.py:933` | `rr/fail-first-n124.log` |
| S5's rest | Known limit in `docs/basar.md` and `docs/tasks-and-files.md`: nginx `client_max_body_size 50M` bounds the body before the 36 MB count | — | — |

Checks: ruff, format, mypy (374 files) clean; pytest 167 + 374 passed; typecheck; lint 154 of 162, ratchet 1522; Vitest 386; `forge precommit` passed. Not run: full `forge verify`, build, size, full pytest.
Departures: `ChatProvider.tsx` changed (switchSession returns a boolean; `ProjectView.tsx` ignores it); N-2 uses `purpose=`; e2e `mine()` adds the repeat index.
Still open (accepted): Deep research's sub-agents still read the bound documents, fenced, in their own model loop.
Decisions D-0101 to D-0104.

## Stack on share links

Commits:
- Step 1: `9a64c98dbf0f430b9fed89e952d866c48c58f6cc`.
- Merge: `c37111f10b0abdb1d7d2f6cf0665faae8a3e72cc`, with parents 9a64c98 and 998b248. The share branch has since moved to b591748; that commit is not merged here.

### Step 1 (L-1, L-2, L-3)

L-1 and L-2:
- Fix: `frontend/src/features/chat/ChatPage.tsx:49-55`. When `switchSession` resolves false, the page calls `startNewSession()`.
- Departure: there is no mounted ref. The URL-follow effect makes the only move to `/chat`, and that effect never runs once the page is unmounted (D-0195).
- Tests: `ChatPage.spec.tsx`. Both failed on 14e538c (`rs/chatpage-l12-before.log`), and 14 pass now (`rs/chatpage-l12-after.log`).

L-3:
- Test: `tests/test_qiraah.py`, "…the_streamed_answer_is_the_clean_one", in hybrid and mizan.
- A mutant at `base.py`'s hold-back line fails both cases (`rs/l3-mutant.log`); the current code passes (`rs/l3-current.log`).

### Conflicts and how each was resolved

- `.forge/decisions.md`: resolved by lead-resolve.py. Theirs D-0087 to D-0176 come first, untouched. Mine are renumbered D-0177 to D-0195, and the cross-references inside them were renumbered too. No other file referenced my numbers.
- `CHANGELOG.md`: both sides, mine first.
- `CLAUDE.md`: theirs plus my lines. The route line reads 460 routes and ~13.8k lines.
- `docs/api-reference.md` and `openapi.json`: regenerated, 460 routes.
- `.color-ratchet.json`: 1491 → 1487.
- `ChatProvider.tsx`: `startNewSession(agentId?)` from main, and my `switchSession: Promise<boolean>`.
- `ChatThread.tsx`: Save as document and Share both show under any finished answer.

My hunks in `main.py`, `base.py`, `mahw.py` and `lisan.py` are byte-identical to my branch's.

### Hooks

- Done: the sidebar. Automations is now highlighted on `/tasks` (`AppSidebar.tsx:40,276`) instead of Tasks getting a seventh place (D-0196). An e2e assertion at `tasks-files.spec.ts:57` failed first (`rs/e2e-sidebar-before.log`).
- Not applicable: the command menu. There is no global one; the slash menu sends chat commands to the server.

### Checks on the merged tree

| Check | Result |
|---|---|
| Typecheck | exit 0 |
| Lint | 155 warnings, under the cap of 162; ratchet 1487/1487 |
| Vitest | 766 passed |
| `test:utils` | passed |
| pytest batch 1: qiraah, files, writing, mahw, basar | 132 passed |
| pytest batch 2: research, sharing, api_reference, dynamic_tool_catalog, chat_sse | 261 passed |
| pytest with `/proc/mizan-nope` | 206 passed |
| ruff | passed |
| Format check | passed |
| mypy | 381 files, clean |
| Build and size | passed; entry 175.82 of 190 kB |
| e2e: tasks-files and smoke, desktop and phone | 35 passed, 1 skipped (smoke's phone-only test on desktop) |
| `forge precommit` | passed, with a warning: `scripts/api_reference.py` is mode 100644, as on theirs |

Logs are in `rs/m-*.log`. The local Playwright config, `dist-e2e` and `test-results` were removed.

### Left for another PR

- The share-links snapshot commit (b591748).
- "Share this file" from Library → Files. The share dialog takes a `fileId`, but nothing in the app starts a file share yet; this is listed in `docs/tasks-and-files.md` under "Not yet".
- Basar's images being kept before the message is saved: this is main's code.

## Tasks in the sidebar

Both commits sit on dd4315d. Nothing has been pushed.

| Commit | What |
|---|---|
| `858847a` | fix(chat): a message sent while a dead chat loads stays in it |
| `0f0e30f` | feat(tasks): Tasks is a sidebar place with the automations pages as its tabs |

### 1. A message sent while a dead chat loads (858847a)

`ChatProvider.tsx` adds `sentIntoRef`, set by `sendMessage` once the person's message is appended and reset by `switchSession`. When the 404 arrives, `switchSession` starts a new session only if no send has started in that chat (`!missing || sentIntoRef.current === sid`). The person's message stays, and the server's words show.

Tests are in `features/chat/ChatPage.spec.tsx`:

- **"a message sent while a chat the server does not know is still loading stays, and its run goes on"**: failed on dd4315d (`rt/s1-before.log`: 1 failed, 6 passed), passes now.
- **The refused-send case**: passed before the change and is kept as a guard.

Checks:

- `rt/s1-after.log`: 17 of 17.
- tsc and oxlint: exit 0 (oxlint's two exhaustive-deps warnings are existing lines).
- `forge precommit`: passed.

### 2. Tasks in the sidebar (0f0e30f)

**Sidebar** (`app/SidebarPlaces.tsx`): Chat · Code · Agents · Library · **Tasks** (`/tasks`) · Settings, the same for a person and for an administrator. Tasks is lit (`data-active`) on `/tasks` and on every `/automations/*` page, and `aria-current="page"` is set on `/tasks`.

**Tab row** (`app/TasksSection.tsx`): a pathless layout route over `/tasks` and `/automations/*`, with h1 "Tasks" and `nav aria-label="Tasks pages"`.

| Who | Tabs |
|---|---|
| A person | Tasks · Watchers · Calendar · Schedules |
| An administrator | Tasks · Watchers · Calendar · Schedules · **Background jobs** (`/automations/tasks`, renamed from "Tasks") · Queue |

- The tabs are links with `focus-ring` plus `ring-inset`, so a scrolling row never clips the ring, and `aria-current` on the open tab.
- The row wraps on a phone.
- Every `/automations/*` address is unchanged (bookmarks, legacyTabs, push links).
- The "Your tasks" link in the Automations header is gone.
- The Tasks home's empty state is unchanged: "No tasks yet. Describe one above and press Start.", with the task box above it.

**Departure:** Calendar stays as a tab. The brief named Tasks · Watchers · Schedules, but dropping Calendar would leave `/automations/calendar` reachable from nowhere.

**Decision:** D-0197, "Supersedes D-0196: …". D-0196 is untouched, because the log is append-only and a replacement is marked in the new entry.

**Tests, each seen failing first:**

| Test | Before (log) | After |
|---|---|---|
| `app/SidebarPlaces.spec.tsx` (5) and `app/TasksSection.spec.tsx` (6) | 10 failed, 1 passed (`rt/s2-vitest-before.log`): no "Tasks" place, no nav "Tasks pages", no h1 "Tasks" | 11 of 11 (`rt/s2-vitest-after.log`) |
| e2e `tasks-files`, new test "Tasks is a place in the sidebar: one click from the chat, Watchers one more, and back" | Timed out on desktop and mobile waiting for link "Tasks" (`rt/s2-e2e-before.log`) | Passes |

What the new e2e test covers:

- From `/chat` to Tasks to Watchers and back to Tasks, on desktop and mobile.
- Tap targets of at least 24×24 px.
- No horizontal scroll in the row or on the page.
- Keyboard focus on a tab shows a ring.
- axe in light and dark, on Tasks and on Watchers.

The before run had 6 failures, all from the new label (desktop and mobile each):

- the new test above;
- the updated `tasks-files` test "the Tasks home groups runs…", which now enters through the sidebar's Tasks;
- `smoke` "every main page" (heading `/^Tasks$/` not found).

**Specs updated:**

- `e2e/tasks-files.spec.ts`: the new test, plus the Tasks home test entering through the sidebar. Every assertion is kept.
- `e2e/smoke.spec.ts`: the four `/Automations/` headings are now `/^Tasks$/`, and `/tasks` and `/automations/schedules` were added.
- No other spec clicked "Automations".

**Specs run:**

| Specs | Result |
|---|---|
| `tasks-files` and `smoke` | 41 passed, 1 skipped (the phone-only drawer test on desktop) (`rt/s2-e2e-after.log`) |
| `automation`, `calendar` and `working-alone` | 25 passed, 1 failed (`rt/s2-e2e-related.log`) |
| The failed test, rerun | 4 of 4 on `--repeat-each 4` (`rt/s2-e2e-automation-repeat.log`) |

The one failure was `automation.spec.ts:21` on desktop: axe reported color-contrast inside the "Delete old copies" dialog, most likely while the dialog was still animating open. My change does not touch that dialog. It is intermittent, failing 1 of 5 runs.

**Checks:**

| Check | Result |
|---|---|
| tsc | exit 0 |
| lint | exit 0; ratchet 1487 (allowed 1487) |
| Full Vitest | 79 files, 781 tests passed |
| test:utils | exit 0 |
| Build | exit 0 |
| Size | entry 175.96 of 190 kB; all budgets pass |
| ruff check and format on the 3 backend files | passed |
| pytest (`test_muraqabah`, `test_runtime_settings`, `test_taqwim_calendar`) | 83 passed |
| `forge precommit` | passed (warn mode) |
| `forge docs impact --since dd4315d` | clean |

Lint, full Vitest, build and size ran before the last edit, which moved the TasksHome description. tsc and the after-e2e ran with that edit in place.

**Docs and wording:**

- Updated:
  - `docs/tasks-and-files.md`, `docs/automation.md`, `docs/calendar.md`, `docs/muraqabah.md` and `docs/task-queue.md`;
  - the CLAUDE.md six-places line, route list and Calendar/Muraqabah lines;
  - the CHANGELOG `[Unreleased]` "Changed" entry.
- Three user-facing backend strings now say Tasks → Watchers or Schedules:
  - `automation/muraqabah.py:919`;
  - `taqwim/service.py:86`;
  - `runtime_settings.py:236`.
- Not changed, because neither exists on this tree:
  - the README names no sidebar items;
  - there is no "What MIZAN can do" text.

**Open item:** `/automations/tasks` and `/automations/queue` are hidden from non-administrators as tabs only. The routes themselves are not guarded in the frontend; the backend refuses them (admin-only `/api/queue/*` and WebSocket `task`).

**Clean-up:** removed the local Playwright config, `dist-e2e`, `test-results` and the scratch screenshot spec. Screenshots at 390 and 1280 px, light and dark, are in `rt/shots/`. Both `masalik_network.json` files are unchanged.

## Browser tests after the main merge

None of the five failures was a product bug. All three fixes are in the e2e files (commits f290b15, be6e38a, 9df4605); no app code changed, so no Vitest test was added (Vitest: 79 files, 781 tests pass).

1. **tasks-files.spec.ts:112 and :180 (desktop and phone): the invoices message seen 2 to 3 times.**
   Root cause: shared mock state, not a rendering duplicate. `standup.spec.ts:64-76` ("Continue the run") opens `/chat/chat-cut` and presses Continue, and the mock's `stream()` (`e2e/mock-server.mjs:570`) appends the request to `chat-cut` again, as the server does. The mock lives for the whole run, so `chat-cut` holds the message once more after the desktop standup run and once more after the phone one. Hence 2 on desktop and 3 on phone, and why a spec run alone passes. Same cause that d69e5c9 fixed for the share spec. The app renders what history returns.
   Reproduced first: `standup + tasks-files + coding` on desktop failed 3 (the same locators). The scratch worktree at 0f0e30f was not needed, since the cause is reproduced directly.
   Fix (be6e38a): the mock has a second chat, `chat-resume`, and an interrupted run `e...` (`interrupted(id, session)`); the standup spec continues that one, so `chat-cut` is never written.
2. **coding.spec.ts:68 (desktop): "Save" matched "Save as document".** That action is a chat answer action added in dbd4721 (`ChatMessage.tsx:868`) for every assistant message, the coding page's chat included, so it is intended. The merge editor's button is named exactly "Save" (`MergeEditor.tsx:156`). Fix (f290b15): `exact: true` (two places in the spec).
3. **Found while verifying, `tasks-files.spec.ts:63` was flaky (about 1 run in 3, both projects).** The axe scan ran straight after `emulateMedia`; the Tasks tabs use `transition-colors` (`SectionLayout.tsx:32`), so the active tab was read half way (#6c6c6c on #0c0c0c, 3.72:1, `.border-primary`). Fix (9df4605): wait two frames and for `document.getAnimations()` before scanning. Before the fix 4 of 12 and 3 of 16 repeats failed, after it 20 of 20 pass.

Checks (desktop and phone, mock 8792, preview 4202, under the e2e lock):
- `standup + tasks-files + coding + share`: `40 passed (2.5m)`
- `npm run typecheck`: clean. `npm run lint`: `Raw palette colour classes: 1487 (allowed 1487).` (warnings only, the same as before). `npm test`: `Test Files 79 passed, Tests 781 passed`.
- `forge precommit` ran after the commits: `nothing staged — nothing to gate`.
- One run of share.spec.ts desktop failed once while the machine killed a process for memory; it passed alone and in four later runs.
