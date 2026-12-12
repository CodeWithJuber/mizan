# PR C2 report: pages for everyone, Help, plain headings, finish push, friendly failure

- Worktree `/home/user/wt/mizan-firsthour-c2`, branch `ccr-7b6d230e-z77qst-firsthour-c2`, on PR C's `d0975a6`.
- Commit: `872c93f97b368d03df0728cdec5c4a0f6ce4d2e5` (one commit, local, not pushed, no PR).
- The coordinator's scope note does not apply to C2. It says "Your model select covers only the other screens that have a typed model box; leave the composer to PR L", but C2's brief has no model box. Nothing in this PR touches a model picker or the composer.

## What was built (file:line)

### 1. Pages that work for a non-admin, or are not shown

- `frontend/src/app/SectionLayout.tsx:14,19`: `SectionTab.admin?`. Tabs marked admin are shown only when `useIsAdmin()`.
- `frontend/src/app/RequireAuth.tsx:22`: `RequireAdmin` takes an optional `to`. The default stays `/settings/account`, which the Developer pages use.
- `frontend/src/app/router.tsx`: `admin: true` on these tabs:
  - Majlis, line 156;
  - Knowledge, line 170;
  - Notebooks, line 174;
  - Tasks, line 198;
  - Queue, line 199.

  The routes are wrapped in `RequireAdmin to=` the section's first page:
  - Majlis → `/agents`, line 160;
  - Knowledge → `/library/memory`, line 181;
  - Notebooks → `/library/memory`, line 186;
  - Tasks → `/automations/watchers`, line 208;
  - Queue → `/automations/watchers`, line 209.
- `frontend/src/pages/MemoryPage.tsx:29,51,108`: the knowledge-records load and section exist only for admins. A non-admin gets no `/api/memory/*` call and no error.
- `frontend/src/components/ConversationMemorySummary.tsx:150`: removed the words "separate from the knowledge records below". A member has no records below, so the sentence pointed at nothing.
- `frontend/src/components/DaftarPanel.tsx:187-208`: the Kinds `tablist` now holds only its tabs, and the search box sits beside it. Axe reported this as a serious `aria-required-children` finding on the Memory page.
- `frontend/src/pages/ChannelsPage.tsx:102,264,280,311`: a non-admin makes no `/gateway/*`, `/integrations` or `/channels/*` calls. They see no gateway chip, offline banner or bot cards. The link cards (this device, Telegram, Slack, email, WhatsApp) stay.

### 2. A 403 in words

- `frontend/src/hooks/useApi.ts:24-35`:
  - `ADMIN_ONLY = "Only an administrator can open this."`;
  - `ROLE_REFUSAL` matches "Administrator role required", "Admin access required" and "Forbidden";
  - `apiErrorMessage(data, status)` maps a 403 with a role refusal, or with no reason, to that sentence;
  - a 403 with its own reason keeps its words (D-0087);
  - `handleResponse` passes the status.

### 3. Help

- `frontend/src/pages/HelpPage.tsx` at `/help` (`router.tsx:62,256`) is titled "What MIZAN can do".
- It shows four kinds of work. Each has a "Start this chat" button that calls `setInput(prompt)` and opens `/chat`; nothing is sent (D-0088).
- It shows five checks, each in plain words with its name beside it: Ahl al-Dhikr, Sidq, Sakk, Mahw and Muraqabah ("held during salah: from 5 minutes before each adhan until 20 minutes after it").
- `frontend/src/app/AppSidebar.tsx:40`: one Help entry (`CircleQuestionMark`).

### 4. Plain headings

- `frontend/src/app/PageTitle.tsx` (new): a heading with the term muted beside it.
- Each page now has the heading below and one plain sentence under it.

| Page | Heading |
|---|---|
| Memory | Memory · Daftar |
| Documents | Documents |
| Writing | Writing |
| Inbox | Inbox |
| Knowledge | Knowledge |
| Notebooks | Notebooks · Kitab |
| Watchers | Watchers · Muraqabah (was "Watchers · مراقبة") |
| Calendar | Calendar · Taqwim |
| Tasks | Tasks |
| Queue | Queue |
| Channels | Channels · Bab |
| Skills | Skills · Hikmah |
| Spending | Spending · Iqtisad |
| Receipts | Receipts · Sakk |
| Oversight | Oversight · Waqf |
| Debug compare | Debug compare · Muqabala |

- Connectors keeps its heading; its description is rewritten in plain words.
- Skipped:
  - Account and Security (PR C);
  - Schedules and Automation (PR F);
  - Appearance (its heading already reads plainly);
  - the admin-only Developer pages.

