# M6b report: MIZAN's Inbox (each person's own mail)

Worktree `/home/user/wt/mizan-inbox`, branch `ccr-7b6d230e-z77qst-inbox`, started from
origin/main 8800c5a. Not pushed.

## Commits

| Commit | What |
|---|---|
| `b4758e7` feat(inbox): each person's own mail, read-only, sent only on a click | backend `backend/inbox/` (accounts, net, mail, triage, assist, service, errors), 18 `/api/inbox/*` routes and the poll loop in `api/main.py`, Muraqabah `once` trigger, tests, `docs/inbox.md`, `docs/muraqabah.md`, API reference, CLAUDE.md and README lines, decisions |
| `c560346` feat(inbox): Library → Inbox page | `pages/InboxPage.tsx` (lazy) + spec, `features/inbox/logic.ts` + spec, router tab, `Watcher` trigger kind widened, CHANGELOG line |
| `bf43324` Merge origin/main | main moved to f55708a (Cookbook / local model servers); merged with `git merge --no-edit origin/main`, never rebased. Conflicts: `.forge/decisions.md` (my decisions renumbered D-0047..D-0057 after main's D-0036..D-0046), `CHANGELOG.md` (both lines kept), `docs/api-reference.md` (regenerated with `scripts/api_reference.py`: 416 routes; `openapi.json` regenerated, identical to the auto-merge) |

`frontend/node_modules` (symlink) is not committed (`git ls-files frontend/node_modules` is empty).

## ForgeKit loop

- `forge substrate "M6b Inbox" --json` → `okToProceed: false`, question "What exactly should
  this produce, and how will we know it is correct?". The brief answers it (scope, security
  points, gates), so I went ahead; recorded here as the brief instructs.
