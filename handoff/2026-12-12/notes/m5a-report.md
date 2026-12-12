# M5a report: local runtimes and the Cookbook

Worktree `/home/user/wt/mizan-local-models`, branch `ccr-7b6d230e-z77qst-local-models`,
from `e6d4405` (origin/main when the work started). Not pushed, no pull request.

## Commits (oldest first)

| Commit | Message |
|---|---|
| `bfc5ea8` | feat(providers): llama.cpp, vLLM and LM Studio as keyless local runtimes |
| `bca92eb` | feat(cookbook): which local models this server can run |
| `8026b85` | fix(providers): keep a local server's model list 30 seconds, not an hour |
| `d59d3b3` | fix(cookbook): say GPU, not CPU, when GPU memory is set and no card was found |
| `a4e8f03` | feat(cookbook): Cookbook page and local model servers in settings |
| `36b9ff7` | docs(cookbook): the Cookbook and the local model servers |
| `12101e3` | test(cookbook): neutral Ollama tags in the Cookbook tests |

43 files, +3951 / -39. Each commit ends with the two attribution lines from the brief,
and `forge precommit` ran before each one (pass, or pass with warnings).

## What was built

- **Local runtimes** (`backend/providers.py`, `backend/runtime_settings.py`):
  - `llamacpp`, `vllm` and `lmstudio` are entries in `COMPATIBLE_ENDPOINTS`. They are
    keyless, and each has an address setting (`LLAMACPP_URL`, `VLLM_URL`, `LMSTUDIO_URL`).
  - The optional keys (`*_API_KEY`) are sealed like every other provider key and never
    returned to the browser. With no key, no `Authorization` header is sent.
  - `local_base_url` validates the address: http or https only; no user name, password,
    query or fragment; `/v1` added when missing.
  - Model lists are read live from `GET /v1/models` and kept 30 s (`LOCAL_MODELS_SECONDS`).
  - Calls are priced as `local/<model>`, so they cost nothing.
  - `LLM_PROVIDER=auto` picks a local server only when no hosted key is set, in the order
    llama.cpp, vLLM, LM Studio.
- **Cookbook backend** (`backend/cookbook/`):
  - `hardware.py`: psutil, nvidia-smi, rocm-smi and sysctl. Each probe runs by its full
    path with a fixed argv, no shell, a minimal environment, at most 2 s and 64 KB. A failed
    probe says why and is never reported as zero.
  - `fit.py`: the estimate, ported from llmfit (MIT, credited).
  - `catalog.py` with `data/catalog.json.gz`: 530 models, pinned by SHA-256.
    `scripts/build_cookbook_catalog.py --check` rebuilds it.
  - `llmfit_cli.py`: optional llmfit run with a fixed argv, at most 20 s and 4 MB.
  - `recommend.py`: puts the answer together.
- **Routes** (both admin-only; non-admins get 403, and the tests prove it):
  - `GET /api/cookbook`.
  - `POST /api/cookbook/pull`. The validated Ollama tag goes into the HTTP body only. It
    streams SSE progress and writes a Sakk `system` receipt.
  - `docs/api-reference.md` and `docs/openapi.json` are regenerated (388 routes).
- **Frontend:**
  - `pages/CookbookPage.tsx` at Settings → Developer → Models → Cookbook.
  - `features/cookbook/LocalRuntimes.tsx`: the "Local model servers" section on the
    Providers page.
  - `logic.ts` and `runtimes.ts`, with Vitest specs.
  - `e2e/cookbook.spec.ts`: two tests on desktop and phone, axe with contrast.
- **Docs:** `docs/cookbook.md` (new). Also updated `docs/personal-agents.md`,
  `docs/admin-settings.md`, `CHANGELOG.md`, `CLAUDE.md`, `DESIGN.md` and `README.md`.

## Gates (command → result)