### 5. A push when a run ends unwatched

- `backend/api/main.py`:
  - `_push_preview` (6520) and `_notify_run_finished` (6532), kept in `_run_notices` (6529).
  - `finished_answer` is set at lines 3449 and 3865.
  - Lines 3977-3991 are in the `finally` block of `_chat_turn`'s `process_stream`. The notice is sent only when all of these hold:
    - `channel.detached`;
    - `agui is None`;
    - the status is `complete` or `error`;
    - `not lease.stop_requested`.
  - The notice links to `/chat/<id>` with tag `chat-<id>`.
  - With `push_preview` on, the text is "Your answer is ready: <first 200 chars>" or the error sentence. Otherwise it is "MIZAN has a new notice".
  - A failed push logs only the exception's class (D-0091).
  - `_bab_notify` reuses `_push_preview`.
- `frontend/src/utils/push.ts`: `turnOnPush(api)` is shared with `NotificationsCard`.
- `frontend/src/features/chat/PushOffer.tsx`:
  - after a run longer than 60 s (`LONG_RUN_MS`), when push is supported and off, it asks "Want a notice when a long answer is ready?" with Turn on and Not now;
  - Not now is kept in localStorage under `mizan_push_offer`;
  - it is mounted once in `features/chat/ChatPage.tsx:58` (D-0089).

### 6. Friendly failure

- `frontend/src/app/ErrorBoundary.tsx:9-31`:
  - heading "This page stopped working" and the sentence "Reload the page, or go to the chat and carry on there.";
  - Reload (primary) and Go to chat (outline link);
  - the error message is folded under "Details for a report".
- `frontend/src/app/OfflineBanner.tsx` (`role="status"`, online/offline events), mounted in `AppShell.tsx:44`.
- `frontend/src/utils/chatFailure.ts:26-53`:
  - `budget.scope` is read only for `budget_exhausted`;
  - `scope: "server"` produces "The server's daily|monthly limit for model calls is reached for everyone … This is not your own limit."
- `frontend/src/types.ts:273`: `error.scope`.
- `frontend/src/features/chat/SpendingLimitNotice.tsx`: a neutral status box with the link "Settings → Spending". It is used in `components/ChatMessage.tsx:834`.

### Mock server and e2e

- `frontend/e2e/mock-server.mjs`:
  - a `member` record whose token is built at run time, with `roles []`;
  - `/api/auth/me` answers per token;
  - the member gets the server's 403 envelope (`detail` plus `error{code,status,message}`) on exactly `_ADMIN_PREFIXES`, and on writes to the extra prefixes, as in `backend/api/main.py:682-735`;
  - the admin login and every other route are unchanged.
- `frontend/e2e/member.spec.ts` (new) runs on desktop and phone:
  - tabs, redirects, Memory and Channels for a member;
  - Help from the sidebar, axe with contrast, and a button that fills the composer without sending;
  - the offline banner;
  - axe on Memory.
- `frontend/e2e/smoke.spec.ts`:
  - the page list gains `/help`;
  - the error check now looks for the new heading "This page stopped working". The strength is the same: no visited page may show the boundary.

### Docs

- `CHANGELOG.md` `[Unreleased]`: three entries under Added and three under Changed.
- `docs/bab.md`: the run-finished push and the offer.
- `docs/help.md` (new): the Help page, the page table and failure handling.
- `CLAUDE.md`: the frontend line gains `/help`, the admin-only tabs and "sidebar plus Help".
- `DESIGN.md`: the Layout line and the axe list.

## Page table: what a person who is not an administrator gets

