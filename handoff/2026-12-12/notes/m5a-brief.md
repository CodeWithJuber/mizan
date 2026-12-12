# M5a brief: local runtimes and the Cookbook (MIZAN)

Worktree: create `/home/user/wt/mizan-local-models` on branch `ccr-7b6d230e-z77qst-local-models` from the latest `origin/main` (after M2c and M3 have merged, if they have). Link `frontend/node_modules` to `/home/user/mizan/frontend/node_modules` and add `/frontend/node_modules` to `.git/info/exclude`. Read `CLAUDE.md` and `AGENTS.md` first. Do not push.

## Use ForgeKit's loop for the whole change (CLI v2.6.0)
1. Run `forge substrate "<task>" --json` before editing, and read `impact.impactedFiles`.
2. Record each non-obvious choice with `forge decide "<decision> — <reason>"`. Examples: the catalogue filter, the run-mode thresholds, llmfit's precedence over MIZAN's own estimate.
3. Run `forge precommit` before each commit.
4. `forge verify` must PASS before you report done. Run it with `MIZAN_DATA_DIR` set to a fresh temp dir, and paste its verdict line.
5. Run `forge docs sync` and update every doc it lists as stale.
6. Finish with `forge handoff "M5a done" --next "review + PR"`.

Never run `forge sync` or `forge doctor --fix`, and never edit inside the forge block of AGENTS.md.

## Facts already checked (7 Dec 2026)
- **llmfit** (AlexsJones/llmfit): MIT, v1.1.22 on PyPI and crates.io (2 Dec 2026). A read-only clone at commit `95bfc5abfa21944cce647339c0ad2d3494980473` is at `/home/user/alexsjones/llmfit`.
  - **JSON contract:** `docs/json-output.md`. `llmfit [--memory=NG] [--ram=NG] recommend --json --limit N [--use-case general|coding|reasoning|chat|multimodal|embedding] [--output-llamacpp]` prints `{system, models[]}`.
    - Exit codes: 0 means success; 1 means the command failed; 2 means a usage error.
    - Unknown keys must be ignored.
    - `--codes` gives machine codes instead of display strings.
  - **Model fields used:**
    - `name`, `params_b`, `best_quant`, `fit_level`, `run_mode`, `memory_required_gb`, `memory_available_gb`;
    - `ollama_name`, `gguf_sources[{repo,provider}]`, `llamacpp_command` (optional);
    - `estimated_tps`, `estimate_confidence`, `license`, `capability_ids`, `runnable`, `context_length`, `usable_context`.
  - **Memory formula** (`llmfit-core/src/models.rs:1539-1600`):
    - weights = params_b × `quant_bpp(quant)` (table at `models.rs:26-65`: Q4_K_M 0.58, Q5_K_M 0.68, Q6_K 0.80, Q8_0 1.05, F16 2.0, and others);
    - KV = 2 × layers × kv_heads × head_dim × ctx × 2 bytes, when the architecture is known; otherwise a coarse params × ctx fallback;
    - plus 0.5 GB of overhead.
  - **Catalogue:** `llmfit-core/data/hf_models.json`, 22,062 entries, 20 MB.
    - Of these, 14,046 text-generation and image-text-to-text entries have complete architecture fields (`num_hidden_layers`, `num_key_value_heads`, `head_dim`, `parameters_raw`, `context_length`).
    - 549 of those have at least 100k downloads, about 455 KB as JSON.
- **Odysseus** (odysseus-dev/odysseus, AGPL-3.0, read-only clone at `/home/user/odysseus-dev/odysseus`, `specs/cookbook-hwfit.md`, `services/hwfit/*`): a Python adaptation of llmfit. It also starts and kills model servers via tmux and a shell. **MIZAN does not**: MIZAN only detects, recommends and shows commands. The one exception is an admin's "Pull to Ollama", which calls the already-configured Ollama server's own `/api/pull`.
- **Local servers (OpenAI-compatible, keyless by default):**
  - **LM Studio:** `http://localhost:1234/v1`, `GET /v1/models`; the key is optional unless the user turns authentication on.
  - **llama.cpp's `llama-server`:** default port 8080, `/v1/models`, optional `--api-key`.
  - **vLLM:** default port 8000, `/v1/models`, optional `--api-key`.
  - Confirm the llama.cpp and vLLM defaults with Context7 (llama.cpp server README; vLLM OpenAI-compatible server docs) before writing them into docs.
