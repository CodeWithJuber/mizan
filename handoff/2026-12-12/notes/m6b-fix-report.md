# M6b Inbox review fixes: report

Worktree `/home/user/wt/mizan-inbox`, branch `ccr-7b6d230e-z77qst-inbox`, base `bf43324`, head `5b080c0`.
Nothing pushed, merged or opened as a PR. Every fix's test was written and seen failing first.

## Commits

| Item | Commit | Tests (all in `tests/`) |
|------|--------|-------------------------|
| Finding 1 (blocking): bound the parse cost of hostile mail | `7974b16` | `test_inbox_mail.py::test_a_hostile_message_is_read_in_bounded_time[*]` (11 shapes, each must give `summary_of` + `text_of` within 2.0 s under SIGALRM and still list the message), `::test_an_ordinary_long_message_keeps_its_fields` |
| Finding 2: writes for a removed account keep nothing; in-flight jobs end quietly | `3c691ca` | `test_inbox_api.py::test_writes_for_a_removed_account_keep_nothing`, `::test_a_job_running_when_its_account_is_removed_ends_quietly[refresh\|summary\|draft\|open]` |
| Finding 3: erasing an account erases its reminders | `e4347d6` | `test_inbox_api.py::test_erasing_an_account_erases_its_reminders_and_their_notices`, `::test_an_erase_that_cannot_remove_a_reminder_removes_nothing`, `::test_a_reminder_made_while_its_account_is_removed_goes_with_it`; `test_muraqabah.py::test_erasing_a_watcher_takes_only_its_own_notices` |
| Note 4: attempt receipt before SMTP | `58106b6` | `test_inbox_api.py::test_a_send_is_recorded_before_it_leaves` (the existing send test now expects receipts `["attempt", "sent"]`) |
| Note 5: "Replies go to <reply-to>, not the sender <from>" | `326939f` | Vitest: `features/inbox/logic.spec.ts` (names both addresses / says nothing when there is no Reply-To, it is the sender, or the reply goes elsewhere), `pages/InboxPage.spec.tsx` (says so before sending) |
| Gate fix: the secret scan read fake Gmail-style Message-IDs as a credential | `5b080c0` | same ordinary-mail test, with ids written as words (References still > 16,000 chars) |

Decisions recorded: D-0058 (bound inside the parser), D-0059 (the limits), D-0060 (claim the account row), D-0061 (erase order) in `.forge/decisions.md`.

## Finding 1: what was done, with timings before and after

`backend/inbox/mail.py` `parse()` now bounds work inside Python's own parser.

- An `EmailPolicy` subclass's `header_source_parse` cuts each field to its limit.
- An `EmailMessage` subclass (`_Part`, built with `functools.partial(_Part, budget=...)`) counts the following, and stops feeding once `MAX_PARTS` is reached:
  - fields per header block and characters per block;
  - MIME header characters across parts;
  - depth and parts.
- `BytesFeedParser` is fed 4 KB at a time.
- The first copy of From/Subject/Date/Message-ID/... (`_ONCE`) is kept past the header caps, so a flood of fields cannot hide the sender or subject.

All timings are wall seconds on this container. "Before" is the unbounded `email.message_from_bytes` from `bf43324`, run through the same readers (scripts in the scratch directory, `before.py` and `old_mail.py`). "After" is head `5b080c0`. Messages are about 1 MB (the fetch cap) unless the size column says otherwise.

| Shape (test id) | Before: summary / text | After: summary / text |
|---|---|---|
| `huge_to` (To with ~100k addresses) | 53.57 / 0.00 | 0.06 / 0.00 |
| `parameters` (Content-Type with ~200k params) | > 90 (killed) | 0.15 / 0.09 |
| `long_references` | 22.40 / 0.01 | 0.17 / 0.00 |
| `many_from_fields` | 21.79 / 0.01 | 0.05 / 0.00 |
| `angle_run` (From: `<<<<...`) | 18.56 / 0.00 | 0.00 / 0.00 |
| `quoted_from` (From: `"a" "a" ...`) | 7.79 at 100 KB, 45.20 at 200 KB (quadratic; 1 MB not run) | 0.04 / 0.00 at 1 MB |
| `nested_reply_to` | 9.92 at 1.2 MB | 0.03 / 0.00 |
| `many_parts` | 8.36 / 7.66 | 0.04 / 0.04 |
| `delivery_status` | 3.84 / 4.26 | 0.02 / 0.02 |
| `nested_multipart` (431–462 KB) | 2.76 / 2.82 | 0.04 / 0.05 |
| `deep_multipart` (431 KB) | not timed separately before | 0.11 / 0.09 |
| ordinary long thread (76 KB: 300 References, 300 named recipients, 40 Received, 30 non-ASCII attachments) | — | 0.04, every field kept whole |

