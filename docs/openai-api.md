# OpenAI-compatible API

Any IDE or agent that speaks OpenAI's Chat Completions API can use MIZAN: Cursor,
Continue, Cline, Zed, Aider, Open WebUI, LibreChat, n8n, or the `openai` SDK.

| Setting | Value |
|---|---|
| Base URL | `https://<your MIZAN server>/api/openai/v1` |
| API key | a MIZAN API key (`mzn_…`), made by any signed-in person with `POST /api/auth/api-key`, sent as `Authorization: Bearer` |
| Model | `mizan` (your default agent) or `mizan/<agent id>` (`GET /models` lists them) |

```python
from openai import OpenAI

client = OpenAI(base_url="https://mizan.example/api/openai/v1", api_key="mzn_…")
reply = client.chat.completions.create(
    model="mizan", messages=[{"role": "user", "content": "What is 17% of 2,340?"}]
)
print(reply.choices[0].message.content)
```

## What happens

Each request is the web chat's own turn (`_chat_turn` in `backend/api/main.py`,
translated by `backend/api/openai_compat.py`), so everything a chat in the app gets
applies: Fahm and Tadbir's recipes, Sidq, Isnad, Ahl al-Dhikr, Amanah, Iqtisad's
spending limits, the person's rate limit and their Sakk receipts. `stream: true` sends
`chat.completion.chunk` deltas, then `finish_reason: "stop"`, then `data: [DONE]`.

- **One chat per conversation.** MIZAN keeps the conversation itself: only the last user
  message is sent to the chat. The chat is found from the person, the system message and
  the first user message, so a follow-up continues the same chat (it appears in the app's
  history). The client's system message and earlier turns only find the chat: MIZAN uses
  its own instructions and the history it kept. Two separate conversations with the same
  system message and opening words share one chat. A client that edits or branches the
  history, or keeps conversations apart, should send
  `X-Mizan-Chat-Id: <letters, digits, - or _>` to name the chat itself.
- **A resent request runs once when it says so.** A request carrying `Idempotency-Key`
  is known by it: the same key in the same chat gets 409 instead of a second run. Without
  the header every request runs, since the same messages are often a new question (an
  IDE's fixed system prompt, Regenerate).
- **Actions are held, never asked.** No one answers an approval prompt through an OpenAI
  client: an action that needs the person is held (as for AG-UI's attended runs) and the
  answer ends with how many were held. Decide them in the app's chat or Settings →
  Oversight; nothing held has run.
- **A corrected answer is said.** When Sidq or Amanah changed the answer after it
  streamed, the stream adds "MIZAN checked this answer and corrected it:" and the checked
  text. A request without `stream` gets only the checked text.

## Refused

| Request | Answer |
|---|---|
| `tools`, `functions` or `tool_choice` | 400 `tools_unsupported`: MIZAN runs its own tools, never the client's |
| `n` other than 1 | 400 `n_unsupported` |
| last message not the user's, or no text | 400 `last_message_not_user`, `empty_message` |
| image, audio or file parts | 400 `content_unsupported` (attach files in the app) |
| an unknown model | 404 `model_not_found` |
| another person's chat id | 403 or 404, as the chat routes answer |

Other fields (`temperature`, `stop`, `max_tokens`, …) are accepted and ignored: MIZAN
chooses its own model settings. Errors use OpenAI's shape (`error.message`, `error.code`),
which the SDKs read, and carry `x-should-retry: false`: a turn may have run tools before it
failed, so the SDK must not send it again by itself (a rate limit keeps its `Retry-After`).
A run that fails without streaming is 402 `budget_exhausted` when the money is spent, else
502 with the run's code.

## Not yet

An IDE's agent mode calls the client's own tools (edit a file, run a command), which this
API refuses. That is the MCP server's job (planned).
