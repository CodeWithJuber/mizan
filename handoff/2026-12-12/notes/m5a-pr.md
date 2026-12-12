## What and why

This PR is M5a of the work inspired by Odysseus (concepts rebuilt the MIZAN way; no code copied; llmfit's formula and model list are credited, MIT). It lets MIZAN use model servers you run yourself, and shows which open models this server can run (`docs/cookbook.md`).

- **Local model servers** (`backend/providers.py`, `backend/runtime_settings.py`).
  - llama.cpp, vLLM and LM Studio join the OpenAI-compatible providers as `llamacpp`, `vllm` and `lmstudio`.
  - Each is set by its address alone (`LLAMACPP_URL`, `VLLM_URL`, `LMSTUDIO_URL`; empty is off). Loopback and private addresses are allowed, as for `OLLAMA_URL`; credentials, a query or a fragment in the address are refused.
  - An optional key is sealed like every other provider key and never sent to the browser. Without one, no `Authorization` header is sent.
  - Models are read live from `GET /v1/models` and kept 30 s. A server that does not answer is given up on after 5 s.
  - `LLM_PROVIDER=auto` picks them only after every hosted key.
  - Their calls cost nothing (`local/<model>`). Only theirs: a `local/` id chosen for another provider is priced as an unknown model.
  - MIZAN never starts these servers.
  - Settings → Developer → Providers gains **Local model servers**.
- **The Cookbook** (`backend/cookbook/`, Settings → Developer → Cookbook; administrators only).
  - **Hardware.** psutil, `nvidia-smi`, `rocm-smi` and macOS `sysctl` read this server's memory, CPU and GPUs.
    - Each probe runs by its full path with fixed arguments: no shell, no keys in its environment.
    - It gets one 2 s deadline for writing and exiting, and 64 KB of output. It runs in its own session, so stopping it stops everything it started.
    - A value that cannot be read says why and is never planned with as zero.
    - `MIZAN_COOKBOOK_RAM_GB` / `_VRAM_GB` override what is measured, for Docker.
  - **Fit.** Which of 530 open models fit, best run mode first: GPU, GPU + RAM, then CPU only.
    - The estimate is ported from llmfit (MIT, at a pinned commit): weights, fp16 KV at 8,192 tokens and 0.5 GB, over the quants Q8_0 → Q3_K_M.
    - The catalogue is built from llmfit's model list, pinned by SHA-256 (`scripts/build_cookbook_catalog.py --check`).
    - When llmfit itself is installed (`MIZAN_LLMFIT`, an environment variable only, or the `PATH`), its answer is used instead: 20 s and 4 MB at most.
  - **Commands are display text only.** `ollama pull <tag>` appears only when llmfit names the tag, never guessed. `llama-server -hf <repo>:<quant>` appears when a GGUF repo is known.
  - **Routes.** `GET /api/cookbook`, and `POST /api/cookbook/pull`.
    - The pull route asks the configured Ollama to pull a validated tag. The tag goes in the HTTP body only.
    - Progress streams as SSE. MIZAN reads Ollama's answer as bytes: a line over 8 KB stops it, and every read must come within 4 hours.
    - Each pull writes a Sakk receipt.
- **New dependency:** `psutil>=7.2.2,<8` (BSD-3-Clause). No new npm packages.
- **llama.cpp's port.** The brief said 8080. The current llama.cpp server README gives `--port` default 9931, so the hint and docs say 9931, "or the port you started it with" (D-0044).

**Open questions, not built:**
1. **Ollama tags with uppercase letters.** The brief's Ollama tag pattern is lowercase, so `hf.co/<Org>/…` tags with uppercase letters are refused. Widening it is your choice.
2. **Short filtered lists.** llmfit gives at most 50 rows before the use-case filter, so a filtered list can be short. Passing llmfit's own use-case option would put a value derived from the request into its argv (an enum mapped to a fixed string), so it was left out.
3. **No cap on concurrent llmfit runs.** llmfit is not cached and runs once per request. Each run is bounded to 20 s and 4 MB, and the route is for administrators only (D-0046).
4. **MLX rows on any server.** The catalogue keeps AWQ/GPTQ/MLX/NVFP4 rows as llmfit does. Filtering MLX by platform is a possible follow-up.

## How it was checked

- **After merging `main`** (decisions renumbered D-0036…D-0044 after main's D-0035):
  - `ruff check` and `ruff format --check backend/ nlp/ tests/` are clean;
  - `PYTHONPATH=backend:. mypy backend/` finds no issues in 351 files;
  - the API reference is regenerated (398 routes);
  - the colour ratchet is 1526.
- **Targeted tests** (cookbook, fit, local runtimes, compare, providers, the API reference, runtime and personal-agent settings, the tool catalog, harness profiles): 280 passed and 8 skipped, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`.
- **Frontend:** `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` and `npm run size` all pass. The builder's Playwright runs (`cookbook` and `smoke`, desktop and phone, axe with contrast) passed: 23 of 23.
- `python3 scripts/build_cookbook_catalog.py --check`: same (sha256 `5afae91c8f170cf7…`).
- `forge verify --base origin/main` on the head: **PASS**. The full `pytest -q`, the frontend's and the VS Code extension's `npm test` all ran and passed, and 295 symbols were checked.
  - The first run said SUSPECT for one reason: a new probe test was skipped where `/proc` is missing, because it read `/proc` to tell a running child from a zombie.
  - `3eb58a2` reads that state with psutil (this PR's dependency, on every OS), and the skip is gone.
- `forge precommit` passed before the commits. The generic secret-rule scan over `origin/main..HEAD` finds nothing.
- **Independent review:** it first said **BLOCK** for one finding.
  - **Finding 1 (blocking): the Ollama pull stream was not bounded in memory.** httpx's line reader holds a whole line before the 8 KB check ran, so a 400 MB newline-less answer reached 939 MB. Nor was there an overall deadline.
  - **Findings 2-4 (should-fix):**
    - deeply nested `rocm-smi` JSON gave a 500;
    - a probe's 2 s limit applied separately to reading and to exiting;
    - a timed-out probe's children were left running.
  - **Notes:** a negative free VRAM reading; a `local/` model id priced free on any provider; a 15 s wait on an unreachable local server.
  - **The other points held:**
    - no shell anywhere;
    - admin-only routes;
    - keys sealed and sent only to their own server;
    - the catalogue pinned and credited;
    - the fit maths;
    - the frontend shows commands only as text.
- **The fixes** (`abd2a76`, tests first: each of the 8 new tests failed before):
  - the pull reads bytes and stops at a line over 8 KB, with a 4 h deadline around each read, never across a `yield`;
  - probes get one deadline, their own session, and their process group killed;
  - `RecursionError` is caught;
  - free VRAM is never negative;
  - only a local runtime's own calls are free;
  - a 5 s listing timeout for keyless servers (D-0045, D-0046).
- **Re-review: ALLOW.**
  - A 400 MB newline-less answer now stops at 39.7 MB RSS (was 939 MB). Endless small lines end with an error in time, with the response closed, on Python 3.11, 3.12 and 3.13.
  - The probes' single deadline and the group kill hold. All three JSON reads catch `RecursionError`. The pricing guard holds, and `_admit` is the only way to Iqtisad's admission.
  - On the parent commit, 9 of the new tests fail; none flakes under CPU load.
  - Its one should-fix: `aiter_bytes()` expands a gzip answer, so a 1 MB body grew to about 170 MB before the bound tripped. Fixed in `c90f24f` (test first): the pull asks for `Accept-Encoding: identity` and stops at any other `Content-Encoding`.
  - **Left as notes:**
    - A probe that exits normally while something it started keeps running is not group-killed. Only a timeout or overflow kills the group, because killing a group after its leader is reaped could hit a reused id. The real probes (`nvidia-smi`, `rocm-smi`, `sysctl`, llmfit) do not daemonize.
    - The concurrent-llmfit note (open question 3).

## Checklist

- [x] The tests, lint and typecheck pass locally (targeted suites, ruff, mypy, the frontend gates; the full suite through `forge verify`).
- [x] A change in behaviour updates its document under `docs/` (`docs/cookbook.md`, new; `docs/personal-agents.md`, `docs/admin-settings.md`; the API reference regenerated).
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (llmfit's formula and model list, MIT, in NOTICE, REUSE.toml and LICENSES.md; psutil, BSD-3-Clause).
- [ ] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which: written by Claude Code.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
