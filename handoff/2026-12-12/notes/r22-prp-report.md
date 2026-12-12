# R22 PR P: Phone calls and SMS (Twilio) — report

Status: done (2026-12-11). Worktree /home/user/wt/mizan-phone, branch ccr-7b6d230e-z77qst-phone
(from cc0f68b). Nothing pushed, no PR. Last SHA: 4b5ea1f.

## 1. Commits
- 86472c2 feat(phone): Twilio settings, REST client and webhook signature check
- a0f81b3 feat(phone): link your own phone by a texted 6-digit code
- 5b70135 feat(phone): send_sms, a text the person names, always asked first
- 4723712 feat(phone): answer texts from a linked phone, read as data
- d6679c7 feat(phone): place_call, a scripted call that says it is an AI first
- 6d5eb22 feat(phone): Settings → Phone page, chat approval card, docs
- f1c0220 docs(phone): list the phone in README, the always-asked actions and the outside services
- 918e3d3 test(phone): account deletion erases the person's phone data and no one else's
- 4b5ea1f docs(phone): name MIZAN_PUBLIC_URL in the administrator's steps

## 2. What a person can now do
- Administrator: turn on Settings → Developer → System settings → Phone (Twilio Account SID,
  auth token sealed, MIZAN's number or a Messaging Service, the prices paid per text part and
  per call minute, longest call, daily limit per person). `GET /api/phone` and the page name
  what is missing.
- Settings → Phone (`/settings/phone`, opened from the Phone card on Settings → Channels): set
  the name texts and calls carry ("- Name, sent with MIZAN. Reply STOP to opt out."); link
  their own phone by a texted 6-digit code (10 min, 5 tries), unlink it; keep contacts; see
  every text (link codes, texts, replies) and call MIZAN placed for them with status and cost,
  and each call's questions with the answers heard (with confidence; never recorded).
- In a chat: "text Mum: on my way home" → `send_sms`; "call the shop and ask if they are open
  on Friday" → `place_call`. Both are found through `mizan_discover_tools` (never pinned),
  always asked first in every mode (even after an "Always"), held when unattended. The card
  gives the number, every word with the signature, the parts and the price; for a call, the AI
  disclosure, the script, up to 3 questions, the longest minutes and the most it costs.
- Recipients only from the person's own words in that chat or their contacts; never
  emergency, premium-rate, shared-cost or MIZAN's own numbers or a phone that replied STOP;
  calls only 08:00–21:00 in the callee's time zone; no Quran/hadith read on a call.
- From their linked phone they can text MIZAN and get the answer by text. The text is read as
  data (Amanah-fenced), never chooses an action; every change it would lead to is held for
  the app (a sender number can be forged).
- Every text and call is admitted by Iqtisad before it is sent (`budget_exhausted`
  otherwise), charged once, refunded when Twilio refuses; a Sakk receipt of digests per action.
- Mahw of a chat erases its texts and calls; account deletion erases the person's phone data
  (hook for PR C in section 8).

## 3. Tests added (each failed first; how)
- `tests/test_phone_twilio.py` (31): settings, REST client on `httpx.MockTransport`,
  X-Twilio-Signature check, number rules. Written before the modules; collection failed first.
- `tests/test_phone_link.py` (18): link by code, code/number never in clear or in logs, five
  wrong codes, expiry, unlink, opted-out memory, invalid number 400. Step 2's tests were written
  after its code; proved by mutation (attempt limit raised → `test_five_wrong_codes_end_the_code`
  failed; refund removed → `test_a_text_twilio_refused_is_not_paid_for` failed; restored, pass).
  The two later behaviours (opted-out 409, invalid 400) failed first. New today:
  `test_account_deletion_erases_the_persons_phone_and_no_one_elses` (`store.erase` had no test):
  mutation (the `links` delete removed from `store.erase`) → failed on `store.linked("alice")`;
  restored → 18 passed.
- `tests/test_phone_sms.py` (26): send_sms gate, recipient only from own words (pasted, quoted,
  fenced set aside), card and preview, ALWAYS_ASK, routes (404/405 first), Mahw hook (KeyError
  first), the trace search finds a text Mahw missed.
- `tests/test_phone_inbound.py` (25): only signed inbound read, unlinked costs nothing,
  unproven approvals hold every change, never training; hybrid-mode tests prove a fenced text
  body never maps to a Tadbir recipe, with a control showing the same words unfenced do.
  Mutation: `unproven` forced False + the needs_approval line removed → 3 failed; restored, pass.
- `tests/test_phone_call.py` (38): TwiML (disclosure first, Say, Gather speech, no Record),
  quiet hours, scripture refused, admitted once and settled once, status-callback signatures; a
  hybrid-mode run through `agent.execute` sees place_call asked with the disclosure on the card.
  Collection failed first; mutations (quiet hours 3 fail, disclosure 2, once-only charge 1,
  ALWAYS_ASK 3, scripture 3) each failed; restored, pass.
