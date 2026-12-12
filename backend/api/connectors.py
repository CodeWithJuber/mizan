"""Owner-scoped MCP connectors: add, connect (OAuth), test, browse, remove.

Every route acts on the signed-in user's own connectors. The OAuth callback and
MIZAN's client metadata document are public (an authorization server's browser
redirect carries no session); the callback page then completes the sign-in with
the person's own credential, so only the user who started it can finish it.
"""

from __future__ import annotations

import contextlib
import hashlib
import html
import os
import re
import time
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from api.artifacts import require_auth
from connectors import (
    agui_client,
    net_guard,
    openapi,
    openapi_reader,
    presets,
    registry,
    secrets,
    store,
)
from connectors.manager import (
    CALLBACK_PATH,
    METADATA_PATH,
    AuthorizationRequired,
    ConnectorError,
    acknowledge_tools,
    host_stdio_allowed,
    manager,
    openapi_snapshot,
    set_policy,
    trust_tool,
)
from security.auth import TokenPayload

router = APIRouter(prefix="/api/connectors", tags=["connectors"])
_HEADER_NAME = re.compile(r"^[A-Za-z0-9-]{1,100}$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,100}$")
_SCOPE = re.compile(r"^[\x21\x23-\x5B\x5D-\x7E]{1,200}$")  # RFC 6749 scope-token
_RUNNER_CHECK: dict[str, float | bool] = {"at": 0.0, "ok": False}

# agui: an outside agent speaking AG-UI 1.0, one tool `run` (connectors/agui_client.py);
# openapi: an API's OpenAPI document, one tool per operation (connectors/openapi.py)
Transport = Literal["http", "sse", "stdio", "agui", "openapi"]


def require_editor(user: TokenPayload = Depends(require_auth)) -> TokenPayload:
    if not user.has_min_role("user"):
        raise HTTPException(403, "Managing connectors requires the user or administrator role")
    return user


class OAuthClient(BaseModel):
    """A client registered with the authorization server beforehand (no dynamic
    registration): its ID, an optional secret (sealed) and the scopes to ask for."""

    client_id: str = Field(min_length=1, max_length=300)
    client_secret: str | None = Field(default=None, max_length=2000)
    scopes: list[str] = Field(default_factory=list, max_length=40)


class OpenApiSource(BaseModel):
    """Where an API connector's OpenAPI document comes from: its address, or the
    document itself (a file the person chose)."""

    spec_url: str | None = Field(default=None, min_length=1, max_length=500)
    document: str | None = Field(default=None, min_length=1, max_length=openapi.MAX_SPEC_BYTES)


class Timeouts(BaseModel):
    connect_s: int | None = Field(default=None, ge=1, le=600)
    call_s: int | None = Field(default=None, ge=1, le=3600)


class ConnectorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    transport: Transport
    url: str = Field(default="", max_length=500)
    headers: dict[str, str] = Field(default_factory=dict, max_length=20)
    command: str = Field(default="", max_length=200)
    args: list[str] = Field(default_factory=list, max_length=40)
    env: dict[str, str] = Field(default_factory=dict, max_length=40)
    source: str = Field(default="", max_length=200)
    oauth: OAuthClient | None = None
    timeouts: Timeouts | None = None
    openapi: OpenApiSource | None = None


class ConnectorUpdate(BaseModel):
    """Only the fields given change. ``headers``/``env`` merge per key (null removes
    a key); ``oauth: null`` removes a pre-registered client."""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    enabled: bool | None = None
    transport: Transport | None = None
    url: str | None = Field(default=None, max_length=500)
    command: str | None = Field(default=None, max_length=200)
    args: list[str] | None = Field(default=None, max_length=40)
    headers: dict[str, str | None] | None = Field(default=None, max_length=20)
    env: dict[str, str | None] | None = Field(default=None, max_length=40)
    oauth: OAuthClient | None = None
    timeouts: Timeouts | None = None
    disabled_tools: list[str] | None = Field(default=None, max_length=300)


class ToolName(BaseModel):
    tool: str = Field(min_length=1, max_length=200)


class ToolPolicy(BaseModel):
    tool: str = Field(min_length=1, max_length=200)
    policy: Literal["allow", "ask", "never"]


class ToolNames(BaseModel):
    tools: list[str] = Field(default_factory=list, max_length=300)


class PromptRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    arguments: dict[str, str] = Field(default_factory=dict, max_length=40)