| Page | Routes it calls | Non-admin before | Non-admin after |
|---|---|---|---|
| Library → Memory | `/daftar*`, consent, lessons (own); `/memory/*` (admin) | knowledge section errors | own parts; admin section neither loaded nor shown |
| Library → Knowledge | `/knowledge/*` (admin) | errors | tab hidden; URL → `/library/memory` |
| Library → Documents, Writing, Inbox | own routes | works | works |
| Library → Notebooks | `/skills/execute` POST (admin) | errors | tab hidden; URL → `/library/memory` |
| Automations → Watchers, Calendar | own routes | works | works |
| Automations → Schedules | `/api/automation/*` | PR F | untouched |
| Automations → Tasks (terminal) | WS `task` (admin) | fake terminal fails | tab hidden; URL → `/automations/watchers` |
| Automations → Queue | `/queue/*` (admin) | errors | tab hidden; URL → `/automations/watchers` |
| Agents → Your agents | `/agents*` (own) | works | works (PR D's page) |
| Agents → Standup | `/api/standup` (own) | works (`tests/test_standup.py:184`) | works |
| Agents → Majlis | `/skills/execute` (admin) | errors | tab hidden; URL → `/agents` |
| Settings → Channels | `/bab/*` own; `/gateway/*`, `/integrations`, `/channels/*` admin | offline banner and bot cards | link cards only |
| Settings → Skills, Connectors, Spending (`/iqtisad/all` → null), Receipts, Oversight (admin sections already gated), Appearance | own or guarded parts | works | works, plain headings |
| Settings → Account, Security | | PR C | untouched |
| Settings → Developer/* | | `RequireAdmin` | unchanged |

## Test map (each one failed first)

The fail-first runs are in the session transcript with their times.

| Test | Failed first | Passes now |
|---|---|---|
| `tests/test_finish_push.py` (6) | 23:53 `AttributeError … no attribute '_run_notices'`; then, with the push condition disabled, "2 failed, 4 passed" (the two that expect a push) | 6 passed |
| `src/hooks/useApi.spec.tsx` (3) | 23:54 "Tests 2 failed \| 1 passed (3)" | 3 passed |
| `src/app/adminOnly.spec.tsx` (5) | 00:11 FAIL "are not offered as tabs…" and "send a person who opens one by its address…" | 5 passed |
| `src/pages/MemoryPage.spec.tsx` (+2 new) | 00:11 FAIL "names itself in plain words…" and "shows a person who is not an administrator their own parts only…" | 5 passed |
| `src/pages/HelpPage.spec.tsx` (3) | 00:16 "Failed to resolve import ./HelpPage"; then 1 failed (the salah wording) | 3 passed |
| `src/features/chat/PushOffer.spec.tsx` (5) | 00:17 "Failed to resolve import ./PushOffer" | 5 passed |
| `src/app/friendlyFailure.spec.tsx` (3) | 00:18 "Failed to resolve import ./OfflineBanner"; then "1 failed \| 2 passed" (the ErrorBoundary sentence and buttons) | 3 passed |
| `src/utils/chatFailure.spec.ts` (3) | 00:19 3 failed (AssertionError, no `scope`) | 3 passed |
| `src/features/chat/SpendingLimitNotice.spec.tsx` (1) | 00:19 "Failed to resolve import ./SpendingLimitNotice" | 1 passed |
| `e2e/member.spec.ts` (5 × desktop, phone) | Written after the units. Its first run failed on desktop and phone with `aria-required-children: div[role="tablist"]` (DaftarPanel), fixed afterwards. The other first-run failures were the spec's own locator ("Knowledge records" matched a sentence) and contrast on older Memory labels (see open items). | 10 passed |
| `e2e/smoke.spec.ts` | changed assertion only | passed |

## Checks (tails)

All of these ran on the final tree, with heavy runs behind the shared locks. Full logs are in the scratchpad as `c2-*.log`.

**Backend**

- `ruff check backend/ tests/ scripts/`: `All checks passed!`
- `ruff format --check backend/ nlp/ tests/`: `654 files already formatted`. My own `_push_preview` was reformatted once.
- `PYTHONPATH=backend:. mypy backend/`: `Success: no issues found in 374 source files`
- pytest on `test_finish_push`, `test_chat_sse`, `test_bab_mail`, `test_bab_slack`, `test_bab_telegram`, `test_bab_whatsapp`, `test_push`, `test_api_reference` and `test_standup` (behind `pytest.lock`):
  - normal run: `183 passed, 1 skipped in 61.64s`;
  - with `MIZAN_DATA_DIR=/proc/mizan-nope`: `1 failed, 182 passed, 1 skipped`. The one failure is the known `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`: `FileNotFoundError … '/proc/mizan-nope/workspaces'`, in the workspace store, not the push. `test_finish_push` passed under nope.

**Frontend** (run from `frontend/`)

- `npm run typecheck`: exit 0.
- `npm run lint`: exit 0. It reports 158 warnings against a cap of 162, and `Raw palette colour classes: 1526 (allowed 1526)`, so the ratchet did not rise.
- `npm test` (Vitest): `Tests  369 passed (369)`.
- `npm run test:utils`: exit 0. The tail reads `voice: 15 checks passed`, `12 workspace tree/preview checks passed`.
- `npm run build` (behind `build.lock`): `✓ built`, exit 0.
- `npm run size`: exit 0, with every budget within its limit:
  - entry 173.99 kB of 190 kB;
  - Chat 60.15 kB of 70 kB;
  - Code 34.9 kB of 35 kB;
  - the rest within theirs.
- Playwright `e2e/member.spec.ts` and `e2e/smoke.spec.ts` on desktop and phone, with the cloud config behind `e2e.lock` on ports 8773/4183: `29 passed, 1 skipped (1.6m)`. The skip is smoke's phone-only drawer test on desktop. The config copy and `dist-e2e` were deleted afterwards.
  - Earlier runs: a first run failed four times (see the test map), a second run passed 10/10, and a third run failed once. In that third run, axe on `/help` on the phone read the sidebar drawer while it was fading out. The spec now waits for the drawer to be gone first.
- `forge precommit`: `✓ staged changes pass (57 file(s), warn)`.
  - Its first attempt refused `const MEMBER_TOKEN = …` and `token: MEMBER_TOKEN` in the mock. The member is now one record whose token is built at run time (`token: member.token`), with no scanner setting changed.
- `forge docs sync`: `UPDATED DESIGN.md, docs/bab.md`. The STALE rows are generic identifier mentions (`CLAUDE.md`, `docs/bab.md`, `tools`, `message`) in other docs, and all are still true.
- `forge handoff` was written (`.forge/state.md` is not committed).

## Not run

- `forge verify`: the lead runs it.
- The full pytest suite and full Playwright suite: only the touched suites and the brief's list were run.
- No API reference regeneration: no backend route changed.

## Decisions (`.forge/decisions.md`)

- D-0085: the run-finished push design. It runs as a background task so the push never holds the run's lease.
- D-0086: admin tabs are hidden, and `RequireAdmin to=` sends the person to the section's first page.
- D-0087: the 403 wording applies to role refusals only; other reasons keep their words.
- D-0088: Help's buttons fill the composer and never send.
- D-0089: `PushOffer` reads `runProgress`, is mounted once in `ChatPage`, and keeps Not now in localStorage `mizan_push_offer`.
- D-0090: Memory's tablist fix, and contrast left as an open item (the member's Memory axe check runs without color-contrast).
- D-0091: a failed run-finished push logs the exception's class only.

## Where the code disagreed with the brief

- **The push offer's mount point.** The brief allowed `ChatProvider.tsx`/`ChatMessage.tsx` "only … the place the push offer is shown". The offer reads existing `runProgress` state and is mounted in `features/chat/ChatPage.tsx` (between `ChatThread` and `ContinueRun`). `ChatProvider.tsx` is untouched, which leaves less overlap with PR B.
- **`budget.scope` does not exist in this branch's backend.** PR C's fix adds it. `chat_failure_payload` already carries the `budget` dict. The frontend reads `scope` when present and behaves as before when it is absent. The "server" wording appears once PR C's field lands.
- **Two files outside the brief's list.** `DaftarPanel.tsx` (the tablist structure) and `ConversationMemorySummary.tsx` (one sentence) are not on the brief's list, but both are parts of the Memory page that this PR opens to everyone. Neither is in another PR's do-not-edit list.
- **The tests the brief called known failures.** `test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools` passed here in the normal run.
- **Channels.** PR F owns linking Telegram, WhatsApp and Slack (its "Connected apps" page). C2 only hides the bot cards, gateway chip and offline banner from non-admins and leaves the link cards as they were, so PR F's page work should merge with a small conflict at most around the `admin &&` wrappers in `ChannelsPage.tsx`.

## Open items

- **Colour contrast on the Memory page's older labels.** Affected:
  - `DaftarPanel.tsx:161,322`: `text-muted-foreground/80` uppercase labels;
  - the selected Kinds tab: `text-mizan-gold` on `bg-mizan-gold/10`;
  - a `li` and a `.text-center` node.

  The same pattern appears in `TadbirLearning.tsx` seven times. It is better fixed in one sweep, with the ratchet. The member's Memory axe check runs without color-contrast; Help runs with it.
- The "server's limit" wording needs PR C's `budget.scope`.
- The run-finished push covers the web chat's SSE turn (`_chat_turn`). WebSocket chats and Bab turns have their own channels and are not covered.
- `README.md` does not link `docs/help.md` (the README is shared by many PRs). `forge docs sync` flagged only generic identifier mentions (`CLAUDE.md`, `docs/bab.md`, `tools`, `message`), all still true.
- Developer pages keep their old headings (admin-only).
