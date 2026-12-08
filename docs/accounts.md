# Accounts

Rules for signing up, signing in and getting back in. Code: `backend/security/accounts.py`,
the `/api/auth/*` routes in `backend/api/main.py`.

## Password rule

At least 10 characters, not only digits, not one repeated character, not on the bundled
list of common passwords (`backend/security/data/common-passwords.txt`: 9,126 entries from
SecLists' `100k-most-used-passwords-NCSC.txt`, MIT, entries of 10+ characters, lower-cased;
source, licence and SHA-256 in `COMMON-PASSWORDS.md`), and not containing the person's own
username (4 or more characters, any case). The rule applies at sign-up, on change, on
recovery and on reset; sign-in still accepts older, shorter passwords. A bundled list was
chosen over a strength library to add no dependency and send nothing off the server.

An invite code is judged first (so a name is never revealed to someone without one) but
spent only when every other check has passed: a sign-up that fails on a taken name or a weak
password keeps the code.

## Sign-up

`MIZAN_SIGNUP` (Settings → Developer → System settings): `open` (default), `invite` (an
administrator makes one-time codes with `POST /api/admin/invites`: 128 bits, kept as SHA-256,
7 days, single use) or `closed` (403 with a sentence). `GET /api/auth/signup` (public) tells
the sign-in page the mode, whether the server can send mail, and the minimum length.
Sign-ups are limited per client address (5 a minute) with `Retry-After`.

## Recovery codes and email

Sign-up returns eight one-time recovery codes once; only their SHA-256 is kept.
`POST /api/auth/recovery-codes` (with the password) makes a new set and the old set stops.
`POST /api/auth/recover` takes the name, a code and a new password; the answer is the same
for an unknown name. If the server has mail settings (`MIZAN_EMAIL_*`, Bab's mailbox), a
person may add an address (sealed with the connectors key plus a SHA-256 for lookup) that
counts after they open the confirmation link; `POST /api/auth/forgot` then mails a one-time
reset link (128 bits, SHA-256, 30 minutes) and answers alike for every address. Without mail
settings these routes answer 404 and the page offers recovery codes only. Recovery, reset and
forgot are rate-limited like failed sign-ins. Every event is audit-logged without the secret.

## Change password

`POST /api/auth/password`: the current and the new password; every other session of the
person ends, the answer carries a fresh token for this one.

## The screens

What each screen of the web app does. Code: `frontend/src/pages/LoginPage.tsx`,
`frontend/src/pages/AccountPage.tsx` and `frontend/src/features/account/` (logic in
`logic.ts`, tested by `logic.spec.ts`; the screens by `frontend/e2e/accounts.spec.ts` on
desktop and phone, with axe).

- **Sign in** (`/login`): username and password, and a **Forgot password?** link. Below it,
  what `GET /api/auth/signup` says: **Create an account**, or when sign-up is closed only the
  sentence "Sign-up is closed on this server. Ask an administrator for an account."
- **Create an account**: username, password, confirm password, the 16-or-older box and, by
  the server's mode, an **Invite code** field (`invite`) and an optional **Email** field
  (only when the server can send mail). The password rule is shown as the person types: at
  least 10 characters and not the username are checked in the page; "not a common password"
  reads "checked when you save", because only the server decides. Refusals are the
  server's own sentences.
- **Recovery codes after sign-up**: the eight codes are shown once, with **Copy codes** and an
  **I saved them** box; **Continue** is enabled only once it is ticked, and only then is the
  person signed in, so leaving earlier keeps no half-made session. A non-administrator then
  lands in the chat; only an administrator who has not finished setup is sent to `/welcome`.
- **Forgot password?**: a recovery code (username, code, new password: `POST /api/auth/recover`)
  or, when the server can send mail, **Email me a link** (`POST /api/auth/forgot`). The
  answers never say whether a name or an address exists: a refused code gets the server's one
  sentence, and a sent link reads the same for every address. Without mail: "Lost your codes
  too? Ask an administrator of this server."
- **Links from mail**: `/login?confirm=1&k=<code>` confirms an address
  (`POST /api/auth/email/confirm`, sent once); `/login?reset=1&k=<code>` asks for a new
  password (`POST /api/auth/reset`). The page reads the code once and replaces the address
  (history `replaceState` through the router) so the code is in neither the address bar nor
  the history; it is never logged. An expired or used link gets a plain sentence and a way to
  ask again: for a confirmation, add the address again under Settings → Account; for a reset,
  **Ask for a new link**. A link works even when signed in; a reset signs this browser out
  too, because the server ended every session.
- **Settings → Account** (`/settings/account`, everyone): "Signed in as <name>"; **Change
  password** (the fresh token replaces the stored one: "Your other sessions were signed out;
  this one goes on."); **Make a new set** of recovery codes (password again, then the codes
  once, as at sign-up, with "Your old codes stopped working."); **Email** (only when the server
  can send mail): add an address ("Waiting for confirmation") or remove it. The server has no
  route that reads the address back, so the page shows only what happened on this visit.
  **Sign out everywhere** (`POST /api/auth/logout` with `everywhere`), then the sign-in page.
  **Delete my account**: a dialog that lists what is erased, asks for the username typed and
  the password again, and shows a 409 or 503 in the server's words; on success the person is
  signed out and sent to `/login`.
- **Settings → Developer → Security** (`/settings/developer/accounts`, administrators only;
  others are sent to Settings → Account): the console that used to be Settings → Account
  (the overview, tokens and the audit log) and, when `MIZAN_SIGNUP=invite`, **Invite
  codes**: **Make an invite code** shows a new code once (`POST /api/admin/invites`), to copy
  and give to one person; it works once, for 7 days.

## Delete my account

`DELETE /api/auth/account` with `{"password": ...}`: the person's password again (a wrong one
is 403 and counts against the sign-in failure limit; an API key cannot delete an account),
then everything of theirs, then the account. Refused with 409 and a plain sentence while one
of their chats or queued tasks is running, and for the last administrator. Data goes first and
the account last: when a step fails the others still run, the account stays so the person
can sign in and try again, and the answer is 503 naming the steps that failed (never content).
Every step is safe to repeat, so asking again finishes the job. Afterwards every token and API
key of theirs is refused, and a new sign-up with the same name gets a new account id and
inherits nothing: every store below is keyed by the account id (or a hash of it), never by the
username, which `tests/test_account_deletion.py` proves by seeding all of them.

