# Inbox

Each person's own mail, in Library → Inbox (`/library/inbox`). MIZAN reads up to three
of the person's mail accounts **read-only**, sorts each message into one of four
labels with its own classifier, and, when the person asks, summarises a message or
drafts a reply with one model call that reads the mail as data. Nothing is ever sent
unless the person presses Send and confirms the recipient. `backend/inbox/`, routes
`/api/inbox/*` in `api/main.py`, page `frontend/src/pages/InboxPage.tsx`.

This is not MIZAN's own mailbox (Bab's email channel, `docs/bab.md`): that one is
MIZAN's address that linked people write to. The Inbox is the person's own mail,
read on their behalf.

## Accounts

`POST /api/inbox/accounts` with `address`, `username` (the address when empty),
`imap_host`, `imap_port`, `smtp_host`, `smtp_port` and `app_password`.

- **At most 3** per person (`409 too_many_accounts`), one per address
  (`409 account_exists`).
- **TLS only.** IMAP on 993 (implicit TLS); SMTP on 465 (implicit TLS) or 587 with
  STARTTLS, required before anything else is sent. Any other port is
  `422 tls_required`. Certificates are verified against the server's name (the
  system's default context, TLS 1.2 at least); a server on 587 that offers no
  STARTTLS, or that sends anything after its greeting before the handshake (a
  STARTTLS injection), is `502 tls_failed` before a credential is sent.
- **Address pinning** (`inbox.net.vet`). The server name is resolved once per
  operation; every address it gives must be public (`net_guard`'s rule, plus the
  IPv4 hidden in IPv4-mapped, 6to4, NAT64 and IPv4-compatible IPv6). The connection
  goes to that vetted address with the name kept for SNI and the certificate check.
  Nothing looks the name up again, so a DNS rebind between the check and the
  connection cannot reach a private or local host (`422 host_refused`). `MIZAN_DEV`
  allows loopback only, for local test servers.
- **The login is tried before saving**, IMAP and SMTP, within 20 seconds in all
  (resolve, connect, handshake and login under one deadline). A refused login is
  `422 auth_failed`, saying to use an app password or the provider's connector.
- **The password** must be printable ASCII on one line (what IMAP `LOGIN` and SMTP
  `AUTH` carry; a line break would inject a command). It is sealed with the
  connectors key (`connectors.secrets`, `$MIZAN_DATA_DIR/connectors.key` or
  `MIZAN_CONNECTORS_KEY`), never returned by any route and never logged. An
  unreadable key is `503 secrets_unreadable`, never an empty password.
- Gmail: `imap.gmail.com:993`, `smtp.gmail.com:465`, with a Google app password.
  Outlook: `outlook.office365.com:993`, `smtp.office365.com:587`, with an app
  password where the account allows one. Accounts that allow only OAuth can use the
  Gmail or Outlook connector instead (`docs/connectors.md`).

`DELETE /api/inbox/accounts/{id}` erases everything the account had: its sealed
password, folder state, every message row (with its summary), draft, label and
reminder, and the Muraqabah watchers of its reminders with every notice they left
(waiting, held, in a digest or delivered). The file is written with SQLite's
`secure_delete` and vacuumed, so the removed rows do not stay in free pages. The
mail on the person's server is not touched.

The reminders' watchers go first, while the erase holds the account (one SQLite
transaction): if one cannot be removed, nothing is removed, the account stays as it
was, and the answer is `503 erase_incomplete`, to be tried again (a watcher already
removed is not missed on the retry). A reminder that already fired also posted its
notice to the person's Muraqabah chat; that chat message goes with it, taken out of
that person's own Muraqabah chat before the watcher (`docs/muraqabah.md`). Copies
already sent to Telegram, WhatsApp or a phone cannot be called back.

A refresh, summary, draft, open or send still running when its account is removed
keeps nothing. Every write for an account first holds the account's row in its own
SQLite transaction (`accounts._claim`): the removal either came first, and the write
is refused (`AccountGone`), or waits for that transaction and then removes what it
wrote. The job ends quietly, logged with no error shown: a refresh reports no new
mail, a summary or an opened text is shown once and not kept, no draft is made.

## Reading mail

`POST /api/inbox/accounts/{id}/refresh` reads now; `PUT /api/inbox/settings`
`{"poll": true}` reads every 10 minutes (**off** until the person turns it on). One
background loop in the app's lifespan polls the accounts that are due, only for
enabled users; after a failure an account waits 10 minutes × 2^failures (at most
2^5). One refresh per account runs at a time (`409 refresh_running`).

- **Read-only IMAP.** Only `EXAMINE INBOX` (never `SELECT`), `UID SEARCH`,
  `UID FETCH` of `RFC822.SIZE` and `BODY.PEEK[]` (`BODY.PEEK[HEADER.FIELDS …]` for a
  message over 1 MB; never `BODY[]`, which would mark mail as read), and `LOGOUT`.
  No `STORE`, `COPY`, `MOVE`, `EXPUNGE`, `APPEND` or `DELETE`; the server's `\Seen`
  flags never change.
