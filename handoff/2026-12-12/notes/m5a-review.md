# m5a review: local runtimes + Cookbook (e6d4405..12101e3)

## VERDICT: BLOCK (one blocking finding; everything else holds)

## Findings (most severe first)

1. BLOCKING. The pull SSE stream is not bounded in memory. backend/api/main.py:7270-7274 (`async for line in response.aiter_lines()` then `len(line) <= 8192`).
   - httpx buffers a whole line before yielding it, so the 8 KB check runs after the line is already in memory. It does not limit anything.
   - Scenario: OLLAMA_URL points at a hostile or compromised server that streams bytes with no newline.
   - Reproduced with the identical loop against a local server sending 400 MB with no newline: one 400 MB "line", peak RSS 939 MB (probe2.py).
   - The spec requires: "a hostile Ollama sending endless or huge lines must not exhaust memory".
   - There is also no total deadline. `read=600` is per read, so endless small lines keep the request and the SSE open forever.
   - No test covers a huge line (tests/test_cookbook.py:458-500 only use well-formed mocks).
   - Fix: read with `aiter_bytes()` into a buffer capped at about 8 KB (abort on overflow) and add an overall deadline.

2. SHOULD-FIX. `parse_rocm` raises on hostile output. backend/cookbook/hardware.py:~134 (`json.loads` catches only ValueError).
   - 60,000 `[` characters (under the 64 KB cap) raise RecursionError, which is not caught.
   - It propagates through `_measure` and `detect` to `GET /api/cookbook`, which returns 500, so the whole Cookbook is down.
   - Needs a hostile `rocm-smi` on PATH, so low likelihood. Catch RecursionError as well.

3. SHOULD-FIX. The probe time limit is up to 2x the stated limit.
   - hardware.py `run_program` applies the 2 s timeout separately to the read and to `wait()`. A program that prints then lingers took 3.41 s (probe1.py "close-then-slow-exit").
   - llmfit has the same pattern (up to 40 s per call, plus a separate `--version` call with its own 20 s).
   - Use one deadline.

4. SHOULD-FIX. A timed-out probe's grandchildren are not killed.
   - `_stop` kills only the child. `sh -c 'sleep 30 & echo hi'` timed out correctly (child killed and reaped), but `sleep 30` stayed running (verified with pgrep).
   - Use `start_new_session=True` plus `killpg`.
   - Only reachable with a hostile binary on PATH.

5. NOTE. llmfit runs on every `GET /api/cookbook` (llmfit_cli.py `recommend`; only hardware is cached). A repeated or concurrent admin call spawns several llmfit processes with no concurrency cap. Admin only.

6. NOTE. `parse_rocm` can return a negative `free_vram_gb` (used > total gave -1.31 in the probe). It is display-only; it never enters the fit budget.

7. NOTE. `prices.lookup` prices any model string starting with `local/` at 0 (backend/api/prices.py:150).
   - It is keyed on the model-name prefix, not on the provider.
   - A user-supplied model "local/x" on a paid provider would be admitted at rate 0 (Iqtisad admission). In practice the upstream (OpenRouter, xAI, etc.) rejects an unknown id, and provider-reported cost settles authoritatively, and OpenRouter's `auto` fallbacks only apply to `:free` primaries.
   - No concrete bypass found, but pricing by provider would be safer.

8. NOTE. `fetch_compatible_models` is called by `check_provider_health` for each configured local runtime on every `GET /api/settings`.
   - A blackholed URL blocks up to 15 s per runtime, because failures are not cached.
   - The health check also `pop`s the 30 s model cache.

9. NOTE. psutil reads host RAM, not the container cgroup limit. The override settings cover this and docs mention Docker.

## The 10 points

1. No shell. HOLDS.
   - Every subprocess goes through `hardware.run_program` → `asyncio.create_subprocess_exec` with a list argv (nvidia-smi, rocm-smi, sysctl, llmfit). Paths come from `shutil.which`. stdin is DEVNULL and the env is an allowlist (PATH, HOME, LD_LIBRARY_PATH, TMPDIR; no keys).
   - No request input reaches argv. `use_case` is regex-constrained (main.py:7213) and only filters rows. The Ollama tag only goes into a JSON body (main.py:7264). The `--memory`/`--ram` values are `f"{float:.2f}G"` of numeric overrides.
   - `MIZAN_LLMFIT` is NOT in `runtime_settings.SETTINGS` (grep: env only; decision D-0019 in .forge/decisions.md). The program path must be absolute, a file and executable (llmfit_cli.py:76-82). A non-admin or admin session cannot set it.
   - Admins already have host tools in `_chat_tool_allowed` (agents/base.py:1268: admin or no user gets all tools), and the path is operator-set anyway. Acceptable.
2. Admin-only routes. HOLDS.
   - `/api/cookbook` is in `_ADMIN_PREFIXES` (main.py:645), which covers `/api/cookbook/pull`. Both handlers also call `_require_admin`.
   - tests/test_cookbook.py:434-438 prove 403 for a non-admin on both routes.
3. Probes bounded. HOLDS for the main cases, with caveats (findings 2-4).
   - 2 s and 64 KB are enforced (hardware.py:48-49). Probes run `sleep` and `yes` as hostile programs: timeout reason, child killed and reaped. 10 MB of output gives "wrote more than 64 KB".
   - llmfit has 20 s and 4 MB.
   - Failed probe: `describe()` gives `value None, available False, reason ...`, never 0.
   - Hostile parse input: NaN, inf, negative, `1e999`, missing columns, non-UTF-8 and a name containing commas all skip or give None. No zero GPU is invented.
   - Deep-nested rocm JSON raises (finding 2).
