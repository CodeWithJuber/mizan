# Tasks: Deep research team

<!-- From plan.md by forge sdlc tasks. Tick a task when it is done; [P] tasks share no file. -->

- [ ] T001 Pure logic first: effort limits, `check`, `brief` with the language rule, `sources` (FR-002, FR-003, FR-012) — `backend/agents/research.py`, `tests/test_research.py`
- [ ] T002 `gather`: one read-only `subtask` per angle through `_execute_tool_safe`, 3 at a time, stopped by the run cap read from `iqtisad.run_spend()`; a failed angle is a report that says so (FR-003, FR-004, FR-007) — `backend/agents/research.py`
- [ ] T003 The run: `execute` runs the research step, the reports reach the lead fenced, and the answer passes Sidq, Isnad and Ahl al-Dhikr with `sources` on the result. Confirmed research runs in `mizan` mode too. A tainted sub-agent taints the run (FR-001, FR-005, FR-006, FR-011) — `backend/agents/base.py`
- [ ] T004 [P] The chat request: `research` and `research_confirmed`, refusal before any model call, saved like any turn (FR-001, FR-008) — `backend/api/main.py`
- [ ] T005 [P] The route on the same pipeline, with the same response fields plus `chat_id` and `sources`, the old request fields mapped, every angle failing answered without a lead call, and the run cap as an admin setting (FR-007, FR-008, FR-009) — `backend/api/modes.py`, `tests/test_chat_upgrade_modes.py`, `backend/runtime_settings.py`, `docs/admin-settings.md`
- [ ] T006 The toggle sends the chat stream (FR-001, FR-008) — `frontend/src/features/chat/ChatProvider.tsx`, `frontend/src/features/chat/Composer.tsx`, `frontend/e2e/mock-server.mjs`, `frontend/e2e/research.spec.ts`
- [ ] T007 An ordinary chat is unchanged (FR-010) — `tests/test_research.py`
- [ ] T008 Documents: `docs/research.md`, `CLAUDE.md`, the regenerated API reference (FR-001…FR-012) — `docs/research.md`, `CLAUDE.md`, `docs/api-reference.md`, `docs/openapi.json`
- [ ] T009 Grounded sources and visible progress: sub-agents return the links they opened, unopened citations are dropped and counted, one timeline step per angle, refusals that name the next step (FR-014, FR-015) — `backend/agents/base.py`, `backend/agents/research.py`, `frontend/src/features/chat/ChatProvider.tsx`
- [ ] T010 Labelled sub-agent steps: `_tool_subtask` binds its angle id for the sub-agent's run, `katib.tool` writes it on each step (`by`), and the replay groups steps under it (FR-016) — `backend/agents/base.py`, `backend/security/katib.py`, `frontend/src/utils/replay.ts`, `frontend/src/pages/RunRecords.tsx`
- [ ] T011 The live measurement after review, stopped at $5, and its result in the document (FR-013) — `scripts/research_eval.py`, `docs/research.md`
- [ ] T012 Independent review of the diff, the full suite and Playwright, then commit and push (all) — the files above
- [ ] T013 Test: `test_effort_limits_cut_dedupe_and_fall_back`: one case per rule; a fact gets 1 angle, compare 2–4, deep 3–5, near-duplicates go, an unparsable plan becomes the question (FR-002)
- [ ] T014 Test: `test_each_angle_is_a_read_only_subtask_three_at_a_time`: one `subtask` per angle with profile `explore`, and at most 3 in flight (FR-003)
- [ ] T015 Test: `test_a_brief_has_objective_format_sources_and_bounds`: every brief names its objective, the finding format, primary sources first, the other angles as out of bounds and the stop rule; an angle whose 3 searches come back empty stops and says what it tried (FR-003)
- [ ] T016 Test: `test_the_run_record_lists_one_step_per_angle`: the Katib record of the run, and a long report kept by ref (FR-004)
- [ ] T017 Test: `test_the_answer_lists_sources_and_names_a_failed_angle`: `isnad` and `ahl` in the usage, the reports' links in `sources`, and one failed angle out of three named (FR-005)
- [ ] T018 Test: `test_an_injected_page_taints_the_run_and_is_not_repeated`: a fake page with an instruction (FR-006)
- [ ] T019 Test: `test_the_run_cap_stops_new_sub_agents` and `test_an_exhausted_budget_answers_from_what_it_has` (FR-007)
- [ ] T020 [P] Test: `test_unconfirmed_research_is_refused_before_any_model_call`: route 409 and chat refusal; Playwright `research.spec.ts` on desktop and phone (FR-008)
- [ ] T021 Test: `test_the_route_keeps_its_response_fields` plus `max_subquestions` capping the angles, a `session_id` not the caller's (404), and three failed angles with no lead call (`research_failed`) (FR-009)
- [ ] T022 Test: `test_an_ordinary_chat_still_sends_only_discovery` (FR-010)
- [ ] T023 Test: `test_confirmed_research_runs_in_mizan_mode_read_only` (FR-011)
- [ ] T024 Test: `test_a_roman_hindi_question_searches_in_english_and_hindi` (FR-012)
- [ ] T025 Test: `test_the_research_answer_is_saved_in_the_chat`: `GET /api/chat/{id}` after the run (FR-001)
- [ ] T026 Test: `scripts/research_eval.py`, run once live (≤ $5), with its result recorded in `docs/research.md` (FR-013)
- [ ] T027 Test: `test_a_cited_link_the_sub_agent_never_opened_is_dropped`: one opened and one unopened link; only the first is a source, `unopened` is 1 (FR-014)
- [ ] T028 Test: `test_refusals_name_their_next_step` plus Playwright: one timeline step per angle with its status, on desktop and phone (FR-015)
- [ ] T029 [P] Test: `test_parallel_sub_agent_steps_carry_their_angle` (Katib) and a `replay.ts` unit test grouping steps per sub-agent (FR-016)
- [ ] T030 Test: Under pressure, in `tests/test_research.py`: a plan with 50 angles is cut to the class limit; a blank question is refused before any model call; a 2,001-character brief is refused; an injected page (FR-006); a run that keeps asking for sub-agents is stopped by the cap (FR-007) (FR-002, FR-006, FR-007)
