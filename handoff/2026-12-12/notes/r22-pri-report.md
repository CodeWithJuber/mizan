# PR I: Wide Research: report

Worktree `/home/user/wt/mizan-wide`, branch `ccr-7b6d230e-z77qst-wide`, from `origin/main` `cc0f68b`.
Built on the branch as it is: main (PR D merged since) was not merged in, as told. Last SHA: `2c125db`.

## Agreement (written before the code)

Backend package `backend/wide/`:
- `plan.py` (pure): items from a list in the person's words, a pasted table (Markdown pipes or
  tabs), a CSV (stdlib `csv`); column checks (1-12 columns; name 1-60 chars; type
  text|number|date|url|yes-no; description <= 200); the row JSON schema (jsonschema,
  additionalProperties false); `check_row(report, columns, opened)`: the last fenced JSON block
  with a `row` key, checked against the schema; a cell counts only with a value, a source link the
  helper itself opened (`research.collecting`) and a quoted sentence, else "not found"; the cost
  estimate (items x learned cost of one row, run cap, money left; refused over the money left).
- `store.py`: `private/<sha256(owner)>/wide.sqlite3`: runs and items. Run states proposed |
  queued | running | done | stopped | capped | failed; item states waiting | working | done |
  failed | skipped.
- `run.py`: the run inside one top-level agent run (a `wide` branch beside Deep research's in
  `BaseAgent._execute_run`): up to `MIZAN_WIDE_PARALLEL` (4, 1-8) helpers, each one `subtask`
  (profile `explore`, reads only) through `_execute_tool_safe` with `research.on_angle` +
  `research.collecting`; the run cap an Iqtisad envelope; a spending-limit refusal stops the rest;
  finished rows stay, working rows wait again when the run resumes.
