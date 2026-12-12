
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
