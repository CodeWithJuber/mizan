# Mizan M2/M3 gap survey — origin/main 25336bd (6 Dec 2026)

| # | Item | Status | Key evidence (file:line) |
|---|---|---|---|
| 1 | Per-owner run traces, bounded tool I/O, outcome label, retention, Mahw erase | partial | Katib `runs.sqlite3` per owner: `backend/security/katib.py:1-20,49,336,510` (MAX_STEPS 400, 30-day prune, forget_chat). Admin debug runs are summaries only (`backend/tadbir/muqabala.py:631-679`). Mahw wiring to Katib not checked. |
| 1b | `execute_tool` span on every loop tool call | partial | Only on the Tadbir path (`backend/tadbir/engine.py:689`). The agent loop's `_execute_tool_safe` (`backend/agents/base.py:3315`) records no span. |
| 2 | Replay of a failed run, no side effects, recorded results served | missing | `katib.replay` (`katib.py:353`) only lists steps. `athar.replay` (`tadbir/athar.py:513-535`) re-runs verified traces through the real tools. `bind_faults` (`tadbir/trace.py:114`) injects faults, not recorded results. `_execute_tool_checked` (`base.py:3396`) has no fixture hook. |
| 3 | Failure cohorts + trace analyzer | missing | Nearest: `katib.scorecard` (`katib.py:463`) and Islah signals (`tadbir/islah.py:76`). Nothing clusters failures. |
| 4a | Frozen lite set + hash | partial | `backend/imtihan/locked_eval.py:31-47` is hash-pinned; there is no lite subset. |
| 4b | Capability block of model-free checks | missing | `imtihan/runner.py:31-53` has no such block. |
| 4c | Repeats up to 5, pass@k | partial | Capped at 3 (`imtihan/runner.py:27`). `imtihan/report.py:120-135` reports pass@1 and pass^k only. |
| 4d | Harness fingerprint per run | missing | None in `backend/imtihan/`. |
| 4e | Harness A/B with `paired_e_value` | missing | Imtihan has no A/B. Tajdid uses `paired_e_value`. |
| 4f | Faults: slow, partial, corrupt | partial | Fail-N-times only (`tadbir/trace.py:114-128`). |
| 5 | Ibrah from use: "Add to regression suite" | missing | The Ibrah block exists (`imtihan/runner.py:42`, `tasks/ibrah_examples.jsonl`), but nothing writes `ibrah.jsonl` and there is no endpoint. `docs/imtihan.md:28` and the `katib.py` docstring claim it anyway. |
| 6a | Imtihan writes no Sakk receipts | missing (bug) | `base.py:3376-3380` writes `sakk.record_tool` unless `_evaluation_only`/`_language_only` is set; `imtihan/runner.py:217` binds stateless and approvals but neither flag; `sakk.py` never checks stateless. |
| 6b | Games memory honours stateless | missing (bug) | `imtihan/games/play.py:44,156`: a process-global `_MEMORY` keyed by owner, with no `stateless.active()` check. |
| 7 | Steering queue | present | `backend/api/main.py:2421-2441`; the steer text goes into the user turn after the tool results (`base.py` ~2005-2010); `frontend/src/features/chat/Composer.tsx:81-95,317`. |
| 8 | Sub-agents | partial | A named `subtask` rather than `spawn_agent`: `base.py:950,6612-6660`. Fresh history, explore/plan profile by default, depth 1, `SUBTASK_PARALLEL=3` (`base.py:466-467`, a constant). Returns status and report text only: no structured findings or files list. |
| 8b | Same cap on `delegate_task` | missing | `base.py:6680` (`federation.py:242`): no concurrency cap. |
| 9a | Headless `mizan run` | present | `backend/cli.py:278-300`. |
| 9b | Background coding jobs, parallel, fresh copy | missing | `docs/coding-workspaces.md:123-142` describes one-shot sandbox exec jobs only. |
| 10 | Harness profiles per model id | missing | `backend/agents/harness.py` nudges are global settings (`runtime_settings.py:114`). Overlaps: per-agent settings, `providers.AGENT_EFFORT`, Martaba, Tajdid. |

Overlaps under other names: Katib (run record), Athar (verified-trace replay), Islah, Tajdid, Martaba, harness nudges (docs/harness.md, #28), Tadqiq, Quwa, Sijill.

Doc drift: `docs/imtihan.md:28` and the katib docstring promise Ibrah-from-use, which is not built.
