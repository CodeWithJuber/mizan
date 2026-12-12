## What and why

M6b of the work inspired by Odysseus: the concepts are rebuilt the MIZAN way, and no code is copied. It adds **Inbox**: each person can read their own mail in MIZAN, triage it, get a summary or a reply draft, and send a reply. Sending happens only on their own click (`docs/inbox.md`).

- **Accounts** (`backend/inbox/accounts.py`, `service.py`).
  - Up to 3 per person, kept in `private/<sha256(owner)>/inbox.sqlite3`.
  - TLS only: IMAP on 993, SMTP on 465, or 587 with STARTTLS.
  - Each mail host's address is checked once and the connection goes to that address, so a DNS rebinding can't reach an internal one. The certificate and SNI are checked.
  - The app password is sealed with the connectors key and never returned or logged.
  - The login is tried before the account is saved.
  - Deleting an account erases everything kept for it: its messages, drafts and labels, and its reminders' watchers and notices. If a watcher can't be removed, nothing is removed and the API answers with a retryable `503 erase_incomplete`.
- **Reading is read-only.**
  - Only `EXAMINE`, `UID SEARCH` and `UID FETCH … BODY.PEEK` are used. Every read is bounded before it is buffered.
  - The 50 newest messages are read per refresh, and a message over 1 MB is listed as skipped.
  - Mail is read on demand, or every 10 minutes only if the person turns that on.
  - A message's body is never stored: only its envelope, a 500-character snippet, the triage label and a summary on request.
- **A hostile message costs little to parse.** Python's `email` parser is close to quadratic on some header shapes, and the independent review measured minutes of CPU for one crafted `From:` header. The parse is now bounded inside the parser:
  - each field, each header block and the MIME parameters have their own size limit;
  - nesting depth is capped at 16, and parts read at 256.

  Every hostile shape now parses in 0.17 s or less, and an ordinary long thread keeps every field whole. The limits and their reasons are in D-0068.
- **Triage** by MIZAN's own Tamyiz classifier: act, reply, read later or ignore, and `unsure` below P 0.5. It is seeded in English, Hindi and Urdu, and learns from the person's own relabels, only while they allow learning.
- **Summary and draft**, one model call each, charged to the person.
  - The mail is fenced as data by Amanah, with no tool offered.
  - The call is stateless and never becomes training data.
  - An injected instruction's payload is scrubbed from the answer.
  - A draft sentence holding an address or link the person did not give is dropped.
- **Send.** Only from a signed-in session: never an API key, a watcher or a queued task, and no agent tool reaches it.
  - `confirm_to` must equal the recipient.
  - The send is claimed atomically: a second send is 409 `already_sent`, and an uncertain hand-over needs `again: true`.
  - A Sakk receipt holds digests only. The attempt is recorded before SMTP, then the outcome.
  - When the reply goes to `Reply-To` rather than the sender, the confirmation says so.
- **Remind me** sets a one-time Muraqabah reminder, whose title holds only the subject. This adds a new `once` trigger kind.
- **Routes:** 18 `/api/inbox/*` routes. Each is owner-only, so another person's ids are 404, and lists are paginated.
- **Frontend:**
  - Library → Inbox (`/library/inbox`), loaded with its route.
  - The message shows as plain text only.
  - Triage shows as chips in words.
  - Send waits behind a confirmation naming the recipient and the account.
  - Empty, loading and error states are handled, with the phone layout as well.

**Builder's judgement calls, accepted by the review:**
- A 500-character preview is stored. The spec's own storage list names it, it is bounded, and it is erased with the account.
- App passwords must be printable ASCII.
- Only a signed-in session can send.

## How it was checked

On the branch with today's main merged in (Writing, the Dependabot updates); Inbox's decisions are D-0056 to D-0070:

- **Backend:**
  - `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/`: clean.
  - `PYTHONPATH=backend:. mypy backend/`: no issues in 364 files.
  - The Inbox, Muraqabah, Writing, Sakk and API-reference tests: 215 passed.
  - The Inbox, Writing and API-reference tests again with `MIZAN_DATA_DIR=/proc/mizan-nope`: 166 passed.
- **Frontend:**
  - `npm run typecheck` passes.
  - `npm run lint` passes on oxlint 1.95, with colour classes at 1,526 of 1,526 allowed.
  - Vitest: 315 passed.
  - `npm run build` succeeds, and `npm run size` passes every budget.
- **`forge verify --base origin/main`: PASS** over 35 changed files: the full pytest suite, the frontend tests and the VS Code extension tests.
  - Its first run said SUSPECT for one reason: the hostile-message test was skipped where `signal.setitimer` is missing. `a7e0533` replaces the SIGALRM timer with a daemon-thread deadline that works on every platform, so the skip is gone. A probe showed a 30 s runaway read still fails in under 2 s, and an error in the reader still reaches the test.
- **The secret scan's generic rule:** 0 hits over the range. The API reference is regenerated (427 routes).
- **Independent review: BLOCK, then fixed.**
  - **Blocking:** the quadratic header parse, fixed in `7974b16`. Hostile messages took 53.6 s or more and now take at most 0.17 s, with a regression test for each shape.
  - **Should-fix:** a refresh, summary or draft still running when its account was removed stored rows that could never be deleted. Fixed in `3c691ca`: every account-keyed write claims the account's row in its transaction.
  - **Should-fix:** erasing an account could leave a reminder's watcher behind. Fixed in `e4347d6`: watchers go first, or nothing goes.
  - **Notes:** the send's attempt receipt is written before SMTP (`58106b6`), and the dialog names a Reply-To that differs from the sender (`326939f`).
- **Independent re-review of the fixes: ALLOW.**
  - **Parse cost.** About 110 hostile shapes, at or under each cap and the 1 MB limit, peak at 0.67 s per message. The review's old probes dropped from 43 s, 22 s and 5 s to between 0.05 and 0.19 s. The limits sit on the path the poll actually uses.
  - **Writes after removal.** Store, draft, relabel and the poll's own write all refuse once the account is removed, and no lock-order inversion was found.
  - **Erasure.** It is all or nothing.
  - **Sakk.** The attempt receipt keeps Sakk's chain format, so `scripts/verify_sakk.py` is unchanged.
  - **Regressions:** none found.
  - **Minor items left:**
    - if the reminder's row fails to insert after its watcher is made, the watcher is left behind;
    - erased subjects can remain in `muraqabah.db`'s free pages until SQLite reuses them.
  - **A test failure that isn't this PR's:** `tests/test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves` fails with `MIZAN_DATA_DIR=/proc/mizan-nope`. It fails the same way on main and is outside this diff.

**Known gap, outside this PR:** MIZAN's own mailbox gateway (`backend/gateway/mail.py`) parses incoming mail with only the 1 MB cap, before its DMARC check, so the same hostile shapes cost it seconds to minutes. A follow-up PR makes it reuse this parser's bounds.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`docs/inbox.md` is new, `docs/muraqabah.md` gains the `once` trigger, and the API reference is regenerated).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added: the standard library's `imaplib`, `smtplib` and `email`).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