- **psutil 7.2.2** (BSD-3) is not yet a MIZAN dependency. Add it to the main dependencies in `pyproject.toml`, and add its licence row wherever the repo lists dependency licences (grep for an existing row such as `adhanpy`).

## Build (tests first, for each part)
1. **Runtimes:** `llamacpp`, `vllm` and `lmstudio` in `providers.COMPATIBLE_ENDPOINTS` (`backend/providers.py` ~1445).
   - Base URLs come from the runtime settings `LLAMACPP_URL`, `VLLM_URL` and `LMSTUDIO_URL` (empty means off), plus optional sealed keys `LLAMACPP_API_KEY`, `VLLM_API_KEY` and `LMSTUDIO_API_KEY`. Follow the pattern of the existing `xai`, `meta` and `gemini` entries and their `Setting(...)` rows.
   - A new `keyless: True` flag on these entries lets `fetch_compatible_models` (~1518) and `compatible_key` (~1481) work with no key: send no Authorization header, or the key when one is set.
   - Base URLs go through `net_guard`'s rules for admin-configured endpoints. Loopback and private addresses are allowed here, because they are admin-set local servers, as for `OLLAMA_URL`; check how `OLLAMA_URL` is validated and match it.
   - Prices: free, the same as Ollama (check how Iqtisad and `api.prices` treat Ollama).
   - These providers appear in `GET /api/settings`, the providers page, the AgentModal model picker and `LLM_PROVIDER=auto` detection, only when their URL is set.
   - Tests mock `/v1/models` with `httpx.MockTransport`, or with the pattern the xai and meta tests use.
2. **Cookbook backend** in a new `backend/cookbook/` package, with `hardware.py`, `fit.py`, `catalog.py` and `llmfit_cli.py`.
   - **Hardware** (`hardware.py`):
     - psutil gives total and available RAM, logical cores and the CPU brand (`platform.processor()`, or `/proc/cpuinfo` "model name").
     - NVIDIA: `nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader,nounits`.
     - AMD: `rocm-smi --showproductname --showmeminfo vram --json`.
     - macOS: `sysctl -n hw.memsize`; Apple Silicon is unified memory.
     - Each probe runs with `asyncio.create_subprocess_exec` (no shell), a 2 s timeout and bounded output (64 KB), and is skipped when the binary is missing (`shutil.which`).
     - Overrides `MIZAN_COOKBOOK_RAM_GB` and `MIZAN_COOKBOOK_VRAM_GB` (runtime settings) are for Docker, where the host GPU is not visible.
     - The result is cached for 5 minutes; `?fresh=1` bypasses the cache.
     - Each field records where it came from (`probe` or `override`). A probe that failed is reported as unavailable with its reason, never as zero.
   - **Fit** (`fit.py`), MIZAN's own pure function, ported from llmfit's formula with attribution in a comment and in NOTICE (MIT):
     - inputs: params, layers, kv_heads, head_dim, ctx and quant;
     - returns weights_gb, kv_gb, overhead 0.5 and total, plus run mode: `gpu` when ≤ VRAM × 0.9, `cpu_offload` when ≤ VRAM + available RAM, `cpu` when there is no GPU and ≤ available RAM, else `too_tight`, with the context halved down to 1024, as llmfit does;
     - tries quants in order `Q8_0`, `Q6_K`, `Q5_K_M`, `Q4_K_M`, `Q3_K_M`, and picks the best one that fits on the GPU, else the best one that fits at all;
     - table-driven tests use values computed by hand from the formula, including MoE: use `active_parameters` for the KV fallback only if llmfit does; read its code.
   - **Catalogue** (`catalog.py` + `backend/cookbook/data/catalog.json.gz`):
     - Built by a new `scripts/build_cookbook_catalog.py --check`, following MIZAN's other build scripts (for example `scripts/build_qamus.py --check`). It reads llmfit's `hf_models.json` from a clone at the pinned commit, with its SHA-256 recorded in the output's header.
     - Keeps entries with `pipeline_tag` in {text-generation, image-text-to-text}, complete architecture fields, at least 100k `hf_downloads`, and a non-null `license`.
     - Keeps the fields `name`, `provider`, `parameters_raw`, `num_hidden_layers`, `num_key_value_heads`, `head_dim`, `context_length`, `license`, `gguf_sources[0]`, `is_moe`, `active_parameters`, `capabilities` and `release_date`.
     - `--check` rebuilds and compares byte for byte.
     - Add the llmfit MIT notice to `NOTICE` (or wherever third-party data licences are listed; grep `LICENSES.md`) and REUSE (`REUSE.toml` or `.reuse/dep5`, whichever exists).
     - No model text, only facts.
   - **llmfit CLI** (`llmfit_cli.py`), used only when `shutil.which("llmfit")` finds it or `MIZAN_LLMFIT` names a path:
     - runs `recommend --json --codes --limit 50`, adding `--memory`/`--ram` when the overrides are set; with `create_subprocess_exec`, a 20 s timeout and 4 MB of output;
     - parses with a pydantic model that ignores extra keys; exit code ≠ 0 or bad JSON means the CLI is unavailable, with the reason;
     - records `llmfit --version` with the result. Without llmfit, MIZAN's own fit over the catalogue gives the same response shape.
   - **Routes** (admins only, `enforce_api_access` like other admin routes):
     - `GET /api/cookbook`: `{hardware, engine: "llmfit"|"mizan", engine_version, models: [...top 50 by fit then downloads...]}`.
       - Each model carries `name`, `params_b`, `quant`, `run_mode`, `memory_required_gb`, `memory_available_gb`, `context`, `license`, `ollama_tag` (from llmfit when available; otherwise none, never guessed), `gguf_repo` and `commands`.
       - `commands` are display strings only: `ollama pull <tag>` when a tag is known, and `llama-server -hf <gguf_repo>:<quant>` when a GGUF repo is known.
       - Query `use_case`, `fresh`, `limit` ≤ 200.
     - `POST /api/cookbook/pull {tag}`: only when `OLLAMA_URL` is configured. The tag is validated against Ollama's name grammar (`^[a-z0-9][a-z0-9._/-]{0,120}(:[A-Za-z0-9._-]{1,60})?$`). It streams Ollama `/api/pull` progress as SSE (reuse the repo's SSE helper), writes a Sakk receipt, and is admin-only.
