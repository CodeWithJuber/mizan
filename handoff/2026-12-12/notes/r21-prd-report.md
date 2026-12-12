# PR D report: personal agents anyone can build and use

Worktree `/home/user/wt/mizan-myagents`, branch `ccr-7b6d230e-z77qst-myagents`, base `cc0f68b`.
Committed locally only. Nothing was pushed, fetched or merged.

## Commits

| SHA | What |
|---|---|
| `060b962` | feat(agents): bind a chat to its agent and let agents follow MIZAN's default model (backend, tests, API reference, docs, D-0087..D-0089) |
| `615295a` | feat(agents): build, choose and see personal agents in plain words (frontend, e2e mock and specs, docs, D-0090..D-0092) |
| `d62f79d` | fix(agents): review fixes F1, N3, N4 and two regressions from 060b962 (D-0093, D-0094); see "Review fixes" |
| `898e4e5` | test(agents): restore the dialog's temperature and empty-prompt checks (on top of the lead's merge `6a42a04`) |

## What was built

### Backend (060b962)

- `backend/api/main.py`
  - `_mizan_own_agent()`: the first shared agent, ownerless before owned, Khalifah role first. It is never a private agent.
  - `_chat_agent(user, session_id, requested)` picks who answers, in this order:
    1. the agent the message names, if the person may use it (this binds the chat);
    2. the chat's bound agent;
    3. the person's default;
    4. MIZAN's own agent.

    Someone else's private agent is answered by MIZAN's own agent, and the chat keeps its binding. A deleted agent counts as none, and a stale binding is cleared.
  - `_chat_agent` is used by the SSE turn, the WebSocket chat (which saves the template id) and `POST /api/chat`.
  - `typing` and `chat_complete` carry `agent_id`.
  - `PATCH /api/chat/{id}` takes `agent_id`: null means MIZAN's own agent, and an agent the person may not see gets 404 before anything is written. `GET /api/chat/{id}` returns `agent_id`.
  - `_agent_view` adds `follows_default` and `mizan_own`.
  - `follow_default` on create; it is 422 together with a provider or model.
  - `DELETE /api/agents/{id}/model` is the one new route, which brings the count to 440. A clone of an agent that follows the default model follows it too.
- `backend/memory/dhikr.py`: the `chat_sessions.agent_id` column is added in place, with `session_agent` and `bind_session_agent`. They share the `_session_binding`/`_bind_session` helpers with the workspace pair. The SQL is literal, with no f-string and no noqa.
- Docs: `docs/api-reference.md` and `docs/openapi.json` were regenerated, and `docs/personal-agents.md` gained "The agent of a chat".

### Frontend, e2e and docs (615295a)

1. **Dialogs fit a phone and scroll inside**
   - `frontend/src/components/ui/dialog.tsx:57`: `max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-contain` on every dialog popup.
   - The agent dialog keeps its frame still and scrolls its body.
2. **The plain builder**, `frontend/src/components/AgentModal.tsx` (rewritten, no tabs):
   - Up front: Picture, Name, What it should do, and Starter prompts (`:338`), with one line saying which model answers (`:367`).
   - **Advanced settings** (`:399`, folded):
     - the model select with `<option value="">MIZAN's default model</option>` first (`:423`), models listed by name;
     - provider, orchestration, permission mode, effort, steps, type, temperature, tokens and caps;
     - **What it may use** (`:611`): the tool groups, each a Switch with a sentence (`aria-describedby`), plus a nested "Choose single tools";
     - checklist, connectors, skills, learn skills.
   - `placeOf` (`:82`) opens Advanced when the problem is there.
   - Creating needs a model only when not following the default.
3. **Settings util**, `frontend/src/utils/agentSettings.ts`:
   - `TOOL_GROUPS` (`:225`, nine groups by tool-name globs), `toolGroupOf`, `toolGroupState` (on/off/some, `:289`) and `setToolGroup` (`:306`). `tools_allow`/`tools_deny` keep their shape.
   - `followDefault` (`:379`), `agentModelOptions` by name (`:424`).
   - `saveAgentEdits` sends `DELETE /agents/{id}/model` to go back to the default (`:485`). `agentCreatePayload` sends `follow_default: true` (`:516`).
