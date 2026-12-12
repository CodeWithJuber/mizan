## What and why

MIZAN is opening sign-up to anyone. Before this PR, a new person's first hour was a developer's, and open sign-up was unsafe:
- a one-character password was accepted;
- sign-up had no limit;
- no spending limit applied unless an administrator set one, so every new account could spend from the server's model key;
- there was no password change, reset or account deletion;
- about seven pages failed for people who are not administrators, with errors that blamed the connection.

This PR makes the first hour safe and usable. It has been through several review rounds, and the last look found nothing more to fix.

**Accounts** (`docs/accounts.md`):
- **Passwords:** at least 10 characters, and not on a bundled common-password list (SecLists, MIT, pinned commit). Checked at sign-up and when the password is changed.
- **Sign-up mode and limits:** `MIZAN_SIGNUP` is `open` (default), `invite` or `closed`. Sign-up is limited per client address (5 a minute, and in open mode 3 accounts a UTC day). IPv6 addresses are counted by their /64.
- **Who the client is.** The address these limits count by is set by MIZAN's own middleware (`security/client_address.py`), and comes from `X-Real-IP` / `X-Forwarded-For` only when the direct peer is a trusted proxy (`MIZAN_TRUSTED_PROXIES`).
- **Recovery codes.** Eight one-time codes are shown once at sign-up:
  - 80 bits each;
  - stored as HMAC-SHA256 under a key sealed with the connectors key;
  - replaceable from the Account page;
  - wrong codes are counted per address only, so no one can lock a person out.
- **Optional email:**
  - the address is kept sealed and confirmed by a link before it counts;
  - it is used only for a reset link: a one-time code, kept as SHA-256 for 30 minutes and bound to the address it was made for;
  - the code travels in the URL fragment, so no access log holds it;
  - mail is limited to 3 an hour per person and per address;
  - a reset never says whether a name or address exists.
- **Password change** (`POST /api/auth/password`): other sessions and API keys end.
- **Delete my account** (`DELETE /api/auth/account`, password required):
  - **What goes:** every store that holds anything of the person, in 31 steps (`security/erasure.py`). Data goes first and the account last; a failed step keeps the account, answers 503 naming the step, and asking again finishes the job.
  - **How:** deletes run off the event loop with `secure_delete`, every write-ahead log is checkpointed, and no shared database is rewritten in the request (D-0410).
  - **What stays:**
    - the Sakk receipt chain is closed under a tombstone, its digest key deleted and the person's words taken out of older receipts;
    - a closed chain refuses any later receipt (D-0416);
    - a content-free record of each deletion is kept for administrators.
  - **Guards:** refused while a run is active, and for the last administrator. From the moment it starts, the person's tokens, API keys and sockets are refused, and nothing acts for them on its own.

**Money** (`docs/iqtisad.md`):
- **Built-in daily limit.** A person who is not an administrator may spend $1 a day from the server's key when no limit is set (`MIZAN_BUDGET_BUILTIN`). It stays in force when an administrator sets only a monthly limit.
- **Server-wide ceiling.** `MIZAN_BUDGET_ALL_DAILY_USD` (default $20) bounds what everyone but administrators spends together in one UTC day. Calls in flight count against it, and admission and recording happen in one step under one lock.
- **Paid paths that skipped the limits:**
  - Qwen3 calls are priced as the server's own model whatever model the caller names, and are admitted inside the client;
  - RunPod jobs go through Iqtisad.
- **Merged with #89 (phone):**
  - a phone fee counts on the server's day like a model call;
  - refunding a text that never went out, or a call that cost less than admitted, gives that money back on the day the fee was counted (D-0417).

**Leaks closed along the way:**
- A person who is not an administrator reads only their own preferences.
- Another person's private agent and the server's provider addresses stay private.
- Audio attached in the chat is heard by the person's own allowance; transcription had been open to anyone on the server's key.

**The app:**
- **Setup wizard.** No wizard for people who are not administrators: they land in the chat, and only an administrator who has not finished setup is sent to `/welcome`.
- **Account page.** It replaces the security console, which moved to Settings → Developer. It has your name, password, sign out everywhere, recovery codes, email, and delete my account. The delete dialog says what is erased, what is kept and why, and what is out of reach.
- **Sign-up screens.** They follow the server's mode (an invite code field, or one sentence when sign-up is closed). The password rule shows as you type, and the recovery codes are shown once with "I saved them". There is also a forgot-password flow.
- **Administrators' pages:**
  - they are listed once (`app/adminOnly.tsx`);
  - typed by address, they say "Only an administrator can open this" instead of showing a broken form;
  - a router test fails when a guard is removed.
- **Notices.** Notice links open the chat at `/chat/<id>`.

## Merges and the integration work done at merge time

