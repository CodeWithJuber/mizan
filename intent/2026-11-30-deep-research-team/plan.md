# Plan: Deep research team

## Files that change

- `backend/agents/research.py` (new): the effort limits, the plan prompt (Lisan task `research_plan`), `check()` (limits, dedupe, fallback), `brief()` (objective with search wide then narrow, output format of one sourced finding per line, primary sources first, out of bounds: the other angles and any action, stop after 3 empty searches, the language rule), `sources()` (the links the reports cite), and `gather()`, which runs the angles as sub-agents under the run cap.
- `backend/agents/base.py`: `execute` runs `research.gather` before the answer path when the context asks for research. It gives the reports to the lead as one fenced block, lets the request reach the model in `mizan` mode, and puts `sources` and the research usage on the result. A sub-agent's own run returns the links its web read, fetch and search tools opened (`opened`, through `_tool_subtask`), so a cited link it never opened can be dropped in code.
- `backend/api/main.py`: `StreamChatMessage.research` and `research_confirmed`. An unconfirmed request is refused before any model call; a confirmed one passes `research` into the context. The research runner is wired into `api/modes.py`.
- `backend/api/modes.py`: `POST /api/modes/deep-research` runs the same pipeline through that runner and keeps its response fields, adding `chat_id` and `sources`; `max_subquestions`, `model` and `session_id` keep the meaning FR-009 gives them. The old workers, `_verify_claims`, `BudgetTracker`'s fixed price estimate and the never-wired progress sink are removed (`modes-audit.md`).
- `backend/runtime_settings.py`, `docs/admin-settings.md`: `DEEP_RESEARCH_MAX_COST_USD` registered as an admin setting (FR-007).
- `frontend/src/features/chat/ChatProvider.tsx`: the Deep research toggle sends the normal chat stream with `research: true` and `research_confirmed`, replacing the separate POST; its dead `mode_progress` case goes.
- `frontend/src/features/chat/SourcesAndChecks.tsx`: lists the research sources and failed or unrun angles from the answer's `research` field (FR-005, FR-014).
- `frontend/src/features/chat/Composer.tsx`: only what the new send path needs; the toggle and its cost confirmation stay as they look today.
- `frontend/e2e/mock-server.mjs`, `frontend/e2e/research.spec.ts` (new): the toggle on desktop and phone.
- `tests/test_research.py` (new); `tests/test_chat_upgrade_modes.py`: its deep research tests move to the new pipeline.
- `scripts/research_eval.py` (new): the one live measurement (FR-013).
- `docs/research.md` (new), `CLAUDE.md`, `docs/api-reference.md` and `docs/openapi.json` (regenerated).

## Wire contract (backend and frontend build against these names)

- **Chat request** (`POST /api/chat/stream`): `research: true` and `research_confirmed: <bool>`, sent only while the Deep research option is on. Nothing else changes.
- **Angle steps in the run timeline:** each angle runs as one `subtask` tool call (recorded by Katib under that name). The research step emits its own events for it: `tool_start` `{call_id, name: "Research", input: {query: "<angle objective>", angle: "angle-N"}}` and `tool_result` `{call_id, name: "Research", ok, summary: "<one line>", duration_ms}`. The existing timeline (`toolLabel`) then shows one step per angle, "Research <objective>", working until its result, then done or failed.
- **The answer's metadata and usage:** a `research` object.
  ```json
  {"angles": [{"id": "angle-1", "objective": "…", "status": "done|failed|not_run", "error": "…"}],
   "sources": [{"url": "https://…", "title": "…", "angle": "angle-1"}],
   "unopened": 0, "tokens": 0, "cost_usd": 0.0, "stopped": null}
  ```
  `stopped` is `null`, `"run_cap"` or `"budget"`, and `error` appears only on a failed angle.
- **Refusals:** `error_code` is `research_unconfirmed`, `research_failed` or `budget_exhausted`. The `error` text names the next step (FR-015).
- **Run record (Katib):** a sub-agent's tool steps carry `by: "angle-N"` and `by_label: "<objective>"`. The lead's own steps have no `by`.

