## What and why

M2c of the harness work: the same model can now run under different harness settings, and MIZAN can measure which harness is better before anyone changes the default.

- **Harness profiles per model** (`backend/agents/harness_profiles.py`, `docs/harness.md`). An administrator saves profiles keyed by a model-id pattern. Each holds a prompt addendum, tool allow and deny lists, the harness toggles and the effort sandwich levels. Profiles are digest-versioned, and the digest is recorded on every run.
  - Edited under Settings → Developer → Harness profiles: list, add, edit, remove, each with its digest. Per-field server errors show under their field.
  - **Allow lists only narrow (D-0016).** With both the agent's and the profile's list, a tool must be in both; denials from either side add up.
  - **Denials are enforced where tools run (D-0017).** The check is in `_execute_tool_checked`, for every caller: the model loop, Tadbir recipes, Majlis, sub-agents and connector tools. Sub-agents inherit them through a ContextVar, so a child that runs under another model's profile cannot drop its parent's denials.
  - **The profiles file.** A PUT over an unreadable file is a typed 409 (`profiles_unreadable`) and writes nothing. Only `replace_unreadable: true` replaces it, after keeping a dated backup (D-0018). Saves are atomic: a same-folder temporary file, fsync, `os.replace`, under a lock.
- **Capability block** (`backend/imtihan/capability.py`): model-free checks that the harness gates hold, run as an evaluation (`stateless.evaluation()`). A Wara' check is skipped and named when `MIZAN_WARA=off`; the skip hides no other gate's failure (D-0019).
- **Harness A/B** (`backend/imtihan/ab.py`, `docs/imtihan.md#harness-ab-test`, admin-only `/api/imtihan/ab*`, `python -m imtihan --ab A B`). The same model runs under two harness profiles on the lite set or chosen blocks, with 1–5 attempts and the arms interleaved. Pairs are compared with `core.adaptive.paired_e_value` against 2/α = 40. The report gives both arms' pass rates with intervals, pass@k, cost and each arm's harness fingerprint. It never applies a profile.
  - The UI is on the AGI test page: an estimate before starting, start and cancel, progress, history and the report.

## How it was checked

- `ruff check backend/ tests/ && ruff format --check backend/ tests/`: clean.
- `PYTHONPATH=backend:. mypy backend/`: no issues in 339 source files.
- Targeted pytest, normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`: 377 passed in each mode. The suites were `test_imtihan_ab`, `test_harness_profiles`, `test_imtihan_capability`, `test_api_reference`, `test_dynamic_tool_catalog`, `test_tadbir` and `test_harness_phase4`.
- Frontend: `npm run typecheck && npm run lint && npm test && npm run build && npm run size`, exit 0.
  - Vitest: 193 tests.
  - Colour ratchet: unchanged (1530).
  - Entry bundle: 171.89 of 190 kB.
- Each review fix was test-first: the failing output was saved before each fix.
- An independent review blocked an earlier version with six findings. All six are fixed above, and a second independent review of the fixes says **ALLOW**.
- `forge precommit` passed before every commit. The generic secret-rule scan over the range found nothing.
- `forge verify --base origin/main` after merging `main` in: **PASS**. All three suites passed: `pytest -q`, the frontend's `npm test` and the VS Code extension's `npm test`. It covered 41 changed files and 3/3 packages, with `packages/bayan` excluded. Its "not in codebase" advisory lists only Python builtins and English words from comments.
- **A renamed test.** The review reversed one rule (the agent's own allow list no longer widens a profile's). So `test_tools_the_agent_allows_win_and_denials_add_up` was renamed `test_a_profile_only_narrows_the_tools_and_denials_add_up` (D-0020).
  - Four of its five assertions are kept. The fifth is inverted on purpose. One assertion was added, and a parametrised intersection test covers the three cases.
  - Measured against `main`, the test-integrity scan is clear: the old name never reached `main`. Measured inside the branch, it reported the rename as possibly lost coverage, and `forge verify` said SUSPECT for that reason alone. CodeWithJuber/forgekit#393 teaches the scan to pair a rename like this one.

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`harness.md`, `imtihan.md`, `personal-agents.md`, `architecture.md`).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (none added).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
