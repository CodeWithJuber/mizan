# Plan: Coding agent workspace

Phase 1 is planned to the file here. Phases 2–5 are planned to the step, and each one's
files are confirmed in its own PR, against `spec.md`.

## Files that change

### Phase 1

- `backend/memory/dhikr.py`: `list_sessions(projects_only=…)` keeps chats bound to a project.
- `backend/api/main.py`:
  - `projects_only` on `GET /api/chat/sessions/list`;
  - `StreamChatMessage.effort`, bound for the run in `_chat_turn`;
  - `usage.run_record` copied from the result.
- `backend/providers.py`: `REQUESTED_EFFORT`, the chat's chosen effort, read before the agent's own.
- `backend/agents/base.py`:
  - `execute` binds `AGENT_EFFORT` to the requested effort, else the agent's;
  - a top-level run's result carries `run_record`.
- `backend/api/usage.py`: `context_of(calls)` gives `{used, window}`, and `build_usage_summary` adds it.
- `frontend/src/features/code/sessions.ts`: `groupSessions()` (pure) and the queries for coding sessions, Standup and project chats.
- `frontend/src/features/code/statusLabels.ts`: `contextLabel`, `costLabel`, `verifiedLabel` (pure).
- `frontend/src/features/code/StatusBar.tsx`: the bar, with menus for model, effort and mode.
- `frontend/src/pages/code/CodeHome.tsx`: the task box, the session groups and the project list.
- `frontend/src/pages/code/CodePage.tsx`: `/code` renders `CodeHome`.
- `frontend/src/pages/code/ProjectView.tsx`: the Sessions menu, the status bar, and starting from the home's task.
- `frontend/src/features/chat/ChatProvider.tsx`: `effort` on the next message (state + request field).
- `frontend/src/features/chat/ChatThread.tsx` (or the usage row it renders): the call list and the record link.
- `frontend/src/pages/RunRecords.tsx`: open `?run=<id>`.
- `frontend/e2e/mock-server.mjs`: coding sessions, Standup, Iqtisad and a verification in the mock.
- `frontend/e2e/coding-home.spec.ts`: the Phase 1 browser tests.
- `docs/coding-workspaces.md`, `docs/agentic-coding.md`, `CLAUDE.md`, `docs/api-reference.md`, `docs/openapi.json`.

### Phases 2–5 (confirmed in each PR)

- Phase 2:
  - `backend/api/coding_workspace.py` (`WorkspaceUpdate`: defaults, budget, skills, connectors);
  - `backend/workspace/store.py`;
  - `backend/api/iqtisad.py` (the run cap);
  - `frontend/src/pages/code/ProjectSettings.tsx`;
  - `docs/coding-workspaces.md`.
- Phase 3:
  - `backend/tadbir/sidq.py` (`unverified_test_claim`);
  - `backend/agents/siyaq.py` (the context breakdown);
  - `backend/workspace/conventions.py` (size and cut);
  - `backend/security/approvals.py` (the effect summary);
  - `frontend/src/features/code/StatusBar.tsx`.
- Phase 4:
  - `frontend/src/features/code/ChangesTab.tsx` (line comments, the Review button);
  - `backend/workspace/store.py` (restore modes);
  - `backend/agents/base.py` (the reviewer brief).
- Phase 5:
  - `backend/workspace/store.py` (fork, merge with conflicts);
  - `backend/api/coding_workspace.py` (the mission routes);
  - `frontend/src/pages/code/Missions.tsx`.

## Order of the work

1. Write the failing backend tests for `projects_only`, `usage.context`, `effort` and `run_record` (FR-001, FR-003, FR-004) — `tests/test_chat_sessions_api.py`, `tests/test_chat_usage.py`, `tests/test_coding_home.py`.
2. Add `projects_only` to `list_sessions` and the route (FR-001) — `backend/memory/dhikr.py`, `backend/api/main.py`.
3. Add `context_of` and `usage.context` (FR-003) — `backend/api/usage.py`.
4. Add `effort` to the request and bind it for the run (FR-003) — `backend/api/main.py`, `backend/providers.py`, `backend/agents/base.py`.
5. Return the Katib record id as `usage.run_record` (FR-004) — `backend/agents/base.py`, `backend/api/main.py`.
6. Write the failing Vitest tests for `groupSessions` and the labels (FR-001, FR-003) — `frontend/src/features/code/sessions.spec.ts`, `frontend/src/features/code/statusLabels.spec.ts`.
7. Implement `sessions.ts` and `statusLabels.ts` (FR-001, FR-003) — `frontend/src/features/code/sessions.ts`, `frontend/src/features/code/statusLabels.ts`.
8. Build the coding home (FR-001) — `frontend/src/pages/code/CodeHome.tsx`, `frontend/src/pages/code/CodePage.tsx`.
9. Add the Sessions menu and starting from the home's task (FR-002, FR-001) — `frontend/src/pages/code/ProjectView.tsx`.
10. Build the status bar, with effort on the next message (FR-003) — `frontend/src/features/code/StatusBar.tsx`, `frontend/src/features/chat/ChatProvider.tsx`.
11. Add the call list and the record link, and open `?run=` (FR-004) — `frontend/src/features/chat/ChatThread.tsx`, `frontend/src/pages/RunRecords.tsx`.
12. Extend the mock and write the Playwright tests (FR-001–FR-004) — `frontend/e2e/mock-server.mjs`, `frontend/e2e/coding-home.spec.ts`.
13. Update the documents and regenerate the API reference (FR-001–FR-004) — `docs/coding-workspaces.md`, `docs/agentic-coding.md`, `CLAUDE.md`, `docs/api-reference.md`, `docs/openapi.json`.
14. Phase 2: settings page, defaults applied to runs, run cap, settings receipts (FR-005, FR-006, FR-007) — `backend/api/coding_workspace.py`, `frontend/src/pages/code/ProjectSettings.tsx`.
15. Phase 3: verified badge and Verify button, Sidq finding, context card, instruction size, approval effect (FR-008, FR-009, FR-010, FR-011) — `backend/tadbir/sidq.py`, `frontend/src/features/code/StatusBar.tsx`.
16. Phase 4: line comments, rewind modes, Review button (FR-012, FR-013, FR-014) — `frontend/src/features/code/ChangesTab.tsx`, `backend/workspace/store.py`.
17. Phase 5: forked missions, merge with conflicts, caps, board (FR-015, FR-016) — `backend/workspace/store.py`, `frontend/src/pages/code/Missions.tsx`.

