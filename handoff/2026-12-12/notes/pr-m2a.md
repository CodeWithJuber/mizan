## What and why

The first part of the evaluation work (M2a from the harness roadmap). It makes AGI-test results trustworthy and turns failures seen in use into regression tasks.

**Evaluations act for no one** (`714bda4`)
- An AGI-test run or a debug comparison used to write Sakk receipts into the chain of the admin who started it.
- They now bind `stateless.evaluation()` (`memory/stateless.py`), and Sakk writes no receipt inside one.
- A `stateless: true` chat still keeps its receipts, because it acts for the person through real tools. A test covers both sides.
- The games' memory now honours the stateless binding. Before, won levels leaked between attempts and biased pass^k.
- Every tool call the model loop makes now gets an `execute_tool` span (`tadbir/trace.py` `tool_started`/`tool_finished`, wired in `_execute_tool_safe`). Each call is counted once, Satr-covered and bounded. Muqabala used to count only Tadbir's own calls.

**Benchmark basics** (`0e5db72`)
- Up to 5 attempts per task, with unbiased pass@k (`report.pass_at_k`) beside pass^k.
- A frozen **lite** set of 30 tasks (`imtihan/lite.py`, `lite.json`):
  - seeded and stratified by block;
  - each task pinned by the SHA-256 of its RFC 8785 JSON;
  - a lite run refuses to start, naming the changed task, until `python -m imtihan --freeze-lite`.
- A **harness fingerprint** on every run (`runner.fingerprint`): orchestration, effort, harness toggles, commit and task-file hashes, plus a digest. It is shown in the report and the history.
- New fault kinds `slow` (capped at 5 s), `partial` and `corrupt` (`trace.FAULT_KINDS`), and three agentic tasks that use them.

**Ibrah from use** (`9ae1c7b`, `e3684fc`, `92b1e0d`)
- An admin can turn a failed answer in their own chat into a regression task: **Add to regression suite** under the answer, which calls `POST /api/imtihan/ibrah` (`imtihan/ibrah.py`).
- Tasks are written to `$MIZAN_DATA_DIR/imtihan/ibrah.jsonl`, so they outlive a redeploy. The hand-written, gitignored `tasks/ibrah.jsonl` is still read, and a task found in both runs once.
- **What is checked before a task is kept:**
  - Satr covers any secret.
  - An instruction injected into the request stays data. It never becomes a word the answer must say.
  - Quran or hadith text is never an expected answer; a reference, scored against MIZAN's source, is.
  - Duplicates are refused with 409, and an unwritable data folder gives 503.
  - A request longer than a debug comparison's 20,000-character prompt is refused, never cut.
- Mahw erases a chat's tasks and counts them on the receipt, and its check reads the tasks for leftovers.

## How it was checked

- **Failing tests first:** each item had tests that failed before its change. These include `tests/test_imtihan_isolation.py`, `test_imtihan_bench.py` (21), `test_imtihan_ibrah.py` (now 22), `test_games.py`, `test_mahw.py`, `frontend/src/utils/imtihan.test.ts` and `features/chat/regression.spec.ts`.
- **Targeted pytest** over 31 files: 807 passed. With `MIZAN_DATA_DIR=/proc/mizan-nope` one test fails, `test_sakk::test_a_new_checkpoint_is_signed_when_a_chain_moves`, and it fails the same way on main.
- **After the last fix:** the Imtihan, Muqabala, Sakk, stateless and tool-catalog suites give 160 passed. Isolation, Mahw and the API reference pass in both data-dir modes.
- `ruff check backend/ tests/` is clean, and mypy reports no new errors on the touched files compared with main.
- **Frontend:** `npm run typecheck` and `npm run lint` pass (colour ratchet 1530 of 1530 allowed, unchanged). Vitest: 24 files, 153 tests pass.
- `docs/api-reference.md` and `docs/openapi.json` are regenerated (382 routes).
- **Independent review** of the security parts, from the diff:
  - **Request length:** fixed in `92b1e0d`.
  - **Admin adopting an ownerless legacy chat:** kept, because it goes through the same `authorize_session` helper every chat route uses.
  - **An unreadable Ibrah file read as empty:** kept, because it matches how Mahw treats its other stores (it fails soft and is logged).
  - **Verified since the review:** the dialog is offered only to admins (`ChatThread.tsx:171`), and the server checks admin too.
- **Secret scan:** the gitleaks generic-rule stand-in and the token patterns over every commit in the range found 0 hits.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted pytest, ruff, mypy on touched files; `cd frontend && npm run typecheck && npm run lint && npm test`).
- [x] A change in behaviour updates its document under `docs/` (`docs/imtihan.md`, `docs/sakk.md`, `docs/debug-mode.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
