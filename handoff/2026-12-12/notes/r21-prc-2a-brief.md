# PR C, run 2a: delete my account (backend only)

Report to: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-2a-report.md`

## Where you work
- Worktree `/home/user/wt/mizan-firsthour`, branch `ccr-7b6d230e-z77qst-firsthour`. It is clean, with
  three commits on main `61873f6`: `0fc877e` (built-in $1 limit), `ed7e5ef` (accounts backend),
  `45f4819` (notice links). Run every command from that directory. Commit locally. Do not push.
- Read first, in this order:
  1. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-brief.md`:
     the sections "Rules that are not negotiable" and "Checks to run", and item 1's last bullet
     ("Delete my account"). Those rules bind you, with one change: end every commit message with
     `Co-Authored-By: (attribution trailer)` and
     `Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV` (not the line the
     old brief gives).
  2. `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r21-prc-report.md`:
     what the first run built (`backend/security/accounts.py`, the `/api/auth/*` routes,
     `tests/test_accounts.py`, `docs/accounts.md`).
- This run is backend only. Do not touch `frontend/`. Another run builds the screens after you.

## Task 1: `DELETE /api/auth/account` (tests first, each failing before the code)
The person sends their password again. Everything of theirs goes, then the account.

**Find the stores from the code, not from a list.** Start from:
- `backend/memory/mahw.py` (what erasing one chat touches; erase every chat of the person through it);
- `grep -rn "private" backend --include=*.py | grep -i "sha256\|owner"` (the per-person directory
  `$MIZAN_DATA_DIR/private/<sha256(owner)>/` and every file a module keeps in it);
- `grep -rln "owner_id\|owner TEXT\|owner_hash\|user_id" backend --include=*.py` (shared databases
  with a row per person: agents, connectors, Bab links and threads, push devices, watchers and
  their notices, automation jobs and triggers, held actions, escalations, spending records and
  limits, compare votes, media, projects, queue tasks, API keys, tokens, consent, preferences,
  invites they made, recovery codes, email, and whatever else you find).
Write the list you found into `docs/accounts.md` ("What deleting your account erases").

**Rules:**
- Wrong password: 403, and it counts against the login-failure limit (`_login_failures`).
- 409 with a plain sentence while one of the person's runs is active (see how
  `DELETE /api/chat/{id}` answers 409 while running).
- The last administrator cannot delete their account (409, plain sentence).
- Projects: stop a live session first, as `api.coding_workspace.remove_project` does.
- Order: data first, the account last. If a step fails, the account stays so the person can sign in
  and try again; the answer is 503 and names what could not be erased (no content). Running it
  again finishes the job (every step idempotent). `taqwim/service.py` `remove_todo` shows the
  pattern.
- Afterwards every token and API key of the person is refused, and a new sign-up under the same
  name sees none of the old data. Check what each store is keyed by (user id or username): if any
  store is keyed by the username, prove with a test that the new account inherits nothing.
- The Sakk receipt chain holds digests, no content, and signed checkpoints cover it. Decide what
  happens to it (kept under a tombstone, or erased with a final receipt in the system chain), record
  it with `forge decide` (number after the last entry in `.forge/decisions.md`), and say so in
  `docs/accounts.md`.
- One audit event without secrets. A receipt of the deletion without content (what was removed per
  store, as Mahw's receipts do), kept where an administrator can read it.
- Typed errors through `error_body`. Pydantic request model. Parameterised SQL only.

**Tests** (`tests/test_account_deletion.py`): two people in every test. For each store you found,
create data for both, delete one account, and prove that person's data is gone and the other
person's is untouched. Plus: wrong password, active run, last administrator, a failing step leaves
the account, a second call finishes, old token and API key refused, same-name sign-up inherits
nothing. Build passwords and codes at run time (no secret-shaped literals).

## Task 2: small fixes from the first run (tests first)
- An invite code is not spent when the sign-up then fails (duplicate username, weak password).
- The common-password list has only 51 words. If `raw.githubusercontent.com` is reachable, rebuild
  `backend/security/data/common-passwords.txt` from SecLists'
  `Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt` (or the nearest current file:
  check the repository's listing first), keeping entries of 10 or more characters, lower-cased and
  de-duplicated, and update `COMMON-PASSWORDS.md` (source, commit, licence, count, SHA-256). If it
  is not reachable, leave the list and say so in the report. Either way add one rule: a password
  that contains the person's own username (4 or more characters, case-insensitive) is refused.

## Checks (paste the tails into the report)
- `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`
- `PYTHONPATH=backend:. mypy backend/` (from the worktree root)
- `python3 -m pytest -q -p no:cacheprovider tests/test_account_deletion.py tests/test_accounts.py
  tests/test_iqtisad.py tests/test_auth_session.py tests/test_api_reference.py tests/test_chat_sse.py
  tests/test_mahw.py` (add the suites of every store you touched), then the same with
  `MIZAN_DATA_DIR=/proc/mizan-nope` (one known failure there on main:
  `test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`).
  Run pytest as its own command and read its exit code; never pipe it into `tail` before a commit.
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` (new route), route count in `CLAUDE.md`.
- `forge precommit` before each commit. Do not run `forge verify` (the lead runs it).
- Long commands go in the background; wait for the completion signal, never sleep or poll.

## Docs, in the same change
`docs/accounts.md`, `CHANGELOG.md` (`[Unreleased]`), the accounts line in `CLAUDE.md`,
`docs/api-reference.md` + `docs/openapi.json` (regenerated).

## Your report
1. What was built, with file and line pointers.
2. The stores you found, each with the test that proves its erasure. Name any store you could not
   erase and why.
3. Check output tails, including what you did NOT run.
4. Decisions and assumptions (decision numbers).
5. Anything in the code that disagrees with this brief.
If you run short of room, stop, commit what is green, and say exactly what is left.
