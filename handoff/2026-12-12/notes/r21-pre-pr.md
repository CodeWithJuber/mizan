## What and why

A person can now give MIZAN a long task, leave, and come back to the result. Before this, a run kept going after the tab closed, but there was no list of your runs, files a run made showed only inside their chat, and a chat could not read a PDF.

- **Tasks in the sidebar (`/tasks`).** Tasks is a place in the sidebar, between Library and Settings. It has a task box and one list of your runs in three groups: Needs you, Working and Done. Each row opens its chat. Done rows say how the run ended: Finished, Failed, Stopped or Interrupted. Beside the page are tabs for Tasks, Watchers, Calendar and Schedules. Administrators also see Background jobs and Queue. Old addresses under `/automations` still work.
- **Files (`/library/files`).** Everything your agents made, and the documents you saved in Writing, newest first. Each file has a preview, a version picker, a Download button, and "Open the chat it came from". You see only your own files.
- **Documents in a chat.** Attach up to 4 PDF, text, Markdown or CSV files, up to 10 MB each. MIZAN decides the kind from the file's contents, not its name. A PDF is read through its text layer. A Word, Excel or PowerPoint file, or a scanned PDF with no text, is refused in plain words before anything runs. Document text is treated as outside text: it cannot start an action. Deleting the chat erases its documents, unless another of your chats holds the same file.
- **Save as document** now appears under any finished answer in your own chat, and the saved document keeps the "Sources asked" and "Checks" sections.
- **Chats open where they should.** Opening a chat from another page keeps its address. A message sent while a chat is still loading stays in the chat it was sent to, with the server's answer under it, and is not lost.

The branch was built on the share-links work, which has since merged (#85). It now includes main at `3376c17` (#86 link fix, #87 connectors). Sharing is not described here.

### Known limits

- Reading Word, Excel and PowerPoint files, and OCR for scanned PDFs, are not done. Both are refused today. Slides, spreadsheets, Word and PDF output, and site hosting are planned for a later PR. Sharing a file from Library → Files is not started.
- The server accepts up to 36 MB of files in one message, but nginx refuses request bodies over 50 MB before that count runs. A message near that size can fail at nginx first.
- A good image followed by a refused document or image in the same message can leave the good image on disk until its chat is erased. Images have always worked this way.
- The learning capture keeps the person's words, not the document, but the answer may restate the document. Deep research sub-agents still receive the attached documents, fenced. Rerunning a recorded run replays the person's words and does not carry the documents.
- Two people can hold both PDF reader slots at once. Other people's PDFs then wait up to 30 seconds and get a "busy" refusal. The server itself is not stalled.
- The PDF child-process code is copied from the calendar reader. One shared helper would replace both (tech debt).
- There is no Tasks entry in the command menu. The sidebar and the tabs are the ways in.
- The frontend does not hide the administrators' Background jobs and Queue pages from other people by address. They see an error there. The server refuses their work. The fix is planned for the first-hour PR.
- Administrators see four tabs, then six, while their account loads.
- After a link to a chat that no longer exists, with nothing sent, the person lands on an empty new chat with no message saying why.
- One automation spec (an accessibility colour check in a dialog, on main) failed once in five runs while the dialog was still animating. This change does not touch that dialog.

## How it was checked

**Independent review, 5 passes**

1. `6d17a80`: BLOCK. Four must-fix problems in the document path: a 3 KB ZIP could use gigabytes of memory, a 3 KB PDF could tie up a shared server thread for days, a 1 MB text file could tie one up for hours, and a request to summarise a document could run the document's own code. Fixed in `29624b2`, which bounds the ZIP and PDF readers, makes the text patterns linear, and keeps document text out of the task. The same commit also fixed the should-fix items.
2. `29624b2`: BLOCK. A new Playwright spec failed in 2 of 3 runs because a URL race in the chat page sent people to `/chat`. The review also found a stored image that could survive a refused message, and a plan task that depended on the name of its calling function. Fixed in `14e538c`: the chat page waits for a pending switch, the switch reports whether the chat exists, and the other gaps were closed.
3. `14e538c`: ALLOW with three should-fix items. A late "not found" reply could still move a person to `/chat` after they had left the page (L-1). A dead chat id stayed in the chat state (L-2). The streamed hold-back line had no test (L-3). Fixed in `9a64c98`, with tests that fail without the fix.
4. Stack on share links (`9a64c98`, merge `c37111f`, then `dd4315d`): ALLOW with one low finding. A message sent while a missing chat was still loading disappeared once the chat was reported missing (S-1). Fixed in `858847a`.
5. `858847a` and `0f0e30f`: ALLOW. Nothing blocks. One should-fix: people who are not administrators can open the Background jobs and Queue pages by address and see an error there. Not fixed here (see Known limits).

**Tests.** Each fix came with a test that was seen failing first. The ZIP test grew memory by 397 MB on the old code and passes now. Of the 16 document cases run through the chat in both orchestration modes, 12 ran code from the document or built a project before the fix. Both chat-page race cases failed on `29624b2`. The message-sent test failed on `dd4315d` (1 failed, 6 passed) and passes now (17 of 17). Before the sidebar change, 10 of the 11 new sidebar specs failed.

**Browser-test fixes after the reviews.** A full Playwright run on `47f2ece` had 5 failures, all in the tests:
- **Shared mock state:** the standup spec's "Continue the run" re-sent into a chat another spec cut short. It now has its own chat (`be6e38a`).
- **Loose button match:** `coding.spec.ts:68` matched the new "Save as document" button. It now matches exactly (`f290b15`).
- **Accessibility check timing:** an axe colour check ran while the dialog was still animating (`9df4605`).

The app was not changed by these three commits.

**Checks on the final tree (`969a449`, main `3376c17` merged in):**
- mypy (as CI runs it): no issues in 385 source files.
- Playwright, every spec, desktop and phone: 183 passed, 17 skipped, 0 failed.
- `forge verify --base` main: **PASS**. It ran the full `pytest -q`, the frontend `npm test` and the `vscode-extension` tests, all passing, over 66 changed files.
- Secret scan over the branch: 0 hits.
- ruff and the format check are clean. Frontend `typecheck` passes, and `lint` passes within the warning cap (colour classes 1487 of 1487 allowed).
- After the two main merges: `test_mahw`, `test_connector_switches`, `test_api_reference` and the documents suites passed (54).
- `forge precommit` passed on the feature and review-fix commits. It was **not** run on the three browser-test fix commits above, which were committed without it.

## Checklist

- [x] The tests, lint and typecheck pass locally. `make check` was not run as one command; its parts ran separately, as listed above (full pytest and frontend tests through `forge verify`, mypy, Playwright).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added: PyMuPDF was already a dependency.
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request). (for the owner to confirm)
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
