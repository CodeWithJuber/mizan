# Harness nudges in the agent loop

When the model drives the work (the agent loop in `backend/agents/base.py`
`_agentic_loop`: the `llm` and `hybrid` modes, and the coding hand-off of
[agentic-coding.md](agentic-coding.md#coding-beyond-mizans-recipes)), MIZAN adds a few
notes for the model along the way. They come from LangChain's "Improving Deep Agents
with harness engineering" (17 February 2026), where these changes alone, with the
model fixed, moved deepagents-cli from 52.8% to 66.5% on Terminal Bench 2.0. Two of
MIZAN's own complete them.

Every one is a **note, never a block**: nothing is refused, held, asked about or run
again because of it, and the tools, approvals and checks of
[agentic-coding.md](agentic-coding.md) apply as before. Each has its own setting
(System settings → Agents, `backend/runtime_settings.py`), `on` by default; `off`
removes it. The code is in `backend/agents/harness.py`.

## Where the notes go

The system prompt is built once per run and stays byte for byte the same through it,
so the provider's prompt cache keeps hitting. A note added during the run is a user
message after a turn's tool results, as the Lawwama checkpoint and the step-budget
wrap-up are; it never goes between a tool call and its result.

## The nudges

| Setting | What the model gets |
|---------|---------------------|
| `MIZAN_PRECOMPLETION` | **Check before finishing.** Once per run, when the model gives its final answer (no tool calls) after a change it has not checked, that draft is withdrawn (`_RETRACT_MARKER`, as the capability nudge does; see [the draft on screen](#a-withdrawn-draft-on-screen)) and the model gets one message: re-read the request and list each thing it asks for, check each against what the tools actually returned, run the project's tests (`workspace_verify`) if it changed code and read the full output, fix what falls short, then answer. The tools stay offered for that turn. A change is a successful call whose `security.approvals.tool_category` is `edit` or `execute`; a refused, declined or failed call changes nothing, and a check is not a change (`workspace_verify`, `run_tests`, or a `workspace_run`/`bash` whose command runs tests: `pytest`, `npm test`, `go test`, `cargo test`, `node --test`, `vitest`, `jest`, …). A passing check after the last change (ForgeKit's `PASS`, a test command that exited 0) means the model has checked already, so its final answer is kept; a later change needs the check again (`harness.verifies`, `check_passed`). Never for read-only or conversational runs, never twice in one execution (the coding hand-off's repair turn does not get a second one), never while wrapping up at the step budget, and not after an answer that needed length continuations. |
| `MIZAN_EDIT_LOOP` | **The same file again and again.** `TawbahLoop.observe_edit` (`core/tawbah.py`) counts successful `workspace_edit`/`workspace_write` calls per file (`./a`, `a//b` and `/a` are one path). The 4th, 8th, … edit of one file carries `"edit_loop": "You have edited <path> N times in this run. Consider reconsidering your approach: …"` in its result. The threshold, 4, is ForgeKit's. Repeated *failures* stay Tawbah's (the third identical failure). |
| `MIZAN_BUDGET_WARNINGS` | **Budget left.** Before a model call, once each when 50%, 75% and 90% of the run's budget is used, the larger of the step budget (`MIZAN_CHAT_MAX_STEPS` or the agent's `max_steps`) and the wall clock: `"<x>% of this run's budget is used (<steps> steps / <minutes> min left): finish the required work and verify it."` A jump past two thresholds says the higher one. The clock is the chat run's own deadline (`agents.provider_limits.run_clock`, bound where the chat route sets its `asyncio.timeout` of `MIZAN_CHAT_RUN_SECONDS`), or `MIZAN_CHAT_RUN_SECONDS` from the loop's start where no route bound one. When the Lawwama checkpoint was added on the same turn, the warning joins it as one message. |
| `MIZAN_EFFORT_SANDWICH` | **More effort to plan and to verify.** The first model call of a loop (planning; the coding hand-off's repair turn is a loop of its own) and the call after the PreCompletion message (verification) use one effort step above the run's own (the agent's `settings.effort`, else `MIZAN_CHAT_EFFORT`, else `high`; ladder low < medium < high < xhigh < max), the tool turns between use the run's own. The level is clamped to what the model supports, so on a model without `xhigh` the raised level is `high` again and nothing changes. LangChain measured xhigh–high–xhigh at 66.5%, high alone at 63.6% and xhigh alone at 53.9% (timeouts). Only Anthropic models get it: they are the provider MIZAN sends a base effort to (`output_config.effort`); on OpenRouter MIZAN sends no base effort (the model keeps its own default) and on budget-only models a raised level would give reasoning about 95% of the output limit, so there only the low-effort retry is sent, as before. The retry after an empty, length-limited answer stays at `low` and wins over the sandwich. |
| `MIZAN_BUILD_VERIFY` | **Build and verify guidance.** A run on a project (a chat bound to one, or the coding hand-off) has four steps in its system prompt: plan and discover (read the request, look at the project, decide how to verify), build (write tests where none exist, with edge cases), verify (run the tests, read the full output, compare with the request, not with your own code), fix; and: "Your work will be checked by running it; use exactly the paths and names the request gives." |
| `MIZAN_LOCAL_CONTEXT` | **The project, read once.** At the start of a coding run on a project, one data block before the request. The coding hand-off always gets it; a chat bound to a project gets it only when the request works on code: what Fahm read for the run (families `code` and `make`), or, where Tadbir read nothing (`llm` mode), Qasd's decisive reading of the words, so "salaam" in a project chat reads no files and probes nothing. The block holds the files to depth 2 (at most 60 entries; what `node_modules`, `.venv` and other dependency or cache folders hold is not listed), the manifests (`package.json` scripts, `pyproject.toml` `[tool.*]` sections and dependencies, `requirements*.txt`), the test command they imply (`npm test`, `pytest`, `go test ./...`, `cargo test`; with ForgeKit's manifests (`workspace/forgekit.py` `MANIFESTS`) `workspace_verify` runs them), and which of node, python3, npm, pip, pytest, ruff and tsc the project's sandbox has. The tools are probed once per project session (the live session, or the one-shot sandbox), the command bounded by the runner and never cancelled half way, and kept for 30 minutes; with no runner configured nothing is probed and the block says "unknown". Source files are named, never read in. The block is the project's data: neutralised and fenced by Amanah like other project text (an instruction found in it taints the run), and it is never part of the system prompt. |
| `MIZAN_EDIT_DIAGNOSTICS` | **Diagnostics after an edit.** After a successful `workspace_edit` or `workspace_write` the model chose, the edited file is checked in the project's live sandbox session, where `workspace_run` runs commands (never this host, for anyone): `ruff check --no-fix --no-cache --output-format concise <file>` for `.py`, `node --check <file>` for `.js`/`.mjs`/`.cjs`, and for TypeScript `tsc --noEmit -p . --pretty false --incremental false --composite false` only when the project has a `tsconfig.json`, keeping the lines about that file. The two flags keep tsc from writing a build-info file into the project whatever the config says (`extends`, `incremental`, `composite`, `tsBuildInfoFile`; checked with tsc 5.9, 6.0 and 7.0); a configuration tsc cannot read adds nothing. Only in a live session: a one-shot run would copy the whole project to the runner for each edit, and the runtime image has node but neither ruff nor tsc (a session has the project's own installs). The command is bounded to 10 seconds by the runner; the call is never cancelled from MIZAN's side, since the session first syncs the project and a sync cut off half way is worse than a slow note. Skipped when no session runs, the checker is missing or the check timed out. The result gains `diagnostics`: `command`, `findings` and the first 30 lines, fenced as data. |
| `MIZAN_RESULT_OFFLOAD` | **Long results kept whole.** When a run outgrows about 60% of the model's window (non-Anthropic providers; Claude compacts on the server), older tool results over 600 characters become an excerpt (`{"compacted": true, "excerpt": …}`, the last two tool turns kept). Each result is held as it arrives, serialised before the per-result clip (`MIZAN_CHAT_TOOL_RESULT_CHARS`), with secrets covered by Satr, so the excerpt's `"ref": "r3"` names the whole result, the middle of a long log included, not the head and tail the model saw. The read-only `read_result(ref, start, length)` tool returns a slice of it (at most 16,000 characters, and a third of the per-result clip, so it is never clipped again), fenced as data. Ordinary chats find it with `mizan_discover_tools` like any other tool; it is never pinned into a request. The coding hand-off, which sends its project tools directly, has it with them. The store lives as long as the loop: at most 2 MB of each result, 16 MB in all and 256 entries, the oldest dropped first. |

## A withdrawn draft on screen

When the loop withdraws a draft (PreCompletion, or the capability nudge after "I have
no tools"), the text it already streamed is withdrawn from the transport too: the
agent sends a `retract` frame with the draft's text (`BaseAgent._model_turn`), and the
chat stream drops it from what it has sent when it is what streamed last
(`api.chat_stream.withdrawn`). The SSE stream, the REST chat and the WebSocket chat then
send `chat_retract` with the draft's length in code points, and the web chat's live
reply drops it (`StreamBuffer.retract`, `streamInto`). A partial reply saved after a
failure (`persist_partial`, the WebSocket and REST error paths) never holds a withdrawn
draft. A run whose answer is held back (pasted injection, a counted form) streamed no
draft, so there is nothing to withdraw. Task streams say `task_retract`.

`activate_skill` is also among the coding hand-off's tools now, so a skill's steps can
guide work on a project.

## Tests

`tests/test_harness.py` (budget warnings, guidance, LocalContext, diagnostics,
offload), `tests/test_chat_reliability.py::TestPreCompletion` (with the stream
retract), `tests/test_chat_sse.py` and `tests/test_legacy_chat_delivery.py` (the
retract on SSE, REST and WebSocket), `frontend/src/features/chat/liveReply.spec.ts`,
`tests/test_tawbah_loop.py` (edit loop) and `tests/test_reasoning_budget.py` (the
sandwich and the per-call effort clamp). Other suites run scripted models through fixed
sequences, so `tests/conftest.py` turns `MIZAN_PRECOMPLETION` and
`MIZAN_EFFORT_SANDWICH` off for them (the other six stay on); the tests above turn
them on.