| Gate | Command | Result |
|---|---|---|
| Lint | `ruff check backend/ tests/ scripts/` | passed |
| Format | `ruff format --check backend/ tests/` | 582 files already formatted. Separately, 2 scripts outside this diff fail on main too (below). |
| Types | `PYTHONPATH=backend:. mypy backend/` | Success: no issues found in 342 source files |
| Catalogue | `python3 scripts/build_cookbook_catalog.py --check` | same, sha256 `5afae91c8f170cf7…` |
| Targeted tests | `pytest tests/test_cookbook*.py tests/test_local_runtimes.py tests/test_api_reference.py tests/test_runtime_settings*.py tests/test_providers*.py …` | 184 passed, 8 skipped. Same result with `MIZAN_DATA_DIR=/proc/mizan-nope` (a data dir that cannot be created, as in CI). |
| After the last test edit | `pytest tests/test_cookbook.py` | 30 passed; ruff check and format clean |
| Frontend types | `npm run typecheck` | passed |
| Frontend lint | `npm run lint` | passed. Colour ratchet at 1527/1527, lowered from 1530. |
| Frontend unit | `npm test` | 174 passed |
| Build and size | `npm run build && npm run size` | every budget met. The Code page is at 34.76 of 35 kB and was not changed. |
| e2e | `npx playwright test cookbook` | 4/4 passed (2 tests × desktop and phone) |
| e2e | `npx playwright test cookbook smoke` | 23/23 passed |
| Pre-commit | `forge precommit` before each commit | pass (warn on some) |
| Docs drift | `forge docs sync` | Lists files that only mention CLAUDE.md, DESIGN.md or README.md by name. These are false positives, and nothing in them describes what changed. |
| Docs impact | `forge docs impact --since e6d4405` | clean: no documented entity changed |
| Full verify (as briefed) | `MIZAN_DATA_DIR=$(mktemp -d) FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify --base origin/main` | Suites: `pytest -q=PASS, npm test (frontend)=PASS, npm test (vscode-extension)=PASS`. Verdict: **`NOT VERIFIED — SUSPECT`**, exit 1. Every test-integrity flag is in a file main added after the merge-base (see below). |
| Full verify (merge-base) | `MIZAN_DATA_DIR=$(mktemp -d) FORGE_VERIFY_TIMEOUT_MS=3600000 forge verify --base e6d4405` | `changed files: 43`, `tests: ✓ pass (pytest -q, npm test (frontend), npm test (vscode-extension))`, `symbols checked: 261`. Verdict: **`PASS`**, exit 0. Provenance run `7fc3d82f-d512-4ca9-b509-7b44b615589c`. |

**Verify's "not in codebase" list.** Both runs print one. It holds English words and
built-ins from prose and docstrings (`them`, `with`, `in`, `isinstance`, `max`,
`ValueError`), FastAPI names (`Query`, `Depends`, `HTTPException`), `llmfit` (an external
program), and `Copyright` (licence text). None of them is a symbol the code calls that is
missing, and the merge-base run passes with the list printed.

**Why the briefed run says SUSPECT.** origin/main moved from `e6d4405` to `8800c5a` while
this work was done, so `--base origin/main` diffs this branch against a newer main.

- It counts 111 changed files; the branch changes 43 (`git diff --stat e6d4405..HEAD`).
- Every file it flags, `tests/test_project_settings.py:129` and the `CapabilityChecks`,
  `ComparePanel`, `HarnessAB` and `HarnessProfiles` specs, was added or changed on main
  after the merge-base (`git diff --stat e6d4405 origin/main -- <those files>`: 5 files,
  +584/−3).
- The branch touches none of them. Its only change under `frontend/src/components/` is
  `PasswordInput.tsx`.

The branch does not have those tests yet, so verify reads them as removed. The run
against the merge-base checks only this branch's own changes. Merging main in first
(open question 2) clears the briefed run as well.

