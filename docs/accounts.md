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
Sign-ups are limited per client address (5 a minute) with `Retry-After`, and in `open` mode to
3 accounts a UTC day per client address (`SIGNUPS_PER_DAY`): the fourth is 429 with a sentence
and `Retry-After` until UTC midnight. Each account may spend the built-in daily limit, so this
bounds what one place gains by making accounts; `MIZAN_BUDGET_ALL_DAILY_USD` bounds everyone
together ([iqtisad.md](iqtisad.md)). An invite is an administrator's choice and is not counted.

The client address these limits count (sign-ups, failed sign-ins, recovery tries) is set by
MIZAN's own middleware (`security/client_address.py`), outermost in the app: only when the
direct peer is a trusted proxy (`MIZAN_TRUSTED_PROXIES`, comma-separated addresses or
networks; default `127.0.0.0/8, ::1, 172.16.0.0/12`, loopback and Docker's bridge networks;
`none` trusts no peer) is the client its `X-Real-IP`, else the right-most `X-Forwarded-For`
entry, and `X-Forwarded-Proto` its scheme. Any other peer is counted by its own address,
whatever headers it sends. The bundled nginx files set both headers to `$remote_addr` (never
appending what the client sent), and the production image runs uvicorn with
`--no-proxy-headers`, since uvicorn's own handling reads the left-most entry when every peer is
trusted. Behind another proxy or load balancer, add its address to `MIZAN_TRUSTED_PROXIES`
and have it replace `X-Real-IP` (or `X-Forwarded-For`) with the address it saw. If the compose
network is given addresses outside `172.16.0.0/12`, add its subnet. The production compose only
exposes the backend to nginx; the development compose publishes port 8000, and a connection
Docker's own proxy carries there arrives from the bridge gateway, which the default trusts, so on
a reachable host publish only nginx or set `MIZAN_TRUSTED_PROXIES` to nginx's address.

An IPv6 client is counted by its /64 (`client_address.limit_key`), the network one subscriber is
given and in which it may pick any address: sign-ups, failed sign-ins and recovery tries from
`2001:db8:1:2::1` and `2001:db8:1:2::2` are one client. An IPv4 client is counted by its address.