Every hostile shape is now under 0.2 s, against the test's 2.0 s bound. Before, the worst was 53 s, and `parameters` did not finish in 90 s.

## Limits chosen and why (D-0059)

| Constant | Value | Why |
|---|---|---|
| `FIELD_CHARS` | 32 KB per field, folded lines included | A References of ~500 ids stays whole. Real threads seen are well under it. |
| `ADDRESS_CHARS` | 16 KB for To/Cc/Bcc | The address-list grammar is the slowest, close to quadratic in length. ~300 named recipients (13–16 KB) stay whole. Cost was measured at each size before picking it. |
| `MAILBOX_CHARS` | 4 KB for From/Sender/Reply-To | One person, or a mailing list's ~80 addresses. These are the fields the quadratic `"a" "a" ...` and `<<<` shapes attack. |
| `MIME_FIELD_CHARS` | 4 KB for each Content-Type/-Disposition/-Transfer-Encoding | Long RFC 2231 filenames fit. |
| `MIME_CHARS` | 32 KB for those three across all parts | Each is re-parsed about 10 times per read, so many parts with near-limit params would otherwise add up. |
| `HEADER_FIELDS` / `HEADER_CHARS` | 200 fields, 128 KB per header block | Real mail has under 100 fields. Long Received/ARC chains run about 30 KB. |
| `MAX_DEPTH` | 16 | Nesting of multipart and `message/*` parts. Real mail stays under 10. |
| `MAX_PARTS` | 256 | Parts read from one message; anything after is cut off. |
| `FEED_CHARS` | 4096 | A cut lands at most this far past `MAX_PARTS`. |

A field over its limit is cut, not dropped, so a cut To still yields its first addresses (asserted for `huge_to`).

## Findings 2 and 3, notes 4 and 5: the mechanism in short

### Finding 2 (D-0060)

Every write keyed to an account begins its transaction with a no-op `UPDATE accounts SET id = id WHERE id = ?`, called `_claim`. This covers `store_fetched`, `add_draft`, `relabel`, `polled`, `add_reminder` and `update_message`.

- The claim takes SQLite's write lock. A concurrent removal either came first, so the write raises `AccountGone` and keeps nothing, or waits and then deletes what was written.
- `sealed_secret` raises `AccountGone` too.
- The background jobs (refresh, summary, draft, open) catch `AccountGone`, log at info, and end quietly. A draft returns `"draft": None`.

### Finding 3 (D-0061)

`remove_account(owner, id, release)` claims the account, lists its reminder watchers, and calls `release(watchers)` before deleting any row.

- `release` uses the new `muraqabah.Store.erase(owner, watcher_id)`, which deletes the watcher and its notices in one transaction.
- If `release` raises (OSError, `sqlite3.Error`, ValueError or RuntimeError), the whole erase rolls back. The account stays in place and the route answers the typed, retryable `503 erase_incomplete`.
- Making a reminder now happens inside the claimed transaction (`add_reminder(owner, found, make)`). A reminder made while its account is being removed either goes with the account or is never made.
- Notices already posted to the person's Muraqabah chat are ordinary chat messages. Only Mahw erases them, when the chat is deleted, so no new erase path into chats was added. This is documented in `docs/inbox.md`.

### Note 4

`_receipt(..., "attempt")` is written before `mail.send`, and the existing receipt is written after it with the outcome. Both are ordinary `inbox_send` receipts, so Sakk's chain format is unchanged.

### Note 5

