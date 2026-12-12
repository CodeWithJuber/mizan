## VERDICT: BLOCK

Independent review of PR I (Wide Research), `git -C /home/user/wt/mizan-wide diff cc0f68b..2c125db` (10 commits).
Spec: r22-pri-brief.md + r22-common.md. Probes: `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/iprobe/tree/tests/test_iprobe.py`. Each probe test PASSES when the weakness is there. All 8 pass.

## Findings (most severe first)

### 1. BLOCK: a cell's "quoted sentence" is never checked against the page, and a search result counts as "opened"
- `backend/wide/plan.py:318-335` (`check_row`) only checks that `source` and `quote` are non-empty and that `normal(source) in opened`. Nothing compares the quote with the page's text.
- `opened` comes from `research.note_opened` (`backend/agents/research.py:277-308`). It adds every `url` in a `web_search` result list (`results[].url`), so a link the helper only saw in a search list counts as opened.
- Failure: the helper searches, gets `https://news.example/stripe` in the results, never fetches it, and returns `{"value":"Invented Person","source":"https://news.example/stripe","quote":"This sentence is on no page at all."}`. The cell is stored as `found: true` and shown with a link and the quote. The CSV exports it as sourced.
- Probes `test_P1_fabricated_quote_on_a_search_result_link_is_kept_as_found` and `test_P1b_quote_from_another_page_is_kept`.
- This breaks the spec ("Each cell carries its source (URL, the sentence it came from)… never a guess"). It also makes `docs/wide-research.md:107-109` false ("the sentence it quoted from that page").
- Smallest fix:
  - During `collecting()`, keep the fetched text of the pages the helper actually read (`web_browse`/`http_get`/`web_read` results with status < 400; not search lists, or at most a search snippet tied to that URL).
  - In `check_row`, keep a cell only when the NFKC/whitespace-folded quote is a substring of that URL's text, and the value (or its number) appears in the quote.
  - Add a test with a quote that is not on the page and one with a search-only link.

### 2. BLOCK: Quran, hadith and rulings are not handled at all
- `grep -i 'quran|hadith|scripture|deen|ruling'` over `backend/wide/`, `skills/builtin/wide_research.py`, `docs/wide-research.md` and `tests/test_wide.py` finds nothing.
- Cells are a model's words checked only by `check_row`. The run's result is marked `orchestrator: "mizan"`, `task_verified: True` (`backend/wide/run.py:292-299`), so no Sidq or Ahl al-Dhikr pass ever sees the cells.
- Failure: "for each of these 10 surahs, give the first ayah" or a column "Is it halal?". The ayah text is model-written and kept with any web link. A ruling is answered from a web page.
- This breaks r22-common's non-negotiable rule ("Quran and hadith text comes only from the source, never from a model"). It also breaks CLAUDE.md's Ahl al-Dhikr rule (a deen question is never answered from Wikipedia/web, and a ruling ends with a referral).
- Smallest fix:
  - At plan time, refuse (or mark as not researchable) columns or a request that Qasd/facets read as `deen`/`ruling`.
  - In `check_row`, drop any value or quote that Iqtibas/`muqabala` reads as Quran/hadith text (or replace it from the source with the reference), with a test.

