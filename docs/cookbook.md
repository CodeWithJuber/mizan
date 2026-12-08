# Cookbook: which local models this server can run

Settings → Developer → Models → **Cookbook** (administrators only) answers one question:
which open models can this server run, and how? It reads the machine, estimates what
each model needs, and shows the models that fit, best run mode first, with the commands
to start them. It never starts anything itself. The one action it takes is to ask the
Ollama server MIZAN already uses to pull a model, when an administrator presses **Pull
to Ollama**.

The code is in `backend/cookbook/`: `hardware.py` (the machine), `fit.py` (the
estimate), `catalog.py` and `data/catalog.json.gz` (the models), `llmfit_cli.py`
(llmfit, when it is installed) and `recommend.py` (the answer).

## What it reads of the machine

| Value | Where it comes from |
|---|---|
| Memory, and memory free now | `psutil.virtual_memory()` (total and available, GiB) |
| CPU threads and cores | `psutil.cpu_count()` (logical and physical) |
| CPU name | `/proc/cpuinfo`'s `model name`, else Python's `platform.processor()` |
| NVIDIA GPUs | `nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader,nounits` |
| AMD GPUs | `rocm-smi --showproductname --showmeminfo vram --json` |
| Apple Silicon | `sysctl -n hw.memsize`: the GPU uses the system's memory (unified) |

Each value says where it came from: **measured** or **set by an administrator** (the
overrides below). A value that could not be read says why (for example "nvidia-smi is
not installed"); it is never shown, or planned with, as zero. With several GPUs the
largest card's memory counts: MIZAN does not assume a model is split across cards.
**Runs on** names the GPU's kind (CUDA, ROCm, Metal), CPU when there is none, and GPU
when GPU memory was set by an administrator but no card was found.
Measurements are kept 5 minutes; **Measure again** reads the machine now.

Every probe is an installed program run by its full path with fixed arguments: no
shell, nothing a person typed, and an environment of only `PATH`, `HOME`,
`LD_LIBRARY_PATH` and `TMPDIR` (no keys or tokens). Each runs for at most 2 seconds and
64 KB of output, one deadline covering both its writing and its exit, and is stopped
past either. A probe runs in a session of its own, so stopping it also stops anything it
started. Output a probe's format cannot be (JSON nested past the parser's depth, more
memory used than a card has) is read as no reading, never as an error or zero.

### Overrides

Two settings in Settings → Developer → System settings → **Local models** replace what
is measured, for a model meant for another machine or a server whose GPU the probes
cannot see:

- `MIZAN_COOKBOOK_RAM_GB`: the memory to plan with (both total and free).
- `MIZAN_COOKBOOK_VRAM_GB`: the GPU memory to plan with; `0` plans for a machine with no
  GPU.

## The estimate

When llmfit is not installed, MIZAN judges each model in its catalogue itself. The
estimate is ported from llmfit (<https://github.com/AlexsJones/llmfit>, MIT License,
Copyright (c) 2026 Alex Jones), `llmfit-core/src/models.rs` and `fit.rs` at commit
`95bfc5abfa21944cce647339c0ad2d3494980473`:

```
memory = weights + KV cache + 0.5 GB runtime overhead
weights = parameters × bytes per parameter at the quantization
KV cache = 2 × KV heads × head size × context × 2 bytes (fp16) × layers
```

- Bytes per parameter are llmfit's: Q8_0 1.05, Q6_K 0.80, Q5_K_M 0.68, Q4_K_M 0.58,
  Q3_K_M 0.48, F16/BF16 2.0, and 0.5–1.0 for AWQ, GPTQ, AutoRound and MLX weights.
- Without the attention shape, the KV cache is llmfit's coarse estimate:
  0.000008 × billions of parameters × context.