class OAuthCompletion(BaseModel):
    state: str = Field(min_length=1, max_length=500)
    code: str = Field(min_length=1, max_length=4000)
    iss: str | None = Field(default=None, max_length=500)


def _validate_secrets(headers: dict | None, env: dict | None) -> None:
    for name, value in (headers or {}).items():
        if not _HEADER_NAME.match(name) or (
            value is not None and (len(value) > 4000 or "\n" in value or "\r" in value)
        ):
            raise HTTPException(422, f"Invalid header {name!r}")
    for name, value in (env or {}).items():
        if not _ENV_NAME.match(name) or (value is not None and len(value) > 4000):
            raise HTTPException(422, f"Invalid environment variable {name!r}")


def _validate_oauth(oauth: OAuthClient | None) -> None:
    if oauth is not None and any(not _SCOPE.match(scope) for scope in oauth.scopes):
        raise HTTPException(422, "Each OAuth scope is one word without spaces or quotes")


def _public_base(request: Request) -> str:
    configured = os.getenv("MIZAN_PUBLIC_URL", "").rstrip("/")
    return configured or str(request.base_url).rstrip("/")


def _owned(user: TokenPayload, server_id: str) -> dict:
    server = (
        store.get_server(user.user_id, server_id)
        if re.fullmatch(r"[0-9a-f]{32}", server_id)
        else None
    )
    if server is None:
        raise HTTPException(404, "Connector not found")
    owned: dict = server
    return owned


def _view(user_id: str, server: dict) -> dict:
    status, error = manager.live_status(user_id, server)
    view: dict = store.public(server, status=status, last_error=error)
    return view


def _sandbox_available() -> bool:
    from workspace import session_client

    return bool(session_client.available())


async def _runner_answers() -> bool:
    """The sandbox runner answers now (checked at most every 30 seconds)."""
    if not _sandbox_available():
        return False
    if time.monotonic() - float(_RUNNER_CHECK["at"]) < 30:
        return bool(_RUNNER_CHECK["ok"])
    from workspace import session_client

    try:
        await session_client.call("GET", "/health", timeout=3)
        ok = True
    except Exception:  # noqa: BLE001 - reported as unavailable
        ok = False
    _RUNNER_CHECK.update(at=time.monotonic(), ok=ok)
    return ok


async def _stop_sandbox(user_id: str, server: dict) -> None:
    if server.get("transport") != "stdio" or server.get("runtime") == "host":
        return
    from workspace import session_client

    if session_client.available():
        key = session_client.session_key(user_id, server["id"], kind="mcp")
        with contextlib.suppress(HTTPException):
            await session_client.call("DELETE", f"/sessions/{key}")


async def _check_remote(url: str, *, code: bool = False) -> None:
    try:
        await net_guard.check_url(url, require_https=True)
    except net_guard.BlockedDestination as exc:
        raise HTTPException(
            422, _code("blocked_destination", str(exc)) if code else str(exc)
        ) from None


def _code(code: str, message: str) -> dict:
    return {"code": code, "message": message}


async def _read_openapi(
    given: OpenApiSource | None, owner: str
) -> tuple[openapi.Document, dict, str]:
    """The API's document read from its address or as given: (operations, where it
    came from, its SHA-256), read in a bounded process of its own, never on the event
    loop. Raises HTTPException 422 with a typed code (429 while every reader is busy)."""
    if given is None or bool(given.spec_url) == bool(given.document):
        raise HTTPException(
            422, _code("spec_needed", "Give the API's OpenAPI document: its address or the file")
        )
    try:
        raw = (
            await openapi.fetch(given.spec_url) if given.spec_url else str(given.document).encode()
        )
        document = await openapi_reader.read(raw, owner=owner)
    except openapi.OpenApiError as exc:
        status = 429 if exc.code == "reader_busy" else 422
        raise HTTPException(status, _code(exc.code, str(exc))) from None
    return document, {"spec_url": given.spec_url or ""}, hashlib.sha256(raw).hexdigest()