4. Ollama pull. PARTLY.
   - Tag regex: anchored, bounded quantifiers, no ReDoS; pydantic enforces it at the route (main.py:7233) and `fullmatch` in recommend.py.
   - Tag in the JSON body only. Runs only if `OLLAMA_URL` is set, else 409.
   - Transport: plain httpx, same as every other Ollama call. providers.py has no net_guard for Ollama, so this is consistent. Redirects are not followed.
   - SSE bound: DOES NOT HOLD (finding 1).
   - Sakk receipt (main.py:7249): written with kind system, holding only the action and the tag, no secret.
5. Keyless runtimes. HOLDS.
   - URLs are admin-only runtime settings (`url` kind plus `local_base_url`).
   - Validation is stricter than OLLAMA_URL, which is only the generic `https?://` regex. The local URLs additionally reject userinfo, query, fragment and a bad port (probe4: all hostile forms rejected). Loopback and private addresses are allowed as for Ollama (an admin can also point it at a metadata IP; same as Ollama).
   - Probe4 against a real local server: with no key, no Authorization header is sent. With a key, `Bearer` goes to that runtime's own URL only. After a 307 to another origin, the Authorization header was stripped.
   - Keys are sealed secrets (`kind=secret`). Logs print `type(exc).__name__` only. `/api/settings` returns only `key_set` booleans. The test at test_cookbook.py:502 checks the key does not appear.
   - A runtime with no URL is skipped in `get_settings` and `get_provider_status`, and in `auto`.
   - `auto` puts locals last, after anthropic, openrouter, openai, xai, meta and gemini, so it never prefers local over a configured paid key (providers.py ~1746).
   - Price: `local/<model>` is priced (0, 0), like Ollama (note in finding 7).
6. Catalogue. HOLDS.
   - The builder pins commit 95bfc5a… and the input SHA-256 e671aeab…, and rejects a mismatch.
   - `--check` rebuilds from the pinned URL (network) or `--source <file>` and compares decompressed bytes exactly. It printed `catalog.json.gz: same (sha256 5afae91c8f170cf7)`. It needs HTTPS to raw.githubusercontent.com, or a local copy of hf_models.json.
   - The catalogue holds only facts (17 keys, 530 models: name, sizes, shape, licence id, gguf repo, counts). No prose or secrets.
   - NOTICE, REUSE.toml and backend/cookbook/data/LICENSES.md all credit llmfit (MIT).
7. New dependencies. HOLDS.
   - Only `psutil>=7.2.2,<8` (BSD-3-Clause), in pyproject.toml and backend/requirements.txt. 7.2.2 installed.
   - Imported lazily inside `try/except Exception` in `_measure`, so it fails soft with a reason.
   - frontend/package.json is unchanged.
8. Fit maths. HOLDS.
   - Hand check: 8B Q4_K_M at 8192 with 32 layers, 8 KV heads, head_dim 128 is 4.64 + 1.00 + 0.5 = 6.14, matching `estimate`.
   - Boundaries: 6 GB VRAM → gpu at Q3_K_M (5.34 ≤ 5.4). 4 GB VRAM and 1 GB RAM → cpu_offload at Q3_K_M with context 4096. No GPU and 2 GB → too_tight. Unified memory → gpu.
   - The quant order is Q8_0→Q3_K_M and the context halves once to ≥1024.
   - Hostile or None inputs (0 params, context 1, None layers, kv_heads 0, negative or NaN RAM) never divide by zero or crash. A None kv_heads falls back to 8, and None layers falls back to the coarse formula. Python ints cannot overflow.
9. Frontend. HOLDS.
   - No `dangerouslySetInnerHTML` or `innerHTML` anywhere in CookbookPage.tsx or features/cookbook. React escapes all text.
   - Commands are strings; copy calls only `navigator.clipboard.writeText` (CookbookPage.tsx:76). The route is lazy-loaded. No new npm packages.
10. Other. See findings 2-9. No missing symbols (`_sse_frame`, `sakk.record`, `_require_admin` exist).

## Commands and outputs
- Worktree: `git worktree add --detach .../m5a-review-wt 12101e3`, removed at the end.
- `MIZAN_DATA_DIR=$(mktemp -d) PYTHONPATH=backend:. pytest -q -p no:cacheprovider tests/test_cookbook.py tests/test_cookbook_fit.py tests/test_local_runtimes.py tests/test_api_reference.py tests/test_runtime_agent_settings.py tests/test_personal_agents.py tests/test_dynamic_tool_catalog.py tests/test_providers*.py`: 184 passed, 8 skipped (23.5 s).
- Same with `MIZAN_DATA_DIR=/proc/mizan-nope`: 184 passed, 8 skipped (35.9 s).
- `python3 scripts/build_cookbook_catalog.py --check`: `catalog.json.gz: same (sha256 5afae91c8f170cf7)`.
- `ruff check backend/cookbook scripts/build_cookbook_catalog.py`: All checks passed.
- Throwaway probes in the scratchpad (outputs summarised above): probe1.py (parsers and run_program), probe2.py (huge-line memory), probe3.py (fit maths), probe4.py (auth header, redirect, URL validation).

## What flips BLOCK to ALLOW
Bound the Ollama pull stream (cap the buffered line size with `aiter_bytes`, add an overall deadline, add a test with a huge newline-less body). Findings 2-4 should be fixed in the same pass.
