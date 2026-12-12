# PR C, run 2a-fix: the review's findings (backend only)

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-fix-report.md`

## Where you work
- Worktree `/home/user/wt/mizan-firsthour`, branch `ccr-7b6d230e-z77qst-firsthour`, HEAD `d0975a6`
  (PR C's backend: $1 a day, accounts, delete my account). Commit locally; do not push; do not
  open a pull request. A frontend builder works at the same time in `/home/user/wt/mizan-firsthour-ui`:
  never touch that worktree, and do not touch `frontend/` here.
- Keep every `/api/auth/*` route path and request/response shape. Adding a response field is fine;
  removing or renaming one is not (the frontend is being built against them). If a fix truly
  needs a shape change, stop and say so in the report instead.
- Read first:
  1. The independent review: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/review-c-report.md`
     (items 1-12 with file:line). Check each claim against the code before you fix it; if a claim
     is wrong, say so with evidence and do not "fix" it.
  2. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`,
     section "Rules that are not negotiable". Those rules bind you, except: end every commit
     message with `Co-Authored-By: (attribution trailer)` and
     `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV`.
  3. `docs/accounts.md`, `docs/iqtisad.md`, `backend/security/accounts.py`, `backend/security/erasure.py`,
     `backend/security/auth.py`, `backend/api/iqtisad.py`, and the `/api/auth/*` routes in
     `backend/api/main.py`.

## Fix, tests first (each new test must fail on `d0975a6` and pass after; record both)
Must-fix (the review blocks on these):
1. **Money.** (a) A daily sign-up cap per client address (3 a day) beside the 5-a-minute limit,
   keyed the same way the login limiter keys addresses. Before you rely on that address, check how
   production sees the client (`docker-compose.prod.yml`, the Dockerfile's uvicorn flags, the nginx
   config: `--proxy-headers`/`--forwarded-allow-ips`). If every request would show the proxy's
   address, a per-address cap would stop all sign-ups: then do not ship that cap as is; report it
   with the evidence and what it would take. (b) A server-wide daily ceiling on the combined spend
   of everyone who is not an administrator: a new admin setting `MIZAN_BUDGET_ALL_DAILY_USD`,
   default 20 (USD), `0` = nothing for non-admins, empty/`off` = no ceiling, in `runtime_settings.py`
   and `.env.example`; a refused call reads in plain words that today's spending for everyone is
   used up and an administrator can raise it (typed code `budget_exhausted` as today, with a
   field saying which limit). Admission must count in-flight reservations of others, as the
   per-person limit does. (c) Erasing an account must never lower today's server-wide total
   (keep a content-free aggregate), so deleting and signing up again gains nothing.
   Tests: the 4th sign-up of a day from one address is refused; the ceiling refuses a second
   person's call once others have used it; the total stays after an account is erased.
2. **Sign-up 500.** `RegisterRequest.email` gets the same validation as `EmailRequest`; the mail
   message is built inside the `try`; a mail that cannot be sent never fails the sign-up (the
   account and its codes are returned, with a field saying the confirmation mail was not sent).
   Test: an email with a newline is refused with 422 before any account exists; a mail failure
   after validation still returns the codes.
3. **Stale links.** `set_email` (and removing the address) deletes the person's earlier confirm and
   reset links; a link stores the address hash it was made for and is used only while the row
   still matches (confirm) or matches and is confirmed (reset); a unique index on the hash among
   confirmed addresses (refuse a second confirm of the same address with a plain answer).
   Tests: the review's two scenarios (confirm link after changing to someone else's address;
   reset link after the address changed).
4. **API keys after recovery.** Recover, reset and password change end all of the person's API keys
   (`api_keys` and the in-memory `_api_keys`), and `verify_api_key` refuses a key made before the
   person's `revoke_all` time in any case. The password-change answer may add how many keys ended.
   Tests: a key made before recover/reset/change no longer authenticates.
5. **Deletion races.** One `asyncio.Lock` around the checks, the erasure and `delete_user`; a
   "being deleted" set that `require_auth`, API-key auth and the WebSocket refuse from the moment
   the checks pass (401 with a plain message). Tests: two admins deleting each other at once leave
   one admin (the second gets 409); a request with the deleted person's token during erasure is
   refused.

Should-fix (do them in this run unless one proves larger than it looks; then report it):
6. Recovery codes stored as HMAC-SHA256 under a sealed server key (reuse the connectors key's
   sealing, as other stores do), keeping the code format people see. Existing hashes need no
   migration (nothing is released), but say so.
7. A per-person and per-target-address limit (a few an hour) on every mail MIZAN sends for
   accounts (`/api/auth/email`, `forgot`, confirm resends).
8. Email is offered (`signup_info.email`, the routes) only when the server has a public address
   (`MIZAN_PUBLIC_URL`); no relative links in mail.
9. Recovery lock-out per (address, name), never per name alone, so others cannot lock a person out.
10. The built-in daily limit still applies when an administrator sets only a monthly limit for a
    person; test it.
11. `Qwen3ServerlessProvider` (`providers.py` ~1426) is a paid call with no Iqtisad admission:
    admit and settle it as the other paid providers do (check how they call it); test it.
12. Account deletion also erases: the person's `audit_log` rows, the `stt:<owner>:<date>` voice
    counter, the mizan_owned review store's rows if a non-admin can reach it (check; else say why
    not), and session-state files of chats with no `chat_sessions` row. The `recovery_failed`
    audit entry logs a hash of the typed name, never the name. Extend `tests/test_account_deletion.py`.

## Checks (paste the tails into the report)
`ruff check backend/ tests/ scripts/`, `ruff format --check backend/ nlp/ tests/`,
`PYTHONPATH=backend:. mypy backend/` (from the repo root, exactly so), pytest on every suite you
touched plus `tests/test_accounts.py tests/test_account_deletion.py tests/test_iqtisad.py
tests/test_api_reference.py tests/test_runtime_settings.py` (find the real file names), both
normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`. Known failures that are not yours:
`test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`
and, under `/proc/mizan-nope`, `test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves`.
Regenerate the API reference if a model changed: `PYTHONPATH=backend:. python3 scripts/api_reference.py`.
`forge precommit` before each commit (it may flag auth words as secrets: rename the identifier or
build the string at run time; never bypass it, never `--no-verify`). Do not run `forge verify`.
Long commands in the background; no sleep or poll loops. If the same check fails twice for the
same reason, stop and report.

## Docs, in the same change
`docs/accounts.md`, `docs/iqtisad.md`, `docs/admin-settings.md` (the new setting), `.env.example`,
CHANGELOG `[Unreleased]` (extend PR C's entries), the accounts and Iqtisad lines in `CLAUDE.md`.
Record non-obvious choices with `forge decide "<decision> — <reason>"` (numbers will be renumbered
when the branch merges main; do not renumber).

## Report
Per item: the claim checked (true/false, evidence), the test(s) and that each failed first, the fix
(file:line). Then check tails, what you did NOT run, decisions and assumptions. If you run short of
room, commit what is green and say exactly what is left.
