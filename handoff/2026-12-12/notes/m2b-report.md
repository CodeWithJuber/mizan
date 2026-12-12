# M2b: rerun failed runs, failure cohorts, trace analyzer

Worktree `/home/user/wt/mizan-replay`, branch `ccr-7b6d230e-z77qst-replay`, on top of
`92b1e0d` (the imtihan branch, PR #50). Nothing pushed.

## Commits

| Commit | What |
|---|---|
| `e06e5de` | feat(oversight): rerun a recorded run and group failed runs into cohorts (backend, tests, regenerated `docs/api-reference.md` + `docs/openapi.json`) |
| `079b314` | feat(frontend): rerun a run with the current harness from Settings > Oversight |
| `b80ad24` | docs(oversight): document reruns, failure cohorts and the trace analyzer (`docs/oversight.md`, `docs/imtihan.md`, `CLAUDE.md`, `CHANGELOG.md`) |
| `8638bee` | test(oversight): charge a rerun's model call under a neutral model name (no model ids in code) |

Every commit ends with the two required trailer lines.

## What was surveyed and reused

- Katib (`backend/security/katib.py`): the chained record, `replay`, `resumable`,
  `params_sha256` via `security.approvals.params_digest`. Reused as is. The chain check
  moved into a shared `_read` used by `replay` and the new `failures`.
- Siyaq resume (`backend/agents/siyaq.py` `bind_resume`/`recorded`): the same (tool,
  params SHA-256) key, extended with a separate rerun binding that serves once and refuses
  what is missing.
- `stateless.evaluation()`: Sakk skips receipts, Katib `recording` yields None,
  `AdaptiveStateStore.put` is a no-op, `stateless.learns()` false (Azm/Niyyah hand-off,
  Khatimah, episodic all skip). Reused for no side effects.
- Tawbah `normalize_error` / `error_text` / `error_class` (`backend/core/tawbah.py`):
  imported, not copied.
- Lisan `ask` (Wazn choice, `bind_task` for Iqtisad, `_json_object`), `tadqiq._Teacher`
  as the stand-in agent, `amanah.guard` + `FENCE_RULE`, `satr.cover_text`, jsonschema
  `Draft202012Validator` (already a dependency).
- Routes: `_debug_access`, `_chat_messages` + `_rate_headers`, `_run_id`, `_RUN_ID`,
  `_agent_visible`, `_default_agent_for`, `chat_agent_for`, `_require_admin`,
  `_tadbir_coordinator`, `runner.get`, `wali.audit.log`, the `debug_compare` pattern
  (ApprovalContext + `bind_approvals` + `bind_timezone`, workspace bind/reset).
- Frontend: `RunReplay` in `pages/RunRecords.tsx`, its `call` helper, TanStack Query
  (`useMutation`), shadcn `Button`/`Badge`, `utils/replay.ts` and its vitest spec.

## Design (file:line at `8638bee`)

### Rerun

- `backend/agents/siyaq.py:242` `UNRECORDED`; `:247` `bind_rerun(steps)` builds a pool
  keyed by (tool, params_sha256) of the recorded results (skips `read_result`), yields
  the call log; `:266` `rerunning()`; `:270` `answer(tool, params, nested=)` pops one
  deep-copied recorded result or returns
  `{"error": "not recorded: a rerun never runs a tool", "unrecorded": True}`, and logs
  {tool, params_sha256, served, ok, nested}.
- `backend/agents/base.py:3365` the gate in `_execute_tool_safe`: after the plugin hooks
  and before `siyaq.recorded` / `_execute_tool_checked`, a rerun returns
  `siyaq.answer(...)` (or `_read_kept` for `read_result`, `:1607`) and nothing below runs.
- `backend/agents/base.py:3413` Katib marks a sub-agent's tool step `nested`;
  `:4467` `katib.finish(..., family)` keeps Fahm's intent (the same value as
  `usage.lisan.family`); `:4423` Standup is skipped when `stateless.evaluating()`.
- `backend/security/katib.py:277` `tool(..., nested=)`, `:326` `finish(..., family="")`,
  `:376` `_read`, `:424` `Refused(code, message)`, `:432` `rerunnable(owner, run)`
  (None when not theirs; Refused `record_changed`, `still_running`, `no_request`).
- `backend/agents/iada.py:31` `sequence` (top-level, non-`read_result` calls), `:47`
  `diverged`, `:63` `history` (chat before the run, minus its own request, last 50),
  `:91` `rerun(agent, record, context, seconds)`: `stateless.evaluation()` +
  `siyaq.bind_rerun` + `asyncio.timeout` + `run_clock`; statuses complete / failed /
  timed_out / raised; returns run, request, before {status, answer, tools}, after
  {status, answer, error?, tools with served, usage}, `diverged_at`, `served`,
  `unrecorded` (the counts include nested calls).