- **The 50 newest** new messages per refresh (UIDs above the last one read; a new
  `UIDVALIDITY` drops the old rows). A message over 1 MB is listed by its envelope
  and marked `skipped`, never read.
- **Bounded before it is buffered.** One deadline per operation (resolve, connect,
  TLS, login, search and fetch together: 90 s for a refresh, 30 s to open one
  message, 45 s to send), enforced on every read and by a watchdog that shuts the
  socket. Every line, IMAP literal (checked against its declared size before a byte
  of it is read), SMTP reply and whole session has a byte cap; the server's own size
  numbers are never trusted.
- **Bounded while it is parsed** (`gateway.mime.parse`, which MIZAN's own
  mailbox reads its mail with too: [Bab](bab.md#email)). Python's `email` parser is
  quadratic on some header shapes and slow on many or deeply nested parts: inside the
  1 MB cap, a `From` of `"a" "a" …` took 45 s at 200 KB, a `To` of a million
  characters 54 s, a `Content-Type` of many parameters over 90 s, 140,000 empty parts
  16 s. The deadline cannot stop a pure-Python parse, so the parser reads within
  limits instead (`gateway/mime.py`, one named constant each): a field is cut back to its last
  whole address, id or parameter before any header grammar runs (32 KB; `To`/`Cc`/
  `Bcc` 16 KB; `From`/`Sender`/`Reply-To` 4 KB; `Content-Type`/`-Disposition`/
  `-Transfer-Encoding` 4 KB, 32 KB for all parts together); a header block keeps 200
  fields and 128 KB, and only the first copy of a field read once (`From`, `To`,
  `Subject`, `References`, …), which is kept past those limits; a part nested deeper
  than 16 is read as an opaque attachment; after the 256th part, or once the MIME
  fields of all parts pass 32 KB, the rest of the message is not read. What a limit
  cut is absent (an emptied field, a shorter list), and the message is still listed.
  A real thread keeps everything (300 `References` ids, 300 named recipients, 40
  relays, 30 attachments with long non-ASCII names:
  `test_an_ordinary_long_message_keeps_its_fields`); the dearest message the limits
  allow is listed in under 1 s and its text read in 0.5 s more, each hostile shape
  alone in under 0.4 s.
- Every failure is one typed error (`inbox/errors.py`: a code, a status, a sentence
  that says what to do), never a 500 and never the server's own words.

### What is kept, and what never is

Kept per person in `$MIZAN_DATA_DIR/private/<sha256(owner)>/inbox.sqlite3`: the UID,
`Message-ID`, `References`, sender, `Reply-To`, recipients, subject (300
characters), date, a 500-character snippet of the writer's own words (quotes and
signature left out), size, the triage label and its probability, a summary the
person asked for, and whether they opened it in MIZAN.

**Never kept:** the body. `GET /api/inbox/messages/{id}/body` reads it from the
server with `BODY.PEEK[]` when the person opens it, returns the text, and keeps
nothing; the page shows it as plain text only (React escapes it; no HTML from mail
is ever rendered). Nothing from mail is written to a log (only error codes and
exception type names), to memory (no Dhikr note, no recall) or to training data:
every model call runs under `stateless.bind()` and `no_training("inbox")`.

## Triage

`inbox/triage.py`: a Tamyiz model (`core/tamyiz.py`, as Qasd) over parser evidence
(automatic sender, mailing list, no-reply address, a reply, a question) and the
subject and snippet, with four classes: **act** ("To do"), **reply**, **read_later**
and **ignore**. Below P = ½ the label is shown as unsure. Seeds are hand-written in
English, Hindi and Urdu (`inbox/data/`); the fit is cached with the others in
`core/data/tamyiz.json` (`python -m core.tamyiz_cache`).

`PATCH /api/inbox/messages/{id}` `{"triage": …}` sets the person's own label. While
learning is on for them (`docs/consent.md`), the relabel is kept as the message's
hashed feature vector (never its words) and counts twice against the seeds, so mail
of the same form is read the same way from then on.

## Summary and draft

`POST /api/inbox/messages/{id}/summary` and `POST /api/inbox/messages/{id}/draft`
(`{"instructions": …}`, optional) each make **one** model call (Lisan tasks
`inbox_summary` and `inbox_draft`) through the person's default agent's model, on
their budget (Iqtisad; `402 budget_exhausted`). The mail is passed through
`amanah.guard(…, "email")`: an instruction written into it is neutralised and the
rest fenced as `<<untrusted … from email>>`, read as data; the system prompt says so.
**No tool is offered** to these calls, so nothing in a mail can make a model act.
What an injected instruction wanted said is scrubbed from the answer
(`amanah.scrub`), and the page says how many instructions were ignored.

A draft replies to `Reply-To` (else `From`), with `Re:` and the thread's
`In-Reply-To`/`References`. The person's own instructions sit outside the fence. A
sentence of the draft that holds an address or link neither the instructions nor the
recipient gave is dropped. The draft is kept for the person to edit
(`PATCH /api/inbox/drafts/{id}`); nothing is sent.

## Sending

`POST /api/inbox/drafts/{id}/send` `{"confirm_to": "<the recipient>"}`:

- **Only by the person's own click**: a signed-in session (a login token). An API
  key, a watcher, a queued task or a channel message is `403 click_required`. No
  agent tool, watcher or channel imports the Inbox; this route is its only door to
  SMTP. The page asks first, naming the recipient and the account it goes from,
  and, when the recipient is the mail's `Reply-To` rather than its sender, says so
  ("Replies go to <reply-to>, not the sender <from>"): the writer chose that address.
- `confirm_to` must be the draft's recipient (`409 confirm_mismatch`).
- **Once.** The draft is claimed atomically (draft → sending); a second send is
  `409 already_sent` (or `send_in_progress`). If the connection ends after the
  message was handed over, the draft is `uncertain` and another send is
  `409 maybe_sent` until the person, having checked their Sent folder, sends with
  `"again": true`. A `sending` row older than 10 minutes reads `uncertain`.
- **Sakk receipts** (`inbox_send`, `docs/sakk.md`), two per send: outcome `attempt`
  just before SMTP is reached, then `sent`, `failed` or `uncertain`, each holding the
  draft and account ids and HMAC digests of the recipient, the message and its
  `In-Reply-To`: no address, subject or words. A crash after the server took the mail
  still leaves the `attempt`. A receipt that cannot be written (an unwritable Sakk
  store) is logged by its kind only and does not stop or undo the send, as for every
  Sakk receipt.

## Reminders

`POST /api/inbox/messages/{id}/remind` `{"when": "<ISO 8601>"}` (a time zone is
assumed UTC when none is given; a past time is refused) adds a Muraqabah watcher with
the trigger kind `once` (fires at that moment, then never again) and a `remind:` task,
so it makes no model call. Its title and notice hold the subject only, with anything
in it that instructs an AI neutralised; never the sender or the body. Removing the
account removes its reminders' watchers, their notices and the chat messages they
posted (see Accounts). A reminder is removed as it fires (`docs/muraqabah.md`), so the
subject is not kept after its notice. The watcher
is made while the account is held, so an erase running at the same moment either
sees the new reminder or comes first, and then no reminder is made.

## Routes

All `/api/inbox/*` routes need a signed-in person and act on their own store only: an
id from someone else's store is `404 not_found`. Lists are paginated (`limit` ≤ 200,
`offset`).