`replyToNote(to, message)` in `features/inbox/logic.ts` produces the line. The send-confirm description in `pages/InboxPage.tsx` appends it when the reply goes to a Reply-To that is not the sender.

### Docs

`docs/inbox.md` covers bounded parsing, in-flight jobs, the erase order and `erase_incomplete`, notices, the two receipts and the Reply-To line. `docs/muraqabah.md` covers `Store.erase`.

## What was not done, and why

- **Bab's own mailbox is still unbounded.** `backend/gateway/mail.py:94` `parse()` is a plain `email.message_from_bytes` with only the 1 MB fetch cap. It reads every message sent to MIZAN's address, before the DMARC check, so the same shapes cost it seconds to minutes. This was outside the brief, which covered the Inbox only. Suggested follow-up: make it call `inbox.mail.parse` and add the same hostile-shape test.
- **No pre-scan before the parser.** Finding 1 asked for bounded parse cost, and this is done inside the parser (D-0058). A pre-scan would have to redo header folding and MIME boundaries itself, and could disagree with what the parser then reads. Cutting what the parser actually reads has no such gap.
- **Remove and relabel do not end quietly.** For a removed account they answer the typed `404 not_found` (`AccountGone`). They are a person's own near-instant clicks, so an answer is more useful than silence. Only background jobs end quietly.
- **Receipts are still best effort.** A receipt that cannot be written neither stops nor undoes a send, as before, and this is documented. The attempt receipt narrows the gap without changing the chain format, as note 4 asked.

## Gate outputs, in short

Python gates ran at `5b080c0`. `326939f..5b080c0` changes only `tests/test_inbox_mail.py`, so mypy and the frontend gates from `326939f` still hold.

- `ruff check backend/ tests/ scripts/`: All checks passed!
- `ruff format --check backend/ nlp/ tests/`: 629 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues found in 359 source files.
- `pytest -q -p no:cacheprovider tests/test_inbox*.py tests/test_muraqabah*.py tests/test_api_reference.py`: 155 passed in 51.78 s.
- The same with `MIZAN_DATA_DIR=/proc/mizan-nope`: 155 passed in 50.65 s.
- Frontend:
  - `npm run typecheck`: ok.
  - `npm run lint`: exit 0, oxlint 156 warnings against the cap of 162; colour ratchet 1526 of 1526 allowed.
  - `npm test`: 35 files, 264 tests passed.
- api_reference: no route changed. The generator wrote 416 routes, and `docs/api-reference.md` and `docs/openapi.json` are unchanged since the base.
- `forge precommit` over the whole branch diff, staged in a temporary detached worktree at `bf43324` and removed afterwards:
  - First run: refused by the secret scan on the fake Gmail-style ids in `tests/test_inbox_mail.py`.
  - Fixed in `5b080c0`.
  - Second run: `✓ staged changes pass (15 file(s), warn)`, exit 0.
  - The `5b080c0` commit itself also passed the commit hooks; no `--no-verify` was used anywhere.

Raw outputs are in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6b-fix/`:
- `lint_final.txt`, `pytest1_final.txt`, `pytest2_final.txt`, `precommit_final.txt`, `after_final.txt` (from `5b080c0`);
- `mypy.txt`, `vitest.txt`, `lint.txt`, `apiref.txt`;
- `before_more.txt`, `after_more.txt`, `after_timing.txt`.

## Worth remembering (for the main session to decide; learned in this session, none from memory)

- `forge precommit` gates only staged changes. To gate a branch that is already committed, check out its diff, staged, in a temporary detached worktree at the base, run it there, then remove the worktree.
- forge's secret scan flags high-entropy fake identifiers in tests, such as Gmail-style Message-IDs. Write test ids as words.
- Python's `email` package (policy.default) is about quadratic on some header shapes. Measured here:
  - From `"a" "a" ...`: 100 KB took 7.8 s and 200 KB took 45 s.
  - A 1 MB To took 54 s.
  - A 1 MB Content-Type with many params did not finish in 90 s.

  Any code that parses untrusted mail needs bounds inside the parser. `backend/gateway/mail.py` still does not have them.