- `backend/agents/harness.py:322`, `:561` `sandbox_tools` and `edit_diagnostics` return
  None in a rerun.
- `backend/tadbir/engine.py:2960` `_watch` saves no watcher inside any evaluation.
- Route `backend/api/main.py:4318` `POST /api/runs/{run_id}/rerun` (Pydantic `RunRerun`
  in, `RunRerunResult` out): `_debug_access`, `_run_id`, `katib.rerunnable` (404 / 409
  with `detail.code`), `_chat_messages` (429), the record's agent if it exists and
  `_agent_visible`, else `_default_agent_for`; `chat_agent_for`; chat history when
  `history` and the chat is still theirs; the chat's project bound when still theirs
  (never unbound); ApprovalContext mode `auto`; `bind_timezone`; `chat_run_seconds()`.

**Why this access**: own runs only, 404 otherwise, as every `/api/runs*` route (an
administrator gets 404 for someone else's run too). Gated by `MIZAN_DEBUG_MODE` like
`POST /api/debug/compare` because a rerun spends real model calls on a request already
answered and shows the harness's working; and counted against `MIZAN_CHAT_PER_MINUTE`
(the debug compare route has no limiter of its own; the rerun takes the chat's).

### Failure cohorts (Asnaf, `backend/security/asnaf.py`)

- `:39` `_key` = (kind, tool, Tawbah `error_class`, first line of `normalize_error`
  cut to 200, family); `:51` `_group` (id = SHA-256[:16] of the key, count, runs,
  examples[:5], first/last seen, sorted by count then last seen); `:92` `_from_run`
  (tool_failed per failed call; run_failed for failed/raised; run_interrupted;
  flawed, the note never in a key); `:143` `of_person` (`katib.failures`, a changed
  record counted as `changed`, never grouped); `:189` `of_imtihan` (MIZAN's arm only,
  task_error / task_failed, examples `task#attempt`, family from `checks.intent`).
- `backend/security/katib.py:399` `failures(owner, since)`: SQL over runs failed /
  raised / running, flawed, or with a tool step `$.ok = 0`; live running ones dropped.
- Routes: `backend/api/main.py:4161` `GET /api/runs/cohorts?days=` (1-90, declared
  before `/api/runs/{run_id}`), `:8711` `GET /api/imtihan/runs/{run_id}/cohorts`
  (admins, 32-hex id, 404 when missing). Response models `RunCohort`, `RunCohorts`.

### Trace analyzer (Tashkhis, `backend/tadbir/tashkhis.py`)

- `TOP = 3`, `AT_ONCE = 2` (semaphore), `SCHEMA` checked with `Draft202012Validator`;
  `:64` `evidence` (JSON of key + examples' steps, `cover_text`, `amanah.guard`),
  `:80` `proposals` (None = unreadable; cited runs not in the cohort dropped),
  `:96` `_one` (`tadqiq._Teacher`, `Lisan.analyze`; unavailable / unreadable /
  proposed), `:118` `analyse`.
- `backend/tadbir/lisan.py:369` `Lisan.analyze` (task `analyze`, `FENCE_RULE` in the
  system prompt, 1500 tokens).
- Route `backend/api/main.py:4196` `POST /api/runs/cohorts/analyze` (admins; `{days}`
  or `{imtihan_run}`; chat message limit; `_tadbir_coordinator` as the model's agent;
  one `wali.audit.log("failure_cohorts_analysed", counts and statuses, no text)`).
  Admins analyse their own runs or an AGI-test run, never another person's runs.

### Frontend

- `frontend/src/pages/RunRecords.tsx:215` `Rerun` (TanStack `useMutation`; idle, pending
  "Rerunning…", error with the server's reason, result), `:179` `RerunColumn` (status,
  error, model calls and cost, each call with a "from the record" / "refused: not
  recorded" badge, the first difference outlined in `border-warning/60`, the answer;
  "No tool calls." / "No answer." empty states), grid `md:grid-cols-2` (stacks on
  phones); `:304` shown only for own runs when `GET /debug/status` says enabled
  (`:268`); `:66` `call` reads a dict `detail.message`.
- `frontend/src/utils/replay.ts:139` `RerunResult` types, `:154` `rerunSummary`
  (also read by an `aria-live` line).
- Theme tokens and shadcn only; colour ratchet stays at 1530 of 1530.

## Every tool path and how it is stopped

| Path | Stopped by |
|---|---|
| Model loop (`_agentic_loop` tool_use) | gate in `_execute_tool_safe` (base.py:3365) |
| Tadbir recipes (`Tadbir._tool`) | same gate (they call `_execute_tool_safe`); test: recipe served, unrecorded program never runs |
| `subtask` / `delegate_task` (and deep-research angles, which run as `subtask`) | the top-level `subtask` call is served from the record; a sub-agent started inside a rerun is gated too, its calls marked `nested` |
| Connectors `mcp__<server>__<tool>` | same gate; test patches `connectors.tools.call` to raise |
| `read_result` | `_read_kept` reads only this rerun's own `ResultStore`, never the record |
| Harness sandbox probes (`sandbox_tools`, `edit_diagnostics`) | return None in a rerun |
| Tadbir `_watch` (direct muraqabah store write) | refused inside any evaluation |
| Learning writes, Sakk receipts, Katib record, Standup | `stateless.evaluation()` + the Standup guard (tested) |
| Plugin hooks | still run before the gate (the recorded params are the post-hook ones); documented |
| Direct project reads (LocalContext, conventions) | reads only, of the project as it is now; documented |

## Tests, failing first

New: `tests/test_rerun.py` (19), `tests/test_asnaf.py` (7), `tests/test_tashkhis.py` (8),
plus 2 cases in `frontend/src/utils/replay.spec.ts`. Real Katib/Sakk stores in
`tmp_path`; the real tool runner (`_execute_tool_checked`) is patched to record any call
that reaches it, and a connector's call to raise.

- Before any change: `.../scratchpad/m2b-fail/before-change.txt` (33 failed, exit 1).
- The final test files against the base tree (`git archive 92b1e0d`):
  `.../scratchpad/m2b-fail/base-tree.txt` — 33 failed, exit 1 (missing modules,
  `bind_rerun`, `rerunnable`, `finish(family=)`, 404 for the new routes; the charge
  test was added later and is a guard: Iqtisad already charges inside evaluations).
- Frontend spec against base `replay.ts`: `.../scratchpad/m2b-fail/vitest-base.txt`
  — 2 failed, exit 1.
- Now: all pass (below).

## Gate outputs

- `ruff check backend/ tests/`: All checks passed (`.../scratchpad/gate-ruff.txt`).
- `ruff format --check` on the 13 touched Python files: already formatted.
- mypy on the 10 touched backend files vs the same files at base: 77 errors both, the
  normalised lists identical (`diff` empty; `.../scratchpad/mypy-base.norm`,
  `mypy-new.norm`). Three new findings were fixed (annotations in iada, asnaf, katib).
- pytest (rerun, asnaf, tashkhis, dynamic_tool_catalog, api_reference, katib, siyaq,
  standup, standup_reporter, muqabala, imtihan_isolation, muraqabah, tadbir, harness*,
  sakk, stateless, iqtisad): 525 passed, exit 0 (`gate-pytest.txt`); with
  `MIZAN_DATA_DIR=/proc/mizan-nope`: 524 passed, 1 failed, the known
  `test_sakk.py::test_a_new_checkpoint_is_signed_when_a_chain_moves`, which fails the
  same way on the base tree (`gate-pytest-nodata.txt`). After the last commit:
  rerun + asnaf + tashkhis + api_reference + dynamic_tool_catalog 86 passed.
- Frontend: `npm run typecheck` exit 0; `npm run lint` exit 0, "Raw palette colour
  classes: 1530 (allowed 1530)"; `npx vitest run` 24 files, 155 tests passed
  (`fe-typecheck.txt`, `fe-lint.txt`, `fe-vitest.txt`).

All paths above are under
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/`.

## Open items

1. Pre-existing bug, not fixed here: the `subtask` tool called from inside a run raises
   "Cyclic agent delegation is not permitted" (`_tool_subtask` calls `base.execute`
   while `id(base)` is already in `_execution_stack`). `research.gather` is likely hit
   by it too. Probe: `.../scratchpad/probe_subtask.py`. The rerun tests serve `subtask`
   from the record and start a sub-agent another way.
2. Standup now hides every evaluation (`stateless.evaluating()`), so AGI-test and debug
   comparison runs no longer appear live. This matches `docs/oversight.md` ("evaluation
   runs are not shown"), but it is a behaviour change for those two.
3. Plugin hooks run in a rerun before the gate (the record's params are post-hook). A
   hook with side effects would act; documented, not blocked.
4. Telemetry (`trace.tool_started` / OTel `execute_tool`) is not emitted for served
   calls, since the gate returns before them. Usage counts cover model calls only.
5. A rerun reads the chat's project files as they are now where the harness reads them
   directly (not through a tool); documented.
6. No browser screenshot or Playwright e2e was run for the new panel (local e2e is for
   CI by the repo's rules); typecheck, lint and unit specs only.
7. Not run: the full `pytest tests/` suite and `node src/cli.js docs check`-style
   ForgeKit checks; `forge docs sync` / `forge handoff` were not run.