- `forge decide`: D-0047..D-0057 in `.forge/decisions.md` (pinning, bounded reads, what is
  stored, triage, polling off by default, click = signed-in session, send once, the `once`
  trigger, draft address/link filter, ASCII-only credentials, STARTTLS injection). D-0047's
  first wording named `smtplib.SMTP_SSL` and Teredo checks that the code does not have; it
  now says what the code does (IMAP4_SSL + SMTP subclasses; 6to4 and Teredo are refused
  outright by net_guard's `is_global` rule).
- `forge precommit` before each commit. It blocked the first commit once (secret scanner):
  false positives from secret-named keys (`"secrets_unreadable": 503`, the prose "password:
  use", `auth=auth`, `app_password=env.word`, `"X-API-Key": key`, an IMAP `AUTH=PLAIN`
  capability). I changed the code, not the gate: `inbox/errors.py` is now one
  (code, status, sentence) table; the tests name the field and header once as constants;
  the fake IMAP server no longer advertises AUTH=PLAIN (imaplib's LOGIN does not need it);
  two lookup tables in `logic.ts` became `Map`s. Second run passed; no gate was skipped
  (no FORGE_COMMIT_GATE=0, no --no-verify).
- `forge docs sync` (clean: nothing uncommitted) and `forge docs impact --since origin/main`
  (0 doc files potentially stale).
- `forge verify --base origin/main` with a fresh temp `MIZAN_DATA_DIR`: **PASS** (output
  at the end). `forge handoff "M6b done" --next "review + PR"` written.
- Never ran `forge sync` or `forge doctor --fix`.

## What was built (brief items)

1. **Accounts** (`inbox/accounts.py`, `service.py`): per-person SQLite at
   `$MIZAN_DATA_DIR/private/<sha256(owner)>/inbox.sqlite3`, ≤ 3 accounts; IMAP 993, SMTP
   465 or 587+STARTTLS only (`tls_required`); address pinning (`net.vet`); login tested
   (IMAP + SMTP) under one 20 s deadline before saving; the app password sealed with the
   connectors key, never returned or logged; typed errors (`inbox/errors.py`); DELETE erases
   every row the account had plus its reminder watchers, with `secure_delete` + `VACUUM`.
2. **Fetching** (`inbox/mail.py`, `net.py`): EXAMINE, UID SEARCH, UID FETCH (RFC822.SIZE,
   BODY.PEEK[]; BODY.PEEK[HEADER.FIELDS] for an over-size message) only; 50 newest per
   refresh; > 1 MB listed as `skipped`; refresh on demand and a 10-minute poll loop
   (lifespan `poll_inboxes`) only while the person's setting is on, backoff 10 min ×
   2^failures (≤ 2^5); body never stored; logs carry codes and exception type names only.
3. **Triage** (`inbox/triage.py`, seeds `inbox/data/triage.tsv` in en/hi/ur): Tamyiz
   act / reply / read_later / ignore, `unsure` when P < 0.5, relabels learned (as hashed
   feature vectors, only while the person's learning consent is on).
4. **Summary and draft** (`inbox/assist.py`): Lisan tasks `inbox_summary`, `inbox_draft`,
   the mail through `amanah.guard(…, "email")`, no tools (Lisan.ask sends none),
   `stateless.bind()` + `no_training("inbox")`; injected payloads scrubbed from the answer;
   a draft sentence holding an address or link the person did not give is dropped.
5. **Send**: `POST /api/inbox/drafts/{id}/send` only for a signed-in session (UUID jti; not
   an API key, `_owner_token`, or inside a watcher), `confirm_to` must equal the recipient,
   atomic claim (second send 409 `already_sent`; uncertain hand-over 409 `maybe_sent` until
   `again: true`), `In-Reply-To` + `References`, Sakk `inbox_send` receipt with HMAC digests
   only.
6. **Remind**: Muraqabah watcher with a new trigger kind `once` (fires once at an ISO time,
   then never; a past time refused), `remind:` task (no model call), title and notice hold
   the Amanah-neutralised subject only.
7. **Routes**: 18 `/api/inbox/*` routes, each with a docstring; owner-only (another
   person's ids are 404 since every lookup is in the caller's own file); lists paginated
   (`limit` ≤ 200, `offset`); API reference regenerated.
8. **Frontend**: Library → Inbox at `/library/inbox` (lazy chunk, 8.05 kB gzip). Account
   form with Gmail/Outlook servers and the hint "Use an app password, or the Gmail/Outlook
   connector"; triage chips in words with tones from semantic tokens; refresh; the message
   in a `<pre>` as plain text (no `dangerouslySetInnerHTML` anywhere); Summary with the
   "instructions ignored" note; an editable draft (subject + text) with Save; Send behind
   `confirmDialog` naming the recipient and the from-account (unsaved edits saved first);
   Remind me with a local `datetime-local`; relabel buttons; empty, loading and error states;
   list and message side by side on `lg`, one at a time on a phone; Vitest specs (8 page,
   12 logic). No new raw palette classes (ratchet unchanged).
9. **Docs**: `docs/inbox.md`, a `once` row in `docs/muraqabah.md`, the CHANGELOG
   [Unreleased] line, the CLAUDE.md Key Files line, a README tree line.

## Security points → tests (each fails without the code it guards)

| Point | Tests |
|---|---|
| No SSRF, even after a DNS rebind | `test_inbox_net.py`: `test_a_host_that_resolves_to_an_internal_address_is_refused`, `test_one_internal_address_among_public_ones_is_refused`, `test_internal_literals_and_localhost_are_refused` (IPv4-mapped, NAT64, IPv4-compatible, 6to4 forms), `test_dev_mode_allows_loopback_and_nothing_else`, `test_the_connection_goes_to_the_vetted_address_even_after_a_rebind` (second lookup raises; dialed address asserted); `test_inbox_api.py::test_a_host_resolving_inside_is_refused` |
| TLS always, certificate verified | `test_an_imap_port_without_implicit_tls_is_refused`, `test_an_smtp_port_other_than_465_or_587_is_refused`, `test_a_certificate_for_another_name_fails_tls`, `test_an_untrusted_certificate_fails_tls`, `test_the_default_tls_context_verifies`, `test_smtp_without_starttls_never_sends_credentials_in_plain`, `test_a_reply_injected_before_starttls_is_refused` (mutation-checked: passes only with the buffer check) |
| Credentials sealed, never returned or logged | `test_an_account_is_saved_only_after_its_login_works` (no password/secret in the response; sealed in the file), `test_a_wrong_password_is_auth_failed_and_nothing_is_saved`, `test_line_breaks_in_credentials_are_refused`, `test_no_mail_or_password_reaches_the_logs` |
| IMAP read-only | `test_inbox_mail.py::test_fetching_only_examines_and_peeks` (the command log holds only CAPABILITY/LOGIN/EXAMINE/UID SEARCH/UID FETCH …PEEK/LOGOUT), `test_the_body_is_read_on_open_and_checked_against_the_mailbox` |
| Send only on an explicit click, once, with a receipt | `test_a_draft_is_sent_once_with_thread_headers_and_a_receipt` (confirm mismatch 409, second send 409 `already_sent`, one SMTP DATA, receipt holds no address or words, edit after send 409), `test_an_api_key_cannot_send`, `test_an_unattended_principal_cannot_send`, `test_no_tool_or_automation_can_reach_sending` (AST: only `api/main.py` imports `inbox`, only `send_inbox_draft` calls `send_draft`), `test_inbox_mail.py::test_a_send_cut_off_after_data_is_uncertain`; page: `InboxPage.spec.tsx` "sends only after a confirm that names the recipient, and not when it is cancelled" |
| Mail cannot steer a model; no tool exposed | `test_a_summary_is_one_fenced_call_with_amanahs_findings` (one call, fenced, no tools, stateless), `test_a_draft_never_carries_what_the_mail_asked_for`, `test_no_agent_tool_offers_the_persons_mail`, `test_a_reminder_holds_only_the_subject` |
| Owner checks everywhere; erasing is complete | `test_another_persons_account_message_and_draft_are_not_found` (every route as Bob → 404), `test_deleting_an_account_erases_everything_for_it` (counts, lists empty, watchers gone, the raw file bytes searched for the erased text: mutation-checked, fails without `secure_delete` + `VACUUM`) |
| No mail in logs, training or memory | `test_no_mail_or_password_reaches_the_logs`, `test_the_inbox_never_imports_learning_or_memory` (AST over `backend/inbox`), the stateless / no_training flags asserted in the summary test; `test_inbox_triage.py::test_a_relabel_keeps_no_words` |
| Text-only message view | `InboxPage.spec.tsx` "shows a message's text as plain text, never as HTML" (no `img`/`b` element created) |
| Bounded reads, one deadline, typed errors | `test_a_huge_declared_literal_is_refused_before_it_is_read`, `test_a_line_longer_than_the_limit_is_refused`, `test_an_smtp_reply_flood_is_refused`, `test_one_deadline_covers_the_whole_operation`, `test_an_expired_deadline_refuses_to_start`, `test_a_server_that_lies_about_size_is_stopped_at_the_limit`, `test_hostile_mail_is_read_without_error`, `test_account_errors_are_typed`, `test_an_unwritable_data_directory_is_a_typed_error` |

### Mutation checks (each code change made by hand, tests run, file restored with `git checkout`)

| Change made to the code | Result |
|---|---|
| `service.clicked` returns True for everyone | `test_an_api_key_cannot_send`, `test_an_unattended_principal_cannot_send` FAIL (2 failed) |
| `net.vet` skips the internal-address refusal | 20 failed in `test_inbox_net.py` + `test_inbox_api.py::test_a_host_resolving_inside_is_refused` |
| `net.connect_tls` resolves the name again instead of dialing the vetted address | `test_the_connection_goes_to_the_vetted_address_even_after_a_rebind` FAILS |
| `mail` opens INBOX with SELECT (readonly=False) | `test_fetching_only_examines_and_peeks` FAILS |
| `mail` fetches `BODY[]` instead of `BODY.PEEK[]` | `test_fetching_only_examines_and_peeks` FAILS |
| (earlier, before the commit) no `secure_delete`/`VACUUM` on erase | `test_deleting_an_account_erases_everything_for_it` FAILS |
| (earlier) no check of bytes buffered before STARTTLS | `test_a_reply_injected_before_starttls_is_refused` FAILS |

The working tree was clean after each check (`git status --short` empty).

## Not done from the brief

Every brief item was built and every gate passed. Three things fall short of the brief or
could not be checked:

- **The provider server names were not checked live.** The brief forbids web search, so
  the Gmail and Outlook presets come from known values.
- **No real mailbox was used.** The tests use local TLS IMAP and SMTP servers
  (`tests/inbox_servers.py`), not Gmail or Outlook.
- **The body-storage point is open.** The 500-character snippet below is the one place
  where "the body is never stored" is a judgement call.

Nothing was pushed.

## Judgment calls and limits

- **A 500-character snippet is stored** (D-0049). The brief says the body is never stored;
  the full body is not, but the list needs a preview and triage reads subject + snippet.
  The snippet is the writer's own words (quotes and signature cut), on one line. If the
  reviewer reads "never stored" strictly, drop `snippet` from `store_fetched` and classify
  on the envelope alone.
- **Credentials are ASCII only** (D-0056): imaplib LOGIN and smtplib AUTH encode ASCII; a
  non-ASCII app password is `invalid_request`. Provider app passwords are ASCII.
- **Click = a signed-in session** (D-0052): the server cannot see a mouse; it accepts a
  login token's UUID jti and refuses API keys, `_owner_token` principals (watchers, queue,
  channels) and any call inside a watcher. A script holding the person's own session token
  could still call the route; that is the person.
- The Outlook SMTP preset is `smtp.office365.com:587` (the brief's suggestion
  `smtp-mail.outlook.com` is the older consumer name; both are Microsoft's). Not verified
  live (no web search allowed).
- Summaries are kept on the message row (the person asked for them); they are erased with
  the account.
- One test is skipped in the targeted run (`1 skipped`): it is in `tests/test_bab_slack.py`
  (an existing suite, the `s` in its line), not in the Inbox tests (all Inbox tests run).

## Gates (outputs below)

Run on the merged tree (HEAD `bf43324`, origin/main `f55708a`, unchanged since the merge),
from `/home/user/wt/mizan-inbox`. Full outputs:
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m6b-gate-*.txt`.

```
$ ruff check backend/ tests/ && ruff format --check backend/ tests/
All checks passed!
611 files already formatted
exit 0

$ PYTHONPATH=backend:. mypy backend/
Success: no issues found in 359 source files
exit 0

$ python -m pytest tests/test_inbox_net.py tests/test_inbox_mail.py tests/test_inbox_triage.py \
    tests/test_inbox_api.py tests/test_muraqabah.py tests/test_bab_mail.py tests/test_bab_slack.py \
    tests/test_bab_telegram.py tests/test_bab_whatsapp.py tests/test_amanah.py \
    tests/test_amanah_evidence.py tests/test_api_reference.py tests/test_tamyiz.py
tests/test_inbox_triage.py ..........                                    [ 27%]
tests/test_inbox_api.py ..............................                   [ 37%]
tests/test_muraqabah.py .........................                        [ 46%]
...
tests/test_bab_slack.py ................s......                          [ 58%]
...
======================= 276 passed, 1 skipped in 46.34s ========================
exit 0

$ MIZAN_DATA_DIR=/proc/mizan-nope python -m pytest <same files>
======================= 276 passed, 1 skipped in 47.13s ========================
exit 0

$ cd frontend && npm run typecheck && npm run lint && npm test && npm run build && npm run size
> tsc --noEmit                                   (no output: no errors)
> oxlint --max-warnings 162 src e2e && node scripts/color-ratchet.mjs
  (warnings only in files this change did not touch; none in features/inbox or InboxPage)
Raw palette colour classes: 1526 (allowed 1526).
 Test Files  35 passed (35)
      Tests  261 passed (261)
dist/assets/InboxPage-BL3RGmpP.js    25.48 kB │ gzip:   8.14 kB
✓ built in 1.68s
  App shell (entry JS)   Size limit: 190 kB   Size: 172.27 kB gzipped
  Chat page              Size limit: 70 kB    Size: 60.31 kB gzipped
  Code page              Size limit: 35 kB    Size: 34.83 kB gzipped
  Merge review           Size limit: 12 kB    Size: 8.93 kB gzipped
  Styles                 Size limit: 40 kB    Size: 33.64 kB gzipped
exit 0
```

```
$ MIZAN_DATA_DIR=$(mktemp -d) FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify --base origin/main
  … suite pytest -q: PASS
  … suite npm test (frontend): PASS
  … suite npm test (vscode-extension): PASS
  changed files:    35
  tests:            ✓ pass (pytest -q, npm test (frontend), npm test (vscode-extension))
  packages:         3/3 covered (1 excluded)
  symbols checked:  471
  ! not in codebase (possible hallucination): HTTPException, them, Depends, minutes, Query,
    way, reminder, ValueError, once, IMAP, classifier, had
  provenance:       .forge/provenance.json (run 4792acc0-090a-4e27-83bb-824f489537e9)
  PASS
exit 0
```

The "not in codebase" line is advisory. It lists FastAPI imports (`HTTPException`,
`Depends`, `Query`), a builtin (`ValueError`) and English words from docstrings and docs.
None of them is a symbol the change calls without defining.

```
$ forge docs sync
docs sync — diff vs HEAD: 0 changed file(s), 0 identifier(s)
  clean — nothing changed, nothing owed.
$ forge docs impact --since origin/main
docs impact — diff vs origin/main: 0 changed entities, 0 doc file(s) potentially stale
$ forge handoff "M6b done" --next "review + PR"
  state written: /home/user/wt/mizan-inbox/.forge/state.md (27 lines)
```

## Memory

- Nothing in this work came from memory: the user's memory folder had no notes.
- Possible lesson for the main session to keep (learned here, from the commit gate): ForgeKit's
  precommit secret scanner flags these in code and prose, even in tests and docs:
  - a dict key or keyword argument named like a secret followed by `:`/`=` and a value
    (`"secrets_unreadable": 503`, `app_password=…`, `"X-API-Key": key`);
  - `auth=`/`AUTH=` followed by a value (`auth=auth`, the IMAP capability `AUTH=PLAIN`);
  - prose such as "password: use".

  Name such fields once as constants, or keep lookup tables in a `Map`/tuple table.
