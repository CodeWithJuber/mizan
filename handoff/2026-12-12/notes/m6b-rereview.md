VERDICT: ALLOW

Head 5b080c0 vs bf43324. Tests: 175 passed (inbox, muraqabah, sakk). With MIZAN_DATA_DIR=/proc/mizan-nope: 174 passed, 1 failed
(tests/test_sakk.py:250 test_a_new_checkpoint_is_signed_when_a_chain_moves, FileNotFoundError creating the dir; that file is untouched by the diff, so it does not set its own dir: not caused by this change).
Vitest not run: frontend/node_modules does not exist. I read the frontend diff instead (replyToNote, InboxPage.tsx).

## 1. Parse cost (was blocking): FIXED
- Poll path uses the new parser: mail.py:29 no longer imports gateway parse; `parse` is defined at mail.py:~200; callers summary_of (mail.py:270 area), text_of, and the open-by-uid check (:468) all resolve to it; fetch_new calls summary_of (:402-416). No other parse in backend/inbox.
- Caps sit inside the parser: `_Policy.header_source_parse` cuts a field as it is collected (before any grammar), `_Part.set_raw` bounds field count/chars, MIME budget, depth and part count (opaque via get_content_type), feed stops at `budget.full`.
- Probes (probes2/shapes.py, ~110 shapes, summary_of + text_of, each in its own process, all clamped to 1 MB). Old probes: from_quote 43 s -> 0.05 s; nested_multipart 5 s -> 0.19 s; refs 22 s -> 0.12 s.
  Each header at its cap with worst shape (quoted runs, `<`, `(`, groups, encoded words b/q/bad/unknown charset, comments): max 0.26 s (To 16 KB `"a" `).
  Header floods: 150k fields 0.18 s; 300k folded lines in one field 0.09-0.17 s; 200 x From 4 KB 0.05 s.
  MIME: 8 parts x 4 KB Content-Type (dup params, RFC 2231, quoted, encoded) 0.10-0.44 s (dearest: 8x4k duplicate params 0.44 s); 256 parts x 100 params 0.55 s; 256 parts 3.5 KB bodies 0.05 s; 256 nested alternatives 0.04 s; 256/30 message/rfc822 parts 0.01-0.03 s; rfc822 nested 30,000 deep 0.02 s; multipart nested 5000 / depth 16 with 800 KB body 0.03-0.48 s; 1 MB of boundary-like lines 0.15 s; base64/QP/uu/utf-7/iso-2022 bodies <= 0.11 s.
  HTML (gateway.content, outside the diff): `<a `, `<!--`, `&#`, CDATA, script, attr, decl, PI all <= 0.13 s; 1 MB of `<` is the worst: 0.67 s summary / 0.52 s text.
- WORST REACHED: 0.67 s per message (html `<` x 1 MB); parse-only worst 0.55 s. 50 such messages ~ 35 s per poll, under FETCH_SECONDS 90. Bounded, and linear in size within caps.
- Real mail kept whole: test_an_ordinary_long_message_keeps_its_fields passes.

## 2. Writes after remove_account: FIXED
- accounts._claim (accounts.py:128) is a no-op UPDATE as the first statement of the transaction; it takes SQLite's write lock, so removal either finished (0 rows -> AccountGone) or waits and then deletes what was written. Used by: store_fetched, polled, relabel, add_draft, add_reminder, remove_account itself.
- Remaining writers are UPDATE/DELETE keyed by row id with no insert (update_message (rowcount 0 -> AccountGone), edit_draft, claim_draft, finish_draft, settle_stale, set_poll), so they cannot create rows after removal. Only INSERT sites: add_account, store_fetched, relabel (labels), add_draft, add_reminder; all but add_account are claimed. No other files/stores written by inbox (grep: no write_text/put; only Sakk record).
- Executed after removal: store_fetched, add_draft, relabel, polled, update_message each refuse with AccountGone; messages() and drafts() are empty.
- Lock order: remove holds _lock -> inbox write lock -> muraqabah lock; add_reminder holds inbox write lock -> muraqabah lock; muraqabah never calls inbox. No inversion. A long release only makes a competing claim hit the 10 s busy timeout (store_unavailable, nothing written).
- service._refresh/_open/summarize/draft/_send handle AccountGone quietly (_gone, _finish).

## 3. Reminders: FIXED
- remove_account runs `release` (Store.erase: notices then watcher, one transaction per watcher) inside the account-holding transaction; failure -> InboxError erase_incomplete (503), rollback, account intact; retry safe (erase of an already-removed watcher is False/harmless). Tests: test_an_erase_that_cannot_remove_a_reminder_removes_nothing, test_muraqabah.py:250-255.
- docs/inbox.md now states a notice already posted to the Muraqabah chat stays as an ordinary chat message: accurate. docs/muraqabah.md consistent.

## 4/5. Receipt and Reply-To: OK
- service.py:~480 writes outcome "attempt" before mail.send, then the outcome receipt. Same kind `inbox_send`, same fields, only a new `outcome` string value; sakk.py/verify_sakk.py unchanged (no format or verification change; test_sakk passes). Test asserts attempt precedes SMTP and sorted outcomes == [attempt, sent].
- replyToNote (logic.ts) shows "Replies go to X, not the sender Y" only when Reply-To differs from sender and equals the draft's recipient; spec covers it. Server `confirm_to` check unchanged.

## Regressions: none found
net.py (TLS, pinning, ports, STARTTLS) and read-only IMAP commands untouched by the diff; send route/click requirement, sealed credentials, Amanah fencing and owner checks unchanged.

## Minor (non-blocking)
- accounts.py add_reminder: `make()` creates the Muraqabah watcher inside the inbox transaction; if the following INSERT INTO reminders (or commit) fails with sqlite3.Error, the inbox rolls back but the watcher stays, with no reminders row pointing at it, so a later account erase will not find it. Low probability; fix by deleting the watcher in an except.
- Erased subjects remain in free pages of muraqabah.db (no secure_delete/VACUUM there); docs claim secure_delete only for the Inbox file, so not a doc error.
- A muraqabah watcher firing at the instant of erase could post a notice after Store.erase; theoretical.

What would flip to BLOCK: any parse shape above ~10 s (none found; worst 0.67 s) or a write that creates rows after removal (none found).