Main was merged in three times (`3376c17` connectors, `ee3ace8` long tasks, `3ab0a47` phone). Two changes were needed where the branches meet, each test first:
- **Spending (`b2a69d5`).**
  - #89 made a fee refundable (`settle_fee`), and this branch counts non-administrators on the server's day.
  - A fee is now checked against both and recorded under `_ADMIT_LOCK`, and a refund lowers the server's day too (`spend.counted_day`, D-0417).
  - `test_a_refunded_fee_gives_its_money_back_to_the_server_day` fails without it: 0.04 still counted after a refund to 0.01.
  - `test_an_administrators_fee_neither_counts_nor_lowers_the_server_day` guards the other direction.
- **Account deletion (`4a19591`).**
  - #89's shared `phone.db` keeps a person's linked number, a waiting code, their call index and owed settlements, so deletion now erases them (step 26, D-0418).
  - The deletion test seeds the phone for two people. It failed with 4 rows left before the step.
  - Contacts, texts and calls are in the person's private folder, which deletion already removes whole.
  - Opt-outs stay, because they are the other side's choice.

Attached documents from the long-tasks PR are stored under the media folder, which the media step erases.

## Known limits (written in the docs)

- **Late writes after deletion.** A run that slipped past both deletion guards (it passed its sign-in check before the erasure started) could still write a chat message, a note or learned state afterwards. Closing this needs an owner tombstone that every writer checks. It is a follow-up.
- **`/api/v1/qwen3/*`.** These routes call the paid endpoint without Iqtisad. They were outside this review, and the gap is recorded in `docs/iqtisad.md`.
- **Spoofable client address.** In production, the client address can be forged unless `MIZAN_TRUSTED_PROXIES` matches the real proxy and the Docker subnet is pinned. Both are deploy steps, in `docs/accounts.md`.
- **Typed username in the audit.** `login_failed` still writes the typed username into `wali.audit`.
- **Sign-up day counter.** It is kept in process memory, like the other limiters, so a restart resets it.

## How it was checked

On the final tree ``4a19591``, against main `3ab0a47`:

- `PYTHONPATH=backend:. mypy backend/`: no issues in 399 source files.
- Playwright, every spec on desktop and phone with axe (mock server): 211 passed, 17 skipped, 0 failed (11.2 min).
- `forge verify --base` main: **PASS**. It ran the full `pytest -q`, the frontend's `npm test` and the VS Code extension's `npm test`, over 102 changed files and 830 symbols checked.
- Secret scan (the generic-rule stand-in over `main..HEAD`): 0 hits.
- `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`: clean.
- Frontend `npm run typecheck` and `npm run lint`: clean, colour ratchet 1486 of 1486.
- After the merges: account deletion, accounts, spending, phone (all six files), attached documents, files, writing and the API reference: 589 + 255 passed. The two new spending tests and the phone deletion case each failed before their fix.
- `forge precommit` passed on the phone-deletion commit.

Each fix commit has tests that failed first (listed in its commit message and the review history). Earlier rounds also ran the targeted suites in both data-dir modes (a scratch dir and `/proc/mizan-nope`).

Known test notes, unchanged by this PR:
- `test_sakk::test_a_new_checkpoint_is_signed_when_a_chain_moves` fails with an unwritable data folder on main too.
- `test_sakk` before `test_account_deletion` in one process is order-dependent (the `[artifacts]` case).

## Review history

Independent reviews ran on each round:
1. The first review said BLOCK: a newline in an email address broke sign-up, and other findings.
2. The re-review said BLOCK on the client address behind the proxy and the server ceiling.
3. Leaks in preferences, private agents and provider addresses were found and fixed (`720601e`).
4. Qwen3 and RunPod money paths were fixed (`d940137`, `b8e4dd9`).
5. The last look raised B1, S1, S2 and N1 to N3, each fixed (`11b4992` to `7c4debf`).
6. A late-receipt fix followed (`2382196`).

The final re-review said ALLOW.

## Your steps (deploy)

- Set `MIZAN_TRUSTED_PROXIES` to nginx's address and pin the Docker subnet (`docs/accounts.md`), or the sign-up and login limits can be fooled.
- Optional: mail settings for the email option. Without them the option is not shown.
- Choose `MIZAN_SIGNUP` and the money settings if the defaults ($1 a person a day, $20 for everyone a day) do not suit.

## Checklist

- [x] The tests, lint and typecheck pass locally. `make check` was not run as one command; its parts were run as listed above.
- [x] A change in behaviour updates its document under `docs/` (`accounts.md`, `iqtisad.md`, `sakk.md`, `admin-settings.md`, `runbook.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution. Test passwords and codes are built at run time.
- [x] New third-party data is listed with its licence (the SecLists common-password list, MIT, pinned commit).
- [x] I have signed the CLA.
- [x] An AI tool (Claude Code) wrote this change; builder agents and independent reviewer agents worked under the lead session.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
