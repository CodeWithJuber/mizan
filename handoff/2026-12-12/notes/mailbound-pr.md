## What and why

MIZAN's own mailbox (Bab email, `backend/gateway/mail.py`) parsed every message with Python's `email` package and no limits. Anyone can send the mailbox a message, and the package is quadratic on some shapes. The Inbox (#61) already measured this and reads mail with a bounded parser; the mailbox did not.

**Before this change,** at the 1 MB the mailbox reads, each of these took more than 2 s to handle:
- a `From` of `"a" "a" …`;
- a long `References`;
- thousands of parts;
- deeply nested multiparts.

Deeply nested `message/rfc822` parts failed with a `RecursionError`. The Inbox measured 16 s to over 90 s on such shapes.

**The change:**
- **One parser, now shared.** The Inbox's bounded parse moves from `inbox/mail.py` to `backend/gateway/mime.py`, unchanged. The mailbox and the Inbox both read with it. It has to live in `gateway`, because `inbox/mail.py` already imports from `gateway/mail.py`, and the reverse import would be a cycle.
- **What the parser now records.** `mime.unread(message)` names the header fields it did not read whole: a later copy of a field held once, or the end of a field cut at its limit.
- **What the mailbox does with it.** `authenticated_sender` refuses a message whose `From` came twice or was cut. Before, a `From` naming two addresses was already refused. The bounded parse keeps only the first copy of `From`, and cuts a long one back to whole addresses. Without this check, `From: owner@…` followed by a second `From: other@…` (or by 4 KB of junk) would have been read as the owner alone. The part not read could name someone else, so such mail is not taken as anyone's.

The rest of the mailbox's rules are unchanged: the topmost `Authentication-Results` carrying our server's name must say `dmarc=pass` for the `From` domain; automatic mail is never answered; held actions are never allowed by mail.

## How it was checked

**Tests written first** (`tests/test_bab_mail.py`):
- `test_a_hostile_message_is_handled_in_bounded_time`, 6 shapes, from a linked, proven sender:
  - Before the fix, all 6 failed: 5 took more than 2 s, and 1 raised a RecursionError.
  - After the fix, all 6 are handled within 2 s. The sender is still answered, except when the `From` itself was cut, which proves no one.
- `test_the_parse_opens_at_most_the_inboxs_number_of_parts`: at most 256 parts are opened, and feeding stops within one 4 KB chunk.
- `test_a_repeated_or_cut_from_proves_no_one`: passes on the old, unbounded parse. With the bounded parse but without the `unread` check, it fails. It guards the regression the move alone would bring in.

**Inbox test:** `test_an_ordinary_long_message_keeps_its_fields` compared the bounded parse against `gateway.mail.parse`, which is now bounded too. It now compares against the standard library's own parse.

**Checks on the tree merged with main:**
- `ruff check backend/ tests/ scripts/` and `ruff format --check backend/ nlp/ tests/` (648 files) both pass.
- `PYTHONPATH=backend:. mypy backend/` finds no issues in 372 files.
- pytest on the Bab, Inbox, Calendar, Muraqabah and API reference suites (`-n 2`): 317 passed and 1 skipped, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
- `forge precommit` over the branch's diff passes, and so does `forge verify --base origin/main`.
- The generic-rule secret scan over the range finds nothing.

## Checklist

- [x] The tests, lint and typecheck pass locally.
- [x] A change in behaviour updates its document under `docs/`: `bab.md` (Email: read within bounds) and `inbox.md` (where the parser lives).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] No new third-party code or data.
- [x] I have signed the CLA.
- [x] If an AI tool wrote part of this, the description says which: written with Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
