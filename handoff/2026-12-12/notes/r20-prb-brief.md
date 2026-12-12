# PR B: an agentic run people can follow and steer (frontend first)

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r20-prb-report.md`

## Why
The owner's words: "Claude Code, Kimi aur ChatGPT jaisa agentic kaam nahi karta, UX bahut kharab aur
confusing hai." A Playwright audit of the chat (desktop 1280×800, phone 390×844) found why: the
work is folded away while it happens, every ending reads "✓ Worked", nobody is told how much MIZAN
may do on its own, the approval card is incomplete, and internal names leak onto the main path.

## Where you work
- Worktree `/home/user/wt/mizan-agentux`, local branch `ccr-7b6d230e-z77qst-agentux`, at main's
  `cc0f68b` (PR A, #67, merged: progress notes in the run timeline and the connection-lost banner). Run `npm ci` in its `frontend/` first (its own
  install; never link or commit `node_modules`). Commit locally; do not push; no pull request.
- Other builders work at the same time in other worktrees. Never touch any other worktree.
- Files PR D (personal agents) owns, which you must not edit: `frontend/src/features/chat/ChatHeader.tsx`,
  `frontend/src/features/chat/EmptyState.tsx`, `frontend/src/pages/AgentsPage.tsx`,
  `frontend/src/components/AgentModal.tsx`, `frontend/src/utils/agentSettings.ts`,
  `frontend/src/features/agents/*`, `frontend/src/components/ui/dialog.tsx`. PR D also edits
  `ChatMessage.tsx` (the agent's name and picture on an answer) and where `ChatProvider.tsx` reads
  the agent id: keep your edits there to the regions this brief names.
- Read first:
  1. The audit: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/ux-audit/report.md`
     (each finding with file:line; screenshots in `shots/` beside it). Line numbers are from main
     before PR A; re-find them.
  2. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". It binds you, except: do not run `forge verify` (the
     lead runs it on your branch).
  3. `DESIGN.md`, `docs/agentic-coding.md`, `docs/harness.md`, and the event types the chat reads
     (`frontend/src/types.ts`, `backend/agents/events.py`, `backend/security/approvals.py`).

## Build (tests first: Vitest for logic, Playwright with axe on desktop and phone for screens)
1. **B1 Live progress.** The run timeline is open while the run is live and folds when it ends; the
   to-do list sits outside the fold; the last 5 steps show, with "Show all"; PR A's progress notes
   stay in it.
2. **M2 Waiting for you.** While an approval or a question waits, a static icon and "Waiting for your
   approval" (aria-live polite), never the busy spinner or a shimmer.
3. **B2 Honest endings.** The end label comes from `completion_status`: Done, Stopped by you,
   Interrupted, Failed, Needs your review, Incomplete; the ✓ only for Done. Stop lists the changes
   already made, with Rewind. No "No active run was found" box after a confirmed Stop; no empty
   Details chip.
4. **M1 and M8 Autonomy shown.** The permission-mode chip is always visible, Full auto included (the
   default stays Full auto: the owner's decision of 28 Nov). Approving a plan offers three choices,
   each naming the mode it sets: approve and auto-accept edits, approve each change, keep planning;
   shown for any answer in Plan mode, not only in project chats.
5. **M3 Approval card.** A headline in words (what, and where: project, file or host); whether it can
   be undone (a checkpoint exists, or it cannot be taken back: say which from what the event holds;
   if the backend does not send what you need, add it to the approval event in
   `backend/security/approvals.py`/`agents/events.py` with a pytest); Allow and Deny one click each,
   plus "Stop the run"; an "Exact parameters" fold; the contrast of the New file badge and Deny fixed.
6. **M4 Plain verbs.** Every built-in tool gets a plain verb phrase in `agentActivity.ts` ("Searching
   the Quran for 'sabr'", "Editing a.py", "Running the tests"); a connector tool `mcp__<server>__<tool>`
   reads as "<Server>: <tool in words>". Unknown tools fall back to a humanised name, never the raw
   id. A Vitest table covers every tool name the backend registers (read the registry; do not guess).
7. **M5 Plain words** on the screens you own (`SourcesAndChecks.tsx`, `RunTimeline.tsx`,
   `StatusBar.tsx`, the Oversight page's `MIZAN_REVIEW_RATE` label): plain words first, the Arabic
   name as a tooltip (for example "Checked" with "Isnad" beside it). Names in code and docs stay.
8. **M6** A "Created project X · Open" line in the chat when a run creates a project; a duplicate name
   gets a suffix (find where the name is chosen; a pytest if that is backend).
9. **M7** The sidebar marks "working" and "needs you" for every chat with a live run (Standup's
   `GET /api/standup` already knows; reuse how `/code` home reads it); on a phone a project opens on
   its Chat tab while a run is active.
10. **Minor (m1-m7):** Stop gets a label and Esc stops the run; the steering hint shows on phones and
    queued messages are listed and removable; nothing under 12 px; the contrast items in the audit;
    tap targets ≥ 24 px; no shimmer, no uppercase letter-spaced labels. Turn axe's colour-contrast
    rule back on in the smoke, coding and Code-home specs and make them pass.

Mock server (`frontend/e2e/mock-server.mjs`): add what the specs need (a run that waits on an approval,
a stopped run with changes, a failed run). Keep other builders' routes when you meet them.

## Checks (paste the tails into the report)
From `frontend/`: `npm run typecheck`, `npm run lint` (the colour ratchet may only go down),
`npm test`, `npm run test:utils`, `npm run build`, `npm run size`, and Playwright for your specs plus
`smoke`, `coding`, `code-home` (find the real names) on desktop and phone: copy
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <specs> --trace off`, then
delete the copy. If you touch the backend: `ruff check backend/ tests/ scripts/`,
`ruff format --check backend/ nlp/ tests/`, `PYTHONPATH=backend:. mypy backend/` from the repo root,
and pytest on the suites you touched, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
`forge precommit` before each commit. Long commands in the background; no sleep or poll loops.

## Docs, in the same change
`docs/agentic-coding.md` (what a person sees during and after a run), `DESIGN.md` (remove the
red-on-red spots you fixed from its list), CHANGELOG `[Unreleased]`, CLAUDE.md's frontend line only
if a file named there moved.

## Report
What was built (file:line), the test map (each new test and that it failed first), check tails and
what you did NOT run, decisions and assumptions, where the code disagreed with this brief. If you
run short of room, commit what is green and say exactly what is left.