Full logs:
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/forge-verify.log`,
`/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/forge-verify-mergebase.log`.

## Open questions and notes for review

1. **llama.cpp port.** The brief says 8080. While building, I found llama-server's default
   to be 9931, so the setting's hint (`backend/runtime_settings.py:360`) and
   `docs/cookbook.md` give 9931 and point to the `--host`/`--port` that were passed.
   Confirm this against the llama.cpp version the server runs, or change it to 8080.
2. **main has moved.** origin/main is now `8800c5a` (PR #56, leaderboard, and others);
   the merge-base is `e6d4405`. Expect conflicts in `CHANGELOG.md`, `CLAUDE.md`,
   `docs/api-reference.md` and `docs/openapi.json`. Following the memory note
   api-reference-merge, the branch merged second regenerates the reference. The colour
   ratchet also needs resetting to the merged count (memory note
   color-ratchet-after-merge).
3. **Changelog location.** The entry is under `[Unreleased]` in `CHANGELOG.md`, which
   follows MIZAN's convention. (The `changelog.d/` rule belongs to forgekit, not MIZAN.)
4. **gemini missing from `AGENT_PROVIDER_PATTERN`.** This gap predates the branch and was
   not changed. The new local runtime ids were added.
5. **Ollama models are "unpriced".** Ollama models that are missing from the price table
   stay "unpriced" under spending limits. Unlike the new `local/` prefix, this predates the
   branch and was not changed.
6. **Catalogue formats.** The catalogue keeps AWQ, GPTQ, MLX and NVFP4 entries, as llmfit
   does. They are judged only as they come, with no GGUF ladder. MLX rows are mostly useful
   on Apple machines, so filtering them by platform is a possible follow-up.
7. **Tag pattern.** The brief's Ollama tag regex is lowercase, so it refuses `hf.co/<Org>/…`
   repository tags with uppercase letters. This was kept strict; widening it is a choice to
   make.
8. **llmfit row limit.** llmfit returns at most 50 rows before MIZAN applies the use
   filter, so a filtered list can be short. This is documented. llmfit's `recommend` has
   its own use-case option (`llmfit-tui/src/main.rs:815`, `:2673`), and passing it would
   fix this. But it would put a value derived from the request into argv (an enum mapped
   to a fixed string), so it was left out, keeping the brief's "no user input in argv".
9. **Overrides in llmfit's argv.** The RAM and VRAM overrides reach llmfit's argv as
   numbers MIZAN formats itself (`size_argument`: a float, clamped at 0, written as
   `<n.nn>G`). This is the only variable part of any argv, and it comes from admin
   settings, not from request input.
10. **llmfit's name rule.** `scripts/build_cookbook_catalog.py:66` keeps llmfit's rule
    `"deepseek-r1" in name` (a faithful port of `UseCase::from_model`). It is catalogue
    data logic, not a model reference in MIZAN's own code.
11. **Shared `PasswordInput` changed.** Its Show toggle now uses token colours and a 44 px
    target to pass contrast. The component has 7 users, and the change is visual only.
12. **Table and Progress.** Neither is in `components/ui`. The page reuses the plain table
    and bar patterns already in the app rather than adding shadcn parts.
13. **Pre-existing problems on main, not touched:**
    - `ruff format --check` fails on `scripts/build_lughah_corpus.py` and
      `scripts/verify_minimind_release.py` (CI formats only backend/ and tests/).
    - ProvidersPage has lint warnings at lines 96 and 270.
    - The Code page bundle is at 34.76 of 35 kB.
14. **Tooling:**
    - The `reuse` CLI is not installed, so the REUSE licence check was not run.
    - Playwright CLI 1.63.0 ran against the pinned `@playwright/test` 1.65.1, and the e2e
      runs passed.
15. **Context7 and sources.** Library facts were taken from Context7 where it answered, and
    otherwise from the official docs and the read-only clones of llmfit (pinned commit
    `95bfc5ab…`) and Odysseus. Neither clone was modified.

## Handoff

`forge handoff "M5a done" --next "review + PR"` was run after verify (state written: 27
lines). Afterwards:

- `.forge/state.md` is untracked and excluded by `.git/info/exclude:12`.
- `.forge/provenance.json` is ignored by `.forge/.gitignore`.
- `git status --short` is empty, and HEAD is still `12101e3`.

Nothing was pushed.
