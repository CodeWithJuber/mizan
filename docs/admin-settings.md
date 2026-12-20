# Admin settings

Administrators manage server settings in **Settings → Developer → System settings**. The
groups (`backend/runtime_settings.py`) are listed below. Every **Settings → Developer → …** page in these
docs shows in the Settings menu only while **Developer mode** is on (Settings → Appearance; off by
default, kept on the device, `hooks/useDeveloperMode.ts`). A developer page opened by its address keeps
its menu, and the switch hides menu items only: who may open each page is still checked by the server.
The groups are:

- Model: who directs the work (`MIZAN_ORCHESTRATION`, `hybrid` by default), the feature switches
  (debug mode, Ta'lim, Muhasaba, Truth Gate, Ahl al-Dhikr, Amanah, Muraqabah,
  Tajdid, Tadqiq and its audit rate, Athar's replay of verified runs), spending limits and Deep
  research's cost cap per run (`DEEP_RESEARCH_MAX_COST_USD`, $0.50: [research.md](research.md)), Lisan's
  models, provider and default model, chat effort and output limits, owned-model-only mode, projects
  per user, background tasks of the queue at once (`MIZAN_QUEUE_CONCURRENCY`, 1–8, default 3, read
  when MIZAN starts: [task-queue.md](task-queue.md)), scheduled jobs per person
  (`MIZAN_AUTOMATION_MAX_JOBS`, 1–500, default 20, read at each save), the least time between two
  runs of a person's job (`MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES`, 1–1440, default 60, checked at
  each save and again at each run, so raising it holds jobs saved before; administrators' jobs
  are not held to it), and how many scheduled runs go at once
  (`MIZAN_AUTOMATION_RUNS_PER_PERSON`, 1–8, default 2, and `MIZAN_AUTOMATION_RUNS_AT_ONCE`, 1–32,
  default 4, read at each run: [automation.md](automation.md)). `MIZAN_REPLAY` (`on` by default, `off` in tests) lets a request repeated in the same
  form be answered by running the tool steps of earlier verified runs again, with no model call,
  only when every argument has a known source and the evidence clears its bar; an irreversible
  step is never replayed ([automatic-learning.md](automatic-learning.md#athar-replay-of-verified-runs)).
  `MIZAN_SKILL_REPLAY` (`on`) runs a skill a person recorded and saved again when a request gives
  every input, every change asked first ([skill-recorder.md](skill-recorder.md))
- Agents: the default permission mode of a chat that sends none
  (`MIZAN_DEFAULT_PERMISSION_MODE`, `ask`), the approval-fatigue hint (a quick Allow is
  one within `MIZAN_APPROVAL_FAST_ALLOW_SECONDS`, 3; the hint after
  `MIZAN_APPROVAL_FATIGUE_STREAK`, 10, in a row), tools that ask a person in every mode
  (`MIZAN_ALWAYS_ASK_TOOLS`, empty), the package check before installs
  (`MIZAN_WARA`, `on`: [wara.md](wara.md)), whether MIZAN asks one question before a
  change resting on a reference the person never gave (`MIZAN_TABAYYUN`, `ask` or
  `off`, [tabayyun.md](tabayyun.md)), tool calls per minute
  (`MIZAN_TOOL_CALLS_PER_MINUTE`, 120) and chat messages per minute
  (`MIZAN_CHAT_PER_MINUTE`, 60). Each agent's own settings win for its runs
  ([personal-agents.md](personal-agents.md)). The agent loop's harness nudges,
  each `on` by default and each a note for the model, never a block
  ([harness.md](harness.md)): a checklist turn before the final answer of a run that
  changed something (`MIZAN_PRECOMPLETION`), a note on the 4th, 8th, … edit of one file
  (`MIZAN_EDIT_LOOP`), budget warnings at 50/75/90% (`MIZAN_BUDGET_WARNINGS`), one
  effort step more for planning and verification on Claude models
  (`MIZAN_EFFORT_SANDWICH`), build and verify guidance for project runs
  (`MIZAN_BUILD_VERIFY`), the project's context at the start of a project run
  (`MIZAN_LOCAL_CONTEXT`), diagnostics after an edit (`MIZAN_EDIT_DIAGNOSTICS`) and
  shortened tool results kept whole for `read_result` (`MIZAN_RESULT_OFFLOAD`). A
  model's own harness profile (toggles, effort, a prompt note, tools) wins over these
  for runs of that model; profiles are not runtime settings but a JSON file edited
  through `GET`/`PUT /api/harness/profiles` ([harness.md](harness.md#profiles-per-model))
- API keys: Anthropic, OpenRouter, OpenAI, xAI (Grok, `XAI_API_KEY`), Meta (Muse
  Spark, `META_API_KEY`), Google (Gemini, `GEMINI_API_KEY`), the hybrid base model,
  Hugging Face, ARC
- Local models: the addresses of the llama.cpp, vLLM and LM Studio servers you run
  (`LLAMACPP_URL`, `VLLM_URL`, `LMSTUDIO_URL`; empty is off; loopback and private
  addresses allowed, never a user name, password, query or fragment), their optional
  keys (`LLAMACPP_API_KEY`, `VLLM_API_KEY`, `LMSTUDIO_API_KEY`, sealed), and the
  memory the Cookbook plans with instead of what it measures
  (`MIZAN_COOKBOOK_RAM_GB`, `MIZAN_COOKBOOK_VRAM_GB`, `0` for no GPU)
  ([cookbook.md](cookbook.md))
- Chat limits, including the tool schema window (`MIZAN_TOOL_CATALOG_LIMIT` 16,
  `MIZAN_TOOL_CATALOG_BYTES` 32768) and the sub-agents one run may have working at once
  (`MIZAN_SUBAGENTS_MAX`, 1–8, default 3: `subtask` and `delegate_task` together, and Deep
  research's angles; read when a run starts, [agentic-coding.md](agentic-coding.md#sub-agents-and-hooks))
- Learning & memory
- NLP & hybrid
- Connectors & coding: public URL, local MCP servers, private connector hosts,
  project skills
- Channels: Telegram, Discord and Slack tokens, MIZAN's mailbox, WhatsApp, and
  voice input (Sama')
- Phone: texts and scripted calls through Twilio (`MIZAN_PHONE`, `off`), the
  account (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` sealed), MIZAN's number
  (`MIZAN_PHONE_NUMBER`) or a Messaging Service (`MIZAN_PHONE_MESSAGING_SERVICE_SID`),
  the prices you pay (`MIZAN_PHONE_SMS_USD` per text part, `MIZAN_PHONE_CALL_MINUTE_USD`
  per call minute; empty turns texts or calls off), the longest call
  (`MIZAN_PHONE_CALL_MAX_MINUTES`, 5) and texts and calls per person a day
  (`MIZAN_PHONE_DAILY_LIMIT`, 20) ([phone.md](phone.md))

Each setting shows where its value comes from: **Set here**, **From server
.env**, or **Default**.

## How values are stored

- Saved values live in `$MIZAN_DATA_DIR/runtime_settings.json`. API keys and
  tokens in that file are encrypted with the data key
  (`$MIZAN_DATA_DIR/connectors.key`, or the keys in the `MIZAN_CONNECTORS_KEY`
  environment variable: the first seals, all open, the key file still opens
  what it sealed; see `connectors.md`). The data key is never a setting here.
- At startup they are applied after the server's `.env`, so a value set here
  wins.
- **Reset** returns a setting to the server's own `.env` or default.
- Secrets are never sent back to the browser. The page only shows whether one
  is set.
- Every change is a signed Sakk receipt in the `system` chain: which settings,
  by whom, and an HMAC of the new values (never the values themselves).
  Settings, channel tokens and allowlists change only from an administrator's
  signed-in request; no agent tool can change them ([Sakk](sakk.md)).

## When a change takes effect

| Badge | Meaning |
|-------|---------|
| Applies immediately | The next request reads it. |
| Switches the model now | Provider, default model, owned-only mode and the Anthropic, OpenRouter, OpenAI, xAI and Meta keys: every agent that follows the default gets the new model at once; an agent given its own provider and model keeps them. |
| Needs a backend restart | Read at startup. The page lists pending restarts. |

The API is `GET` / `PUT /api/settings/runtime`, administrators only.

- `PUT` takes `{"values": {"KEY": value}}`. A `null` value resets that key.
- One invalid value rejects the whole batch, with a message for each field.
- Every change is written to the audit log (keys only, never values).

Infrastructure secrets and paths are deliberately not editable here:

- `SECRET_KEY` and admin credentials
- database paths
- the runner URL and token

They stay in the server's `.env`.


## Who may sign up and the built-in limit

`MIZAN_SIGNUP` (open | invite | closed, Security) sets who may create an account (`docs/accounts.md`). `MIZAN_BUDGET_BUILTIN` (on | off, Model) controls the $1 a day limit that applies to people who are not administrators while no daily limit is set (`docs/iqtisad.md`). `MIZAN_BUDGET_ALL_DAILY_USD` (text, Model, default 20) bounds what everyone who is not an administrator spends together in one UTC day: an amount in dollars, `0` lets nobody but administrators use a paid model, the word `off` removes the ceiling, and an empty value or reset means $20 (`docs/iqtisad.md`).

## Model routes

`MIZAN_MODEL_ROUTES` (text, Model, default empty) picks the model of a chat that names
none: no `model_override` and no project default. Its value is a JSON list of routes,
tried in order. The first route whose conditions all hold names the model
(`api/model_routing.py`):

```json
[
  {"when": {"modes": ["ask", "plan"], "providers": ["anthropic"], "max_chars": 400},
   "model": "claude-haiku-5-5"},
  {"model": "claude-sonnet-5-5"}
]
```

- `modes`: the chat's permission mode is one of these.
- `providers`: the agent's provider (`anthropic`, `openrouter`, `openai`, `ollama`, …).
- `max_chars`: the message is no longer than this.
- Leave out `when`, or any condition, and it always holds.

An empty value routes nothing: the agent's own model answers, as before. Adding a model or
a rule is a settings change, not a code change. A value that does not parse is refused on
save. If one reaches the server anyway (from `.env`), every chat that needs it answers
503 `config_invalid`, naming the setting and the problem. A routed model is checked like a
person's own pick. One that no provider here can serve is a 503
`routing_model_unavailable`, never a silent fall back to another model.