**Owner's step: pin the compose network.** `docker-compose.prod.yml` does not fix `mizan-net`'s
subnet, so Docker picks one from its pools; when that falls outside `MIZAN_TRUSTED_PROXIES` (a
daemon whose `default-address-pools` hand out `10.x` or `192.168.x`, for example), nginx is not
trusted and every visitor counts as nginx's one address: three sign-ups a day for the whole
site, and one person's failed sign-ins lock everyone out. MIZAN logs this once per process (a
warning naming the peer, never a visitor's address) when a private peer outside
`MIZAN_TRUSTED_PROXIES` sends `X-Real-IP` or `X-Forwarded-For`, and `GET /api/doctor` (administrators;
the doctor run inside the server) shows it as the *Trusted proxies* warning;
`mizan doctor` in a shell of its own lists only the trusted networks. The fix,
once, on the host: give `mizan-net` a fixed subnet in a compose override (`networks: mizan-net:
ipam: config: - subnet: 172.30.0.0/24`, or a free range of your choice), recreate the network
(`docker compose down` then `up -d`; this restarts the stack) and set
`MIZAN_TRUSTED_PROXIES=172.30.0.0/24` (the same range) in `.env`. The repository does not pin
it: recreating a live network is the owner's decision, and the range must be free on that host
([runbook.md](runbook.md#every-visitor-counts-as-one-address)).

An address given at sign-up must look like one (`name@host.tld`, no spaces or line breaks;
422 otherwise, before any account exists). The account and its codes are made first: when
the confirmation mail cannot be sent, sign-up still answers 200 with the codes,
`email_pending: false` and `email_problem`, a sentence saying the mail was not sent.

## Recovery codes and email

Sign-up returns eight one-time recovery codes once. Each is 80 random bits written as 16
base32 letters in four groups (`abcd-efgh-ijkl-mnop`); capitals, spaces and dashes do not
matter when one is typed. Only an HMAC-SHA256 of the account id and the code is kept, under a
32-byte server key sealed with the connectors key (`server_keys` in `accounts.db`): a copy of
`accounts.db` alone cannot be searched for codes, and with the key one guess tests one
account. The key lives in the data volume, so back up `accounts.db` and `connectors.key`
together: a sealed key that no longer opens is never replaced (every code would silently stop
working); sign-up, recovery and `POST /api/auth/recovery-codes` answer 503 with a sentence
before anything is made or any name is looked up, the same for every name, and so they do when
`accounts.db` cannot be opened at all (a data dir that cannot be created). Codes made before
this (48 bits, without the account in the hash) are not migrated: no server ran that
version.
`POST /api/auth/recovery-codes` (with the password) makes a new set and the old set stops.
`POST /api/auth/recover` takes the name, a code and a new password; the answer is the same
for an unknown name. Wrong codes are counted per client address only (5 a minute), never per
name, so wrong codes sent from elsewhere cannot lock a name's owner out; the address limit
already bounds every (address, name) pair. A failed recovery or sign-in is audit-logged with
`name_hmac`, the first 16 hex of an HMAC-SHA256 of the typed name (casefolded) under the same
server key, never the name: the same name gives the same tag on this server, and a copied log
cannot be searched by guessing names (a plain hash of a short name could be). With the key or
the store unreadable the tag is `null`, and the sign-in is still answered 401: an audit entry
never fails the request it records.

If the server has mail settings (`MIZAN_EMAIL_*`, Bab's mailbox) **and** its public address
(`MIZAN_PUBLIC_URL`, http(s)), a person may add an address (sealed with the connectors key plus
a SHA-256 for lookup) that counts after they open the confirmation link; `POST /api/auth/forgot`
then mails a one-time reset link (128 bits, SHA-256, 30 minutes) and answers alike for every
address. Links in mail are always absolute (`<MIZAN_PUBLIC_URL>/login?…`). Without mail
settings or a public address these routes answer 404 and the page offers recovery codes only.

Each link names the address it was made for (a SHA-256) and works only while the account still
holds that address: a confirm link while it is the account's address, a reset link while it is
also confirmed. Adding another address or removing it ends every earlier confirm and reset link
of the person. One address is confirmed for one account only (a unique index): confirming an
address another account already confirmed answers 409 with a sentence, and the link is spent.

Account mail is limited to 3 an hour per person and 3 an hour per target address: past it,
adding an address answers 429 with `Retry-After`, a reset request sends nothing and answers as
always, and sign-up skips the mail and says so in `email_problem`. Recovery, reset and forgot
are rate-limited like failed sign-ins. Every event is audit-logged without the secret.

## Change password

`POST /api/auth/password`: the current and the new password; every other session of the
person ends, and so does every API key (`api_keys_ended` counts them); the answer carries a
fresh token for this one. Recovery with a code and a reset link end every session and every
API key too. `POST /api/auth/logout` with `everywhere` refuses every API key made before it
(a key records when it was made); keys made afterwards work.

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
- **Links from mail**: `/login?confirm=1#k=<code>` confirms an address
  (`POST /api/auth/email/confirm`, sent once); `/login?reset=1#k=<code>` asks for a new
  password (`POST /api/auth/reset`). The code is after the `#`, which a browser never sends,
  so no access log, proxy or Referer header holds a code that works for 30 minutes (D-0412).
  The page reads the code once and replaces the address (history `replaceState` through the
  router) so the code is in neither the address bar nor the history; it is never logged. A
  link mailed before this change, `?confirm=1&k=<code>`, still works until it expires (30
  minutes for a reset): the page reads it the same way and removes it at once, and both nginx
  configs mask `k=` in their access log, so its code is not written there either. Before this deploy,
  a link mailed with `?k=` may also appear in the nginx error log and in the frontend
  container's own access log until it expires (30 minutes); those two are not masked. An expired or used link gets a plain sentence and a way to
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
  **Delete my account**: a dialog that lists what is erased, then the three things that stay and
  why (the receipt chain, the record of the deletion, the revocation: the list under "Kept, and
  why" below, in plain words) and what is outside MIZAN's reach (mail sent, other services,
  backups, an administrator's shared notes), asks for the username typed and
  the password again, and shows a 409 or 503 in the server's words; on success the person is
  signed out and sent to `/login`.
- **Pages for administrators, opened by their address**: someone who is not an administrator and
  types `/automations/tasks`, `/automations/queue`, `/library/knowledge` or `/library/notebooks`
  sees "Only an administrator can open this" with a way back to the chat, never the page's form
  or "unavailable" (the server refuses them all, `_ADMIN_PREFIXES`). Settings → Channels and
  Agents → Majlis also hold what everyone uses (their own links to Telegram, Slack, email and
  WhatsApp, and what MIZAN learned), so they keep those and show the same state where the
  administrators' part would be (the channel bot cards, the agent, halaqah, knowledge and
  leaderboard tabs). The Developer pages still send a person to their own settings. One list,
  keyed on the paths (`app/adminOnly.tsx`), and a test holds the router to it (D-0415).
- **Settings → Developer → Security** (`/settings/developer/accounts`, administrators only;
  others are sent to Settings → Account): the console that used to be Settings → Account
  (the overview, tokens and the audit log) and, when `MIZAN_SIGNUP=invite`, **Invite
  codes**: **Make an invite code** shows a new code once (`POST /api/admin/invites`), to copy
  and give to one person; it works once, for 7 days.

## Delete my account

`DELETE /api/auth/account` with `{"password": ...}`: the person's password again (a wrong one
is 403 and counts against the sign-in failure limit; an API key cannot delete an account),
then everything of theirs, then the account. Refused with 409 and a plain sentence while one
of their chats or queued tasks is running, and for the last administrator. One deletion runs
at a time on the server (one lock around the checks, the erasure and the account's removal),
so two administrators deleting each other at once leave one; an account already deleted while
the request waited answers 409. From the moment its erasure starts, the person's own token,
API keys and open WebSocket are refused (401, "This account is being deleted."; a socket is
closed with 4401 at its next message), and nothing acts for them on its own: a Bab channel
message, a watcher, a held decision, a schedule, a trigger or a queued task finds no one to act
for (`_owner_token`), so nothing new is written into a store after its step erased it. A request already past its sign-in check when the erasure starts is not stopped. Data goes first and
the account last: when a step fails the others still run, the account stays so the person
can sign in and try again, and the answer is 503 naming the steps that failed (never content).
The person's own memory is opened before any step runs: when it cannot be opened (the data
volume unwritable or full), nothing is erased and the answer is 503 naming `chats`, the step
that reads it. Every step is safe to repeat, so asking again finishes the job. Afterwards every token and API
key of theirs is refused, and a new sign-up with the same name gets a new account id and
inherits nothing: every store below is keyed by the account id (or a hash of it), never by the
username, which `tests/test_account_deletion.py` proves by seeding all of them.

### What deleting your account erases

The list is `erasure.STEPS` in `backend/security/erasure.py`, in this order; each has a case
in `tests/test_account_deletion.py` that creates data for two people, deletes one, and
checks the other's is untouched.

1. **watchers**: each watcher, its notices, its run history and the messages they posted
   (Muraqabah's own erase), then the person's place, attention posteriors and any run row
   left by a watcher removed while it ran.
2. **chats**: every chat through Mahw (messages, summary, receipts, reviews, artifacts of the
   chat, held actions, notes, learned wording, learner rows, plan file), each with its Mahw
   receipt.
3. **chat records**: choices (`chat_preferences`: learning, training, the rest), run request
   receipts, chat rows.
4. **chat plans**: the person's whole `session_state/<sha256(owner)>/` folder, also plan files
   of chats with no chat row (the step above reaches only chats with one).
5. **audit log**: the security events kept in the chat database (`audit_log`) whose user or
   details name the person.
6. **artifacts**: the person's artifacts and their versions.
7. **agents**: their personal agents (live and saved) and their default-agent choice. The
   agent each of their chats keeps is on the chat's row (chat records, above).
8. **projects**: each project as the Code page deletes one (its sandbox session stopped
   first), then the person's whole workspace folder (fresh copies a job made included).
9. **connectors**: each connector signed out where the server allows (best effort), its
   connection closed, then the sealed configuration file and the home folders host-run
   (stdio) connectors were given (`connectors/home/<first 16 of sha256(owner)>/`).
10. **channels and devices**: Bab links, link codes, Slack threads, web-push devices and the
    agent chosen to answer in each messaging app (`app_agents`).
11. **voice allowance**: the per-day `stt:<owner>:<date>` counters of speech turned into text.
12. **jobs and webhooks**: scheduled jobs and webhook triggers, from the scheduler and its
    table, with each job's run history (also runs of a job no longer loaded).
13. **queue**: queued and finished tasks they made, with payload and result.
14. **held actions**: held actions and "Always" grants.
15. **escalations**: cases they opened.
16. **spending**: spend rows, limits and their time zone (the server's day total, which holds
    no owner, is kept: erasing an account never lowers it).
17. **compare votes**: their blind-compare votes.
18. **owned model reviews**: requests and answers the server's own model kept for review
    (`MIZAN_OWNED_DB`): the review routes are for administrators, but a chat through an
    agent on the `mizan-owned` provider writes them under the person's id.
19. **media**: their images.
20. **github token**: the saved GitHub token.
21. **learning notes**: Sijill's live learning notes.
22. **pauses**: Waqf pauses that name them.
23. **shared links**: every share link's snapshot and its code (`sharing.store.erase_owner`;
    the chats step already removed those of chats with a row, through Mahw).
24. **saved skills**: their skills folder (`agent_skills/<sha256(owner)>/`): skills written
    by hand, installed, or saved from a recorded draft.
25. **learned state**: what MIZAN learned from them that is kept per person in the shared memory
    file under hash-named keys: wording (Ta'allum), verified programs (Hifz), taught answers
    (Talaqqi), repair lessons (Tajriba), intent (Qasd) and settled facts (Ilm). Everyone's but an
    administrator's is in their private folder (the next step); an administrator's is here, and
    their rows are deleted with `secure_delete`.
26. **phone**: in the shared `phone.db`, their linked number, a link code still waiting, the
    index of their calls and what a call still owes (`phone.store.erase_owner`). Opt-outs stay:
    they are the other side's choice. Their contacts, texts and calls are in the private folder.
27. **my knowledge**: your files, their passages and originals, your custom instructions and
    saved prompts (`personal.store.erase_all`, with `secure_delete`; [my-knowledge.md](my-knowledge.md)).
28. **agent history**: the saved versions of your agents (`agent_versions.erase_all`).
29. **private folder**: `private/<sha256(owner)>/`, which holds their own memory database (notes,
    task records, wisdom, knowledge graph, learned state), Daftar, Azm, Katib run records,
    the Tadrib and learning stores, episodes, Writing, Inbox (mail accounts), Calendar and
    to-dos, documents, skill drafts and recorded recipes (`skill_drafts.sqlite3`), share
    snapshots, the phone (contacts, texts, calls), the learner and debug runs.
30. **recovery codes and email**: recovery codes, the sealed address, confirmation and reset links.
31. **erase receipts**: their Mahw receipts (the step before only wrote them for chats).
32. **receipt chain**: closed, not removed (below).
33. **write-ahead logs** (D-0410): a database in write-ahead-log mode (`sakk.db`, and any
    shared one found with a log) can still hold a deleted row's old page in its log, so each
    one with a log is checkpointed (`PRAGMA wal_checkpoint(TRUNCATE)`) in a worker thread,
    waiting at most 2 seconds for another writer; when one stays busy this step fails like
    any other and the account stays (asking again repeats only this step's work).

Then the account record, its API keys and its tokens.

A change that adds a store of a person's data adds its step in the marked "Later stores"
place in `erasure.STEPS` (after the steps above up to saved skills, before the private
folder and the write-ahead logs), its case in `tests/test_account_deletion.py` and its line
here; its connections set `PRAGMA secure_delete = ON` (below).

### No copy left in a freed page, and no one waits

A deleted row's bytes stay in its database file until SQLite reuses the space, unless the
connection that freed them overwrites them. Every connection MIZAN opens to a shared database
that holds people's data (the chat database and its knowledge graph and learned state, the
queue, scheduled jobs, held actions, escalations, spending, compare votes, artifacts, owned
reviews, Bab, Sakk, Mahw's own deletes; the calendar, Inbox, watcher, share and account
stores already did) sets `PRAGMA secure_delete = ON`, so whatever a delete or an update frees
is overwritten with zeros as it goes, while the person uses MIZAN and while they are erased. A
database in rollback-journal mode deletes its journal when each change commits; one in
write-ahead-log mode is checkpointed by the last step. No step rewrites a whole database
(D-0410 replaced D-0241's `VACUUM`, which held each shared database, and with it the one server
process, for as long as copying the file took): each step's deletes run in a worker thread, as
do the password check and the first opening of the person's own memory, so the server goes on
answering everyone while an account is erased, and another person's chat that writes meanwhile
waits for the lock (`memory.dhikr.BUSY_TIMEOUT_SECONDS`, 5 seconds) instead of failing.
`tests/test_account_deletion.py` checks that the request runs no `VACUUM`, that every connection
that frees a row of a shared database overwrites it, that the event loop is never held for a
quarter of a second while a 120 MB chat database is shared, and that the sweep below finds
nothing straight after the request.

Rows deleted or changed by a version before this one were not overwritten, so their bytes may
stay in a database's free space until SQLite reuses it; the runbook's maintenance step
([runbook.md](runbook.md), Data and backups) rewrites the shared databases once, with the server
stopped.

`tests/test_account_deletion.py` also sweeps: it puts something of a person in every store
(their id, name and a word of their own), deletes the account, then reads every file under
the data folder and the chat database, names and bytes, for the id, the name, the SHA-256
of the id (and its first 16 characters) and the word. Only what is listed next may hold
any of them.

Kept, and why:

- **the Sakk chain** (`sakk.db`): what MIZAN did for the account, kept because signed
  checkpoints already published cover it. Its rows name the account id and its signed
  checkpoints the SHA-256 of the id; each receipt keeps its kind, time and outcome, MIZAN's
  own tool names, ids and digests under a key that is deleted. No word the person typed and
  no address they browsed stays in it (below).
- **the record of the deletion** (`mahw.db`): its owner column is `deleted-` and the first 16
  characters of the id's SHA-256, and it holds counts only (below).
- **the account's revocation** (`revocations.json`): the id with the moment of the deletion,
  which refuses every token issued before it. It is dropped at the first save after the last
  of those tokens would have expired (`expiry_hours`, 24 by default); a living account's line
  stays, since it also refuses API keys made before it.

Not erased, and why: the in-process security event list (`wali.audit`, ids and no content,
gone at the next restart; failed sign-ins there still name the typed username); an
administrator's own notes and knowledge in
the shared store that administrators use (rows there carry no owner, so they cannot be told
apart); the mail MIZAN already sent (reset links, notices) and copies pushed to Telegram or
another service; what a connector's remote service holds; spans a telemetry endpoint
received; copies of the data volume (backups) made before the deletion.

### The receipt chain (D-0217, D-0411)

Signed Merkle checkpoints cover every chain's head, so deleting rows would break checkpoints
already published. The chain is kept under a tombstone, closed (`Sakk.close`):

- a person's own words and addresses reach a receipt's hashed body only as digests under
  their key: a pause's reason (anyone may pause their own unattended runs with one), a browsed
  address and what the page showed or held, a held action's fingerprint, the name of a
  connector they added, an Ollama tag. The readable line beside the chain (`display`) carries
  them for the person;
- receipts written before that held those words in plain text. Closing the chain takes those
  fields out, with the id or digest beside them that nobody could guess, and marks the receipt
  `erased`;
- every display line is cleared, one last `account_erased` receipt counts the erased receipts,
  and the digest key is deleted, so no digest can be tested against a guess again.

Once a chain is closed nothing more is written for that person: a receipt from a run that
finishes after the deletion is refused (no row, and no new digest key), and the refusal is
logged without its content (D-0416).

The chain still verifies, online and offline with `scripts/verify_sakk.py`: an erased receipt
by its links (the next receipt and the signed head pin its hash), and never more of them than
the closing receipt counts. An Ollama pull and a browse step that recorded no page, written
before keyed digests, hold nothing unguessable beside their words, so the kept hash can still
confirm a guessed tag or address with its time; rewriting the chain to prevent that would
break the published checkpoints ([sakk.md](sakk.md), When an account is deleted).

### The record of the deletion

Each completed deletion leaves one content-free record in `mahw.db` (`kind: account`): when,
and how many items each store above held. It carries no name and no account id (its owner
column is a hash). Administrators read them at `GET /api/admin/account-deletions`. One audit
event, `account_deleted` (or `account_deletion_incomplete`), names the account id and
no secret.
