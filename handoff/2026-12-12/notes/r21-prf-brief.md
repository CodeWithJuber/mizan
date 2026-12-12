# PR F: agents that work alone

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prf-report.md`

## Why
The owner wants always-on personal agents like OpenAI's dots, Claude Duet, Grok bot or OpenClaw:
"every morning, send me…" set up in the chat, run while you are away, on your phone's messaging app.
MIZAN has the engine (Muraqabah watchers for everyone, Qadr schedules with an owner per job, Bab
links for Telegram, Slack, email and WhatsApp), but schedules are admin-only, linking a messaging
app has no ordinary page, and a person cannot choose which of their agents does the work.

## Where you work
- Worktree `/home/user/wt/mizan-alone`, local branch `ccr-7b6d230e-z77qst-alone` (the lead makes it
  from `origin/main` just before you start). Run `npm ci` in its `frontend/` first (its own install;
  never link or commit `node_modules`). Commit locally; do not push; no pull request.
- Other builders work at the same time in other worktrees. Never touch any other worktree.
- Other PRs own these, so do not edit them: `RunTimeline.tsx`, `ChatControls.tsx`, `Composer.tsx`,
  `PermissionModeSwitch.tsx`, `SourcesAndChecks.tsx`, `agentActivity.ts`, `StatusBar.tsx`,
  `AppSidebar.tsx`, `ProjectView.tsx`, `ChatRunStatus.tsx` (PR B); `ChatHeader.tsx`, `EmptyState.tsx`,
  `AgentsPage.tsx`, `AgentModal.tsx`, `agentSettings.ts`, `features/agents/*`, `ui/dialog.tsx` (PR D);
  `LoginPage.tsx`, `SecurityPage.tsx`, `AppShell.tsx`, `WelcomePage.tsx` (PR C). In `app/router.tsx`
  only add your routes.
- Read first:
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". It binds you, except: do not run `forge verify` (the
     lead runs it on your branch).
  2. `docs/automation.md`, `docs/muraqabah.md`, `docs/bab.md`, `docs/personal-agents.md`; in
     `backend/api/main.py` `_ADMIN_PREFIXES` (which holds `/api/automation`), the
     `/api/automation/jobs*` routes (~10307-10470, owner checks added in R19), the
     `/api/muraqabah*` routes (~6533-6670), the `/api/bab/*/link` routes (~6268-6490, per person
     already); `backend/automation/qadr.py`, `backend/automation/muraqabah.py` (its evening digest),
     Fahm's `watch` intent (`backend/tadbir/fahm.py`), `frontend/src/pages/AutomationPage.tsx`,
     `DESIGN.md`.

## Build (tests first: pytest, Vitest, Playwright with axe on desktop and phone)
1. **Schedules for their owners.** `/api/automation/jobs*` open to everyone signed in, each job
   seen and changed by its owner only (an administrator sees all, as today); the webhook routes stay
   admin-only. A non-admin's job runs as them, under their spending limit, with deferred approvals
   (it already runs through `_run_unattended`: check). Limit jobs per person (a setting, default 20).
   Tests: another person's job is 404 for list, change, delete and copies; the limit; an admin still
   sees all.
2. **Plain-words schedule form.** "Every day at 09:00", "Every Monday at 08:30", "Every hour": a
   picker that writes the cron the server stores, shown back in words (a Vitest table both ways,
   in the person's time zone). Cron text only under Advanced.
3. **Run history.** Each schedule and watcher shows its last runs (when, outcome, link to the chat or
   notice). Use what the scheduler and Muraqabah already record; add a bounded per-person record if
   nothing does (pytest).
4. **Made from the chat, shown in the chat.** When the chat creates a watcher (Fahm `watch`), the
   answer shows a card: what it will do, when, which agent, with "Open" and "Pause". Make sure a
   request such as "every morning at 7 send me today's to-dos and prayer times" creates one (a
   Tadbir test).
5. **Choose the agent.** A watcher (it has `agent_id`), a schedule (its agent field) and each linked
   messaging app can name one of the person's agents (shared or own; checked at save and at run,
   else MIZAN's own with a note); the forms offer the person's agents by name.
6. **Link your apps from Settings.** A Settings page anyone can open, "Connected apps": Telegram,
   Slack, email and WhatsApp, each showing whether this server has it switched on, your link status,
   how to link (the one-time code flow the `/api/bab/*/link` routes already serve) and unlink, and the
   agent that answers there. Web push stays where it is.
7. **Morning brief.** A built-in watcher kind anyone can turn on: at a time they choose, one notice with
   today's calendar, open to-dos, prayer times for their place and notices held overnight, built from
   what Muraqabah, the calendar and to-dos already hold (no model call when nothing needs wording;
   held during salah like every notice). Test it with a fixed clock.

Mock server (`frontend/e2e/mock-server.mjs`): add what your specs need. Keep other builders' routes.

## Checks (paste the tails into the report)
Backend: `ruff check backend/ tests/ scripts/`, `ruff format --check backend/ nlp/ tests/`,
`PYTHONPATH=backend:. mypy backend/` from the repo root, pytest on every suite you touched plus
`tests/test_background_jobs.py tests/test_muraqabah.py tests/test_api_reference.py
tests/test_dynamic_tool_catalog.py` and the Bab tests, normally and with
`MIZAN_DATA_DIR=/proc/mizan-nope` (known failure on main, not yours:
`test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`).
Regenerate the API reference: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
Frontend, from `frontend/`: `npm run typecheck`, `npm run lint` (the colour ratchet may only go down),
`npm test`, `npm run test:utils`, `npm run build`, `npm run size`, Playwright for your specs plus
`automation` and `smoke` on desktop and phone: copy
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <specs> --trace off`, then
delete the copy. `forge precommit` before each commit. Long commands in the background; no sleep or
poll loops.

## Docs, in the same change
`docs/automation.md`, `docs/muraqabah.md`, `docs/bab.md`, `docs/personal-agents.md`, CHANGELOG
`[Unreleased]`, the automation, Muraqabah and Bab lines in `CLAUDE.md`.

## Report
What was built (file:line), the test map (each new test and that it failed first), check tails and
what you did NOT run, decisions and assumptions, where the code disagreed with this brief. If you
run short of room, commit what is green and say exactly what is left.