4. **Who answers**
   - `frontend/src/features/agents/agents.ts`:
     - a per-chat binding store (`useChatAgents`, `:35`, cap 200; the server's binding wins on load);
     - `whoAnswers` (`:100`), `answeringAgent` (`:119`), `answererOf` (`:145`);
     - the legacy global key `mizan_selected_agent` is removed (`:18`).
   - `features/agents/AnsweredBy.tsx`: `useAnswerer` (`:23`), `AnswererMark` (`:29`) and `AnswererName` (`:48`). MIZAN's own agent is shown as "MIZAN"; a gone agent reads "A deleted agent" (`data-answerer="deleted"`).
   - `components/ChatMessage.tsx:745,809,812` (name and picture only) and `features/chat/ChatThread.tsx:29` (live reply).
   - `features/chat/ChatProvider.tsx`: sends `agent_id: boundAgentId(sid)` (`:621`), reads `agent_id` from events and history (`:702,757,936,1097`), binds from the result (`:1143`), and `startNewSession(agentId?)` (`:1250`).
   - `utils/historySync.ts` parses `agentId`.
5. **One header control**: `features/agents/AgentPicker.tsx` (`:52`), used in `features/chat/ChatHeader.tsx:50`.
   - The trigger reads "Who answers: <name>", and the menu says why (`whyItAnswers`, `:26`).
   - "Use in this chat" lists MIZAN's own agent first. A chat with messages is PATCHed; a new chat binds locally until its first message.
   - "Make <name> my default" sends `PUT /agents/default`.
   - "Manage agents".
6. **Starters and cards**
   - `features/chat/EmptyState.tsx:53`: "<name> answers this chat.", followed by its starter prompts. MIZAN's suggestions show only for MIZAN's own agent or an agent with no starters.
   - `components/AgentCard.tsx`:
     - **Chat with this agent** (`:206`);
     - a "MIZAN's own" badge (`:81`);
     - "MIZAN's default model" (`:180`);
     - plain role words, "Level N of 7" (Nafs stage in the tooltip), "Lessons" (Hikmah in the tooltip).
   - `pages/AgentsPage.tsx`: `chatWith` (`:154`) calls `startNewSession(agent.id)` and then navigates. "Make my default" / "Your default" (`:258`).
7. **Honest messages**
   - `hooks/useApi.ts:26`: `apiErrorMessage` returns `detail.message` for an object detail, so a refused import shows Amanah's reason.
   - `pages/AgentsPage.tsx:123`: a copy of someone else's shared agent says "Its instructions were not copied: they belong to the person who made it. The copy is yours: add your own."
8. **Plain words**
   - `features/agents/words.ts`: `roleWords`, e.g. Wakil → "General agent" with the term as a tooltip; `levelWords`.
   - EmptyState: Daftar → "your record", with `title="Daftar"` (`:82`).
9. **Mock server**, `frontend/e2e/mock-server.mjs`. Other builders' routes are kept.
   - Agents of two people:
     - u2's shared "Muallim" (not editable) and private "Their notes";
     - `visible()` decides who sees which.
   - `follow_default`; `DELETE /model`.
   - The import refusal is a 422 with `{detail:{message, amanah}}`.
   - Clone copies the persona only if it is editable.
   - `/api/providers` gains `active` and `default_model`.
   - Chat binding through the stream, `PATCH` and `GET`.
   - Seeded chats: `chat-katib` (bound to Katib) and `chat-gone` (an answer by a deleted agent).
10. **Docs**
    - `docs/personal-agents.md`: the new section "Making an agent in the app", and "The agent of a chat → In the app".
    - `CHANGELOG.md` `[Unreleased]`: a second bullet.
    - `CLAUDE.md`: the personal-agents line.
    - `.forge/decisions.md`: D-0090..D-0092.

## Test map (each failed first, then passed)

### Backend (060b962)

| Test | Failed first with | Now |
|---|---|---|
| `tests/test_chat_agent_binding.py` (5 tests) | all 5 failed: `'First' == 'Khalifah'`, `KeyError 'agent_id'`, `'DhikrMemorySystem' object has no attribute 'session_agent'`, PATCH 200 instead of 404 | 5 passed |
| `tests/test_personal_agents.py::test_an_agent_may_follow_mizans_default_model`, `::test_an_agent_goes_back_to_mizans_default_model` | 2 failed (`assert 405 == 404`: no route) | passed (file: 43 passed) |
| `tests/test_chat_sessions_api.py::test_an_existing_database_gains_the_title_and_project_columns` (extended to the agent column) | 1 failed in the first full run | passed |

### Vitest (all new or rewritten specs)

| Spec | Tests | Failed first with |
|---|---|---|
| `src/components/AgentModal.spec.tsx` | 6 | 5 failed, 1 passed |
| `src/components/AgentCard.spec.tsx` (3 new) | 6 | 3 failed, 3 passed |
| `src/components/ui/dialog.spec.tsx` | 2 | 2 failed |
| `src/features/agents/agents.spec.ts` | 13 | 7 failed, 2 passed (first version, 9 tests) |
| `src/features/agents/AgentPicker.spec.tsx` | 8 | "Failed to resolve import ./AgentPicker" |
| `src/features/agents/AnsweredBy.spec.tsx` | 4 | "Failed to resolve import ./AnsweredBy" |
| `src/features/chat/EmptyState.spec.tsx` | 3 | 2 failed, 1 passed |
| `src/hooks/useApi.spec.ts` | 2 | 1 failed, 1 passed |
| `src/features/agents/chatWith.spec.tsx` | 1 | 1 failed: `expected undefined to be 'agent-2'` |

The `chatWith.spec.tsx` failure came from a bug the first Playwright run found:
- The chat's stable actions dropped the agent id: `startNewSession: () => latest.current.startNewSession()`.
- So "Chat with this agent" opened a chat that MIZAN answered.
- Fixed at `features/chat/ChatProvider.tsx` (stable `startNewSession: (agentId) => …`).
- The spec drives the same `useChatActions` path the Agents page uses.

### Node util tests (`npm run test:utils`)

| Test | Failed first with | Now |
|---|---|---|
| `src/utils/agentSettings.test.ts` | "does not provide an export named 'TOOL_GROUPS'" | 101 checks passed |
| `src/utils/historySync.test.ts` | 49 passed, 2 failed | 51 passed, 0 failed |

### Playwright (`e2e/my-agents.spec.ts`, new, desktop 1280×800 and phone 390×844, axe with contrast, serious/critical)

1. The builder fits the screen, scrolls inside, and makes an agent on MIZAN's default model. It checks that the POST body has `follow_default: true` and no model, and that the models are listed by name.
2. "Chat with this agent" opens a chat that agent answers, with its starter prompts first and its name and picture on the answer.
3. The header says who answers, changes it for this chat, makes a default, and goes back to MIZAN. The choice is still there after a reload.
4. An answer by a deleted agent says "A deleted agent".
5. A refused import gives the server's reason (never "The request is not valid"). A copy of someone else's agent says what was not copied, and a private agent of theirs is not visible.

`e2e/agents.spec.ts` was updated to the new builder:
- it uses a name, picture, a starter prompt, then Advanced;
- the menu item is now "Make my default";
- it uses "Chat with this agent" and the starter prompt.

**The first Playwright run (on this commit's code) found four things.** Each was fixed, and the second run passed (tails below).

1. **A real bug: "Chat with this agent" lost the agent.** The stable action dropped the id (see `chatWith.spec.tsx` above).
2. **A real contrast failure on the agent card.** A high success rate was shown in `text-success` on the stat tile's muted tint, which is under 4.5:1. The base's `text-emerald-600` failed too.
   - It is now in the text colour; a low rate stays `text-destructive` (`components/AgentCard.tsx`, stat tiles).
   - The card itself was a `div` with `role="button"` in the base. It is now an `<article aria-label="Agent <name>">` (`AgentCard.tsx:71`), since its actions are real buttons inside it. The e2e `card` helpers find it by role `article`.
3. **A pre-existing contrast failure, not in my files.**
   - Sonner's rich-colour toast titles fail contrast: the success title is `hsl(140,100%,27%)` on its green tint, about 4.2:1.
   - This comes from `components/Toast.tsx` (`richColors`), shared by every page.
   - `my-agents.spec.ts` leaves `[data-sonner-toaster]` out of its axe scans, with a comment saying why.
   - **For the lead:** someone should fix the toaster's colours, for example by turning off `richColors` or giving it token colours.
4. **Locators.**
   - `getByLabel("Model")` also matched "Models from", so it is now `exact`.
   - `agents.spec.ts`'s `getByText("Default")` also matched the card's new "MIZAN's default model", so it is now `exact`.
   - Neither change loosens an assertion.

**Fail-first not shown for the e2e specs:** `my-agents.spec.ts` was written after the UI and mock it checks. Each of its assertions has a matching Vitest test above that failed first, but the Playwright file was never run against the old UI.

## Check tails

### Backend

These checks ran on the committed tree. The second commit changes no file under `backend/` or `tests/`: `git diff 060b962 --stat -- backend tests` is empty.

```
$ ruff check backend/ tests/ scripts/
All checks passed!
$ ruff format --check backend/ nlp/ tests/
652 files already formatted
$ PYTHONPATH=backend:. mypy backend/          (run on 060b962's tree)
Success: no issues found in 372 source files
```

pytest over the brief's nine files (`test_personal_agents`, `test_chat_sse`, `test_dynamic_tool_catalog`, `test_api_reference`, `test_chat_agent_binding`, `test_chat_workspace_binding`, `test_chat_sessions_api`, `test_agent_create_provider_selection`, `test_runtime_agent_settings`), under `pytest.lock`:

```
$ flock pytest.lock env PYTHONPATH=backend:. python3 -m pytest <nine files> -q          (prd-pytest-3.log)
tests/test_agent_create_provider_selection.py ...........                [ 97%]
tests/test_runtime_agent_settings.py .....                               [100%]
======================= 233 passed in 115.10s (0:01:55) ========================

$ ... with MIZAN_DATA_DIR=/proc/mizan-nope                                            (prd-pytest-4.log)
FAILED tests/test_chat_sse.py::test_workspace_selection_is_authorized_before_execution_and_bound_for_tools
================== 1 failed, 232 passed in 114.96s (0:01:54) ===================
```

The one failure is the brief's known failure on main (`[Errno 2] No such file or directory: '/proc/mizan-nope'` from the workspace store). No new test fails with an unwritable data directory.

### Frontend

```
$ npm run typecheck              -> tsc --noEmit, exit 0
$ npm run lint                   -> oxlint --max-warnings 162 (153 warnings, under the cap; the ones in files I touched, AgentModal.tsx:171 set-state-in-effect and ChatProvider.tsx exhaustive-deps on `recovery`, are on code that was already there), exit 0
                                    Raw palette colour classes: 1501 (allowed 1501).   [was 1526; .color-ratchet.json lowered]
$ npm test (vitest run)           -> Test Files  55 passed (55) / Tests  408 passed (408)   (final tree)
$ npm run test:utils             -> exit 0; "101 agent settings/catalog checks passed", "historySync: 51 passed, 0 failed"
$ flock build.lock npm run build -> ✓ built in 4.62s, exit 0
$ npm run size                   -> exit 0; App shell (entry JS) 173.8 kB of 190 kB; Chat page 60.47 of 70 kB; every budget met
```

### Playwright

The specs were `e2e/my-agents.spec.ts`, `e2e/agents.spec.ts` and `e2e/smoke.spec.ts`, on desktop and phone, through the cloud config with ports 8772/4182 under `e2e.lock`.

- **The first attempt was stopped.** I passed the filter `agents`, and the worktree path `mizan-myagents` contains "agents", so it matched every spec (130 tests).
- **Run 1** (`e2e-prd-run1.log`): 33 passed, 4 failed, 1 skipped. The four failures are the causes described in the test map.
- **Run 2** (`e2e-prd-run2.log`): 36 passed, 1 failed, 1 skipped.
  - The failure was the phone run of "Chat with this agent". Its last line checked for `/api/chat/stream` in `performance` resource timing, which a streaming fetch does not always record there.
  - The answer itself showed Katib and the picture.
  - I replaced that check with a stronger one: wait for the POST and assert its body has `agent_id: "agent-2"`.
- **Run 3** (`e2e-prd-run3.log`, my-agents on both projects): `10 passed (34.8s)`, exit 0.
- **Run 4** (`e2e-prd-run4.log`, final tree, after the agent card became an `<article>`): all three specs, desktop and phone.

```
[37/38] [mobile] › e2e/smoke.spec.ts:147:1 › the chat page has no serious accessibility problems
[38/38] [mobile] › e2e/smoke.spec.ts:154:1 › on a phone the sidebar opens as a drawer
  1 skipped
  37 passed (2.4m)
EXIT=0
```

The one skipped test is smoke's "on a phone the sidebar opens as a drawer" on desktop (`test.skip` for widths of 768 and up, pre-existing).

The copied `playwright.cloud.config.ts`, `frontend/dist-e2e` and `test-results` were deleted afterwards. None was committed.

### ForgeKit

- `forge precommit`: `✓ staged changes pass (37 file(s), warn)`.
  - At first it refused the commit: the secret scan read added lines with `token = "account-B"` in `src/utils/agentSettings.test.ts`, a test variable holding an account label.
  - I renamed the variable to `account` and `readToken` to `readAccount` in that block. The scanner was not silenced.
- `forge docs sync` and `forge handoff`: see the decisions section.

## Decisions and assumptions

New decisions:
- **D-0090**: MIZAN's own agent is shown as "MIZAN" in the app, with its saved name as a tooltip. A gone agent reads "A deleted agent", never a guessed name.
- **D-0091**: the agent choice is per chat, in memory, and the server's binding wins. The global `mizan_selected_agent` pick is removed.
- **D-0092**: the e2e mock's `/api/providers` sends `active` and `default_model`, as the real route does.

Earlier decisions:
- **D-0087**: binding precedence and MIZAN's own agent.
- **D-0088**: follow-default only on request; omitting the model still pins it.
- **D-0089**: tool groups by globs in the app, with no new server field.

Assumptions and choices:
- **Model picker placement.** The model picker stays inside the agent dialog, under Advanced, as the coordinator asked. PR L owns the composer's picker.
- **Majlis tab label.** It lives in `app/router.tsx`, which belongs to PR C, so I left it unchanged. The Agents page itself uses plain words.
- **A new chat's agent binding.**
  - For a new chat with no messages, the choice is held in the browser and sent with the first message. Choosing an agent does not create an empty chat on the server.
  - A full page reload before the first message loses that choice. This is acceptable: nothing was said yet.
- **Old WebSocket answers.** Answers saved with a private copy's id (from before 060b962) read "A deleted agent".
- **Reuse.** No new dependency. Collapsible, Switch, DropdownMenu, Badge and Button come from `components/ui/`.

## Where the code differed from the brief, and edits outside my file list

- **`frontend/src/components/StarterAgents.tsx`** (not in my list; nobody claims it). I changed one phrase, "(its permission mode, under Behaviour)" → "(its permission mode, under Advanced settings)", because the Behaviour tab no longer exists.
- **Files outside my list.**
  - `ChatThread.tsx`, `ChatMessage.tsx` and `ChatProvider.tsx`: edited only for the agent's name and picture, and the agent id read and sent.
  - `types.ts`, `hooks/useApi.ts`, `utils/historySync.ts` (+ test).
  - `frontend/.color-ratchet.json`: lowered.
- **`utils/agentDisplay.ts` `resolveAgentName`.** The app no longer uses it. I kept it because `copyFormat.test.ts` imports it (not deleted: `method.own-orphans`).
- **Colour ratchet.** It went down, 1526 → 1501. `.color-ratchet.json` was lowered to match.
- **forge substrate.** It returned `okToProceed:false` with generic questions that the brief already answers. I proceeded on the brief.
- **`forge docs sync`.** It flags most docs as STALE on common identifiers such as `MIZAN`, `starts` and `setting`. I checked the real candidates:
  - DESIGN.md's note on the agent dialog's red-on-red chip still holds: the deny chip is unchanged.
  - No doc names the old dialog tabs or "Make default".
- **Model names and ids.** I added none. The ones in the mock and the older specs were already there.

## Not run

- `forge verify`: the lead runs it.
- The full backend pytest suite was not run again after 060b962. This commit changes no backend file.
- Playwright on any spec other than my-agents, agents and smoke.

## Review fixes (d62f79d)

One commit on top of 615295a, made in response to `review-d-report.md`. Tests were written first, and each failed before its fix. No test was weakened.

### F1: the Connected apps switch undid the connector choice

- **Server** (`backend/agents/agent_settings.py:151-163`, `tool_allowed`):
  - deny still wins;
  - a tool named `mcp__<server>__…` is then decided only by the agent's `connectors` list (empty means every connector of the person's);
  - `tools_allow` never reaches past that list (D-0093).
  - `effective_tools` goes through the same function.
- **Page** (`frontend/src/utils/agentSettings.ts:289-330`):
  - `toolGroupState` takes `connectors` and reads a connector tool as the server will offer it;
  - `setToolGroup` never writes `mcp__` patterns into `tools_allow`;
  - in the dialog, `AgentModal.tsx:624` says "Only the connectors chosen below are offered." once connectors are chosen.
- **Tests:**
  - `tests/test_personal_agents.py:380`: `tool_allowed` and `effective_tools` with `connectors ["github"]` plus `mcp__*` / `mcp__drive__list` in `tools_allow`. It failed first at the drive assertion.
  - New `frontend/src/utils/agentSettings.spec.ts`: off then on; never the wildcard; the state shown before a toggle; deny wins. It failed first: 3 of 4.
  - `AgentModal.spec.tsx`: the Connected apps sentence before and after GitHub is chosen.
- **Probe rerun:**
  - `dprobe/groups.mjs`: off gives `tools_allow ["web_search"]` with `mcp__*` denied; on gives `tools_allow ["web_search"]` with no wildcard.
  - Python: drive offered False, github offered True.

### N3: messaging-app answers saved no agent id

- `backend/api/main.py:6038`: `_bab_turn` keeps the id of the agent that answered, the template's id rather than the private copy's (`_template_id`).
- `main.py:6108` saves it on the assistant row.
- Test: `tests/test_bab_telegram.py:267`. It failed first with `''` and now gives `katib`.

### N4: MIZAN's own agent, once and in one place

- `main.py:1644` `_mizan_own_agent` holds the whole rule in its docstring:
  - only a shared agent no person owns, Khalifah first;
  - an owned agent, an administrator's shared one included, is never MIZAN's own;
  - with none, nothing is marked `mizan_own` and `PATCH agent_id: null` unbinds;
  - chats, channels and watchers then use `_fallback_agent` (`main.py:1673`): the person's own agents first, then a shared one (D-0094);
  - only when that finds none does a channel keep the old `_tadbir_coordinator()` last resort (`main.py:1641`), so existing Bab tests still supply their agent that way.
- `list_agents` (`main.py:1864`) finds it once and passes `own_id` to every `_agent_view` (`main.py:1714`).
- Tests in `tests/test_chat_agent_binding.py`:
  - `:211` checks for one call per listing; it failed first with 4 calls;
  - `:229`: an administrator's shared Khalifah plus Amina's own agent. No agent is marked; Amina's chat is answered by her own agent and Omar's by the shared one; PATCH null gives `agent_id` None; Bab defaults match. It failed first.

### Two regressions from 060b962, found by the wider run and fixed in code

I unpacked both trees with `git archive` (frontend/ and research/ excluded):

| Test | cc0f68b | 615295a |
|---|---|---|
| `test_agui.py::test_an_agent_is_named_by_the_path` (expects 503) | passes | fails (got 200) |
| `test_background_jobs.py::test_a_web_chat_a_job_overtakes_before_its_stream_ends_with_the_reason` | passes | fails (`'Agent' object has no attribute 'id'`) |

- **AG-UI:** `main.py:3756` again answers 503 when the path or `forwardedProps.agent_id` names no running agent. The base contract is kept. `docs/agui.md` says so.
- **Background jobs:** `_agent_key` (`main.py:1663`) reads an agent's own id, else its key in `active_agents`. It replaced `template.id` in the stream turn and in `POST /api/chat`.
- Neither test was edited.

### Known limits (not fixed, as agreed)

- Older WebSocket answers by non-admins saved the private copy's id and read "A deleted agent" (F2).
- In the edge with no ownerless agent, the web app's first guess before the server's binding loads (`pickSelectedAgent`, the first listed agent) can differ from `_fallback_agent`'s pick. The saved answer's label is still right, because it comes from the server.

### Check tails (d62f79d's tree)

- **Backend lint and types:**
  - `ruff check backend/ tests/ scripts/`: All checks passed.
  - `ruff format --check backend/ nlp/ tests/`: 652 files already formatted.
  - `mypy backend/`: Success, no issues found in 372 source files.
- **Sweep of the 62 test files that reach the changed code**, in sequential batches of at most 5 (`prd-sweep.log`): 13 batches, every one exit=0.
  - Examples: test_agui batch 125 passed / 1 skipped; Bab batch 90 passed; background_jobs + chat_agent_binding + chat_sse 167 passed; personal_agents batch 105 passed; tadbir + unattended_approvals batch 400 passed.
- **Same five touched files with `MIZAN_DATA_DIR=/proc/mizan-nope`** (test_personal_agents, test_chat_agent_binding, test_bab_telegram, test_agui, test_background_jobs): 133 passed.
- **Frontend:**
  - typecheck: exit 0;
  - lint: exit 0, ratchet 1501/1501 (not raised);
  - `npm run test:utils`: exit 0;
  - `vitest run`: 56 files, 412 tests passed;
  - build: built in 6.54s;
  - `npm run size`: exit 0.
- **Playwright** (agents + my-agents, desktop and phone): 18 passed. This ran before the last backend-only edits; it uses the mock server, so those edits do not affect it.
- **ForgeKit:**
  - `forge precommit`: staged changes pass (14 files);
  - `forge docs sync`: clean;
  - `forge docs impact --since 615295a`: clean.
- `masalik_network.json` was rewritten by the test runs and restored; it is not in the commit.

## Restored dialog checks (898e4e5)

This is a test-only commit to `frontend/src/components/AgentModal.spec.tsx`. It restores two checks that the base test "creates an agent with its behaviour, tools and starter prompts" made and the rewritten spec had dropped:

- **A Claude model takes no temperature.**
  - The mock gains an Anthropic provider with the neutral model id `fast-1`, so no model name appears in the code.
  - A non-Claude model leaves the Temperature field enabled.
  - Picking `fast-1` under "Models from: Anthropic" disables the field and shows its note.
  - The saved settings carry `temperature: null`.
- **An empty starter prompt is dropped on save.** "Add starter prompt" is pressed twice and only the first is filled; the saved list is `["Plan my week"]`.
- **The tests catch the behaviours.** With `disabled={claude}` and the `.filter(Boolean)` in `handleSave` broken temporarily, both tests fail (2 failed, 6 passed). Restored, the file has 8 passed.
- **Unchanged since the base:** a temperature typed while a non-Claude model was chosen is still saved after switching to a Claude model, because the dialog does not clear it. The Anthropic provider never sends temperature (`backend/providers.py:688-689`), so the saved value has no effect.
- **Checks:**
  - `npm run typecheck`: exit 0;
  - `npm run lint`: exit 0, ratchet 1501/1501;
  - `forge precommit`: pass.