- Queue: one `retry_safe` task per run, key `wide:<owner>:<run>:<generation>`.
- Routes (owner only, another person's run 404): `POST /api/wide`, `GET /api/wide`,
  `GET|PATCH /api/wide/{id}`, `POST /api/wide/{id}/start|retry|stop`, `GET /api/wide/{id}/export.csv`.
- Tool `wide_research` (found through `mizan_discover_tools`, never pinned): proposes only.
- Frontend: `/research/wide`, `features/wide/{logic.ts,WideCard.tsx}`.

## 1. Commits
- `3e562ce` feat(wide): wide research runs one read-only helper per item into a checked table
  (backend, tool, queue, routes, 28 pytest tests, Vitest reducer spec, card and table components).
- `14381cb` fix(wide): hold the run cap at Iqtisad admission so parallel helpers cannot pass it (D-0091).
- `f40e714` fix(wide): items keep their origin and every helper reads its item as fenced data (D-0092).
- `9c46dde` fix(wide): the card gets every row, and nothing a page said reaches the log (D-0093).
- `2829fb3` feat(wide): the Wide research page, its route and the browser tests.
- `19dcfe6` docs(wide): admin settings, task queue, Iqtisad, Mahw, research, CHANGELOG, CLAUDE.md
  (Key Files line, routes 439 -> 447), DESIGN.md axe list, a 9 kB size budget for the page.
- `31c406a` feat(wide): an answer names the tables it proposed (`usage.wide_runs`), so the chat can
  show their cards, also when the chat is opened again (D-0094).
- `d48249a` fix(wide): erasing a chat or an account stops its working helpers (D-0095).
- `2c125db` fix(wide): what the helpers read is never a training candidate (D-0096).
- First review (BLOCK) fixes, see "Review fixes (first review)" at the end:
  `318a32a` (quotes checked against the fetched page), `e33ac96` (the deen never from the web,
  no run verified wholesale; D-0097, D-0098), `930ae66` (findings 3–8 and the page; D-0099–D-0102).

## 2. What a person can now do
- Ask in chat for a table ("Find the founders, funding and pricing of these 40 companies"). The
  agent finds `wide_research` through `mizan_discover_tools` and *proposes* a run: items from
  the person's own list, a pasted table, an attached CSV, or one search; columns with a
  name, a type (text/number/date/url/yes-no) and a description. Nothing runs yet.
- See the proposal as a card: each item with where it came from (you / your file / found by a
  search, so found items are checked before Start), the columns (editable), and the cost
  estimate (items x the learned cost of one row, the run cap, the money left).
- Press Start. Start is refused (402 `wide_over_budget`) with the numbers when the estimate is
  over the money left.
- Close the tab: the run goes on as a queued task with the person's default agent. Up to
  `MIZAN_WIDE_PARALLEL` helpers work at once, each a fresh read-only helper for one item. The
  person is told once when the run ends (Web Push, Telegram, Slack, WhatsApp via `_bab_notify`).
- Follow a live table at `/research/wide` (a link from Automations -> Queue). Rows show waiting,
  working, done, failed or skipped. Each found cell links to the page it came from, with
  the quoted sentence beside it. A cell without a source reads "not found".
- Stop a run (with a confirm). Retry failed and skipped rows (priced and refused like Start).
  Export the table as CSV (value, link and quote per column; formula cells written as text).
- Delete the chat: its runs are erased and their working helpers stop. Account deletion
  (`wide.run.erase`, once PR C's hook calls it) removes the file and stops every helper.

## 3. Tests (each failed first)
Backend `tests/test_wide.py` (41 tests):
- `3e562ce`, 28 tests: plan, columns, row schema and source rule, estimate, per-row spend, helpers
  per item, parallel cap, restart resume, cost cap, spending limit, Stop, Retry, the injected
  instruction, the hybrid-mode helper, Mahw, owner-only routes (404), the queue as owner +
  notice, CSV formula escaping, tool discovered and never pinned. They were written with the
  package in the session before the container restart. Their first-failure output is not
  in this session's record.
- `14381cb`: `test_a_run_cap_is_held_at_admission_even_with_no_spending_limit`,
  `test_parallel_helpers_cannot_pass_the_run_cap_together`, `test_parallel_helpers_never_pass_the_run_cap`.
  They failed first with `AttributeError: bind_cap`, and with a run that cost $0.1247 against a
  $0.10 cap while cost was still counted afterwards.
- `f40e714`: `test_items_carry_where_they_came_from`, `test_an_item_is_the_persons_only_where_their_own_words_name_it`,
  `test_a_brief_names_one_item_and_fences_it_and_its_context`, `test_items_the_lead_adds_beyond_the_persons_words_are_marked_found`
  (+ stronger assertions in the hybrid-mode test). They failed first with `KeyError: 'origin'`,
  a missing `plan.named_in`, and the item name outside any fence. The hybrid test failed
  `('hybrid', 'plan') != ('llm', 'plan')` when the helper's angle binding was removed.
- `9c46dde`: `test_a_plan_and_an_edit_answer_with_every_row_for_the_card` failed `assert 50 == 80`.
  `test_what_a_page_said_never_reaches_the_log` failed with the address and phone number in
  `caplog.text` (the helper's report, its error, and the jsonschema message quoting the value).
- `31c406a`: `test_an_answer_that_proposed_a_table_names_its_run_for_the_card` failed with no
  `wide_runs` in the usage; `test_the_agent_run_hands_a_wide_request_to_the_run` now also asserts
  that no `wide_runs` appears there.
- `d48249a`: `test_deleting_the_chat_stops_its_working_run` and
  `test_erasing_the_account_stops_its_runs_and_leaves_no_file` failed first with
  `AttributeError` (no `run.forget_chat`/`run.erase`; Mahw only deleted rows while the helper
  kept working until the 3 s timeout).
- `2c125db`: `test_what_the_helpers_read_is_never_a_training_candidate` failed
  `[(True, False)] == [(False, True)]`: under `training: on` a helper's run could still capture.
Frontend:
- `frontend/src/features/wide/logic.spec.ts`: 17 Vitest tests (reducer, offers, cell words,
  estimate sentence, errors, found items). "says how many items the cap pays for" failed first.
- `frontend/e2e/wide.spec.ts`: 3 tests x desktop + phone, with axe. Covered: plan -> edit
  columns -> Start -> live table -> Retry -> CSV, the refusal over budget, and found items with
  Stop. All 6 passed on their first run (they were written after the page).

## 4. Checks (output tails)
- `ruff check backend/ tests/`: `All checks passed!`
- `ruff format --check backend/ tests/`: `639 files already formatted`
- `PYTHONPATH=backend:. mypy backend/`: `Success: no issues found in 377 source files` (at `2c125db`)
- Set 1 (test_wide, test_iqtisad, test_api_reference, test_dynamic_tool_catalog, test_chat_sse),
  scratch data dir, at `d48249a`: `203 passed in 74.94s`
- Set 2 (test_mahw, test_research, test_subagents, test_task_queue_reliability,
  test_runtime_settings) at `d48249a`: `116 passed in 17.56s`
- Set 3 = set 1 with `MIZAN_DATA_DIR=/proc/mizan-nope` (test_wide as at `2c125db`):
  `1 failed, 203 passed in 70.65s`. The one failure is the known one on main,
  `test_chat_sse::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools`.
- Final set at `2c125db` (test_wide, test_mahw, test_research, test_subagents, test_iqtisad):
  `139 passed in 18.70s`
- Set 4 (test_approval_categories, test_unattended_approvals, test_agent_activity,
  test_background_jobs, test_task_queue) at `31c406a`: `105 passed in 14.39s`
- `masalik_network.json` sha256 `c72ae4cf…b162` before and after every run (unchanged).
- During the final set the kernel killed a process for lack of memory (machine-wide limit,
  shared with the other agents). The set itself reported no failure.
- `python3 scripts/api_reference.py`: no diff, `447 routes`; CLAUDE.md says 447.
- Frontend (at `2829fb3`/`31c406a`; nothing in `frontend/` changed after): `npm run typecheck`
  exit 0; `npm run lint` exit 0, no warning in the new files, `Raw palette colour classes: 1526
  (allowed 1526)`; `npx vitest run src/features/wide` 17 passed; `npm run test:utils` all passed;
  `npm run build` exit 0; `npm run size` every budget passes (Wide research page 6.89 kB of 9 kB,
  App shell 173.35 of 190 kB, Chat 59.34 of 70 kB); Playwright `e2e/wide.spec.ts` 6 passed
  (desktop + phone, axe), `--trace off`, with the local config copy deleted afterwards.
- `forge precommit` before each commit: `staged changes pass` (warn level: doc links only).
- `forge docs sync` (per commit): its STALE findings are only links to the changed files (CLAUDE.md,
  admin-settings.md, .size-limit.json); none is a wrong claim. With `--base cc0f68b` it lists many
  docs. They name touched files or classes (`backend/agents/base.py`, `Lisan`), but none
  makes a claim about wide research. `forge handoff` written (`.forge/state.md`, not committed).
- Known: `test_stop_cancels_the_working_helpers_and_skips_the_rest` run *alone* in a cold process
  can hit its 3 s bound: the first `plan.check_row` fits Amanah's model, which takes more than 3 s
  on this loaded machine. This is the same before `d48249a`. In the file run (as CI runs it) an
  earlier test warms the fit, and it passes. `d48249a` moved the check off the event loop.

## 5. Libraries
None added. stdlib `csv`; `jsonschema` was already a dependency.

## 6. Decisions (`.forge/decisions.md`)
- D-0087: one queued top-level agent run per wide run; each item one `explore` subtask.
- D-0088: a cell counts only with a value, a link the helper opened and a quoted sentence, and
  only when Amanah finds no instruction in it.
- D-0089: money: `iqtisad.bind_part` per row; learned per-row cost `wide:item:<model>` with a
  $0.05 prior until 3 rows are paid for.
- D-0090: the sidebar link and the chat card wiring belong to PR C / PR B (below).
- D-0091: the run cap is an Iqtisad envelope (`bind_cap`) held at admission for every call.
- D-0092: items carry their origin (person | file | found). Only the person's own typed words
  make an item theirs. Every item and its context are Amanah-fenced in the brief.
- D-0093: a failed row is logged by its number with a fixed reason, the exception class, or the
  subtask's status and code, never the helper's words.
- D-0094: an answer names the runs it proposed in `usage.wide_runs`.
- D-0095: erasure stops the work. Delete first, then cancel the live helpers on their own
  loop. The store never writes an erased file back. A helper's answer is checked and written
  in one worker thread.
- D-0096: the helpers run under `stateless.no_training`: what they read is outside text.

## 7. Security notes
- Owner-only: every route opens only the caller's own `private/<sha256(owner)>/wide.sqlite3`, so
  another person's run id is 404 `wide_not_found` (tested). Every list is paginated (`PAGE_MAX` 200).
- Outside text is data. Items found by a search, a pasted table, a CSV, a page a helper read,
  and a helper's own report are all fenced by Amanah. Each brief names one item, fenced with
  its context. An injected instruction neither changes the columns nor starts a tool (tested).
  Found items are marked `found` and shown before Start. Helpers are read-only (`explore`,
  plan mode). `wide_research` only proposes. What the helpers read is never a training
  candidate, even with `training: on` (`stateless.no_training`, tested).
- Money: the estimate is shown before Start, and Start/Retry are refused over the money left.
  The run cap is held at Iqtisad admission for every helper call, so parallel helpers cannot
  pass it together (tested: cost <= cap with 4 at once). A refused item costs nothing (tested).
- Logs: a failed row is logged by number, a fixed reason, the exception class, or status/code.
  A page's words (an address, a phone number) never reach the log (tested).
- Erasure: Mahw erases a chat's runs, and account deletion removes the file. Both stop the working
  helpers (thread-safe cancel). Every later read or write checks the file under the store lock, so
  nothing recreates it (tested). `secure_delete` is on.
- CSV: a cell starting `=`, `+`, `-`, `@` is written with a leading `'` (tested).
- No secret-shaped literal was added. Test credentials are built at run time.

## 8. Changes needed in files other PRs own (exact)
- PR B, `frontend/src/components/ChatMessage.tsx`: show each proposed table under its answer.
  - Add `lazy, Suspense` to the React import.
  - Below the imports, add:
    `const WideCard = lazy(() => import("../features/wide/WideCard").then((m) => ({ default: m.WideCard })));`
  - Next to `<SourcesAndChecks meta={msg.meta} … />` (line ~852), add:
    `{msg.meta?.wide_runs?.map((runId) => (<Suspense key={runId} fallback={null}><WideCard runId={runId} /></Suspense>))}`
  - `MessageUsageMeta.wide_runs` is already in `types.ts`.
  - Until this lands, the run is reachable from `/research/wide` and from the notice.
- PR C, sidebar: on this branch the `PLACES` list is in `frontend/src/app/AppSidebar.tsx`.
  - Add `Table2` to its `lucide-react` import (it exists in the installed lucide-react).
  - After the Library line, add:
    `{ to: "/research/wide", label: "Research", icon: Table2, match: "/research" },`
  - CLAUDE.md's "six-item sidebar" then reads seven.
- PR C, `backend/security/erasure.py` (not on this branch): the account-deletion hook calls
  `from wide import run as wide_run` then `wide_run.erase(owner)`. That call is synchronous, so
  use `await asyncio.to_thread(wide_run.erase, owner)` in an async hook. It removes
  `private/<sha256(owner)>/wide.sqlite3` and stops that person's live helpers.

## 9. Owner-only steps
- Optional settings (System settings): `MIZAN_WIDE_RUN_USD` (2.00), `MIZAN_WIDE_MAX_ITEMS` (100),
  `MIZAN_WIDE_PARALLEL` (4, 1-8).
- One real run with a provider key: 5 to 10 items. Check the learned per-row cost, the notice and
  the CSV. The tests use stub helpers, and real searching costs money.
- After merging with other PRs that add routes: regenerate `docs/api-reference.md` and
  `docs/openapi.json` (`scripts/api_reference.py`) and set the route count in CLAUDE.md. Set
  `frontend/.color-ratchet.json` to the merged count.

## 10. Next / open items
- The PR B / PR C wiring above.
- Open item, not my file: `backend/agents/research.py:421` logs `str(result)[:300]` of a
  sub-agent's result. This is the same leak pattern 9c46dde fixed for wide research (a page's
  address or phone number in the log).
- Not merged with main (PR D merged after this branch started), as told.

## Review fixes (first review)

Review of 2c125db: BLOCK (3 blocking, 5 should-fix). All eight fixed, each test first.
Commits: `318a32a` (finding 1), `e33ac96` (finding 2), `930ae66` (findings 3–8 and the page's part of 1, 2, 5).
Fail-first evidence: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/i-failfirst.txt` (logs beside it).

| # | Finding | Fix | Test (failed first) |
|---|---------|-----|---------------------|
| 1 | Quotes never checked against the page | `backend/agents/research.py:98,294` `Opened`/`note_opened` and `backend/wide/plan.py:332` `check_row` keeps a cell only when `on_page(quote, page)`, else `not_verified`/`no_source`, da'if, exported without a source. Page: `frontend/src/features/wide/logic.ts` `cellText` says "not verified" (it said "not found") | `tests/test_wide.py::test_a_cell_is_found_only_when_its_quote_is_on_a_page_the_helper_fetched`, `…not_verified_against_its_page_is_exported_without_a_source`, `tests/test_research.py::test_note_opened_reads_fetched_urls_and_never_a_search_list`, `…search_only_listed_is_not_a_source`: reproduced after the restart on 2c125db + these tests, 3 failed on their assertions (a listed link counted as opened/cited), the 4th errored only because the export lacks `ruh_model/` (`i-f1-fail-*.log`); Vitest "says 'not verified'…": `expected 'not found' to be 'not verified'` |
| 2 | Quran/hadith/rulings not handled; run marked verified | `backend/wide/plan.py:426` `reading` (Qasd `deen`/`ruling` facets over request, columns, items), `backend/wide/run.py:431` `_source_cell` quotes MIZAN's own source by reference (sahih), no helper, no search, no model; `summary` ends with the scholar referral; `_isnad` counts each cell's grade, no `task_verified`; 409 `wide_deen`. Page: the plan card shows `run.deen.message` before Start (`WideCard.tsx`, `deenWords`); e33ac96 said so but only the 409 carried it | 5 failed first (task_verified true, KeyError 'deen', altered Ayat al-Kursi kept as hasan, helper started for an ayah item); Vitest `deenWords` |
| 3 | A page could make a helper write the person's store | `backend/security/approvals.py:51` `wide_research` out of `READ_ONLY_TOOLS` (execute: asks per mode, held unattended, Amanah hold); `backend/agents/base.py:529` `in_sub_agent()`; `backend/skills/builtin/wide_research.py:107` refuses inside a helper; `:43` `_own` strips Amanah-fenced regions and `:54` `_persons_words` is empty inside a helper, so a page's or a brief's items are `found` | `tests/test_wide.py:1424` asks/held, `:1437` Amanah hold (failed with the old READ_ONLY entry restored: no `amanah_blocked`), `:1470` helper refused (it got a run id), `:1490` EvilCorp/Adyen `found` not `person`; `:1348` READ_ONLY assertion flipped to `not in` (it asserted the bug) |
| 4 | Cut-off helper spends unrecorded money | `backend/api/iqtisad.py:607` `Ticket.part` + `held` in the part (`:123`, released at `:617`); `backend/wide/run.py:549-560` on cancel charges part usd + held to the item and run (`store.charge`, `backend/wide/store.py:378`), or as the stopped row's cost | `tests/test_wide.py:540`: cost 0.0 vs 0.08474 first; now cost = billed + held, and the resume keeps ledger + held ≤ cap |
| 5 | Each Retry got a fresh cap | `backend/wide/store.py:468` `retry(extra=)` adds only `extra` to the run's cap (`:495`); `backend/api/main.py:7124` `WideRetry`, `:7531-7563` prices the rows, 409 `wide_retry_over_cap` with `extra_usd` and `retry` (`wide.run.retry_cost`, `run.py:293`) unless the request carries `extra_usd ≥` it. Page: `WideTable.tsx` confirms "Allow $X more" with the server's words and resends that figure (`retryExtra`, `api.retry(id, extra)`) | `tests/test_wide.py:1236` (TypeError: no `extra`), `:1247` (200 with cap 2.1, now 409 then 200 with cap raised by exactly extra), `:1269` (cap 2.05 vs 1.0); Vitest `retryExtra` |
| 6 | CSV header not formula-escaped | `backend/api/main.py:7617` header through `safe()`; `safe` also escapes after leading spaces/U+3000 and NFKC full-width forms | `tests/test_wide.py:1277`: `['=HYPERLINK(…' ] != ["'=HYPERLINK…"]` first |
| 7 | One person could fill all queue slots | `backend/runtime_settings.py:445` `MIZAN_WIDE_RUNS_PER_PERSON` (1, range 1–8), `backend/wide/run.py:280` `runs_per_person` (None for admins), `backend/wide/store.py:299` `_room` inside the store lock at Start and at a Retry of a finished run, `backend/api/main.py:7129` 409 `wide_busy` in plain words | `tests/test_wide.py:1296`: second Start 200 first, now 409 `wide_busy`; an admin is not limited |
| 8 | Stop test 3.01 s alone (Amanah cold load) | `tests/test_wide.py:284` module fixture `amanah_loaded` (one `amanah.neutralize` call) on the Stop, delete-the-chat and erase-the-account timed tests; no limit raised | Stop test alone: TimeoutError, 4.37 s call (`i-f8-fail.log`); now passes alone |

Open item decided by the coordinator: the `agents/research.py:421` log is on main, not in this diff; listed as a known limit in `docs/research.md` and `docs/wide-research.md` (Logs).

### Checks run (after the fixes)

All after the last code change, from `/home/user/wt/mizan-wide` (logs in `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad`):

- `MIZAN_DATA_DIR=$S/data-i flock pytest.lock pytest tests/test_wide.py tests/test_iqtisad.py tests/test_research.py tests/test_mahw.py tests/test_api_reference.py`: **123 passed in 46.79s** (`i-r1.log`)
- `… tests/test_approval_categories.py tests/test_unattended_approvals.py tests/test_subagents.py tests/test_dynamic_tool_catalog.py tests/test_amanah.py`: **146 passed in 28.85s** (`i-r2.log`)
- `… tests/test_runtime_settings.py tests/test_tabayyun.py`: **42 passed in 9.99s** (`i-r3.log`)
- `MIZAN_DATA_DIR=/proc/mizan-nope … tests/test_wide.py tests/test_iqtisad.py`: **79 passed in 31.34s** (`i-r4.log`)
- test_wide includes the hybrid-mode runs (real read-only helpers; a deen table in hybrid mode) and the test default (`llm`).
- `ruff check backend/ tests/`: All checks passed; `ruff format --check backend/ tests/test_wide.py`: 394 files already formatted; `PYTHONPATH=backend:. mypy backend/`: Success: no issues found in 377 source files.
- Frontend: `npx vitest run src/features/wide/`: 24 passed (7 failed first, `i-fe-fail.log`); `npm run typecheck`: exit 0; `npm run lint`: exit 0, no warning in `features/wide`, colour ratchet 1526 (allowed 1526); `flock build.lock npm run build`: built, exit 0; `npm run size`: exit 0, every budget under its limit.
- `forge precommit`: staged changes pass (22 files); `forge docs sync` / `forge docs impact --since e33ac96`: clean; `forge handoff` written (`.forge/state.md` not committed). Both `masalik_network.json` files unchanged (`git status` clean after every run). Commit-gate rule checked by hand on the added lines (a test's ContextVar handle renamed `mark` so no `token` name takes an 8+ character value).

### Chosen differently, and why

- Findings 3–8 and the page in one commit: the docs, CHANGELOG and `docs/wide-research.md` lines cover several findings each, and the rules want docs in the same commit as the code.
- The retry yes is to the server's figure: a request carrying more than `extra_usd` raises the cap by `extra_usd` only, never by the client's number (D-0101). A table about the deen retries free (no model call).
- The cut-off charge is the part's settled cost plus its in-flight reservations (an upper bound, as Iqtisad charges any cut-off call), not an estimate (D-0100).
- Administrators have no per-person limit (they set it); the limit counts queued and working runs, checked atomically under the store's lock (D-0102).
- `_own` strips only Amanah-fenced regions from the person's turns, not every quoted span: the person's own pasted list stays theirs, as the rules say; a page's text reaches the chat only fenced (D-0099).
- The page links only `http`/`https` sources and values (`link()`); the backend already keeps only fetched pages, this guards the page against any other scheme.
- Not done: helpers bind `no_training` but not `no_learning` (noted earlier, not a finding of this review). The probes P2/P7 in `iprobe` now fail as intended (they asserted the old behaviour).

## Review fixes (second review)

Commits: `6dc8074` (R1, by the first builder, checked here), R2 `b901bc3`, R3 `7990cb7`, R4 `c251971`, and a typing fix on R2.
Fail-first logs: `i2-r2-fail.log` (13 failed before R2's code), `i2-r3-fail.log` (Arabic names refused as "Two columns are both called"), `i2-r4-fail.log` (3 Vitest failures on the old wording).

**R1 (checked, complete).** `check_row` with an item: the reviewer's WEAK probes (value "Elon Musk" with quote "Stripe", number with quote "the company", one-letter quote) all come out `not_verified`; a true value in its own sentence is hasan; a yes or no is da'if "reading"; summary, table and CSV tell the three apart.

**R2.** Rule: a column asks for scripture when Qasd's quran+hadith recipes together are the MAP class on its name and description (converse a class), or the deen/ruling facet reads it (`plan.asks_for_scripture`). A surah is an item reference by the source's own names with the article, Arabic/Devanagari script or an ayah number (`quran.named_surah`). `plan.scripture` adds Iqtibas (4+ words in an edition, evidence > 0) and the hadith index (5+ words, `about` > 1/2). A cell in a scripture column is always refused; a web run warms both indexes first (best effort).
Tests that failed first: column reading in 7 scripts/wordings, surah references, neutral surah table, English ayah/hadith wording, column-level refusal, combined web-link test, warm-up.
Cannot catch: one-word column names ("Verse", "Hadith", "Surah", "Dua", "Tafsir": Qasd reads them as conversation) except through values/items; bare "Company mission" reads as scripture (table stops before Start, rename); ayah/hadith reworded beyond the indexes' words, under 4/5 words, or while the indexes are not loaded (then only the column rule); bare "Ibrahim"/"Noor" items are ordinary names.

**R3.** Key = NFKC-folded letters, digits and marks in any script, else `column_<n>`. Stored keys are never recomputed (test with a legacy "column" run). Cannot catch: two names differing only by punctuation still collide (refused).

**R4.** Chose wording: "About $X ... a guess" and "never more than $Y", admins told their own limit does not apply but the cap does. Regression test: spend passes the estimate, never the cap, admin included. Cannot catch: a different model's price after Start is not re-shown.

Checks: ruff and format clean; Vitest 400 passed; test:utils, build, size 33.96 kB ok; test_wide + iqtisad + research + api_reference + chat_sse (hybrid env) 224 passed; mypy and the /proc/mizan-nope run: see below.
mypy: Success after the typing fix; /proc/mizan-nope: test_wide + hadith_index + iqtibas + fihris + sidq 146 passed.

## Review fixes (third review)

Commits (one per finding, nothing pushed): item 1 `bef83d0` (D-0313), item 2 `b18a0c2` (D-0314), item 3 `6a812e0` (D-0315), item 4 `4c66204` (D-0316), item 5 `829c481` (D-0317), item 6 `892aa8e` (D-0318). Fail-first logs: `i3-r1-fail.log` (11 failed), `i3-r2-fail.log`, `i3-r5-fail.log` (11 failed), `i3-r6-fail.log` (4 failed); items 3 and 4 failed on the committed source before their fixes (12 failed / 8 passed for item 3).

**1. Fail open without indexes.** Rule: without the Quran, hadith and Fihris indexes loaded (`plan.sources_ready()`), a helper's free-text cell is not kept (`sources_not_loaded`); numbers, dates, links stay. One bounded warm-up wait (F5). The card says so before Start. Cannot catch: a harmless page's text column stays empty until the sources load.

**2. One-word scripture column names.** Rule (`backend/wide/scripture_words.py`): a column name asks for scripture when MIZAN's own measures say so: request-seed rate ratio (z >= 1.645, with stems), its parsers (surah/ayah words, hadith cues), or the source texts' word rates (>= 10x English, only when loaded). The Qasd per-word and Iqtibas single-word routes were measured and rejected (Verse -0.72, Dua -3.55 against Founders -4.2). Measured: five scripts 49 of 56 read. Misses: "Sunnat" (Roman), तफ़सीर / तफसीर / कुरान / सुन्नत (Devanagari), سنت (Urdu), سنة (Arabic). Over-refusals among 207 ordinary names: "text", "Quote of the CEO", "Prayer room", "Sunnah Foods owner", "Fasting" (only with sources loaded), plus "Company mission" and "Mission statement" via Qasd's recipe. Each refused column names itself on the card (item 5) so it can be renamed. Documented in `docs/wide-research.md`. The re-review judges it.

**3. Surah spellings.** Rule: a loose key (letters only, doubles collapsed, e->i, o->u, final h dropped, joined article stripped) indexed beside the exact names; ambiguous keys dropped; a bare name counts at 4+ letters. Fatiha, Al-Fateha, Alfatihah, Yasin, Ya-Sin, Maryam, Ikhlas, An-Noor, Surah Yaseen are references; "Noor Ahmed", "Ibrahim Ltd", "Maryam Bakery", "Sad", "Nas" stay names. Cannot catch: a bare "Ibrahim" is now a surah (stated false positive); spellings further than the loose key.

**4. Roman Urdu Basmala / helper text found as an ayah.** Rule: a helper text cell Fihris `find` returns (words of the ayah, or `Index.covered` > half of distinctive information; Roman text also read in Devanagari) or the hadith index finds is scripture; Fihris is warmed and required. Real-editions measurement: the reviewer's Roman Urdu Basmala found (0.60), Hindi basmala, English "Bismillah...", "Our Lord, give us good..." found; ordinary lines, "God is merciful...", "Patience is a virtue...", the Roman Hindi 2:156 paraphrase not. Limit: the small test fixture cannot hold the Roman Basmala (comment in the test); a paraphrase far from every view passes. F3 ("In the name of the company, the board approved the merger.") was measured: not flagged, coverage 0.21.

**5. "Company mission".** Rule: `plan.scripture_columns` decides per column (kind text, ruling, deen); only that column is filled from MIZAN's sources by the item's reference, left out of every helper's brief; the rest runs on the web; `plan.reading` makes a whole table deen only from the request or an item naming a reference. The card names the column (`run.scripture_columns`). A table of only such columns with none asking for text starts nothing (409 `wide_deen`). My own R2 tests that expected a whole-table reading from a column alone now assert `reading is None` and the per-column map (two tests adjusted, said here). Cannot catch: a column that is scripture by its values only.

**6. By / 2010 residual.** Rule: a text value needs an informative word (`gharib.informative`: above the average running word of its language; "by" 5.41 nats is below the English floor 7.51; `ahl_dhikr.information` put "by" above its average, so it was not used); a number cell needs an informative word of its column's name or description (or a Qamus translation) in the same sentence. Tests that failed first: "by", "in", "was" as Founders, Funding=2010 from "founded in 2010"; kept: Funding 9.4B from "has raised", "raises", number column Founded=2010, date unchanged. The number-format test now uses a column describing every sentence's words (assertions unchanged). Cannot catch: a number said in words sharing nothing with its column (no NLI route: not always loaded, and a helper-written hypothesis would be MIZAN's claim); a stop word inside a longer value is fine by design.

**F4 (not addressed).** Cells of runs saved before these rules keep their stored hasan grade; they are not re-graded. Say so if a re-check is wanted.

Checks: `ruff check`/`ruff format --check` clean; `mypy backend/`: Success, 378 files; `tests/test_wide.py` 172 passed with `data-i2`, with `MIZAN_DATA_DIR=/proc/mizan-nope` and with `MIZAN_ORCHESTRATION=hybrid`; sidq + iqtibas + hadith_index + fihris 64 passed with data-i2 and with /proc/mizan-nope (`i3-suites.log`); wide Vitest 31 passed and `npm run typecheck` passed after item 5 (card unchanged since); `frontend/e2e/wide.spec.ts` updated, never run (no Playwright); `forge precommit` pass (warn only) on each commit.

## Review fixes (fourth review)

Commits (nothing pushed): N1 `9d848d9` (D-0319), item 2 `9a73366` (D-0320), item 3 `d4c8d67` (D-0321), item 4 `df1ace8` (D-0322), item 5 `38c1ae0` (D-0323).
Failing-first: all new tests were run on `892aa8e` (a detached worktree with the new test file): `i4-fail.log`, 35 failed / 201 passed (N1: 8 cells, item 2: 15, item 3: 8, item 4: 1, item 5: 5; two of the failures were my own test's mistakes, fixed before the fix commits: a "Ruling" case and sentences with no item name).

**N1.** Rule: with the sources not ready, a number, date, url or yes-no cell keeps only the one sentence that holds its value (`plan.lone_sentence`), at most 240 characters and with no Arabic script; otherwise the cell is dropped as `sources_not_loaded`. The bound is a judgement (about two card lines; every value sentence in the tests is shorter; Ayat al-Kursi's English is over 400). Tests (one per cell type, number, date, url, yes-no, each with the ayah beside the value, plus an Arabic and a long variant per type, plus a with-sources test that keeps the whole span). Cannot catch: a short scripture sentence that itself holds the value.

**Item 2.** Rule: a surah name reads as a surah only with the word surah/sura in any script, an ayah number or n:m, or the article that marks a surah's own name. Ibrahim, Yusuf, Maryam, Luqman, Taha, Yasin, Fatiha, Ikhlas, Younus, Hud, Muhammad, يوسف, यासीन are names; "Surah Yusuf", "سورة يوسف", "सूरह यासीन", "Yusuf 12:4", "Maryam 19", "Alfatihah", "الفاتحة" are surahs; a table with seven prophet-named people starts. My own spelling tests now use "Surah Fatiha" etc. Cannot catch: an article name that is also a name ("Al-Hadid" company).

**Item 3 (measured, real editions).** Root cause: `Index.covered` counted only query words some Quran view uses, so an ordinary sentence's information was one word ("है।", "हुई"). Now every informative word (Gharib) counts by its information, numbers count, more than half must be held and at least two words; a Roman-script fallback needs two shared informative Latin words that are more than half of what the views read. Before / after (same 96 ordinary sentences: reviewer's 6 Hindi + 30 each hi, ur, en from Lughah's Tatoeba corpus): Hindi 14 of 36 to 0; Urdu 2 to 2; English 3 to 1; total 19 to 3. Recall: 150 edition ayahs of 6+ words (Saheeh, Hindi, Jalandhry): 150 of 150 before and after; nine item-4 probes: 5 before, 6 after (Roman Urdu Basmala kept, Roman Urdu Ikhlas gained; Fatiha, Asr, Kursi and the Roman Hindi 2:156 stay missed as before). Column names "नाम" and "देश": the cause was the deen facet reading a bare everyday noun; a one-word name is now read by the facet only when `gharib.informative` (दुआ, नमाज़ still read). Cannot catch: 2 of 30 ordinary Urdu sentences that share two informative words with an ayah.

**Item 4 (30 labelled cells, 17 right and 13 wrong, `NUMBER_CELLS`).** Rules: any number in the sentence (2nd review): 13 wrong hasan; column word anywhere (3rd review): 8 wrong hasan, 4 right dropped, 13 right hasan; chosen, the number nearest a column word is hasan and every other number in the item's sentence is kept as the helper's reading (da'if, note `reading`): 0 wrong hasan, 13 right hasan, 4 right as readings, 0 dropped. No rule is better on both counts than dropping the unsure ones to da'if, so nothing is dropped. The third review's Funding=2010 test now expects a reading (said here). Cannot catch: a wrong number nearest a column word; two equally near numbers both read hasan.

**Item 5.** `scripture_words.spelled` (q as k, e as i, o as u, doubled letters once, final h dropped, apostrophes removed), tried only for a word no request used as written, against the same rate measure: Koran, Qoran, Qur'an, Qur’an now read; names read 47 to 49 of 67; ordinary names refused 15 to 13 of 135 (नाम and देश no longer). Not added, because no measure already in the code reads them: Sunnat, Fatwa, Fiqh, Dhikr, Ruling, Kalam, Wahy, Ilm, तफसीर, कुरान, سنت, فتویٰ, سنة, صلاة ("Sunnah" and "Scripture" read only with the sources loaded). Still over-refused: Company mission, Quote of the CEO, Prayer room, Meaning, Faith, Text, Faith-based, Prayer, Mission statement, Allah, Night, Religious affiliation, कीमत (loaded sources add Mosque, Charity, Fasting, Mercy, Prophet, Pilgrimage, Alms). The card names each, so it can be renamed.

Checks: ruff and format clean; `mypy backend/` Success, 378 files; test_wide + sidq + iqtibas + hadith_index + fihris 298 passed, test_api_reference + test_tadbir 221 passed, with `data-i2` and with `/proc/mizan-nope`; hybrid test_wide 234 passed; `forge precommit` pass (warn) on each commit. No frontend file changed, so no Vitest rerun. N6 (a `_public` Qasd cost per run read) is not changed.

## Review fixes (fifth review)

Commits on `ccr-7b6d230e-z77qst-wide` (nothing pushed): `5ee180f` (items 1 and 2, D-0324 and D-0325, one commit because both rewrite `plan.lone_sentence`), `fdb0861` (item 3, D-0326), `13281e9` (item 4, D-0327). Each commit carries its docs, CHANGELOG sentence and decision.

Failing first: the new tests run on `38c1ae0` gave 22 failed, 249 passed. Four of the 22 are the fourth review's own test, renamed `..._keeps_no_arabic_quote`: its long-sentence half used to expect the cell dropped and now expects the windowed clause (a deliberate change of my own assertion).

1. **Yes-no with the sources not ready.** Rule: the quote is the one sentence of the span that names the item (`ahl_dhikr.about` on the item's words); none names it: dropped as `sources_not_loaded`. Tests: the reviewer's input, the ayah second, ayah on both sides, and an item never named. Cannot catch: an ayah sentence that itself names the item.
2. **Value's own sentence.** Rule: only the clause holding the value, cut at `; , - : —` and the Arabic and Urdu comma (a comma or colon inside a number is no break), windowed to 80 characters (`plan.CLAUSE_LETTERS`, a judgement: one card line). Replaces D-0319's 240. Known limit, tested and documented: an ayah in the value's own clause keeps up to 80 characters of it.
3. **Hindi surah names, कुरान.** Devanagari is transliterated to Latin (`quran.translit`, ISO 15919 style) and matched on the consonant skeleton of the source's surah index (101 of 114 unambiguous); with सूरह/सूरा/सूरत only. Bare names, "सूरज", "सूरत सिंह" stay names, and the people list still starts. Root cause of कुरान: `reads_as_scripture` split Devanagari words at their vowel signs. Cannot catch: names whose skeleton differs from the Latin one, the 13 surahs sharing a skeleton.
4. **Wrong number nearest the column word.** Rule: a bare number directly followed by an informative word that is not the column's is disqualified, only when the sentence holds another number. On the 30 labelled cells: wrong hasan 0, right hasan 13, right as readings 4, dropped 0 (unchanged from the fourth review). Two variants rejected (see D-0327). Cannot catch: a lone wrong number, or one whose unit word is the column's own.