3. **Frontend:**
   - Settings → Developer → Models → **Cookbook**: a hardware card with each value's source, an engine badge, a table of models with run mode, memory bar, licence and copyable commands, a "Pull to Ollama" button with progress, and a use-case filter.
   - The three runtimes on the providers page: URL and optional key fields, plus a live model list.
   - Reuse `components/ui/*` (Table, Select, Badge, Progress) by grepping existing uses; theme tokens only (the colour ratchet may only go down); lazy-load the route; keep the entry within `.size-limit.json`.
   - Add Vitest specs for the new utils.
4. **Docs:**
   - a new `docs/cookbook.md`, covering what it detects, the formula with credit, what MIZAN never does (start servers, run shell commands), the overrides and the llmfit option;
   - `docs/providers.md` or the existing providers doc (grep), `docs/admin-settings.md`, `CHANGELOG.md` under `[Unreleased]`, and a Key Files line in `CLAUDE.md`;
   - regenerate the API reference with `PYTHONPATH=backend:. python3 scripts/api_reference.py`.

## Security requirements (an independent reviewer checks these)
- No shell anywhere: every probe uses `exec` with fixed argv and no user input in argv, except the validated Ollama tag, which goes to an HTTP body, not a command.
- Admin-only routes; non-admins get 403, and the test proves it.
- Probe output is bounded and time-limited, and a failing probe is never reported as zero memory.
- No secrets in the catalogue, the logs or the responses; local runtime keys are sealed like other provider keys.

## Gates (show the output in the report)
- `ruff check backend/ tests/ scripts/ && ruff format --check backend/ tests/ scripts/`
- `PYTHONPATH=backend:. mypy backend/`, from the repo root
- `python3 scripts/build_cookbook_catalog.py --check`
- Targeted pytest for the new tests plus `tests/test_providers*.py`, `tests/test_runtime_agent_settings.py`, `tests/test_personal_agents.py`, `tests/test_api_reference.py` and `tests/test_dynamic_tool_catalog.py`, both normally and with `MIZAN_DATA_DIR=/proc/mizan-nope`
- In `frontend/`: `npm run typecheck && npm run lint && npm test && npm run build && npm run size`

## Commits
- Use conventional commits, each ending with exactly these two lines:
  ```
  Co-Authored-By: (attribution trailer)
  Claude-Session: https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
  ```
- No model names or ids in code, docs or commits, except catalogue data, which names open-weight models as data.
- Never put a high-entropy fake value beside a key, secret or token word.
- Stage specific files.

## Report
Write `/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad/m5a-report.md` with the commits, each gate's command and result, and open questions. Reply with the path and a 10-line summary.
