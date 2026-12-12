# PR E (run 1): long tasks with a result

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-pre-report.md`

## Why
The owner wants MIZAN to work like the agents people already use (ChatGPT, Claude, Kimi, Manus-style
agents): give a task, leave, come back to a result. Today a run keeps going after the tab closes,
but there is no place that lists your runs, the files your agents made show only inside their chat,
and only images and audio can be attached to a message.

## Where you work
- Worktree `/home/user/wt/mizan-longtasks`, local branch `ccr-7b6d230e-z77qst-longtasks` (the lead
  makes it from `origin/main` just before you start). Run `npm ci` in its `frontend/` first (its own
  install; never link or commit `node_modules`). Commit locally; do not push; no pull request.
- Other builders work at the same time in other worktrees. Never touch any other worktree.
- Other PRs own these, so do not edit them: `RunTimeline.tsx`, `ChatControls.tsx`,
  `PermissionModeSwitch.tsx`, `SourcesAndChecks.tsx`, `agentActivity.ts`, `StatusBar.tsx`,
  `AppSidebar.tsx`, `ProjectView.tsx`, `ChatRunStatus.tsx` (PR B); `ChatHeader.tsx`, `EmptyState.tsx`,
  `AgentsPage.tsx`, `AgentModal.tsx`, `agentSettings.ts`, `features/agents/*`, `ui/dialog.tsx` (PR D);
  `LoginPage.tsx`, `SecurityPage.tsx`, `AppShell.tsx`, `WelcomePage.tsx` (PR C). In `Composer.tsx`
  (PR B's) edit only the attach control; in `app/router.tsx` only add your routes; the sidebar's
  items are PR B's, so reach your pages from where the brief says.
- Read first:
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". It binds you, except: do not run `forge verify` (the
     lead runs it on your branch).
  2. `backend/api/artifacts.py` (the list route at ~431), `GET /api/standup` and
     `GET /api/chat/sessions/list` in `backend/api/main.py`, `frontend/src/pages/code/CodeHome.tsx`
     (how `/code` groups sessions as needs you / working / recent: reuse it), `backend/perception/basar.py`
     (how images are bound to a turn), `backend/documents/process.py` (PDF text through PyMuPDF,
     already a dependency), the Writing `from-chat` route and `docs/writing.md`, `docs/basar.md`,
     `DESIGN.md`.

## Build (tests first: pytest, Vitest, Playwright with axe on desktop and phone)
1. **Tasks home** at `/tasks`, reached from the Automations page header and the command menu (the
   sidebar is PR B's and the new-chat screen PR D's; the lead adds the sidebar entry when merging).
   A box to give a task (it starts a chat with it, as `/code` home starts a session), then your
   runs grouped "Needs you", "Working", "Done" from Standup and the sessions list, each opening its
   chat. Empty state with a next step.
2. **Files** at `/library/files`: everything your agents made (artifacts, with their versions) and
   documents you saved, newest first, paginated; each with a preview (text, Markdown, image, HTML
   in a sandboxed frame), a download, and "Open the chat it came from". Owner-only on the server
   (pytest: another person's artifact is 404, never listed).
3. **Attach documents in the chat.** PDF (text layer through PyMuPDF), plain text, Markdown and CSV,
   ≤ 10 MB each, ≤ 4 a message, kind decided from the bytes, not the name. The text reaches the model
   as untrusted data (`amanah.guard`, as pasted text is: it never maps to an action), bounded in
   size with a note when cut; the message keeps only an id and the file's name; Mahw erases the
   kept file with the chat (`docs/mahw.md`), as Basar's images are erased. A scanned PDF with no
   text layer says so in plain words (no OCR in this run). Word, Excel and PowerPoint files: only
   if a library the project already has reads them; otherwise refuse with a plain sentence and
   list them for run 2.
4. **Save an answer as a document.** "Save as document" on any answer of your own chat (today only
   under Deep research answers), through the existing Writing `from-chat` route; the answer's
   sources and checks come with it.

Not in this run (PR E run 2, after a live library check): a site with a share link, slides and
spreadsheets as results.

Mock server (`frontend/e2e/mock-server.mjs`): add what your specs need. Keep other builders' routes.

## Checks (paste the tails into the report)
Backend: `ruff check backend/ tests/ scripts/`, `ruff format --check backend/ nlp/ tests/`,
`PYTHONPATH=backend:. mypy backend/` from the repo root, pytest on every suite you touched plus
`tests/test_chat_sse.py tests/test_dynamic_tool_catalog.py tests/test_api_reference.py` and the Mahw
tests, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope` (known failure on main, not yours:
`test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`).
Regenerate the API reference: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
Frontend, from `frontend/`: `npm run typecheck`, `npm run lint` (the colour ratchet may only go down),
`npm test`, `npm run test:utils`, `npm run build`, `npm run size`, Playwright for your specs plus
`smoke` on desktop and phone: copy
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <specs> --trace off`, then
delete the copy. `forge precommit` before each commit. Long commands in the background; no sleep or
poll loops.

## Docs, in the same change
A new `docs/tasks-and-files.md`, `docs/basar.md` or a new section for documents in chat,
`docs/mahw.md`, CHANGELOG `[Unreleased]`, CLAUDE.md (the routes line and a Key Files entry).

## Report
What was built (file:line), the test map (each new test and that it failed first), check tails and
what you did NOT run, decisions and assumptions, where the code disagreed with this brief, and the
list for run 2. If you run short of room, commit what is green and say exactly what is left.
