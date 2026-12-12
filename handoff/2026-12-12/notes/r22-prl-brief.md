# PR L: Connectors like Manus (per-chat switches, more apps, any REST API, a real model picker)

Worktree `/home/user/wt/mizan-connect`, branch `ccr-7b6d230e-z77qst-connect`, ports 8780/4190.
Read `r22-common.md` first; its rules bind you. The owner's screenshots of Manus showed: Settings →
Connectors (My Browser, Computer Use, Skill Recorder, Ticketmaster, …) and a composer "+" menu with
Phone, Email, Gmail, Google Calendar, Instagram, Outlook, each with an on/off switch, plus "Add
connectors" and "Manage connectors". Browser, computer, recorder and phone are PRs M, N, O and P.

## 1. Per-chat connector switches (backend now, composer later)
- A chat may turn each of the person's connectors on or off. Default: every connected, trusted
  connector on (today's behaviour). Stored per owner and chat, in a store of your own (not
  `memory/dhikr.py`, which PR D owns): e.g. `connectors/store.py` gains `chat_connectors`.
- Routes: `GET /api/chat/{id}/connectors` (the person's connectors with on/off for this chat),
  `PUT /api/chat/{id}/connectors` (the set). Chat ownership checked.
- The agent loop and Tadbir's `use_tool` only see tools of connectors that are on in that chat
  (`connectors/tools.py`, `tadbir/amal.py`, tool discovery). A switched-off connector's tool called
  anyway is refused with a typed error. Tests for each path, plus `test_dynamic_tool_catalog.py`.
- The "+" menu component (`features/connectors/ConnectorMenu.tsx`): switches, search, "Add
  connectors", "Manage connectors". It goes into `Composer.tsx` after PR B merges: build and test it
  standalone now (a Vitest + a Playwright page that mounts it if the app has such a harness; otherwise
  test it on the Connectors page), and write the composer wiring into your report.

## 2. The Connectors page
- One search box over the person's connectors and the catalogue (presets + MCP Registry results).
- Each card says in plain words what the app lets MIZAN do, its status, and the tools it gives.

## 3. More apps, official only
Extend `connectors/presets.py` with official remote MCP servers that exist today. For each, verify
live from the vendor's own documentation: the URL, the transport, OAuth (dynamic registration or a
pre-registered client the admin must set up), and the date you checked. Candidates: Gmail, Google
Calendar, Google Drive, Outlook / Microsoft 365, Notion, Slack, Linear, Atlassian, Asana, Zapier,
Canva, Stripe, HubSpot, Box, Dropbox. Instagram only if Meta publishes an official one. A vendor with
no official server is left out and listed in the report. Never point a preset at an unofficial host.

## 4. Any REST API: "Create → API (OpenAPI)"
- The person gives an OpenAPI 3.0/3.1 document (URL or file, size-capped). MIZAN parses its
  operations into tools: name from `operationId` (or method+path), input schema from parameters and
  request body, description from summary. Pick the parser live (a maintained OpenAPI library vs your
  own parse with jsonschema); resolve `$ref` only inside the document (no remote refs).
- Calls go through `connectors/net_guard.py` (https only, public addresses, pinned destination, the
  document's server URL fixed at creation). The auth header or key is sealed with
  `connectors/secrets.py` and never logged or shown again.
- GET and HEAD operations are reads. Every other method asks first (the approvals broker), and is
  held when unattended. Descriptions are scanned by Amanah and pinned like MCP tools (a changed spec
  holds the changed tools until the person trusts them).
- Tests against a local OpenAPI server on 127.0.0.1 (the connector tests already run local servers):
  read works, a POST is asked, a changed operation is held, an SSRF to a private address is refused,
  a remote `$ref` is refused, the secret never appears in logs or responses.

## 5. A real model picker
Replace the composer's model text box with a picker of the configured models by name, provider and
price (from the providers' live lists already used by `ProvidersPage.tsx` and `AgentModal.tsx`). The
picker component is yours (`features/models/ModelPicker.tsx`); its use in `Composer.tsx` (PR B) goes
in your report. A chosen model is checked server-side (`/api/chat/stream` already takes a model: an
unknown or not-configured model is refused with a typed error, test it).

## Docs
`docs/connectors.md`, `docs/agentic-coding.md` if tools change, CHANGELOG, CLAUDE.md, API reference.