## Tests that prove it

- `test_projects_only_lists_bound_chats_of_the_caller`: another person's bound chat and the caller's unbound chat are both absent (FR-001)
- `groupSessions` cases: needs you, working, recent, empty (FR-001)
- `coding-home.spec.ts`: the groups render, and Start sends into a new chat on the chosen project, on desktop and phone, with axe (FR-001)
- `coding-home.spec.ts`: the Sessions menu lists the project's chats and switches, and New session clears the thread (FR-002)
- `test_usage_context_counts_cache_reads_and_writes` and `test_usage_context_window_from_model_limits` (FR-003)
- `test_chat_effort_binds_the_run` and `test_no_effort_keeps_the_agents` (FR-003)
- `statusLabels` cases for every context, cost and verified state (FR-003)
- `coding-home.spec.ts`: the status bar values, and the chosen effort sent with the next message (FR-003)
- `test_top_level_run_returns_its_record` and `test_nested_run_has_no_record` (FR-004)
- `coding-home.spec.ts`: the record link opens the run on the Oversight page (FR-004)
- API tests for each settings field, owner only and 404 (FR-005)
- run tests: defaults reach the provider call, and the cap stops before the next model call (FR-006)
- `test_settings_change_writes_a_receipt` (FR-007)
- Sidq tests: no result, a stale result, a fresh passing result (FR-008)
- context breakdown test and Playwright of the card (FR-009)
- 9 KB instruction file test and Playwright of the warning (FR-010)
- effect-summary unit tests per tool category (FR-011)
- Playwright line comments sent as one message (FR-012)
- restore-mode API tests and undo (FR-013)
- reviewer run test: plan mode, only its inputs, no write tool (FR-014)
- fork and merge store tests, with and without conflict (FR-015)
- concurrency cap API test and Playwright of the board (FR-016)

## Constitution check

- C1 (MUST ship a test that fails without the change and passes with it.): pass because every step starts from a failing test (steps 1 and 6), and each later phase does the same.
- C2 (MUST NOT let a model's words decide an action that changes something unless MIZAN checked it or a person approved it.): pass because Phase 1 changes no gate and starts nothing without the person's own words. The Start button sends the person's words through the normal chat turn, with every approval in force.
- C3 (MUST NOT take Quran or hadith text, or a computed result, from a model's words.): pass because no screen here shows scripture or a computed result from a model. The costs and counts come from the provider's reported usage and Iqtisad.
- C4 (MUST treat outside text (web pages, tool results, documents, connector output) as data: fenced by Amanah, never followed as instructions.): pass because no outside text is read in Phase 1. Phase 4's reviewer gets the diff and test output as fenced data.
- C5 (MUST check ownership on every object a route reads or changes, and answer 404 for one that is not the caller's.): pass because `projects_only` filters by owner, the sessions and checkpoint routes already check the owner, and the `?run=` link goes through the person's own `/api/runs/{id}`.
- C6 (MUST admit every paid model call through Iqtisad, so a person's spending limit holds.): pass because Phase 1 makes no new model call. Phase 4's reviewer is a `subtask`, admitted like any other.
- C7 (MUST NOT write a secret into code, a commit, a log or a tool result shown to a model.): pass because no secret is read or shown. Usage holds token counts, model names and costs.
- C8 (MUST NOT add a project dependency without the owner's approval.): pass because none is added. The existing React, TanStack Query, shadcn/Base UI, CodeMirror merge and xterm cover every phase.
- C9 (MUST update the change's document under `docs/` (and `CLAUDE.md` when a key file or behaviour changes).): pass because step 13 updates `docs/coding-workspaces.md`, `docs/agentic-coding.md` and `CLAUDE.md`, and regenerates the API reference.
- C10 (MUST NOT pin a new tool into every request: an ordinary chat sends only `mizan_discover_tools`.): pass because no tool is added in Phase 1. `tests/test_dynamic_tool_catalog.py` runs in the suite.
- C11 (SHOULD reuse an existing module before writing a new one, and say why when it does not fit.): pass because the work reuses:
  - Standup for live status;
  - Iqtisad's summary for the budget;
  - the checkpoints route for the verified state;
  - Katib for the record;
  - the composer's model and mode controls.

  The new modules are the home page, the status bar and two pure helpers, which do not exist yet.
- C12 (SHOULD follow `DESIGN.md` for UI: theme tokens only, one gold primary action per view.): pass because Start is the home's one gold action, the status bar uses muted tokens, and the colour ratchet only goes down.
