# Personal agents

Every signed-in person can make agents of their own, give each a persona and its own
settings, and choose which one answers them by default. The agents act on their own:
the default orchestration is `hybrid` and the default permission mode `auto`. What stays
fixed is what the owner of this server decided must never move:

- Quran and hadith text always comes from MIZAN's sources, never from a model (Tadbir's
  recipes, Sidq's check of every quote, Isnad's grades). A request with a Quran or
  hadith part stays with MIZAN in `hybrid` mode.
- A non-admin's host tools (`bash`, `python_exec`, the file tools) run in their own
  sandbox, never on the server. Otherwise any account could read `connectors.key` and
  every user's data.

The code: `backend/agents/agent_settings.py` (the settings), the `/api/agents*` routes in
`backend/api/main.py`, `BaseAgent.get_tool_schemas` / `to_dict` / `_sandbox_*` in
`backend/agents/base.py`.

## Who owns an agent, who sees it

| | An administrator's agent | Anyone else's agent |
|---|---|---|
| `owner_id` | the administrator | the person who made it |
| `shared` | `true` unless they send `"shared": false` | always `false` |
| Who sees it (`GET /api/agents`) | everyone (a private one: administrators only) | its owner and administrators |
| Who changes or deletes it | administrators | its owner and administrators |
| Its persona (`system_prompt`) | shown to whoever may change it | shown to its owner and administrators |

The four agents MIZAN starts with (Khalifah, Mubashir, Mundhir, Katib) are shared. A
database from before this change reads every saved agent as shared with no owner.

Each agent in a response also says `editable` (the caller may change it), `is_default`
(it is the caller's default agent), `follows_default` (it has no model of its own and
uses MIZAN's default model) and `mizan_own` (it is MIZAN's own agent: a shared agent no
person owns, Khalifah first). An agent with an owner is never MIZAN's own, an
administrator's shared agent included: when no ownerless shared agent runs, MIZAN has no
agent of its own, no agent is marked `mizan_own`, and where MIZAN's own agent would answer,
your own agent answers, else a shared one, each under its own name (`_mizan_own_agent`,
`_fallback_agent`, D-0094). A person's chats run on their own copy of each agent
they may see (private memory and learning, `_private_agent`), which takes the agent's
Nafs level; the copies of one person form their Majlis team. Someone else's private agent
is never in that team, and a message that names it is answered by MIZAN's own agent
while the chat keeps the agent it had.

A non-admin may keep 50 agents of their own (`MAX_AGENTS_PER_USER`): each is a full agent
in the server's memory.

## The API

| Route | What it does |
|---|---|
| `GET /api/agents` | The agents you may use, each with `owner_id`, `shared`, `editable`, `is_default`, `settings`, `effective_tools`, `provider_warning`. |
| `POST /api/agents` | `{name, type, provider?, model?, follow_default?, system_prompt?, settings?, shared?, capabilities?}`. `follow_default: true` makes an agent with no model of its own: it uses MIZAN's default model and moves with it when an administrator switches providers (422 with `provider` or `model`). Without a provider and model, and without `follow_default`, the server's current ones are pinned. `capabilities` becomes `settings.tools_allow` when that is not given. |
| `GET /api/agents/{id}` | One agent. 404 for an agent you may not see. |
| `PUT /api/agents/{id}` | `{name?, model?, system_prompt?, settings?}`. Settings merge key by key; a key sent as `null` goes back to its default. The agent's record (tasks, success, errors, creation time, Nafs) is kept. 403 for an agent you do not own. |
| `DELETE /api/agents/{id}` | Deletes the agent and its saved profile, so it does not come back at the next start. |
| `POST /api/agents/{id}/model` | `{provider, model}`: the agent's own provider and model. |
| `DELETE /api/agents/{id}/model` | The agent goes back to MIZAN's default model (`follows_default: true`). 404 for an agent you may not see, 403 for one you do not own, 400 when no provider is ready yet. |
| `POST /api/agents/{id}/clone` | A copy owned by you, named "<name> (copy)". The persona is copied only when you may see it; a provider this server cannot start is replaced by the default. A copy of an agent that follows MIZAN's default model follows it too. |
| `GET /api/agents/{id}/export` | `{"format": "mizan-agent/1", "agent": {name, type, provider, model, system_prompt, settings}}`: no keys, no memory, no record. |
| `POST /api/agents/import` | That JSON, made again as your own agent. |
| `GET` / `PUT /api/agents/default` | `{agent_id}`: your default agent (`null`: Khalifah). |
| `GET /api/agents/starters` | Starter agents by kind of work, each with the body `POST /api/agents/import` takes. |

