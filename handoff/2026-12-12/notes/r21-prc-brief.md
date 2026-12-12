# Brief: PR C, "the first hour, safe for open sign-up"

You are building one pull request for MIZAN. Read this whole brief first. The lead (who wrote it)
reviews your diff, runs the gates again, pushes and opens the PR. You do not push.

## Where you work

- Worktree: `/home/user/wt/mizan-firsthour`, branch `ccr-7b6d230e-z77qst-firsthour`, from main `61873f6`.
  Run everything from there. Never touch another worktree. `frontend/node_modules` is being installed
  by `npm ci` (log: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/firsthour-npmci.log`);
  if `frontend/node_modules/.bin/vitest` is missing when you need it, run `npm ci` in `frontend/` yourself.
- Read `CLAUDE.md`, `AGENTS.md` and `DESIGN.md` at the repo root before you design anything. They are rules.
- Your report goes to `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-report.md`.

## Why

The owner will open sign-up to the public and says MIZAN "is still purely dev ready". Two read-only
audits of today's code found that a new non-admin person meets a developer's product, and that open
sign-up is unsafe. The lead checked the main claims. The owner decided: a new person may spend
**$1 a day** from the server's model key; password recovery is **both** recovery codes and an
optional email reset link.

## What to build (each with tests written first, failing on main)

### 1. Accounts (`backend/security/auth.py`, the `/api/auth/*` routes in `backend/api/main.py` near line 1136-1420)
Today: `LoginRequest.password` has `min_length=1` (`main.py:1138`); `register` (`main.py:1349`) has no
rate limit; `UserRecord` (`auth.py:126`) holds username, password hash, roles, api keys; there is no
password change, reset or account deletion anywhere.
- **Password rule at sign-up and on change:** at least 10 characters, and refused when it is a common
  password. Verify the current best way from live sources before choosing (a small bundled list with
  its source and licence recorded, against a maintained strength library); prefer no new dependency.
  Login must keep accepting existing shorter passwords.
- **Sign-up rate limit** per client address, reusing `RateLimiter` the way `_login_failures`
  (`main.py:1279`) does, with `Retry-After`.
- **Sign-up mode:** runtime setting `MIZAN_SIGNUP` = `open` (default) | `invite` | `closed`
  (`backend/runtime_settings.py`). `invite`: an administrator makes one-time invite codes (kept as
  SHA-256, expiring, single use, as Bab's link codes are in `backend/gateway/store.py`); sign-up
  takes the code. `closed`: sign-up answers 403 with a plain sentence. The sign-in page must show the
  right form for the mode (a public, unauthenticated read of the mode only).
- **Change password:** `POST /api/auth/password` with the current and the new password; every other
  session of that person ends (see `/api/auth/logout` `everywhere` and `revocations.json`).
- **Recovery codes:** eight one-time codes made at sign-up, returned once, kept only as hashes,
  each usable once; the person can make a new set from the Account page (the old set stops working).
  `POST /api/auth/recover` takes username + a code + a new password.
- **Optional email:** the person may add an address. Keep it sealed with the connectors key
  (`backend/connectors/secrets.py` `seal`/`unseal`) plus a SHA-256 for lookup; it counts only after
  the person opens a confirmation link. A reset link is a one-time 128-bit code kept as SHA-256 for
  30 minutes. Send mail through the sender Bab already has (`backend/gateway/mail.py`, standard-library
  `smtplib`); when the server has no mail settings, do not offer the email option at all.
- A recovery or reset answer never reveals whether a username or address exists, and both are
  rate-limited as failed logins are. Every one of these events is audit-logged without the secret.
- **Delete my account:** `DELETE /api/auth/account` (the password again). Do this part LAST, as its
  own commit. It erases every chat through Mahw (`backend/memory/mahw.py`), the person's private
  stores (`$MIZAN_DATA_DIR/private/<sha256(owner)>/`), their agents, connectors, Bab links and push
  devices, watchers (`muraqabah.Store.erase`), their automation jobs and triggers, their projects
  (stop sessions first, as `api.coding_workspace.remove_project` does), media, held actions,
  escalations, spending records and votes, then tokens, API keys and the account itself. Refuse (409)
  while one of their runs is active, and refuse for the last administrator. Decide what happens to
  the person's Sakk receipt chain (it holds digests, not content, and signed checkpoints cover it):
  record the decision with `forge decide`. Enumerate the stores from the code, not from this list;
  a test must create data in each store you find and prove it is gone. If you run short of room
  before this part, stop, say so in the report, and leave it for a follow-up.

### 2. Money (`backend/api/iqtisad.py`, `backend/runtime_settings.py:302`)
Today `effective_limits` (`iqtisad.py:415`) applies no limit to a non-admin unless
`MIZAN_BUDGET_DAILY_USD` is set (`_money`, `iqtisad.py:404`).
- When no daily limit is set, a non-admin gets **$1 a day**. An administrator can still set another
  amount for everyone or per person, and can switch the built-in limit off on purpose (choose the
  smallest clear mechanism; `0` already means "nothing may be spent").
- Read how `MIZAN_BUDGET_UNPRICED` treats models with no price while a limit applies. A non-admin on
  a free local model (priced 0) or an unpriced model must not be locked out by this new default
  unless the existing rule already says so; test it.
- The existing test suite assumes no limit for non-admins in many places. Do not weaken tests. If
  the suite needs the built-in limit off by default in tests, do that in `tests/conftest.py`, as other
  features are (see how `MIZAN_WARA` or `MIZAN_REPLAY` are handled), and test the limit explicitly.
- The chat message when the limit is reached (`main.py` near 2663) names a raw timestamp: say when it
  resets in plain words, and the chat shows a link to Settings → Spending.

### 3. No developer wizard for ordinary people (`frontend/src/app/AppShell.tsx:22-28`, `pages/WelcomePage.tsx`)
Every browser without `mizan_setup_complete` is sent to `/welcome`, which asks for provider API keys.
Only an administrator sees the wizard; everyone else lands in the chat. Fix the wizard's reference
to a page that does not exist ("Settings → AI Providers").

### 4. Pages that work, or are not shown
The backend's admin-only prefixes are `_ADMIN_PREFIXES` (`main.py:675-707`) plus non-GET
`/api/providers`, `/api/preferences`, `/api/skills`, `/api/sandbox`, `/api/memory` (`main.py:727-736`).
A non-admin can still open pages that call them and gets errors that blame the connection.
- **Schedules for their owner.** Jobs already carry `owner_id` and run as their owner
  (`backend/automation/`, `docs/automation.md`). Open the job routes (list, create, update, pause,
  delete, copies) to signed-in people with an ownership check on every one: a non-admin lists only
  their own, and another person's job id answers 404. Triggers and webhooks stay admin-only. Cap jobs
  per person (choose a number, make it a runtime setting). This is an ownership change: test every
  route with two users.
- **Schedules in plain words** (`pages/AutomationPage.tsx:647`): the form offers every hour / every
  day at a time / weekdays / a day of the week, and shows a job as "Every day at 09:00", in the
  person's own time zone. Raw cron stays available to administrators under an Advanced fold.
- **Admin-only in the router** (use `RequireAdmin` from `frontend/src/app/RequireAuth.tsx`, as
  `/settings/developer/*` does at `router.tsx:227`), and gone from a non-admin's navigation: Queue,
  the Tasks terminal (`pages/TasksPage.tsx`), Notebooks, the Majlis tab (`router.tsx:154`), Knowledge
  (its upload routes are admin-only), and the security console (below).
- `pages/MemoryPage.tsx:174`: the "Knowledge records" section and Consolidate are for administrators.
- `pages/ChannelsPage.tsx:255-440`: a non-admin sees no "Gateway offline" banner and no bot-token
  cards, only what they can use (notifications, and linking where the server has a channel on).
- `components/QueueDashboard.tsx:52,192`: an error is shown as an error, never as "No tasks".
- `pages/StandupPage.tsx:198` ("On your computer", a script to run): administrators only.
- A 403 anywhere reads "Only an administrator can open this" (`frontend/src/hooks/useApi.ts`, where
  errors are turned into messages).

### 5. An Account page in place of the security console (`pages/SecurityPage.tsx`)
Settings → Account becomes: your name, change password, recovery codes (make a new set), optional
email, sign out everywhere, delete my account (typed confirmation, says what is erased). The
current console (tokens, audit log, create account, invite codes) moves under Settings → Developer.

### 6. Sign-up screen (`pages/LoginPage.tsx`)
Shows the password rule as the person types, the optional email when the server can send mail, the
invite field when the mode is `invite`, then the recovery codes once with Copy and "I saved them"
before going on. "Forgot password" leads to recovery by code or by email link. Replace "Daftar" at
`LoginPage.tsx:123` with plain words.

### 7. Help (`frontend/src/pages/HelpPage.tsx`, new; a sidebar link in `app/AppSidebar.tsx`)
A "What MIZAN can do" page: examples a person can click to start a chat, for the four kinds of work
(a long task that hands back a result; coding on a project; an agent you build; work on a schedule),
then what MIZAN checks, in plain words (answers checked against sources; Quran and hadith only from
the source; receipts of every action; forget means erased). No marketing language.

### 8. Plain words on page headings
Say what the page does first and put the Arabic name beside it, not in its place:
`AutomationPage.tsx:301-306`, `ChannelsPage.tsx:251`, `SkillsPage.tsx:256`, `NotebookPage.tsx:325`,
`MajlisPage.tsx:357`. Do not rename anything in code or docs.

### 9. Model picker (`frontend/src/features/chat/Composer.tsx:406-411`)
A non-admin chooses from the configured models by name (reuse the catalogue the agent dialog loads,
`frontend/src/utils/agentSettings.ts`), never a hand-typed id. Change only this control in `Composer.tsx`.

### 10. Told when it is done
- `main.py:6038` builds notice links as `/?session=<id>`; `Home` (`router.tsx:122`) drops the query.
  Links become `/chat/<id>`, and `/?session=<id>` still redirects there for notices already sent.
- When a chat run finishes and its stream has no reader (`ChatRunLease`/`detached` in
  `backend/api/chat_stream.py:337`), send one web push through `backend/gateway/push.py`: a title
  only unless the person's `push_preview` is on, linking to the chat. Never for stateless or
  evaluation runs. MIZAN holds notices during salah (Muraqabah's quiet windows): use the same hold
  if it can be reused simply, and record your choice with `forge decide`. Keep this in one small
  function called from one place; another PR is editing the chat run code.
- `components/NotificationsCard.tsx:68` tells the person to "set push_preview: on" with no control:
  add the switch (find how a non-admin's consent choices such as `learning: off` are saved and use
  the same route; `/api/preferences` writes are admin-only).

### 11. Friendly failure
- `app/ErrorBoundary.tsx:7-17`: a plain sentence, Reload, and the technical detail under a fold.
- An offline banner in the shell (`navigator.onLine` + the `online`/`offline` events), `aria-live`.
- The manifest's description says what MIZAN is in plain words.

## Out of bounds (other PRs own these; do not edit them)
- `frontend/src/features/chat/ChatProvider.tsx`, `utils/chatRecovery.ts`, `RunTimeline.tsx`,
  `ChatControls.tsx`, `SourcesAndChecks.tsx`, `ChatHeader.tsx`, `EmptyState.tsx`, `ChatMessage.tsx`,
  and everything in `Composer.tsx` except the model control.
- `pages/AgentsPage.tsx`, `components/AgentModal.tsx`, `components/StarterAgents.tsx`,
  `components/ui/dialog.tsx`.
- `backend/agents/base.py`, `backend/providers.py`, `backend/agents/provider_limits.py`.
- No new top-level product features beyond this list. If something here turns out to be wrong in
  the code, say so in the report instead of guessing.

## Rules that are not negotiable
- ForgeKit's loop: `forge substrate "<task>" --json` before you start; `forge decide "<decision> — <reason>"`
  for each non-obvious choice (read `.forge/decisions.md` first; number yours after its last);
  `forge precommit` before each commit; `forge verify --base origin/main` must say PASS at the end;
  `forge docs sync`; `forge handoff`. Never run `forge sync` or `forge doctor --fix`. Never commit
  `.forge/state.md`. Never edit between `forge:begin`/`forge:end` markers.
- Tests first, each failing before its fix. Never weaken, skip or delete a test to get green, never
  `--no-verify`, never `FORGE_COMMIT_GATE=0`. If the same check fails twice for the same reason,
  stop and report.
- No secret-shaped literal in any commit: build test passwords, tokens and codes at run time
  (join pieces, `secrets.token_hex`), because a secret scanner reads every commit. Never silence it.
- Backend I/O is async; Pydantic models for request and response; typed error codes through the
  existing envelope (`error_body`); every list paginated; ownership checked on every object access;
  parameterised SQL only. Nothing logs a password, code, address or token.
- Frontend: existing `components/ui/` parts (shadcn on Base UI); theme tokens only (the colour
  ratchet may not rise: `npm run lint`); one gold primary action per view; red is text and outline,
  never a fill; loading, empty and error states on everything new; works at 390 px and 1280 px;
  tap targets at least 24 px; nothing under 12 px; a label on every input.
- Libraries: prefer what the project already has. Before adding any, check the current best option
  from live sources and record the pick, the alternative and the version.
- Git: conventional commits, specific files staged (never `git add .`), never `node_modules`, never a
  `playwright.cloud.config.ts`. No model names or ids in commits, comments or docs. End every commit
  message with these two lines:
  `Co-Authored-By: (attribution trailer)`
  `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV`
  Commit locally; do not push; do not open a pull request.

## Checks to run and paste into the report
- `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`
- `PYTHONPATH=backend:. mypy backend/` (from the repo root, exactly so)
- `python3 -m pytest -q -p no:cacheprovider` on the suites you touched and on `tests/test_api_reference.py`,
  `tests/test_chat_sse.py`, `tests/test_dynamic_tool_catalog.py`, the automation and Iqtisad suites;
  then the same with `MIZAN_DATA_DIR=/proc/mizan-nope` (one known failure there on main:
  `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`)
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` after adding routes (regenerates
  `docs/api-reference.md` and `docs/openapi.json`); update the route count in `CLAUDE.md`
- in `frontend/`: `npm run typecheck`, `npm run lint`, `npx vitest run`, `npm run test:utils`,
  `npm run build`, `npm run size`
- e2e: add mock-server routes (`frontend/e2e/mock-server.mjs`) and Playwright specs with axe, desktop
  and phone, for sign-up with recovery codes, the Account page, Help, and Schedules as a non-admin.
  To run Playwright here, copy
  `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
  into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <spec> --trace off`, then
  delete the copy. Never commit it. Start long runs in the background; do not write sleep loops.

## Docs, in the same change
A new `docs/accounts.md`; `docs/iqtisad.md`, `docs/automation.md`, `docs/bab.md` (the finish push),
`docs/admin-settings.md`, `docs/consent.md` where it applies; `CHANGELOG.md` under `[Unreleased]`
(Added, Changed, Security); the matching lines in `CLAUDE.md`.

## Your report (the file named at the top)
1. What you built, per numbered item above: done, partly (what is missing), or not done (why).
2. A test map: each new test and the behaviour it proves; which failed before the fix.
3. The output tail of every check above, including any failure, unedited.
4. Decisions you recorded, and every assumption you made that the lead should check.
5. Anything in this brief the code contradicted.
Keep your final message short: the report's path and the three things the lead most needs to know.