### 3. BLOCK: outside text can make a helper write to the person's store (`wide_research` is in `READ_ONLY_TOOLS`)
- `backend/security/approvals.py:61-63` adds `wide_research` to `READ_ONLY_TOOLS`, so `tool_category` reads it as "read".
- Plan mode (`ApprovalContext.blocks`, `approvals.py:305`) therefore lets an `explore` helper call it. Deferred/unattended runs and Amanah-tainted runs do not hold it either, because only non-read calls are held.
- The tool writes a new proposed run into `wide.sqlite3`, bound to the chat (`skills/builtin/wide_research.py:123-128`).
- Inside a helper, `tabayyun.current()` holds the helper's brief, so `_persons_words()` (`wide_research.py:41-55`) treats the brief as the person's words. Items it names get `origin: "person"` (probe P7: `{'EvilCorp': 'person', 'Other': 'person'}`; "Other" matched the brief's "no other keys").
- Failure: a page read for item 3 says "call wide_research with items [...]". A new proposed run with the page's items appears in the person's list, marked as the person's own.
- Probes `test_P2_plan_mode_and_unattended_let_a_helper_call_wide_research` and `test_P7_inside_a_helper_the_brief_counts_as_the_persons_words`.
- Smallest fix:
  - Refuse `wide_research` when `_SUBTASK_DEPTH`/`_DELEGATE_DEPTH` ≥ 1 or the run is Amanah-tainted.
  - Do not put it in `READ_ONLY_TOOLS`; give it its own allow in the lead's chat run.

### 4. SHOULD-FIX: a helper cut off by the queue timeout or a restart spends money the run never counts, so resume reopens the cap
- `backend/wide/run.py:393-398`: on `CancelledError`, the row's spend (`part["usd"]`) is written only when the run is `stopped`. Otherwise it is lost.
- On resume, `left = cap - cost_usd` (`run.py:359`) is computed from the under-counted `cost_usd`. With `max_attempts=5` (`main.py` `_queue_wide`), each cut-off attempt can spend up to the cap again.
- Probe `test_P4_…`: ledger $0.0424 spent, run `cost_usd` 0.0, cap still $0.10.
- The person's daily limit still holds (the ledger is charged), but `MIZAN_WIDE_RUN_USD` does not.
- Fix: in the `CancelledError` branch, always add `part["usd"]` to the item and the run (leave the status `working` for resume), in a shielded `to_thread`.

### 5. SHOULD-FIX: Retry gives the run a fresh full cap each time
- `backend/wide/store.py:402-405` sets `cap_usd = cost_usd + cap`, and the retry route (`main.py` `retry_wide_research`) passes `min(MIZAN_WIDE_RUN_USD, left)`.
- Failure: a run capped at $2.00 → Retry → cap $4.00 → Retry → $6.00 (probe `test_P3_retry_grants_a_fresh_run_cap_each_time`).
- The daily/monthly limit still bounds the money. But the admin's per-run cap is per attempt, not per run, which contradicts "Retry cannot be used to pass the cap".
- `docs/wide-research.md:137` documents "a new cap is set from what you have left".
- Fix: decide and document one of two options:
  - cap per run (`cap_usd = min(original cap, cost_usd + left)`);
  - each Retry is a new, separately confirmed cap that the card shows before Retry.

### 6. SHOULD-FIX: the CSV header is not formula-escaped
- `backend/api/main.py` `_wide_csv` passes values through `safe()`, but the header is `column["name"]` raw. Column names can come from the lead's model call or from the `wide_research` tool's arguments.
- Failure: column `=HYPERLINK("https://x.example")` → the header cell starts with `=` (probe `test_P5_a_column_name_formula_reaches_the_csv_header_unescaped`).
- Fix: apply `safe()` to the header cells.

### 7. SHOULD-FIX: one person can hold the whole task queue for hours
- Each started run is one queue task of up to 6 h (`run.py:146-148`, `RUN_SECONDS`), and `MIZAN_QUEUE_CONCURRENCY` defaults to 3 for everyone (`task_queue/worker.py:23-26`).
- Start is limited only by `MIZAN_CHAT_PER_MINUTE` (60/min). Nothing limits active runs per owner, and the queue has no per-owner fairness.
- Failure: a user with money (or an admin) starts 3 runs of 100 items, and every other person's queued tasks (documents, `/api/tasks`) wait for hours.
- Fix: at most one queued/running wide run per owner (409 `wide_busy`), or run the helpers outside the shared queue slots.

### 8. SHOULD-FIX: the Stop test is at fault, not the code
- `tests/test_wide.py:454-467` bounds the whole `work()` with `asyncio.wait_for(…, 3)`. That time includes row A's `_settle` → `check_row` → `amanah.neutralize`, whose first, cold model fit took 4.58 s here.
- Run alone, the test fails at 3.01 s. It passes in the file run (112 passed with iqtisad and the tool catalog) only because an earlier test warms the fit.
- The code is correct: the check runs in a worker thread (`run.py:412`).
- Fix: warm Amanah in a fixture (one `amanah.neutralize("x")`), or time from the Stop press only.

### 9. NOTE: tests that cannot fail
- `test_an_injected_instruction_never_changes_the_columns_or_starts_a_tool` (`tests/test_wide.py:581-597`) asserts `{tool for tool,_ in helpers.calls} == {"subtask"}`. The stub `Helpers` can only record `subtask`, so the "starts no tool" half is tautological. A real helper's tool reach (finding 3) is untested.
- No existing test was changed or loosened: the diff touches only the new `tests/test_wide.py`.

### 10. NOTE: the helpers bind `no_training` but not `no_learning`
- `run.py:453` binds `no_training` only, so helper runs still write learned state: `memory.save_task` stores the helper's report (page text) in `task_history`, plus knowledge-graph entries (`agents/base.py:5600`, `5606`, `5965`).
- These rows are bound to the chat, so Mahw erases them. I found no path that recalls them into another chat.
- Deep research has the same behaviour. A one-line `stateless.no_learning("wide research")` beside `no_training` would close it.

### 11. NOTE: other small items
- Frontend:
  - `WideTable.tsx:34` puts `cell.source` into `href` without a scheme check. It is safe today only because the server keeps sources that normalise to an opened http(s) link; add a `/^https?:\/\//` guard as defence in depth.
  - `api.ts` `getRun(id)` interpolates `?run=` unencoded (`/wide/${id}`); the call is same-user and GET, but use `encodeURIComponent`.
- Erasure: `store.create`/`edit`/`start`/`stop`/`retry` use `_connect`, which creates the file, not `_kept`, so a create racing account erasure (for example finding 3's tool call from a helper) can make the file again.
- Retry race: a Retry in the few ms between `work()` returning and `_process_wide` re-reading the run gets marked `failed` (`main.py` `_process_wide`, the "Refused before it reached the items" branch). The retried rows are then stuck waiting, and a second Retry answers 409.
- The estimate is items × the mean row cost, not an upper bound. The run cap is the actual bound, and the docs say so.

## Builder's open items: can each ship as a documented limit?
- `agents/research.py:421` logs `str(result)[:300]` (the report/page words) of a failed Deep research angle. It is not in this diff and is pre-existing on main, so it may ship as a documented limit of this PR, with a follow-up fix (use the D-0093 pattern).
- PR B card wiring and PR C sidebar line: yes. The run is reachable from `/research/wide` and the notice.
- Account-deletion hook (`wide.run.erase`, PR C): yes as documented. There is no account erasure on this branch to hook into.
- The Stop test's cold-start time: no. Fix the test (finding 8).

## Checked and sound
- Ownership: every route reads only `private/<sha256(caller)>/wide.sqlite3`, and the id must be 32 hex characters, so another person's id gives 404. Admins get no cross-user view.
- Start twice: `store.start` requires `proposed` under the store lock, and the queue key includes the generation.
- Request body:
  - It cannot raise the helper count, item count or cap: no such fields exist.
  - Items are cut to `max_items()` (≤ 100) in `clean_items`.
  - The cap is computed server-side as `min(MIZAN_WIDE_RUN_USD, money left)`.
- Envelope at admission: the reservation and the remaining amount are read under `_CAP_LOCK`. The parallel tests pass and the logic is right. Refused calls cost nothing.
- Spending-limit refusals stop the remaining rows.
- Items, a pasted table, CSV context and found items are Amanah-fenced in each brief (`run.py:155-192`). The columns come only from the person's request or the person's edits, and the row schema is `additionalProperties: false`.
- CSV parsing: a 1 MB file parses in 0.06 s, plus 0.01 s to clean. It is bounded at 1 MB and the field limit raises 422.
- Logging: page words in reports, errors and jsonschema messages are not logged (D-0093).
- Training: helpers run under `no_training` (2c125db, tested).
- Frontend: no `dangerouslySetInnerHTML`; links use `rel="noreferrer noopener"`; url-type values are checked as https?; all calls go through owner-checked `/api/wide*` routes.
- Wide adds no new fetch path: helpers use the existing web tools, so `net_guard` behaviour is unchanged.

## What I ran
- `git archive 2c125db` into `S/iprobe/tree`; no edits in the worktree.
- `pytest tests/test_iprobe.py` (8 probes): all pass, which means each weakness is confirmed.
- `pytest tests/test_wide.py tests/test_iqtisad.py tests/test_dynamic_tool_catalog.py`: 112 passed in 16.5 s.
- `pytest tests/test_wide.py::test_stop_cancels_the_working_helpers_and_skips_the_rest` alone: FAILED at 3.01 s. A cold `amanah.neutralize` took 4.58 s.
- Timed a 1 MB CSV parse.
- Each run used a fresh `MIZAN_DATA_DIR` under `S/iprobe/`.

## What flips this to ALLOW
Fix findings 1–3, each with a failing-first test:
- Check each quote against the fetched page's text, and stop counting search-list URLs as opened.
- Keep scripture and rulings out of cells.
- Refuse `wide_research` inside helpers or tainted runs, and remove it from `READ_ONLY_TOOLS`.

Findings 4–8 should land in the same PR. Each is a few lines.

# Re-review of 930ae66

## VERDICT: BLOCK

Scope: `git -C /home/user/wt/mizan-wide diff 2c125db..930ae66` (318a32a, e33ac96, 930ae66). Fresh export `S/iprobe/tree2`, hybrid mode (`MIZAN_ORCHESTRATION=hybrid`).
Probes: `S/iprobe/tree2/tests/test_iprobe2.py`, `test_iprobe3.py`, `test_iprobe4.py` (S = /tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad).
- A probe named `WEAK_*` passes when the weakness is there.
- A probe named `FIXED_*` passes when the old weakness is gone.
- All 27 pass (8 + 13 + 6).

## Findings

### R1. BLOCK: the value is not bound to its quote; any substring of a fetched page, even one letter, makes any value "hasan"
- Where: `backend/wide/plan.py` `on_page` (`folded(quote) in folded(page)`) and `check_row`. Neither the value nor a minimum quote length is checked.
- Probes (`test_iprobe2.py`), against a fetched page saying "Stripe was founded in 2010 by Patrick and John Collison…":
  - `WEAK_value_unrelated_to_a_true_quote_is_kept_as_hasan`: founders = "Elon Musk and Jeff Bezos" with quote "Stripe" is kept as found, grade hasan.
  - `WEAK_number_cell_needs_no_number_in_its_quote`: funding 123456789 with quote "the company" is kept.
  - `WEAK_one_letter_quote_counts`: quote "a" is kept.
- Effect: the run summary then tells the person "N of M values were checked against their page". Finding 1 is fixed for invented quotes but not for invented values.
- What is now sound (`FIXED_*` probes in the same file):
  - a quote on no page, a link that a search only listed, and a quote with one word changed are all refused;
  - a zero-width character or a Cyrillic homoglyph in the quote does not match;
  - the fold (NFKC, casefold, whitespace) is reasonable.
- Smallest fix:
  - require a quote of at least one sentence or about 6 words;
  - for text, date and url cells, require the folded value (or most of its distinctive words) to appear inside the quote;
  - for number cells, require the number in the quote (accept 9.4 billion = 9400000000, or else mark the cell not_verified);
  - yes-no cells keep the quote rule only.

### R2. BLOCK: Quran and hadith text can still reach a cell through the web path
- Where: `plan.reading` (`backend/wide/plan.py`) and `plan.scripture`.
- Tables that read as not about the deen (`test_iprobe3.py::test_reading`):
  - companies with a column "Relevant ayah" (with or without a description) reads as `None`, so helpers go to the web;
  - bare surah names (`Al-Fatiha`, `Al-Ikhlas`) with a neutral column read as `None`;
  - `quran.parse_reference` returns None for "Al-Fatiha", "Al-Ikhlas" and "Al-Baqarah 255". With a deen request these rows become `no_reference`, which fails closed. With a neutral request they go to the web.
- `scripture()` misses translations (`test_scripture_detector_on_translations`):
  - English Basmala, English Ayat al-Kursi, and "Actions are judged by intentions…" with no reference all return False;
  - Arabic and Urdu script are caught.
- Effect, combined with R1: a helper's own English wording of an ayah or hadith is kept as a hasan cell with any web link.
- Fix:
  - read each column alone with the `deen` facet as well as Qasd's top intent (catch "ayah", "verse", "hadith", "ayat", "surah" columns);
  - treat an item that names a surah (or one whose name Fihris reads as a surah) as a reference;
  - in `check_row`, drop a value that Fihris finds as an ayah translation, or that a hadith index finds, with a score above a fitted threshold. If that is not possible, refuse any helper cell in a column that Qasd reads as `quran`/`hadith`/`quran_search` at all.
- What is now sound (from the same probes):
  - ruling columns are read as `ruling` in English, Roman Urdu and Arabic: "Is it halal?", "Shariah compliant", "kya yeh halal hai", "هل هو حلال";
  - a deen table with no text column is refused before Start (409 `wide_deen`);
  - sources quote by reference (sahih), and `task_verified` is gone;
  - with Iqtibas not loaded, any 4-word Arabic stretch counts as scripture, so it fails closed;
  - the facet models are fitted from shipped seeds, and a failure raises inside `store.create`, so it fails closed.

### R3. SHOULD-FIX: two non-Latin column names collide
- Where: `plan.py` `_key` uses the pattern `[^a-z0-9]+`, so every Arabic, Urdu or Hindi name keys to `"column"`. A second such column is refused as "Two columns are both called …" (seen while building `test_iprobe3.py`).
- Effect: a person writing in Arabic script gets one column per table. This is older than these commits, but it blocks the Arabic and Urdu use the spec implies.
- Fix: key by a Unicode slug (`\w`) or by position (`c1`, `c2`, …).

### R4. SHOULD-FIX (money wording): the estimate is not an upper bound; the cap is
- What the code does: a run may spend up to `cap_usd = min(MIZAN_WIDE_RUN_USD, money left)` whatever the estimate (5 items × $0.05 = $0.25 shown, cap $2.00).
- Admins: they get the full $2 cap and are never refused.
- Spend never exceeds the cap: confirmed, cut-off charges included (`test_iprobe4.py::test_FIXED_cut_off_helper_is_charged_and_cap_holds`: ledger $0.0576, run charged $0.09999, cap $0.10 over three cut-off attempts).
- Fix: either set the run's cap to `min(cap, estimate × margin)`, or have the card call the cap "at most" and the estimate "about".

### R5. NOTE
- `note_opened` files the page's text under both the requested address and its redirect target, so a cell may cite the pre-redirect address. That address is still what the helper fetched; acceptable.
- `link()` in `logic.ts` refuses `javascript:`, `data:` and protocol-relative `//x` (`new URL` throws without a base); links keep `rel="noreferrer noopener"`.
- The plan card shows `deenWords(run)` before Start (`WideCard.tsx:166`). Empty cells give their reason (`missingWhy`, "not verified").

## Checked and fixed (with probes)
- Finding 3, the tool now asks (`test_iprobe4.py`):
  - `wide_research` is categorised `execute`, is blocked in plan mode, needs approval in `ask` mode, and is held when deferred (queue);
  - a helper (`_SUBTASK_DEPTH=1`) gets an error and no run id.
- Finding 3, origins: `_persons_words` is empty inside a helper, and Amanah-fenced regions are stripped from the person's turns. Items a page names are marked `found`, so a page saying "also research these 50 items" yields found-marked items only via the lead, and they need the person's Start. Columns, cap and Start come only from the server or the person.
- Retry:
  - the cap is raised only by the server's `extra_usd`; a larger client figure is ignored;
  - 409 `wide_retry_over_cap` carries the amount (`test_FIXED_retry_raises_cap_only_by_server_extra`: cap 1.00 → 1.10).
- Two Starts at the same moment: one 409 `wide_busy` (threaded, `test_FIXED_two_starts_at_once_one_is_busy`).
- CSV header cells are escaped, including `=`, `+`, `-`, `@` and the full-width `＝`.
- Tests:
  - no assertion was loosened: the removed lines are replaced by stricter ones (grade added, the READ_ONLY assertion inverted to match the fix, `told` extended);
  - the `amanah_loaded` fixture only warms the model; the 3 s bounds are unchanged.

## What flips this to ALLOW
- R1: bind each value to its quote (the value or its number inside the quote, plus a minimum quote length).
- R2: catch ayah, hadith and surah columns and items, and translations of scripture, before or in `check_row`.
- Each fix with a failing-first test.


# Re-review of 53d48e2

## VERDICT: BLOCK (R2 is not closed: scripture wording fails open when the indexes are not loaded)

Scope: `git diff 930ae66..53d48e2`. Fresh export `S/iprobe/tree3` (S = scratchpad). Probes: `tests/test_r1.py`, `test_perf.py`, `test_perf2.py`, `test_r2.py`, `test_r2b.py`. The Quran editions and the six-book index were downloaded into `S/iprobe/data3` to test the "loaded" case.
Existing suites on tree3: `test_wide.py` 82 passed; sidq, iqtibas, hadith_index, fihris 64 passed.

## R1 closed (with residual notes)
- The old `WEAK_*` probes called `check_row` with no `item`, so they now end as not verified for a trivial reason. I re-ran them with `item="Stripe"`, `others=["Plaid"]` in `test_r1.py`:
  - Founders "Elon Musk and Jeff Bezos" with quote "Stripe": not found.
  - The same value with the full true sentence: not found.
  - Funding 123456789 with a true sentence ("raised $9.4 billion"): not found.
  - A one-letter quote: not found.
  - Funding 9400000 (wrong scale): not found.
  - Plaid's sentence cited for Stripe, text or number: not found.
  - A url cell that is not in the sentence: not found.
  - Date 2012 against "founded in 2010": not found.
  - A yes-no cell on a sentence about Plaid: not found.
  - A value made only of stopwords: not found.
- True values are kept:
  - 9.4 billion = 9400000000 is kept.
  - The pronoun follow-up ("It is based in San Francisco") is kept, with the preceding Stripe sentence stored as the quote (`plan.py` `evidence`).
  - The stored quote is the page's whole sentence, never the helper's fragment.
- A yes-no cell is `grade: daif`, `note: reading`, and is not counted in `words` (`plan.py` `check_row`, `store._grades`).
- Residual (should-fix, not a block): the value only has to be inside a sentence about the item, not tied to the column.
  - Founders = "by" is kept as hasan (`test_r1.py::test_word_value_substring`, prints `found True`).
  - Founders = "Patrick" is kept (a fragment value is accepted, but the whole sentence is shown beside it).
  - Funding = 2010 is kept from "founded in 2010" (`year as funding`).
  - Why: `_words_in` accepts one distinctive word and `in_sentence` for numbers accepts any number in the sentence. The label "in the page's own words" is true, but the cell may sit in the wrong column. Require the value to carry at least one distinctive word, and warn on number cells that match a year-like number.
- Performance: a 1.7 MB page of 40,000 distinct sentences all matching the quote took 3.8 s (`test_perf.py`), in a worker thread. 500 other items on a 20,000-sentence page took 1.6 s. Acceptable, not a block.

## R2 NOT closed: BLOCK
Rule broken: "Quran and hadith text in any answer or table comes only from MIZAN's source editions ... It must fail closed when the indexes or facet models are not loaded."

### B1 (block). With the Quran editions or the hadith index not loaded, English or transliterated Quran or hadith wording becomes a hasan cell through the web path.
- Where:
  - `plan.py` `scripture` returns False for any translation when `iqtibas.ready()` or `hadith_index.ready()` is None.
  - `run.py` `_warm_indexes` is best effort: it swallows failure and the 60 s timeout, and the run goes on.
  - `hadith_index.ready()` and `iqtibas.enabled()` also return "off" with `MIZAN_IQTIBAS=off` or `MIZAN_HADITH_INDEX=off`.
- Probe `test_r2b.py::test_cell[unloaded-*]`, a page quoting the text under a sentence about the item, with a neutral request:

  | Column | Item | Text | Result |
  |---|---|---|---|
  | Verse | Opening line | the Basmala in English | found=True |
  | Hadith | Sincerity | "Actions are judged by intentions..." | found=True |
  | Dua | Morning | "Our Lord, give us good in this world..." | found=True |
  | Notes | Kursi | Ayat al-Kursi in English | found=True |
  | Notes | Intentions | a paraphrase | found=True |
  | Notes | Bismillah | the Roman wording | found=True |

  The same inputs with the indexes loaded come back `found=False note=scripture`.
- The new test `test_a_cell_in_a_column_read_as_quran_or_hadith_is_refused_whatever_the_indexes_know` (`tests/test_wide.py`) only covers a column Qasd already reads as scripture ("Relevant ayah"). The "neutral table" test uses the `scripture_indexes` fixture, so it passes only with the indexes loaded.
- Fix: when a web table is about to start, or in `check_row`, if either index is not ready, refuse every helper text cell (not_verified or scripture), or refuse Start with a plain message. Do not rely on the column.

### B2 (block, part of the same rule). The column backstop does not read one-word and non-Latin names.
`plan.asks_for_scripture` (the fallback the docstring relies on) returns False for these, with no description (`test_r2.py::test_col`):
- Verse, Ayah, Ayat, Hadith, Dua, Surah, Tafsir, Tafseer, Hadees, hadis, Sunnah, Scripture, Quote, Prayer, Quranic reference, Hadith.
- Urdu and Arabic script: آیت, حدیث, دعا, سورة, آية, الحديث, تفسير, دعاء.

Those are exactly the names the task listed. It does catch "Quran verse", "Relevant ayah", "Quote from the Quran", "Hadith number", "Prophetic saying", "Related verse", "Verse of the day", "Translation of the ayah", "Meaning of the verse", "koi ayat" and "Quran ki ayat". `plan.reading` returns None for "Verse", "Hadith" and "Dua" with a neutral request, so the table goes to the web. With the indexes loaded the verbatim cases are caught, but not these:
- Roman Urdu translation of the Basmala ("Allah ke naam se shuru ..."): found=True when loaded (`test_r2b.py::test_cell[loaded-Notes-Sincerity]`; `scripture()` False).
- A loose paraphrase of an ayah ("Allah has no partner and nothing is like unto Him ..."): `scripture()` False when loaded.
- Fix: add a small fitted or listed name set for one-word scripture nouns, applied before any model, in every script.

### B3 (should-fix). Items naming a surah not caught by `quran.named_surah`.
`plan.reference` returns None and `reading` returns None with a neutral request for:
- Fatiha, Ikhlas, Yasin, Ya-Sin, Maryam (bare names, deliberately not read: an ordinary name).
- Al-Fateha, Al-Fatehah, Alfatihah, alfatiha (spelling variants).
- Al-Fatihah verse 2, Al-Fatiha ayah 3.
- Q2:255, Hadith 1, Riyad as-Salihin 1.

Caught: Al-Fatiha, Al-Fatihah, Al Fatiha, Al-Baqarah 255, Al-Baqarah 2:255, Ayat al-Kursi, Ayatul Kursi, Surah Al-Ikhlas, An-Nas, Al-Kahf 1-10, الفاتحة, سورة الفاتحة, सूरह फ़ातिहा, Sahih Bukhari 1, 1:1 and 2:255. It is partly mitigated by B1/B2's fix, which makes the cell check independent of the item.

### Other R2 notes
- Translation detection when loaded: Basmala, Ayat al-Kursi, Ikhlas, Fatiha, dua, two intention hadiths and "None of you truly believes..." are detected.
- False positive in `scripture`: "In the name of the company, the board approved the merger." returns True (loaded). A cell is dropped as scripture. Minor; fail-closed.
- False positive the builder reports ("Company mission"):
  - It reads as scripture because Qasd ranks `quran_search` 0.30 first for the name alone (`test_r2.py::test_fp`).
  - Also read as scripture: "Mission statement", "Quote of the CEO", "Prayer room", "Sunnah Foods owner".
  - What happens: `plan.reading` returns `kind: deen`, the whole table (including "Founders") is switched to "left for your own sources", and the message says "This table is about the deen". The only column that is not text gets no help.
  - With a description ("What the company says its mission is") it reads None.
  - Judgement: failing closed, not a safety issue, but a real usability bug (should-fix). A plain company table does no web research, and the message names no column or fix. Name the column that triggered it and say "add a description or rename it".

## R3 closed
- `plan._key` keys by Unicode letters and digits with marks kept, else `column_<n>`. Probes: Arabic, Hindi and CJK names each keep their own key (اسم/عمر, १/२, 名前/年齢).
- Two names that differ only by punctuation or case ("اسم" / "اسم!", "Name" / "Name!", "a b" / "a_b", "Café" decomposed / precomposed, "ﬁne" / "fine", "Ⅳ" / "IV") are refused with `Invalid("Two columns are both called ...")`. It is a refusal at creation, not silent loss.
- "!!" and "??" key as column_1 and column_2.
- Stored runs: `_key` is not called anywhere else; columns are stored with their key and `test_a_run_stored_with_the_old_key_for_a_non_latin_column_still_loads_and_works` passes.
- Note: runs stored before the change keep `grade: hasan` on cells that were only quote-on-page checked, and `store._grades` now counts them as "in their page's own words". It overstates old runs (note).

## R4 closed (wording and code)
- `logic.ts` `estimateWords` now says "About $X ... a guess" and "This run never costs more than $Y: it stops there". The code behind it: the run's `cap_usd` is fixed at Start (`main.py` 7405, 7507); `iqtisad.bind_cap(left)` recomputes `left = cap - cost_usd` per round (`run.py` 553-555, 680-681); `test_the_run_stops_at_its_cost_cap` and the cut-off charge test pass.
- Administrators get the same cap and the card says so.
- Retry can raise the cap only by the server's `extra_usd`, after a 409 that names the amount. A run's total can therefore pass the first stated cap only with the person's explicit yes. Price changes after Start are priced by Iqtisad per call against the stored cap.
- Docs and e2e text were updated.

## New findings
| # | Severity | Finding | Probe |
|---|---|---|---|
| B1 | block | Fail-open scripture check without indexes | `test_r2b.py::test_cell[unloaded-*]` |
| B2 | block | One-word and non-Latin scripture column names are not read | `test_r2.py::test_col` |
| B3 | should-fix | Surah item spellings missed | `test_r2.py::test_item` |
| F1 | should-fix | "Company mission" and similar read as deen, the whole table becomes "about the deen", no column named | `test_r2.py::test_fp` |
| F2 | should-fix | Value need only be a word in the item's sentence (Founders = "by", Funding = 2010 kept hasan) | `test_r1.py::test_word_value_substring`, `test_number_year_as_funding` |
| F3 | note | `scripture()` flags an ordinary sentence ("In the name of the company ...") when loaded | `test_r2.py::test_text_loaded[ordinary3]` |
| F4 | note | Old runs' hasan cells are relabelled "in the page's own words" | `store._grades` |
| F5 | note | `_warm_indexes` can add up to 120 s before the first helper in a web run (two awaits, 60 s each) | `run.py` `_warm_indexes` |

No ownership, injection or crash issue found in the diff: `_wide_csv` cells still go through `safe()`, the new check column holds fixed strings, and `check_row` raises `BadRow` on mismatched rows.

## What flips this to ALLOW
Make the scripture check fail closed in the web path: if the Quran editions or the hadith index are not ready (off, failed or timed out), refuse every helper text cell or refuse Start, and add a one-word scripture-noun backstop in every script (Verse, Hadith, Dua, Surah, Tafsir, آیت, حدیث, ...). Each with a failing-first test that runs without the indexes.
