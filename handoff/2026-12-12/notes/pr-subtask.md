## What and why

On main, the `subtask` tool always failed when a run used it. The error was "Cyclic agent delegation is not permitted", so every sub-agent a run started failed, and so did every Deep research angle (they run as `subtask`).

**Cause.**
- `execute()` pushes the run's base agent onto `_execution_stack` and refuses any agent already on it.
- `_tool_subtask` starts the child by calling `base.execute(SUBTASK_PREFIX + prompt)` on that same base agent, so the check read the run's own sub-agent as a cycle.
- The earlier tests replaced `execute()`, so none of them ever reached the check.

**Fix** (`backend/agents/base.py`).
- `_tool_subtask` marks the one child it is about to start in a `ContextVar` (`_SUBTASK_ENTRY`: the base agent's id and the child's exact task).
- `execute()` lets exactly that entry through, once, and only when the run directly above is the same agent. The mark is cleared as soon as it is read, and reset in `finally`.
- A real cycle is still refused: a sub-agent or a run calling an agent already on the stack, with any other task.
- The child keeps its own limits as before: the subtask depth and step budget.

This was found while building the rerun PR, whose tests serve `subtask` from the record instead.

## How it was checked

- **Failing tests first** (`tests/test_harness_phase4.py`):
  - `test_a_run_starts_a_subtask_of_its_own`: on main the sub-agent is refused with the cyclic-delegation error;
  - `test_a_real_delegation_cycle_is_still_refused`: on main the child never starts, so the cycle it tries is never reached.

  Both fail on main (run against `git archive origin/main`) and pass now. Both go through the real `agent.execute`; only `_execute_impl` is patched.
- **Targeted pytest:** `test_harness_phase4.py` and the research suites give 135 passed.
- `ruff check` and `ruff format --check` are clean. mypy reports the same findings on `agents/base.py` before and after.
- **`forge verify`:** PASS. The full `pytest -q` suite, the frontend's `npm test` (24 files, 153 tests) and the VS Code extension's tests all pass.
- **Secret scan:** the gitleaks generic-rule stand-in over the commit finds 0 hits.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted pytest, ruff, mypy on the touched file).
- [x] A change in behaviour updates its document under `docs/` (a bug fix: the documented behaviour now holds; CHANGELOG has a Fixed entry).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
