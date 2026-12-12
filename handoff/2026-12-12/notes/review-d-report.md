# Review: PR D (personal agents), cc0f68b..615295a

## VERDICT: ALLOW (one SHOULD-FIX recommended before merge, no BLOCK)

No path found by which a person binds, runs, or reads another person's private agent or its
instructions. Visibility is re-checked on every run and on every history read. SQL is
parameterized. The migration is idempotent. Mahw still erases the binding.

## Findings (most severe first)

### F1 SHOULD-FIX: the "Connected apps" switch undoes the agent's connector choice
- `frontend/src/utils/agentSettings.ts` `setToolGroup` (on, with a non-empty `tools_allow`)
  adds `mcp__*` to `tools_allow`. The server's `backend/agents/agent_settings.py:149-163`
  `tool_allowed` offers a connector tool when `server in connectors or _matches(name, allow)`.
  `mcp__*` in allow therefore offers every connector server, whatever the agent's `connectors` list says.
- Probe (`dprobe/groups.mjs` + python): start `{tools_allow:["web_search"], connectors:["github"]}`.
  Switch apps off and then on, and you get `tools_allow:["web_search","mcp__*"]`.
  `tool_allowed(..., "mcp__drive__list")` goes from False to True.
- `toolGroupState` also shows the apps group as "on" before any toggle, while
  `mcp__drive__*` is not offered (it treats every `mcp__` tool as usable when allow is non-empty
  and ignores `connectors`).
- Bound: the person's own connectors and their per-tool allow/ask/never policies still apply, so
  nothing goes beyond what the person may do. It widens only the agent's own narrowing.
- Fix: never add `mcp__*` to allow (leave connector choice to `connectors`), and make
  `toolGroupState` read `connectors`. Test: a Vitest case with the sequence above, asserting
  `tools_allow` has no `mcp__*`.

### F2 NOTE: old WebSocket answers by non-admins will read "A deleted agent"
- Before this change, `websocket_endpoint` saved `agent.id` after `chat_agent_for`. For a non-admin
  that is the private copy's uuid (`_private_agent`, main.py ~2308-2330), not the template id. Now it
  saves `answering_id` (the template id, main.py:12085/12216/12249), but rows already saved keep the
  copy id. `answeringAgent` (features/agents/agents.ts) finds no such agent, so it shows "A deleted
  agent" on them. Impact is small because the web app sends text over `/api/chat/stream`, which already
  stored the template id.

### F3 NOTE: Bab answers record no agent, and Bab ignores a chat binding
- `_bab_turn` saves its reply with no `agent_id` (main.py:6067), and it picks the agent through
  `_default_agent_for` (main.py:5990), never through `_chat_agent`. The docs line in CLAUDE.md says this
  is intended ("default agent answers ... Bab channels and watchers"). The answer label falls back to the
  chat's current agent (`answererOf` fallback), which can name the wrong agent. The brief's clause "if a
  saved answer does not record its agent, record its id when saving" is met for the web, non-stream and
  WebSocket chats, but not for Bab.

### F4 NOTE: `_mizan_own_agent()` sorts every agent on every call
- main.py:1643-1654. `_agent_view` calls it once per agent (main.py:1704), so `GET /api/agents`
  costs O(N^2 log N). Fine at today's sizes. If no ownerless shared agent exists, an admin's shared
  agent becomes "MIZAN's own".

## Checked and sound
1. Binding. `PATCH /api/chat/{id}` checks `authorize_session` first. Then `_visible_agent` gives 404
   before anything is written (main.py:2672-2695). The test covers a title sent with it not being
   applied. `_chat_agent` (main.py:1657-1683) re-checks `_agent_visible` for both a named and a stored
   agent on every message. If a named agent is not visible, MIZAN's own answers and the binding is kept.
   If the stored agent is gone or not visible, the chat is unbound. `GET /api/chat/{id}` returns
   `agent_id` only when it is visible (main.py:5185-5196). My probe: Omar's agent is shared, Amina
   binds it, Omar unshares it. Amina's GET returns null, her next message is answered by MIZAN's own,
   and Omar's agent is not run.
2. Precedence. The stream, non-stream `/api/chat` and WebSocket chats all use `_chat_agent`. A request
   field cannot reach an agent the person may not use. `chat_agent_for` also falls back for an agent
   that is not visible. `/api/tasks`, Bab and watchers are unchanged and use the default agent (F3).
