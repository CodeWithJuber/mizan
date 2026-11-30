# Tasks: Deep research team

<!-- From plan.md by forge sdlc tasks. Tick a task when it is done; [P] tasks share no file. -->

- [ ] T001 Pure logic first: effort limits, `check`, `brief` with the language rule, `sources` (FR-002, FR-003, FR-012) — `backend/agents/research.py`, `tests/test_research.py`
- [ ] T002 `gather`: one read-only `subtask` per angle through `_execute_tool_safe`, 3 at a time, stopped by the run cap read from `iqtisad.run_spend()`; a failed angle is a report that says so (FR-003, FR-004, FR-007) — `backend/agents/research.py`
- [ ] T003 [P] The run: `execute` runs the research step, the reports reach the lead fenced, and the answer passes Sidq, Isnad and Ahl al-Dhikr with `sources` on the result. Confirmed research runs in `mizan` mode too. A tainted sub-agent taints the run (FR-001, FR-005, FR-006, FR-011) — `backend/agents/base.py`
- [ ] T004 [P] The chat request: `research` and `research_confirmed`, refusal before any model call, saved like any turn (FR-001, FR-008) — `backend/api/main.py`
- [ ] T005 [P] The route on the same pipeline, with the same response fields plus `chat_id` and `sources` (FR-008, FR-009) — `backend/api/modes.py`, `tests/test_chat_upgrade_modes.py`
- [ ] T006 [P] The toggle sends the chat stream (FR-001, FR-008) — `frontend/src/features/chat/ChatProvider.tsx`, `frontend/src/features/chat/Composer.tsx`, `frontend/e2e/mock-server.mjs`, `frontend/e2e/research.spec.ts`
- [ ] T007 An ordinary chat is unchanged (FR-010) — `tests/test_research.py`
- [ ] T008 Documents: `docs/research.md`, `CLAUDE.md`, the regenerated API reference (FR-001…FR-012) — `docs/research.md`, `CLAUDE.md`, `docs/api-reference.md`, `docs/openapi.json`
- [ ] T009 The live measurement after review, stopped at $5, and its result in the document (FR-013) — `scripts/research_eval.py`, `docs/research.md`
- [ ] T010 Independent review of the diff, the full suite and Playwright, then commit and push (all) — the files above
- [ ] T011 Test: `test_effort_limits_cut_dedupe_and_fall_back`: one case per rule; a fact gets 1 angle, compare 2–4, deep 3–5, near-duplicates go, an unparsable plan becomes the question (FR-002)
- [ ] T012 Test: `test_each_angle_is_a_read_only_subtask_three_at_a_time`: one `subtask` per angle with profile `explore`, and at most 3 in flight (FR-003)
- [ ] T013 Test: `test_the_run_record_lists_one_step_per_angle`: the Katib record of the run, and a long report kept by ref (FR-004)
- [ ] T014 Test: `test_the_answer_lists_sources_and_names_a_failed_angle`: `isnad` and `ahl` in the usage, the reports' links in `sources`, and one failed angle out of three named (FR-005)
- [ ] T015 Test: `test_an_injected_page_taints_the_run_and_is_not_repeated`: a fake page with an instruction (FR-006)
- [ ] T016 Test: `test_the_run_cap_stops_new_sub_agents` and `test_an_exhausted_budget_answers_from_what_it_has` (FR-007)
- [ ] T017 [P] Test: `test_unconfirmed_research_is_refused_before_any_model_call`: route 409 and chat refusal; Playwright `research.spec.ts` on desktop and phone (FR-008)
- [ ] T018 Test: `test_the_route_keeps_its_response_fields` (FR-009)
- [ ] T019 Test: `test_an_ordinary_chat_still_sends_only_discovery` (FR-010)
- [ ] T020 Test: `test_confirmed_research_runs_in_mizan_mode_read_only` (FR-011)
- [ ] T021 Test: `test_a_roman_hindi_question_searches_in_english_and_hindi` (FR-012)
- [ ] T022 Test: `test_the_research_answer_is_saved_in_the_chat`: `GET /api/chat/{id}` after the run (FR-001)
- [ ] T023 Test: `scripts/research_eval.py`, run once live (≤ $5), with its result recorded in `docs/research.md` (FR-013)
