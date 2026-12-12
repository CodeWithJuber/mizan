# PR C2: what PR C leaves for a person who is not an administrator

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc2-report.md`

## Why
The owner opens MIZAN to anyone who signs up. PR C made sign-up safe (passwords, recovery, email
reset, deleting an account, a $1 a day limit, no setup wizard for non-admins). For a person who is not
an administrator, these still go wrong:
- About seven pages fail with errors that blame the connection or the server. The cause is that their
  routes are admin-only (`_ADMIN_PREFIXES`, `backend/api/main.py:682-714`).
- No page says what MIZAN can do.
- Headings use Arabic names with no plain word.
- A run that finishes while nobody watches tells nobody.
- A crash or a lost connection gives no way forward.

## Where you work
- **Worktree and branch.** `/home/user/wt/mizan-firsthour-c2`, local branch
  `ccr-7b6d230e-z77qst-firsthour-c2`, made from PR C's head `d0975a6` (PR C is not merged yet).
- **Setup.** Run `npm ci` in its `frontend/` first. Use its own install; never link or commit `node_modules`.
- **Git.** Commit locally. Do not push, and open no pull request.
- **Other builders.** They work at the same time in other worktrees. Never touch any other worktree.
- **Files other PRs own.** Do not edit these:
  - PR C (still open):
    - `frontend/src/pages/LoginPage.tsx`, `SecurityPage.tsx`, `WelcomePage.tsx`;
    - `frontend/src/pages/AccountPage.tsx` and `frontend/src/features/account/*`, if they exist;
    - `frontend/src/app/SettingsLayout.tsx`;
    - `backend/security/accounts.py`, `backend/security/erasure.py`, `backend/api/iqtisad.py`, `backend/security/auth.py`.
  - PR B: `RunTimeline.tsx`, `ChatControls.tsx`, `Composer.tsx`, `PermissionModeSwitch.tsx`,
    `SourcesAndChecks.tsx`, `agentActivity.ts`, `StatusBar.tsx`, `ProjectView.tsx`, `ChatRunStatus.tsx`.
  - PR D: `ChatHeader.tsx`, `EmptyState.tsx`, `AgentsPage.tsx`, `AgentModal.tsx`, `utils/agentSettings.ts`,
    `features/agents/*`, `components/ui/dialog.tsx`.
  - PR F: the Schedules tab, `/api/automation/*`, and linking Telegram, WhatsApp or Slack
    (its "Connected apps" page).
- **Files you may touch, minimally.**
  - `frontend/src/app/router.tsx` and `frontend/src/app/AppShell.tsx`: add guards, a route, or mount a banner; leave the other lines alone.
  - `frontend/src/app/AppSidebar.tsx`: one Help entry only.
  - `ChatMessage.tsx` and `ChatProvider.tsx`: only the spending-limit message and the place a push offer is shown.
- **Read first:**
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". It binds you, except: do not run `forge verify`, because
     the lead runs it on your branch.
  2. The first-hour findings in the plan, `/root/.claude/plans/https-github-com-codewithjuber-mizan-use-glittery-treehouse.md`,
     section R21 → "What four read-only investigations found today" → 1 and 3.
  3. `DESIGN.md`.
  4. The UX audit: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/ux-audit/report.md`.

## Build
Tests come first: pytest for the backend, Vitest for logic, Playwright with axe on desktop and phone.

1. **Pages that work or are not shown.**
   - For each page under Library, Automations and Settings, find out what a non-admin gets today. Use
     the routes it calls against `_ADMIN_PREFIXES` and `enforce_api_access`.
   - Make Queue, Notebooks, Majlis (`/agents/majlis`), the terminal and the channel bot cards admin-only
     in the router, with the guard the Developer pages already use (`RequireAdmin`). Hide their links
     from non-admins.
   - Memory: a non-admin sees their own Daftar parts working. The admin-only `/api/memory/*` parts are
     hidden for them, never shown as an error.
   - Knowledge: hide it for non-admins. Do not open the backend route.
   - Standup: check that it works for a non-admin, and fix what does not.
   - Do not touch Schedules; PR F opens it to its owners.
   - Write down every page you checked and what a non-admin now sees, in a table in the report.
2. **403 in words.** An API answer of 403 reads "Only an administrator can open this.", not a
   connection or server error. Find where pages turn errors into text, the shared fetch/error helper,
   and fix it there once.
3. **Help.**
   - Add a "What MIZAN can do" page (route `/help`), linked from the sidebar.
   - It shows examples of the four kinds of work, each with a button that starts that chat:
     - a long task with a result;
     - coding on a project;
     - an agent you build;
     - an agent that works alone.
   - It also shows what MIZAN checks, in plain words with the Arabic name beside: answers checked
     against sources, Quran and hadith only from the source, receipts, true forget, notices held during
     salah.
   - Plain sentences, no marketing.
4. **Plain headings.** Each page heading under Library, Automations and Settings says what the page
   does, with the Arabic name beside it in muted text or a tooltip. Example: "Memory · Daftar". Names
   in code and docs stay as they are. Skip the files listed above that other PRs own.
5. **Told when it is done.**
   - **The push.** When a web chat run ends while its reader is gone (`ChatEventChannel.detached` in
     `backend/api/chat_stream.py`), send one Web Push to the run's owner through Bab's push
     (`backend/gateway/push.py`).
     - Its link is `/chat/<id>`.
     - Its wording follows `push_preview`.
     - Nothing is sent when the person has no device or the run was stopped by them.
     - pytest: one push for a detached finish, none for a watched one, none for a stop, the link and
       the hidden lock-screen text.
   - **The offer.** In the chat, after a run that took over 60 s, if push is supported and not on,
     show one quiet offer: "Want a notice when a long answer is ready?", with Turn on and Not now
     (remembered). It reuses `frontend/src/utils/push.ts` and `NotificationsCard.tsx`'s logic. It is a
     new component, mounted in one place.
6. **Friendly failure.**
   - `frontend/src/app/ErrorBoundary.tsx` offers Reload and "Go to chat" with one plain sentence.
   - An offline banner appears while `navigator.onLine` is false, and goes when it returns.
   - The chat's `budget_exhausted` message links to Settings → Spending. If the server sends `scope`,
     a server-wide limit says that the server's daily limit is reached, not the person's.

## Mock server (`frontend/e2e/mock-server.mjs`)
Add what your specs need: a non-admin user, 403 routes, `/help`. Keep other builders' routes when you meet them.

## Checks (paste the tails into the report)
- **Backend:**
  - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`;
  - `PYTHONPATH=backend:. mypy backend/`, from the repo root;
  - pytest on the suites you touched plus `tests/test_chat_sse.py`, `tests/test_bab*.py` and
    `tests/test_api_reference.py`, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`. Known failures
    that are not yours: `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`,
    and under nope also `test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves`.
  - Regenerate the API reference if any route changes: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
- **Frontend**, from `frontend/`:
  - `npm run typecheck`;
  - `npm run lint` (the colour ratchet may only go down);
  - `npm test`, `npm run test:utils`, `npm run build`, `npm run size`;
  - Playwright for your specs plus smoke, desktop and phone, as in the launch message (your own ports, the shared lock).
- **Before each commit:** `forge precommit`.
- **Long commands** run in the background; no sleep or poll loops.

## Docs, in the same change
- CHANGELOG `[Unreleased]`;
- `docs/bab.md`: the push when a run finishes;
- a short `docs/help.md`, or a section where the frontend pages are described;
- the frontend line in `CLAUDE.md` if routes change.

## Report
Include:
- what was built (file:line);
- the page table;
- the test map: each new test, and that it failed first;
- the check tails, and what you did NOT run;
- decisions and assumptions;
- where the code disagreed with this brief.

If you run short of room, commit what is green and say exactly what is left.
