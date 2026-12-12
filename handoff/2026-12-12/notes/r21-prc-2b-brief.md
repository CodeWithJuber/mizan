# PR C, run 2b: the account screens (frontend)

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-2b-report.md`

## Where you work
- Worktree `/home/user/wt/mizan-firsthour-ui`, local branch `ccr-7b6d230e-z77qst-firsthour-ui`
  (from PR C's commit `d0975a6`; the backend for accounts is done). Run `npm ci` in its
  `frontend/` first (its own install; never link another checkout's `node_modules`, never commit
  it). Commit locally; do not push; do not open a pull request. Another builder is fixing review
  findings in the backend at the same time in `/home/user/wt/mizan-firsthour`: never touch that
  worktree. The route paths and request/response shapes stay as they are; its fixes change
  behaviour only (for example: email is offered only when the server has a public address).
- Read first:
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     sections "Rules that are not negotiable", "Checks to run", items 3, 5 and 6. Those rules bind
     you, except: end every commit message with
     `Co-Authored-By: (attribution trailer)` and
     `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV`.
  2. `docs/accounts.md` and the `/api/auth/*` routes in `backend/api/main.py` (lines ~1336-1860:
     `GET /api/auth/signup`, `register`, `recover`, `password`, `recovery-codes`, `email`,
     `DELETE email`, `email/confirm`, `forgot`, `reset`, `DELETE account`). The frontend must use
     exactly these routes and shapes; read the Pydantic models, do not guess.
  3. `DESIGN.md` (tokens, buttons, red is text and outline only, one gold primary action).
- Out of bounds: `backend/` (except nothing: this run is frontend only, plus `e2e/mock-server.mjs`),
  `frontend/src/features/chat/ChatHeader.tsx`, `frontend/src/features/chat/EmptyState.tsx`,
  `frontend/src/features/chat/RunTimeline.tsx`, `ChatRunStatus.tsx`, `chatSse.ts`,
  `useChatRecovery.ts` (other PRs own them).

## Build (tests first: Vitest for logic, Playwright on desktop and phone with axe for screens)
1. **Sign-up screen** (`frontend/src/pages/LoginPage.tsx`). Read the mode from
   `GET /api/auth/signup` (no login). `closed`: no sign-up form, one plain sentence. `invite`:
   an invite code field. The password rule shown as the person types (at least 10 characters,
   not a common password, not containing the username; the server decides, the page only
   guides). The optional email field only when the server can send mail (the signup info says
   so; read the model). After sign-up the eight recovery codes are shown once with Copy and a
   checkbox "I saved them"; the button to go on is enabled only once it is ticked. Replace the
   word "Daftar" on this page with plain words.
2. **Forgot password.** A "Forgot password?" link leads to recovery by code (username + a code +
   a new password, `POST /api/auth/recover`) or, when mail is on, by email
   (`POST /api/auth/forgot`, then the same answer whatever the address). The answers never say
   whether a name or address exists (show the server's words).
3. **Links from mail.** `/login?confirm=1&k=<code>` confirms an address
   (`POST /api/auth/email/confirm`), `/login?reset=1&k=<code>` shows a new-password form
   (`POST /api/auth/reset`). Remove `k` from the address bar after reading it
   (`history.replaceState`), never log it. Expired or used: a plain sentence and a way to ask
   again.
4. **Account page** at Settings → Account, replacing `pages/SecurityPage.tsx` there: your name;
   change password (current + new, then the fresh token from the answer replaces the stored
   one; say other sessions were signed out); recovery codes (make a new set, shown once as at
   sign-up, saying the old set stopped working); email (add, shows "waiting for confirmation",
   remove), only when mail is on; sign out everywhere (`/api/auth/logout` with `everywhere`);
   delete my account (a dialog that says what is erased, typed confirmation of the username,
   the password again; `DELETE /api/auth/account`; 409 and 503 answers shown in the server's
   words; on success sign out and go to `/login`). The current console (tokens, audit log,
   create account, invite codes) moves under Settings → Developer as "Security" (admins only,
   inside the existing `RequireAdmin` at `router.tsx:227`); add a way for admins to make invite
   codes there (`POST /api/admin/invites`) when the mode is `invite`.
5. **No wizard for non-admins** (`frontend/src/app/AppShell.tsx:22-28`): only an administrator
   is sent to `/welcome`; everyone else lands in the chat. In `WelcomePage.tsx` fix the
   reference to "Settings → AI Providers" (that page does not exist; point at Settings →
   Developer → Providers).
6. **Mock server** (`frontend/e2e/mock-server.mjs`): routes for every screen above, so the
   Playwright specs run with no backend. Add a non-admin user to it (it signs everyone in as
   admin today, line ~1130), chosen by username, so specs can check both.

Use existing parts from `frontend/src/components/ui/` (Dialog, Input, Label, Button, Checkbox
if present, Card); look at how other pages use them. Loading, empty and error states on
everything; a label on every input; tap targets ≥ 24 px; nothing under 12 px; works at 390 px.

## Checks (paste the tails into the report)
From `frontend/`: `npm run typecheck`, `npm run lint` (colour ratchet may not rise), `npm test`,
`npm run test:utils`, `npm run build`, `npm run size`, and Playwright for your new spec(s) plus
`e2e/smoke.spec.ts` on desktop and phone:
copy `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/playwright.cloud.config.ts`
into `frontend/`, run `npx playwright test -c playwright.cloud.config.ts <specs> --trace off`, then
delete that copy (never commit it). Long commands in the background; no sleep or poll loops.
`forge precommit` before each commit (it may flag ordinary auth words as secrets: rename or build
the string at run time; never bypass it). Do not run `forge verify`.

## Docs, in the same change
`docs/accounts.md` (what each screen does), CHANGELOG `[Unreleased]`, and the frontend line in
`CLAUDE.md` only if a route path changed.

## Report
What was built (file:line), the test map (each new test and that it failed first), check tails
including what you did NOT run, decisions and assumptions, where the code disagreed with this
brief. If you run short of room, commit what is green and say exactly what is left.