- The context is 8,192 tokens (llmfit's estimation context; runtimes rarely use more),
  or the model's own if shorter. When no quantization fits, the context is halved once,
  never below 1,024.
- GGUF models are tried from the best quantization down: Q8_0, Q6_K, Q5_K_M, Q4_K_M,
  Q3_K_M. MIZAN never suggests Q2_K. Weights that come quantized (AWQ, GPTQ, MLX, NVFP4)
  are judged only as they are.
- A mixture of experts counts all its experts: they all stay in memory.

The run mode is the first that fits:

| Mode | Shown as | Fits when |
|---|---|---|
| `gpu` | GPU | the whole model fits in 90% of the GPU's memory |
| `cpu_offload` | GPU + RAM | it fits in the GPU's memory and the free RAM together (not on unified memory) |
| `cpu` | CPU only | there is no GPU and it fits in the free RAM |

A model that fits none of these is not listed. The list is sorted by run mode, then by
the catalogue's order (most downloaded first). Each row shows the quantization, the
context, the memory it needs out of the memory it was judged against, its licence, and
the commands.

What the estimate leaves out, and llmfit knows: tensor parallelism across GPUs, moving a
mixture of experts' idle experts to RAM, each runtime's own memory budget, speed, and
Ollama's names for models.

## The catalogue

`backend/cookbook/data/catalog.json.gz` holds 530 models taken from llmfit's
`llmfit-core/data/hf_models.json` at the same commit (pinned by SHA-256): text and
image-and-text models with their full attention shape, a licence and at least 100,000
Hugging Face downloads. It keeps facts only (name, parameter count, attention shape,
context length, licence id, the first GGUF repository, use case, release date,
downloads), no descriptions. `scripts/build_cookbook_catalog.py` builds it, and
`--check` rebuilds it and compares it byte for byte. Source and licence:
`backend/cookbook/data/LICENSES.md`.

The **Use** filter is llmfit's use-case bucket: general, coding, reasoning, chat,
images and text, embeddings.

## llmfit, when it is installed

llmfit measures the machine itself and knows more than MIZAN's estimate. When the
server's operator sets `MIZAN_LLMFIT` to the program's full path (an environment
variable, not a setting in the app), or `llmfit` is on the `PATH`, MIZAN runs:

```
llmfit recommend --json --codes --limit 50 [--memory <GPU GB>] [--ram <RAM GB>]
```

without a shell, for at most 20 seconds and 4 MB of output (`llmfit --version` first, for
at most 2 seconds), stopped as the probes are. `--memory` and `--ram` are
added only for the overrides above, as numbers MIZAN formats. Its JSON is read
leniently (unknown fields ignored, rows that do not fit dropped). The engine badge on
the page says which answered: llmfit with its version, or MIZAN's estimate with the
catalogue's commit. If llmfit fails, the page says why and MIZAN's estimate answers.

llmfit names a model's Ollama tag, so `ollama pull` commands and **Pull to Ollama**
appear only when llmfit answered. It returns at most 50 models before the use filter is
applied, so a filtered list can be short.

## Commands and Pull to Ollama

The commands under each model are text to copy, built only from values that match
strict patterns: `ollama pull <tag>` and `llama-server -hf <repo>:<quant>`. MIZAN never
runs them.

**Pull to Ollama** (`POST /api/cookbook/pull`, `{"tag": "…"}`) asks the Ollama server at
`OLLAMA_URL` to pull that tag, and streams its progress as server-sent events
(`progress`, then `done` or `error`). The tag must match an Ollama tag's pattern and
goes into the HTTP request's body, never into a command. MIZAN asks for an uncompressed
answer and stops at a compressed one (expanded, a small answer could be far larger), reads
it as bytes and splits its lines itself: a line over 8 KB stops the pull with an error (Ollama's
progress lines are far shorter, and nothing longer is held in memory), and every read
must come within 4 hours of the first, so a pull that never ends is stopped with "Stopped
waiting". Each pull is a Sakk receipt in
the `system` chain naming the tag. Without `OLLAMA_URL` the button is not shown and the
route answers 409.

## What MIZAN never does here

- Start, stop or install a model server, or download a model itself.
- Run a shell, or put anything a person typed into a program's arguments.
- Send a key or token to a probe, or show one in the page, the logs or a response.

## Local model servers

llama.cpp, vLLM and LM Studio are OpenAI-compatible servers an administrator runs on
their own machines. MIZAN connects to the address it is given (Settings → Developer →
Providers → **Local model servers**, or the settings below) and never starts one.

| Runtime | Id | Address setting | Usual address | Start it with |
|---|---|---|---|---|
| llama.cpp | `llamacpp` | `LLAMACPP_URL` | `http://127.0.0.1:9931` (llama-server's default; the `--host`/`--port` you gave) | `llama-server -hf <repo>:<quant>` |
| vLLM | `vllm` | `VLLM_URL` | `http://127.0.0.1:8000` | `vllm serve <model>` |
| LM Studio | `lmstudio` | `LMSTUDIO_URL` | `http://localhost:1234/v1` | `lms server start --port 1234`, or Developer → Start server |

- An empty address is off. The address may be loopback or private; it must be `http` or
  `https`, and may not carry a user name, a password, a query or a fragment. `/v1` is
  added when the path does not end in it.
- A key (`LLAMACPP_API_KEY`, `VLLM_API_KEY`, `LMSTUDIO_API_KEY`) is needed only when the
  server was started with one (`--api-key`, or LM Studio's authentication). It is sealed
  like every other key and never sent back to the browser. Without one, MIZAN sends no
  `Authorization` header at all.
- The models are read live from the server's `GET /v1/models` and kept 30 seconds, so a
  model loaded in LM Studio shows up on the next read. The default model is the first one
  listed. A server that does not answer is given up on after 5 seconds (a hosted API gets
  15), so it never holds the settings page long.
- `LLM_PROVIDER=auto` picks a local server only when no hosted key is set, in the order
  llama.cpp, vLLM, LM Studio. Agents can choose them like any provider.
- Their calls cost nothing under spending limits: they are priced as `local/<model>`, so
  a vLLM model with a Hugging Face id never takes a hosted price. Only these servers' own
  calls are: a model id that merely starts with `local/`, chosen for any other provider,
  is priced as an unknown model.

## Routes

| Route | Who | What |
|---|---|---|
| `GET /api/cookbook?use_case=&fresh=&limit=` | administrators (403 otherwise) | the machine, the engine and the models that fit (`limit` 1–200, default 50) |
| `POST /api/cookbook/pull` | administrators (403 otherwise) | ask Ollama to pull a tag, progress as server-sent events |
| `GET /api/providers/{llamacpp\|vllm\|lmstudio}/models` | signed in | the models the server lists now |
