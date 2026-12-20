# MIZAN as an MCP server

Any MCP client (Claude Code, Claude Desktop, Cursor, VS Code, Zed, an agent built on an MCP
SDK) can ask MIZAN through one tool, `ask_mizan`.

| Setting | Value |
|---|---|
| URL | `https://<your MIZAN server>/api/mcp` (Streamable HTTP) |
| Credential | a MIZAN API key (`mzn_…`), made by any signed-in person with `POST /api/auth/api-key`, sent as `Authorization: Bearer mzn_…` (or `X-API-Key`) |
| Tool | `ask_mizan(message, chat_id?, agent_id?)` returns `{answer, chat_id}` |

```bash
claude mcp add --transport http mizan https://mizan.example/api/mcp \
  --header "Authorization: Bearer mzn_…"
```

## What happens

Each call is the web chat's own turn, sent through the OpenAI-compatible route
(`openai_chat_completions` in `backend/api/main.py`; `backend/api/mcp_server.py`), so
everything a chat in the app gets applies: Fahm and Tadbir's recipes, Sidq, Isnad, Ahl
al-Dhikr, Amanah, Iqtisad's spending limits, the person's rate limit and their Sakk receipts
([openai-api.md](openai-api.md)).

- **Who calls.** A request with no valid credential is refused (401) before it reaches the
  MCP server (`credentials_first`). Each call reads its own key again from its own request,
  so one call never answers as another person.
- **Chats.** A call without `chat_id` starts a new chat (`mcp-<random>`) and returns its
  id; pass it back to continue that chat. Another person's chat is refused.
- **Agents.** `agent_id` names one of your agents (or a shared one); without it your default
  agent answers.
- **Actions wait for you.** No one can answer an approval through an MCP client, so an
  action that needs the person is held (Settings → Oversight, or the chat in the app) and
  named at the end of the answer. Nothing held has run.
- **A retried call runs again.** MCP has no idempotency key; held actions keep a retry from
  changing anything, but the question is answered twice.
- **Stateless.** No MCP session is kept (`stateless_http`, JSON responses), so no progress
  is streamed: a long turn may outlast a client's tool timeout (often 60 s). The chat in the
  app still gets the answer.
- **Host.** The SDK's localhost-only Host check is off: MIZAN is reached by its public name,
  and credentials are headers only, so a page that rebinds DNS has nothing to send.

## Code

- `backend/api/mcp_server.py`: the server (`MCPServer`), the tool and `build(host)`. The tool
  answers through the app module that built it, never `import api.main`: served as
  `backend.api.main` (`make serve`, `mizan serve`) that import would load a second copy with its
  own keys, limits and agents.
- `backend/api/main.py`: `_mcp_manager`, the exact route `/api/mcp` (`_McpEndpoint`: no
  redirect to `/api/mcp/`, which clients do not follow for a POST) and the lifespan that runs
  the manager.
- `tests/test_mcp_server.py`: the SDK's own client against the app: the tool listed, a
  follow-up in the same chat, a held action named, 401 without a key, another person's chat
  refused, two people at once each answered as themselves, the run bound to the caller, an unknown
  key and an account being deleted refused, the tool using the app that built it, a public Host,
  no redirect.
