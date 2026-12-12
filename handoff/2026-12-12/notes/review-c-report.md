# Review C: R21 PR C backend (accounts, deletion, money)

VERDICT: BLOCK

Ran: tests/test_accounts.py, test_account_deletion.py, test_iqtisad.py: 87 passed.
The sakk claim holds: test_sakk::test_a_new_checkpoint_is_signed_when_a_chain_moves fails under
MIZAN_DATA_DIR=/proc/mizan-nope inside connectors/secrets.py (_file_keys, from sakk.sign_day).
The diff to sakk.py only adds retire_key, so it is environmental and unrelated.

## Must-fix

1. Money: the $1/day limit is per account and accounts are nearly free. backend/api/main.py:1364 (5 sign-ups a minute per
   address, no daily cap), backend/api/iqtisad.py:441, backend/security/erasure.py `_spending`.
   Scenario: a script signs up 5 accounts a minute (about 7,000 a day from one address), each spends $1.
   Deleting an account and signing up again also gives a fresh $1, because the person's spend rows are erased.
   Fix: a daily sign-up cap per address (a few a day) and a server-wide daily ceiling on the combined
   spend of non-admins (a setting, default on). Keep the aggregate when a spend row is erased.

2. Sign-up can answer 500 after the account exists, and the recovery codes are then lost.
   backend/api/main.py:1474 (`RegisterRequest.email` has no pattern), backend/security/accounts.py:83-91.
   `message["To"] = to` sits outside the try block. email="a@b.c\nBcc: x@y.z" raises ValueError
   ("Header values may not contain linefeed...", checked) when the server has mail. The user and token are
   already created and the codes (shown once) never reach the client. Header injection itself is blocked
   by EmailMessage, so the harm is the 500 and the lost codes.
   Fix: apply the same pattern as EmailRequest to RegisterRequest.email. Build the message inside the try.
   Even then, an address that is unusable at sign-up should not fail the sign-up.

3. Stale links claim or reset against the wrong address. backend/security/accounts.py:180-189 and :238-248.
   `set_email` replaces the row but leaves earlier links. (a) The attacker adds their own address, which
   issues confirm link L1 and is not clicked. They change the address to the victim's V. They then open L1.
   `use_link("confirm")` calls `confirm_email(owner)` and confirms V without V's mailbox. Two confirmed
   rows can then share one sha, and `user_for_confirmed_address` takes either at random, so V's own reset
   mail can carry a link for the attacker's account. (b) A reset link mailed to the old address still
   works after the address is changed or unconfirmed. It is also never tied to the address it was sent to.
   Fix: in `set_email` delete the user's existing confirm and reset links. Store the sha in the link and
   require the row to still match and be confirmed at use. Make confirmed addresses unique (unique index
   on sha WHERE confirmed=1).

4. API keys survive a password change, recovery and reset. backend/security/auth.py:392 (`revoke_all` only
   sets `_revoked_before`), and `verify_api_key` (auth.py:410) never reads it. Scenario: an attacker with
   a stolen session makes an API key. The owner recovers or resets the account, and the key still works,
   forever. Fix: in `recover` and `reset` (and on password change, for every other key) clear the user's
   `api_keys` and `_api_keys`. Say so in docs/accounts.md.

5. Deletion races. backend/api/main.py:1641-1690 (`delete_account`).
   (a) The last-admin check, `_has_active_run` and `erasure.run` are separated by awaits, with no lock.
   Admins A and B delete at the same moment. Each sees the other still present, both pass, and the server
   ends with no administrator. (b) The token stays valid during erasure. A chat started after
   `_has_active_run` but before `auth.delete_user` writes new rows (chat, memory, spend) after their
   steps ran, and those rows are orphaned. Fix: one asyncio.Lock around check + erasure + delete_user, and
   a "deleting" set that `require_auth` rejects from the moment the check passes.

## Should-fix

