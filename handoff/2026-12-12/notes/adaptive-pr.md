## What and why

M6a's builder found a bug in `AdaptiveStateStore` (`backend/core/adaptive.py`), the store every learned estimate goes through.

- **The bug.** With no database file, or when its SQLite read failed, `get` handed out the store's own cached dict, and `put` kept the caller's dict as it was given. So code that changed what it had read changed the stored state itself, in memory. That includes:
  - an evaluation (Imtihan, Muqabala), where `put` is meant to be a no-op;
  - a person with `learning: off`.

  A later `put` of a value could also be changed afterwards by whoever passed it in.
- **The fix.** `get` returns a `copy.deepcopy`, and `put` stores one, on the in-memory and SQLite-fallback paths. A row read from the file was always a fresh object, so the file path is unchanged.
- **Docs.** `docs/consent.md` says that `get` and `put` copy, and CHANGELOG has a Fixed entry.

## How it was checked

- **Tests first.** Four new cases in `tests/test_adaptive_math.py` each failed before the fix and pass now:
  - a store without a file hands out copies;
  - a value put is not changed later by its caller;
  - an evaluation cannot change the state through what it read (`stateless.evaluation()`);
  - when SQLite fails, the fallback also hands out copies.
- **The full backend suite:** 4,739 passed, 125 skipped (`pytest -n 4 tests/`, with a temp `MIZAN_DATA_DIR`; `test_workspace_forgekit.py` was left out, as its xdist run is a known local flake).
- **Lint and types:** `ruff check`, `ruff format --check` and `PYTHONPATH=backend:. mypy backend/core/adaptive.py` are clean.
- **`forge precommit`:** passes. The secret scan's generic rule finds 0 hits over the range.
- **`forge verify --base origin/main`: PASS.** It ran the full pytest suite, the frontend tests and the VS Code extension tests.

**Noticed, not changed here:** running the suite rewrites the tracked `masalik_network.json` at the repository root (Masalik saves its network next to the memory database, `masalik.py:407`, and some test opens one at the root). I restored it and left it out of this PR.

## Checklist

- [x] The tests, lint and typecheck pass locally.
- [x] A change in behaviour updates its document under `docs/` (`docs/consent.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
