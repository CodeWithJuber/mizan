"""MIZAN as an MCP server (docs/mcp-server.md).

One tool, ``ask_mizan``, at ``/api/mcp`` (Streamable HTTP, stateless, JSON responses). Each
call is the web chat's own turn through the OpenAI-compatible route, so every gate applies
and an action that needs the person is held, never asked, and named in the answer.
"""

import json
import uuid
from types import ModuleType
from typing import Annotated

from fastapi import HTTPException
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field

from api import agui

mcp = MCPServer(
    "MIZAN",
    instructions=(
        "Ask MIZAN with ask_mizan. Pass the chat_id it returns to continue the same chat. "
        "Actions that need the person are held for their approval in MIZAN, never run."
    ),
)


# The app module serving the calls, given by ``build``: importing ``api.main`` here would
# load a second copy (its own auth, limits, agents) when the server runs as backend.api.main.
_host: ModuleType | None = None


class Answer(BaseModel):
    answer: str
    chat_id: str


@mcp.tool()
async def ask_mizan(
    message: Annotated[str, Field(min_length=1, max_length=100_000)],
    ctx: Context,
    chat_id: Annotated[
        str | None, Field(description="A chat_id from an earlier answer, to continue that chat")
    ] = None,
    agent_id: Annotated[
        str | None, Field(description="One of your agents; else your default")
    ] = None,
) -> Answer:
    """Ask MIZAN. It answers as in its web chat, with its checks; anything that would
    change something waits for the person's approval in MIZAN and is named in the answer."""
    main = _host
    if main is None:
        raise ToolError("MIZAN's MCP server is not started")
    headers = ctx.headers or {}
    try:
        # Each call's own key: the identity is never carried over from another request.
        user = await main.require_auth(headers.get("authorization"), headers.get("x-api-key"))
    except HTTPException as exc:
        raise ToolError("Send a MIZAN API key as Authorization: Bearer mzn_…") from exc
    if chat_id is not None and not agui.THREAD.fullmatch(chat_id):
        raise ToolError("chat_id: letters, digits, - and _ only")
    chat = chat_id or "mcp-" + uuid.uuid4().hex
    body = {
        "model": f"mizan/{agent_id}" if agent_id else "mizan",
        "messages": [{"role": "user", "content": message}],
    }
    # What enforce_api_access binds for a routed request: tools read the caller from it.
    binding = main.bind_principal(user)
    try:
        reply = await main.openai_chat_completions(
            body, user, x_mizan_chat_id=chat, idempotency_key=None
        )
    finally:
        main.reset_principal(binding)
    data = json.loads(bytes(reply.body))
    if reply.status_code != 200:
        raise ToolError(str(data.get("error", {}).get("message") or "MIZAN could not answer"))
    return Answer(answer=data["choices"][0]["message"]["content"] or "", chat_id=chat)


def build(host: ModuleType) -> StreamableHTTPSessionManager:
    """A new session manager for the server (each one's ``run()`` may be entered once),
    its calls served by ``host``, the app module (``api.main``) that builds it."""
    global _host
    _host = host
    mcp.streamable_http_app(
        json_response=True,
        stateless_http=True,
        # The SDK checks Host against localhost only by default; MIZAN is reached by its
        # public name, and a rebinding page has no credential to send: auth is a header.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return mcp.session_manager
