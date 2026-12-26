# Testing MIZAN through its API

Everything the web app does goes through MIZAN's HTTP API, so you can test it
with `curl`, Postman, a script, or `scripts/mizan_client.py` (standard library
only).

The base URL is your server, for example `https://your-mizan.example`; every
route below starts with `/api`. FastAPI's own `/docs` page is not served
through the production proxy. This page explains the main routes;
**every** route (293, with who may call it) is in
[api-reference.md](api-reference.md), and [openapi.json](openapi.json) has
them all with their request bodies: import it into Postman, Insomnia or
Bruno, set the server URL, and use a Bearer token or `X-API-Key`.

## Sign in

Each call needs one of two credentials:

- **Token.** `Authorization: Bearer <token>`. Get one from
  `POST /api/auth/login` with `{"username": "...", "password": "..."}`; the
  response is `{"token", "user_id", "username", "roles"}`.
- **API key.** `X-API-Key: <key>`. Create one with `POST /api/auth/api-key`
  while signed in.

```bash
export MIZAN=https://your-mizan.example
TOKEN=$(curl -s $MIZAN/api/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"you","password":"…"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
```

A token lasts 24 hours.
- `GET /api/auth/me` says whose it is, its roles, and when it was issued and expires.
- `POST /api/auth/logout` ends it at once.
- `POST /api/auth/logout {"everywhere": true}` also ends every other token the
  account was given before now. Use it when a token may have leaked.

Revocations are kept on disk, so a restart never brings a revoked token back.

**Limits.** Each limit answers 429 with `Retry-After`, `RateLimit-Limit` and
`RateLimit-Remaining`:
- failed sign-ins: 5 a minute per client address and per account name (a
  successful sign-in costs nothing);
- chat messages: 30 a minute per user, bursts of 10;
- public routes: per client address.

**Other guarantees.**
- A request with no valid credential gets 401 before its body is read.
- Cross-origin responses carry `Access-Control-Allow-Credentials` only together
  with a matched, echoed origin.

Some routes need an admin account: the AGI test, every user's spending, and
system settings. Debug mode follows `MIZAN_DEBUG_MODE`.

## Errors, docs and lists

- **Errors.** Every error has one shape. `detail` is what FastAPI always sent;
  `error` is a stable object with `code` (`unauthenticated`, `forbidden`,
  `not_found`, `invalid_request`, `rate_limited`, `unavailable`, `internal`, …),
  `status` and `message`.
- **Docs.** The live OpenAPI is public at `/api/openapi.json`, with a browsable
  page at `/api/docs`. Who may call each route is in
  [api-reference.md](api-reference.md).
- **Lists.** `GET /api/agents?detail=false&limit=20&offset=0` gives each agent
  in a few fields, a page at a time. `GET /api/status?detail=false` does the
  same for the dashboard. The full profiles run to several kilobytes per agent.

## Chat

**`POST /api/chat/stream`** sends one message and returns the answer as
Server-Sent Events. Body:

