# AG-UI (Agent-User Interaction protocol)

Any front end that speaks [AG-UI](https://docs.ag-ui.com) 1.0 can chat with a MIZAN agent:
CopilotKit, the AG-UI clients for TypeScript, Kotlin, Go, Dart, Java and Rust, and the Dojo
examples. MIZAN takes AG-UI's `RunAgentInput` and streams AG-UI events back over SSE
(`backend/api/agui.py`, the routes in `backend/api/main.py`). MIZAN's own web app keeps its
own stream (`POST /api/chat/stream`).

## The routes

| Route | Agent |
|-------|-------|
| `POST /api/agui` | the person's default agent, or `forwardedProps.agent_id` |
| `POST /api/agui/{agent_id}` | that agent (one the person may use; someone else's own agent answers as the shared one, as on the web); a name no running agent has, here or in `forwardedProps.agent_id`, is a 503 |

Sign in as for every other route: `Authorization: Bearer <token>` or `X-API-Key: <key>`.
With the TypeScript client:

```ts
import { HttpAgent } from "@ag-ui/client";

const agent = new HttpAgent({
  url: "https://mizan.example.com/api/agui",
  headers: { "X-API-Key": process.env.MIZAN_API_KEY },
  threadId: "my-chat-1",
});
agent.messages.push({ id: crypto.randomUUID(), role: "user", content: "Salam" });
const { newMessages } = await agent.runAgent();
```

## One run is one chat turn

A run is the web chat's own turn (`_chat_turn` in `api/main.py`), so everything the web
chat does applies: Amanah, Sidq, Satr, Iqtisad's spending limits, Wali's rate limit,
Katib's run record, Sakk receipts, Waqf pauses, the steering inbox. The turn is saved in
the chat, so it can also be read and continued on the web.

| AG-UI input | In MIZAN |
|-------------|----------|
| `threadId` | the chat's id (1-100 letters, digits, `-` or `_`; a chat someone else owns is refused, so use a random id such as a UUID, as AG-UI clients do, not a name like `default`) |
| `messages` | only the last one, when it is the user's, is new: MIZAN keeps the chat's history itself. Text and images sent as data (`image` parts with a `data` source); an image link or audio, video and document parts are refused with the reason |
| the last user message's `id` | with the person and the thread, it names the request: the same message sent again is never answered twice (`409 request_already_submitted`) |
| `resume` | answers to the last run's interrupts (below) |
| `forwardedProps` | `agent_id`, `permission_mode` (`auto`, `auto_edits` or `ask`), `workspace_id`, `thinking`, `stateless`, `timezone`; any other key is the client's own and is not read |
| `tools`, `context`, `state` | not used: MIZAN's agents use MIZAN's tools, and its state is its own |

What the stream says, as AG-UI events:

| MIZAN | AG-UI |
|-------|-------|
| the run starts | `RUN_STARTED` (protocol version `1.0`) |
| a phase (`context_preparation`, `queued`, `agent_execution`, …) | `STEP_STARTED` / `STEP_FINISHED` |
| the answer's words | `TEXT_MESSAGE_START` / `_CONTENT` / `_END` (the message id is MIZAN's) |
| thinking, with `forwardedProps.thinking` | `REASONING_START`, `REASONING_MESSAGE_*`, `REASONING_END` |
| a tool call and its result | `TOOL_CALL_START` / `_ARGS` / `_END`, then `TOOL_CALL_RESULT` |
| the plan (`todo_write`) | `STATE_SNAPSHOT` with `{"todos": [...]}` |
| Sidq, Nazm or Amanah changed the answer after it streamed | `MESSAGES_SNAPSHOT`: the client's messages, this run's tool calls and results, and the checked answer |
| the answer's receipt (usage with Isnad, Sidq, Ahl al-Dhikr; completion status; artifacts) | `CUSTOM` named `mizan.answer` |
| anything else MIZAN says (an artifact, a project, a checkpoint, a skill) | `CUSTOM` named `mizan.<kind>` |
| a failure (spending limit, pause, provider error) | `RUN_ERROR` with MIZAN's code and its public message |
| the end | `RUN_FINISHED`, with the interrupts when actions were held |

Every message, tool call, step and reasoning span is closed before `RUN_FINISHED`, and
optional fields are left out, never `null` (the rules `@ag-ui/client` checks).

## Actions that need the person: interrupts

Nothing is asked in the middle of an AG-UI run. The chat's permission mode decides what
needs the person, as on the web (`auto`: only the tools that always ask; `auto_edits`: also
commands and outside writes; `ask`: every change), and so do the project's `ask` rules,
Wara's doubtful packages and protected paths, which ask in every mode. What needs them is held with its exact parameters (the same held actions as
Telegram's, `security/approvals.py` `client_context`), the agent is told it waits for the
person, and the run ends with:

```json
{"type": "RUN_FINISHED", "threadId": "…", "runId": "…",
 "outcome": {"type": "interrupt", "interrupts": [{
   "id": "<held id>", "reason": "tool_call", "toolCallId": "<the call>",
   "message": "bash needs your approval: …\n{\"command\": \"git push origin main\"}",
   "responseSchema": {"type": "object", "required": ["approved"], "properties": {
     "approved": {"type": "boolean"}, "reason": {"type": "string"},
     "params_sha256": {"type": "string", "const": "<fingerprint>"}}},
   "expiresAt": "<24 h later>"}]}}
```

The client's next run on the thread answers it:

```json
"resume": [{"interruptId": "<held id>", "status": "resolved",
            "payload": {"approved": true, "params_sha256": "<fingerprint>"}}]
```

Only `status: resolved` with `approved: true` (or a plain `true`) allows it; anything else
denies it, and `reason` reaches the agent as the person's words. With `params_sha256` the
allow holds only for the parameters the person was shown. An allowed action runs once, as
the person, and the run reports it as a tool call and its result; a denied one never runs.
An id that is already decided, expired or someone else's is reported as nothing waiting.
The same actions are also listed under the web app's held actions, and whichever answer
comes first decides. A client that disconnects before `RUN_FINISHED` never sees its
interrupts, but the run finishes on the server (as on the web) and its held actions wait
there for 24 hours: answer them in the web app, or read the chat. A run may carry a new user message with its `resume`: the answers are
decided first, then the message is answered. The agent does not go on by itself after an
answer, because MIZAN never writes words in the person's name: send the next message.

## Testing it

`tests/test_agui.py` checks the translation, the input rules, the interrupt round trip and
ownership with the same rules as `@ag-ui/client`'s event verifier. By hand, with a running
server and `@ag-ui/client` 1.0:

```bash
curl -N -X POST http://localhost:8000/api/agui \
  -H "X-API-Key: $MIZAN_API_KEY" -H 'content-type: application/json' \
  -d '{"threadId":"t1","runId":"r1","state":null,"messages":[{"id":"u1","role":"user","content":"Salam"}],"tools":[],"context":[],"forwardedProps":{}}'
```

The Python types come from `ag-ui-protocol` 1.0.0 (MIT, pinned in `pyproject.toml`).

## MIZAN as a client: outside AG-UI agents

An agent someone built elsewhere (LangGraph, CrewAI, Mastra, the Microsoft Agent Framework,
Google ADK, AG2, or another MIZAN) can work for MIZAN's agents. Add it under Settings →
Connectors → Add connector → Custom, type **Outside agent (AG-UI)**: its https address and,
if it needs one, a header such as `Authorization` (sealed like every connector secret,
never shown again). It is a connector of transport `agui` (`backend/connectors/agui_client.py`).

| What | How |
|------|-----|
| The tool | one, `mcp__<name>__run` with `message`, and `resume` for the person's answers; MIZAN's agents find it through `mizan_discover_tools` like any connector tool |
| Approval | it asks before each call by default (the connector's tool policy, as for new MCP connectors), in every permission mode; set it to allow or never under the connector |
| What is sent | only the `message` MIZAN's agent writes, never the chat or its history, and a thread id per person, chat and connector (a SHA-256, so no MIZAN id leaves), so an agent that keeps its own threads continues the conversation. MIZAN offers it none of its own tools, and sends no `context` or `state` |
| What comes back | the agent's answer, the names of the tools it says it used, and what it stopped to ask (its interrupts): a connector tool's result, covered by Satr and read by Amanah as outside text |
| Its questions | interrupts come back as `interrupts`, and the tool result tells MIZAN's agent to ask the person; their answer goes back with `resume` (`interrupt_id`, `approved`, `reason`). The call asks the person first, so they see the answer before it is sent |
| Network | net_guard's pinned transport, as for a remote MCP server: https only, public addresses only (`MIZAN_MCP_ALLOW_PRIVATE_HOSTS` names exceptions), checked again on each request, no redirects |
| Limits | the connector's call timeout; at most 4 MB and 20,000 events read per run, and 20,000 characters of answer kept; an event of a later AG-UI version is skipped, an invalid one ends the call with an error |
| Connect and Test | nothing stays open: each call is its own request. Test sends a GET to the address (any answer, often 405, shows the agent is there) and never starts a run |

`tests/test_agui_client.py` runs the client against a real AG-UI server on 127.0.0.1.
