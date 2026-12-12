## What and why

The second part of the evaluation work (M2b from the harness roadmap, Decoding AI's step 8 and LangChain's trace analyzer). You can send a failed run again through today's harness with no side effects, see what changed, and see which failures keep recurring.

**Rerun a recorded run** (`e06e5de`, `079b314`)
- `POST /api/runs/{id}/rerun` (`agents/iada.py`) sends one of your Katib runs' request again, through the agent that ran it (else your default agent).
- **No tool runs.** Every tool call is answered from the record by (tool, SHA-256 of its parameters), each recorded result once. A call the record does not hold is refused and never reaches the tool.
  - The gate sits in `_execute_tool_safe` (`siyaq.bind_rerun`, `siyaq.answer`), the one function every path goes through: Tadbir's recipes, the model's loop, `subtask`/`delegate_task` sub-agents (their calls marked `nested`) and connectors.
  - Harness sandbox probes return nothing in a rerun, and Tadbir saves no watcher in any evaluation.
- **The rerun is an evaluation** (`stateless.evaluation()`): no Sakk receipt, no learning write, no Katib record of its own, no Standup entry. Its model calls are real and charged through Iqtisad.
- **Who may rerun:** your own runs only (404 for anyone else's, an admin's request included). A changed, running or request-less record is refused with 409 and a code. It is open as debug mode is (`MIZAN_DEBUG_MODE`), counts against your chat message limit, and is bounded by the run clock.
- The answer shows the run and the rerun side by side: status, answer, each call marked served or refused, usage, and the first call where they part (`diverged_at`).
- In Settings → Oversight: **Rerun with the current harness** under a run (`pages/RunRecords.tsx`), shown only where debug mode is open.

**Failure cohorts and the trace analyzer** (`e06e5de`)
- **Asnaf** (`security/asnaf.py`, `GET /api/runs/cohorts?days=`) groups your failed, interrupted or flawed runs and failed tool calls.
  - The key is (kind, tool, error class and first line as Tawbah normalises them, Fahm family).
  - Each group gives its count, up to 5 example runs, and first/last seen. It is deterministic, with no model.
  - `GET /api/imtihan/runs/{id}/cohorts` does the same for an AGI-test run (admins).
- **Tashkhis** (`tadbir/tashkhis.py`, `POST /api/runs/cohorts/analyze`, admins, report only) reads the top 3 cohorts, 2 at once, with one Lisan call each (task `analyze`, charged through Iqtisad).
  - The steps it reads are Satr-covered and fenced by Amanah.
  - It returns proposals checked against a JSON schema, or `unreadable`. Nothing is applied or written; one audit event keeps the counts.

**Fixes from the independent review** (`d6fac17`)
- Ahl al-Dhikr asks Wikipedia and the web outside the tool gate, so a rerun now skips it (`ahl.not_asked: "rerun"`). A ruling question keeps its referral to a scholar.
- The rerun's chat history drops the last earlier message only when it is the run's request, compared as the record keeps it (Satr-covered, cut). An earlier unanswered message stays.
- The rerun route checks the chat message limit before it reads and verifies the record.
- `katib.failures` bounds its failed-step sub-select to the window. Asnaf reads the newest 500 failed runs and reports `truncated` when the window held more.
- Plugin hooks still run before the gate, because the recorded parameters are the post-hook ones. This is documented in `docs/oversight.md`.

**Not in this PR**
- The `subtask` tool raised "Cyclic agent delegation is not permitted" when a run started its own sub-agent. That bug was fixed separately in #51, now merged. The tests here serve `subtask` from the record.

## How it was checked

- **Failing tests first:** `tests/test_rerun.py`, `test_asnaf.py`, `test_tashkhis.py` and 2 cases in `frontend/src/utils/replay.spec.ts`.
  - Against the base tree, 33 Python and 2 frontend tests failed before the change.
  - Each review fix had its own failing test: no source asked in a rerun, a ruling's referral kept, an unanswered message kept (including one with a covered secret), the limit checked before the read, truncation reported.
- **Tool gate tests:** a tool that would raise if it ran, a connector whose call raises, a Tadbir recipe, a sub-agent, a timeout, route ownership. The real tool runner is patched to record any call that reaches it, and it stays empty.
- **Targeted pytest:**
  - before the review fixes: 525 passed;
  - after them: rerun, Asnaf, Tashkhis, Katib and the API reference give 54 passed, and 51 passed with `MIZAN_DATA_DIR=/proc/mizan-nope`;
  - the Ahl al-Dhikr, Talaqqi and Siyaq suites give 70 passed.
- **`forge verify`:** PASS on `d6fac17` and again on `659b779`. The full `pytest -q` suite, the frontend's `npm test` and the VS Code extension's tests all pass.
- `ruff check` and `ruff format --check` are clean. CI's typecheck (`PYTHONPATH=backend:. mypy backend/`) first found two errors in this PR: the rerun route re-declared `workspace_context`, and Asnaf returned untyped text as `str`. Both are fixed in `659b779`, and it now reports no issues in 336 files.
- **Frontend:** `npm run typecheck` and `npm run lint` pass (colour ratchet 1530 of 1530, unchanged). Vitest: 24 files, 155 tests pass.
- `docs/api-reference.md` and `docs/openapi.json` are regenerated.
- **Independent review** of the security parts, from the diff: allow, with five findings, all fixed or documented above.
- **Secret scan:**
  - the gitleaks generic-rule stand-in finds 0 hits over every commit in the range;
  - `forge precommit` passes on the review-fix commit;
  - the fake tokens the tests need are built at run time, so no commit holds one.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted pytest, ruff, mypy on touched files; `cd frontend && npm run typecheck && npm run lint && npm test`).
- [x] A change in behaviour updates its document under `docs/` (`docs/oversight.md`, `docs/imtihan.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