- `frontend/src/features/phone/logic.spec.ts` (18, Vitest): first run failed (module missing);
  the daily-limit-0 expectation was seen failing before `usageLine` was fixed (0 = none allowed,
  as the backend's `within_daily` reads it).
- `frontend/e2e/phone.spec.ts` (2 tests × desktop + phone; axe on the page and on the chat's
  approval card): first run failed on both projects (a client-side length check disabled "Add
  contact"; fixed in the test). Mutation: the text cost hidden on the page → 2 failed on
  `$0.0083`; restored (diff with the backup clean) → 4 passed.

## 4. Every check (output tails)
- `ruff check backend/ tests/ scripts/` → `All checks passed!`
- `ruff format --check backend/ nlp/ tests/` → `667 files already formatted`
- `PYTHONPATH=backend:. mypy backend/` → first run: 1 error of mine
  (`backend/agents/base.py:1219: error: Returning Any from function declared to return
  "dict[Any, Any] | None" [no-any-return]`, the phone preview return); typed the local; rerun →
  `Success: no issues found in 382 source files`
- pytest, the 5 phone files → `137 passed in 17.83s` (before the erase test); the link file
  after it → `18 passed in 2.63s` (138 phone tests in all)
- pytest `tests/test_api_reference.py tests/test_dynamic_tool_catalog.py tests/test_chat_sse.py`
  → `141 passed in 59.16s`
- `MIZAN_DATA_DIR=/proc/mizan-nope`: those 3 + test_phone_sms + test_phone_inbound →
  `1 failed, 191 passed`; the failure is the known
  `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`
  (`FileNotFoundError: '/proc/mizan-nope'`); the other 3 phone files → `86 passed`
- `PYTHONPATH=backend:. python3 scripts/api_reference.py` → `454 routes written ...`, no diff;
  CLAUDE.md says "most of the 454 routes"
- frontend `npm run typecheck` → exit 0
- `npm run lint` → exit 0, no warning in phone files, `Raw palette colour classes: 1526 (allowed 1526).`
- `npx vitest run` → `Test Files 50 passed (50)`, `Tests 390 passed (390)`
- `npm run test:utils` → all pass, exit 0
- `npm run build` (build.lock) → `✓ built in 1.75s`; the PhonePage chunk is 5.7 kB gzipped (lazy)
- `npm run size` (build.lock) → every budget under its limit, exit 0
- Playwright `e2e/phone.spec.ts`, desktop + mobile, axe, ports 8784/4194 → `4 passed (16.5s)`
- `forge precommit` → `staged changes pass`, `"row": "clean", "findings": []` on every commit
- `forge docs sync --base cc0f68b` → flags every doc holding generic words (API, MIT …); the
  real stale spots fixed: README (feature, tree, docs table), docs/agentic-coding.md (the
  always-asked list), docs/architecture.md (outside services table)

## 5. Libraries picked
- No new dependency. Twilio REST 2010-04-01 over httpx (already used), the signature by
  HMAC-SHA1 from the standard library, TwiML with `xml.etree.ElementTree`, numbers with
  `phonenumbers` (already used by WhatsApp). Rejected: the official `twilio` 9.14.0 (MIT,
  released 2026-12-03): synchronous (requests) unless aiohttp + aiohttp-retry are added, pulls
  PyJWT and four more packages, for two endpoints and one HMAC (D-0087, checked 2026-12-09).
- Frontend: nothing new (TanStack Query, components/ui, `@axe-core/playwright` already present).

## 6. Decisions recorded (.forge/decisions.md)
- D-0087 Twilio over httpx + own signature check (not the twilio package)
- D-0088 calls never recorded in this version
- D-0089 recipient only from the person's own words; the signature with the name they set
- D-0090 inbound texts are fenced data; unproven approvals hold every change; never training
- D-0091 scripted calls: disclosure first, English voices, quiet hours refuse, admit the
  longest then settle once
- D-0092 the page lives at /settings/phone, reached from Settings → Channels (the settings
  menu is PR C's)

## 7. Security notes
- No credential-shaped literal in any commit: test SIDs, tokens and codes are built at run
  time (`secrets.token_hex`, joined parts); the commit gate passed every commit, never bypassed.
- Numbers sealed in the per-person file (`private/<sha256(owner)>/phone.sqlite3`,
  `secure_delete`); the shared index keeps keyed digests; link codes kept only as a keyed
  HMAC-SHA256; no number, code, token or text body in logs (tested with caplog); Sakk receipts
  hold digests only.
- Webhooks: X-Twilio-Signature over `MIZAN_PUBLIC_URL` + path (https only) with constant-time
  compare and the AccountSid matched; a failure is 403 with no detail. Each call's TwiML
  addresses carry a random reference and are checked per address.
- Outside text: an inbound text is `amanah.fence`d, never maps to a recipe or Athar replay, its
  run is `unproven` (every change and exfiltrating read held), `stateless.no_training`. A
  model-chosen send_sms/place_call cannot take its recipient from pasted, quoted or fenced text
  (D-0089).
- Money: admitted before send (`iqtisad.charge_fee`/`fee_fits`), refunded on Twilio refusal, a
  call settled once from CallDuration and never above what was admitted; daily limit per person.
- Known limits: `amanah.pasted` treats a quoted run as pasted only from 30 characters, so a
  short number inside a short quotation counts as the person's words; Fahm (PR F) still reads
  a fenced `run_code` request (the guard sits in base.py); Twilio's inbound receive fee is not
  charged to the person (the webhook carries no price).
- `.env.example` not edited (guard-protected); all settings are runtime settings.

## 8. Changes needed in files other PRs own (exact)
- PR C, `frontend/src/app/SettingsLayout.tsx`: in the person's settings menu list add
  `{ to: "/settings/phone", label: "Phone" }` after Channels (the route exists in router.tsx;
  today the page is reached from the Phone card on Settings → Channels).
- PR C, `backend/security/erasure.py` (account deletion; not on this branch): erase the
  person's phone data. Synchronous; raises `phone.store.Unavailable` when the disk fails:
  ```python
  from phone import store as phone_store
  phone_store.erase(owner_id)  # phone.sqlite3 + link, pending code, call index rows
  ```
  Covered by `tests/test_phone_link.py::test_account_deletion_erases_the_persons_phone_and_no_one_elses`.
- PR B, `frontend/src/utils/agentActivity.ts`:
  1. widen `ApprovalRequest["preview"]` to a union and keep phone previews in `parsePreview`
     (today it returns undefined for them: no `diff`/`path`). Keys exactly as the backend sends
     them: text (`phone/service.py text_preview`) `{kind: "phone_text", to, name, text,
     segments, encoding, cost_usd}`; call (`phone/calls.py preview`) `{kind: "phone_call", to,
     name, disclosure, script, questions: string[], language, max_minutes, minute_usd,
     max_cost_usd}`.
  2. labels: `send_sms: "Text someone"`, `place_call: "Call someone"` (ALLOWED_KINDS / toolLabel).
- PR B, `frontend/src/features/chat/RunTimeline.tsx` `ApprovalPrompt`: for a phone preview show
  rows To (`to` + name), the words (`whitespace-pre-wrap`, signature included) or the
  disclosure + script + numbered questions, and the cost; and hide "Always in this chat" for
  always-asked tools (`send_sms`, `place_call`, also `workspace_pull_request`,
  `calendar_add_event`, `todo_add`): the backend asks again anyway, so the button misleads.
  Today the card shows the backend's `reason` paragraph, which already names the number, every
  word and the price (asserted in e2e).
- PR F, `backend/tadbir/fahm.py`: read only the person's own words (outside `amanah.fence`
  blocks) when choosing a recipe, so a fenced inbound text cannot reach `run_code`; the guard
  in `agents/base.py` (unproven runs skip Tadbir) can stay as defence in depth.

## 9. Owner-only steps
1. A paid (upgraded) Twilio account: a trial account texts only verified numbers and adds a
   trial prefix.
2. Buy a number with SMS and Voice (or use a Messaging Service for texts).
3. Settings → Developer → System settings → Phone: `MIZAN_PHONE=on`, `TWILIO_ACCOUNT_SID`,
   `TWILIO_AUTH_TOKEN` (only in the settings' sealed field or the environment's secure form,
   never in chat or a committed file), `MIZAN_PHONE_NUMBER` or
   `MIZAN_PHONE_MESSAGING_SERVICE_SID`, `MIZAN_PHONE_SMS_USD`, `MIZAN_PHONE_CALL_MINUTE_USD`,
   optionally `MIZAN_PHONE_CALL_MAX_MINUTES` (5) and `MIZAN_PHONE_DAILY_LIMIT` (20).
4. `MIZAN_PUBLIC_URL` = the server's https address; in the Twilio Console set the number's
   "A message comes in" webhook (HTTP POST) to `<MIZAN_PUBLIC_URL>/api/public/twilio/sms`.
5. US: register the brand and campaign for A2P 10DLC before texting US numbers from a 10-digit
   long code; a toll-free number needs toll-free verification.
6. Other countries: check Twilio's per-country sender rules (registered alphanumeric senders,
   pre-registration, content and hour limits) before texting there.
7. Decide whether to turn it on for everyone (prices and the daily limit are server-wide).

## 10. Next (not built): live voice with ConversationRelay
- A live call's TwiML: `<Connect><ConversationRelay url="wss://<public>/api/public/twilio/relay/{ref}"
  welcomeGreeting="<the AI disclosure>" language=… /></Connect>`. Twilio does speech to text and
  text to speech and exchanges JSON over the WebSocket (setup, each caller prompt,
  interruptions, DTMF; MIZAN answers with text tokens and can end the call). Exact message
  shapes, voices and the per-minute price to be read from Twilio's docs when it is built.
- Gates: the WebSocket upgrade checked by X-Twilio-Signature for its address and the call's
  random reference; the callee's words are outside text (Amanah-fenced, never choose an
  action, never training); during a call MIZAN answers in words only, with no tools (or read
  tools only), Sidq on every reply before it is spoken, no Quran/hadith spoken.
- Money: admitted per minute plus a per-turn model budget (Iqtisad); the call ends when either
  runs out; settled from the status callback as today.
- Kept: the transcript per person (no audio), Mahw by chat, shown on Settings → Phone.
- Also next: other call languages with a voice per language; posting a call's answers into
  the chat that asked; recording only when both sides are told and the callee stays on (D-0088).

## 11. Review fixes (commit c52e80c, on 4b5ea1f)

Review: `review-p-report.md` (BLOCK, five should-fix, three notes). One commit:
`c52e80c fix(phone): deny by default on texts, seal the card, close abuse gaps`
(22 files, +1324/−98). Docs (`docs/phone.md`), CHANGELOG `[Unreleased]` (the PR's Phone
entry), CLAUDE.md's phone line and `.forge/decisions.md` (D-0093, D-0094; the stale parts of
D-0090/D-0091 replaced) in the same commit. No route added, so `docs/api-reference.md` and
`docs/openapi.json` are unchanged.

### What changed, per finding

1. **BLOCK, faked inbound text.** `backend/security/approvals.py`: `UNPROVEN_READS` =
   `mizan_discover_tools`, `recall_memory`, `query_knowledge`, `read_result`, `calendar_read`,
   `disambiguate_sense`. In a context with `unproven` (origin `sms`), `needs_approval` is true for
   every tool off that list, ahead of mode, "Always" and project allow rules. `agents/base.py`:
   `_mode_asks` consults it when unproven; the hold carries `_UNPROVEN_REASON` and the exact
   parameters (one card, as an unattended run). `memory/azm.py`: `record_from_run` refuses in an
   unproven run (belt and braces; it is also held). `api/main.py` `_bab_turn`: an unproven
   channel also binds `stateless.no_learning`. Reply path: `inbound.reply` sends only to the
   linked number (already so; now tested with a text naming another number, in hybrid mode).
2. **Card = send.** `phone/service.py`: `seal(prepared)` = SHA-256 of the canonical JSON of what
   the card shows (number, every word incl. signature, price); `as_shown` refuses a different
   seal with `changed_since_shown` (409). `gate.check` returns the seal; base.py's phone `_doubt`
   writes `shown_sha256` into the held parameters (any seal the model wrote is replaced); at
   Allow it re-prepares and, if the seal differs, re-holds a new card with the new values and
   sends nothing. `send_text`/`calls.place` check it again at the send.
3. **30-character rule.** `docs/phone.md` says exactly what the code does (a plain paste without
   quote marks, a short quote and a `Phone: …` line count as the person's words; the card is
   the guard). Tightened: `gate._LABELLED` removes any line part after `Output:`, `Result:`,
   `Page:`, `E-mail:`, `Message:`, `Review:`, `Text:`, `Document:`, `Content:`, `Article:`,
   `Transcript:`, `Comment:`, `Post:` whatever its length, so a number there is outside text.
   `Phone:` is deliberately not on the list (a person writes "Phone: +92…" for their own
   recipient).
4. **Mahw does not reset the limit.** Private `sends(at, kind)` table counts out/code/reply/call
   (no words, no number, pruned after 2 days); `used_today` reads it; `forget_chat` leaves it.
5. **Link codes.** Shared `codes_sent(digest, at)` (HMAC of the number); `start_link` refuses
   (`too_many_codes`, 429) at 3/hour or 5/day to one number across all accounts, and at 3/hour or
   5/day from one person, before `charge` (a refused request costs nothing).
6. **Replies are admitted and counted.** `inbound.admit(owner, admin=)` before the turn: daily
   limit (replies count, admins too), then Iqtisad `fits` for the longest reply (MAX_REPLY in
   segments × price); then counts the reply. Refused → no turn, no reply, and one notice a day
   in the person's SMS chat (`inbound.notice`, profile key `limit_notice`).
7. **Notes.** (a) `store.erase` also calls Bab's `unlink("sms", owner)` (raises `Unavailable`
   if it cannot). (b) Shared `owed(ref, owner, fee, reserved_usd, sid, due)` per unsettled call
   (no number, no words); `ended()` settles an erased call from it; `calls.sweep()` (minute loop
   in `api/main.py` lifespan) asks Twilio `GET Calls/{sid}.json` 10 min after the longest length,
   settles a terminal one, asks again 30 min later otherwise; `store.paid(ref)` deletes the row
   once so a retried report and the sweep never settle twice. (c) `twilio.Client` checks
   `AC` + 32 hex before any URL (`bad_account`, nothing sent), streams answers and stops at
   64 KB (`MAX_ANSWER`); `call_status` checks `CA` + 32 hex.

### Tests: before (backend at 4b5ea1f, new tests) and after

Before: backend stashed, the new tests run against 4b5ea1f's code (a one-line shim supplied
the missing `UNPROVEN_READS` name so collection did not stop): `test_phone_unproven` +
`test_phone_sms` + `test_phone_call` 36 failed / 79 passed; `test_phone_inbound` +
`test_phone_link` + `test_phone_twilio` 16 failed / 72 passed. Every failure is a new test;
the passes are guards of behaviour that was already right (mizan mode answers with no tool,
the reply goes only to the linked phone, the list holds only local reads, http_get/send_sms
held). Failing before, passing after:
- Finding 1: `test_a_forged_text_cannot_make_mizan_fetch_an_address_unasked` (probe p2),
  `test_a_forged_text_cannot_plant_a_decision` (probe p3),
  `test_in_a_text_started_turn_every_tool_off_the_short_list_waits[web_browse, web_search,
  shahid_read, record_decision, http_post, mcp__drive__search, read_file, workspace_read,
  skill_write, activate_skill, watch_create, todo_write, subtask, delegate_task,
  compact_context]`, `test_a_project_allow_rule_does_not_vouch_for_a_text`,
  `test_in_hybrid_mode_notes_in_a_web_query_never_leave`,
  `test_in_hybrid_mode_a_text_cannot_make_mizan_remember_or_decide`,
  `test_a_text_started_turn_learns_nothing`. Passing before and after (guards):
  `test_in_hybrid_mode_a_text_naming_another_number_texts_no_one`,
  `test_in_mizan_mode_a_text_gets_words_and_no_tool`, `test_the_answer_goes_only_to_the_linked_phone`,
  `test_only_local_reads_run_on_a_text_alone[*]`, the `http_get`/`send_sms` cases.
- Finding 2: `test_what_is_sent_is_what_the_held_card_showed[contact|name|price]`,
  `test_what_is_called_is_what_the_held_card_showed[contact|price]`,
  `test_a_change_while_the_person_decides_is_not_sent`, `test_a_seal_the_model_wrote_is_replaced_by_the_cards`.
- Finding 3: `test_a_number_in_a_short_labelled_block_is_never_texted[3 cases]`;
  `test_unmarked_outside_numbers_read_as_the_persons_and_the_card_shows_them` (the reviewer's
  short-quote/plain-paste/`Phone:` cases: documents that they reach the card) passes before and after.
- Finding 4: `test_erasing_a_chat_keeps_the_daily_count`.
- Finding 5: `test_no_more_than_three_codes_an_hour_reach_one_number_from_all_accounts`,
  `test_no_more_than_five_codes_a_day_reach_one_number`, `test_one_person_asks_for_at_most_three_codes_an_hour`.
- Finding 6: `test_replies_count_toward_the_daily_limit_and_past_it_texts_go_unanswered[user|admin]`,
  `test_no_turn_and_no_reply_when_the_money_is_gone` (was `test_no_reply_when_the_money_is_gone`:
  made stricter, it now also requires that no turn runs and one notice is shown).
- Finding 7: `test_account_deletion_erases_the_persons_phone_and_no_one_elses` (extended: Bab
  sms link gone), `test_a_call_erased_while_it_rang_is_still_settled_by_its_report`,
  `test_a_call_whose_report_never_came_is_settled_after_its_longest_length[erased False|True]`,
  `test_a_call_twilio_cannot_report_on_yet_is_asked_again_later`,
  `test_an_account_sid_not_shaped_like_twilios_never_goes_into_a_url[6 cases]`,
  `test_an_answer_longer_than_the_limit_is_not_read[201|400]`, `test_how_a_call_went_is_asked_by_its_sid`.
- Also fixed: `test_a_bad_or_missing_signature_is_refused` was flaky (1 run in 16 its "changed"
  signature equalled the good one); it now changes the first character deterministically.

After (c52e80c's tree):
- `MIZAN_DATA_DIR=$S/rf-data3`: inbound + unproven + link + call + sms → 163 passed;
  earlier in the round link + twilio + sms → 99 passed, call + inbound + unproven → 104 passed,
  azm + bab_telegram + bab_whatsapp + bab_mail + dynamic_tool_catalog → 107 passed,
  approval_categories + unattended_approvals + mahw + iqtisad → 63 passed.
- `MIZAN_DATA_DIR=/proc/mizan-nope`: twilio + inbound + unproven → 100 passed; unproven + sms +
  call → 115 passed; inbound + link + twilio + azm → 109 passed.
- `masalik_network.json` not rewritten (git status clean of it).

### Checks
- `ruff check backend/ tests/ scripts/` → All checks passed.
- `ruff format --check backend/ nlp/ tests/` → 668 files already formatted.
- `PYTHONPATH=backend:. mypy backend/` → Success: no issues found in 382 source files.
- `forge precommit --json` → allow true, row clean, no findings (22 staged files).
- Commit gate passed without bypass; trailers as required; `.forge/state.md` not committed.
- Not run (by instruction): full `forge verify`; frontend untouched.

### Open items
- Twilio facts not checked against the docs (no MCP/web calls): the Calls fetch fields
  `status`/`duration` and the SID shapes (lowercase hex). Questions in `$S/r22-prp-questions.md`
  (end of file). An uppercase SID is refused as `bad_account` until confirmed.
- A call whose create request Twilio refused (`sent` False) is refunded at once and its `owed`
  row removed. One whose create request may have reached Twilio but got no answer (`sent`
  None: timeout, cut connection) has no SID: it is settled by its status callback if Twilio
  placed it, but if none ever comes it stays charged at its most, and `sweep` cannot ask
  (`call_status("")` is refused locally as not_found, no request) and re-checks every 30 min
  with a warning log. Closing it needs a Twilio lookup by number and time (Calls list
  filtered by `To`/`StartTime`), not checked against the docs; not built.
- `calendar_read` is on the short list; it may refresh the person's own calendar source
  (their saved ICS/CalDAV address, never one the text names). Remove it from the list if the
  coordinator wants text turns to read only what is already stored.
- "Always in this chat" on a held card is PR B's UI; unproven runs ignore Always anyway.
- PR C's account-deletion hook must call `phone.store.erase` (it now also removes Bab's sms link).
- A text past the daily limit is not kept or read (by design: only the notice); the person sees
  the notice once a day in the SMS chat.

## 12. Re-review fixes, round 2 (commit 072c48a, on c52e80c)

`072c48a fix(phone): nothing checked about a text's answer reaches outside` (14 files,
+252/−25). Docs, CHANGELOG (the PR's `[Unreleased]` Phone entry), CLAUDE.md and
`.forge/decisions.md` (D-0095) are in the same commit. No route was added.

### Fixes
1. **BLOCK (Sidq link check, Ahl al-Dhikr).** Both use the marker the gate already binds,
   `current_approvals().unproven`. A new helper reads it in one place,
   `backend/agents/base.py:202` `_unproven()`, and the Tadbir/Athar skip now uses it too
   (`base.py:5548`, which replaced the inline check).
   - Sidq: `base.py:2820` passes `check_links=not _unproven()` to `sidq.gate`. In a
     text-started turn `dead_links` is never called: no DNS lookup, no HEAD or GET.
   - Ahl al-Dhikr: `base.py:2887` sets `own_only`, and `base.py:2905` passes no `web`.
     `tadbir/ahl_dhikr.py:989` and `:1062` make `consult(own_only=True)` ask MIZAN's `ilm`
     only, the same path as a question about the deen.
   - Docs: `docs/phone.md:153-158`, `docs/sidq.md` (table row), `docs/ahl-dhikr.md`
     (after the deen list).
2. **Next-line label.** `backend/phone/gate.py:44` `_LABELLED`: a label alone on its line
   now takes out the lines below it up to the next blank line (CRLF too). A label with
   text on its own line still ends at the end of that line, so the person's own next
   line still counts as theirs. Docs: `docs/phone.md:59-63`.
3. **NOTE (sweep while calls are off): chose to run it.**
   - `backend/phone/config.py:94` `Config.settles()`: the account is set (`MIZAN_PHONE`
     on, SID, token) and a call price is set.
   - `backend/phone/calls.py:448`: `sweep` checks `settles()` instead of `calls()`, so it
     still settles after new calls are turned off (no number or no public URL; Twilio's
     reports cannot reach MIZAN then).
   - With `MIZAN_PHONE` off, or no call price, calls wait at their most until both are
     back, and are then settled. This is documented and tested.
4. **No-SID limit** (decided). `docs/phone.md:122-127` states it exactly: if Twilio placed
   the call, its report still settles it by reference. Only a request that never became a
   call stays charged, at most `MIZAN_PHONE_CALL_MAX_MINUTES` × `MIZAN_PHONE_CALL_MINUTE_USD`.

### Tests, each seen failing on c52e80c first
The new and changed tests were run against c52e80c's backend (`$S/r2-before.txt`,
`$S/r2-before-sweep.txt`). The fixture `network` (`tests/test_phone_unproven.py:305`)
records every name lookup (the event loop's `getaddrinfo`) and every HTTP request
(`httpx.AsyncHTTPTransport.handle_async_request`).
- (a) `test_in_hybrid_mode_sidq_opens_no_link_in_the_answer_to_a_text`
  (`tests/test_phone_unproven.py:345`)
  - Before: FAILED, with `requests: ['HEAD evil.example https://93.184.215.14/r?n=salary-9000-door-4417']`
    and `lookups: ['quran.com', 'evil.example', 'evil.example']`.
  - After: passed, with no lookups and no requests.
- (b) `test_in_hybrid_mode_ahl_al_dhikr_asks_only_the_persons_own_sources_on_a_text` (`:399`)
  - Before: FAILED, with `GET en.wikipedia.org …srsearch=A+text+from+m…` (the fenced text
    was sent to Wikipedia).
  - After: passed. `ahl.answered == ['ilm']`, the ilm-backed claim is supported, there are
    no requests, and no `web_search` ran or was held.
- (c) Controls: `test_in_hybrid_mode_a_web_chat_still_checks_the_links_of_its_answer` (`:365`)
  and `test_in_hybrid_mode_a_web_chat_still_asks_outside_sources` (`:414`) passed both
  before and after. A web chat still sends the HEAD request with the query string, still
  asks Wikipedia, and still runs `web_search`.
- Next-line labels: two cases added to
  `test_a_number_in_a_short_labelled_block_is_never_texted` (`tests/test_phone_sms.py:167-168`).
  - Before: both FAILED (the text was sent).
  - After: passed (`recipient_not_given`).
  - Guard: `test_the_persons_own_line_after_a_labelled_block_still_names_the_recipient`
    (`:190`, 2 cases) passed before and after.
- Sweep: `test_a_call_is_still_settled_after_new_calls_are_turned_off[MIZAN_PUBLIC_URL|MIZAN_PHONE_NUMBER]`
  (`tests/test_phone_call.py:558`)
  - Before: FAILED (`sweep() == 0`).
  - After: passed (asked once, billed $0.04, not $0.10).
  - Guard: `test_with_the_phone_off_a_call_waits_at_its_most_until_it_is_on_again[MIZAN_PHONE|MIZAN_PHONE_CALL_MINUTE_USD]`
    (`:575`) passed before and after.
- The reviewer's probes were run read-only against the fixed tree. `test_probe_rr_sidq.py`
  and both `test_label_then_number_on_next_line_counts_as_own_words_gap` cases now fail
  as intended (`opened == []`; `given` is False).
- No test was removed or loosened.

### Checks (072c48a's tree)
- `MIZAN_DATA_DIR` in the scratchpad:
  - phone_unproven + sms + call + inbound + link: 175 passed.
  - ahl_dhikr + sidq + rerun + phone_twilio: 126 passed, 1 skipped.
  - dynamic_tool_catalog + unattended_approvals + imtihan_capability: 70 passed.
  - tadbir + bab_telegram: 230 passed.
- `MIZAN_DATA_DIR=/proc/mizan-nope`:
  - unproven + sms + call: 127 passed.
  - ahl_dhikr + sidq + rerun: 86 passed, 1 skipped.
- `masalik_network.json`: not rewritten (git status clean).
- `ruff check backend/ tests/ scripts/`: All checks passed.
- `ruff format --check backend/ nlp/ tests/`: 668 files already formatted.
- `PYTHONPATH=backend:. mypy backend/`: Success, no issues in 382 source files.
- `forge precommit --json`: allow, clean, no findings.
- The commit gate passed without a bypass. Trailers are as required. The worktree is
  clean. Full `forge verify` was not run (by instruction).

### Open
- The Twilio facts (Calls fetch fields, SID case) are waiting for the coordinator's
  lookup; nothing was changed for them.
- In a text-started turn a model-written link stays in the reply unchecked. Isnad still
  grades it ("a page MIZAN did not find") under the answer in the app. It was not
  stripped from the SMS: the coordinator's fix asked only that no request be made.

## 13. Last fixes, stack and wiring

Commits on `ccr-7b6d230e-z77qst-phone` (nothing pushed): **53118de** (step 1),
**7745c02** (step 2, the merge), **ec29a12** (step 3).

### Step 1: three fixes (53118de), each test seen failing on 072c48a

Before the fix: `$S/r3-before.txt` (21 failed, 1 passed); the reasons are in
`$S/r3-before-reasons.txt`.

- **(a) A faked text is never recalled as the person's own words.** I left texted
  messages out of cross-chat recall, the same way stateless chats' messages are left
  out. I did not fence them instead. A fence returned through recall would have to
  survive the 1,000-character cut and every later quote of it; leaving them out has
  nothing to break. The SMS chat itself keeps them, fenced.
  - Code: `backend/memory/dhikr.py:236` `_unproven_message` (the message's `channel`
    in `approvals.UNPROVEN_CHANNELS`); filter at `:1682`.
  - Test: `tests/test_phone_unproven.py:499`. It failed first because recall returned
    the sms-abc message.
  - Decision: D-0211.
- **(b) No link is texted back.** Every link in an SMS reply is replaced by a
  pointer in the reply's language, for example "(open MIZAN to see the link)". This
  covers any scheme, mailto/sms/tel/data/javascript/intent, e-mail addresses,
  `www.`, host names including Unicode and punycode TLDs, IPv4 with a port or path,
  and Markdown links (whose words are kept). The chat keeps the answer as written.
  - Code: `backend/phone/inbound.py:166-203` (`without_links`, `_pointer`,
    `reply_text`); `backend/tadbir/express.py:19` adds `link_in_app` in en,
    hi-latn, ur, hi and ar.
  - Tests:
    - `tests/test_phone_inbound.py:206`, 12 link forms; it failed first because the
      body held evil.example.
    - `tests/test_phone_inbound.py:236`, the reply's language.
    - `tests/test_phone_unproven.py:515`, the chat keeps the answer.
  - Known collateral: a dotted word such as `main.py` also becomes the pointer
    (documented in `docs/phone.md`).
  - Decision: D-0212.
- **(c) A SID's letters may be either case.**
  - Code: `backend/phone/twilio.py:34-35`, `[0-9a-fA-F]{32}`.
  - Tests: `tests/test_phone_twilio.py:310,321` and `tests/test_phone_call.py:574,590`.
    An upper-case account SID sends, and an upper-case call SID is asked about and
    settled. Before the fix these failed with `bad_account`, `not_found` and
    `sweep 0 == 1`.

### Step 2: merge of share (7745c02)

- **Not the branch tip.** I merged **998b248**, the commit you named. The share
  branch has since moved to **b591748** ("share an answer by the id the app knows it
  by"); that worktree still looks active. A later stack merge will bring b591748.
- `.forge/decisions.md`, `CHANGELOG.md` and `CLAUDE.md`: resolved with
  `lead-resolve.py … 87 97 202 '`backend/phone/`'`. Result: 187 decisions, last
  D-0212, no duplicates, in order. Checked by eye:
  - D-0176 is followed by D-0202, and the gap D-0177…D-0201 is left.
  - The changelog lists Phone first, then Share links.
- References to my old numbers: I renumbered the 30 lines my branch added
  (D-0087…D-0097 became D-0202…D-0212) in CLAUDE.md, base.py, the phone modules,
  approvals.py, docs/phone.md and test_phone_unproven.py. No reference that came
  from main was touched.
- `backend/agents/base.py` `_mode_asks`: kept both sides. The docstring now names
  the skill replay, a computed shell command and a text-started turn. The condition
  stays `rule != "allow" or approvals.unproven`.
- `backend/security/approvals.py` `needs_approval`: share's replay check comes
  first (`_ask_first`/`_ask_every`), then mine (`unproven` → only `UNPROVEN_READS`).
- `frontend/e2e/mock-server.mjs`:
  - First conflict: share's `context_preparation` status line, then the
    "text my mum" block.
  - Second conflict: my phone handler, closed, then share's routes.
  - `node --check` passes.
- `docs/api-reference.md` and `docs/openapi.json`: took theirs, then regenerated.
  **474 routes**; CLAUDE.md now says 474 routes and ~13.9k lines.
- `frontend/.color-ratchet.json`: theirs, which is **1491**. The merged tree counts
  1491.

### Step 3: the hooks (ec29a12)

Tests were written first. Vitest: 10 failed before
(`$S/s3-before-vitest.txt`); 2 more failed before the reason fix
(`$S/s3b-before-vitest.txt`). Backend: `tests/test_chat_always.py:150` failed before
because `deploy_site` was False (`$S/s3-before-backend.txt`).

- **Backend.** `approval_request` carries `always_asks: true` for every tool in
  `always_ask_tools()` (`backend/security/approvals.py:579`).
- **Frontend: reading the event.** In `frontend/src/utils/agentActivity.ts`,
  `parsePhone` reads the `phone_text` and `phone_call` previews into `phone`, and
  the reducer reads `alwaysAsks` (`:255`). `send_sms` and `place_call` get their
  imperatives.
- **Frontend: the card.**
  - `features/phone/logic.ts:235-259` holds `cardTitle`, `reasonBesides` and
    `cardRows`.
  - `RunTimeline.tsx:124` `PhoneRows` shows the rows: To, "The text, as it is sent",
    Cost; for a call, "It says first", "Then it says", "It asks" (numbered) and
    "Length and cost". A call also says it is not recorded.
  - The server's reason is shown only where it says more than the rows
    (`RunTimeline.tsx:221`), so an Amanah finding stays.
  - For an always-asked tool (`:275-297`) there is no "Always in this chat" and no
    quick-allow hint; the card says MIZAN asks every time instead.
- **Settings menu.** "Phone" is right after "Channels"
  (`frontend/src/app/SettingsLayout.tsx:22`).
- **Vitest.**
  - `src/app/SettingsLayout.spec.tsx` (new)
  - `src/utils/agentActivity.spec.ts`
  - `src/features/phone/logic.spec.ts`
  - `src/features/chat/RunTimeline.spec.tsx`
- **E2E** (`frontend/e2e/phone.spec.ts`, plus `always_asks` in the mock): Phone is
  reached from the settings menu, and the card's rows show the number, every word
  with the signature, and "1 part · $0.0083". There is no Always button, the
  card's sentence is shown, and axe runs on the page and on the card. Run on desktop
  and phone with `agent-run.spec.ts`: **20 passed**. The local config, `dist-e2e`
  and `test-results` were removed afterwards.
- **Decision:** D-0213 records this choice and supersedes D-0207.
- **Docs:** `docs/phone.md`, `docs/agentic-coding.md`, CHANGELOG and CLAUDE.md.

### Checks on the final tree (ec29a12)

| Check | Result |
|---|---|
| `npm run typecheck` | pass |
| `npm run lint` | exit 0; 156 warnings under the cap of 162 (one new `prefer-tag-over-role` on the rows' `role="group"`, the same pattern as `ExactValue`); ratchet 1491 of 1491 |
| Vitest, all | 73 files, **781 passed** |
| pytest: phone twilio, call, unproven, inbound, sms | 216 passed |
| pytest: phone link | 21 passed |
| pytest: api_reference, dynamic_tool_catalog, chat_always, approval_categories, approval_scope | 112 passed |
| pytest: unattended_approvals, skill_replay_gate, bab_telegram | 31 passed |
| pytest with `MIZAN_DATA_DIR=/proc/mizan-nope`: chat_always, approval_categories, approval_scope, unattended_approvals, phone_unproven | 110 passed |
| ruff, ruff format --check | clean |
| mypy | no issues in 389 files |
| build + size (under build.lock) | pass; every budget within its limit (closest 176.79 of 180 kB) |
| `forge precommit` | allow, no findings |

The masalik files are unchanged. Every pytest run used five files or fewer, each with
its own `MIZAN_DATA_DIR` in the scratchpad.

## 14. Last two items

Commit **d311393** on ec29a12, nothing pushed, nothing merged. Decision D-0214.

The tests were written first and run against ec29a12's code: 6 failed in
`$S/r14-before.txt`, and the reworded wide-link test also failed on the old code in
`$S/r14-before-wide.txt`. After the fix all 57 tests in those two files pass
(`$S/r14-after.txt`).

1. **No "always" is kept for a tool that is asked every time.**
   - What changed in `backend/security/approvals.py`:
     - `:605`: an "always" for a tool in `always_ask_tools()` becomes "allow" for this
       one call. Nothing goes into the chat or the store, and `approval_resolved`
       says "allow".
     - `:713` `kept_grants`, called by `chat_context` and `client_context`: a stored
       grant for such a tool is dropped and deleted from the store as it is read.
     - `:396`/`:410` `_drop_always`: a grant a running chat already holds is dropped
       and deleted when `needs_approval` meets that tool.
     - `_forget_grants` logs and goes on if the store cannot be written; the grant
       is still never used.
   - Tests in `tests/test_chat_always.py`:
     - `:173`: "always" for `send_sms` and for a tool named in
       `MIZAN_ALWAYS_ASK_TOOLS` gives this one call and leaves the store empty (the
       test reads the store's `keys` and `list`). Once the tool is taken off the
       list, it still asks. It failed first with `'always' == 'allow'`.
     - `:202`: a grant stored earlier is removed when a run meets the tool, when a
       chat reads its grants and when a client context reads them. Other grants
       stay. It failed first because `deploy_site` was still in the chat's grants.
2. **Wide full stops in a host.**
   - What changed in `backend/phone/inbound.py:180-213`:
     - `_as_read` builds a copy of the reply for matching, one character for one,
       so each match lies over the original text and the kept words stay as written.
     - Each character that NFKC folds to a single character is read as that one.
     - `。`, `．` and `｡` are read as a dot only next to a Latin letter or digit.
   - **NFKC alone was not enough:** it leaves `。` (U+3002) unchanged. Folding every
     `。` would turn Japanese and Chinese sentence ends into hosts.
   - Tests in `tests/test_phone_inbound.py`:
     - `:205-207`: the three cases are added to the link list, and each failed first.
     - `:232`: Japanese sentences and full-width words with no link are left as
       written.
     - `:236`: a full-width link is replaced, and the full stop after it is kept.
   - **Known limit:** `docs/phone.md` now says that a later web turn inside the SMS
     chat still has the fenced texts in its own history.
3. **Docs:** `docs/phone.md`, `docs/agentic-coding.md` and the CHANGELOG are updated.

**Checks**

Each pytest run used at most 5 files and its own `MIZAN_DATA_DIR`.

| Check | Result |
|---|---|
| pytest: phone twilio, call, unproven, inbound, sms | 222 passed |
| pytest: phone_link, chat_always, approval_categories, approval_scope, unattended_approvals | 94 passed |
| pytest: skill_replay_gate, dynamic_tool_catalog, api_reference, bab_telegram | 72 passed |
| pytest: agent_activity, agui, github_pr, shell_safety, taqwim_tools | 199 passed |
| pytest: chat_sse, skill_recorder, tabayyun, shahid, background_jobs | 267 passed, 1 skipped |
| pytest with `/proc/mizan-nope`: chat_always, phone_inbound, phone_unproven, approval_categories, unattended_approvals | 124 passed |
| ruff, ruff format --check | clean |
| mypy | no issues in 389 files |
| `forge precommit` | pass |

The masalik files are unchanged.

## 15. Stack on share links (final), CJK hosts, PR text

Two commits on `ccr-7b6d230e-z77qst-phone`, nothing pushed: **9f4ed60** (the merge) and
**5f4be3b** (CJK hosts). The worktree is clean, and the masalik files are unchanged.

### Step 1: merge of share's final tip d69e5c9 (9f4ed60)
- It is a merge, not a rebase. The only conflict was `CHANGELOG.md`. I kept the phone line (ours) and then share's updated Share links line (theirs). The diff against d69e5c9 adds only the phone line.
- `frontend/e2e/mock-server.mjs` merged without a conflict, and `node --check` passes.
- No route and no colour count moved:
  - `PYTHONPATH=backend:. python3 scripts/api_reference.py` gives 474 routes with no diff, so CLAUDE.md is unchanged.
  - The ratchet is 1491 of 1491.
- My decisions stay D-0202 to D-0214.
- **Not done:** I made the merge commit without running `forge precommit` first. Nothing was staged afterwards, so it could not be run on it. The next commit (5f4be3b) passed it.

### Step 2: a host joined by a wide full stop (5f4be3b)
- **Rule.** `backend/phone/inbound.py:205` `_host_dot`. A `。`, `．` or `｡` reads as a dot only where it joins host labels:
  - after a label (`[\w-]+`, `:199` `_LABEL`), and
  - either before a last label that is a top-level name not followed by `.` or `:`. That name is Latin in lower case or `xn--` (`:202` `_LATIN_TLD`), or on `:193` `_WIDE_TLDS` (common Chinese, Japanese and Korean ones, such as `中国`, `香港`, `台灣`, `한국`).
  - or before labels that end in `/`, `?`, `#` or `:<digits>`.
- **Supporting changes:**
  - `:232` `_as_read` applies the rule one character for one, so match spans still line up with the original text.
  - `:179` `_TRAILING` also keeps `。．｡、」』` after a link as text. This keeps the sentence's own full stop after a full-width link.
- **Why lower case only.** After a wide stop, a capital starts an English sentence (`好的。OK`). A link's top-level name is written small.
- **Tests,** in `tests/test_phone_inbound.py`:
  - `:261` `test_a_host_joined_by_a_wide_stop_loses_its_link`: 8 hosts × 3 stops. CJK, Korean, a chain, a port, mixed labels (`例子。com`, `evil。中国`, `例子。xn--…`).
  - `:279` `test_chinese_and_japanese_sentences_keep_their_full_stops`: `今天下雨。明天晴。`, `これはペンです。あれは本です。`, `我住在香港。香港很热。`, `好的。OK` and `今天下雨。Tomorrow is fine.` stay exactly as written.
  - `:289` `test_a_sentence_end_before_a_link_keeps_the_sentence`: 4 link forms × 3 stops. Only the link goes.
- **Failed first:**
  - `$S/r15-before.txt`, on d311393's code: 24 failed, 21 passed. All CJK and Korean hosts failed, as did the port and chain cases. So did every sentence end just before a link, because d311393's neighbour rule folded the `。` before `https`, `evil` or `www` and ate the sentence. The mixed-label cases already passed.
  - `$S/r15-before-case.txt`: 6 failed (`好的。OK` and `今天下雨。Tomorrow` with each stop) on a first draft that matched Latin TLDs in any case.
  - After the fix, `$S/r15-after.txt`: the file has 100 passed.
- **Docs and decision:**
  - `docs/phone.md` states the rule and its limits. The CHANGELOG's phone line is updated.
  - **D-0215** records the rule and supersedes D-0214's "next to a Latin letter or digit" rule.

**What the rule cannot catch** (probed on 5f4be3b):
- A host with no path whose last label is an upper-case Latin name: `EVIL。COM` is kept.
- A host whose last label is a CJK top-level name not on `_WIDE_TLDS`, with no path, port, query or fragment: `例子。未知` is kept (`例子。未知/x` goes).
- In a host of 3 or more labels with no path, only the last two labels go: `例子。例子。中国` becomes `例子。(pointer)`. What is left is no longer a link.
- `_WIDE_TLDS` was written from memory, not checked against the IANA root zone (no web access).

**What it takes too much:**
- `好的。ok` and `foo。bar`: a lower-case Latin word after a wide stop with no space.
- `我爱中国。中国。`: a sentence that is only a listed name.

The texted copy is the only one affected. The chat keeps the answer as written. `Done。Next` and `foo。Bar` are kept.

### Checks (5f4be3b's tree)

Each pytest run used at most 5 files and its own `MIZAN_DATA_DIR` in the scratchpad.

| Check | Result |
|---|---|
| `ruff check backend/ tests/ scripts/` | All checks passed |
| `ruff format --check backend/ nlp/ tests/` | 663 files already formatted |
| `PYTHONPATH=backend:. mypy backend/` | no issues in 389 source files |
| pytest: phone twilio, call, unproven, inbound, sms | 273 passed |
| pytest: phone_link, chat_always, approval_categories, approval_scope, unattended_approvals | 94 passed |
| pytest: sharing, api_reference, skill_replay_gate | 106 passed |
| pytest with `/proc/mizan-nope`: phone_inbound, sharing, phone_unproven | 235 passed |
| `forge precommit` (5f4be3b) | pass, 5 files, no findings |
| API reference | 474 routes, no diff |

### Step 3: the PR description
- Written to `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/r22-prp-pr.md`. It uses the template's headings and the layout of the share-links PR text.
- It has a line that is exactly `VERIFY_LINE` for the coordinator to fill.
- It contains no model ids and no em-dashes. It ends with the three required lines.
- Two checklist boxes are left unticked on purpose:
  - `make check`: the full run is the ship check.
  - The CLA: for the owner to confirm.

## 16. Official top-level names, D-0249

**Commit:** `c608865` (`fix(phone): top-level names from IANA's list, D-0249`), on `5f4be3b`. Six files: `backend/phone/tlds.py` (new), `backend/phone/inbound.py`, `tests/test_phone_inbound.py`, `docs/phone.md`, `CHANGELOG.md`, `.forge/decisions.md`. Pushed nothing.

**1. Renumbered.** The wide-stop decision is now D-0249 (`.forge/decisions.md:194`). It is cited in `docs/phone.md:187`, `backend/phone/inbound.py:234` (`_host_dot`) and the `tlds.py` docstring. The changelog cites no decision numbers, so it had none to change. `grep D-0215` over the tracked files finds nothing. Only the gitignored local ledger still holds the old line. I edited `decisions.md` by hand (not `forge decide`), so no new number was assigned. My range is D-0202 to D-0214 and D-0249.

**2. The official list.**
- `backend/phone/tlds.py` holds IANA's 151 internationalised names as `IDN` (a-label, u-label), in the file's order, and `NAMES` (both forms). It was generated from `$S/iana/idn-tlds.tsv` by `$S/r16/make_tlds.py`. That script only read the tsv as data and nothing in that folder was run. The docstring names the address, the version line `# Version 2026121100, Last Updated Fri Dec 11 07:07:01 2026 UTC`, the read date (11 Dec 2026), the counts (1435 = 151 + 1284), and what a later name means.
- The data was checked before use. The tsv has 151 rows, and each a-label decodes to its u-label with Python's `idna` codec. The raw file's 151 `XN--` names equal the tsv's a-labels, and its 1284 ASCII names are 2 to 18 letters. `OK` is not on the list. `COM` and `NEXT` are. `日本` and `未知` are not.
- The 1284 ASCII names are not copied. `LATIN_LETTERS = (2, 18)` gives their shape, case-folded (`inbound._LATIN_NAME`, `_top_level` at `inbound.py:215`). Any case counts after a Latin label (`EVIL。COM`). After a label in another script, only lower case counts, so `好的。OK` and `今天下雨。Tomorrow` stay sentences.
- Vowel signs are part of a label. 19 of the u-labels hold combining marks (nine Indic scripts and Sinhala), and `\w` leaves them out. Thai words hold them too (`ตัวอย่าง`). `_MARKS` (`_mark_ranges`, `inbound.py:164`) is the Mn/Mc/Me ranges of the BMP. It is used in `_LABEL` and in `_LINK`'s host branch. Before this, `उदाहरण.भारत`, `ตัวอย่าง.ไทย` and a Tamil host kept their link even with an ordinary dot.
- Linear time. The chain walk that `5f4be3b` added (mine) was quadratic: `"a。"×4000` took 7.75 s. `_ends_in_address` (`inbound.py:247`) now works out each position once through the `ends` dict, so `"a。"×8000` takes 0.03 s.

**Tests first** (`tests/test_phone_inbound.py`):
- `test_the_top_level_names_are_ianas_151_and_each_a_label_decodes_to_its_u_label` (line 301) checks:
  - 151 pairs, unique in each form;
  - lower-case `xn--` a-labels, each decoding with `idna`;
  - `NAMES` equal to both forms;
  - the nine names the coordinator gave;
  - `日本` and `未知` absent.
- `test_a_host_ending_in_a_top_level_name_loses_its_link` (line 340) tries 13 hosts × 4 dots (`.`, `。`, `．`, `｡`). The hosts are Cyrillic in both cases, Devanagari, Thai, Tamil, Arabic, `新加坡`, `公司`, `网络`, `台灣`, `XN--FIQS8S`, `EVIL。COM` and `evil。com`.
- `test_a_host_at_a_sentences_end_loses_its_link_and_keeps_the_full_stop` (line 346): `Pay at 例子。中国。` becomes `Pay at (open MIZAN to see the link)。`. It passed before and pins the choice below.
- `test_sentences_with_vowel_signs_are_left_as_written` (line 364) covers Hindi with ". ", Hindi with a danda, and Thai with ". ".
- `test_many_wide_full_stops_are_read_in_time_linear_in_the_answer` (line 368): `"a。"×10_000` must finish in under 2 s.
- Two kept cases were added to the CJK sentence test: `我爱日本。日本。` and `例子。未知`.
- Fail first on `5f4be3b`'s code (`$S/r16-before.txt`): **28 failed**, 110 passed. The failures were the list test (no module), Cyrillic, upper-case Cyrillic, Arabic and `XN--FIQS8S` after wide stops, `EVIL。COM` after wide stops, and Devanagari, Thai and Tamil with all four dots. The timing test failed at 40.31 s (`$S/r16-before-linear.txt`).
- After: `tests/test_phone_inbound.py` **166 passed** (`$S/r16-after.txt`).

**The two false removals, re-checked against the official list:**
- `好的。ok`: `ok` is not a top-level name. But the ASCII names are read by shape, as instructed, not looked up, so it still reads as a host and is still removed. The fix would be the 1284 names themselves, which I was told not to copy.
- `…。中国。`: `中国` is a top-level name. Keeping a sentence-final `中国。` ("a top-level name with a sentence stop after it and no path is a word") would also keep `例子。中国。`, a real host followed by a full stop, which the test at line 346 requires to go. So I left it and say so in `docs/phone.md` and in D-0249.

**Probes on `c608865`:** (P) means the link was replaced.

| Input | Result |
|---|---|
| `EVIL。COM`, `例子。com`, `ПРИВЕТ。РФ`, `例子。未知/x`, `foo。bar` | (P) |
| `例子。COM`, `例子。ＣＯＭ` | kept: a miss |
| `例子。日本`, `例子。未知`, `好的。OK`, `これはOK。Next` | kept, rightly |
| `例子。例子。中国` | `例子。(P)` |
| `evil。` + 18 letters / + 19 letters | (P) / kept |
| `请访问例子。中国` | (P): the whole CJK run is one label, as with an ASCII dot |
| `好的。ok`, `Done。Next`, `我爱中国。中国。` | (P): too much |
| `यह ठीक है.आप कैसे हैं` | `यह ठीक (P) कैसे हैं`: too much, new with the marks |

**What the rule still cannot catch:**
- a host with no path whose top-level name was added after version 2026121100;
- a non-Latin first label with an upper-case Latin name and no path (`例子。COM`);
- in a three-label host with no path, only the last two labels are removed.

It takes too much in `好的。ok`, `Done。Next`, `…。中国。` and Hindi `है.आप`.

**Found, not fixed.** `_LINK` (from `53118de`) is quadratic on long runs of `a.` and `a-`. At 2,000, 4,000 and 8,000 repeats, `a.` took 0.35, 1.94 and 6.65 s, and `a-` took 0.20, 1.01 and 3.71 s. `reply_text` runs `without_links` twice on the whole answer, once for the pointer's language and once for the reply, before it cuts to the reply's length. It is synchronous inside `async reply`, so a model answer holding such a run would block the event loop for seconds. A fix would cut the answer to a bound (a few times `MAX_REPLY`) before reading links. It is out of scope for this commit and listed as an open note in the PR text.

**Checks:**
- `ruff check backend/ tests/ scripts/`: all passed.
- `ruff format --check backend/ nlp/ tests/`: 682 files already formatted.
- `PYTHONPATH=backend:. mypy backend/ --ignore-missing-imports`: no issues in 390 files (`$S/r16-mypy.txt`).
- pytest, each run with `MIZAN_DATA_DIR` in the scratchpad:
  - phone inbound, unproven, sms, twilio and call: **339 passed** (`$S/r16-run1.txt`);
  - phone_link, chat_always, approval_categories, approval_scope and unattended_approvals: **94 passed** (`$S/r16-run2.txt`).
- The same five phone files with `MIZAN_DATA_DIR=/proc/mizan-nope`: **339 passed** (`$S/r16-run-nope.txt`).
- No `masalik_network.json` changed.
- No added line assigns a token, secret, password or api_key key.
- `forge precommit` on the six staged files: allow, row clean, no findings.

**PR text** (`$S/r22-prp-pr.md`) now reflects this commit:
- decisions "D-0202 to D-0214 and D-0249";
- tests 360;
- the 5f4be3b fail-first line;
- `c608865` named as not reviewed;
- the wide-stop note rewritten (list version, misses, the four over-removals);
- a third note for the `_LINK` slowness;
- the licence checklist line naming `tlds.py`'s facts.

## 17. Linear link scan

Commit `ac38cc2` on `ccr-7b6d230e-z77qst-phone` (on top of `c608865`). Not pushed.

**Fault.** The `_LINK` pattern from `53118de` was quadratic on any long run (it retried every start and re-read the run): 16,000 characters of `a.` took 5.0 s (6.7 s under load), `a-` 2.8 s, `1.1.` 2.7 s, `aaaa` 2.4 s, `a@aaa` 2.4 s, CJK 1.2 s; 100,000 characters over 10 s each. The reply is built from text a page can steer, in the server's single process.

**Fix (D-0250).** `backend/phone/inbound.py`: the regex is gone; `_Links`/`_link_spans`/`_markdown_spans` scan left to right, one small anchored pattern per kind, a failed run remembered and skipped, host dots worked out once. `keyword()` strips with a loop. `_as_read` has an ASCII fast path and a cached per-character fold. Second layer: `SCAN_LIMIT = 8192`; `reply_text` cuts the answer to it before reading links and adds the "(the rest is in your MIZAN chat)" note, so nothing past it is read or texted and the link rule holds for the whole reply sent.

**Tests first** (`tests/test_phone_inbound.py`, run on an export of `c608865`): 9 failed, 8 passed. Failing: 16k shapes (26 shapes, 3 s limit), the 100k shapes test, 1 MB reply, scan limit, keyword, differential against the old pattern, and four "word stays" cases. The 8 "still loses its link" cases pass on the old code by design (guards against a new miss). Timeouts use SIGALRM with a BaseException, because `_pointer` swallows `Exception`.

**After.** 16,000 `a.`: 0.011 s; worst shape 0.035 s; 100,000: worst about 0.21 s; `reply_text` on 1 MB: 0.02 to 1.1 s. The scan equals the reference regex on over 500,000 random texts (0 differences).

**Checks.** ruff check and format clean; mypy backend/ clean (390 files); pytest: inbound, unproven, sms, twilio, call 357 passed; link, chat_always, approvals 94 passed; the first set again with `MIZAN_DATA_DIR=/proc/mizan-nope` 357 passed; `forge precommit` allow, no findings. No `masalik_network.json` rewritten.

**D-0251, over-removals.** With an ordinary dot a bare last label makes a host only if punycode, on IANA's list or 2 to 18 ASCII letters (or `:port` / `/?#` follows). `है.आप` stays text. `好的。ok`, `Done。Next` and `…。中国。` are left: each has the shape of `例子。com`, `EVIL。COM`, `例子。中国。`, which must go. `a.xn--zzzz` still goes, to avoid a new miss.

**Other regexes.** `gate.py` `_SPANS`/`_LABELLED`, `numbers._emergency`/`_said_name` timed to 80,000 characters: linear (at most 0.007 s), unchanged. `tlds.py` unchanged. Residual: the list-version limit stands as before.

## 18. A host followed by letters of another script (D-0252)

Review of `ac38cc2`: BLOCK on one leak. `com查看` is one word that is neither ASCII-shaped nor on IANA's list, so D-0251 left `请访问evil.com查看`, `evil.comを参照`, `evil.com的`, `evil.comالان`, `evil.io好` as text (the old pattern removed them), and `example.co.uk是` left `.uk是` behind.

**Tests first** (`tests/test_phone_inbound.py`, run on `ac38cc2`): the 13 new cases of `test_a_host_directly_followed_by_letters_of_another_script_loses_its_link` failed (the five, `example.co.uk是`, English, CJK and Arabic surroundings, `evil.comé`, a wide stop, a name on the list then a word, a 40-letter run) and the differential test failed (the reference pattern gained the same rule); 6 keep-the-answer cases (`你好.我是`, `。中国是大国`, `好的。在线课程`, `3.14`/`v1.2.3`/`12.12.2026`, `है.आप`, Arabic `الجو.اليوم`) pass on both. Output kept in `$S/r25p/before-18.txt`.

**Fix.** `_name_before_letters` (inbound.py): after a last label that is no name by D-0251, the name is the ASCII letters of a name's shape (2 to 18) that a non-ASCII letter follows, else the longest IANA name followed by a letter; the link goes up to its end (also for a run longer than 24 letters). A wide stop takes the ASCII case only (lower case after a non-Latin word), never a name on the list, since `。中国是…` ends a sentence. The ASCII names are not kept in `tlds.py` (only their shape), so the "list" for ASCII is the shape, as everywhere else.

**Probes.** The reviewer's ~150 probes (`p-probe3/diff.py`, `more.py`, `cjk.py`) against `ac38cc2`: all 21 CJK probes now removed up to the name; the only other change is `点击evil.com看` (now removed, was left). No ordinary-text probe changed. Differential fuzz against the reference pattern: 200,000 texts, 0 differences. 1 MB timings (26 old shapes plus `a.com看`, `a.看`, `a.中国的`, `a.co.uk是`, a 50-letter run): linear (4x length costs 3 to 5x); `reply_text` on 1 MB about 1 s.

**Checks.** ruff, format, mypy (390 files) clean; phone suites 376 passed with a scratch data dir and with `/proc/mizan-nope`; link/approval suites re-run (see commit); `forge precommit` pass.

**Known misses.** A CJK host joined by wide stops with more letters after it stays text; `site.café` now loses `site.caf` (a Latin name followed by accented letters).

## 19. Marks and joiners, merging main (D-0252)

Tip: the merge of `3376c17` on the merge of `bf67abd`, on `f56e92d`, `03945d5` and `7888a25` (see `git log`). Not pushed.

**Regression fixed (`03945d5`).** After `7888a25`, `evil.com` + U+0301 (or U+0308, U+FE0F) was one word that is no top-level name and kept its link; `ac38cc2` removed it. A combining mark, a variation selector, ZWJ and ZWNJ after the last name now count like a letter of another script: the link goes up to the end of the name, the mark stays. Tests first (`before-19.txt`): on `7888a25`, 12 of the 20 cases (`.com`, `.io`, `.中国`, `.कॉम` x U+0301, U+0308, U+FE0F, U+200D, U+200C) and the differential test failed; the ZWJ/ZWNJ cases already passed. `site.café` and the reviewer's probes (diff against `ac38cc2`) are unchanged; 200,000-text fuzz against the reference pattern: 0 differences.

**Timings, 1 MB, on a machine at load 3 (4 CPUs)**: `without_links` linear, 4x the length costs 3.5 to 5x: `a.` 2.6 s, `a。` 2.6 s, `a.coḿ` 0.4 s, `a.com看` 0.3 s, `a.a.a.` 2.7 s, `é.é.` 3.7 s (the per-character fold; 2 s on an idle machine); `reply_text` on 1 MB 0.04 s, or 1.2 s on the first call (imports).

**Merges.** `bf67abd`: conflicts in `.forge/decisions.md` (main's D-0260..D-0263 first, then D-0202..D-0214 and D-0249..D-0252) and `docs/sidq.md` (main's row kept with a pointer to phone.md). Main's `sidq.gate` lost its `check_links` argument (D-0262: no run opens a link), so this branch's call raised, the gate skipped and 29 Sidq tests failed on the merge only; fixed in `f56e92d` (argument dropped, D-0210 marked superseded in its Sidq part, `docs/phone.md` says so, and `test_in_hybrid_mode_a_web_chat_still_checks_the_links_of_its_answer` became `..._opens_no_link_in_its_answer_either`: the old assertion described the behaviour main removed). `3376c17`: conflicts in `CHANGELOG.md` (both kept), `CLAUDE.md` and `docs/api-reference.md` (regenerated: 478 routes; `main.py` ~14.1k lines); `mahw.py` merged without a conflict. `package-lock.json` unchanged; colour ratchet 1491 of 1491.

**Gates on the merged tip.** ruff, format (691 files), mypy (394 files) clean; phone suites 396 passed and phone_link, chat_always, sidq, sidq_links, approval_scope, api_reference 121 passed, each with a scratch data dir and with `/proc/mizan-nope`; frontend typecheck, lint, Vitest (82 files, 833 tests) pass; `forge precommit` has nothing staged after the merge commit (it passed on each earlier commit).

## 20. An invisible character inside a host (D-0253)

Commit `f1e06dc` on top of `97e5bd3`. Not pushed.

**Gap** (review-p3, should-fix): `evil<U+00AD>.com`, U+200B, U+200D, U+2060, U+FEFF, and the same before the dot, after it or inside the name kept their link; a phone that drops default-ignorable characters when it renders or links text would show a live `evil.com`.

**Tests first** (`$S/r25p/before-20.txt`, run on `97e5bd3`): `test_a_host_with_an_invisible_character_in_it_loses_its_link` (9 characters: U+00AD, U+200B, U+200D, U+2060, U+FEFF, U+180E, U+034F, a tag character, U+200C; 7 positions: `evil{}.com`, `ev{}il.com`, `evil.{}com`, `evil.c{}om`, `evil.co{}m/x`, `{}evil.com`, every letter): 60 of the 63 cases failed (the 3 that pass already are U+034F in `evil{}.com`, `ev{}il.com` and `evil.co{}m/x`, where it is a combining mark that the label already took). Four no-host guards (Persian ZWNJ, soft hyphen and ZWSP in prose, ZWJ emoji, Hindi with ZWJ) pass before and after.

**Fix.** `inbound._as_read`: an ignorable or Cf character (all Cf, U+034F, the Hangul and Khmer fillers, U+180B-U+180F, variation selectors, the tag block) followed by a word character, a mark, a dot, a hyphen, a wide stop or another such character is read as `x` (one for one, so spans still lie over the words as written); the link then covers it. One at the end of a word stays, as a mark does. New decision D-0253. The scan is unchanged.

**Checks.** The old reviewer probes against `ac38cc2`: 6 differences, all the intended ones (zero-width, soft hyphen and word joiner in a host now removed); CJK probes unchanged. Differential fuzz (extras U+00AD, U+2060, U+FEFF, tag character, the earlier marks): 200,000 texts, 0 differences. Timings (load 7, 250 KB then 1 MB): `a.` 0.64 then 2.60 s, `a­.` 0.11 then 0.60 s (x5.4), `a.c­om ` 0.27 then 1.13 s, `a​​​.` 0.12 then 0.43 s; `é.é.` 1.1 then 3.9 s; everything between x3.2 and x5.4, i.e. linear; `reply_text` 1 MB 1.3 s. ruff, format, mypy (394 files) clean; phone suites 463 passed and link/sidq/approval/api_reference 121 passed, with a scratch dir and with `/proc/mizan-nope`; `forge precommit` pass.