def _store_operations(
    user_id: str, server: dict, document: openapi.Document, source: dict
) -> tuple[dict, dict]:
    """Keep the document's operations as the connector's tools; (server, changes)."""
    before = {tool.get("name") for tool in server.get("tools") or []}
    tools, pins, policies = openapi_snapshot(server, document)
    after = {tool["name"] for tool in tools}
    changes = {
        "changed": sorted(tool["name"] for tool in tools if tool.get("held") == "changed"),
        "new": sorted(after - before) if before else [],
        "removed": sorted(name for name in before - after if name),
    }
    spec_url = str(source.get("spec_url") or "")
    record = {
        # The address may carry a key in its query: kept sealed, shown without it.
        "spec": secrets.seal(spec_url) if spec_url else "",
        "spec_shown": store.shown_address(spec_url),
        "sha256": source.get("sha256", ""),
        "title": document.title,
        "version": document.version,
        "skipped": document.skipped,
        "read_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    updated = store.update_server(
        user_id, server["id"], tools=tools, pins=pins, pin_version=2, policies=policies,
        openapi=record,
    )  # fmt: skip
    return updated or server, changes


def _stdio_runtime(is_admin: bool) -> str:
    if host_stdio_allowed(is_admin):
        return "host"
    if not _sandbox_available():
        raise HTTPException(
            422,
            "Local (stdio) servers run in the sandbox runner, which this MIZAN server does not "
            "have; use a remote URL, or ask the administrator to set up the runner",
        )
    return "sandbox"


def _connector_error(exc: ConnectorError) -> HTTPException:
    return HTTPException(502, str(exc)[:300])


# ── listing, presets, registry ───────────────────────────────────────────


@router.get("")
async def list_connectors(user: TokenPayload = Depends(require_auth)):
    sandbox = _sandbox_available()
    return {
        "connectors": [_view(user.user_id, server) for server in store.list_servers(user.user_id)],
        "capabilities": {
            "remote": True,
            "host_stdio": host_stdio_allowed(user.has_role("admin")),
            "sandbox_stdio": sandbox,
            "runner_available": await _runner_answers() if sandbox else False,
        },
    }


@router.get("/presets")
async def list_presets(user: TokenPayload = Depends(require_auth)):
    """Curated connectors, each checked against the vendor's own documentation."""
    return {"presets": presets.presets()}


@router.get("/registry")
async def browse_registry(
    search: str = Query(default="", max_length=100),
    cursor: str = Query(default="", max_length=300),
    limit: int = Query(default=30, ge=1, le=100),
    user: TokenPayload = Depends(require_auth),
):
    try:
        return await registry.search(search, limit, cursor)
    except Exception:
        raise HTTPException(502, "The MCP Registry is unavailable right now") from None


@router.post("")
async def add_connector(body: ConnectorCreate, user: TokenPayload = Depends(require_editor)):
    _validate_secrets(body.headers, body.env)
    _validate_oauth(body.oauth)
    config = body.model_dump()
    config.pop("openapi", None)
    document: openapi.Document | None = None
    source: dict = {}
    if body.transport == "openapi":
        if body.oauth is not None:
            raise HTTPException(
                422,
                _code(
                    "oauth_not_supported",
                    "An API connector signs in with a header (its key), not OAuth",
                ),
            )
        document, source, digest = await _read_openapi(body.openapi, user.user_id)
        try:
            base = openapi.base_url(document, body.url, source.get("spec_url", ""))
        except openapi.OpenApiError as exc:
            raise HTTPException(422, _code(exc.code, str(exc))) from None
        await _check_remote(base, code=True)
        source |= {"sha256": digest}
        config.update(url=base, command="", args=[], env={}, oauth=None)
    elif body.transport == "agui":
        if body.oauth is not None:
            raise HTTPException(422, "An AG-UI agent signs in with headers, not OAuth")
        await _check_remote(body.url)
        config.update(command="", args=[], env={}, oauth=None)
    elif body.transport in {"http", "sse"}:
        await _check_remote(body.url)
        config.update(command="", args=[], env={})
    else:
        if not body.command.strip() or any(len(a) > 500 for a in body.args):
            raise HTTPException(422, "A command (and arguments up to 500 characters) is required")
        config["url"], config["headers"], config["oauth"] = "", {}, None
        config["runtime"] = _stdio_runtime(user.has_role("admin"))
    try:
        server = store.add_server(user.user_id, config)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if server["transport"] == "agui":
        # Its one tool is MIZAN's own: nothing to list or pin; it asks first by default.
        server = (
            store.update_server(user.user_id, server["id"], tools=[agui_client.tool(server)])
            or server
        )
    if document is not None:
        server = _store_operations(user.user_id, server, document, source)[0]
        manager.log(
            user.user_id, server["id"], f"[mizan] read {len(document.operations)} operations"
        )
    manager.log(user.user_id, server["id"], f"[mizan] added ({server['transport']})")
    return _view(user.user_id, server)


