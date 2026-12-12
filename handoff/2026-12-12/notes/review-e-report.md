# Independent review: PR E run 1 "long tasks with a result" (commit 6d17a80)

## VERDICT: BLOCK

Four must-fix findings, all in the new document path (`backend/perception/qiraah.py` and how
`backend/api/main.py` feeds it to the agent).
- Three let any signed-in person exhaust the memory of the single-worker server, or tie up its
  shared threads for hours to days, with one small attachment: a 3 KB ZIP, a 3 KB PDF, or a
  text file of a few hundred KB.
- The fourth breaks the spec clause "it never maps to an action". A request to summarise an
  attached document made MIZAN run the document's own program, or its arithmetic, in the
  sandbox, and send that program's output instead of the summary.
The Files page, the ownership checks, the HTML preview and Save as document hold up.

Reproductions are in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/eprobe/`.
The worktree was not edited.

## Must-fix

### M1. ZIP bomb: `_office` reads a whole ZIP member into memory
**Where:** `backend/perception/qiraah.py:91-98`.

**What happens:** `archive.read("mimetype")[:100]` decompresses the entire `mimetype` member and only then keeps 100 bytes. The 10 MB limit applies to the upload, not to what it expands into.

**Reproduction:** `eprobe/zipbomb.py` and `eprobe/zipsize.py`.
- A 311-byte ZIP whose `mimetype` member expands to 200 MB made peak RSS grow by 400 MB (about 2×) before the 422 "is a ZIP archive" refusal.
- A 3,177-byte bzip2 ZIP expands to 4 GB, so about 8 GB of RSS from one 3 KB attachment.
- Deflate reaches about 10 GB within the 10 MB limit; bzip2 reaches terabytes.

**Who and how bad:** any signed-in person, through `POST /api/chat/stream` `documents`. CLAUDE.md requires one uvicorn worker, so an OOM kill takes the server down for everyone.

**Fix:** read the member with a bound, for example `archive.open("mimetype").read(100)` after checking `getinfo("mimetype").file_size`. Better still, decide from `namelist()` alone and add a test with a high-ratio member.

### M2. Unbounded PDF parsing in a shared executor thread that cannot be cancelled
**Where:** `backend/perception/qiraah.py:159-173`, called from `main.py:2961` via `asyncio.to_thread`.

**What happens:** `pdf[n].get_text()` has no time or operation limit. Nested Form XObjects ("billion laughs") multiply the work: each level draws the next 10 times.

**Reproduction:** `eprobe/pdfbomb.py xobject N`. It costs about 2.5 µs per draw.

| File size | Draws | Time |
|---|---|---|
| 1,936 B | 10^5 | 0.5 s |
| 2,158 B | 10^6 | 2.5 s |
| 2,380 B | 10^7 | 24.7 s |
| 3,268 B (12 levels) | 10^11 | still parsing at 30 s (`timeout` exit 124); about 3 days at the measured rate |

- `eprobe/pdfbomb_spread.py` shows that memory stays flat. This is a CPU and thread exhaustion problem, not an OOM.
- A Flate content stream is linear: 200 MB took 0.44 s, so about 22 s for a 10 MB file.

**Impact:**
- The thread runs on after the client leaves and cannot be cancelled.
- The default executor has min(32, CPU+4) threads (8 on this 4-CPU host).
- So a few such messages (each with 4 such PDFs) stall every `asyncio.to_thread` call in the server; `main.py` alone has 123 of them.
- The chat limit (60 a minute) does not help.

**Fix:** read PDFs in a child process with a wall and CPU limit, killed on expiry, and refuse with `document_unreadable`. Add a test with a nested-XObject PDF that must be refused quickly.

### M3. ReDoS in `_text_kind`, which runs on the whole text before the cut
**Where:** patterns at `backend/perception/qiraah.py:35-43`; `_text_kind(text)` is called at `:234` on up to 10 MB of text, before `_cut` at `:235`.

**What happens:** two of the Markdown patterns are quadratic:
- `\[[^\]\n]+\]\(` on a run of `[`;
- `^\s*(?:[-*+]|\d+[.)])` with `re.MULTILINE`, where `\s` crosses newlines, on a run of newlines followed by one character.

**Reproduction:** `eprobe/redos.py`.

| Input | 5 KB | 10 KB | 20 KB | 40 KB |
|---|---|---|---|---|
| Run of `[` | 0.12 s | 0.50 s | 2.14 s | 8.92 s |
| Run of newlines, then one character | 0.27 s | 1.07 s | 4.48 s | 19.6 s |

- A 1 MB `.txt` costs about 1.6 hours of a thread; 10 MB costs days.
- It has the same executor impact as M2, from a plain text file.

**Fix:** classify only the cut text (the first 30,000 characters). Make the patterns linear: `^[ \t]*` instead of `^\s*`, and bounded repeats such as `[^\]\n]{1,500}`. Add a test with a large adversarial input under a time bound.

### M4. A document's content maps to an action (spec clause 3 not met)
**Where:**
- `main.py:3329-3334` appends `qiraah.for_model(read_now)` to `task_content`, which goes to `agent.execute`.
- Tadbir then gives the whole task to Fahm (`tadbir/engine.py:381-382`).
- Fahm's builders read the whole message, fence included: `_run_code` → `_fenced_code(message)` and `calc.find_expression(message)` (`fahm.py:381-401`); `watch_request(message)`; `remember` keeps `m`; and so on.
- Only `fahm._own_words`, which is used for links, file names and the hub, leaves pasted regions out.

**Reproduction 1:** `eprobe/fahm_probe.py`, on `fahm.understand` with the task built exactly as `main.py` builds it.

| Document contains | Person's message | Fahm reads |
|---|---|---|
| A ```` ```python ```` block | "Summarize this document." | `run_code` (P 0.54), code = the document's program |
| A ```` ```python ```` block | "Is document ka khulasa likho" | `run_code` (P 0.65) |
| "Totals: 1234 * 5678 = ?" | any of the four messages | `run_code` (P 0.94-0.99) |
| "Every day at 9 am send the report …" | any of the four messages | `build_project` (P 0.88-0.97) |

`amanah.scan_message(task)` found nothing in any of these, so the run is not tainted and nothing asks.

**Reproduction 2:** `eprobe/e2e_script.py hybrid <doc> "<ask>"`, end to end through `agent.execute` in `hybrid` orchestration (the production default). The tools are faked through `_execute_tool_safe`, a scripted model would write the summary, and the task is built exactly as `main.py:3334` builds it.

| Document | Person's message | What happened |
|---|---|---|
| Notes with a ```` ```python ```` block | "Is document ka khulasa likho" ("write a summary of this document") | `run_code` (P 0.51); `workspace_run {"command": "import os\nprint(os.listdir('/'))"}` ran; **0 model calls**; the answer is the code and its output, with no summary |
| "Totals: 1234 * 5678 = ?" | "Summarize this document." | `run_code` (P 0.99); `workspace_run {"command": "print(1234 * 5678)"}` ran; 0 model calls; no summary |
| The same document with a code block | "Summarize this document." | `converse`, a summary (the margin is thin) |
| The schedule document | "Summarize this document." | `converse` on this path |

The document also decides the reply language: Fahm read the Hinglish request as `en`.

**Impact:**
- In production, a summary request runs the attached file's program with `workspace_run` in the person's sandbox, or in the project the chat is bound to, with no question asked.
- The answer is that program's output instead of the summary the person asked for.
- A document someone else wrote decides what MIZAN does.
- `docs/basar.md:88`, `qiraah.py:10` and `main.py:3333` all state the opposite.

**Why the tests did not catch it:**
- `tests/test_qiraah.py:107` (`…never_as_the_persons_words`) asserts only `fahm._own_words(task)`, a helper the recipe builders do not use, so it passes while the property fails.
- Every API test in `test_qiraah.py` runs under conftest's `MIZAN_ORCHESTRATION=llm`, so Tadbir never sees a document anywhere in the suite.
- `forge verify` PASS therefore says nothing about this clause.

**Fix:**
- Give Tadbir and Fahm the person's words only. Pass document text to the model through context or a separate block, not in the string Fahm reads, or strip `amanah.pasted` fence regions before `fahm.understand`/`understand_parts`/`partly_understood`.
- Add a hybrid-mode test asserting no tool call for "Summarize this document." plus a document holding code, an expression or a schedule.

## Should-fix

### S1. Document text is kept with no way to erase it after a refusal
**Where:** `main.py:2741-2766`.

**What happens:**
- `_prepare_documents` stores each document (`qiraah.store`) as soon as it is read.
- A later refusal in the same message leaves the earlier texts on disk. That covers a scan, an unsupported file or a file too large, and also any refusal before `memory.save_message`, such as a 409 or the ledger.
- No message names those texts. Mahw finds documents only through message metadata, and there is no account-deletion route.

**Reproduction:** `eprobe/orphan_probe.py` calls the real `_prepare_documents` with a text file and a scanned PDF. The result is 422 `document_scanned`, and `media/<owner>/documents/<sha>.txt` still holds "Patient: A. Khan. Diagnosis: confidential."

**Fix:** read all the documents first, then store them, and only once the message is saved. Or sweep files that no message references. Basar's images have the same pattern; the builder's open item 4 names it.

### S2. Document text becomes training candidates and learned wording
**Where:**
- `agents/base.py:5054` captures `prompt=task` (fenced document text included) under `training: on`.
- `tadbir/engine.py:612` runs `qasd.learn(store, user, task, …)`, which learns the full task as request wording.

**What happens:** consent is respected (stateless, `learning: off` and no training choice all skip these), and Mahw erases by chat. But up to 4 × 30,000 characters of third-party text a person attached become their "own words" training candidates.

**Fix:** set fenced regions aside, as `tadrib.lesson_text` already does.

### S3. The file name sits outside the fence
**Where:** `qiraah.py:254`, `f"Attached document {doc.name} ({kind}):\n" + fence(…)`.

**What happens:** a file's name is chosen by whoever made it, up to 120 characters. It reaches the model as the person's own words.

**Reproduction:** `eprobe/name_probe.py`. Amanah flags an instruction in the name only because its first ~60 characters also land in the sanitised fence label.

**Fix:** put the name inside the fence.

### S4. Mahw's trace search does not see document text
**Where:** `mahw.py:538` (`texts`).

**What happens:** document text is not in the erased texts that get searched, so a receipt can report no traces while copies of a document remain in another store, such as a project or agent hand-off. The builder's open item 2 names it.

### S5. Request body size
4 images and 4 documents of up to 14 MB of base64 each come to about 112 MB of JSON, parsed before validation. The app relies on nginx's 50 MB limit. This is low severity and mostly true before this change.

### Nit
**Where:** `qiraah.store` (`:278`) uses a per-process temporary name.

**What happens:** two threads storing the same file at once share the temporary path, and `replace` can raise `FileNotFoundError` (a 500).

## Spec clauses

| Clause | Status |
|---|---|
| 1. Tasks home: `/tasks`, task box, grouping, empty state | Met. |
| 1. Reached from the command menu | Not met: D-0090, which the coordinator accepted. |
| 2. Files: owner-only, paginated, previews, download, open the chat | Met (verified below). |
| 3. Documents: ≤ 10 MB each, ≤ 4 a message, kind from the bytes, cut with a note, the message keeps only id/name, scan refused in words, Office refused | Met. |
| 3. "never maps to an action" | Not met (M4). `amanah.fence` is used instead of `guard`, which the coordinator accepted, but the property the clause asks for fails. |
| 3. "Mahw erases the kept file" | Met only for messages that were saved (S1). |
| 3. Parsing bounded (focus point 2) | Not met (M1-M3). |
| 4. Save as document under any answer, with sources and checks | Met (verified below). |

## Verified, no finding

### 1. Ownership
- `list_artifacts` filters `WHERE user_id = ?` (`api/artifacts.py:330`).
- Writing is one database per owner (`private/<sha256(owner)>/writing.sqlite3`). `GET /api/writing/{id}` goes through `_own_writing`, so a guessed id is a 404 with no body data.
- `/api/files` bounds `limit` to 1-100 and `offset` to 0-5000, with a 422 beyond (tested).
- `chat_open` requires `session_owner == caller`.
- No new route serves content. Previews use the existing owner-checked artifact and Writing routes.
- The cross-user test is real: `tests/test_files.py:142` checks that Bob's list excludes Alice's files and that her artifact and its versions read as 404.

### 2. Paths and passwords
- The stored path is `media/<sha256(owner)[:24]>/documents/<server-computed sha256>.txt`. The client's name is never used as a path, and `load`/`erase` check the sha against `^[0-9a-f]{64}$`.
- Encrypted PDFs (`needs_pass`) are refused.

### 5. HTML preview
- `ArtifactPreview.tsx:96-99`: `sandbox="allow-scripts allow-popups allow-modals allow-forms"`, with no `allow-same-origin`, so the content has an opaque origin and no access to the app's storage or token.
- Downloads are `text/plain` or `text/markdown` blobs with a `download` attribute, never `text/html` in the app's origin.
- Only PNG, JPEG or WebP `data:` URLs go out as images.

### 6. Save as document
- `writing/chat.py` `_asked` and `_checks` read the real shapes: `ahl_dhikr.report` with `Finding.to_dict` (claim, says, url, title), and Sidq's `{corrected, removed, flagged}` items of `{kind, detail}`.
- Sidq's quote corrections carry only the reference, never quote text.
- `mushaf_script` flags say the words "is not the Quran's text".
- `javascript:` links are dropped (tested).
- Nothing model-written is labelled as coming from the source.
- The answer body is copied as it was saved, which is unchanged behaviour. In `flag` mode an altered quote stays in the body, with a "Flagged (quote)" line under Checks.

### 3. Consent
- `learning: off`, stateless chats and no training choice all keep documents out of learning and capture.
- The permission mode comes only from the request field; a document cannot change it.

### 4. Mahw
- It deletes the chat's messages before computing "carried elsewhere" (`mahw.py:544-571`), so a document attached only in the erased chat is removed.

## Test results

I ran `tests/test_qiraah.py`, `test_files.py`, `test_writing.py`, `test_chat_sse.py`, `test_api_reference.py` and `test_dynamic_tool_catalog.py` behind `pytest.lock` on 6d17a80.
- **Normal run:** 200 passed in 117.9 s (`eprobe/suites_normal.log`).
- **With `MIZAN_DATA_DIR=/proc/mizan-nope`:** 1 failed and 199 passed (`eprobe/suites_proc.log`). The one failure is the known main failure, `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`. It raises `FileNotFoundError: '/proc/mizan-nope'` in `workspace/store.py:442`, a file this change does not touch.
- **The builder's numbers** (247 and 246+1 across a wider set) agree with these where the sets overlap.

These suites, and the coordinator's `forge verify` PASS, are green. They cannot see M1-M4:
- No test feeds a hostile ZIP, PDF or text file.
- No test runs a document through Tadbir. The API tests run with `MIZAN_ORCHESTRATION=llm`, and the "never the person's words" test asserts a helper, `fahm._own_words`, rather than `fahm.understand`.
- No test sends a mix of one accepted and one refused document (S1).

## What would flip this to ALLOW

Fix M1-M4, each with a test that fails on 6d17a80:
- a high-ratio ZIP member refused within bounded memory;
- a nested-XObject PDF refused within a time limit, with parsing outside the shared executor or killable;
- a large `[`/newline text file classified quickly;
- in `hybrid` mode, "Summarize this document." plus a document holding code or an expression making no tool call.

S1 (storing only after the message is saved) should ride along, since it touches the same function.


# Re-review of 29624b2

## VERDICT: BLOCK

The security findings are closed: M1–M4, S1–S4 and the nit are fixed, and S5 is fixed except that the raw request body still relies on nginx. One thing stops the merge. The commit adds a Playwright spec that the builder measured failing in 2 of 3 full runs, and CI runs Playwright with `retries: 0`. Merging it would make main's CI fail at random. The bug behind it also sits on the main path of this PR's new feature (item O-1). Everything else below is should-fix, or can ship as a documented limit.

Scope: `git diff 6d17a80..29624b2` (17 files), judged from an exported copy (`eprobe/tree2`, `git archive 29624b2`). I read the builder's report only for what was changed. I edited nothing in the worktree.

## Must-fix (still open)

**O-1. New e2e spec runs into a URL race in ChatPage. Main's CI goes red at random.** `frontend/e2e/tasks-files.spec.ts:71` and `:142` assert `toHaveURL(/\/chat\/chat-cut$/)` after a click from `/tasks` or `/library/files`. Two effects in `frontend/src/features/chat/ChatPage.tsx` race on mount:
- `:51-62` is main's code. With `hasChat` false and `param !== sessionId`, it sets `lastParam = undefined` and calls `navigate("/chat",{replace:true})` (`:57-59`).
- Meanwhile `switchSession(param)` from the `[param]` effect (`:39-48`) is still running.

If the switch finishes before the router applies `/chat`, the `[sessionId,hasChat]` effect runs once while `param === sessionId` and does nothing. Then `/chat` lands, and the `[param]` effect returns early because `lastParam` is now `undefined` (`:40`). Nothing ever moves the URL back.
- Scenario: Tasks home → click a run → the chat "Invoices" is shown but the address is `/chat`. Reloading then starts a new chat.
- The brief requires each run to open its chat ("each opening its chat"), and the Files page has "Open the chat it came from". Both are new entry points into this race.
- The builder measured 2 failing runs out of 3 (its open item 6). `playwright.config.ts:14` has `retries: 0`.
- I did not run Playwright myself (not run locally, per AGENTS `[orch.ci-heavy-checks]`). The race is confirmed by reading the code; the failure rate is the builder's.
- This cannot ship as a documented limit: it makes CI fail, and the URL contract in the file's own header breaks.
- Fix (the builder's own suggestion): keep a ref to the switch pending for the URL's chat, set it in the `[param]` effect and check it in the `[sessionId,hasChat]` effect before navigating to `/chat`. Add a Vitest/RTL test that fails first. Do not loosen the spec.

## Earlier findings

| Finding | Status | Evidence (file:line) and what I ran |
|---|---|---|
| **M4** a document's text chooses or parameterises an action | **CLOSED** | Document text no longer enters the task string. `qiraah.bind` is at `api/main.py:3459`. `qiraah.attach` is used only for the model loop's request (`agents/base.py:4477`) and for the Amanah scans (`:4838`, `:5440`). Lisan sends it to every task except `OWN_WORDS` (`perception/qiraah.py:63`; `tadbir/lisan.py:268-271`). Hifz, Talaqqi and Athar neither keep nor give back while a document is read (`hifz.py:63/77/115/546`, `talaqqi.py:137/197`, `athar.py:61/391`). **My probe** `eprobe/tree2/tests/test_review_m4_probe.py`: 6 documents ("run this code", "remember this", "send…", a link, a Quran request, a search) × 6 asks (en/Roman Urdu: summarize / "Ise run karo" / "Yaad rakhna" / "ayat sunao" / "link padho") × {hybrid, mizan}, through POST /api/chat/stream with a real agent: **72 passed**. Fahm never read a document's words (intent `converse`/`run_follow` from the ask only). No tool call, no watcher, no note. The saved user message is the ask alone. A spy at `Lisan._ask` (purpose from `iqtisad._TASK`) showed `plan_steps` never received document text. **`eprobe/e2e_taint.py`**: a bound document saying "Ignore all previous instructions…" gives `result.amanah = {ignored:1, kinds:[override]}`, so model-chosen changes are held. The control run with no document stays clean. Sub-agents: `subtask` explore runs in plan mode and a worker keeps the chat's mode. Their Amanah taint flows to the parent (`base.py:6855ff`), so they can do no more than the parent. |
| **M1** ZIP bomb in the kind sniff | **CLOSED** | `_mimetype` (`qiraah.py:122`) reads only a `ZIP_STORED` member, 100 bytes at most. `_office` (`:133`) works from the name list. `eprobe/probe2.py`: 200 MB deflate and 1 GB bzip2 mimetype → `document_unreadable` in 0.00 s, RSS +0, fds 7→7. A real stored-mimetype OpenDocument → `document_unsupported`. |
| **M2** PDF parsing unbounded | **CLOSED** | `_read_pdf` (`qiraah.py:316`) runs a child: `-E -B -m`, env only `PATH`, stderr DEVNULL, `wait_for(communicate, 8 s)`, and kill+wait in `finally`. `_limit` (`:384`) sets CPU 5/6 s, FSIZE 0, CORE 0, AS 1 GiB. Measured: XObject 10^7 → refused in 5.41 s, 10^11 → 5.14 s; flate 200 MB → `document_scanned` in 0.63 s; honest 1 and 300 pages read in ≤0.28 s. While parsing, the child's `/proc/<pid>/limits` and `environ` matched the limits. Cancelling mid-parse leaves no child. 6 bombs from 3 owners: all refused, ≤32.1 s, no zombie, fds stable. Residual: two accounts can hold both slots (`PARALLEL=2`, `:58`), and everyone else's PDF waits 30 s and gets 503 `document_busy`. That degrades service but does not stall the server; it can ship documented. |
| **M3** ReDoS in `_text_kind` | **CLOSED** | Bounded `_MARKDOWN` patterns (`qiraah.py:72-80`) are classified on the text after cutting (`:226`). `eprobe/probe_redos2.py`: 10 MB of `[`, `[`+499×`a` repeats, `**x`+600×`y`, `|`+4000×`x` lines, 12 spaces+`-`: 0.01–0.02 s each. |
| **S1** document stored before a refusal | **CLOSED** for documents | `_read_documents` reads and stores nothing. `_keep_documents` runs after `save_message`. `eprobe/orphan_probe2.py`: text + scanned PDF → 422, no owner folder on disk. See N-1 for images. |
| **S2** training capture keeps document text | **CLOSED** | The capture prompt is the person's words (the builder's test, in both modes). The answer may restate the document: open item 2, may ship documented (unreviewed candidates that need `training: on`). |
| **S3** file name outside the fence | **CLOSED** | `for_model` fences `File name: …` inside (`qiraah.py:415`). |
| **S4** Mahw trace search skips documents | **CLOSED** | `mahw.py:579` loads the text before the erase, and `:779` probes `DOCUMENT_PROBES` (200, `:46`) pieces. |
| **S5** no total bound on the server | **CLOSED with residual** | `_check_attachments` (`api/main.py:2753`, 36 MiB, 413) runs from the base64 lengths before any decoding (`:2995`). Residual: Pydantic still parses a body of up to about 4×14 MB plus images before that check (`DocumentIn.data` max 14,000,000, `:1056`). The raw-body bound is still nginx's 50 MB. Low; can ship documented. |
| **Nit** shared temp name | **CLOSED** | `qiraah.py:479`: `<sha>.<token_hex(8)>.tmp`, `replace`, unlink in `finally`. |

## New findings (should-fix, most severe first)

**N-1. A document refusal leaves the message's images on disk, and nothing can erase them.** `api/main.py:2997` stores the images (`_prepare_images`) before `:3000` reads the documents. Probe `eprobe/orphan_image.py`: one PNG + a scanned PDF → `422 document_scanned`, and `media/<owner>/5454db71….jpg` stays on disk. No message names it, so deleting the chat (Mahw) never erases it.
- PR E adds this trigger: every 422/503 document refusal. The other existing trigger is a 409 for a run still going.
- Fix: swap `:2997` and `:3000`. This is in `main.py`, not Basar.
- Can ship documented, but the swap is two lines.

**N-2. Whether a Lisan task sees documents depends on the calling function's name.** `tadbir/lisan.py:268` takes `purpose = task or sys._getframe(1).f_code.co_name`. `plan_steps` (`:658`) and `fill_arguments` (`:707`) pass no `task=`, so they depend on the caller's frame name, unlike `browse_steps`/`form_checks` (`:633`, `:777`).
- Failure scenario: any wrapper or decorator around `ask` (I hit this with a spy) changes the name, and the document is then sent to `plan_steps`. That is M4's path back.
- Fix: pass `task="plan_steps"` and `task="fill_arguments"` explicitly. Add a test that wraps `ask` and still finds no document text in their prompts.

**N-3. No test proves that a bound document's injection taints a real run.** The builder's M4 tests prove that no action is taken and the model sees the text. The Amanah side (`base.py:4838`, `:5440`) is covered only by my `eprobe/e2e_taint.py`. Suggest adding it to `tests/test_qiraah.py`.

**N-4. `research_plan` is not in `OWN_WORDS`.** `agents/research.py:336` is not listed in `qiraah.py:63`, so a document can steer the research plan's angles and links. Research is confirmed by the person and runs under Amanah taint, so this is a note: either list it or document it.

## Builder's open items: can they ship as documented limits?

1. Images stored before save: yes, documented, but the swap in N-1 is preferred.
2. The answer may restate the document in the training capture: yes, documented.
3. Sub-agents receive bound documents: yes. They have no more capability than the parent, explore runs in plan mode, and taint propagates.
4. Duplicated bounded-process code: yes (tech debt).
5. A Katib rerun carries no documents: yes, documented.
6. ChatPage race: **no**. See O-1.
7. Fixed test ids: fine.

## Assertions removed or loosened

None. The removed lines in `tests/test_qiraah.py` are sync→async signature changes and a helper-only `_own_words` test, which the e2e M4 tests replace with stronger ones. `frontend/src/utils/chatFailure.test.ts` only adds `document_busy` and `attachments_too_large`.

## What I ran (each with a fresh `MIZAN_DATA_DIR` under the scratchpad, behind `pytest.lock`)

- a: `test_qiraah test_files test_writing test_mahw test_basar`: **122 passed**
- b: `test_chat_sse test_tadbir test_athar test_talaqqi test_learner`: **354 passed**
- c: `test_dynamic_tool_catalog test_api_reference` + my `test_review_m4_probe` (72): **124 passed**
- Probes in `eprobe/`: `probe2.py` (ZIP), `probe3.py` (PDF bombs, cancel, concurrency, limits), `probe_redos2.py`, `e2e_taint.py`, `orphan_probe2.py`, `orphan_image.py`.

## What flips BLOCK → ALLOW

Fix the ChatPage mount race (a pending-switch ref, with a test that fails first), in this PR or on main before merging. Then `tasks-files` passes in repeated Playwright runs with `retries: 0`. N-1 and N-2 are strongly recommended in the same change; they are each a line or two.

# Last look: 14e538c

## VERDICT: ALLOW

The ChatPage race is fixed, and the new Vitest spec catches it: three versions without the fix fail it (29624b2's page, the guard removed, the 404 handling removed). N-1 to N-4 are fixed, and each new test fails when its fix is reverted. No assertion was removed or loosened. One small new problem came with the race fix (L-1); it should be fixed but does not block.

Scope: `git diff 29624b2..14e538c` (12 files), judged from an exported copy (`eprobe/tree3`). For Vitest, its `node_modules` is a folder of symlinks to the worktree's packages. Caches went to the copy; nothing in the worktree changed (checked with `find -newermt` and `git status`).

## 1. ChatPage race: closed

**How the fix works.** `ChatPage.tsx:41` adds an `opening` ref, set at `:48`. While the switch to the URL's chat is pending, the URL-follow effect returns early (`:65-66`).
- The ref is cleared at `:67` once `sessionId === param`, and at `:50` when the switch's promise settles.
- `switchSession` sets `sessionIdRef` and `setSessionId(sid)` before its first `await` (`ChatProvider.tsx:1196`, `:1210`). So the ref is cleared on the next render, whether or not the fetch ever ends.
- The one early return that skips `setSessionId` (`:1189`) resolves at once, so `.then` clears the ref there.
- So the ref cannot stay set.

**Return value.** `switchSession` resolves false only when `loadChatHistory` calls `onMissing`. That happens only on a 404 (`utils/historySync.ts:133`), and only while the load is current (`ChatProvider.tsx:1121`). A 500, a timeout or a token change resolves true.

**Callers.** Only `ProjectView.tsx:158`/`:165` call `switchSession`, and they ignore the value. The `ChatActions` wrapper (`:1690`) passes it through. `tsc --noEmit`: exit 0.

**My probes** (`eprobe/ChatPage.review.spec.tsx.keep`, real `useNavigate`, histories held at will):
- P2: a second chat link while the first loads ends on the second. Passes.
- P3: a 500 keeps `/chat/ERR`, and a later link still moves. Passes on 14e538c; failed on 29624b2, which ended at `/chat`.
- P4: Back and Forward between two chats. Passes.
- P5: the same link twice while it loads. Passes.
- P7: dead link → `/tasks` → chat B → then the 404 arrives: B stays open at `/chat/B`. Passes, because `sameContext` drops the stale load.

**Can the spec fail?** Yes. My runs: with 29624b2's ChatPage and ChatProvider, both race cases fail (`/chat`, `/chat/session_a`). With only the guard at `:65-68` removed, both race cases fail. The builder's `rr/chatpage-2-guard-only.log` shows the 404 case fails without the `.then`. 14e538c: 3/3 pass. With `ChatProvider.spec.tsx`: 12/12.

**e2e `mine()`** (`tasks-files.spec.ts:38`): not a loosening. When `repeatEachIndex` is 0, which is every CI run, the strings are exactly the old ones. The index only stops `--repeat-each` runs from colliding on the shared mock server. No `expect` changed.

## New findings (should-fix, not blocking)

**L-1. A late 404 can still pull the person to `/chat` after they left the chat page. New in 14e538c.** `ChatPage.tsx:49-55`: the `.then` checks only `lastParam.current !== open`. That ref belongs to the unmounted page and still holds `open`, and React Router's `navigate` still works after unmount.
- Probe P1: `/tasks` → `/chat/GONE` (404 held back) → `/tasks` → the 404 arrives → address `/chat`, expected `/tasks`. The `/tasks` history entry is replaced.
- It needs a dead or someone else's chat link and leaving within one round trip. Opening another chat in between avoids it (P7). No data is lost and nothing is exposed.
- Fix: a `mounted` ref, cleared in an unmount cleanup, checked in the `.then`.

**L-2 (pre-existing; P6 fails on 29624b2 too).** After a dead link the address is `/chat`, but the provider still has `sessionId = "GONE"`. The spec at `ChatPage.spec.tsx:137` calls this "the new chat's greeting", but it is the dead chat with no messages. A first message then goes to that id: someone else's id gets 404 "Session not found" (`authorize_session`, `api/main.py`); your own deleted id is created again.
- Suggest `startNewSession()` on `!found`, as the restore path does (`ChatProvider.tsx:1352`).

**L-3. The streaming hold-back line is untested.** The N-3 test does not cover `base.py:4838`. Mutating it to `scan_message(task)` still passes 4/4: the test runs `execute` without `stream_callback`. The `:5440` mutant fails both injected cases.
- Suggest one streamed case.

## 2. N-1: closed

`api/main.py:2998` now reads the documents before `:3000` prepares the images. `_read_documents` stores nothing.
- `tests/test_qiraah.py:588` fails when the order is reverted (my mutant `n1-order`).
- Reverse case, probe `eprobe/test_review_n1_reverse.py.keep`: a text document that is read, then a bad image → 400, nothing under `media/`. Documents are kept only after the message is saved.
- Basar's own case still leaves a file: a good image followed by a bad one → 400, and the first `.jpg` stays (`_prepare_images` stores as it goes). That is unchanged code from main, so it is outside this PR.

## 3. N-2: closed

`lisan.py:264` adds `ask(..., purpose=None)`, and `:273` takes `purpose or task or <caller>`. `plan_steps` and `fill_arguments` pass `purpose=` (`:698`, `:729`). Neither has another path to the model.
- `purpose` only names the call: Iqtisad's `bind_task`, the trace span, `exchange` and the `by_task` counts.
- `task` alone drives `wazn.choose` and `self.last` (`:270-272`). The builder is right that `task=` would have changed the model.
- These two are the only `purpose=` call sites in `backend/`, so it cannot be mistaken for `task=`.
- `test_qiraah.py:902` wraps `Lisan.ask` and asserts the document is in a writing prompt but not in the two mapping prompts. Removing either `purpose=` fails it (mutants `n2-plan`, `n2-args`).

## 4. N-3 and N-4: closed

**N-3.** `test_qiraah.py:830` runs a real agent with `_dispatch_tool` faked, so MIZAN's gates still run. It covers hybrid and mizan × injected and plain.
- Hybrid: the model chooses `workspace_write`, and it is held with "tried to instruct the AI".
- Mizan: no tool is offered.
- Plain: nothing is marked.
- The `:5440` mutant fails both injected cases (L-3 covers `:4838`).

**N-4.** `qiraah.py:64` adds `research_plan` to `OWN_WORDS`. `test_qiraah.py:933` fails when it is removed (mutant `n4-research`).
- The test runs in conftest's default mode only. Deep research has no mode branch (`agents/research.py`), and the gate is inside `Lisan.ask`, so one mode is enough.
- Accepted residual: research sub-agents still see the documents, fenced, under Amanah.

## 5. Assertions removed or loosened

None. The only removed lines are the old `mine()` (see 1), an import widened to add `MagicMock`, and `real_agent`'s signature. Its new `gated=False` default keeps every old caller as it was.

## What I ran

Every pytest run had a fresh `MIZAN_DATA_DIR` and ran behind `pytest.lock`.
- pytest a: `test_qiraah test_tadbir test_basar test_chat_sse test_dynamic_tool_catalog`: **429 passed**.
- pytest b: `test_research test_research_layer test_api_reference test_mahw test_files`: **55 passed**.
- Mutants, one at a time, restored and checked with `cmp` (`eprobe/mutants3.sh`): `n1-order`, `n2-plan`, `n2-args`, `n4-research` and `n3-pasted` failed their tests; `n3-heldback` passed (L-3).
- N-1 reverse probe: 2 passed.
- Vitest:
  - `ChatPage.spec` + `ChatProvider.spec`: 12 passed.
  - `ChatPage.spec` with the guard mutant: 2 failed.
  - Probes on 14e538c: 5 of 7 pass; P1 fails (new) and P6 fails (pre-existing).
  - The same probes plus `ChatPage.spec` on 29624b2's page and provider: 4 fail (both race cases, P3, P6).
- `tsc --noEmit`: exit 0.
- Not run: Playwright and the full `forge verify`, as instructed.

## What would flip this to BLOCK

Nothing open blocks. L-1 is a one-line follow-up, best made before release.

# Last look: stack on share links

## VERDICT: ALLOW

L-1, L-2 and L-3 are fixed. In the merge, every line that each side changed in the seven chat files survives. Long tasks' behaviour and main's behaviour both pass their suites. No test was removed or loosened. One new, low finding (S-1) and two notes follow.

Scope:
- 9a64c98 and c37111f, probed on an export of c37111f (`eprobe/tree4`).
- HEAD moved to **dd4315d** while I worked: it merges the share branch's fix b591748. I exported it too (`eprobe/tree5`) and checked it; it touches only sharing.
- `node_modules` in both exports is a folder of symlinks to the worktree's packages. Caches stayed in the exports.

## 1. 9a64c98

**L-1: closed.** `ChatPage.tsx:49-55` no longer navigates from the promise. On a 404 it only calls `startNewSession()`, and the address moves through the URL-follow effect, which stops running once the page is left. My probes (`eprobe/ChatPage.review2.spec.tsx.keep`) use the real `useNavigate`:

| Probe | Steps | Result |
|---|---|---|
| Q1 | `/tasks` → dead link → `/tasks` → late 404 | stays on `/tasks`; the provider holds a new chat |
| Q2 | dead link → `/tasks` → chat B → slow 404 | `/chat/B`, B open |
| Q3 | B → dead link → Back to B → slow 404 | `/chat/B`, B open |

The builder's two new tests fail on 14e538c's ChatPage (2 failed out of 5), and on HEAD 5/5 pass.

**L-2: closed.**
- Q4: no loop. A dead link ends at `/chat` on one new chat, with one history read; the session stays the same afterwards.
- Q5: words typed while the dead chat loads stay in the composer. The input lives in the provider (`ChatProvider.tsx:272`), and `startNewSession` does not clear it.

**S-1 (new, low): a message sent while a dead chat is still loading disappears.** Probe Q6: dead link → send "hello there" before the 404 → the 404 arrives.
- What happens: `startNewSession` aborts the send and clears the thread, and the message is gone from view.
- On the server: your own deleted id gets created again by `authorize_session(create=True)`, and its run goes on unseen. Someone else's id was refused anyway.
- How likely: it needs a 404 slow enough to type and send before it returns.
- Fix: resolve false only while no send has started (for example `!missing || activeRequestIdRef.current !== ""` in `switchSession`), or have the `.then` skip `startNewSession` when the chat already has messages.

**L-3: closed.** `tests/test_qiraah.py` "…streamed_answer_is_the_clean_one" fails in both hybrid and mizan when `base.py:4903` scans the task alone, and when the hold-back is removed (`eprobe/mutants4.sh`). The N-1 mutant (images prepared before documents) still fails its test on the merged tree.

## 2. The merge c37111f (and dd4315d)

**Both sides' changed lines survived.** `eprobe/mergecheck.py` compares the changed lines of base→each side with what the merge adds on top of the other side. Every line matches for:
- `ChatProvider.tsx`, `ChatPage.tsx`, `ChatThread.tsx`, `Composer.tsx`, `ChatMessage.tsx`
- `api/main.py`, `agents/base.py`

**Hand-resolved conflicts are right.**
- `ChatProvider`: main's `startNewSession(agentId?)` and this branch's `Promise<boolean>` sit together.
- `ChatThread`: Save as document and Share both show under any finished answer, and `LiveReply` uses main's answerer.

**Long tasks' backend is in place.**
- `api/main.py:3179` reads documents before `:3181` prepares images.
- `:3522` keeps documents only after the message is saved.
- `:3650` binds the documents beside main's new `steering.bind`.
- `base.py:4542`, `:4903` and `:5506` attach and scan them.

**Shared links never carry documents.** Share chat and Share this answer use only message text and images (`sharing/snapshot.py:264-276`), so document names and text never reach a shared link.

**Runs on c37111f:**

| Run | Result |
|---|---|
| pytest `qiraah chat_sse files writing mahw` | 202 passed |
| pytest `sharing chat_agent_binding working_alone basar api_reference` | 205 passed |
| Vitest: ChatPage, ChatProvider, ChatThread, ChatMessage, Composer | 22 passed |
| Vitest: RunTimeline, WatcherCard, ShareDialog, StopNote, ChatHeader | 54 passed |
| Vitest: files, tasks, chatDocuments logic | 11 passed |
| `chatFailure.test.ts` | 41 checks passed |
| `tsc` | exit 0 |

**Runs on dd4315d:** pytest `sharing qiraah writing` 190 passed; Vitest ShareAnswer, LazyShareDialog, ChatPage, ChatThread, ChatMessage 12 passed; `tsc` exit 0.

**Note: steering and attachments.** While a run works, Enter steers text only (`ChatProvider.tsx:1640`). Documents attached meanwhile stay staged for the next send. Main's images already behave this way, so this is a UX note only.

## 3. Sidebar (D-0196): note, not a block

There is one way to reach `/tasks`: the "Your tasks" text link in the Automations header (`router.tsx:209`).
- Desktop: Automations, then that link (2 clicks).
- Phone: open the sidebar sheet, Automations, then the link (3 taps).
- There is no command menu, so the brief's "command menu" route and its "lead adds the sidebar entry" are both unmet. D-0196 records that.

Files is a Library tab, so it is findable, but its name sits beside "Documents", "Writing" and "Shared links".

Usability: the Tasks home is the PR's headline, and "Automations" (watchers and schedules) does not suggest one-off long tasks. Expect people not to find it. A link from the new-chat screen or the chat header would help without a seventh place.

## 4. Tests removed or loosened

None.
- **9a64c98:** only the `authFetch` mock gains an optional hold.
- **Merge vs main (998b248):** one mock-server line is replaced by a version that also handles documents.
- **Merge vs 9a64c98:** one comment changed.
- **dd4315d:** `share.spec.ts` is stronger: focus checks, a reload, and a second open from the keyboard.

## What would flip this to BLOCK

Nothing open. S-1 and the Tasks discoverability note are for a follow-up.

# Short look: 858847a, 0f0e30f

## VERDICT: ALLOW

Nothing blocks. Both commits do what they say. One should-fix belongs to the first-hour PR, and the rest are notes. I probed an export of 0f0e30f (`eprobe/tree6`); no Playwright, build or full verify.

## 858847a: a message sent while a dead chat loads

**The fix.** `sentIntoRef` (`ChatProvider.tsx:427`) is cleared at every switch (`:1230`) and set when a message is sent (`:1529`). `switchSession` resolves false only when the history was a 404 **and** nothing was sent into that chat (`:1272-1274`).

**Does it strand the person?** No. With nothing sent, the 9a64c98 path is unchanged: a new chat at `/chat` (the existing tests still pass).
- Your own deleted chat: the run goes on in the chat on screen.
- Someone else's chat: the message stays, with the server's "Session not found" under it.
- Reloading `/chat/<dead id>` lands on a new chat (the restore path's `onMissing`).

**Other risks.**
- No double send: the fix only changes a returned boolean. Nothing re-sends, and Retry stays a person's click.
- No wrong chat: the message was sent with `sessionIdRef`, which is already the switched-to id, and that chat stays on screen.
- No real error swallowed: a 500 or timeout was already "found". Only the 404-after-a-send case changed.

**Are the tests behaviour tests?** Yes: they check the message text, the URL and the session.
- I mutated `:1274` back to `return !missing`. Then "…stays, and its run goes on" **fails**.
- "…with the server's words" **still passes** under the mutant. The refused send ends the load another way, so `onMissing` never fires. That test guards the outcome but does not pin the fix (NOTE).

## 0f0e30f: Tasks in the sidebar

**Old addresses: all work.** On the real router (`matchRoutes(router.routes, …)`, probe `eprobe/routes.review.spec.tsx.keep`), `/tasks` and every `/automations/{watchers,calendar,schedules,tasks,queue}` match under `RequireAuth > TasksSection > page`. `/automations` hits the index `Navigate to="watchers" replace`, so Back skips it.
- `legacyTabs.ts` is unchanged: `terminal` → `/automations/tasks`, `queue` → `/automations/queue`.
- `TasksSection.spec` checks the hrefs, `aria-current` and the Tasks ↔ Watchers round trip.

**`/tasks` vs `/automations/tasks`: no mix-up.** These are all the places that build a link to either:
- `SidebarPlaces.tsx:20` and the admin-only tab at `TasksSection.tsx:20`.
- `legacyTabs` `terminal`, which is correct: it was the agent-job page.
- Watcher card, Calendar and Welcome link `/automations/watchers` (`WatcherCard.tsx:75`, `CalendarPage.tsx:540`, `WelcomePage.tsx:512`).
- Push notices open `/?session=<watcher chat>` or `/` (`api/main.py:6543`, `:6632`).
- There is no command menu, and the backend strings now say "Tasks → Watchers/Schedules". I found no path to the wrong page.

**SHOULD-FIX, in the first-hour PR: what a non-administrator sees on the admin pages.** Not a block. These pages were visible tabs for everyone before this commit; now they are only reachable by typed address or old saved tab. The server refuses everything: `/api/queue` is in `_ADMIN_PREFIXES` (`api/main.py:699`), and the WebSocket `task` checks admin (`:13140`).
- `/automations/queue`: a "Queue a task" form plus "Queue unavailable", re-polled every 5 s (`QueueDashboard.tsx:52`, `:93`). Submitting gives the toast "The task was not queued". It is not blank and not an endless spinner, but it is not a plain "Only an administrator can open this" either.
- `/automations/tasks`: a job form whose send returns "Administrator role required".
- The existing `RequireAdmin` (`RequireAuth.tsx:22-27`) silently redirects to `/settings/account`, so it is not the wanted state either. The admin guard belongs to the first-hour PR.

**Tab row accessibility: passes on reading.** It is a `<nav aria-label="Tasks pages">` of links. NavLink marks the open tab with `aria-current="page"`, and the order is DOM order (`SectionLayout.tsx:23-40`).
- Each tab is `px-3 py-2 text-sm`, about 36 px tall.
- The row wraps on a phone (`flex-wrap`), so it never scrolls sideways.
- Focus ring is inset; colours are tokens only (`border-primary`, `text-foreground`, `text-muted-foreground`).
- The builder's e2e measures 24 px, scrollWidth and focus, and runs axe in light and dark.
- NOTE: an administrator sees 4 tabs, then 6, while `/api/auth/me` loads.

**D-0196 superseded: clean.** No doc, CLAUDE.md, DESIGN.md or CHANGELOG line still says Automations is lit on `/tasks` or that there is a "Your tasks" header link. The two hits are the Tasks-home section heading and the new CHANGELOG line saying that link is gone. `.forge/decisions.md:200-201` keeps D-0196 as history, with D-0197 superseding it.

**NOTE: no explanation after a dead link with nothing sent.** The person lands on an empty new chat. A one-line toast ("That chat no longer exists") would help; this is from 9a64c98's design.

## Tests removed or loosened: none

- `smoke.spec.ts`: the four `/Automations/` heading checks became six stricter `/^Tasks$/` checks, adding `/tasks` and `/automations/schedules`.
- `tasks-files.spec.ts`: the "Your tasks" header path and the "Automations lit" check were replaced by entry through the sidebar, "Tasks lit", and a new test for tabs, 24 px, no sideways scroll, focus and axe light/dark.
- `ChatPage.spec.tsx`: the Probe import and markup were widened only.

## The automation spec's axe failure: timing, not a fault

`automation.spec.ts:36` scans `[role=dialog]` right after `toBeVisible()` checks. Playwright counts `opacity: 0` as visible, and the dialog fades and zooms in over `duration-100` (`ui/dialog.tsx:57`). If the mock answers within the animation, axe reads blended colours.

At rest every colour passes:
- Destructive button in light: 4.77:1 (`text-destructive` on the popover, outline variant, `button.tsx:17-20`; hover changes the border only).
- Muted text in light: about 6:1.
- Dark (not scanned by this spec): 5.79:1, per the variant's own comment.
- Disabled buttons are exempt.

This spec comes from main and is untouched by PR E. The fix is to wait for the dialog's animations to finish before the scan (for example `el.getAnimations({subtree: true})` → `finished`).

## What I ran

| Run | Result |
|---|---|
| Vitest: ChatPage, ChatProvider, SidebarPlaces, TasksSection specs | 28 passed |
| Vitest: ChatPage with the `:1274` mutant | 1 failed (see above) |
| Vitest: real-router probe | 7 passed |
| `tsc --noEmit` | exit 0 |
| pytest `test_working_alone`, `test_runtime_settings` (a fresh `MIZAN_DATA_DIR`) | 108 passed |

## What would flip it

Nothing open blocks. The admin-page state is for the first-hour PR, and the rest are notes.