| Route | What it does |
|-------|--------------|
| `GET /api/inbox/accounts` | Accounts, never their passwords |
| `POST /api/inbox/accounts` | Add an account (login tried first) |
| `DELETE /api/inbox/accounts/{id}` | Remove it and everything it had |
| `POST /api/inbox/accounts/{id}/refresh` | Read the newest mail now |
| `GET`/`PUT /api/inbox/settings` | Polling every 10 minutes on or off |
| `GET /api/inbox/messages` | Messages, newest first (`account`, `triage`, `limit`, `offset`) |
| `GET /api/inbox/messages/{id}` | One message as kept |
| `GET /api/inbox/messages/{id}/body` | Its text, read now, kept nowhere |
| `PATCH /api/inbox/messages/{id}` | Your own label |
| `POST /api/inbox/messages/{id}/summary` | A summary (one model call) |
| `POST /api/inbox/messages/{id}/draft` | A reply draft (one model call) |
| `POST /api/inbox/messages/{id}/remind` | A one-time reminder |
| `GET /api/inbox/drafts`, `GET /api/inbox/drafts/{id}` | Drafts with their status |
| `PATCH`/`DELETE /api/inbox/drafts/{id}` | Edit or delete a draft |
| `POST /api/inbox/drafts/{id}/send` | Send it, once, on your click |

Routes that reach a mail server or a model share the chat's per-person limit
(`MIZAN_CHAT_PER_MINUTE`, 429).

## Tests

`tests/test_inbox_net.py` (pinning, rebind, TLS, ports, STARTTLS, bounded reads,
deadlines), `tests/test_inbox_mail.py` (read-only commands, the 50 newest, the 1 MB
skip, never `BODY[]`, each hostile shape read within 2 s, a long real thread kept
whole), `tests/test_inbox_triage.py`, `tests/test_inbox_api.py`
(owner checks, sealed credentials, erase, send once on a click with a receipt, mail
as data, no logs, training or memory), against local TLS IMAP and SMTP servers in
`tests/inbox_servers.py`; the page in `InboxPage.spec.tsx` and
`features/inbox/logic.spec.ts`.