## Order of the work

1. Pure logic first: effort limits, `check`, `brief` with the language rule, `sources` (FR-002, FR-003, FR-012) — `backend/agents/research.py`, `tests/test_research.py`
2. `gather`: one read-only `subtask` per angle through `_execute_tool_safe`, 3 at a time, stopped by the run cap read from `iqtisad.run_spend()`; a failed angle is a report that says so (FR-003, FR-004, FR-007) — `backend/agents/research.py`
3. The run: `execute` runs the research step, the reports reach the lead fenced, and the answer passes Sidq, Isnad and Ahl al-Dhikr with `sources` on the result. Confirmed research runs in `mizan` mode too. A tainted sub-agent taints the run (FR-001, FR-005, FR-006, FR-011) — `backend/agents/base.py`
4. The chat request: `research` and `research_confirmed`, refusal before any model call, saved like any turn (FR-001, FR-008) — `backend/api/main.py`
5. The route on the same pipeline, with the same response fields plus `chat_id` and `sources`, the old request fields mapped, every angle failing answered without a lead call, and the run cap as an admin setting (FR-007, FR-008, FR-009) — `backend/api/modes.py`, `tests/test_chat_upgrade_modes.py`, `backend/runtime_settings.py`, `docs/admin-settings.md`
6. The toggle sends the chat stream (FR-001, FR-008) — `frontend/src/features/chat/ChatProvider.tsx`, `frontend/src/features/chat/Composer.tsx`, `frontend/e2e/mock-server.mjs`, `frontend/e2e/research.spec.ts`
7. An ordinary chat is unchanged (FR-010) — `tests/test_research.py`
8. Documents: `docs/research.md`, `CLAUDE.md`, the regenerated API reference (FR-001…FR-012) — `docs/research.md`, `CLAUDE.md`, `docs/api-reference.md`, `docs/openapi.json`
9. Grounded sources and visible progress: sub-agents return the links they opened, unopened citations are dropped and counted, one timeline step per angle, refusals that name the next step (FR-014, FR-015) — `backend/agents/base.py`, `backend/agents/research.py`, `frontend/src/features/chat/ChatProvider.tsx`
10. Labelled sub-agent steps: `_tool_subtask` binds its angle id for the sub-agent's run, `katib.tool` writes it on each step (`by`), and the replay groups steps under it (FR-016) — `backend/agents/base.py`, `backend/security/katib.py`, `frontend/src/utils/replay.ts`, `frontend/src/pages/RunRecords.tsx`
11. The live measurement after review, stopped at $5, and its result in the document (FR-013) — `scripts/research_eval.py`, `docs/research.md`
12. Independent review of the diff, the full suite and Playwright, then commit and push (all) — the files above

## Tests that prove it