6. Recovery codes are unsalted SHA-256 of 48 bits (accounts.py:125, :59). A leaked accounts.db is
   brute-forced offline in hours (2^48, the same code space for every user). Fix: HMAC with a sealed
   server key, or 80-bit or longer codes.

7. add_email (main.py, `/api/auth/email`) has no rate limit. A logged-in user can send unlimited mail to
   any address from the owner's mailbox (a mail-bombing and reputation risk). The address is also not
   verified before the mail goes out. `forgot` is limited per address only (an attacker spreads over
   addresses to flood one victim). Fix: a per-user and per-target-address limit (a few an hour).

8. A mail link can be relative. main.py `_send_email_link`: `base = mail_config().public_url or ""`, so with
   no MIZAN_PUBLIC_URL the mail holds "/login?reset=1&k=..." which cannot be opened. `signup_info.email`
   still says true. Fix: offer email only when public_url is set.

9. Recovery lock-out of a victim: main.py recover keys include `recover-user:<name>`. Five wrong codes a
   minute against a name block the real owner's recovery for as long as the attacker keeps sending.
   Fix: lock out per (address, name) only, or let a correct code through.

10. Built-in limit skipped when an admin sets only a monthly limit for a person (iqtisad.py:437-441). The
    "admin" branch yields day=None, so `_built_in_day` is never reached and the person has no daily limit.
    Either apply the built-in day when the admin's day is None, or document it.

11. Qwen3ServerlessProvider (providers.py:1426) is a paid RunPod call with no `_admit`. A non-admin on that
    model bypasses Iqtisad. This exists on main but defeats the claimed "every paid call" limit. OllamaProvider
    delegates to OpenAICompatibleProvider, which is admitted and priced local/0.

12. Stores not erased that I found by reading code, not the builder's list: mizan_owned/store.py
    (ReviewStore, `proposals(owner, answer)`, path MIZAN_OWNED_DB; reachability by non-admins not
    checked); `audit_log` table (dhikr.py:583, user_id); the `stt:<owner>:<date>` counter (sama.py:144);
    session_state files of chats that have no chat_sessions row. Sakk chain kept under a tombstone is a
    documented decision (D-0084/0085), and a same-name sign-up gets a new uuid so inherits nothing.
    Also wali.audit logs the typed username in "recovery_failed" (a mistyped password in that field lands in
    the log). Log only a hash of it.

## Checked, nothing found
- Q1: rate limit uses request.client.host (same as login), not forwarded headers. Invite spent only after
  every check, with an atomic UPDATE, and the sync path has no await between use and create_user, so no
  double use. Public GET /api/auth/signup returns only mode, email flag and min length.
- Q2: the password rule is applied at sign-up, change, recover and reset. Register is the only route that
  makes a user (bootstrap admin aside). Change/recover/reset end all earlier tokens. The change returns a
  fresh token with iat later than the revocation.
- Q3: recover answers identically for an unknown name and a wrong code, and the rule check runs before the
  name lookup. A code is spent by a conditional UPDATE under a lock, so a race gives one winner. A new set
  deletes the old.
- Q4: the link host comes from config, never from Host or X-Forwarded-Host. The reset token is 128 bits,
  stored as a hash, single use, 30 minutes. The address is sealed with a lookup hash.
- Q6: `MIZAN_BUDGET_DAILY_USD=0` blocks all spending, and `MIZAN_BUDGET_BUILTIN=off` removes the default
  (parsing is correct). Unpriced models are refused under a limit (the existing rule), so a non-admin on an
  unpriced model is locked out. The brief allowed this if the rule says so. Check that docs/iqtisad.md says it.
- Test-suite: conftest turns the built-in limit off for the whole suite and test_iqtisad covers it explicitly.

## Flip to ALLOW
Fix 1-5 with a test for each (newline email at sign-up, stale confirm/reset link after an address change,
API key after recover, two admins deleting each other, 6th sign-up of a day from one address).