## Settings

Every agent has all of these keys; an empty list means no restriction and `null` means
the server's own setting.

| Key | Values | What it does |
|---|---|---|
| `temperature` | 0–1 or `null` | Sampling temperature for providers other than Claude (Claude requests never send it). Mapped onto the agent's `temperature` config key. |
| `effort` | `low` … `max` or `null` | Claude's effort for this agent's runs, instead of `MIZAN_CHAT_EFFORT` (`providers.AGENT_EFFORT`). |
| `max_steps` | 1–1000 or `null` | Tool rounds per answer, instead of `MIZAN_CHAT_MAX_STEPS`. |
| `max_output_tokens` | 256–128000 or `null` | Output tokens per call, instead of `MIZAN_CHAT_MAX_OUTPUT_TOKENS`. |
| `max_run_tokens` | 1000–100000000 or `null` | Tokens per run (one message), over every paid call the run and the runs it starts make (Iqtisad). At the cap the run takes no more steps: one tool-less turn of at most 1024 output tokens reports what was done, and the result carries `run_budget {limit, max, used}`. `null`: no cap. |
| `max_run_usd` | more than 0 up to 1000, or `null` | The same, in US dollars as Iqtisad charges them. The person's daily and monthly limits still apply. |
| `orchestration` | `mizan`, `hybrid`, `llm` or `null` | Who directs this agent's runs, instead of `MIZAN_ORCHESTRATION` ([tadbir.md](tadbir.md#modes)). Bound per run (`tadbir.engine.bind_mode`). Only an administrator may choose `llm` (403 otherwise): it turns MIZAN's recipes off, so the model would answer Quran and hadith requests itself. |
| `permission_mode` | `auto`, `auto_edits`, `ask`, `plan` or `null` | The mode of a chat with this agent that sends none, instead of `MIZAN_DEFAULT_PERMISSION_MODE` ([agentic-coding.md](agentic-coding.md#permission-modes-izn-approvals)). |
| `tools_allow` | tool names, `*` and `?` allowed | Only these tools are offered (connector tools are chosen by `connectors`); a model's [harness profile](harness.md#profiles-per-model) may narrow the list, never widen it. |
| `tools_deny` | tool names, `*` and `?` allowed | Never offered, connector tools included, and refused where it runs (`code: tool_denied`) when a Tadbir recipe, Majlis or a sub-agent calls it; a sub-agent or delegate keeps the denials of the run that started it. |
| `connectors` | connector server names | Only these connectors' tools (`mcp__<server>__…`) are offered, whatever `tools_allow` holds (D-0093); empty: every connector of yours. |
| `skills` | skill names | Only these Agent Skills are listed to `activate_skill` and may be loaded. |
| `starter_prompts` | up to 12 lines | Suggestions the app shows for a new chat with the agent. |
| `avatar` | text (an emoji or an image URL) | How the app shows the agent. |
| `learn_skills` | `true` (default) / `false` | Whether the agent is offered `skill_write`. |

`effective_tools` lists the tools the agent's model is offered for you, after Izn, your
role, the agent's lists and its orchestration: in `mizan` mode it is empty, since MIZAN
runs every tool itself. `provider_warning` is set when the agent's own provider could
not start at startup (a key removed): the agent then follows the default provider until
its owner picks a model again.

## Making an agent in the app

Agents → **New agent** opens one dialog (`frontend/src/components/AgentModal.tsx`) that
fits a phone screen (390×844) and scrolls inside. Up front it asks only:

- **Picture** (`avatar`), **Name**, and **What it should do** (`system_prompt`, optional:
  added to MIZAN's own instructions, never replacing them);
- **Starter prompts** (`starter_prompts`), added and removed one line at a time.

A new agent answers with **MIZAN's default model** and moves with it when an administrator
changes it (`follow_default: true`); no model id is ever typed. **Advanced settings**
(folded) holds the rest:

- the model, picked by name from the configured providers' live lists, with "MIZAN's
  default model" first; choosing it again for an existing agent calls
  `DELETE /api/agents/{id}/model`;
- who directs the work (`orchestration`), what it may do without asking
  (`permission_mode`), effort, steps, type, temperature (shown, and off for Claude
  models, which never take it), output tokens and the per-run caps;
- **What it may use**: the tools as groups, each a switch with one sentence (search and
  read the web; send and submit; read and change files; run code and commands; remember;
  helper agents; skills; calendar, to-dos and email; connected apps). A switch writes the
  same `tools_allow`/`tools_deny` lists as before (`setToolGroup` in
  `frontend/src/utils/agentSettings.ts`): off adds the group's names to `tools_deny`; on
  removes them, and adds them to `tools_allow` only when the agent already has an "only
  these" list. A group with some single tools off reads "some" and points to **Choose
  single tools**, which lists every tool as before. **Connected apps** never writes to
  `tools_allow`: which apps is the agent's `connectors` list (below), and with apps chosen
  the switch says only those are offered (D-0093);
- the access checklist, connectors, skills and **learn skills**.

A field that fails the server's check opens the part it is in. On the agent's card,
**Chat with this agent** starts a new chat bound to it, and an agent that follows the
default model says "MIZAN's default model" where a pinned one names its model.

Copying someone else's shared agent says so: "Its instructions were not copied: they
belong to the person who made it." An import Amanah refuses shows the server's reason
(the 422's `detail.message`), never only "The request is not valid".

## The persona

The agent's `system_prompt` is its persona. It reaches the model in both places the
model is used:

- the agent loop's system prompt, under "YOUR PERSONA AND INSTRUCTIONS", after MIZAN's
  capability facts and scripture rules (no longer marked as subordinate);
- Lisan, MIZAN's language faculty: after Lisan's fixed role and each task's own rules,
  with the reminder that Quran and hadith text comes only from MIZAN's sources and that
  each task's reply format stands (`tadbir.lisan.persona`).

An imported persona is read by Amanah first (`amanah.beyond_instructions`). A persona is
instructions by its nature, so plain instructions ("You are Zaid, answer in Urdu") pass;
one that tries to override MIZAN's rules, hide something from the user, carry their data
away or hide text is refused with 422.

## Learned skills (`skill_write`)

After a multi-step task that could recur, the agent may save it as a skill:
`skill_write(name, description, body)` writes a `SKILL.md` into the signed-in user's own
skills (`agent_skills.installer.write_skill`). It never replaces a skill of the same name:
the agent picks another name. A later chat loads it with `activate_skill`. The name is
1–64 lowercase letters, digits and hyphens, the text at most 32 KB. Amanah refuses an
override, concealment or exfiltration in it. A skill with plain instructions only, written
in a run where Amanah found no injected instruction, is trusted for its user (pinned to its
content). Written after a finding, it is saved but held until the user trusts it in
Library, like an uploaded one, so an injected page cannot leave a standing instruction.

MIZAN also earns skills of its own from work it verified three times (Itqan,
[automatic-learning.md](automatic-learning.md#itqan-skills-earned-from-verified-work)):
built from keywords, tool names, files and receipt ids only, always held until the user
trusts them, never re-proposed once removed.

## Martaba: the trust stage an agent earned (report only)

`tadbir/martaba.py`, ported from ForgeKit's `harness_policy.js`
(`advanceHarnessTrust`). Each agent, and each person's private copy of it
(which keeps its own record), starts at stage 1 of 7: Observe, Assist, Draft,
Act, Reach, Trusted, Steward.

- **Promoted** one stage after 20 consecutive verified runs, with at least 0.9
  of the runs counted at its stage verified. The next stage is earned afresh.
- **Demoted** one stage (never below 1) after 3 failures in a row, or at once on
  a guard event: a credential-shaped secret in the answer (or a Satr cover hit,
  when present), an injected instruction's payload the answer repeated, or a
  claim Isnad marked mawdu'.
- **Counted** only when MIZAN checked the run: verified, or failed. An answer in
  words that nothing checked is no evidence either way.

The owner chose report only. The stage and record appear on the agent's card
and as `martaba` in `GET /api/agents` and `GET /api/agents/{id}`. **It never
restricts anything**: no tool is hidden, and no permission mode, approval or
step budget changes, whatever the stage (`tests/test_martaba.py` holds this).

## The default agent

`PUT /api/agents/default` chooses the agent that answers:

- a web or WebSocket chat that names no agent and is bound to none (below);
- the person's messages from Telegram, email and WhatsApp ([bab.md](bab.md));
- their watchers' tasks ([muraqabah.md](muraqabah.md)), unless the watcher names its own
  `agent_id` (`POST`/`PATCH /api/muraqabah/watchers`, one the person may use; `""`
  clears it).

With none chosen, or when the chosen agent was deleted or is no longer theirs, MIZAN's
own agent (Khalifah) answers. A channel's answer records the agent that wrote it, as the
web chat's does.

## The agent of a chat

A chat remembers the agent that answers it (`chat_sessions.agent_id`, added in place to
an older database). The agent that answers a message is, in order:

1. the agent the message names (`agent_id` on `POST /api/chat/stream`, the WebSocket chat
   or `POST /api/chat`), when you may use it: the chat is bound to it from then on;
2. the agent the chat is bound to;
3. your default agent;
4. MIZAN's own agent.

A message naming someone else's private agent is answered by MIZAN's own agent and the
chat keeps its agent. A deleted agent counts as none, and a binding to an agent that is
gone or no longer yours is cleared. The binding is written after the message is accepted
(a refused or duplicate message binds nothing).

`PATCH /api/chat/{id}` with `{"agent_id": "<id>"}` binds the chat to an agent you may use
(404 for any other, and nothing changes); `{"agent_id": null}` binds it to MIZAN's own
agent (and unbinds it when MIZAN has none). `GET /api/chat/{id}` returns `agent_id`: the bound agent, or `null` when none is
bound or it is gone. Every saved answer records the agent that wrote it (its `agent_id`,
the agent you chose, not your private copy of it), and the stream's `typing` and
`chat_complete` events carry it too.

### In the app

The chat's header has one control, **Who answers** (`features/agents/AgentPicker.tsx`).
Its button names the agent that answers now, and the menu says why ("Katib answers in
this chat.", "… it is your default agent.", or MIZAN's own agent). In it:

- **Use in this chat**: MIZAN's own agent first (shown as "MIZAN"), then every agent you
  may use. A chat with messages is bound at once (`PATCH /api/chat/{id}`; `null` for
  MIZAN's own); a new chat sends the choice with its first message.
- **Make <name> my default** (`PUT /api/agents/default`).
- **Manage agents**, to the Agents page.

Each answer shows the picture and name of the agent that wrote it (from the saved
`agent_id`; MIZAN's own agent reads "MIZAN"), and an answer whose agent was deleted
reads **A deleted agent**. A new chat with an agent of yours says who answers and offers
its starter prompts; MIZAN's own suggestions show only for MIZAN's own agent or an agent
with none. The header, the empty chat and the Agents page use plain words with the
Arabic term as a tooltip (role names, the level for Nafs, Lessons for Hikmah, your
record for Daftar).

An agent named for work done while the person is away (a watcher's `agent_id`, a
scheduled job's `agent_id`, the agent chosen for a messaging app,
`PUT /api/bab/agents/{channel}`) is checked twice: when it is saved (one the person may
use, else 404) and at each run (`_chosen_agent` in `api/main.py`). Gone or no longer
theirs by then, MIZAN's own agent does the work and says so in the notice, the job's
answer or the reply ([automation.md](automation.md#schedules-for-everyone)). Naming none
means the default agent.

## Try it before saving, and history

In the agent editor, **Try it** asks the agent as it stands, saved or not, one message (`POST /api/agents/preview`): stateless, in plan mode, under your spending limits, and only for an agent you may see. **History** lists every change to an agent you own with a field-by-field diff and a **Restore** that puts a version back as a new change (`GET /api/agents/{id}/versions`, `POST .../versions/{n}/restore`; 100 versions kept; a model change made by "use MIZAN's default model" is recorded too). An agent's own files (**Knowledge** in the editor, scope `agent:<id>`) are read only in chats with that agent. Details: [my-knowledge.md](my-knowledge.md).

## Starter agents

Agents → **From a starter** offers eight plain starting points (`agents/starters.py`):
Researcher, Writer, Support triage, Operations, Coder, SEO writer, Competitor & price
watch, and Connector operator. Each is a `mizan-agent/1` export made yours through the
same import as any exported agent (Amanah reads the persona first), then changed like any
agent of yours. Each begins careful: the coder edits its project and asks before anything
else (`auto_edits`); the others ask before every change (`ask`); none starts in `auto`.
Each also names its **review points**, the moments it stops and asks a person (the coder:
a protected file, deleting files or data, a new package, pushing or opening a pull
request; the SEO writer: publishing, naming a competitor, an uncited statistic; and so
on). They are added to its instructions when it is made, and the dialog shows them
("Stops to ask you before: …").

The agent's settings show **Before you give this agent more access**, a short checklist:
what it may do without asking and which tools it has, only the connectors it needs, no
secrets or other people's data in its instructions, small low-risk tasks first in Plan or
Ask mode with its run records read (Settings → Oversight), and a person's approval kept
for anything that sends, pays, deletes or publishes.

## Providers: xAI (Grok), Meta (Muse Spark) and Google (Gemini)

All three are OpenAI-compatible endpoints (`providers.COMPATIBLE_ENDPOINTS`):

| Provider | Id | Base URL | Key |
|---|---|---|---|
| xAI (Grok) | `xai` | `https://api.x.ai/v1` | `XAI_API_KEY` |
| Meta (Muse Spark) | `meta` | `https://api.meta.ai/v1` (Meta's Model API docs) | `META_API_KEY` (Meta's docs call it `MODEL_API_KEY`, also read) |
| Google (Gemini) | `gemini` | `https://generativelanguage.googleapis.com/v1beta/openai` ([Google's OpenAI compatibility docs](https://aistudio.google.com/docs/openai)) | `GEMINI_API_KEY` (from Google AI Studio) |

- Set the keys in Settings → Developer → System settings (sealed like every key), or
  in Settings → Providers. No settings response or log line carries a key.
- `LLM_PROVIDER=auto` picks them after Anthropic, OpenRouter and OpenAI, in the
  table's order. A model id starting `grok`, `muse` or `gemini` goes to them when
  their key is set.
- Their models are listed live from the provider's own `GET /models`, cached an hour
  (`GET /api/providers/{xai|meta|gemini}/models`). Google's `models/` prefix is
  dropped: chat takes the bare id, and a `/` would send the id to OpenRouter.
- The default model, when neither `DEFAULT_MODEL` nor a choice names one:
  - xAI and Meta: the first listed model, or a marked fallback id until the first
    read (`grok-4`, `muse-spark-1.1`).
  - Gemini: no id is written in MIZAN. Google's list also holds embedding, image and
    speech models, so the default is the newest listed model that OpenRouter's live
    catalog shows as a chat model taking tools. Until both lists are read there is
    no default, and a call names what to do (choose a model, or set
    `DEFAULT_MODEL`).
- Iqtisad prices their calls by OpenRouter's live ids for them (`x-ai/<model>`,
  `meta/<model>`, `google/<model>`); a model with no price follows
  `MIZAN_BUDGET_UNPRICED`.
- Images are sent unless OpenRouter's catalog lists that id as text-only; the
  model then gets the "not seen" note ([basar.md](basar.md)).
- Temperature follows the agent's or `MIZAN_CHAT_TEMPERATURE`, as for other
  non-Claude providers. Google's newest models ignore an in-range value.
- Gemini also takes OpenAI's `reasoning_effort`. MIZAN sends it only to lower a
  model's thinking after its reasoning used the whole output limit, and then always
  `low`, a level every Gemini family accepts.
- Gemini's key is MIZAN's own. It never reaches the code sandbox; the bundled
  Gemini skills' scripts need a key the person brings
  ([agent-skills.md](agent-skills.md#googles-gemini-skills-vendored-pinned)).

## Providers: local model servers (llama.cpp, vLLM, LM Studio)

Three more OpenAI-compatible endpoints, run by the administrator on their own
machines. Each is set by its address alone; the key is optional
([cookbook.md](cookbook.md#local-model-servers)):

| Provider | Id | Address | Key (only if the server was started with one) |
|---|---|---|---|
| llama.cpp | `llamacpp` | `LLAMACPP_URL` (e.g. `http://127.0.0.1:9931`) | `LLAMACPP_API_KEY` |
| vLLM | `vllm` | `VLLM_URL` (e.g. `http://127.0.0.1:8000`) | `VLLM_API_KEY` |
| LM Studio | `lmstudio` | `LMSTUDIO_URL` (e.g. `http://localhost:1234/v1`) | `LMSTUDIO_API_KEY` |

- Off until the address is set; then listed in the providers' status, the agent
  picker and `GET /api/settings`. Settings → Developer → Providers → **Local model
  servers** sets the address and key and shows the models each serves now.
- No key: no `Authorization` header is sent. MIZAN never starts these servers.
- Models listed live from `GET {address}/v1/models`, kept 30 seconds; the default
  is the first listed. `LLM_PROVIDER=auto` picks them only after every hosted key.
- Free under spending limits (priced as `local/<model>`), and a weaker tier for
  project edits, like Ollama.
- Which models fit this server, and the commands to start them: Settings →
  Developer → **Cookbook** ([cookbook.md](cookbook.md)).

## What became a setting

| Was | Now |
|---|---|
| `MIZAN_ORCHESTRATION` default `mizan` | default `hybrid`; per agent `settings.orchestration` |
| No mode sent: no approvals at all | `MIZAN_DEFAULT_PERMISSION_MODE` (`auto`), per agent `settings.permission_mode`; WebSocket chats bind approvals too |
| `shahid_submit` always asked | `MIZAN_ALWAYS_ASK_TOOLS` (empty) |
| Amanah held changes after any outside content or an image | only after an Amanah finding |
| Fitrah blocked tool calls by their words | advisory, in `result["fitrah"]` |
| Non-admins: no bash, Python, files or HTTP | all of them, in their own sandbox / through `net_guard` |
| Tools hidden by Nafs level; delegation from level 3 | never hidden; Nafs is a metric |
| Izn denied `bash` and `write_file` to the browser and research agents; 30 calls a minute per tool | no role denies; `MIZAN_TOOL_CALLS_PER_MINUTE` (120) |
| 30 chat messages a minute | `MIZAN_CHAT_PER_MINUTE` (60) |
| 8 tool schemas / 12 KB per request | `MIZAN_TOOL_CATALOG_LIMIT` (16) / `MIZAN_TOOL_CATALOG_BYTES` (32 KB) |
| A provider switch wiped every agent's own provider | only agents that follow the default move |