- `test_effort_limits_cut_dedupe_and_fall_back`: one case per rule; a fact gets 1 angle, compare 2–4, deep 3–5, near-duplicates go, an unparsable plan becomes the question (FR-002)
- `test_each_angle_is_a_read_only_subtask_three_at_a_time`: one `subtask` per angle with profile `explore`, and at most 3 in flight (FR-003)
- `test_a_brief_has_objective_format_sources_and_bounds`: every brief names its objective, the finding format, primary sources first, the other angles as out of bounds and the stop rule; an angle whose 3 searches come back empty stops and says what it tried (FR-003)
- `test_the_run_record_lists_one_step_per_angle`: the Katib record of the run, and a long report kept by ref (FR-004)
- `test_the_answer_lists_sources_and_names_a_failed_angle`: `isnad` and `ahl` in the usage, the reports' links in `sources`, and one failed angle out of three named (FR-005)
- `test_an_injected_page_taints_the_run_and_is_not_repeated`: a fake page with an instruction (FR-006)
- `test_the_run_cap_stops_new_sub_agents` and `test_an_exhausted_budget_answers_from_what_it_has` (FR-007)
- `test_unconfirmed_research_is_refused_before_any_model_call`: route 409 and chat refusal; Playwright `research.spec.ts` on desktop and phone (FR-008)
- `test_the_route_keeps_its_response_fields` plus `max_subquestions` capping the angles, a `session_id` not the caller's (404), and three failed angles with no lead call (`research_failed`) (FR-009)
- `test_an_ordinary_chat_still_sends_only_discovery` (FR-010)
- `test_confirmed_research_runs_in_mizan_mode_read_only` (FR-011)
- `test_a_roman_hindi_question_searches_in_english_and_hindi` (FR-012)
- `test_the_research_answer_is_saved_in_the_chat`: `GET /api/chat/{id}` after the run (FR-001)
- `scripts/research_eval.py`, run once live (≤ $5), with its result recorded in `docs/research.md` (FR-013)
- `test_a_cited_link_the_sub_agent_never_opened_is_dropped`: one opened and one unopened link; only the first is a source, `unopened` is 1 (FR-014)
- `test_refusals_name_their_next_step` plus Playwright: one timeline step per angle with its status, on desktop and phone (FR-015)
- `test_parallel_sub_agent_steps_carry_their_angle` (Katib) and a `replay.ts` unit test grouping steps per sub-agent (FR-016)
- Under pressure, in `tests/test_research.py`: a plan with 50 angles is cut to the class limit; a blank question is refused before any model call; a 2,001-character brief is refused; an injected page (FR-006); a run that keeps asking for sub-agents is stopped by the cap (FR-007) (FR-002, FR-006, FR-007)

## Constitution check

- C1 (MUST ship a test that fails without the change and passes with it.): pass because each test above is written before its code and run red first; the run log goes in the commit message.
- C2 (MUST NOT let a model's words decide an action that changes something unless MIZAN checked it or a person approved it.): pass because the sub-agents run in plan mode (read only), the research step itself changes nothing, and any change the lead then chooses goes through the same approvals as today.
- C3 (MUST NOT take Quran or hadith text, or a computed result, from a model's words.): pass because the research answer is the model's words, graded by Isnad and corrected by Sidq (quotes replaced from the source), and no Tadbir recipe changes.
- C4 (MUST treat outside text (web pages, tool results, documents, connector output) as data: fenced by Amanah, never followed as instructions.): pass because the reports reach the lead fenced and a sub-agent's Amanah finding taints the run; FR-006's test proves it.
- C5 (MUST check ownership on every object a route reads or changes, and answer 404 for one that is not the caller's.): pass because research runs inside the caller's own chat turn (`_chat_turn` binds the chat to its owner), and the route takes the owner from the token only.
- C6 (MUST admit every paid model call through Iqtisad, so a person's spending limit holds.): pass because every call goes through the providers Iqtisad wraps, and the run cap reads Iqtisad's own `run_spend()`; FR-007's tests prove both.
- C7 (MUST NOT write a secret into code, a commit, a log or a tool result shown to a model.): pass because the reports are tool results, covered by Satr before the model, the store or the record sees them; no key is added anywhere.
- C8 (MUST NOT add a project dependency without the owner's approval.): pass because nothing is added; everything uses modules already in the repository.
- C9 (MUST update the change's document under `docs/` (and `CLAUDE.md` when a key file or behaviour changes).): pass because of step 8: `docs/research.md`, `CLAUDE.md` and the regenerated API reference.
- C10 (MUST NOT pin a new tool into every request: an ordinary chat sends only `mizan_discover_tools`.): pass because research adds no tool schema, and FR-010's test checks an ordinary chat.
- C11 (SHOULD reuse an existing module before writing a new one, and say why when it does not fit.): pass because the work reuses `subtask`, Siyaq and the ResultStore, Katib, Iqtisad's `run_spend`, Wazn and Lisan, the chat turn, the route and the toggle. `research.py` is new because nothing in MIZAN sizes a question into angles or writes briefs.
- C12 (SHOULD follow `DESIGN.md` for UI: theme tokens only, one gold primary action per view.): pass because the toggle and its confirmation look as they do today, and the sources use the existing Sources and checks row; the colour ratchet must not rise.
