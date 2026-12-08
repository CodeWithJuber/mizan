# Accounts

Rules for signing up, signing in and getting back in. Code: `backend/security/accounts.py`,
the `/api/auth/*` routes in `backend/api/main.py`.

## Password rule

At least 10 characters, not only digits, not one repeated character, and not on a small
bundled list of common passwords (`backend/security/data/common-passwords.txt`: SecLists'
10k most common, MIT, entries of 10+ characters, source in `COMMON-PASSWORDS.md`). The
rule applies at sign-up, on change, on recovery and on reset; sign-in still accepts older,
shorter passwords. A bundled list was chosen over a strength library to add no dependency;
it is short on purpose, so the length rule does most of the work.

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
