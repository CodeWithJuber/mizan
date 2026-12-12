# M6b Inbox review (bf43324)

VERDICT: BLOCK (one blocking finding, one should-fix that breaks the "erase everything" promise).

Tests: 130 passed (inbox api/mail/net/triage + muraqabah), also with MIZAN_DATA_DIR=/proc/mizan-nope (the tests set their own dir, so that run proves little); api-reference, tamyiz and ruff clean.
Probes: /tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6b-probes/{scale.py,mime1.py}

## Findings

1. BLOCKING - hostile From header is a quadratic CPU bomb; nothing bounds the parse.
   backend/inbox/mail.py:99-105 (`_first_address` -> `message.get_all`), mail.py:94 (`_header`); `Deadline` (net.py:93-140) only shuts sockets and cannot interrupt a pure-Python parse.
   Repro (scale.py): `From: ` + `"a" ` * (M/4) then `mail.summary_of(1, raw)`:
   100 KB -> 10.2 s, 200 KB -> 43 s (4x per doubling, so a 1 MB message, which passes the 1 MB cap, is about 18 min). `message.get("From")` alone is 26 s at 160 KB.
   Impact: any stranger who emails a user with a connected account stalls a to_thread worker, holds `_busy`, and slows the whole process (GIL), for minutes per message, 50 per poll. The brief asks for hostile MIME / huge-header bounds; the size caps cover bytes, not parse cost.
   Also slow: `<` * 1 MB header 18 s, References 1 MB 22 s, Reply-To nested 8 s, 8000-deep multipart 5 s (all within the 1 MB cap).
   Fix: cap each header field (e.g. drop or truncate any header over about 8 KB before `parse`, or parse only a truncated header block), and/or run the parse under a hard time limit in a subprocess. Add a test with the From input above that asserts a time bound.

2. SHOULD-FIX - an account deleted during a refresh/summary/draft leaves its rows behind.
   backend/inbox/service.py:132-150 (`_remove_account` ignores `_busy`), accounts.py:292 (`store_fetched`) and :349 (`add_draft`) do not check that the account still exists.
   Repro: add account, `remove_account`, then `store_fetched(owner, same_id, ...)` as an in-flight `_refresh` would: row stored (printed 1), `accounts.messages(owner)` returns 1 message with no account, no way to delete it (subject and snippet persist). Window is up to 90 s (FETCH_SECONDS) per refresh, longer for a slow model call in draft.
   Fix: refuse in `store_fetched`/`add_draft`/`update_message` when the account row is gone (same transaction), or have `remove_account` wait on/mark `_busy`.

3. SHOULD-FIX (small) - erase is not complete for reminders.
   service.py:134-142: the account rows are deleted first, then watchers removed; if `store.remove` raises, only a warning is logged and the watcher `Email: <subject>` stays with no row pointing at it. Also a reminder that already fired leaves a notice containing the subject in the Muraqabah chat (muraqabah.py notices), which docs/inbox.md:47-50 does not mention. Either delete notices too or state it.

4. NOTE - send receipt is written after the send (service.py:~330-345). A crash or Sakk failure between SMTP success and `_receipt` yields a sent mail with no receipt (the failure is only logged, by design). Writing an "intent" receipt before `mail.send` would close it.

5. NOTE - Reply-To wins over From as recipient (service.py `draft`: `found.get("reply_to") or sender_address`). Attacker-controlled, but the confirm dialog names `draft.to` and the server requires `confirm_to` to match, so a person sees it. Consider showing "differs from sender" in the dialog. No send-count cap beyond the 60/min shared limiter.

## Checked and fine (evidence)

- Credentials: sealed with `connectors.secrets.seal`; `_account()` strips `secret`; `from None` everywhere; imaplib's command log cleared after LOGIN (net.py PinnedIMAP.login); caplog test present; CR/LF/non-ASCII refused by `_plain`.
- Network: `vet()` resolves once and connects to that address with SNI and cert check for both IMAP and SMTP (PinnedIMAP, PinnedSMTP); ports restricted (993 / 465 / 587); 587 requires STARTTLS in `open()` and refuses a buffered pre-TLS reply; no plaintext fallback exists. My probes of `net.allowed`: loopback, RFC1918, CGNAT, link-local, metadata IP, 6to4 and NAT64/IPv4-mapped/compatible forms of internal addresses, Teredo, ULA all refused. `hostname()` rejects localhost, `127.1`, decimal/hex IPs, `a..b`, `-a.com`, trailing-dot IP; IDN becomes punycode; trailing dot stripped.
- Read-only IMAP: only `select(readonly=True)` (EXAMINE), `UID SEARCH`, `UID FETCH ... BODY.PEEK`; no STORE/EXPUNGE/COPY/MOVE/APPEND in backend/inbox (tests also assert on a recording server). Literals checked against declared size before reading; line, session and deadline caps in `Wire`.
- Send: only `POST /api/inbox/drafts/{id}/send`; `clicked()` requires a UUID jti (API keys `apikey_*`, watchers `muraqabah`, and `inside_watcher()` are refused; login and register are the only places that mint UUID-jti tokens); server requires `confirm_to == draft.to`; claim is atomic (`claim_draft`), second send is 409; uncertain state prevents blind resend; the page saves a dirty draft before sending, and the server sends the stored body. Subject/To are one-lined (`" ".join(split())`, `_address` regex excludes whitespace), edit refuses CR/LF; recipient is not editable. No tool or watcher imports `inbox`.
- Mail as data: summary and draft go through `amanah.guard(..., "email")`, no tool offered, `stateless.bind()` + `no_training("inbox")`, output `amanah.scrub`bed and draft sentences with foreign addresses/links dropped; page renders text only (no dangerouslySetInnerHTML, no href from mail). Triage learns only from the person's relabel, as hashed vectors (numbers), and only when `stateless.learns()`.
- Ownership: every function takes the owner and opens only that owner's own file; foreign ids give 404 (tests cover two users).
- Reminder: kind `once` with a `remind:` task, subject only, run through `amanah.neutralize`, cut to 100 chars; no agent task.
- Judgement calls: (a) 500-char snippet is explicit in the brief's Build 2 list, bounded by `_one_line(...,500)`, removed with the account, VACUUM + secure_delete: accept. (b) ASCII-only app passwords: accept (typed error, documented). (c) Session-only send: accept; a stolen session token can still send, which no design here can prevent.

## What flips BLOCK to ALLOW
Bound the header parse cost (finding 1) with a test using the quoted-From input; fix or knowingly accept finding 2.