# ── OAuth (public browser return, CIMD, completion) ──────────────────────


@router.get("/oauth/client-metadata.json")
async def oauth_client_metadata(request: Request):
    """MIZAN's OAuth client metadata document (CIMD): its URL is MIZAN's client ID at
    authorization servers that accept client metadata documents."""
    base = _public_base(request)
    return {
        "client_id": base + METADATA_PATH,
        "client_name": "MIZAN",
        "client_uri": base,
        "redirect_uris": [base + CALLBACK_PATH],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "application_type": "web",
    }


_CALLBACK_SCRIPT = """
<script>
(async () => {
  const params = new URLSearchParams(location.search);
  const mark = document.getElementById("mark"), msg = document.getElementById("msg");
  const say = (ok, text) => { mark.textContent = ok ? "\\u2713" : "\\u2715"; msg.textContent = text; };
  const body = {state: params.get("state"), code: params.get("code"), iss: params.get("iss")};
  let token = null;
  try { token = localStorage.getItem("mizan_token"); } catch (e) {}
  if (!token) {
    // The app opens this window with no opener, so the code is never handed on: the
    // sign-in finishes only here, in the browser where the person is signed in.
    say(false, "Open this link in the browser where you are signed in to MIZAN, then connect again.");
    return;
  }
  try {
    const response = await fetch("/api/connectors/oauth/complete", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Authorization": "Bearer " + token},
      body: JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    const ok = response.ok && data.state === "connected";
    const error = ok ? null : (data.error || data.detail || "Authorization did not complete. Connect again.");
    say(ok, ok ? "Connected. You can close this window and return to MIZAN." : error);
    if (window.opener) {
      window.opener.postMessage(
        {type: "mizan:connector-oauth", state: data.state || "error", connector_id: data.connector_id || null, error},
        location.origin);
    }
    if (ok) setTimeout(() => window.close(), 1500);
  } catch (e) {
    say(false, "MIZAN could not be reached. Connect again.");
  }
})();
</script>
"""


def _page(mark: str, message: str, script: str = "", status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><meta charset=utf-8><title>MIZAN connector</title>"
        "<body style='font-family:system-ui;padding:2rem;max-width:32rem;margin:auto'>"
        f"<h1><span id=mark>{mark}</span> MIZAN</h1><p id=msg>{html.escape(message)}</p>"
        f"{script}</body>",
        status_code=status,
    )


@router.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback(
    state: str = Query(default="", max_length=500),
    code: str = Query(default="", max_length=4000),
    iss: str | None = Query(default=None, max_length=500),
    error: str = Query(default="", max_length=200),
):
    """Browser return from an authorization server.

    Public (the redirect carries no session). The page finishes the sign-in with the
    person's own MIZAN credential (``POST /oauth/complete``), and shows "Connected"
    only after MIZAN has exchanged the code for tokens."""
    if error:
        manager.oauth.fail(state, error)
        return _page("✕", f"Authorization was not granted ({error}).", status=400)
    if not (state and code) or manager.oauth.pending(state) is None:
        return _page(
            "✕",
            "This authorization link has expired or was already used. Connect again.",
            status=400,
        )
    return _page("…", "Finishing the connection…", _CALLBACK_SCRIPT)


@router.post("/oauth/complete")
async def oauth_complete(body: OAuthCompletion, user: TokenPayload = Depends(require_editor)):
    """Finish a sign-in this user started: MIZAN exchanges the code and answers once
    the connector is connected (or why not)."""
    pending = manager.oauth.pending(body.state)
    if pending is None or pending.user_id != user.user_id:
        raise HTTPException(404, "This authorization has expired or was started by another account")
    server_id = pending.server_id
    if not manager.oauth.complete(body.state, body.code, body.iss, user_id=user.user_id):
        raise HTTPException(404, "This authorization has expired or was already used")
    result = await manager.wait_oauth(user.user_id, server_id, timeout=30)
    return {**result, "connector_id": server_id}


# ── one connector ─────────────────────────────────────────────────────────


@router.get("/{server_id}")
async def get_connector(server_id: str, user: TokenPayload = Depends(require_auth)):
    return _view(user.user_id, _owned(user, server_id))


