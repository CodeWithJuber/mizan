# Audit: the old Deep research pipeline (`backend/api/modes.py`, lines 1–363)

Read-only audit, 30 Nov 2026, at commit a352a82. It is input for unit u01 (the API) of the research
team build. The compare routes (line 366 on) are out of scope.

## What each piece does, and what replaces it

| Piece (lines) | What it does | Replaced by | Evidence |
|---|---|---|---|
| `_plan_subquestions` (213–233) | The server's default model splits the query into sub-questions (JSON list). If the list cannot be parsed, it splits on sentence ends. | Lisan `research_plan` through Wazn, then `research.check` (FR-002). An unparsable plan becomes one angle, the question itself. | read |
| `_worker_answer` (236–253) | One model call per sub-question, at most 4 at once. The prompt says "use only what you know from training", so there are no tools and no sources. | One read-only `subtask` per angle, at most 3 at once, with web search and read (FR-003). | read |
| `_aggregate` (256–271) | Joins the worker answers into one answer with bullet claims. | The lead's normal answer path, with the reports fenced as data (FR-005). | read |
| `_verify_claims` (274–299) | Flags a bullet whose 4+ letter Latin words overlap the worker text less than 30%. | Ahl al-Dhikr against the sources (FR-005), with Sidq and Isnad. | run: see below |
| `BudgetTracker` (132–151) | Caps a run at `DEEP_RESEARCH_MAX_TOKENS` (40,000) and `DEEP_RESEARCH_MAX_COST_USD` ($0.50), priced at one flat `DEEP_RESEARCH_USD_PER_1M_TOKENS` ($3). | Iqtisad's settled cost of each call; the run cap keeps `DEEP_RESEARCH_MAX_COST_USD` (FR-007). | run: see below |
| `emit_progress`, `set_progress_sink` (47–78) | Sends `mode_progress` events to a sink. | One timeline step per angle on the chat stream (FR-015). | `set_progress_sink` is called only in tests: in production nothing is sent, and ChatProvider's `mode_progress` handler never fires |
| `deep_research` route (350–363) | 409 unless `confirmed`; then runs the pipeline. | The same route on the chat turn's pipeline (FR-008, FR-009). | read |

## Measured on 30 Nov (`.venv/bin/python`, backend on the path)

- `_verify_claims` with a Devanagari bullet returns no finding: the regex reads only `[a-zA-Z]`, so
  a Hindi or Urdu claim is never checked. An answer without bullets is never checked either.
- `BudgetTracker` prices 30,000 input + 10,000 output tokens at $0.120. At Opus 5.5's prices ($4 and
  $20 per million) the same call costs $0.320, so the shown `cost_usd` is 2.7 times too low.
- The owner is bound: `current_user_id()` inside `asyncio.to_thread` returns the caller. Iqtisad's
  per-person limits therefore already apply to the old route.

## What the old route does wrong today, by reading

- The answer never passes Sidq, Isnad or Ahl al-Dhikr. Quran or hadith text in it comes from the
  model, against constitution rule C3.
- Nothing is saved in a chat. `session_id` is accepted and never used.
- The answer rests on the model's memory alone, and its "verification" checks the model against
  itself.

## Behaviour the replacement must keep (FR-009)

- **Request fields:**
  - `query`: 1–10,000 characters;
  - `session_id`: up to 100 characters;
  - `confirmed`;
  - `max_subquestions`: 2–5, default 4;
  - `model`: up to 200 characters.
- **No confirmation:** 409, and the message names the cost cap.
- **Response fields:**
  - `run_id`, `query`, `answer`, `subquestions`, `unsupported_claims`, `tokens_used`, `cost_usd`;
  - `worker_outputs`, each with `subquestion`, `answer` and `ok`.
- **Failures:**
  - one failed worker does not fail the run;
  - `GET /api/modes` still lists `["single", "deep_research"]`.

## Gaps this audit found in the spec (now settled in FR-009 and FR-007)

1. **`max_subquestions` and `model`.** The spec did not say what they do in the new pipeline.
2. **`session_id`.** The spec did not say which chat the run is saved in.
3. **Every angle fails.** Today this raises an error, so the caller gets a 500.
4. **A budget stop.** Today it is a 402. FR-007 answers with what it has instead, which is a change
   API callers must be told about.
5. **The dead progress code** (`emit_progress`, `set_progress_sink`, ChatProvider's `mode_progress`
   case) can go: it is the ladder's first rung, it does not need to exist.
6. **FR-007's admin setting** needs `backend/runtime_settings.py` and `docs/admin-settings.md`, which
   the plan did not list. `DEEP_RESEARCH_MAX_TOKENS` and `DEEP_RESEARCH_USD_PER_1M_TOKENS` go: no
   document names them, only `tests/test_chat_upgrade_modes.py:138`.