3. Instructions. `_agent_view` still removes `system_prompt` when the person may not edit the agent.
   Export blanks it, and clone copies it only when editable (main.py ~1966, ~2006). The new fields
   (`follows_default`, `mizan_own`) are not sensitive. The UI's "instructions were not copied" toast
   uses the same condition (`AgentsPage.tsx:121`).
4. Tools. The server still only narrows (`tool_allowed` together with the harness and the chat's own
   check, base.py:1185-1187). Unknown names from the client only narrow. See F1 for the connectors case.
5. Model. `follow_default` stores no `provider_override`. `DELETE /api/agents/{id}/model` takes the
   provider and model from the server's runtime only and needs edit rights (403/404 are tested). Calls
   still go through Iqtisad.
6. Import. Amanah still scans the import. The UI now shows `detail.message`, a fixed server sentence,
   never the payload (`useApi.ts`).
7. dhikr.py. `_BINDING_SQL` holds fixed statements chosen by a column key that never comes from a
   request, and every value is a `?` parameter. The column loop is idempotent (the test opens the
   database twice). Every read and write is scoped by `owner_id`. Mahw deletes the `chat_sessions` row
   (mahw.py:589).
8. Delete. The tests cover the fallback after a delete. Ids are uuid4 (base.py:675), so a binding is
   not brought back to life by a new agent with the same id, and visibility is re-checked anyway.
9. Tests and gates. The 6 changed lines in `test_chat_sessions_api.py` only add the `agent_id` column
   to the expected schema and rows, plus a rename. The Vitest assertions that were removed belonged to
   the old tabs and the required model id, and each has a replacement. The axe toast exclusion is
   `.exclude("[data-sonner-toaster]")` in `my-agents.spec.ts` only. `agents.spec.ts` keeps the
   `disableRules(["color-contrast"])` it had on base. The colour ratchet went down (1526 to 1501). The
   diff adds no `noqa`, `type: ignore` or lint-disable. The binding tests go through the real routes
   (`/api/chat/stream`, `PATCH`, `GET /api/chat/{id}`, `PUT /api/agents/default`).
10. Accessibility (code reading only). The group switches have a `Label htmlFor` and
    `aria-describedby`. The header trigger has `aria-label="Who answers: …"`. The dialog has
    `max-h-[calc(100dvh-2rem)] overflow-y-auto`. Text is `text-xs` (12px) or larger. Playwright was not run.

## What I ran
- `pytest tests/test_chat_agent_binding.py tests/test_personal_agents.py tests/test_chat_sessions_api.py`: 68 passed.
- `pytest tests/test_api_reference.py tests/test_dynamic_tool_catalog.py tests/test_chat_sse.py`: 141 passed.
- Probe `dprobe/test_probe_unshare.py`: the unshare and override assertions passed. Its last line,
  `GET /api/agents`, errored only because the test's fake agent has no `to_dict`.
- `ruff check` on the changed Python files: All checks passed.
- `npx vitest run` on the agents features, AgentModal, dialog, useApi and agentSettings specs: 36 passed.
- `node --experimental-strip-types dprobe/groups.mjs` plus the Python `tool_allowed` check: reproduced F1.
- Not run: Playwright, vite build, mypy, the full suite.

---

# Re-review of d62f79d (615295a..d62f79d, 14 files; merge 6a42a04 ignored)

## VERDICT: ALLOW. F1 is fixed. No new BLOCK or SHOULD-FIX; four NOTEs below.

### F1: fixed, and the boundary holds where tools are offered
- Server: `backend/agents/agent_settings.py:151-165`. A connector tool is now offered when
  `not connectors or server in connectors`, and `tools_allow` can no longer reach past it.
  Python probe:
  - `{tools_allow:[web_search, mcp__*], connectors:[github]}`: `mcp__drive__list` False,
    `mcp__drive__resources_list` False, `mcp__github__x` True. The resources tools share the
    `mcp__<server>__` prefix, so the same check covers them.
- Client: re-running `dprobe/groups.mjs`, toggling off then on now gives
  `tools_allow:["web_search"]` with no `mcp__*`. Before any toggle the group reads "off"
  (drive is not offered), which matches the server.