def _merge(current: dict, changes: dict | None) -> dict:
    merged = dict(current)
    for name, value in (changes or {}).items():
        for existing in [key for key in merged if key.lower() == name.lower()]:
            merged.pop(existing)
        if value is not None:
            merged[name] = value
    return merged


@router.patch("/{server_id}")
async def update_connector(
    server_id: str, body: ConnectorUpdate, user: TokenPayload = Depends(require_editor)
):
    server = _owned(user, server_id)
    given = body.model_fields_set
    _validate_secrets(body.headers, body.env)
    _validate_oauth(body.oauth)
    headers, env, _ = store.secrets_of(server) if store.secrets_readable(server) else ({}, {}, {})
    changes: dict = {}
    transport = body.transport or server.get("transport")
    if body.name is not None:
        changes["name"] = body.name[:60]
    if body.enabled is not None:
        changes["enabled"] = body.enabled
    if body.disabled_tools is not None:
        changes["disabled_tools"] = list(dict.fromkeys(body.disabled_tools))
    if body.timeouts is not None:
        # Given limits change; one given as null goes back to its default.
        merged = dict(server.get("timeouts") or {})
        for key in body.timeouts.model_fields_set:
            value = getattr(body.timeouts, key)
            if value:
                merged[key] = value
            else:
                merged.pop(key, None)
        changes["timeouts"] = merged
    drop_tokens = False
    if "openapi" in (transport, server.get("transport")):
        if transport != server.get("transport"):
            raise HTTPException(
                422, _code("transport_fixed", "An API connector stays one; add the other kind anew")
            )
        if body.url is not None and body.url.rstrip("/") != server.get("url"):
            raise HTTPException(
                422,
                _code(
                    "server_fixed",
                    "An API connector's address is fixed when it is created; add it again "
                    "to use another address",
                ),
            )
        if "oauth" in given and body.oauth is not None:
            raise HTTPException(
                422, _code("oauth_not_supported", "An API connector signs in with a header")
            )
        if body.headers is not None:
            changes["headers"] = _merge(headers, body.headers)
    elif transport == "agui":
        if "oauth" in given and body.oauth is not None:
            raise HTTPException(422, "An AG-UI agent signs in with headers, not OAuth")
        url = body.url if body.url is not None else server.get("url", "")
        if transport != server.get("transport") or url != server.get("url"):
            await _check_remote(url)
        changes.update(
            transport="agui", url=url, command="", args=[], env={}, runtime="",
            oauth_config={}, oauth_secret="",
        )  # fmt: skip
        drop_tokens = server.get("transport") != "agui" or bool(server.get("oauth_config"))
        if body.headers is not None:
            changes["headers"] = _merge(headers, body.headers)
        changes["tools"] = [agui_client.tool({**server, **changes})]
    elif transport in {"http", "sse"}:
        url = body.url if body.url is not None else server.get("url", "")
        if transport != server.get("transport") or url != server.get("url"):
            await _check_remote(url)
        if url != server.get("url") or server.get("transport") == "stdio":
            drop_tokens = True
        changes.update(transport=transport, url=url, command="", args=[], env={}, runtime="")
        if server.get("transport") == "agui":
            changes["tools"] = []  # listed by the MCP server when it connects
        if body.headers is not None:
            changes["headers"] = _merge(headers, body.headers)
        if "oauth" in given:
            config = server.get("oauth_config") or {}
            if body.oauth is None:
                changes.update(oauth_config={}, oauth_secret="")
                drop_tokens = drop_tokens or bool(config)
            else:
                same_client = body.oauth.client_id == config.get("client_id")
                changes["oauth_config"] = {"client_id": body.oauth.client_id} | (
                    {"scopes": body.oauth.scopes} if body.oauth.scopes else {}
                )
                if body.oauth.client_secret is not None:
                    changes["oauth_secret"] = body.oauth.client_secret
                elif not same_client:
                    changes["oauth_secret"] = ""
                if not same_client or body.oauth.scopes != list(config.get("scopes") or []):
                    drop_tokens = True
    else:
        command = body.command if body.command is not None else server.get("command", "")
        args = body.args if body.args is not None else list(server.get("args") or [])
        if not str(command).strip() or any(len(a) > 500 for a in args):
            raise HTTPException(422, "A command (and arguments up to 500 characters) is required")
        changes.update(transport="stdio", command=command, args=args[:40], url="", headers={})
        if server.get("transport") == "agui":
            changes["tools"] = []
        if server.get("transport") != "stdio":
            changes["runtime"] = _stdio_runtime(user.has_role("admin"))
            changes.update(oauth_config={}, oauth_secret="")
            drop_tokens = True
        if body.env is not None:
            changes["env"] = _merge(env, body.env)
    if drop_tokens:
        changes["oauth"] = {}
    reconnect = bool(
        given
        & {"enabled", "transport", "url", "command", "args", "headers", "env", "oauth", "timeouts"}
    )
    if reconnect:
        await manager.disconnect(user.user_id, server_id)
        if body.enabled is False or changes.get("transport") != server.get("transport"):
            await _stop_sandbox(user.user_id, server)
    updated = store.update_server(user.user_id, server_id, **changes) or server
    manager.log(user.user_id, server_id, f"[mizan] settings changed: {', '.join(sorted(given))}")
    return _view(user.user_id, updated)


