# M6b Inbox: fix the independent review's findings

**Where you work.**
- Worktree `/home/user/wt/mizan-inbox`, branch `ccr-7b6d230e-z77qst-inbox`, head `bf43324`.
- Do NOT merge main, push, or open a PR: the lead does those.
- Never run `forge doctor --fix` or `forge sync`.
- Do no web search and no Context7.
- Never use `--no-verify`, `core.hooksPath` tricks or `FORGE_COMMIT_GATE=0`.
- If the same check fails twice for the same reason, stop and report.

**Read first.**
- The review: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6b-review.md`.
- Its probes: `.../scratchpad/m6b-probes/scale.py` (the timing harness), `mime1.py` and `mime.py`.
- The original spec: `.../scratchpad/m6b-brief.md`.
- The builder's report: `.../scratchpad/m6b-report.md`.

**Method.** Test first for each fix: write the failing test, show it fail, fix the code, show it pass. Make one commit per finding (conventional commit, e.g. `fix(inbox): …`), each ending with these two lines:

```
Co-Authored-By: (attribution trailer)
Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
```

## 1. Blocking: bound what a hostile message costs to parse (`backend/inbox/mail.py`)

**The problem.** Python's email parser is quadratic on some header shapes. Each of these takes seconds to minutes inside the 1 MB message cap:
- `From: "a" "a" …`
- a header of `<` repeated
- a long `References`
- a nested `Reply-To`
- 8,000-deep multipart nesting

The `Deadline` only closes sockets; it cannot interrupt a pure-Python parse.

**The fix: bound the input before `email` parses it**, so the cost is small whatever the message holds.
- Cap the size of each header field, folded continuation lines included. For example, drop or truncate any field over about 8 KB, and say in a comment why.
- Cap the number of header fields and the total header block, at the message's top level and at each part.
- Cap the MIME nesting depth and the number of parts walked.
- Pick limits that keep a real mail whole: a long `References` chain of a few hundred ids, or a few hundred recipients, must still parse. Put each limit in one named constant, with the reason.

**What a bounded message keeps.** A field that was cut still yields what it can. A header that is dropped leaves its field empty, and the message is still listed rather than failing the whole poll.

**Tests.** Add regression tests for each hostile shape above at the size the review used, or at the 1 MB cap. Each asserts that `summary_of` (or the entry point the poll uses) finishes within a generous wall-clock bound, for example under 2 s, and still returns a summary. Also add a test that an ordinary message with a long but legal `References` and many recipients keeps its fields.

## 2. Should-fix: deleting an account while it is in use must leave nothing behind

**The problem.**
- `backend/inbox/service.py:132-150` (`_remove_account`) ignores `_busy`.
- `accounts.py:292` (`store_fetched`) and `:349` (`add_draft`) do not check that the account still exists, and nor does any other write keyed by the account, such as `update_message` or a summary write.
- So a refresh, summary or draft in flight when the account is deleted re-inserts rows that can then never be deleted.

**The fix.** Every write keyed by an account refuses, inside the same transaction, when the account row is gone. The in-flight job then ends quietly: logged, with no error shown to anyone.

**Test.** Write the review's repro as a test: add an account, call `remove_account`, then `store_fetched` and `add_draft` for the same id. Nothing is stored, and `messages(owner)` is empty.

## 3. Should-fix (small): erasing an account erases its reminders

**The problem.** `service.py:134-142` deletes the account's rows first, then removes its watchers. If a watcher removal raises, it is only logged, and the watcher `Email: <subject>` stays.

**The fix.**
- Remove the reminders' watchers before the account's rows.
- If one cannot be removed, the erase fails with a typed error the person can retry. Leave the account in place, so nothing is half-erased, and say so in `docs/inbox.md`.
- A reminder that has already fired left a notice in the person's Muraqabah chat. If Muraqabah keeps notices so they can be found by their watcher or reminder, delete them too. Otherwise state plainly in `docs/inbox.md` that a fired reminder's notice is an ordinary message in the Muraqabah chat, deleted like any chat message.
- Do not invent a new erase path into chats.

**Tests:** cover the failure case and the happy path.

## Notes 4 and 5 (do only if small and safe; otherwise say so in your report)

- **Note 4.** The Sakk receipt is written after the SMTP send. If a receipt can first record the attempt and then the outcome without changing Sakk's chain format, do it, with a test. Otherwise leave it, and add a line to `docs/inbox.md` saying what happens when the receipt write fails.
- **Note 5.** When the draft's recipient comes from `Reply-To` and differs from `From`, add a short line to the send confirmation dialog: "Replies go to <reply-to>, not the sender <from>". Frontend, with a Vitest case.

## Gates before you finish (show each command's output)

- `ruff check backend/ tests/ scripts/`
- `ruff format --check backend/ nlp/ tests/`
- `PYTHONPATH=backend:. mypy backend/`
- `python3 -m pytest -q -p no:cacheprovider tests/test_inbox*.py tests/test_muraqabah*.py tests/test_api_reference.py`, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`
- If you touched the frontend, in `frontend/`: `npm run typecheck && npm run lint && npm test`
- `PYTHONPATH=backend:. python3 scripts/api_reference.py`, if any route changed
- `forge precommit`
- Record each non-obvious choice with `forge decide "<decision> — <reason>"`. Its numbers will be renumbered when this branch merges, which is fine.

## Report

Write `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6b-fix-report.md`. It holds:
- for each finding: the commit SHA, the test name, and before/after timings for finding 1;
- the limits you chose and why;
- what you did not do, and why;
- the gate outputs, in short.

Then reply with the path and a 5-line summary.
