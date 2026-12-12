# PR D: personal agents anyone can build and use

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prd-report.md`

## Why
The owner wants personal agents as good as a custom GPT or a Claude Project, for anyone who signs
up. Today they need inside knowledge: the starter list cannot be scrolled on a phone, "Create agent"
fails until a raw model id is picked, the agent that answers is one browser-wide setting instead of
the chat's, and answers never show which agent wrote them.

## Where you work
- Worktree `/home/user/wt/mizan-myagents`, local branch `ccr-7b6d230e-z77qst-myagents`, from
  `origin/main`. Run `npm ci` in its `frontend/` first (its own install; never link or commit
  `node_modules`). Commit locally; do not push; no pull request.
- Other builders work at the same time in other worktrees. Never touch any other worktree.
- You own `frontend/src/features/chat/ChatHeader.tsx`, `frontend/src/features/chat/EmptyState.tsx`,
  `frontend/src/pages/AgentsPage.tsx`, `frontend/src/components/AgentModal.tsx`,
  `frontend/src/utils/agentSettings.ts`, `frontend/src/features/agents/*`,
  `frontend/src/components/ui/dialog.tsx`.
- Do not edit (other PRs own them): `RunTimeline.tsx`, `ChatControls.tsx`, `Composer.tsx`,
  `PermissionModeSwitch.tsx`, `SourcesAndChecks.tsx`, `agentActivity.ts`, `StatusBar.tsx`,
  `AppSidebar.tsx`, `ProjectView.tsx`, `ChatRunStatus.tsx` (PR B); `LoginPage.tsx`,
  `SecurityPage.tsx`, `AppShell.tsx`, `WelcomePage.tsx`, `app/router.tsx` (PR C; it also hides
  Majlis from non-admins, so leave Majlis's route alone). `ChatMessage.tsx` and `ChatProvider.tsx`
  are shared with PR B: edit only the agent's name/picture on an answer and where the agent id is
  read or sent.
- Read first:
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". It binds you, except: do not run `forge verify` (the
     lead runs it on your branch).
  2. `docs/personal-agents.md`, the `/api/agents*` routes and `PATCH /api/chat/{session_id}`
     (`backend/api/main.py`, around line 2566), `backend/agents/agent_settings.py`,
     `backend/memory/dhikr.py` (the `chat_sessions` table; `workspace_id` was added at ~1241 and
     bound at ~1338-1368: follow that pattern), `frontend/src/utils/chatWorkspaces.ts` (the browser
     pattern: the server's binding wins), `frontend/src/features/agents/agents.ts`, `DESIGN.md`.
  3. The UX audit's M5 lines for your files:
     `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/ux-audit/report.md`.

## Build (tests first: pytest for the backend, Vitest for logic, Playwright with axe on desktop and phone)
1. **Blockers.** Dialogs scroll on a phone (`ui/dialog.tsx`: the popup has no height limit or scroll
   region; every dialog must fit 390×844 and scroll inside). Creating an agent never needs a raw model
   id: the picker's first option is "MIZAN's default model" (the agent follows the server's default,
   as an agent with no model of its own already does: check what the backend stores and accepts), and
   configured models are listed by name.
2. **A builder in plain words.** Name, what it should do, picture, starter prompts up front; everything
   else (effort, steps, permission mode, connectors, skills, learn skills, orchestration) under
   Advanced. Tools are groups switched on or off with a plain sentence each (derive the groups from
   the tool registry's categories; the saved `tools_allow`/`tools_deny` stay the same shape).
3. **The agent belongs to the chat.** A `chat_sessions.agent_id` column (migration as `workspace_id`
   was added), set by `PATCH /api/chat/{id}` (`agent_id`, `null` = MIZAN's own; the agent must be one
   the person may use, shared or their own, else 404, nothing changed), returned with the session,
   restored when the chat opens. A message that names no agent uses the chat's agent, then the
   person's default (`/api/agents/default`), then MIZAN's own. Tests: precedence, another person's
   private agent refused, the binding survives a restart, a deleted agent falls back cleanly.
4. **You can see who answers.** The agent's picture and name on its answers (if a saved answer does not
   record its agent, record its id when saving, with a pytest); its starter prompts on the new-chat
   screen; "Chat with this agent" on its card; "A deleted agent" on answers whose agent is gone.
5. **One clear control** in the chat header: "Use in this chat" and "Make my default", with a way back
   to MIZAN's own agent; it says which agent answers now.
6. **Honest messages.** An import refused shows the server's reason; a copy of a shared agent says
   that its instructions are not copied (if that is what the backend does: check).
7. **Plain words** on your screens: ChatHeader, EmptyState, the Agents page (WAKIL, Majlis, Wisdom and
   the like: plain words first, the Arabic name as a tooltip). Names in code and docs stay.

Not in this run (PR D2, later): knowledge files per agent, a try-before-saving chat, edit history.

Mock server (`frontend/e2e/mock-server.mjs`): add what your specs need (agents of two people, a chat
bound to an agent, a deleted agent). Keep other builders' routes when you meet them.

## Checks (paste the tails into the report)
Backend: `ruff check backend/ tests/ scripts/`, `ruff format --check backend/ nlp/ tests/`,
`PYTHONPATH=backend:. mypy backend/` from the repo root, pytest on `tests/test_personal_agents.py`,
`tests/test_chat_sse.py`, `tests/test_dynamic_tool_catalog.py`, `tests/test_api_reference.py` and
every suite you touched, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope` (a known failure on main
that is not yours: `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`).
Regenerate the API reference: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
Frontend, from `frontend/`: `npm run typecheck`, `npm run lint` (the colour ratchet may only go down),
`npm test`, `npm run test:utils`, `npm run build`, `npm run size`, and Playwright for your specs plus
`agents` and `smoke` (find the real names) on desktop and phone: copy
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <specs> --trace off`, then
delete the copy. `forge precommit` before each commit. Long commands in the background; no sleep or
poll loops.

## Docs, in the same change
`docs/personal-agents.md`, CHANGELOG `[Unreleased]`, the personal-agents line in `CLAUDE.md`.

## Report
What was built (file:line), the test map (each new test and that it failed first), check tails and
what you did NOT run, decisions and assumptions, where the code disagreed with this brief. If you
run short of room, commit what is green and say exactly what is left.