### What deleting your account erases

The list is `erasure.STEPS` in `backend/security/erasure.py`, in this order; each has a case
in `tests/test_account_deletion.py` that creates data for two people, deletes one, and
checks the other's is untouched.

1. **watchers**: each watcher, its notices and the messages they posted (Muraqabah's own
   erase), then the person's place and attention posteriors.
2. **chats**: every chat through Mahw (messages, summary, receipts, reviews, artifacts of the
   chat, held actions, notes, learned wording, learner rows, plan file), each with its Mahw
   receipt.
3. **chat records**: choices (`chat_preferences`: learning, training, the rest), run request
   receipts, chat rows.
4. **artifacts**: the person's artifacts and their versions.
5. **agents**: their personal agents (live and saved) and their default-agent choice.
6. **projects**: each project as the Code page deletes one (its sandbox session stopped
   first), then the person's whole workspace folder.
7. **connectors**: each connector signed out where the server allows (best effort), its
   connection closed, then the sealed configuration file.
8. **channels and devices**: Bab links, link codes, Slack threads and web-push devices.
9. **jobs and webhooks**: scheduled jobs and webhook triggers, from the scheduler and its table.
10. **queue**: queued and finished tasks they made, with payload and result.
11. **held actions**: held actions and "Always" grants.
12. **escalations**: cases they opened.
13. **spending**: spend rows, limits and their time zone.
14. **compare votes**: their blind-compare votes.
15. **media**: their images.
16. **github token**: the saved GitHub token.
17. **learning notes**: Sijill's live learning notes.
18. **pauses**: Waqf pauses that name them.
19. **private folder**: `private/<sha256(owner)>/`, which holds their own memory database (notes,
    task records, wisdom, knowledge graph, learned state), Daftar, Azm, Katib run records,
    the Tadrib and learning stores, episodes, Writing, Inbox (mail accounts), Calendar and
    to-dos, documents, the learner and debug runs.
20. **recovery codes and email**: recovery codes, the sealed address, confirmation and reset links.
21. **erase receipts**: their Mahw receipts (the step before only wrote them for chats).
22. **receipt chain**: see below.

Then the account record, its API keys and its tokens.

Not erased, and why: the security audit log (events such as sign-ins, kept as a record of
the server's use, holding ids and no content); an administrator's own notes and knowledge in
the shared store that administrators use (rows there carry no owner, so they cannot be told
apart); the mail MIZAN already sent (reset links, notices) and copies pushed to Telegram or
another service; what a connector's remote service holds; spans a telemetry endpoint received.

### The receipt chain (D-0084)

Sakk's chain holds HMAC digests and no content, and signed Merkle checkpoints cover every
chain's head, so deleting rows would break checkpoints already published. The chain is kept
under a tombstone: one last `account_erased` receipt is appended, then the person's digest key
is deleted, so nothing can link the digests to any content again.

### The record of the deletion

Each completed deletion leaves one content-free record in `mahw.db` (`kind: account`): when,
and how many items each store above held. It carries no name and no account id (its owner
column is a hash). Administrators read them at `GET /api/admin/account-deletions`. One audit
event, `account_deleted` (or `account_deletion_incomplete`), names the account id and
no secret.
