# MIZAN API reference

Every route the backend serves, generated from the app (`python scripts/api_reference.py`; do not edit by hand). How to sign in, the chat stream's events and worked examples are in [api-testing.md](api-testing.md). The same routes with every request body are in [openapi.json](openapi.json): import it into Postman, Insomnia or Bruno, set the server URL and a Bearer token or `X-API-Key`.

**Who**: `public` needs nothing; `user` needs a token or API key; `admin` needs an administrator; `user (more for admin)` serves every user and shows an administrator more; `debug mode` follows `MIZAN_DEBUG_MODE` (admins, users or off); `capability URL` is a dev-server preview whose link is the credential. The summaries come from each handler's docstring, or its name when it has none.

518 routes in 87 areas.

Areas: [admin](#admin) · [agent-skills](#agent-skills) · [agents](#agents) · [agui](#agui) · [artifacts](#artifacts) · [auth](#auth) · [automation](#automation) · [azm](#azm) · [bab](#bab) · [byo](#byo) · [calendar](#calendar) · [channels](#channels) · [chat](#chat) · [cognitive](#cognitive) · [compare](#compare) · [connectors](#connectors) · [cookbook](#cookbook) · [daftar](#daftar) · [debug](#debug) · [docs](#docs) · [doctor](#doctor) · [documents](#documents) · [escalations](#escalations) · [events](#events) · [extensibility](#extensibility) · [federation](#federation) · [files](#files) · [gateway](#gateway) · [github](#github) · [harness](#harness) · [health](#health) · [hooks](#hooks) · [imtihan](#imtihan) · [inbox](#inbox) · [integrations](#integrations) · [iqtisad](#iqtisad) · [knowledge](#knowledge) · [learner](#learner) · [mcp](#mcp) · [me](#me) · [media](#media) · [memory](#memory) · [middleware](#middleware) · [models](#models) · [modes](#modes) · [muraqabah](#muraqabah) · [nafs](#nafs) · [needs-you](#needs-you) · [observability](#observability) · [openai](#openai) · [openapi.json](#openapi.json) · [owned](#owned) · [perception](#perception) · [phone](#phone) · [plan](#plan) · [plugins](#plugins) · [preferences](#preferences) · [providers](#providers) · [public](#public) · [qalb](#qalb) · [queue](#queue) · [ruh](#ruh) · [runs](#runs) · [sakk](#sakk) · [sandbox](#sandbox) · [search](#search) · [security](#security) · [settings](#settings) · [shares](#shares) · [shura](#shura) · [skills](#skills) · [standup](#standup) · [status](#status) · [tadbir](#tadbir) · [tadrib](#tadrib) · [tasks](#tasks) · [todos](#todos) · [training](#training) · [upload](#upload) · [v1](#v1) · [verifier](#verifier) · [version](#version) · [voice](#voice) · [websocket](#websocket) · [workspaces](#workspaces) · [writing](#writing) · [yaqin](#yaqin)

## admin

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/admin/account-deletions` | user (more for admin) | What each deleted account's deletion removed, per store: no name, no id, no content. |
| GET | `/api/admin/escalations` | admin | Cases people handed up, oldest first (administrators). |
| GET | `/api/admin/escalations/{case_id}` | admin | One case with what its person let administrators see (administrators). |
| POST | `/api/admin/escalations/{case_id}/answer` | admin | Answer a case once, with advice; for a held action, also deny it (never allow). |
| GET | `/api/admin/held/checks` | admin | Dual control: other people's held actions that need an administrator's decision (``MIZAN_DUAL_CONTROL_TOOLS``), with their exact parameters. |
| POST | `/api/admin/held/{held_id}` | admin | Dual control: an administrator's decision on someone else's held action. It runs once, as its owner, only when the owner has allowed it too. |
| POST | `/api/admin/invites` | admin | One invite code for invite-only sign-up: shown once, kept as a SHA-256, single use, valid for seven days (administrators). |
| GET | `/api/admin/pause` | admin | Waqf: every pause in force (administrators). |
| POST | `/api/admin/pause` | admin | Waqf: pause everything, one person's runs, one agent or every unattended run. Runs stop before their next step; only a person resumes them. |
| POST | `/api/admin/pause/repair` | admin | Replace an unreadable pause list with one pause of everything (audited); resume it once checked. Refused while the list reads fine. |
| DELETE | `/api/admin/pause/{pause_id}` | admin | Lift pause |
| GET | `/api/admin/reviews` | admin | Runs sampled for review (MIZAN_REVIEW_RATE) of people who chose review: on, not judged yet, and the verdicts per agent across them (administrators). |
| GET | `/api/admin/reviews/{owner}/{run_id}` | admin | Review run |
| POST | `/api/admin/reviews/{owner}/{run_id}/verdict` | admin | Review verdict |
| GET | `/api/admin/standup` | admin | Everyone's live runs: status, agent and tool names only, never their words (administrators). |

## agent-skills

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/agent-skills` | user | List skills |
| POST | `/api/agent-skills` | user | Write skill |
| POST | `/api/agent-skills/install` | user | Install skill |
| POST | `/api/agent-skills/upload` | user | Upload skill |
| DELETE | `/api/agent-skills/{name}` | user | Delete skill |
| GET | `/api/agent-skills/{name}` | user | Get skill |
| POST | `/api/agent-skills/{name}/enabled` | user | Toggle skill |
| GET | `/api/agent-skills/{name}/file` | user | Get skill file |
| POST | `/api/agent-skills/{name}/trust` | user | Accept a skill Amanah held, as its content is now (a later change is held again). |

## agents

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/agents` | user (more for admin) | The agents you may use (shared ones and your own; administrators see all) with their Nafs profile and settings; ``detail=false`` gives each in a few fields, and ``limit``/``offset`` page through them. |
| POST | `/api/agents` | user | A new agent: an administrator's is shared with everyone unless ``shared`` is false; anyone else's is their own, seen and changed by them alone. |
| GET | `/api/agents/default` | user | Your default agent: it answers your chats that name none, your Telegram, email and WhatsApp messages and your watchers' tasks (None: Khalifah). |
| PUT | `/api/agents/default` | user | Choose your default agent (one you may use); null goes back to Khalifah. |
| POST | `/api/agents/import` | user | An agent exported with GET /api/agents/{id}/export, made again as yours. Its persona is read by Amanah first: one that tries to override MIZAN's rules, hide something from the user or send their data away is refused. |
| GET | `/api/agents/starters` | user | Starter agents by kind of work, each a mizan-agent/1 export to make yours with POST /api/agents/import (agents/starters.py). |
| DELETE | `/api/agents/{agent_id}` | user | Delete an agent you own (administrators: any); its saved profile goes too. |
| GET | `/api/agents/{agent_id}` | user | One agent you may use, with its settings and the tools its model is offered. |
| PUT | `/api/agents/{agent_id}` | user | Change an agent's name, model, persona or settings (each setting merged on its own; null resets it). Its record (tasks, success, Nafs) is kept. |
| POST | `/api/agents/{agent_id}/clone` | user | A copy of an agent you may use, as your own ("<name> (copy)"). The persona is copied only when you may see it. |
| GET | `/api/agents/{agent_id}/export` | user | The agent as ``mizan-agent/1`` JSON, for POST /api/agents/import here or on another server (no keys, no memory, no record). The persona is included only when you may see it. |
| DELETE | `/api/agents/{agent_id}/model` | user | An agent you own (administrators: any) gives up its own model and uses MIZAN's default model again, moving when the default changes. 400 when no default is ready. |
| POST | `/api/agents/{agent_id}/model` | user | Set the model of an agent you own (administrators: any); others keep theirs. |

## agui

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/agui` | user | One AG-UI 1.0 run with the person's default agent (or ``forwardedProps.agent_id``): the web chat's own turn, its stream as AG-UI events. Actions that need the person are held and returned as the run's interrupts; the next run answers them in ``resume``. |
| POST | `/api/agui/{agent_id}` | user | One AG-UI 1.0 run with this agent (one the person may use), as ``POST /api/agui``. |

## artifacts

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/artifacts/` | user | List artifacts route |
| POST | `/api/artifacts/` | user | Create artifact route |
| GET | `/api/artifacts/{artifact_id}` | user | Get artifact route |
| GET | `/api/artifacts/{artifact_id}/versions` | user | List versions route |
| POST | `/api/artifacts/{artifact_id}/versions` | user | Add version route |

## auth

| Method | Path | Who | What it does |
|---|---|---|---|
| DELETE | `/api/auth/account` | user | Delete your account: your password again, then everything of yours (every store in ``docs/accounts.md``), then the account. Data goes first; when a step fails the account stays, the answer is 503 naming the steps, and asking again finishes. |
| POST | `/api/auth/api-key` | user | Create an API key for the authenticated user |
| DELETE | `/api/auth/email` | user | Remove email |
| POST | `/api/auth/email` | user | Add an address for password reset; it counts once the person opens the link. |
| POST | `/api/auth/email/confirm` | public | Confirm email |
| POST | `/api/auth/forgot` | public | Send a reset link to a confirmed address. The answer is the same for every address. |
| POST | `/api/auth/login` | public | Authenticate and get JWT token |
| POST | `/api/auth/logout` | user | End this token now (it stays revoked across restarts); with ``everywhere``, every token the account was given before now. |
| GET | `/api/auth/me` | user | Who this credential belongs to, its roles, when the token expires, and the server's default permission mode for chats. |
| POST | `/api/auth/password` | user | Change your password; every other session of yours and every API key end, this session continues. |
| POST | `/api/auth/recover` | public | Choose a new password with one of the eight recovery codes; each works once. The answer is the same whether the name exists or not. |
| POST | `/api/auth/recovery-codes` | user | Make a new set of eight codes; the old set stops working. Shown once. |
| POST | `/api/auth/register` | public | Register a new user aged 16 or older (docs/consent.md): chats with an Islamic assistant reveal religious belief, a special category of personal data, and a younger child needs a parent's consent. Eight one-time recovery codes come back once (docs/accounts.md). |
| POST | `/api/auth/reset` | public | Reset password |
| GET | `/api/auth/signup` | public | What the sign-in page needs to draw the right form (public, reads settings only). |

## automation

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/automation/jobs` | user (more for admin) | Your scheduled jobs (administrators: everyone's), each with its owner, a page at a time (oldest first). |
| POST | `/api/automation/jobs` | user | Create a scheduled job; it runs as you, and what needs you is held for you. On one of your projects (``workspace_id``), checked now and at each run, or on a fresh copy of it each run (``fresh_copy``, counted against your project quota). |
| DELETE | `/api/automation/jobs/{job_id}` | user | Remove one of your scheduled jobs |
| PATCH | `/api/automation/jobs/{job_id}` | user | Change or pause one of your jobs. An administrator saving a job that has no owner (made before jobs had owners) becomes its owner. Its project (or a fresh copy of it) is changed only by the job's owner, checked as when the job is saved. |
| DELETE | `/api/automation/jobs/{job_id}/copies` | user | Delete every copy one of your jobs made except the newest, as the Code page deletes a project (its sandbox session stopped first). A copy a run is working in is skipped (``busy``); running it again deletes nothing more. |
| GET | `/api/automation/jobs/{job_id}/copies` | user | The projects one of your fresh-copy jobs made, newest first, and the one that "Delete old copies" keeps (the newest). |
| GET | `/api/automation/jobs/{job_id}/runs` | user | One of your jobs' last runs, newest first: when, how it ended (done, held, failed), its chat, its run record and the agent that ran it (with a note when it was not the one chosen). |
| GET | `/api/automation/webhooks` | admin | Your webhook triggers (administrators: everyone's); secrets are masked |
| POST | `/api/automation/webhooks` | admin | Create a webhook trigger that runs as you. With a secret (yours, or `signed: true` for a new one) it is called at /api/public/webhooks/{id} and accepts only calls signed with it; the secret is in this answer only. |
| DELETE | `/api/automation/webhooks/{webhook_id}` | admin | Remove one of your webhooks |
| PATCH | `/api/automation/webhooks/{webhook_id}` | admin | Change or pause one of your webhooks. An administrator saving one that has no owner becomes its owner. |
| POST | `/api/automation/webhooks/{webhook_id}/trigger` | admin | Run one of your webhooks now, as its owner (a signed one still needs its signature) |

## azm

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/azm/decisions` | user | Your decisions, oldest first, narrowed to one of your chats, projects or agents. |
| POST | `/api/azm/decisions` | user | Record a decision of yours. It is never edited: a changed decision is a new one. |
| DELETE | `/api/azm/decisions/{decision_id}` | user | Forget one of your decisions. |
| GET | `/api/azm/handoff` | user | The hand-off snapshot of one of your chats, projects or agents. |

## bab

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/bab/agents` | user | The agent that answers you in each messaging app (none: your default agent). |
| PUT | `/api/bab/agents/{channel}` | user | Choose the agent that answers you in one messaging app; null goes back to your default agent. Only an agent you may use (shared or your own) can be chosen. The choice is kept under your own id only: no one else's request reads or changes it. |
| GET | `/api/bab/email` | user | Whether MIZAN reads its own mailbox, its address, and whether your address is linked. |
| DELETE | `/api/bab/email/link` | user | Email unlink |
| POST | `/api/bab/email/link` | user | A one-time code (10 minutes): mail "link <code>" to MIZAN from your own address. |
| GET | `/api/bab/push/key` | user | MIZAN's public key for this browser to subscribe with, and its devices. |
| DELETE | `/api/bab/push/subscription` | user | Push unsubscribe |
| POST | `/api/bab/push/subscription` | user | Turn notifications on for this browser (a known push service only). |
| POST | `/api/bab/push/test` | user | Send yourself a test notice on every device you turned notifications on for. |
| GET | `/api/bab/slack` | user | Whether MIZAN runs in a Slack workspace, and whether your Slack account is linked. |
| DELETE | `/api/bab/slack/link` | user | Slack unlink |
| POST | `/api/bab/slack/link` | user | A one-time code (10 minutes): send "link <code>" to the MIZAN app in a Slack DM. |
| GET | `/api/bab/telegram` | user | Whether MIZAN runs a Telegram bot, and whether your account is linked. |
| DELETE | `/api/bab/telegram/link` | user | Telegram unlink |
| POST | `/api/bab/telegram/link` | user | A one-time link (10 minutes) that ties a Telegram account to you. |
| GET | `/api/bab/whatsapp` | user | Whether MIZAN is on WhatsApp, your linked number, and what Meta's terms allow for it: assistant (compelled markets) or ancillary (notices only). |
| DELETE | `/api/bab/whatsapp/link` | user | Whatsapp unlink |
| POST | `/api/bab/whatsapp/link` | user | A one-time code (10 minutes): send "link <code>" to MIZAN's WhatsApp number. |

## byo

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/byo/caps` | user | Get caps |
| PUT | `/api/byo/caps` | user | Put caps |
| POST | `/api/byo/forecast` | user | Forecast |
| GET | `/api/byo/keys` | user | List keys |
| DELETE | `/api/byo/keys/{provider}` | user | Delete key |
| PUT | `/api/byo/keys/{provider}` | user | Put key |
| GET | `/api/byo/usage` | user | List usage |

## calendar

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/calendar/events` | user | Your events of [from, to) (at most 90 days; a date alone is its midnight in ``tz``, else your place's zone), merged from every calendar, with each day's Hijri date and, where you set a place, its prayer times as quiet blocks. |
| DELETE | `/api/calendar/events/{event_id}` | user | Remove an event from MIZAN's own calendar (a feed's events change at their source). |
| GET | `/api/calendar/sources` | user | Your calendars (at most 5): name, host, kind and last read; never the address. |
| POST | `/api/calendar/sources` | user | Add an ICS feed (read-only) or a CalDAV calendar: read once now, kept only if it can be read. The address and the CalDAV password are sealed. |
| DELETE | `/api/calendar/sources/{source_id}` | user | Remove one of your calendars and erase the events read from it. |
| POST | `/api/calendar/sources/{source_id}/refresh` | user | Read one of your calendars again now. |

## channels

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/channels/{name}/start` | admin | Starting an external channel is not available: none runs yet. |
| GET | `/api/channels/{name}/status` | admin | The channel's real state (never 'connected' unless MIZAN runs it). |
| POST | `/api/channels/{name}/stop` | admin | Stop channel |
| POST | `/api/channels/{name}/test` | admin | Test channel |

## chat

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/chat` | user | Chat with an agent |
| GET | `/api/chat/approvals` | user | List chat approvals |
| DELETE | `/api/chat/approvals/{approval_id}` | user | The app that showed an approval gives it up (its own wait ran out, it closed): the run stops waiting and reads it as unanswered, so no approval is left pending. |
| POST | `/api/chat/approvals/{approval_id}` | user | Answer a pending tool approval of one of the caller's own live chats. |
| GET | `/api/chat/capabilities` | user | What a chat of this person's starts with, before it sends anything: the model and permission mode their default agent would use, the modes a request may ask for, and the names of the tools that agent can call (names only; ``mizan_discover_tools`` loads their schemas inside a run). A chat has no project until a request names one. |
| POST | `/api/chat/client-tools/{call_id}` | user | Answer a client_tool_call one of the caller's own live chats sent: once. |
| POST | `/api/chat/elicitations/{elicitation_id}` | user | Answer a connector's pending question in one of the caller's own live chats. |
| GET | `/api/chat/held` | user | Actions your watchers and other unattended runs held for your approval, the ones that expired undecided, and how many wait and since when. |
| POST | `/api/chat/held/{held_id}` | user | Allow or deny one held action. Allowed, it runs exactly once, as it was held, through your own agent and its gates; the result is posted to the chat. |
| GET | `/api/chat/memory/summary` | user | Get conversation memory summary |
| GET | `/api/chat/preferences` | user | Get chat preferences |
| DELETE | `/api/chat/preferences/{key}` | user | Delete chat preference |
| PUT | `/api/chat/preferences/{key}` | user | Set chat preference |
| GET | `/api/chat/sessions/list` | user | The user's chats, newest first; ``limit``/``offset`` page through them and ``next_offset`` is where the next page starts (null at the end). ``q`` keeps the chats whose title or first message holds it (any case; ``%`` and ``_`` are plain characters); a blank ``q`` lists every chat. |
| POST | `/api/chat/stream` | user | One authenticated POST produces one SSE stream; it is never replayed. |
| DELETE | `/api/chat/{session_id}` | user | Delete a chat and everything MIZAN derived from it (Mahw). The answer is a receipt: what was removed from each store, how many checks ran over what is left, and how many traces were found (none, when it worked). |
| GET | `/api/chat/{session_id}` | user | Newest ``limit`` messages; pass ``before=<message id>`` to page further back. ``workspace_id`` is the project the chat is bound to and ``agent_id`` the agent that answers it (null when none, or when that agent is gone or no longer yours). |
| PATCH | `/api/chat/{session_id}` | user | Name one of the user's chats (the chat list shows the title and searches it), bind it to one of their projects so its messages work on that project, or choose the agent that answers its messages that name none. |
| GET | `/api/chat/{session_id}/always` | user | What the user allowed "always" in this chat; each can be revoked. |
| DELETE | `/api/chat/{session_id}/always/{key:path}` | user | Ask again before this tool (or tool action, or kind of command) in this chat, from now on. A command's key may hold a slash. |
| GET | `/api/chat/{session_id}/connectors` | user | The person's connectors and whether each is on in this chat (all on until switched off; ``readable`` false = the saved choices could not be read, so every connector is off here until they choose again). |
| PUT | `/api/chat/{session_id}/connectors` | user | Save the complete set of connectors switched off in this chat (idempotent). Every id must be one of the person's own connectors, else 422 ``unknown_connector``. |
| GET | `/api/chat/{session_id}/run-state` | user | Chat run state |
| POST | `/api/chat/{session_id}/steer` | user | Add words to your run that is working in this chat: it reads them before its next step (priority "next"). 409 when no run of yours works there: send it as a message. |
| POST | `/api/chat/{session_id}/stop` | user | Stop the user's active run in this chat (the Stop button). A dropped connection never does this: the run goes on and saves its answer. |

## cognitive

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/cognitive/route` | user | Route a query to the best Quranic cognitive method. |

## compare

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/compare` | user | Fan one prompt out to N models concurrently; blind labels only. |
| GET | `/api/compare/leaderboard` | user (more for admin) | The models ranked by your blind votes: Bradley–Terry strengths with ties (log π, summing to 0) with 95 % bootstrap intervals, and each model's rounds, wins, losses and ties (docs/compare.md). No prompt or answer text. |
| DELETE | `/api/compare/votes` | user | Delete all your own votes; returns how many. Nobody else's votes change. |
| GET | `/api/compare/votes` | user | Your own votes, newest first: the models in label order, the winner (none for a tie) and when. No prompt or answer text. |
| POST | `/api/compare/{compare_id}/reveal` | user | Reveal the model mapping, with your vote (a label or 'tie') on the first reveal only; optionally run the LLM judge rubric. |

## connectors

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/connectors` | user (more for admin) | List connectors |
| POST | `/api/connectors` | user (more for admin) | Add connector |
| GET | `/api/connectors/oauth/callback` | public | Browser return from an authorization server. |
| GET | `/api/connectors/oauth/client-metadata.json` | public | MIZAN's OAuth client metadata document (CIMD): its URL is MIZAN's client ID at authorization servers that accept client metadata documents. |
| POST | `/api/connectors/oauth/complete` | user | Finish a sign-in this user started: MIZAN exchanges the code and answers once the connector is connected (or why not). |
| GET | `/api/connectors/presets` | user | Curated connectors, each checked against the vendor's own documentation. |
| GET | `/api/connectors/registry` | user | Browse registry |
| DELETE | `/api/connectors/{server_id}` | user | Delete connector |
| GET | `/api/connectors/{server_id}` | user | Get connector |
| PATCH | `/api/connectors/{server_id}` | user (more for admin) | Update connector |
| POST | `/api/connectors/{server_id}/connect` | user | Connect now; OAuth servers return an authorization URL to open in a new window. |
| POST | `/api/connectors/{server_id}/disconnect` | user | Disconnect connector |
| GET | `/api/connectors/{server_id}/logs` | user | The last 200 lines: connections, errors, the server's own log messages and, for a process on the host, what it wrote to stderr. |
| GET | `/api/connectors/{server_id}/oauth/status` | user | For the sign-in window: pending · connected · error (with why). |
| POST | `/api/connectors/{server_id}/openapi/refresh` | user | Read an API connector's document again (from its address, or a new file). Operations whose description, schema or method changed are held until trusted; new ones are offered and ask first; the address the calls go to never moves. |
| GET | `/api/connectors/{server_id}/prompts` | user | Connector prompts |
| POST | `/api/connectors/{server_id}/prompts/get` | user | One prompt filled in with its arguments: ``{description, messages: [{role, text}]}``. |
| GET | `/api/connectors/{server_id}/resources` | user | Connector resources |
| POST | `/api/connectors/{server_id}/signout` | user | Revoke the OAuth tokens where the server allows it, and forget them. |
| POST | `/api/connectors/{server_id}/test` | user | Connect, list the tools and ping: ``{ok, latency_ms, tools, error?}``. |
| POST | `/api/connectors/{server_id}/tools/ack` | user | The person has seen these new tools (their ``new`` mark is cleared). |
| POST | `/api/connectors/{server_id}/tools/policy` | user | allow (default) · ask (a person approves each call, in any mode) · never (not offered). |
| POST | `/api/connectors/{server_id}/tools/trust` | user | Accept a tool Amanah held (it changed, or it instructs the AI), as it is now. |
| POST | `/api/connectors/{server_id}/tools/{tool_name}/trust` | user | Accept a held tool, named in the path (kept for older clients). |

## cookbook

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/cookbook` | admin | This server's memory and GPUs, the engine that judged them (llmfit when installed, else MIZAN's estimate) and the models that fit, best run mode first. Administrators. |
| POST | `/api/cookbook/pull` | admin | Ask the configured Ollama to pull a model, streaming its progress as server-sent events (progress, then done or error). The one thing the Cookbook does beyond showing commands; administrators only, and a Sakk receipt names the tag. |

## daftar

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/daftar` | user | Daftar ledger |
| POST | `/api/daftar` | user | Save a note to remember; it goes to this user's own memory, which their agents recall. |
| GET | `/api/daftar/export` | user | Daftar export |
| POST | `/api/daftar/forget` | user | Forget chosen entries, or everything about a topic (first a preview, then confirm). |
| POST | `/api/daftar/import` | user | Daftar import |
| GET | `/api/daftar/receipts` | user | Receipts of what you asked MIZAN to forget, newest first. |
| DELETE | `/api/daftar/{entry_id}` | user | Forget one entry of your own memory. Another person's entry is a 404, never a silent no-op; the receipt (tombstone) carries no content. |
| PATCH | `/api/daftar/{entry_id}` | user | Daftar edit |

## debug

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/debug/compare` | debug mode (admins by default, `MIZAN_DEBUG_MODE`) | One message to the base model alone and to MIZAN, with MIZAN's full trace and checks. |
| DELETE | `/api/debug/runs` | debug mode (admins by default, `MIZAN_DEBUG_MODE`) | Clear debug runs |
| GET | `/api/debug/runs` | debug mode (admins by default, `MIZAN_DEBUG_MODE`) | Debug runs |
| GET | `/api/debug/runs/{run_id}` | debug mode (admins by default, `MIZAN_DEBUG_MODE`) | Debug run |
| GET | `/api/debug/status` | user (more for admin) | Debug status |

## docs

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/docs` | public | Swagger ui html |

## doctor

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/doctor` | admin | Self-healing diagnostic — check system health and auto-fix issues. "And We send down of the Quran that which is a healing (shifa)" — 17:82 |
| POST | `/api/doctor/fix` | admin | Run doctor with auto-fix enabled. |

## documents

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/documents` | user | Your documents, newest first, with their status and fields. |
| POST | `/api/documents` | user | Keep a PDF, image, CSV or text file and read it into checked invoice fields in the background; the same file again returns its first document (``duplicate``). |
| DELETE | `/api/documents/{doc_id}` | user | Forget a document and its original file. |
| GET | `/api/documents/{doc_id}` | user | One document of yours: its fields, every check with its outcome, and the beginning of the text they were read from. |
| PATCH | `/api/documents/{doc_id}` | user | Correct fields: they are checked again, and stay to review until every check passes. |
| POST | `/api/documents/{doc_id}/confirm` | user | You confirm the fields (with any corrections): the document is valid, and the checks that failed stay listed beside it. |
| GET | `/api/documents/{doc_id}/file` | user | The original file, as a download (never rendered in MIZAN's own origin). |
| POST | `/api/documents/{doc_id}/retry` | user | Read a document that failed again. |

## escalations

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/escalations` | user | The cases you handed to an administrator, and their answers. |
| POST | `/api/escalations` | user | Ask an administrator about one held action, run or chat of yours, with a note. Opening it lets administrators see that one case: the held action's parameters, the run's steps or the chat's latest messages (secrets covered). |
| POST | `/api/escalations/{case_id}/close` | user | Close escalation |

## events

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/events` | admin | List all standard events and registered handlers. |
| GET | `/api/events/history` | admin | Get recent event history. |

## extensibility

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/extensibility` | admin | Overview of all extensibility points in MIZAN. Useful for developers who want to build plugins. |

## federation

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/federation/discover` | admin | Discover agents by capability. |
| POST | `/api/federation/route` | admin | Route a task to the best agent via Federation intelligence. |
| GET | `/api/federation/status` | admin | Get federation network status. |

## files

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/files` | user | Your files, newest first: what your agents made in your chats (artifacts, with their versions) and the documents you saved (Writing). Each names the chat it came from and whether that chat can still be opened; read one through ``GET /api/artifacts/{id}`` or ``GET /api/writing/{id}``. |

## gateway

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/gateway/channels` | admin | Every channel with its real state. |
| GET | `/api/gateway/status` | admin | Get gateway status |

## github

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/github` | user (more for admin) | Which GitHub credentials MIZAN can use for you (never their values). |
| DELETE | `/api/github/token` | user | Github forget token |
| PUT | `/api/github/token` | user | Save your own GitHub token (checked with GitHub first, sealed at rest). MIZAN uses it on the server only, for pull requests you allow. |

## harness

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/harness/profiles` | admin | Every harness profile in the order runs try them, each with its digest. |
| PUT | `/api/harness/profiles` | admin | Replace every profile (the list is the order they are tried in). A file that could not be read is replaced only with ``replace_unreadable``, after it is kept as a dated backup; otherwise 409 ``profiles_unreadable`` and nothing changes. |

## health

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/health` | public | Health for monitoring and Docker: ``status`` for everyone; the version, uptime and each check only for a signed-in administrator. |

## hooks

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/hooks` | admin | List all standard hooks and registered handlers. |

## imtihan

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/imtihan/ab` | admin | Start a harness A/B test in the background: each task under both profiles. |
| GET | `/api/imtihan/ab/estimate` | admin | How many MIZAN runs an A/B test makes and, from the latest run, what it may cost. |
| GET | `/api/imtihan/ab/runs` | admin | Harness A/B tests, newest first (the last 20 are kept). |
| GET | `/api/imtihan/ab/runs/{run_id}` | admin | One harness A/B test: both arms, the pairs, the e-values and the decision. |
| POST | `/api/imtihan/ab/runs/{run_id}/cancel` | admin | Stop a harness A/B test in progress. |
| GET | `/api/imtihan/arc3` | admin | Imtihan arc3 status |
| POST | `/api/imtihan/arc3` | admin | MIZAN's explorer plays one official ARC-AGI-3 game (needs ARC_API_KEY). |
| POST | `/api/imtihan/ibrah` | admin | Turn a failed answer in one of your chats into a regression task of the AGI test (Ibrah): the request before it, your expectation and the failure's kind are appended to ``$MIZAN_DATA_DIR/imtihan/ibrah.jsonl``. 503 when the data folder cannot be written. |
| GET | `/api/imtihan/panel` | admin | The human panel (imtihan/quwa.py): the text items people can answer, and who has. |
| POST | `/api/imtihan/panel` | admin | A panel member's answers (under a pseudonym), scored by the items' own rules. |
| GET | `/api/imtihan/panel/invites` | admin | Every invite link (never its code), whether it is active and how much was answered. |
| POST | `/api/imtihan/panel/invites` | admin | A link one person opens to answer the panel's items with no account. The code is shown once: only its SHA-256 is kept. |
| DELETE | `/api/imtihan/panel/invites/{invite_id}` | admin | Close an invite link; the answers given through it are kept. |
| DELETE | `/api/imtihan/panel/{person}` | admin | Erase every answer a panel member gave. |
| POST | `/api/imtihan/run` | admin | Start the AGI test in the background: every task to the base model and to MIZAN. |
| GET | `/api/imtihan/runs` | admin | Imtihan runs |
| GET | `/api/imtihan/runs/{run_id}` | admin | Imtihan run detail |
| POST | `/api/imtihan/runs/{run_id}/cancel` | admin | Imtihan cancel |
| GET | `/api/imtihan/runs/{run_id}/cohorts` | admin | An AGI-test run's failed rows of MIZAN's arm grouped by what went wrong. |
| DELETE | `/api/imtihan/runs/{run_id}/publish` | admin | Imtihan unpublish |
| POST | `/api/imtihan/runs/{run_id}/publish` | admin | Publish a finished run's aggregate report on the public reliability page. |
| GET | `/api/imtihan/tasks` | admin | Imtihan tasks |

## inbox

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/inbox/accounts` | user | Your mail accounts (never their passwords). |
| POST | `/api/inbox/accounts` | user | Add a mail account (TLS only); saved only after its login worked (≤ 20 s). |
| DELETE | `/api/inbox/accounts/{account_id}` | user | Remove an account with every message, draft, label and reminder it had. |
| POST | `/api/inbox/accounts/{account_id}/refresh` | user | Read the account's newest mail now (read-only; at most 50 per refresh). |
| GET | `/api/inbox/drafts` | user | Your reply drafts, latest first. |
| DELETE | `/api/inbox/drafts/{draft_id}` | user | Delete a draft (a sent one too: the mail itself is on your server). |
| GET | `/api/inbox/drafts/{draft_id}` | user | One of your drafts with its status (draft, sending, sent, failed, uncertain). |
| PATCH | `/api/inbox/drafts/{draft_id}` | user | Edit a draft's subject or words (not once it is sent). |
| POST | `/api/inbox/drafts/{draft_id}/send` | user | Send a draft, once, to the recipient you confirm: only from a signed-in session (an API key, a watcher or a queued task cannot), with a Sakk receipt of digests. |
| GET | `/api/inbox/messages` | user | Your messages, newest first (envelope, snippet and triage; never a body). |
| GET | `/api/inbox/messages/{message_id}` | user | One of your messages as kept (envelope, snippet, triage, summary; never a body). |
| PATCH | `/api/inbox/messages/{message_id}` | user | Your own triage label; MIZAN reads your later mail the same way (if you let it learn). |
| GET | `/api/inbox/messages/{message_id}/body` | user | The message's text, read from your server now and kept nowhere. |
| POST | `/api/inbox/messages/{message_id}/draft` | user | A reply draft by one model call, kept for you to edit; nothing is sent. |
| POST | `/api/inbox/messages/{message_id}/remind` | user | A one-time reminder (a Muraqabah watcher) that names the subject only. |
| POST | `/api/inbox/messages/{message_id}/summary` | user | A short summary by one model call; the mail is fenced as data and no tool is offered. |
| GET | `/api/inbox/settings` | user | Whether MIZAN reads your accounts every 10 minutes (off until you turn it on). |
| PUT | `/api/inbox/settings` | user | Turn reading your accounts every 10 minutes on or off. |

## integrations

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/integrations` | admin | List integrations |
| POST | `/api/integrations` | admin | Add integration |
| DELETE | `/api/integrations/{int_id}` | admin | Delete integration |

## iqtisad

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/iqtisad` | user (more for admin) | What your model calls cost today and this month, against your limits. |
| GET | `/api/iqtisad/all` | admin | This month's model spend for every user (administrators). |
| PUT | `/api/iqtisad/limits` | user (more for admin) | Set your own limits. They can only make your budget smaller: the server's or an administrator's limit still applies when it is lower. |
| PUT | `/api/iqtisad/limits/{owner_id}` | admin | Set one user's limits (administrators). Null for both returns that user to the server's default limits. |

## knowledge

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/knowledge/ingest` | admin | Ingest knowledge from a URL or YouTube video into memory. |
| GET | `/api/knowledge/sources` | admin | List ingested knowledge sources. |
| POST | `/api/knowledge/upload` | admin | Upload a PDF file and ingest its content into memory. |

## learner

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/learner/export` | user | Download the caller's reviewed candidates with model authorship intact. |
| GET | `/api/learner/recent` | user | Get recent learning candidates |
| POST | `/api/learner/review/{interaction_id}` | user | Review learning candidate |
| GET | `/api/learner/stats` | user | Get learning data capture statistics. |

## mcp

| Method | Path | Who | What it does |
|---|---|---|---|
| DELETE | `/api/mcp` | user | MIZAN as an MCP server (Streamable HTTP, stateless): the ``ask_mizan`` tool runs the web chat's own turn for any MCP client signed in with an API key as ``Bearer mzn_…``. |
| GET | `/api/mcp` | user | MIZAN as an MCP server (Streamable HTTP, stateless): the ``ask_mizan`` tool runs the web chat's own turn for any MCP client signed in with an API key as ``Bearer mzn_…``. |
| POST | `/api/mcp` | user | MIZAN as an MCP server (Streamable HTTP, stateless): the ``ask_mizan`` tool runs the web chat's own turn for any MCP client signed in with an API key as ``Bearer mzn_…``. |

## me

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/me/pause` | user | The pauses that stop your runs now: your own, or an administrator's. |
| POST | `/api/me/pause` | user | Pause your own watchers, schedules and other unattended runs until you resume. |
| DELETE | `/api/me/pause/{pause_id}` | user | Resume my unattended |

## media

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/media/{sha}` | user | One of your own images from a chat (Basar); never another user's. |

## memory

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/memory/consolidate` | admin | Consolidate memory |
| GET | `/api/memory/list` | admin | List this user's recent memories without search filtering. |
| POST | `/api/memory/query` | admin | Query memory |
| POST | `/api/memory/store` | admin | Save a note to this user's own memory, which their agents recall. |
| GET | `/api/memory/tadhkir` | admin | The FSRS parameters memory strength is computed with (Tadhkir): FSRS's defaults, or parameters fitted on this memory's own review log while MIZAN rests, with the held-out test that earned them and the latest night's test (``mode``: ``shadow`` reports a passing fit without using it). ``episodes`` pools every person's episodes (no words): whether their strength says which episode is needed (docs/episodic-memory.md, "Before recall"). |

## middleware

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/middleware` | admin | List all registered middleware pipelines. |

## models

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/models` | user | The models a person may pick for a chat: those of providers configured here, from their live lists, with price per million tokens (null when unknown). |

## modes

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/modes` | user | Available agent modes: 'single' (default ReAct path) and 'deep_research'. |
| POST | `/api/modes/deep-research` | user | Run the deep research team. Requires confirmed=true (else 409). |

## muraqabah

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/muraqabah` | user | Your watchers, your place, today's prayer times and quiet windows, and attention used. |
| GET | `/api/muraqabah/notices` | user | Watcher notices |
| POST | `/api/muraqabah/notices/{notice_id}/feedback` | user | Useful or not now: this teaches MIZAN when to interrupt you. |
| PUT | `/api/muraqabah/place` | user | Your place (for prayer times), calculation method, Asr school and attention settings. |
| POST | `/api/muraqabah/watchers` | user | Add watcher |
| DELETE | `/api/muraqabah/watchers/{watcher_id}` | user | Delete watcher |
| PATCH | `/api/muraqabah/watchers/{watcher_id}` | user | Update watcher |
| POST | `/api/muraqabah/watchers/{watcher_id}/run` | user | Run a watcher now; its notice is judged like any other (salah, attention). |
| GET | `/api/muraqabah/watchers/{watcher_id}/runs` | user | One of your watchers' last firings, newest first: when, what came of it (a notice, nothing to say, held for your approval, failed), the notice it left and what became of that notice, and a note when its agent was not the one chosen. |

## nafs

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/nafs/tiers` | admin | Get all 7 Nafs tiers and their permission mappings. |
| GET | `/api/nafs/{agent_id}` | admin | Get 7-level Nafs status for an agent. |
| GET | `/api/nafs/{agent_id}/faculties` | admin | Get al-Insan faculty state for an agent: Hikmah wisdom and principles. |

## needs-you

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/needs-you` | user | Needs you |
| POST | `/api/needs-you/forecast` | user | Pre run forecast |

## observability

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/observability/summary` | user (more for admin) | Observability summary |

## openai

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/openai/v1/chat/completions` | user | OpenAI Chat Completions over the web chat's own turn: the last user message is sent to the chat the conversation maps to (or ``X-Mizan-Chat-Id``); actions that need the person are held, never asked, and named at the end of the answer. |
| GET | `/api/openai/v1/models` | user | The models an OpenAI client may name: ``mizan`` (your default agent) and ``mizan/<agent id>`` for each agent you may use. |

## openapi.json

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/openapi.json` | public | Openapi |

## owned

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/owned/chat` | user | Owned chat |
| POST | `/api/owned/context/resolve` | user | Owned context |
| GET | `/api/owned/export` | admin | Owned export |
| GET | `/api/owned/learning` | admin | Owned learning status |
| POST | `/api/owned/learning/rollback` | admin | Owned learning rollback |
| POST | `/api/owned/learning/run` | admin | Owned learning run |
| GET | `/api/owned/research/search` | admin | Owned research search |
| POST | `/api/owned/retract` | admin | Owned retract |
| GET | `/api/owned/reviews` | admin | Owned reviews |
| POST | `/api/owned/reviews/{proposal_id}` | admin | Owned review |
| POST | `/api/owned/support` | admin | Owned support |

## perception

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/perception/analyze` | admin | Analyze multimodal input through the QCA perception pipeline. |

## phone

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/phone` | user | Whether texts and calls are set up, your linked phone, the name your texts carry, today's count and prices. |
| PATCH | `/api/phone` | user | Set the name your texts are signed with and your calls say they are for. |
| GET | `/api/phone/calls` | user | Calls MIZAN placed for you, newest first: the words, the most admitted and the cost. |
| GET | `/api/phone/calls/{call_id}` | user | One of your calls with the callee's spoken answers as text (another's: 404). |
| GET | `/api/phone/contacts` | user | Your contacts: names you may say in a chat to text or call them. |
| POST | `/api/phone/contacts` | user | Add a contact you typed (premium-rate and emergency numbers are refused). |
| DELETE | `/api/phone/contacts/{contact_id}` | user | Remove one of your contacts. |
| DELETE | `/api/phone/link` | user | Unlink your phone: texts from it are no longer read as yours. |
| POST | `/api/phone/link` | user | Text a 6-digit code to your phone (charged as one text); it works for 10 minutes. |
| POST | `/api/phone/link/confirm` | user | Link your phone with the code it received (five wrong codes end that code). |
| GET | `/api/phone/texts` | user | Texts MIZAN sent for you (codes show no code), newest first, each with its cost. |

## plan

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/plan` | admin | Decompose a complex goal into sub-tasks using TafakkurPlanner |
| GET | `/api/plan/{plan_id}` | admin | Get status of a plan |
| POST | `/api/plan/{plan_id}/execute` | admin | Execute a previously created plan |

## plugins

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/plugins` | admin | List all discovered plugins with their status. |
| GET | `/api/plugins/tools` | admin | List all tools provided by loaded plugins. |
| POST | `/api/plugins/{name}/load` | admin | Load (activate) a plugin. |
| POST | `/api/plugins/{name}/reload` | admin | Reload a plugin (unload + load). |
| POST | `/api/plugins/{name}/unload` | admin | Unload (deactivate) a plugin. |

## preferences

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/preferences` | user (more for admin) | Saved preferences. An administrator reads them all; anyone else only the keys that are theirs (their default agent), decided from who is signed in. |
| POST | `/api/preferences` | admin | Save one or more preferences. Body: {"key": "value", ...} |

## providers

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/providers` | user (more for admin) | List all LLM providers with their status, models, and configuration. Inspired by OpenClaw's multi-provider architecture. A local server's address (``base_url``) is the server's network and shown to administrators only. |
| POST | `/api/providers/switch` | admin | Switch the default LLM provider and model: every agent that follows the default moves; an agent given its own provider and model keeps them. Persists choice to database so it survives restarts. |
| GET | `/api/providers/{provider_name}/health` | user (more for admin) | Health check for a specific provider. Verifies API keys are valid and the provider is reachable. Anyone who is not an administrator reads only whether it is healthy: the rest (the account's spend and limit, a failure's text, an endpoint) is the server's. |
| GET | `/api/providers/{provider_name}/models` | user | List available models for a specific provider. For OpenRouter: fetches the live catalog with search/filter/pagination. For Ollama: fetches locally installed models. |

## public

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/public/panel/{code}` | public | The items an invited person answers, and which they already have (no verdicts). |
| POST | `/api/public/panel/{code}` | public | An invited person's answers: scored by the items' own rules and kept. The first answer to an item is final and no verdict is returned. |
| GET | `/api/public/reliability` | public | MIZAN's published AGI-test results (aggregates only) and its signed Sakk roots. |
| GET | `/api/public/reliability/{run_id}` | public | Public reliability run |
| GET | `/api/public/sakk` | public | MIZAN's receipt-signing public key and its recent signed daily roots. |
| GET | `/api/public/share/{code}` | public | A shared snapshot, read with no account. Each answered request counts one view. |
| GET | `/api/public/share/{code}/file` | public | A shared file as a download with its name. Text is sent as plain text, so a shared page or script never runs on MIZAN's own address. |
| GET | `/api/public/share/{code}/images/{sha}` | public | An image a shared snapshot shows, only through its code; no other image. A live code's pictures have their own budget (``store.PictureBudget``), so a page of them loads whole; a wrong code counts against the address's public bucket. |
| POST | `/api/public/twilio/sms` | public | Twilio's webhook for a text to MIZAN's number: read only when Twilio signed it for MIZAN's public address with the account's token (docs/phone.md). |
| POST | `/api/public/twilio/voice/{ref}` | public | Twilio asks what a call MIZAN placed says: first that an AI assistant is calling for the person and nothing is recorded, then the script and the first question. |
| POST | `/api/public/twilio/voice/{ref}/answer/{step}` | public | The callee's spoken answer to one question, as Twilio's words: kept, then the next question (or thanks and goodbye). |
| POST | `/api/public/twilio/voice/{ref}/status` | public | Twilio's report of a call's state; when it ends, its cost is settled once. |
| POST | `/api/public/webhooks/{webhook_id}` | public | A webhook call from outside (GitHub, a CI, a form): accepted only when the raw body is signed with the webhook's secret (`X-Mizan-Signature` or GitHub's `X-Hub-Signature-256`, `sha256=<hex HMAC-SHA256>`); runs as its owner, after the answer. |
| GET | `/api/public/whatsapp` | public | Meta's webhook subscription check (hub.mode, hub.verify_token, hub.challenge). |
| POST | `/api/public/whatsapp` | public | Meta's webhook: accepted only when signed with the app secret. |

## qalb

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/qalb/analyze` | user (more for admin) | Analyze emotional state from a message. |
| GET | `/api/qalb/trend/{user_id}` | user (more for admin) | Get emotional trend for a user. |

## queue

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/queue/status` | admin | Get overall queue status with counts and worker state. |
| GET | `/api/queue/tasks` | admin | List tasks in the queue, optionally filtered by status. |
| POST | `/api/queue/tasks` | admin | Add a task to the priority queue (on one of your projects, or a fresh copy). |
| DELETE | `/api/queue/tasks/{task_id}` | admin | Cancel a pending queued task. |
| GET | `/api/queue/tasks/{task_id}` | admin | Get status and details of a specific queued task. |

## ruh

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/ruh/architecture` | user | Get model architecture info and parameter counts. |
| GET | `/api/ruh/checkpoints` | user | List available model checkpoints with metadata. |
| GET | `/api/ruh/data-stats` | user | Get training data composition and statistics. |
| POST | `/api/ruh/generate` | user | Generate text with the Rūḥ Model. |
| GET | `/api/ruh/status` | user (more for admin) | Get Rūḥ Model availability and configuration. The chat models are those of the agents the caller may see; the checkpoint's path is shown to administrators only. |
| POST | `/api/ruh/tasrif-demo` | user | Apply tasrif morphophonemic operators to articulatory feature vectors. |
| POST | `/api/ruh/tokenize` | user | Tokenize text using the Bayān tokenizer and return analysis. |
| GET | `/api/ruh/{agent_id}` | user | Get Ruh energy state for an agent you may use. |

## runs

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/runs` | user | Katib: your recent runs, each with its steps kept to replay and judge. |
| GET | `/api/runs/cohorts` | user | Your failed runs of the last ``days`` days grouped by what went wrong, the largest group first, with up to five example runs each. Deterministic, no model. |
| POST | `/api/runs/cohorts/analyze` | admin | Administrators: the top failure cohorts (of your own runs, or of an AGI-test run) read by one model call each, answered as proposals. A report only: nothing is applied or written, and the audit log keeps one event with counts, no text. |
| GET | `/api/runs/{run_id}` | user | One of your runs step by step, and whether its chain of steps still holds. |
| POST | `/api/runs/{run_id}/rerun` | debug mode (admins by default, `MIZAN_DEBUG_MODE`) | Send one of your runs again through the harness as it is now, with no side effects: each tool call is answered from the run's record (each result once), a call the record does not hold never runs, and nothing is saved, learned or received. Model calls are real and charged to you. Open as debug mode is (MIZAN_DEBUG_MODE), within your chat message limit, and bounded by the chat's run clock. |
| POST | `/api/runs/{run_id}/verdict` | user | Mark one of your runs sound or flawed; a flawed one teaches MIZAN (Islah). |

## sakk

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/sakk` | user | Your action receipts, newest first: tool, outcome, time and chain hash. |
| GET | `/api/sakk/export` | user | Your chain, your digest key and MIZAN's signed proof, to check anywhere with scripts/verify_sakk.py. |
| GET | `/api/sakk/verify` | user | Recompute your whole chain and say whether every receipt still holds. |
| GET | `/api/sakk/verify/all` | admin | Sakk verify all |

## sandbox

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/sandbox/run` | admin | Execute code in an isolated sandbox. Auth applied at mount time. |
| GET | `/api/sandbox/status` | user | Report which sandbox provider (if any) is available. |

## search

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/search/citations` | user | Search citations |

## security

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/security/audit` | admin | View security audit log (admin only) |
| GET | `/api/security/permissions` | admin | View agent permissions |

## settings

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/settings` | admin | Get all settings (secrets masked) |
| POST | `/api/settings` | admin | Update a setting (API key, config value, etc.) |
| GET | `/api/settings/runtime` | admin | Every operator setting with its current value (secrets are never returned). |
| PUT | `/api/settings/runtime` | admin | Runtime settings update |

## shares

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/shares` | user | Your links, newest first, with views and expiry; never their codes. |
| POST | `/api/shares` | user | A new read-only link. ``code`` is returned this once and kept only as its SHA-256: a lost link is revoked and made again. |
| POST | `/api/shares/preview` | user | What a link made now would show, exactly as a reader sees it. Nothing is kept. |
| DELETE | `/api/shares/{share_id}` | user | Turn a link off for good: its snapshot and code are deleted. |
| PATCH | `/api/shares/{share_id}` | user | A new snapshot of the same chat, answer or file for the same link, and/or a new expiry counted from now. Another person's link is 404. |

## shura

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/shura` | admin | Multi-agent Shura consultation |

## skills

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/skills` | user | List all available skills |
| GET | `/api/skills/drafts` | user | List skill drafts |
| POST | `/api/skills/drafts` | user | A draft skill from one of the caller's finished runs (its Katib record). |
| DELETE | `/api/skills/drafts/{draft_id}` | user | Delete skill draft |
| GET | `/api/skills/drafts/{draft_id}` | user | Get skill draft |
| PATCH | `/api/skills/drafts/{draft_id}` | user | The caller's edits: name, description, when to use it, inputs (rename, label, remove) and steps (remove; a step that changes something always asks first). |
| POST | `/api/skills/drafts/{draft_id}/save` | user | Write the draft as the caller's skill. One Amanah finds an instruction in waits for their Trust, as any such skill does. |
| POST | `/api/skills/execute` | admin | Execute a skill action — routes to the appropriate built-in skill |
| POST | `/api/skills/install` | admin | Install a skill |
| POST | `/api/skills/recordings` | user | A draft skill from browser steps the caller's paired device recorded: a field names its parameter, never what was typed (a ``value`` is refused, 422). |
| POST | `/api/skills/uninstall` | admin | Uninstall a skill |

## standup

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/standup` | user | Standup: your agents' runs live (needs you, blocked, waiting, working, stalled, done; sub-agents under their callers) and your runs of the last 12 hours. |
| POST | `/api/standup/external` | user | Your computer's Claude Code and Codex sessions, sent by scripts/standup_reporter.py: statuses, tool names and timings (no prompts, answers or files), shown on your Standup for two minutes after the last report. |

## status

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/status` | admin | Full system status - Mizan dashboard; ``detail=false`` lists each agent in a few fields. |

## tadbir

| Method | Path | Who | What it does |
|---|---|---|---|
| DELETE | `/api/tadbir/answers` | user | Forget every answer MIZAN kept to give you again without the model (Talaqqi). |
| GET | `/api/tadbir/audit` | admin | Tadqiq (admin): the blinded audit of answers MIZAN gave with no model call. Per family: audits, agreements and disagreements with the teacher, the disagreement rate with a Wilson 95 % interval, spend, and the disagreement monitor (its e-value, threshold and alarm). Counts only; no content (docs/tadqiq.md). |
| GET | `/api/tadbir/harness` | admin | Lisan's instruction versions (Tajdid) and the models chosen for code work (Wazn), admin. |
| DELETE | `/api/tadbir/harness/{task}` | admin | Return one kind of work to MIZAN's built-in instruction (admin). |
| GET | `/api/tadbir/learning` | user | What MIZAN learned from its own verified work: who does which work, and your wording. |
| GET | `/api/tadbir/learning/live` | user (more for admin) | What MIZAN learned from your work since ``after``, as it happens (Sijill). Administrators also see the notes meant for every administrator (an audit alarm, docs/tadqiq.md). |
| DELETE | `/api/tadbir/learning/wording` | user | Forget the wording MIZAN learned from this user's requests. |
| DELETE | `/api/tadbir/lessons` | user | Forget repair lessons |
| GET | `/api/tadbir/lessons` | user | Lessons MIZAN kept from its own verified repairs of your code (Tajriba). |
| POST | `/api/tadbir/muhasaba` | admin | Run MIZAN's self-review now (admin): re-check recent unverified answers. |
| DELETE | `/api/tadbir/programs` | user | Forget programs |
| GET | `/api/tadbir/programs` | user | The programs MIZAN verified for you and re-runs instead of asking the model (Hifz). |
| GET | `/api/tadbir/talim` | admin | Ta'lim (admin): what MIZAN can be taught, and every batch so far. |
| POST | `/api/tadbir/talim` | admin | Teach a batch of examples; kept only if it does not make MIZAN worse at what it already knew (leave-one-out before and after, paired bootstrap). |
| POST | `/api/tadbir/talim/import` | admin | Teach from a Hugging Face dataset split (read through the dataset viewer). |
| DELETE | `/api/tadbir/talim/{batch}` | admin | Talim undo |
| GET | `/api/tadbir/teacher-calls` | user (more for admin) | How often MIZAN answered with no hosted-model call, the goal's measure: the share overall, per day and per (family, language), each with a Wilson 95 % interval, and which Lisan tasks still called the model (docs/teacher-calls.md). Counts and shares only; no message content. |

## tadrib

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/tadrib` | admin | Tadrib (admin): MIZAN's own reader learning each consented message while it works: lessons learned, held out and turned down, the prequential log-loss of the fast and the slow copy, the safety check, seconds per lesson. Counts only; no words (docs/tadrib.md). |
| GET | `/api/tadrib/lessons` | user | Your lessons: the words of yours MIZAN's own reader learned or holds out as test, newest first (docs/tadrib.md). |
| DELETE | `/api/tadrib/lessons/{digest}` | user | Take one of your lessons back: it is deleted, and every version of the reader that learned it is dropped (the fast copy is rebuilt without it). |
| POST | `/api/tadrib/reader` | admin | Install (admin) a reader version trained and gated elsewhere as the base and current version: its weights and report are read from Hugging Face on the server (the owner's token), the weights must have the SHA-256 given and have been trained on this server's seeds, and the gate's fit is kept. ``MIZAN_RUH_READER`` is not changed: in ``shadow`` the reader is read and logged and never decides (docs/ruh-reader.md, "Installing a version on a server"). |

## tasks

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/tasks` | admin | Execute a task - single or parallel |
| GET | `/api/tasks/history` | admin | Get task history |

## todos

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/todos` | user | Your to-dos: open ones first, then by due date (none last). |
| POST | `/api/todos` | user | Add a to-do. ``due`` is a date or a time with its offset; ``remind`` makes a Muraqabah reminder holding only the title (09:00 your time for a date). |
| DELETE | `/api/todos/{todo_id}` | user | Delete a to-do of yours and its reminder. |
| PATCH | `/api/todos/{todo_id}` | user | Change a to-do of yours; send ``due: null`` to clear its due date. |

## training

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/training/history` | admin | Get history of past training runs. |
| POST | `/api/training/start` | admin | Start a Rūḥ Model training run. |
| GET | `/api/training/status` | admin | Get current Rūḥ Model training status. |
| POST | `/api/training/stop` | admin | Stop the currently running training. |

## upload

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/upload` | user | Accept file uploads (PDF, images, docs) for processing. |

## v1

| Method | Path | Who | What it does |
|---|---|---|---|
| POST | `/api/v1/analyze` | user | Analyze text into per-token morphology (deterministic, rule-based). |
| GET | `/api/v1/analyze/health` | user | Probe backend capabilities (tables loaded? model available?). |
| POST | `/api/v1/disambiguate` | user | Disambiguate word |
| POST | `/api/v1/embed` | user | POST /v1/embed — body ``{"texts": [...], "dims": 256}``. |
| POST | `/api/v1/normalize` | user | Normalize |
| POST | `/api/v1/q28-features` | public | Extract Q28 articulatory features for any text. |
| POST | `/api/v1/qwen3/chat` | user | Qwen3 chat |
| POST | `/api/v1/qwen3/chat/stream` | user | Qwen3 chat stream |
| POST | `/api/v1/qwen3/disambiguate` | user | Same deterministic pipeline as /v1/disambiguate, then Qwen3 reranks. |
| POST | `/api/v1/qwen3/grounded-analysis` | user | Qwen3 grounded analysis |
| POST | `/api/v1/qwen3/grounded-qa` | user | Qwen3 grounded qa |
| GET | `/api/v1/qwen3/health` | user (more for admin) | Whether the Qwen3 endpoint is on, configured and (probed) up. |
| POST | `/api/v1/reader/build` | user | Build |
| GET | `/api/v1/reader/lookup` | user | Lookup |
| POST | `/api/v1/root-analyze` | public | Root, pattern (wazn), part of speech and meaning of each Arabic word, from the Quranic Arabic Corpus (the analyzer the chat uses too). |
| POST | `/api/v1/screen` | user | POST /v1/screen — body ``{"text": ..., "doc_type": ...}``. |
| POST | `/api/v1/tajwid/analyze` | user | Annotate Arabic text with tajwīd rules (Ḥafṣ ʿan ʿĀṣim). |
| GET | `/api/v1/tajwid/rules` | user | Return the tajwīd rule catalog with classical sources. |
| POST | `/api/v1/tokenize` | public | Tokenize text into (root_id, pattern_id) tuples. |

## verifier

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/verifier/claims/{claim_id}` | user (more for admin) | Get claim |
| POST | `/api/verifier/demo/run` | user | Demo run |
| GET | `/api/verifier/runs/{run_id}/checkpoints` | user | List run checkpoints |
| GET | `/api/verifier/runs/{run_id}/export` | user | Portable provenance bundle (Loop 10): claims/evidence/verdicts/ checkpoints/chain_head, verifiable offline by scripts/verify_bundle.py. |
| GET | `/api/verifier/runs/{run_id}/verify` | user | Verify run chain |

## version

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/version` | admin | Version info and update check. git runs in a worker thread: a slow ``git fetch`` (up to 10 s) must not stall every other request. |

## voice

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/voice` | user | Whether this server can turn speech into text, and today's allowance left. |
| POST | `/api/voice/transcribe` | user | A short voice recording as text for the composer (Sama'). The audio is heard on this server and kept nowhere; the person reads the words and sends them. |
| POST | `/api/voice/tts` | user (more for admin) | Synthesise |
| GET | `/api/voice/tts/voices` | user | Voices |

## websocket

| Method | Path | Who | What it does |
|---|---|---|---|
| WEBSOCKET | `/ws/workspaces/{workspace_id}/terminal` | user (token in the URL) | Relay an interactive shell in the session; bytes both ways, resize as JSON text. |
| WEBSOCKET | `/ws/{client_id}` | user (token in the URL) | Websocket endpoint |

## workspaces

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/workspaces` | user (more for admin) | List workspaces |
| POST | `/api/workspaces` | user | Create workspace |
| GET | `/api/workspaces/hardware` | user (more for admin) | Hardware |
| GET | `/api/workspaces/preview/{cap}/{port}` | capability URL | Preview root |
| DELETE | `/api/workspaces/preview/{cap}/{port}/{path:path}` | capability URL | Preview |
| GET | `/api/workspaces/preview/{cap}/{port}/{path:path}` | capability URL | Preview |
| PATCH | `/api/workspaces/preview/{cap}/{port}/{path:path}` | capability URL | Preview |
| POST | `/api/workspaces/preview/{cap}/{port}/{path:path}` | capability URL | Preview |
| PUT | `/api/workspaces/preview/{cap}/{port}/{path:path}` | capability URL | Preview |
| DELETE | `/api/workspaces/{workspace_id}` | user | Delete a whole project, its checkpoints and its sandbox session. |
| PATCH | `/api/workspaces/{workspace_id}` | user | Rename a project, set its goal (Niyyah: each run's work is read against it), its protected paths (a change the agent makes to one of them asks the person in every permission mode) or its rules (allow / ask / deny a tool for matching commands or paths; deny holds in every mode) (docs/coding-workspaces.md). |
| POST | `/api/workspaces/{workspace_id}/artifact` | user | Artifact |
| POST | `/api/workspaces/{workspace_id}/checkpoint` | user | Checkpoint |
| GET | `/api/workspaces/{workspace_id}/checkpoints` | user | The project's checkpoints and its ForgeKit verification (stale once files change). |
| GET | `/api/workspaces/{workspace_id}/checkpoints/{checkpoint_id}/file` | user | One file as it was in a checkpoint. |
| POST | `/api/workspaces/{workspace_id}/checkpoints/{checkpoint_id}/restore` | user | Bring files back to a checkpoint (all, or ``paths``); the current state is saved first. |
| GET | `/api/workspaces/{workspace_id}/diff` | user | Diff |
| POST | `/api/workspaces/{workspace_id}/directory` | user | Create directory |
| GET | `/api/workspaces/{workspace_id}/export.zip` | user | The project's files (not git's folder) as a zip. |
| DELETE | `/api/workspaces/{workspace_id}/file` | user | Delete file |
| GET | `/api/workspaces/{workspace_id}/file` | user | Read file |
| PUT | `/api/workspaces/{workspace_id}/file` | user | Write file |
| GET | `/api/workspaces/{workspace_id}/files` | user | The project's text files in one response (for browser previews), bounded. |
| GET | `/api/workspaces/{workspace_id}/github/changes` | user | The files a pull request from this project would add, change or delete. |
| POST | `/api/workspaces/{workspace_id}/github/import` | user (more for admin) | Replace the project's files with its repository's base branch (a checkpoint is taken first, so it can be restored) and remember the base for pull requests. |
| POST | `/api/workspaces/{workspace_id}/rename` | user | Rename file |
| POST | `/api/workspaces/{workspace_id}/rules/test` | user | Would this call be allowed, asked or denied by rule (deny > ask > allow), or is it left to the permission mode? The server's own ``rule_effect``, so the answer is the one a run would get. |
| POST | `/api/workspaces/{workspace_id}/run` | user | Execute project |
| DELETE | `/api/workspaces/{workspace_id}/session` | user | Session stop |
| GET | `/api/workspaces/{workspace_id}/session` | user | Session status |
| POST | `/api/workspaces/{workspace_id}/session` | user | Session start |
| POST | `/api/workspaces/{workspace_id}/session/exec` | user | Session exec |
| POST | `/api/workspaces/{workspace_id}/session/services` | user | Service start |
| DELETE | `/api/workspaces/{workspace_id}/session/services/{port}` | user | Service stop |
| GET | `/api/workspaces/{workspace_id}/session/services/{port}/logs` | user | Service logs |
| POST | `/api/workspaces/{workspace_id}/session/sync` | user | Session sync |
| GET | `/api/workspaces/{workspace_id}/settings/history` | user | The project's settings changes, newest first, from the person's own receipts: which fields changed and when, never their values. |
| GET | `/api/workspaces/{workspace_id}/tree` | user | Tree |

## writing

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/writing` | user | Your documents, last changed first: id, title and when each was changed. |
| POST | `/api/writing` | user | Make a new document (Markdown, 1 MB at most; 500 documents a person). |
| POST | `/api/writing/from-chat` | user | Save one of MIZAN's answers in your own chat as a new document: its words, the sources its research read, the sources asked about its claims, Sidq's checks and each claim's Isnad grade. |
| POST | `/api/writing/insert/quran` | user | An ayah to insert into a document, quoted exactly from MIZAN's Quran source with its reference and translation. No model is asked. |
| DELETE | `/api/writing/{doc_id}` | user | Delete a document and its versions. |
| GET | `/api/writing/{doc_id}` | user | One of your documents with its Markdown. |
| PATCH | `/api/writing/{doc_id}` | user | Save a document's title or text. ``If-Match`` must hold the ``updated`` you read: when the document changed since, nothing is saved (409 ``edited_elsewhere``). |
| POST | `/api/writing/{doc_id}/assist` | user | A suggestion for the selected passage of your document: continue, rewrite, shorten or explain it (one model call, its words checked by Amanah and Sidq), or cite (MIZAN's sources, no model). The document itself is never changed. |
| GET | `/api/writing/{doc_id}/export` | user | Download a document: its Markdown as stored, or HTML from it with every script, style, event attribute and non-web link removed. |
| GET | `/api/writing/{doc_id}/versions` | user | A document's earlier texts, newest first (the last 50). |
| POST | `/api/writing/{doc_id}/versions/{version_id}/restore` | user | Make an earlier text the document's text again; the current text is kept as a version first. |

## yaqin

| Method | Path | Who | What it does |
|---|---|---|---|
| GET | `/api/yaqin/stats` | user | Get Yaqin engine statistics. |
| POST | `/api/yaqin/tag` | user | Tag a piece of knowledge with its Yaqin certainty level. |