| Field | Required | Meaning |
|---|---|---|
| `session_id` | yes | Any id you choose (letters, digits, `_` and `-`, at most 100); the same id continues the same chat |
| `request_id` | no | A fresh UUID per message. Sending the same id again answers 409 instead of running twice, so after a dropped connection read `GET /api/chat/{session_id}/run-state` rather than resending. If you leave it out, MIZAN makes one and returns it in every event; a resend is then a new request |
| `content` | yes | The message |
| `permission_mode` | no | `auto`, `auto_edits`, `ask` or `plan` |
| `timezone` | no | An IANA name such as `Asia/Karachi`, for dates and prayer times |
| `workspace_id` | no | A coding project to work in |
| `images` | no | Up to 4 images, each `{"media_type": "image/png", "data": "<base64>"}`, at most 10 MB; see [Basar](basar.md) |
| `documents` | no | Up to 4 documents (PDF, plain text, Markdown, CSV), each `{"name": "notes.pdf", "data": "<base64>"}`, at most 10 MB; a file MIZAN cannot read is refused before anything runs (413, 415 or 422 with a `code`); see [Documents in a chat](basar.md#documents-in-a-chat) |
| `thinking` | no | `true` adds the agents' internal telemetry: `thinking` events, and `cognitive` and `thinking_trace` in `chat_complete`. Without it the stream carries the answer, its status and its receipts |
| `client_tools` | no | Up to 24 tools your client runs on the person's own machine, each `{"name": "read_file", "description": "...", "input_schema": {"type": "object", ...}, "read_only": true}` (name `^[a-z][a-z0-9_]{0,47}$`, unique; a schema at most 8 KB, all of them at most 48 KB). See [Client tools](#client-tools) |
| `workspace` | no | `{"name": "my-project"}`: a label for the person's project, shown on approval cards. Never a path |
| `stateless` | no | `true` for an evaluation or test session (the no-memory flag). MIZAN recalls nothing from your other chats, learns nothing from the run, keeps nothing as a training candidate and saves no note ("remember this" is answered as not kept). The chat's own messages are still saved, marked so that no later chat recalls them. Reported in `usage.memory`. The AGI test and debug comparisons are always stateless |
| `agent_id` | no | The agent that answers, and the chat is bound to it from then on. Leave it out to keep the chat's agent, else your default agent, else MIZAN's own. An agent you may not use is answered by MIZAN's own. The agent used comes back in `run_info.agent_id` |
| `model_override` | no | A model for this message (`provider/model` or a plain name), instead of the project's, the routed one or the agent's. One no configured provider serves is refused with 422 (`model_invalid`, `model_unknown` or `model_not_configured`) before anything runs. The model used comes back in `run_info.model` and `chat_complete.model` |
| `effort` | no | `low`, `medium`, `high`, `xhigh` or `max`: how hard a thinking model works on this message. Leave it out to use the project's or the agent's |
| `context_blocks` | no | Up to 8 `{"kind": "open_file", "text": "..."}` (`kind`: lowercase letters and `_`, 1-32; `text` at most 32,768 characters): your app's own context. The model reads each as outside data, fenced and labelled with its `kind`, never as your words: the chat saves only `content`, learns nothing from them and MIZAN's request reader (Fahm) never sees them. They apply to this message only, so send them again each time |

```bash
curl -N $MIZAN/api/chat/stream -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"test-1\",\"request_id\":\"$(python3 -c 'import uuid;print(uuid.uuid4())')\",\"content\":\"What is 17*23?\"}"
```

### The event stream

Every frame is one SSE record, `id: <n>`, `event: <kind>` and `data: <JSON>`. The JSON
always holds `type` (the same as `event`), `session_id`, `message_id` and `request_id`,
and the fields below. A frame sent while the reader is still attached is never
replayed. **A client must ignore a `type` it does not know**: new kinds are added without
a version change (AG-UI shows one as a `mizan.<kind>` custom event, and the OpenAI
endpoint says nothing for it). Lines that begin with `:` are heartbeats.

Order: `run_info` first, then `status` and `typing`, then any mix of the activity frames
while the answer streams, then exactly one `chat_complete` or `error`.

| `type` | When | Fields |
|---|---|---|
| `run_info` | First frame of every stream | `model` (the model this run will use: your `model_override`, else the project's, the routed one or the agent's), `permission_mode` (the one in force after your request, the project, the agent and the server default are resolved), `agent_id`, `workspace_bound` (the chat has a coding project), `orchestration` (`mizan`, `hybrid` or `llm`: who directs the work) |
| `status` | Progress | `status` (`accepted`, then `running`), `phase` (`context_preparation`, `queued`, `agent_execution`, `delivery`...), `elapsed_ms`; on `accepted` also `streaming_mode` (`provider` or `buffered`) and `input_modalities` |
| `typing` | The agent starts | `agent` (name), `agent_id` |
| `thinking` | Only with `thinking: true` | `phase`, `content`, `confidence`, `metadata` |
| `chat_stream` | The answer, in pieces | `chunk` |
| `chat_retract` | The agent withdrew the draft it was streaming (see below) | `characters` |
| `tool_use` | A tool is chosen (older, short form) | `tool_name` |
| `tool_start` | A tool call begins | `call_id`, `name`, `input` (secrets covered, long values cut) |
| `tool_result` | The call ended | `call_id`, `name`, `ok`, `summary`, `duration_ms`; a file change adds `diff` and `path` |
| `tool_progress` | A connector tool reports progress | `tool`, `server`, `name`, `progress`, `total`, `message` |
| `approval_request` | The permission mode needs your answer before an action | `approval_id`, `tool`, `input`, `category`, `reason`, `expires_in` (seconds), and when they apply `preview` (a diff), `scope` (where it acts, whether it can be undone), `always_asks`, `fatigue`, `cut` (what a long value lost). Answer with `POST /api/chat/approvals/{approval_id}`; with no answer in time it is denied |
| `approval_resolved` | The request was answered | `approval_id`, `decision` (`allow`, `deny` or `always`) |
| `elicitation` | A connector (or MIZAN) asks you a question | `id`, `server`, `message`, `schema`, `expires_in`, and `url`, `kind`, `tool`, `argument` when they apply |
| `elicitation_resolved` | It was answered | `id`, `action` |
| `todo` | MIZAN's plan changed | `todos`: a list of `{content, status}` (`pending`, `in_progress`, `completed`) |
| `steer_applied` | A message you sent during the run was read by it | `id`, `text` |
| `note` | A short progress note | `text` |
| `skill` | An Agent Skill was used or saved | `name`, `scope`, and `saved: true` when it was just written |
| `workspace` | The run made a coding project | `workspace_id`, `name`, `created` |
| `preview` | A project server started | `workspace_id`, `port`, `preview_url` |
| `checkpoint` | The project was saved before this message | `workspace_id`, and `checkpoint_id`, `checkpoint_kind`, `reused`, `created_at`; or `error` when it could not be saved |
| `artifact` | An artifact was saved | `artifact`: its record without the content (read that from `GET /api/artifacts/{id}/versions`) |
| `chat_complete` | The answer is final and saved | see below |
| `error` | The run ended without an answer | `code`, `message` (a fixed public sentence), `usage`, `billing`, `completion_status`, `answer_delivered`, `task_verified`; read the chat's history for what was saved |

`chat_retract`: drop the last `characters` code points of the text received so far;
what streams next replaces them. The agent does this when it checks its work once
before a final answer that follows a change, or when it wrongly said it had no tools
([harness.md](harness.md)).

**`chat_complete`** closes a good run:

- `response`: the full answer. It equals the `chat_stream` chunks joined, less what a
  `chat_retract` withdrew, with two exceptions: when the Truth Gate corrected or removed
  a claim (`usage.sidq` lists each change), or when a tool's output carried an
  instruction and its planted words were taken out of the answer
  (`usage.amanah.removed_from_answer`). Notes about the answer (what sources said, a
  ruling question's referral to a scholar in `usage.ahl.referral`) are never added to
  the text;
- `model`: the run's main model. It is the one `run_info` named (your override, or the
  agent's), else the model of the last call in `usage.calls`. `usage.model` is that last
  call's model as the provider reported it;
- `usage`: see the next list;
- `verification`: what checked this answer, read from `usage` and nothing else. Either
  `{"status": "checked", "checks": [...]}`, naming each check that ran (`isnad`: claims
  graded; `sidq`: the Truth Gate; `ahl`: what sources said; `nazm`: the answer's shape
  checks; `task`: MIZAN verified the work itself), or `{"status": "skipped", "checks": [],
  "reason": "..."}` in plain words, for example that no claim in the answer could be
  checked and no tools ran. `usage.amanah` (planted instructions removed) is reported
  apart: it guards the run and does not verify the answer. Each action's tamper-evident
  receipt (Sakk) is a record you read afterwards, not part of this frame;
- `billing`: the cost and cap state of your own provider key, `{}` when none ran;
- `artifacts`: the ids of the artifacts saved during this answer (each also arrived
  earlier as an `artifact` frame, without its content). The same ids are kept in the
  saved message's `metadata.artifacts`; `images` lists pictures MIZAN made;
- `agent`, `agent_id`, `success`, `workspace_id` (the chat's project, including one the
  run just made) and `checkpoint`;
- `task_verified`, `completion_status`, `answer_delivered`; with `thinking: true` also
  `cognitive` and `thinking_trace`.

**`usage`** is every provider call of the run, summed where a value was reported (a
missing field means the provider did not report it; nothing is invented):

| Field | Meaning |
|---|---|
| `input_tokens`, `output_tokens` | Summed over the calls; `reasoning_tokens`, `visible_output_tokens`, `cache_read` and `cache_creation` when the provider reports them |
| `cost_usd`, `cost_estimated` | The cost in US dollars: the provider's own figure, else an estimate from MIZAN's price table with `cost_estimated: true` (show it with a `~`). Absent when any call has no price |
| `latency_ms` | Summed over the calls |
| `model` | The last call's model, as the provider reported it |
| `calls` | One entry per provider call, each with its own `model`, `input_tokens`, `output_tokens`, `cost_usd`, `latency_ms` and `finish_reason` |
| `context` | `{used, window}`: how full the fullest call's context got |
| `orchestrator` | `mizan` when MIZAN's own recipes did the work, else `language_model` |
| `isnad`, `sidq`, `ahl`, `nazm`, `amanah` | The checks above, each present only when it applies (no claims to grade, no gate run, no source asked, nothing injected, so read them as optional) |
| `lisan` | How much of the request a hosted model did: `calls`, `zero_call`, `tasks`, `family`, `language` |
| `memory` | `stateless`, `recalled`, `learning`, `training` |

A run that was a slash command has an empty `usage`.

### Client tools

A client that keeps the person's project on their own machine (an IDE daemon)
declares its tools with each message in `client_tools`. MIZAN offers them to
the model as `client__<name>`, for that run only. A call of one goes through
every gate a MIZAN tool goes through (the permission mode, approvals, the
signed receipt, the run record), then reaches you as an event:

- `tool_start` (`name` is `client__<name>`), then
- `client_tool_call`: `call_id` (32 hex characters), `name` (your tool's own
  name) and `input`.

Run it inside your own guards and answer once with
**`POST /api/chat/client-tools/{call_id}`** and `{"output": "<text, at most
256 KB>", "is_error": false}`. MIZAN answers `{"call_id", "status":
"answered"}`; 404 for an id that is not a pending call of yours (another
person's id reads the same), 409 `already_answered` for a second answer. A
call you do not answer within `MIZAN_CLIENT_TOOL_SECONDS` (120 by default,
5 to 600) fails with `code: client_timeout`, and the run goes on. Then
`tool_result` closes the call.

The permission mode decides as for any tool: a tool with `read_only: true`
runs without asking in every mode; any other is a change, so `plan` neither
offers nor runs it, `ask` and `auto_edits` send `approval_request` first (the
client hears nothing unless the person allows it), and `auto` runs it. What
you send back is outside text: MIZAN fences it as data, and an instruction
found in it is taken out and makes later changes in the run ask first.
Client tools are offered only to a person reading the chat now, never to a
scheduled or unattended run.

Send `"workspace": {"name": "<the project's label>"}` with the tools (1-100
characters, never a path). The model is then told that this project is open in
the person's app and is read, changed and run with the `client__` tools. MIZAN's
own file and shell tools (`workspace_*`, `write_file`, `read_file`, `list_files`,
`bash`) are off for that message, so "create a file" goes to your tool and never
makes a project on the server. Declare a tool for everything the person may ask
for (write, read, list, run a command): with no tool that writes, nothing can be
written. A chat bound to a server project (`workspace_id`) keeps its tools.
Without any client tools the model reads that no project is open in the chat.
`workspace_bound` in `GET /api/chat/capabilities` is about a project on the
server, so it stays `false` for a client's own project.

### Approvals: asking, answering, giving up

A change in `ask` or `auto_edits` mode waits for the person. MIZAN sends
`approval_request` with `approval_id` (32 hex characters), `tool`, `input`,
`category`, `reason`, `expires_in` (seconds) and `expires_at` (ISO 8601, UTC),
and sometimes `preview` (a file change's diff), `scope` (where it acts and whether
it can be undone), `always_asks` (offer no "Always") and `fatigue`.

- **Answer** with `POST /api/chat/approvals/{approval_id}` and
  `{"decision": "allow" | "always" | "deny", "reason": "<with a deny, optional>"}`.
  The agent reads a deny's reason and changes course.
- **Wait until `expires_at`** (600 s from the request), not a fixed short timeout:
  a person decides at human speed.
- **Give it up** with `DELETE /api/chat/approvals/{approval_id}` when your own wait
  ends or your window closes. The run stops waiting at once and reads it as
  unanswered. Both routes answer 404 for an id that is not a pending approval of
  yours (another person's id reads the same).
- **When the stream that showed the card goes away** (the app closed, reloaded or
  stopped reading), no one else can see the card, so the run waits only 60 more
  seconds, not the full 600.
- **Stopping the run** (`POST /api/chat/{session_id}/stop`) ends its approvals too.

Every way out sends `approval_resolved` with `approval_id` and `decision`. When no
one answered (the deadline, the stream gone, a `DELETE`), `decision` is `deny`
and `expired` is `true`: nothing was done, and the agent says no one answered,
never that the person declined. No approval is left pending. In the same run the
same call (tool and input) that was not allowed is not asked again: the agent is told
to say what was not done. A message the person sends while the run works lifts that.

`GET /api/chat/approvals` lists your pending ones as `{"pending": [...]}`, each with
`approval_id`, `session_id`, `tool`, `created_at`, `expires_at`, `input` (`text`,
`complete`, `params_sha256`), `category` and `reason`: enough to draw the card
again after reconnecting.

**`POST /api/chat`** takes only `session_id`, `content`, `timezone` and the
optional `agent_id` and `model_override`: no `request_id`, images, project,
permission mode, `thinking` or `stateless`. It answers
`{"status": "processing"}` at once; the answer is saved to the chat and also
pushed over the WebSocket `/ws/{client_id}`.

| Route | What it does |
|---|---|
| `GET /api/chat/{session_id}` | The chat's messages, newest page; `?before=<id>` pages back |
| `GET /api/chat/sessions/list` | Your chats, newest first, each with its `title` (null until named); `?q=` keeps those whose title or first message contains it (any case, at most 200 characters) |
| `PATCH /api/chat/{session_id}` | Name the chat: `{"title": "..."}` (1-120 characters after trimming, no control characters); returns `{"session_id", "title"}` |
| `GET /api/chat/capabilities` | What a new chat of yours starts with: `model`, `default_permission_mode` (your default agent's own, else the server's), `permission_modes`, `tools` (the names your default agent can call; a run loads their definitions on demand), `workspace_bound` (always `false`: a chat has no project until a request names one) and `version` |
| `GET /api/chat/{session_id}/run-state` | Whether an answer is still being written |
| `POST /api/chat/{session_id}/stop` | Stop it |
| `DELETE /api/chat/{session_id}` | Erase the chat everywhere (Mahw) and get a receipt |
| `GET /api/chat/approvals`, `POST /api/chat/approvals/{id}`, `DELETE /api/chat/approvals/{id}` | Actions waiting for your Allow/Deny; `DELETE` gives one up (see Approvals above) |
| `GET /api/chat/held`, `POST /api/chat/held/{id}` | Actions an unattended run (a watcher, a Telegram, email or WhatsApp message) held for you |

## Base model against MIZAN (debug mode)

**`POST /api/debug/compare`** with `{"prompt": "...", "session_id": optional, "permission_mode": "auto"|"plan"}`.
It sends one message to the base model alone and to MIZAN, and returns both
answers with:
- MIZAN's trace: understanding, plan, tools, `lisan.*` prompts, model usage;
- the checks on both answers: unsupported numbers, unbacked actions, Quran and
  hadith quote fidelity;
- Isnad grades for both arms.

`GET /api/debug/runs` and `GET /api/debug/runs/{id}` list earlier runs.

```bash
curl $MIZAN/api/debug/compare -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"prompt":"13, 26, 64, 118, 274, ?, 628, 778, 1126 find the missing number"}'
```

## AGI test (admin)

| Route | What it does |
|---|---|
| `GET /api/imtihan/tasks` | The blocks and their tasks |
| `POST /api/imtihan/run` | Start a run in the background. Body: `{"blocks": ["ibrah", "quran"] or null for all, "repeats": 1-3}` |
| `GET /api/imtihan/runs`, `GET /api/imtihan/runs/{id}` | Progress and the report: Wilson intervals, pass^k, calibration, the index |
| `POST /api/imtihan/runs/{id}/cancel` | Stop a run |
| `POST /api/imtihan/runs/{id}/publish` | Publish its aggregate report on the public reliability page (`DELETE` takes it down) |
| `GET`/`POST /api/imtihan/panel`, `DELETE /api/imtihan/panel/{person}` | The human panel: its items, answers given under a pseudonym, and erasing a person's answers |
| `POST`/`GET /api/imtihan/panel/invites`, `DELETE /api/imtihan/panel/invites/{id}` | Invite links (`/panel/<code>`) for one person to answer alone with no account; the code is shown once |
| `GET`/`POST /api/imtihan/arc3` | The official ARC-AGI-3 games, when `ARC_API_KEY` is set |

## Proofs and your data

| Route | What it does |
|---|---|
| `GET /api/sakk` | Your signed action receipts |
| `GET /api/sakk/verify` | Check your receipt chain |
| `GET /api/sakk/export` | Export it for `scripts/verify_sakk.py`, which checks it offline |
| `GET /api/daftar`, `POST /api/daftar` | Your memory ledger; add a note |
| `GET /api/daftar/receipts` | Receipts of what was erased |
| `GET /api/iqtisad` | Your spending and limits |
| `GET /api/voice`, `POST /api/voice/transcribe` | Speech to text on MIZAN's server (multipart `file`) |
| `GET /api/media/{sha}` | One of your own chat images |
| `GET`/`POST /api/shares`, `PATCH`/`DELETE /api/shares/{id}`, `POST /api/shares/preview` | Your share links: list, make (the code is returned once), update the snapshot or expiry, turn off; `503 receipt_failed` when its Sakk receipt could not be written (no link made, nothing changed, or the link already off) ([sharing.md](sharing.md)) |

## Public routes (no sign-in)

| Route | What it does |
|---|---|
| `GET /api/health` | Status and version |
| `GET /api/public/reliability`, `GET /api/public/reliability/{run_id}` | The published AGI-test scorecards, and one of them |
| `GET /api/public/sakk` | The signed checkpoints of every receipt chain (the 30 latest), with the public key |
| `GET`/`POST /api/public/panel/{code}` | A human-panel invite: the items to answer, and the answers (the first answer to an item is final; no verdict is returned) |
| `GET /api/public/share/{code}`, `…/images/{sha}`, `…/file` | A share link's snapshot, its images and its file, with no account; one view counted per snapshot read. An unknown, expired or turned-off code is the same 404, and every answer carries `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`, `Cache-Control: no-store` ([sharing.md](sharing.md)) |
| `GET`/`POST /api/public/whatsapp` | Meta's WhatsApp webhook; events must be signed with the app secret ([Bab](bab.md)) |
| `POST /api/v1/root-analyze`, `/api/v1/tokenize`, `/api/v1/q28-features` | The public versioned Arabic APIs ([Sarf](sarf.md) answers root-analyze) |

## The client script

```bash
export MIZAN_URL=https://your-mizan.example
export MIZAN_TOKEN=…            # or MIZAN_API_KEY=…
python scripts/mizan_client.py chat "Saturn ka sabse bada chand kaunsa hai?"
python scripts/mizan_client.py chat "Design an HTML page for this and preview it" --image design.png
python scripts/mizan_client.py compare "Who built the Taj Mahal?"
python scripts/mizan_client.py imtihan-run --blocks ibrah
python scripts/mizan_client.py verify
```

`python scripts/mizan_client.py --help` lists every command.

## One task from a shell (`mizan run`)

`mizan run` sends one task to a running server, prints the answer as it streams and exits:
0 when the run answered; 1 when it did not (the server refused it, a rejected credential
too, the run failed, or the time ran out); 2 when it could not start (no credential, a wrong
URL, the server unreachable or the connection broken). Only the answer goes to stdout
(with `--json`, one object, also `{"ok": false, "error": {"code", "message"}}` on exit 2);
notes go to stderr. It uses the web chat's own route (`POST /api/chat/stream`), so the run
goes through every gate a chat's does: your agent, the permission mode, approvals,
spending limits, the kill switch and receipts (`backend/headless.py`).

```bash
export MIZAN_URL=https://your-mizan.example
export MIZAN_TOKEN=[REDACTED]            # or MIZAN_API_KEY=[REDACTED]
mizan run "Summarise the open todos in the Billing project" --project <project-id>
mizan run "List the failing tests" --mode plan --json | jq .answer
```

| Option | What it does |
|--------|--------------|
| `--json` | Print one object instead of the text: `ok`, `answer`, `session_id`, `usage`, `error`, `denied` (tools whose approval was answered Deny), `tools` (tools the run started) |
| `--session <id>` | Continue that chat (default: a new chat per run) |
| `--project <id>`, `--agent <id>` | Work in that project, with that agent |
| `--mode plan\|ask\|auto_edits\|auto` | The permission mode (default: the agent's own, else the server's) |
| `--timeout <s>` | Seconds the whole run may take (900); then exit 1 with `error.code` `timeout` |
| `--url` | The server (`MIZAN_URL`, default `http://localhost:8000`) |

No one is there to answer, so an approval the run asks for is answered Deny with that as
the reason, and the agent goes another way or says what it needs. Pick the mode for that:
`plan` only reads; `auto` acts within your rules and still asks (and so is denied) for
what always asks. Several runs can go at once from one shell, each in its own chat.