@router.delete("/{server_id}")
async def delete_connector(server_id: str, user: TokenPayload = Depends(require_editor)):
    server = _owned(user, server_id)
    await manager.disconnect(user.user_id, server_id)
    await _stop_sandbox(user.user_id, server)
    store.delete_server(user.user_id, server_id)
    manager.forget(user.user_id, server_id)
    return {"deleted": server_id}


@router.post("/{server_id}/connect")
async def connect_connector(
    server_id: str, request: Request, user: TokenPayload = Depends(require_editor)
):
    """Connect now; OAuth servers return an authorization URL to open in a new window."""
    if _owned(user, server_id).get("transport") in {"agui", "openapi"}:
        # Nothing to open: each call to an AG-UI agent or an API is a request of its own.
        return {"status": "connected", "connector": _view(user.user_id, _owned(user, server_id))}
    store.update_server(user.user_id, server_id, callback_url=_public_base(request) + CALLBACK_PATH)
    await manager.disconnect(user.user_id, server_id)
    try:
        connection = await manager.connect(
            user.user_id, server_id, interactive=True, raise_on_timeout=False
        )
    except AuthorizationRequired:
        raise HTTPException(409, "Authorization is required; try Connect again") from None
    except ConnectorError as exc:
        raise _connector_error(exc) from None
    server = _view(
        user.user_id, store.get_server(user.user_id, server_id) or _owned(user, server_id)
    )
    if connection.alive:
        return {"status": "connected", "connector": server}
    if connection.auth_url:
        return {
            "status": "authorization_required",
            "authorization_url": connection.auth_url,
            "connector": server,
        }
    return {"status": "connecting", "connector": server}


@router.post("/{server_id}/openapi/refresh")
async def refresh_openapi(
    server_id: str,
    body: OpenApiSource | None = None,
    user: TokenPayload = Depends(require_editor),
):
    """Read an API connector's document again (from its address, or a new file).
    Operations whose description, schema or method changed are held until trusted;
    new ones are offered and ask first; the address the calls go to never moves."""
    server = _owned(user, server_id)
    if server.get("transport") != "openapi":
        raise HTTPException(422, _code("not_openapi", "This connector is not an API connector"))
    record = server.get("openapi")
    record = record if isinstance(record, dict) else {}
    if body is None or not (body.spec_url or body.document):
        spec_url = secrets.unseal(record.get("spec", ""), "") or ""
        if not spec_url:
            raise HTTPException(
                422, _code("spec_needed", "This API was added from a file: give the new file")
            )
        body = OpenApiSource(spec_url=spec_url)
    document, source, digest = await _read_openapi(body, user.user_id)
    server, changes = _store_operations(user.user_id, server, document, source | {"sha256": digest})
    manager.log(
        user.user_id,
        server_id,
        f"[mizan] read again: {len(changes['changed'])} changed, {len(changes['new'])} new, "
        f"{len(changes['removed'])} removed",
    )
    return {"connector": _view(user.user_id, server), "changes": changes}


@router.get("/{server_id}/oauth/status")
async def connector_oauth_status(server_id: str, user: TokenPayload = Depends(require_auth)):
    """For the sign-in window: pending · connected · error (with why)."""
    return manager.oauth_status(user.user_id, _owned(user, server_id))


@router.post("/{server_id}/signout")
async def signout_connector(server_id: str, user: TokenPayload = Depends(require_editor)):
    """Revoke the OAuth tokens where the server allows it, and forget them."""
    _owned(user, server_id)
    await manager.signout(user.user_id, server_id)
    return {"ok": True}