- Where it is enforced: `BaseAgent.get_tool_schemas` → `base.py:1185` (`tool_allowed`).
  - Model loop: the catalog is built from those schemas only, and `base.py:2309-2316` returns
    "Tool definition was not offered" for a model that names `mcp__drive__list` directly.
  - Discovery: `mizan_discover_tools` searches that same filtered catalog.
  - Tadbir `use_tool`: `amal.candidates` (`amal.py:33-43`) also reads `get_tool_schemas()`.
  - Sub-agents: `subtask` runs on a copy of the same agent, so its config applies.
- NOTE: `_execute_tool_checked` (`base.py:~3609`) enforces only denials at call time
  (`harness.denied_by`), not allow lists or connector choice. Every caller I found goes
  through the filtered schemas, so I have no failing path. It is offer-time enforcement only.
- NOTE: a delegated agent (`delegate_task`) inherits the parent run's denials, not its
  connector choice. This was already so on base.
- Empty list and unset mean the same thing: `settings.get("connectors") or []` treats both
  as "all of the person's connectors". The page says "None picked: all of them."
  (`AgentModal.tsx:672`), which matches.
- NOTE (narrowing, documented as D-0093): a saved agent with `connectors:[github]` that ticked
  `mcp__drive__list` under single tools loses that tool. Nothing widens.

### N4: the fallback is bounded; its choice is arbitrary but stable
- `_fallback_agent` (`main.py:~1674`) picks the person's own agent, else any shared one. It
  never picks someone else's private agent, for an administrator either (`shared` is read
  per agent). This applies only when no ownerless shared agent runs. Built-in agents are
  ownerless, so in practice that means none were loaded.
- Persona and tools: an own agent carries a persona and tools the person set themselves,
  but not ones they chose for this chat. A shared agent with an owner is an administrator's
  (only admins can share), and that admin can change its instructions later. That is the
  same trust as choosing any shared agent, and better than base, which took
  `next(iter(active_agents))` whatever it was.
- Stability: it is the first match in `active_agents` order. That stays the same between
  requests, and changes only when agents are created or deleted, or on restart if the load
  order changes. Watchers and channels run under deferred approvals, so a changing action is
  held, not run.
- `_mizan_own_agent` is now looked up once per listing (tested), and an admin's shared agent
  is never "MIZAN's own" (tested).

### The two regression fixes
- 503 on `/api/agui/<missing>`: `tests/test_agui.py:487-494` (an existing test, from base
  commit 7b49084) catches it, and it passes now (27 passed). My first review missed it
  because I ran only the six files touched by the diff plus test_chat_sse, not the routes that
  call `_chat_turn` indirectly. Lesson: run every suite that calls `_chat_turn`. Today that is
  test_agui, the Bab tests and the AGI-test/debug compare suites.
- NOTE: the restoration is not exact. The new check sits before the 422 props validation, the
  429 limit and `authorize_session`, and it also covers:
  - a resume-only run (`turn.message is None`): base decided interrupts there without the
    agent; now a client naming a deleted agent cannot resume through this route
    (`/api/chat/held/{id}` still works);
  - a "/" command, which base let through `not req.content.startswith("/")`.
  Both refuse more, never less.
- `_agent_key` (`main.py:~1663`) uses the agent's `id` when it is a string, else its dict key.
  Base used the dict key only. It matches base for every real `BaseAgent`, whose id is its key.
- NOTE: `_chat_agent` still reads `named.id` directly, so a request naming an agent with no
  `id` attribute would still raise. Only test fakes lack one.
- I did not find which suite has the bare stream agent the builder fixed.

### N3: the saved id is the template's
- `main.py:6038` saves `_template_id` or `id`. A non-admin's private copy carries
  `_template_id = template.id` (`main.py:2357`); an admin gets the template itself.
- `chat_agent_for` first swaps an agent the person may not see for the coordinator, so the
  saved id is always one the person can see.
- Test `test_bab_telegram.py::test_a_channel_answer_names_the_agent_that_answered` asserts it
  with a copy whose id differs (`"copy-of-katib"` → saved `"katib"`).

### Assertions removed or loosened
- None. The only `-` lines in tests and frontend are the old code the fix replaces.
- The test fake gained `to_dict` so `GET /api/agents` can run in the binding tests.

### What I ran (one file at a time)
- `test_agui.py`: 27 passed
- `test_chat_agent_binding.py`: 7 passed
- `test_bab_telegram.py`: 13 passed
- `test_personal_agents.py`: 39 passed
- F1 probes, Node and Python, as above.
- Not run: Vitest (the new `agentSettings.spec.ts`), mypy, ruff, the full suite.
