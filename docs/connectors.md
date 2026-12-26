# Connectors (MCP servers)

Every signed-in user can connect Model Context Protocol servers. A connected
server's tools become agent tools named `mcp__<server>__<tool>`. They pass the
same Fitrah, Izn approval and provenance checks as built-in tools. MIZAN uses
the official `mcp` Python SDK (2.x) and speaks the 2026-07-28 protocol, falling
back to the initialize handshake for older servers.

## Adding a server

Open **Connectors** in the sidebar (`/connectors`, which `/settings/connectors` still reaches; `?add=1` opens the add
panel, which the chat's connector menu links to). One search box, **Search your
connectors and apps**, covers your own connectors, the presets ("Apps you can
add", each marked **Added** when you have one) and the MCP Registry (asked once
you stop typing, from two letters); **Set up** on a result opens the form filled
in. Each of your connectors says in plain words what it lets MIZAN do: which
tools look things up (run when needed), which change something (asked first),
which are held until you trust them, and when none is usable now. You can:

- **Pick a preset** (`GET /api/connectors/presets`): curated servers whose URL
  was checked against the vendor's own documentation (below).
- **Browse** the official MCP Registry (`registry.modelcontextprotocol.io`,
  API `v0.1` with `v0` as fallback, cached for 1 hour). Only entries the
  registry lists as `active` are shown (deprecated and deleted versions are left
  out). An entry is marked **official** when its verified namespace owns the
  host it reaches or its website (`com.notion/…` → `mcp.notion.com`): the
  publisher runs that service. A GitHub namespace (`io.github.<owner>/…`)
  proves only who published it, so it is never marked. Each package carries a ready `install`: the
  command, arguments and environment variables to add it as a local server
  (`npm` → `npx -y name@version …`, `pypi` → `uvx name==version …`, `oci` →
  `docker run -i --rm image:tag …`; other registries say `supported: false`).
- **Add remote** with an `https://` URL:
  - transport `http` (Streamable HTTP, the current one) or `sse` (the older
    HTTP+SSE transport some servers still offer);
  - an `Authorization` header for servers that take a token or API key;
  - no header for OAuth servers (see OAuth below).
- **Add local** with a command, arguments and environment (stdio). See *Local
  (stdio) servers* below.
- **Outside agent (AG-UI)**, transport `agui`: an agent that speaks AG-UI 1.0 at an
  `https://` address, signed in with headers (no OAuth). It gives MIZAN's agents one
  tool, `mcp__<name>__run`, that asks before each call by default. See
  `docs/agui.md#mizan-as-a-client-outside-ag-ui-agents`.
- **API (OpenAPI)**, transport `openapi`: any HTTP API described by an OpenAPI
  3.0 or 3.1 document, from its address or a file. Each operation becomes a tool.
  See *APIs from an OpenAPI document* below.

Then press **Connect**. The tool list appears; each tool has a policy (below).

### Presets

Each URL is the one the vendor documents for its own server (`docs_url`), checked
on the date in `checked`. For OAuth, **registration** says how MIZAN becomes the
vendor's client, read from the vendor's `/.well-known/oauth-authorization-server`
and its documentation: **signs in by itself** (`dcr`, dynamic client
registration, or `cimd`, MIZAN's client metadata document, which needs MIZAN on
https) or **needs a client you make first** (`client`: the vendor registers no
outside client, so the person creates one as the preset's `client_setup` says,
with the `scopes` it lists and this MIZAN's sign-in return address,
`<MIZAN's address>/api/connectors/oauth/callback`, shown in the form, then enters
its client ID and secret).

| Preset | Transport | URL or command | Sign-in | Checked |
|--------|-----------|----------------|---------|---------|
| GitHub | http | `https://api.githubcopilot.com/mcp/` | personal access token, sent as a bearer token in the `Authorization` header; GitHub's own sign-in needs an OAuth app registered for MIZAN | 28 Nov 2026 |
| Notion | http | `https://mcp.notion.com/mcp` | OAuth, signs in by itself | 11 Dec 2026 |
| Linear | http | `https://mcp.linear.app/mcp` | OAuth, signs in by itself | 11 Dec 2026 |
| Atlassian (Jira, Confluence) | http | `https://mcp.atlassian.com/v2/mcp` | OAuth, signs in by itself | 11 Dec 2026 |
| Sentry | http | `https://mcp.sentry.dev/mcp` | OAuth, signs in by itself | 11 Dec 2026 |
| Stripe | http | `https://mcp.stripe.com` | OAuth, signs in by itself (or an agent API key as a header) | 11 Dec 2026 |
| Zapier | http | `https://mcp.zapier.com/api/v1/connect` | OAuth, signs in by itself | 11 Dec 2026 |
| Gmail | http | `https://gmailmcp.googleapis.com/mcp/v1` | OAuth, needs a client you make first (Google Cloud) | 11 Dec 2026 |
| Google Calendar | http | `https://calendarmcp.googleapis.com/mcp/v1` | OAuth, needs a client you make first (Google Cloud) | 11 Dec 2026 |
| Google Drive | http | `https://drivemcp.googleapis.com/mcp/v1` | OAuth, needs a client you make first (Google Cloud) | 11 Dec 2026 |
| Slack | http | `https://mcp.slack.com/mcp` | OAuth, needs a client you make first (an internal Slack app) | 11 Dec 2026 |
| Asana | http | `https://mcp.asana.com/v2/mcp` | OAuth, needs a client you make first | 11 Dec 2026 |
| Canva | http | `https://api.canva.com/connect/v1/mcp` | OAuth, needs a client you make first | 11 Dec 2026 |
| HubSpot | http | `https://mcp.hubspot.com` | OAuth, needs a client you make first | 11 Dec 2026 |
| Box | http | `https://mcp.box.com` | OAuth, needs a client you make first | 11 Dec 2026 |
| Dropbox | http | `https://mcp.dropbox.com/mcp` | OAuth, needs a client you make first | 11 Dec 2026 |
| Hugging Face | http | `https://huggingface.co/mcp` | access token, sent as a bearer token in the `Authorization` header | 28 Nov 2026 |
| Cloudflare documentation | http | `https://docs.mcp.cloudflare.com/mcp` | none | 28 Nov 2026 |
| Vercel | http | `https://mcp.vercel.com` | OAuth, with MIZAN's client metadata document (needs MIZAN on https) | 28 Nov 2026 |
| Files (sandbox) | stdio | `npx -y @modelcontextprotocol/server-filesystem /workspace` | none | 28 Nov 2026 |
| Fetch web pages | stdio | `uvx mcp-server-fetch` | none | 28 Nov 2026 |
| ForgeKit cortex (sandbox) | stdio | `forge cortex-mcp` | none | 28 Nov 2026 |

Left out on 11 Dec 2026 rather than pointed at another host: Microsoft 365 and
Outlook (only tenant-specific preview addresses, no one server to name) and
Instagram (Meta publishes servers for Ads, developer tools and WhatsApp only).
Any of them, or any other server, can still be added by hand.

The ForgeKit cortex preset starts the `forge-cortex` MCP server
([ForgeKit's integration guide](https://github.com/CodeWithJuber/forgekit/blob/main/docs/INTEGRATIONS.md))
in the person's own sandbox, where the runtime image already carries ForgeKit
(no download): its 37 tools (impact prediction, substrate and assumption checks,
evidence, memory and its ledger, …) work on that sandbox's `/workspace`. It is
not the chat's project; inside a project, the `workspace_verify`,
`workspace_impact` and `workspace_docs_check` tools run ForgeKit on the project
itself ([coding-workspaces.md](coding-workspaces.md)). Like every stdio server,
it runs on the host only for whoever `MIZAN_MCP_HOST_STDIO` allows, which needs
ForgeKit installed there.

## OAuth

When a server needs OAuth, **Connect** returns `authorization_url` and the page
opens it in a new window. MIZAN uses PKCE and identifies itself in one of
three ways, in this order:

1. **A pre-registered client**: `oauth: {client_id, client_secret?, scopes?}` on
   create or `PATCH`. For servers without dynamic registration (Google, Slack,
   enterprise identity providers). The secret is sealed; the scopes are what
   the person is asked for.
2. **A client metadata document** (CIMD): when MIZAN runs on https, its client
   ID is the URL of `GET /api/connectors/oauth/client-metadata.json`, used by
   authorization servers that say they accept one (Vercel requires it).
3. **Dynamic client registration** (RFC 7591), as a public client. A
   registration made for another callback (`MIZAN_PUBLIC_URL` changed) is
   dropped and MIZAN registers again.

The authorization server sends the browser back to
`/api/connectors/oauth/callback`. That route is public, but it does not finish
the sign-in by itself: its page sends the code to `POST
/api/connectors/oauth/complete` with the person's own MIZAN credential, and
only the user who started the sign-in can complete it (the `state` names the
user and the connector, and tokens are stored only on that connector). The
page shows **Connected** only after MIZAN has exchanged the code for tokens;
otherwise it shows why. `GET /api/connectors/{id}/oauth/status` answers
`pending`, `connected` or `error` for the sign-in window. When the page cannot
read the person's credential (another browser, a different origin in
development), it says to open the link in the browser where they are signed in:
the app opens the window with no opener, so the code is never handed on.

Tokens are sealed with their absolute expiry (`auth.expires_at` in the API),
and with the authorization server's metadata. A connection opened after the
access token expired refreshes it before its first request; a token the
server rejects (401) is refreshed before a new authorization is asked. Only
when the refresh fails does the person need to connect again.

**Sign out** (`POST /{id}/signout`) revokes the refresh and access tokens at
the authorization server when it publishes a revocation endpoint (RFC 7009),
and forgets them. A pre-registered client's configuration stays.

The callback URL comes from the request, which works behind the bundled nginx
because it forwards `Host` and `X-Forwarded-Proto`. Set `MIZAN_PUBLIC_URL`
(e.g. `https://mizan.example.com`) when another proxy rewrites them.

During a chat, a server that needs authorization fails fast with a message to
reconnect, and its tools are no longer offered to the model until the person
signs in. The agent never waits on a browser window.

## Tools: trust, new tools and policies

- **Pinning (Amanah).** Each tool is pinned to the description, input schema
  and behaviour hints (`readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint`) first accepted. A tool whose description, schema or hints
  later change (a read-only tool that stops saying so), or whose first
  description carries instructions aimed at the AI, is **held**: hidden from the
  model until you trust it (`POST /{id}/tools/trust {tool}`). A changed tool
  shows what was accepted before (`previous`), so the change can be read.
  Pins made before hints counted are accepted once and moved to the new
  fingerprint, so an upgrade does not hold every tool.
- **New tools.** A tool that appears after the first listing is offered at once
  (the owner chose autonomy) and marked `new` until you have seen it
  (`POST /{id}/tools/ack {tools}`).
- **Policy per tool** (`POST /{id}/tools/policy {tool, policy}`):
  - `allow`: the chat's permission mode decides, as for built-in
    tools (see `agentic-coding.md`); tools marked `readOnlyHint` run without
    prompts and stay available in plan mode;
  - `ask` (the default of a connector added from now on, `default_policy: "ask"`
    in its record): a person approves every call, even in `auto` mode and even for
    a tool the server calls read-only, until you set the tool to `allow`; with no
    one to ask (an unattended run) the call is held for its owner or refused. A
    connector added before this default keeps `allow` for the tools you never set;
  - `never`: the tool is not offered (the same as switching it off).
- **Server instructions.** What a server says about itself when it connects is
  shown to the model on that server's tool descriptions (300 characters), only
  when those tools are offered, and never when Amanah reads instructions aimed
  at the AI in it.
- **Resources.** A server that offers resources gets two read-only tools,
  `mcp__<server>__resources_list` and `mcp__<server>__resources_read {uri}` (a
  tool of the server's own with the same name wins). A `resource_link` in a
  tool result names the tool that reads it. `GET /{id}/resources` lists them
  on the Connectors page.
- **Prompts.** `GET /{id}/prompts` lists a server's prompts and `POST
  /{id}/prompts/get {name, arguments}` fills one in. They are for the person,
  not agent tools.
- **Questions from the server (elicitation).** A server may ask the person
  something during a tool call. In an interactive chat it arrives as the live
  event `elicitation` (`{id, server, message, schema}`, or `url` for a page to
  open); the person answers with `POST /api/chat/elicitations/{id}`
  `{action: "accept" | "decline" | "cancel", content?, session_id?}` within 5
  minutes. Only the person whose run asked can answer, and with `session_id`
  (the web chat sends it) only from the chat that asked. An accepted answer must
  fit the server's schema. With no one watching (an unattended run, the API),
  MIZAN declines. MIZAN's own question before a guessed action uses the same
  card ([tabayyun.md](tabayyun.md)).
- **Progress.** Progress a server reports during a call reaches the chat as the
  live event `tool_progress` (`{tool, server, progress, total, message}`).
- **Tool list changes.** When a server says its tools changed
  (`notifications/tools/list_changed`), MIZAN lists them again and re-pins.

## Switching a connector off for one chat

A chat starts with every connector of its owner on. The chat's connector menu
(the plug button beside the composer's "+", `features/connectors/ConnectorMenuButton.tsx`,
its panel `ConnectorMenu.tsx` loaded when it first opens) lists
them with a switch each: **Use … in this chat**. Off means its tools are not
offered in that chat (the model loop, Tadbir's tool requests and tool discovery
all leave them out) and a call to one anyway is refused with `connector_off`
before any approval is asked; a sub-agent or delegate of that chat's run obeys
the same switches. A connector added later is on everywhere until switched off.
A connector that is disabled, or has no usable tool, shows "Off on the Connectors
page" and cannot be switched on here.

- **Kept** per person in `private/<sha256(owner)>/chat_connectors.json`: only the
  ids each chat switched off, never names or words of the chat, for at most
  5,000 chats. Deleting a chat (Mahw) drops its entry.
- **Fails closed.** A file that exists but cannot be read switches every
  connector off in a chat until the person chooses again (the bad file kept as
  `chat_connectors.json.bad-<UTC time>`), and the menu says so; a fault never
  switches back on what the person switched off.
- `GET /api/chat/{id}/connectors?limit=&offset=` (your own chat; another
  person's is 404) answers `{session_id, readable, total, limit, offset,
  connectors: [{id, name, transport, status, enabled, usable, tools, on}]}`;
  `PUT` with `{off: [ids]}` saves the chat's choice (an id that is not one of
  your connectors is 422 `unknown_connector`).

## APIs from an OpenAPI document

Add one from **Add a connector → API (OpenAPI)**, by the document's address or a
file (JSON or YAML, up to 2 MB), with the API's address (optional: the
document's first server is used) and the header its key goes in, if it needs
one. Each operation becomes one tool, `mcp__<name>__<operation>`: its name from
`operationId` (else method and path), its arguments from the operation's
parameters and JSON body, its description from the summary, with the method and
path. Nothing else in the document reaches the model. Up to 100 operations
become tools; the rest, and operations MIZAN cannot call, are listed on the card
as left out with the reason: one that requires a body that is not JSON, a cookie,
a header a model may not set (below), or the API's key in its query or a cookie;
one whose path could leave the API's address; one that names a server of its own;
one whose schemas are too large for one tool.

- **Read off the server's loop.** The document is read in a process of its own
  (`connectors/openapi_reader.py`, the pattern of `taqwim/reader.py`; D-0248):
  5 s of CPU, 1 GiB of memory and 15 s of wall time, at most 2 readers at once and
  one per person (waiting at most 30 s), so a hostile document never stalls
  anyone's chat. A process, not a thread: a thread inside the YAML parser or a
  JSON-schema check cannot be stopped at its deadline. It runs in a session of its
  own and is stopped with its whole process group. What it answers is checked
  before it is believed. Refusals are 422 with a code and a sentence:
  `too_large` (over 2 MB, 200,000 values or the inlining budget), `too_deep`
  (over 128 levels), `too_many_operations` (over 1,000 declared), `too_slow`,
  `too_costly` (past the CPU or memory bound), and 429 `reader_busy`.
- **The document is data.** It is read by MIZAN's own reader
  (`connectors/openapi.py`, D-0246): YAML without anchors or aliases (counted on
  the parser's events before anything is built, with libyaml where installed),
  OpenAPI 3.0 or 3.1 only; every `$ref` must point inside the document (`#/…`), and
  a reference to any other file or address is refused, never fetched. A schema
  that refers to itself is read a few levels deep and left open; each operation's
  schemas inline to at most 20,000 values and 64 levels, and each description in
  them is cut to 300 characters, so one fan-out of `allOf`s skips that operation,
  not the document. A document fetched by its address goes through `net_guard`
  (https, public addresses, at most 3 redirects, each checked again, 2 MB).
- **One destination.** The API's address is fixed when the connector is created
  (D-0247): editing the address is 422 `server_fixed`, the transport cannot be
  changed to or from `openapi` (`transport_fixed`), and reading the document
  again keeps the stored address. Every call goes there through `net_guard`'s
  pinned transport (public addresses, https, no redirect followed). An
  operation's path stays under the address's path, segment by segment: a path
  with a `.` or `..` segment (also one with `;` parameters, `..;x`, which servers
  that strip parameters read as `..`), `\`, `?`, `#`, a space or `//`, however
  many times it is percent-encoded, or not starting with one `/`, is left out when
  read and refused when called; a path argument that would leave the address
  (empty, `.`, `..` or either with `;` parameters) is refused;
  an operation or path whose own `servers` differ from the document's first is
  left out. OAuth is not offered (`oauth_not_supported`).
- **The key** is a header, sealed with the connector's other secrets, set last
  over any header of its name in any case (one value is ever sent), taken out of
  anything the API answers, and never logged. No argument is offered whose name
  is a sealed header's in any place and any case, an `apiKey` security scheme's,
  or `Authorization`, so the model can neither send its own key nor read the
  sealed one; a stored request that names one sends the sealed value instead.
  Replace the key by editing the connector's headers. The document's address is
  sealed too, because it may carry a key in its query, and shown without user,
  query or fragment.
- **Headers a model may set** are an API's own `x-` headers, except the ones
  proxies read as routing, as the method or as the caller (`X-Forwarded-*`,
  `X-Real-IP`, `X-Original-*`, `X-HTTP-Method-Override`, `X-Method-Override`,
  `X-Override-Method`, …) and a cloud session token (`X-Amz-Security-Token`), and
  `Accept-Language`,
  `If-Match`, `If-None-Match`, `If-Modified-Since`, `If-Unmodified-Since`,
  `Idempotency-Key` and `Prefer`. `Host`, `Content-Length`, `Transfer-Encoding`,
  `Connection`, `Upgrade`, `Proxy-*`, `Cookie`, `Content-Type`, `Accept` and the
  rest frame or route a request, so neither the document nor the model sets them.
- **Reads and changes.** GET and HEAD operations are reads (`allow`); every
  other method asks first (`ask`) and is held when no one is watching, like any
  connector tool. Answers are cut at 2 MB read and 20,000 characters shown, and
  are outside text to Amanah.
- **Read again.** **Read again** on the card (or **Choose new file** for one
  added from a file; `POST /api/connectors/{id}/openapi/refresh`) reads the
  document anew: an operation whose description, arguments, method or path
  changed is held until you trust it, a new one is marked new, and the card
  says what changed ("1 changed (held until you trust it) · 1 new"). The pin
  covers where each argument goes (method, path, each argument's place and name),
  so an operation moved to another path or an argument moved from the path to the
  query is held even when the tool's listing reads the same.
- **Known limits.** Cookie parameters are never sent, so an operation that
  requires one is left out; an API's key is sent only as a header, so an API that
  takes its key in the query or a cookie cannot be called with it; a key-like
  query parameter the document does not declare as an `apiKey` security scheme
  is an ordinary argument the model may fill; below the few levels a schema that
  refers to itself is read, MIZAN accepts any value and leaves the check to the
  API.
- **Status.** An API connector has nothing to keep open: it is `connected`
  whenever it is enabled, and **Connect** is not offered.

## Tools a client runs on its own machine

A connector is a server MIZAN reaches. A desktop client cannot be reached (the
person's project is on their machine), so it declares its tools with each chat
message instead (`client_tools`, `agents/client_tools.py`): MIZAN sends each call
as a `client_tool_call` event and the client answers it with `POST
/api/chat/client-tools/{call_id}`. The calls are gated, receipted and fenced like
a connector's (`amanah.untrusted` covers `client__*`); see
[api-testing.md](api-testing.md#client-tools).

## Connection lifetime and health

Each (user, server) pair has one owner task that holds the SDK session.

- It closes after 10 idle minutes and reconnects on the next tool call.
- An idle open connection is pinged every two minutes; one that does not answer
  is closed, so the next call starts a fresh session.
- A call that fails because the session ended (the server restarted and no
  longer knows the session, the local process exited, the stream closed) makes
  MIZAN reconnect. The call is sent again once when it cannot have run: the
  server refused the session, or the tool is read-only or idempotent. Otherwise
  the agent is told it may or may not have run (`code: connector_disconnected`).
- Changing the URL, transport, headers, environment, command, OAuth client,
  limits or the enabled switch reconnects it. Disabling or removing a sandboxed
  local server stops its container.
- A connector that just failed to connect is not offered to the model for 5
  minutes (a later call tries again); one whose secrets cannot be decrypted or
  whose host process is no longer allowed is not offered until it is fixed.

**Status** in `GET /api/connectors` is live: `connected`, `connecting`,
`disconnected`, `error`, `auth_required` or `disabled`, with `last_error`.

**Test** (`POST /{id}/test`) opens a fresh connection (unless calls are running
on the current one), lists the tools and pings: `{ok, latency_ms, tools,
error?}`. **Logs** (`GET /{id}/logs`) are the last 200 lines: connections and
errors, the server's own log messages, and what a host process wrote to stderr.
Every line is redacted first (`manager.redact`): the connector's own sealed header and
env values, and anything shaped like a credential (`Authorization:`, `Bearer …`,
`token=`, `api_key=`, `secret=`, `password=`, known token formats, random-looking
tokens: Satr's patterns, [satr.md](satr.md)), read `[redacted]`. A connector tool's
result is covered the same way before the model sees it.

## Limits and errors

| Limit | Value |
|-------|-------|
| Servers per user | 20 |
| Open connections per user | 10 (the least recently used idle one closes; busy ones are kept) |
| Tools per server | 300 |
| Connect timeout | `timeouts.connect_s`: 30 s, 90 s for `npx`/`uvx`/`bunx` servers (they may download first) |
| Call timeout | `timeouts.call_s`: 120 s |
| Result | 20,000 characters of text, and of structured content (longer structured content comes as `structured_preview` with `structured_truncated`) |

A failed call is a receipt, never an exception: `{error, code, connector}` with
`code` one of `connector_timeout`, `auth_required`, `connector_disconnected`,
`connector_not_allowed`, `secrets_unreadable`, `tool_error`, `unknown_tool`.

## Security

- **Encryption.** Headers, environment values, OAuth tokens and a
  pre-registered client's secret are encrypted with Fernet (as are the other
  secrets MIZAN keeps: runtime settings, Sakk keys, the Web Push key).
  - The key is `$MIZAN_DATA_DIR/connectors.key` (mode 0600), created on first
    use. Back it up with the data volume: without it, saved secrets cannot be
    read.
  - `MIZAN_CONNECTORS_KEY` (comma-separated Fernet keys) replaces it: the first
    key seals, every key opens (`MultiFernet`). To rotate, put the new key first
    and keep the old one after it. The key file, when it exists, still opens
    what it sealed; delete it to retire that key.
  - A value no key opens is logged as an error and the connector shows
    `status: error` with "Saved secrets cannot be decrypted"; it is never
    treated as having no secret.
- **Addresses.** Every request a connector makes must resolve to public
  addresses: the MCP endpoint, OAuth metadata, registration, token and
  revocation requests, and every redirect. Connections go only to the address
  that was just checked (a pinned transport), so DNS rebinding cannot reach
  MIZAN's own network. An administrator can allow specific hosts with
  `MIZAN_MCP_ALLOW_PRIVATE_HOSTS=host1,host2` (such a host may serve its MCP
  endpoint over http).
- **OAuth endpoints** on another host than the MCP server must use https;
  http on the loopback address is accepted only with `MIZAN_DEV=1`
  (development and tests).
- **Tool results** are outside text: Amanah checks them like a web page.
- **Ownership.** Servers are per user
  (`$MIZAN_DATA_DIR/connectors/<SHA-256 of the user id>.json`). One user's
  servers, tools, logs and sign-ins are never visible to another.

## Local (stdio) servers

A stdio server is a process. `MIZAN_MCP_HOST_STDIO` decides who may start one
on the backend host:

| Value | Who |
|-------|-----|
| `admin` (default) | administrators |
| `all` | every user. Only for single-user installs: it lets users run commands on the host. |
| `off` | nobody |

The policy and the owner's role are checked at every launch, not only when the
server was added: an administrator who turns host processes off, or an owner
who is no longer an administrator, stops the next launch. A host process gets
a minimal environment (`PATH`, `LANG`, the SDK's defaults such as `USER`, and
`HOME` set to its own directory under
`$MIZAN_DATA_DIR/connectors/home/<owner>/<server id>`, also its working
directory) plus the connector's own environment; the backend's environment,
API keys included, is not inherited. Its stderr goes to the connector's log,
not the backend's.

Everyone else's stdio servers run inside their own sandbox session on the
workspace runner, not on the host.

- Each server gets its own hardened container: unprivileged, with limits, and
  network only through the egress allowlist, so `npx` and `pip` installs work.
- The runner relays stdin and stdout over a WebSocket, one JSON-RPC message per
  frame.
- Disabling or removing the connector stops its container.

Without a configured runner (and without host access), adding a local server is
refused with an explanation. `capabilities` in `GET /api/connectors` says what
is possible: `host_stdio`, `sandbox_stdio` (a runner is configured) and
`runner_available` (it answers now).

## API

All routes are under `/api/connectors` and act on the caller's own connectors.
Writes need the user role.

| Route | Purpose |
|-------|---------|
| `GET /` | your servers (secrets masked, live status) and `capabilities` |
| `GET /presets` | curated servers |
| `GET /registry?search=&cursor=` | browse the MCP Registry |
| `POST /` | add `{name, transport: "http" \| "sse", url, headers?, oauth?, timeouts?}`, `{name, transport: "agui", url, headers?, timeouts?}`, `{name, transport: "openapi", url?, headers?, openapi: {spec_url} \| {document}}` or `{name, transport: "stdio", command, args, env, timeouts?}` |
| `GET` / `PATCH` / `DELETE /{id}` | read; update (`name`, `url`, `transport`, `command`, `args`, `enabled`, `headers` and `env` merged per key with `null` removing one, `oauth` (`null` removes the client), `timeouts`, `disabled_tools`); remove. OAuth tokens are kept unless the URL or the OAuth client changes |
| `POST /{id}/connect` | connect; may return `authorization_required` with `authorization_url` |
| `GET /{id}/oauth/status` | `pending` · `connected` · `error` for the sign-in window |
| `POST /{id}/signout` | revoke and forget the OAuth tokens |
| `POST /{id}/test` | `{ok, latency_ms, tools, error?}` |
| `GET /{id}/logs` | `{lines}` |
| `GET /{id}/resources` | `{resources: [{uri, name, description, mime_type}]}` |
| `GET /{id}/prompts` | `{prompts: [{name, description, arguments}]}` |
| `POST /{id}/prompts/get` | one prompt filled in |
| `POST /{id}/tools/trust` | `{tool}`: accept a held tool as it is now (also `POST /{id}/tools/{tool}/trust`) |
| `POST /{id}/tools/policy` | `{tool, policy: "allow" \| "ask" \| "never"}` |
| `POST /{id}/tools/ack` | `{tools}`: clear the `new` mark |
| `POST /{id}/disconnect` | disconnect |
| `POST /{id}/openapi/refresh` | read an API connector's document again (from its sealed address, or `{document}` / `{spec_url}` given): `{connector, changes: {changed, new, removed}}` |
| `GET /oauth/callback` | browser return from the authorization server (public) |
| `POST /oauth/complete` | finish a sign-in this user started |
| `GET /oauth/client-metadata.json` | MIZAN's OAuth client metadata document (public) |

Also `POST /api/chat/elicitations/{id}` answers a server's question in a live
chat, `GET`/`PUT /api/chat/{id}/connectors` switch connectors per chat (above),
and `GET /api/models?search=&limit=&offset=` lists the models a person may pick
for a chat: `{default, total, limit, offset, models: [{id, name, provider,
provider_name, input_per_million, output_per_million, context, vision,
default}]}` (`api/model_choice.py`), each provider's live list where it has one,
priced as Iqtisad charges. The model picker (`features/models/ModelPicker.tsx`:
search, grouped by provider, the price per million tokens, "Price unknown" when
there is none) shows them in the coding status bar and in the composer's "+" menu
(`features/models/LazyModelPicker.tsx`, loaded when the menu opens). A message's model, or its
project's default, that no provider here serves is refused with 422
`model_invalid`, `model_unknown` or `model_not_configured` before any message is
saved. Known limit: a project's default is checked after the chat is created, so
a new chat whose first message is refused that way stays in the list, empty.