@router.post("/{server_id}/test")
async def test_connector(server_id: str, user: TokenPayload = Depends(require_editor)):
    """Connect, list the tools and ping: ``{ok, latency_ms, tools, error?}``."""
    _owned(user, server_id)
    return await manager.test(user.user_id, server_id)


@router.get("/{server_id}/logs")
async def connector_logs(server_id: str, user: TokenPayload = Depends(require_auth)):
    """The last 200 lines: connections, errors, the server's own log messages and,
    for a process on the host, what it wrote to stderr."""
    _owned(user, server_id)
    return {"lines": manager.log_lines(user.user_id, server_id)}


@router.get("/{server_id}/resources")
async def connector_resources(server_id: str, user: TokenPayload = Depends(require_auth)):
    _owned(user, server_id)
    try:
        return {"resources": await manager.list_resources(user.user_id, server_id)}
    except AuthorizationRequired:
        raise HTTPException(409, "Sign in first: press Connect") from None
    except ConnectorError as exc:
        raise _connector_error(exc) from None
    except Exception as exc:  # noqa: BLE001 - the server's own error
        raise HTTPException(502, str(exc)[:300]) from None


@router.get("/{server_id}/prompts")
async def connector_prompts(server_id: str, user: TokenPayload = Depends(require_auth)):
    _owned(user, server_id)
    try:
        return {"prompts": await manager.list_prompts(user.user_id, server_id)}
    except AuthorizationRequired:
        raise HTTPException(409, "Sign in first: press Connect") from None
    except ConnectorError as exc:
        raise _connector_error(exc) from None
    except Exception as exc:  # noqa: BLE001 - the server's own error
        raise HTTPException(502, str(exc)[:300]) from None


@router.post("/{server_id}/prompts/get")
async def connector_prompt(
    server_id: str, body: PromptRequest, user: TokenPayload = Depends(require_editor)
):
    """One prompt filled in with its arguments: ``{description, messages: [{role, text}]}``."""
    _owned(user, server_id)
    try:
        return await manager.get_prompt(user.user_id, server_id, body.name, body.arguments)
    except AuthorizationRequired:
        raise HTTPException(409, "Sign in first: press Connect") from None
    except ConnectorError as exc:
        raise _connector_error(exc) from None
    except Exception as exc:  # noqa: BLE001 - the server's own error
        raise HTTPException(502, str(exc)[:300]) from None


@router.post("/{server_id}/tools/trust")
async def trust_connector_tool_named(
    server_id: str, body: ToolName, user: TokenPayload = Depends(require_editor)
):
    """Accept a tool Amanah held (it changed, or it instructs the AI), as it is now."""
    _owned(user, server_id)
    server = trust_tool(user.user_id, server_id, body.tool)
    if server is None:
        raise HTTPException(404, "No such tool")
    return _view(user.user_id, server)


@router.post("/{server_id}/tools/policy")
async def connector_tool_policy(
    server_id: str, body: ToolPolicy, user: TokenPayload = Depends(require_editor)
):
    """allow (default) · ask (a person approves each call, in any mode) · never (not offered)."""
    _owned(user, server_id)
    server = set_policy(user.user_id, server_id, body.tool, body.policy)
    if server is None:
        raise HTTPException(404, "No such tool")
    return _view(user.user_id, server)


@router.post("/{server_id}/tools/ack")
async def acknowledge_connector_tools(
    server_id: str, body: ToolNames, user: TokenPayload = Depends(require_editor)
):
    """The person has seen these new tools (their ``new`` mark is cleared)."""
    owned = _owned(user, server_id)
    server = acknowledge_tools(user.user_id, server_id, body.tools)
    return _view(user.user_id, server or owned)


@router.post("/{server_id}/tools/{tool_name}/trust")
async def trust_connector_tool(
    server_id: str, tool_name: str, user: TokenPayload = Depends(require_editor)
):
    """Accept a held tool, named in the path (kept for older clients)."""
    _owned(user, server_id)
    server = trust_tool(user.user_id, server_id, tool_name)
    if server is None:
        raise HTTPException(404, "No such tool")
    return _view(user.user_id, server)


@router.post("/{server_id}/disconnect")
async def disconnect_connector(server_id: str, user: TokenPayload = Depends(require_editor)):
    owned = _owned(user, server_id)
    await manager.disconnect(user.user_id, server_id)
    updated = store.update_server(user.user_id, server_id, status="disconnected") or owned
    return _view(user.user_id, updated)
