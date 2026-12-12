I checked all twelve features by reading the code only. Nothing was edited or run. Of the twelve, four are missing, seven are partial and none is fully present; compaction is partial but close. All paths below are under `/home/user/wt/mizan-planning/`. Nothing in memory applied to this task.

| # | Feature | Status | Where (file:line) | What exists, numbers, and the gap |
|---|---|---|---|---|
| 1 | PreCompletionChecklist | **Partial** | `backend/agents/base.py:1872-1897`, `:1825-1837`, `:1899-1924`, `:3590-3596`; `backend/tadbir/engine.py:2047-2067`, `:2117-2151`, `:2200-2277`, `:3611-3616`; `backend/agents/execution_contract.py:51-98` | **What exists:** (a) One interception of the final answer per run, the capability nudge. It fires only when no tool ran and the model denies having tools, claims it ran code, or was asked to run code. It retracts the draft with `_RETRACT_MARKER`, retries once, and is the pattern to copy. (b) Lawwama checkpoints during the run ask only "making progress?" and never check against the request. (c) Furqan at the end only logs. (d) In the Tadbir coding hand-off, MIZAN runs its own checks after the model finishes, then gives one repair turn (`_repair_prompt`). The checks are: HTML references exist, CSS braces balance, JSON parses, `node --check`, `py_compile`, esbuild on ts/tsx/jsx (syntax only), `python -m unittest -q` when `test_*.py` exists, and ForgeKit `workspace_verify` when there is a manifest. At most 6 commands. The result counts as verified only if every check is True. (e) After the answer: Sidq, Ahl al-Dhikr, Nazm, and Tathabbut (programs only, inside Tadbir recipes). (f) `task_verified` is always False in the model loop; Tadbir sets it from `outcome.verified` (`engine.py:337-339`). **Gap:** the model is never asked, at its final answer, to check its work against the request or spec, so there is no checklist turn. The repair turn exists only in the hand-off and is driven by MIZAN's checks, not by the model. |
| 2 | LocalContext | **Missing** | `base.py:3221-3236`, `:460-465`; `backend/api/main.py:2244-2255`; `engine.py:3592-3608`; `backend/skills/builtin/coding_workspace.py:161`; `backend/workspace/store.py:615`; `backend/workspace/forgekit.py:74-129`; `engine.py:143-152` | **What exists:** the context passes only `workspace_id`, as a `Context: {...}` JSON block. The workspace-only note is generic, and the hand-off prompt is the task plus the reply language. `workspace_tree` exists, but the model has to call it. `forgekit.MANIFESTS`/`needs_tests` know about package.json and pyproject, but only MIZAN's post-check uses them. Tool availability is detected only by MIZAN's own esbuild check (exit 127). **Gap:** no project map (tree, manifests, test command) and no list of installed sandbox tools is injected at the start of a run. Also, `activate_skill` is not in `WORKSPACE_AGENT_TOOLS` (`base.py:448-453`), so the bundled python-project and web-app-builder skills cannot be loaded during a hand-off. |
| 3 | LoopDetection (per-file edits) | **Missing** | `backend/core/tawbah.py:35`, `:102-153`; `base.py:1572`, `:1764-1768`, `:2458-2490` | **What exists (TawbahLoop):** `THRASH_K=3`, counting failed results only. The signature is sha256(tool, error class, normalised message)[:16]. On the third identical failure, `stop_note` adds a `tawbah` key to the tool result, records `repeated_failure`, and, if `MIZAN_LISAN_MODELS` lists the run's model, switches the rest of the run to `wazn.stronger()`. A successful result gives no signature (`tawbah.py:106`). It has no env switch and is always on. **Gap:** nothing counts edits per path over `workspace_edit`/`workspace_write`, so successful repeated edits to the same file are never noticed. The loop already sees `block.input["path"]`, and the dispatch receipt carries `result["path"]` (`base.py:1739-1741`). |
| 4 | Time budget warnings | **Partial** | `base.py:140`, `:1365-1367`, `:1594-1600`, `:156-160`, `:1826-1832`, `:1932-1937`; `backend/core/self_healing.py:258-277`; `backend/agents/provider_limits.py:51-52`; `main.py:3039-3079` | **What exists:** the step budget is 100 (`MIZAN_CHAT_MAX_STEPS`, range 1-1000, or the agent's `max_steps`). Reaching it is a hard switch: `turn >= step_budget` adds `_WRAP_UP_PROMPT`, sends no tools, and appends a "Step budget reached" notice. Total model calls are capped at steps + continuations (20) + 2 + 2, then it raises. The only budget the model sees is the Lawwama text "turn N/step_budget", every round(4·H²) turns clamped to 1-4. The wall clock (`MIZAN_CHAT_RUN_SECONDS`, 1800 s) wraps the whole run in `asyncio.timeout`; when it expires the run ends with `chat_run_timeout` and the partial text is saved. **Gap:** no graded warnings (for example at 75% or 90% of steps). The loop never learns the wall-clock deadline or the time left. |
| 5 | Reasoning sandwich | **Partial** (the mechanism is there) | `backend/providers.py:38-43`, `:57-60`, `:351-373`, `:511-513`; `base.py:3501-3503`, `:3756`, `:2211`, `:2375-2378`, `:1584`, `:1843-1852`; `backend/tadbir/lisan.py:318-326`; `backend/agents/agent_settings.py:20`, `:57` | **What exists:** `AGENT_EFFORT` holds the agent's `settings.effort` for the whole run; otherwise `MIZAN_CHAT_EFFORT` (default `high`). `REASONING_EFFORT` is a per-call override that both create paths set already, but only to `low`, and only when an empty max_tokens answer is retried. Anthropic (`output_config.effort`) and OpenRouter (`reasoning.effort`) honour it; native OpenAI, xAI and Meta do not. **Gap:** no effort policy by phase (high for the first planning call and the final check, low in between). **Gotcha:** `providers.py:513` uses `REASONING_EFFORT.get() or effort`, which skips the per-model clamp in `anthropic_effort`. A per-call `xhigh` or `max` would reach older models unchecked. |
| 6 | Build-verify guidance | **Partial** | `base.py:3129-3138`, `:460-465`; `coding_workspace.py:621-628`; `backend/agent_skills/library/python-project/SKILL.md`, `web-app-builder/SKILL.md` | **What exists:** the base prompt says "inspect, edit, run, inspect results, then publish. A failed run is not a completed task". The workspace note says read first, keep changes small, run checks, never claim a pass without a tool result. `workspace_verify` says to call tests passing only on PASS. The bundled skills have step loops, including "add focused tests for new behaviour", but only load through `activate_skill`. **Gap:** no explicit Plan & Discover → Build (write tests if none) → Verify (run tests, read the full output, compare to the spec) → Fix block in coding runs, and nothing gates such a block to `_workspace_only` or a bound workspace. |
| 7 | Harness profiles (per model) | **Partial** | `agent_settings.py:24-38`, `:130-158`; `base.py:3066`, `:3160-3166`, `:677`, `:1218`, `:3142-3150`, `:3167-3187`, `:491-503`, `:1376`; `providers.py:46-70`, `:80-84`, `:351-373`, `:520-540`; `backend/tadbir/wazn.py:39-41` | **Per agent, not per model:** temperature, effort, max_steps, max_output_tokens, orchestration, permission_mode, tools allow/deny, connectors, skills, plus the persona in `config["system_prompt"]`. **Ad hoc per provider/model:** `supports_tools=False` drops tools and rewrites the prompt; `mizan-owned` gets its own system prompt; effort is clamped by Claude family; the Nemotron reasoning budget; `accepts_images` (from the OpenRouter catalog; used at `providers.py:758/812/933` and `wazn.py`); server-side compaction for Anthropic only. A per-call model swap already works through the `_execution_provider` ContextVar (Tawbah uses it). **Gap:** no registry keyed by model id that overrides prompt, tools or loop hooks. |
| 8 | Steering queue | **Missing** | `main.py:2682-2698` (`/api/chat/stream`, 409 `chat_stream_active`), `:3344-3355` (`/api/chat`), `:2329-2332` (delete chat), `:8874` (WS waits for `execute` inline); `backend/api/chat_stream.py:39-78`; `frontend/src/features/chat/ChatProvider.tsx:1413`, `:885-898`; `frontend/src/features/chat/Composer.tsx:309`, `:440-449` | **What exists:** a second message is refused with 409. The frontend returns early while streaming, swaps Send for Stop, and on `chat_stream_active` marks the message `notStarted` and puts the text back in the input. **Existing pattern to copy:** per-chat in-process futures for approvals (`backend/security/approvals.py:204-246`, route `main.py:3629`) and elicitations (`main.py:3671`), keyed by user and session like `_stream_runs`. **Gap:** no queue and no injection into the running loop. |
| 9 | Compaction | **Partial** (close to present) | `backend/reasoning/context_engine.py:126-145`, `:284-316`; `base.py:1474-1476`, `:1369-1413`, `:1478-1523`, `:165-180`, `:5157-5159`, `:5288`; `providers.py:520-540`; `main.py:2153-2161` | **History between turns:** fill 0.5 of the window (`MIZAN_CONTEXT_FILL`, 0.1-0.8), cap 150k (`MIZAN_CONTEXT_HISTORY_TOKENS`), room = window − (output budget + window/4) − max(32, window/32). The summary share is history/8 (/4 for windows ≤ 8K); chunks are min(0.5·window, 100k). The trigger is not 80% of the window: it fires when unsummarised turns exceed the history budget (about 50%), then folds until half the budget remains. The summary is persisted in `session_summaries`, with an extractive digest if no model is available. **Within one run:** Anthropic gets server `compact_20260112` at clamp(window/2, 50k, 150k) input tokens. Other providers: past 60% of the window, older `tool_result` blocks over 600 chars become `{"compacted":true,"excerpt":first 500}`; the last 2 tool turns and skill content are kept. Each tool result is capped at `MIZAN_CHAT_TOOL_RESULT_CHARS` (20k), keeping 70% head plus a tail, as valid JSON. `_fit_request_to_window` drops the oldest history, then shrinks max_tokens. The `compact_context` tool's 80% threshold applies to a history the model passes in, not the loop's messages. **Gap:** no offload to files; excerpting loses the full result, with no path to re-read it. |
| 10 | LSP diagnostics | **Missing** | `engine.py:2234-2246`; `backend/agents/specialized.py:584`, `:603-607` | **What exists:** only MIZAN's own syntax checks, after the hand-off. Katib's `lint_code` runs `pylint`/`flake8` through `bash`, is not scoped to a workspace, and is not called after edits. `workspace_edit` returns only a diff (`store.py:496-519`). **Gap:** no ruff, tsc or pyright diagnostics returned after a workspace edit. |
| 11 | Subagents | **Partial** | `base.py:5440-5489`, `:864-881`, `:3354-3357`, `:3495-3496`, `:1745-1756`, `:1190-1192`; `backend/tadbir/engine.py:559-574`, `:637-665`; `backend/tadbir/majlis.py:73-77`, `:126-155`; `backend/skills/builtin/majlis_social.py:708-756`; `backend/agents/federation.py:242-288` | **`delegate_task` tool:** the target is the first role match in `_agent_registry` (not Majlis). It runs `target.execute(task, {"history": []})`, so it starts from a fresh history; this is the only isolation. It returns `{delegated_to, success, result[:2000]}`. Cycles are blocked by `_execution_stack`. There is no parallel cap: several calls in one turn go through `asyncio.gather` unless the approval mode is not `auto` or the call is a workspace or discovery tool. `can_delegate` is never checked, and the tool is not in `WORKSPACE_AGENT_TOOLS`. **Majlis:** MIZAN picks one agent per part by Thompson sampling over Beta priors (specialist 20/2, steward 10/4, other 2/4, forgetting 0.98). Parts given to the same agent run in order; different agents run in parallel, uncapped. Each worker runs a Tadbir recipe and returns an `Outcome` (text, verified, facts); it is not a model loop. `majlis_delegate` only sends a message. **Gap:** no subagent with its own model loop, a scoped toolset, a parallel cap, or a structured summary return. |
| 12 | Programmatic tool calling | **Missing** | `base.py:5023-5051`; `coding_workspace.py:236-261` | **What exists:** code runs in the sandbox (`python_exec`, `workspace_run`; Qiyas and Hifz programs) with no bridge back to MIZAN tools. The one-shot sandbox is offline; the session sandbox has an egress allowlist. **Gap:** nothing lets sandbox code call tools, and no server-side code-execution tool is used. |

## `_agentic_loop` structure (`backend/agents/base.py:1537-1938`)

**Upstream of the loop**
- `think` (1203-1343) builds `system_prompt` once at 1215. It is kept byte-stable for the prompt cache (comment at 3075-3077), so text added during the run should go in user messages, as Lawwama and wrap-up already do.
- It builds messages (1216) and the tool catalog (1225-1256): language-only gets no tools; workspace-only gets `WORKSPACE_AGENT_TOOLS` and no catalog. It inserts QCA, NLP, Lawh and memory user blocks before the current request (1281-1327), then calls the loop (1331).

**Setup (1564-1590)**
- Line 1572: `loop_guard = TawbahLoop()`.
- 1574-1582: continuations, `step_budget`, `tool_result_chars`.
- Run flags: `capability_nudged`, `wrapping_up`, `turn` (counts tool rounds), `model_calls`.

**`while True:` (1592)**
1. **Before the call:** 1593-1595 model-call cap; 1596-1600 step budget leads to `_WRAP_UP_PROMPT`. This is the place for step and time warnings and steering-queue injection.
2. 1602-1610: `max_tokens`, `request_tools` (empty when continuing or wrapping up; `tool_catalog.schemas()` is re-read each iteration). 1611: `_compact_run_messages`. 1612: `_fit_request_to_window`.
3. **Provider call (1619-1688):** stream at 1623-1638, blocking at 1640-1643. `IncompleteToolCall` is retried at 1644-1666; 429/5xx at 1667-1688. Per-call effort would go inside `_blocking_create` (2211) and `_streaming_create` (2375). For streaming, set it before `copy_context` at 2376.
4. 1694-1702: split text blocks from `tool_use` blocks.
5. **Tool branch (1704-1838):**
   - `run_block`/`dispatch` (1711-1743) emit `tool_start`/`tool_result` events.
   - Calls run one at a time when the mode is not `auto` or any call is `workspace_*`/discovery (1747-1754), otherwise through `gather`.
   - Per result (1763-1817): **TawbahLoop hook at 1764-1768**, then `_last_tool_results`, the `[Tool:]` marker (1770), Yaqin/Lawh, and Amanah fencing (1802-1814). This is the place for per-file edit counting.
   - **Tool results are appended at 1820-1822** (assistant turn, then the user `tool_results` message).
   - `turn += 1` at 1824. **Lawwama checkpoint at 1825-1837**, the precedent for after-turn hooks. Then `continue`.
   - Never insert text between the `tool_use` turn and its `tool_result`.
6. **Final-answer branch (1840-1938):** the final answer is decided here.
   - 1843-1852: low-effort retry. 1854-1868: max_tokens continuation. 1870: `truncated`.
   - **1872-1897: capability nudge, the slot for PreCompletion** (once-flag, `assistant_turn_content`, user prompt, `_RETRACT_MARKER`, `continue`).
   - 1899-1924: Furqan. 1926-1937: notices. **Return at 1938.**

**Downstream of the loop**
- `_model_turn` (3818-3879) consumes the generator. It resets text on `_RETRACT_MARKER` (3832-3835) and summarises when there is no text (3861-3876).
- In the coding hand-off, `_model_turn` runs up to twice (task, then repair at `engine.py:2052`/`2063`), so hooks in the loop apply inside both turns.
- `_execute_run` (3458-3758) binds the run's ContextVars (3490-3503) and runs the gates after the answer (3561, 3595-3596).
- Tool gate chain: `_execute_tool_safe` (2492) → `_execute_tool_checked` (2526-2705) → `_dispatch_tool` (2810).

**Dead hook points:** `backend/core/hooks.py:165-185` declares `agent.messages`, `agent.tool.before/after`, `agent.response` and `provider.before_call`, but nothing applies them. `hook_registry.apply` appears only in a docstring. Also dead: `max_tool_turns`, `MAX_TOOL_TURNS` and `can_delegate` (1185-1201), and the loop docstrings that mention them are out of date.

## How env switches are registered (pattern to follow)

1. Register in `backend/runtime_settings.py` `SETTINGS`: `Setting(key, group, label, kind, description, default, choices, minimum, maximum, apply)`. Examples:
   - `MIZAN_WORKSPACE_AGENT` (on/off): lines 118-124
   - `MIZAN_TABAYYUN`: lines 85-91
   - `MIZAN_CHAT_MAX_STEPS` (int, 1-1000): lines 289-290
   - `MIZAN_ANTHROPIC_COMPACTION` (bool): lines 299-300
   - `apply="live"` is the default, so values are read at use time.
2. Read it with `os.getenv` at the point of use:
   - `engine.py:1986`: `os.getenv("MIZAN_WORKSPACE_AGENT","on").strip().lower() != "off"`
   - `backend/tadbir/tabayyun.py:55`
   - `providers._env_flag` at `providers.py:376-380`
   - For limits an agent can override, use `_bounded_generation_config(key, default, min, max)` (`base.py:1425-1432`). It reads `self.config[key]`, then `MIZAN_CHAT_<KEY>`.
3. For a per-agent override, add the key to `agent_settings.DEFAULTS`, `AgentSettingsPatch`, and `_CONFIG_KEYS` (`agent_settings.py:24-68`, `:130-138`), and bind it in `_execute_run` (`base.py:3501-3503`).
4. Set a test default in `tests/conftest.py:31-46` (features that call outside services are turned off there).
5. Document it in `docs/admin-settings.md` and `docs/chat-limits-and-metrics.md`, and add a normalisation case in `tests/test_runtime_settings.py:28-41`.

## Tests to extend (under `tests/`)

- **Loop behaviour:** `test_chat_reliability.py` (helpers `FakeProvider`, `make_test_agent`, `text_resp`, `collect` at lines 38/87/105/113) and `test_context_engine.py` (step-budget test at 188, cut-off tool call at 170, compaction tests).
- **Loop detection:** `test_tawbah_loop.py` (`agent_with`/`run` helpers at 100-130).
- **Final-answer nudge and "an ordinary chat sends only `mizan_discover_tools`":** `test_dynamic_tool_catalog.py` (nudge tests at 586 and 605).
- **Effort:** `test_reasoning_budget.py`, `test_anthropic_api_2026.py`.
- **Settings and profiles:** `test_personal_agents.py`, `test_runtime_agent_settings.py`, `test_runtime_settings.py`.
- **Coding hand-off:** `test_tadbir.py` (`handoff` fixture at 1924; hand-off tests at 1986-2300) and `test_workspace_forgekit.py:527`.
- **Workspace tools and diagnostics:** `test_workspace_coding_tools.py`, `test_coding_workspace.py`.
- **Steering:** `test_chat_sse.py:133` (409 `chat_stream_active`), plus frontend `src/utils/chatRecovery.test.ts` and `chatRecoveryTransport.test.ts`.
- **Other:**
  - `test_execution_contract.py` (`completion_status`)
  - `test_agent_activity.py` (events)
  - `test_amanah.py` (any injected project context must stay fenced as data)
  - `test_agent_comprehensive.py:462` (delegation)
  - `test_provider_resilience.py`
  - `test_api_reference.py` (fails if a new route is missing from `docs/api-reference.md`)

## Key files

- /home/user/wt/mizan-planning/backend/agents/base.py
- /home/user/wt/mizan-planning/backend/tadbir/engine.py
- /home/user/wt/mizan-planning/backend/core/tawbah.py
- /home/user/wt/mizan-planning/backend/providers.py
- /home/user/wt/mizan-planning/backend/reasoning/context_engine.py
- /home/user/wt/mizan-planning/backend/runtime_settings.py
- /home/user/wt/mizan-planning/backend/agents/agent_settings.py
- /home/user/wt/mizan-planning/backend/agents/execution_contract.py
- /home/user/wt/mizan-planning/backend/skills/builtin/coding_workspace.py
- /home/user/wt/mizan-planning/backend/api/main.py
- /home/user/wt/mizan-planning/backend/security/approvals.py
- /home/user/wt/mizan-planning/frontend/src/features/chat/ChatProvider.tsx