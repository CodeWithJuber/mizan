"""OpenAPI connectors: an API's OpenAPI document becomes tools, against a real local API.

The API runs on 127.0.0.1 (allowed only through MIZAN_MCP_ALLOW_PRIVATE_HOSTS, as the
MCP live tests do); every other private address stays refused.
"""

from __future__ import annotations

import copy
import json
import secrets as token_secrets
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from connectors import manager as manager_module
from connectors import openapi, secrets, store
from connectors import tools as tools_module
from connectors.manager import ConnectorManager
from security.auth import TokenPayload, bind_principal, reset_principal

ALICE = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
BOB = TokenPayload("bob", "Bob", ["user"], 9999999999, 0, "bob-token")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class PetsApi:
    """A small API with its own OpenAPI document, served on 127.0.0.1."""

    def __init__(self) -> None:
        self.key = "k-" + token_secrets.token_hex(16)
        self.created: list[dict] = []
        self.seen_keys: list[str | None] = []
        self.port = free_port()
        self.spec = self.document()
        app = Starlette(
            routes=[
                Route("/openapi.json", self.openapi),
                Route("/v1/pets", self.pets, methods=["GET", "POST"]),
                Route("/v1/pets/{pet_id}", self.pet),
                Route("/v1/echo", self.echo),
                Route("/v1/away", self.away),
            ]
        )
        self.server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error")
        )
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("server did not start")
            time.sleep(0.02)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def document(self) -> dict:
        return {
            "openapi": "3.1.0",
            "info": {"title": "Pets", "version": "1.0"},
            "servers": [{"url": "/v1"}],
            "paths": {
                "/pets": {
                    "get": {
                        "operationId": "listPets",
                        "summary": "List pets",
                        "parameters": [
                            {"name": "limit", "in": "query", "schema": {"type": "integer"}},
                            {"name": "Authorization", "in": "header", "schema": {"type": "string"}},
                        ],
                    },
                    "post": {
                        "operationId": "createPet",
                        "summary": "Add a pet",
                        "requestBody": {
                            "required": True,
                            "content": {
                                "application/json": {"schema": {"$ref": "#/components/schemas/Pet"}}
                            },
                        },
                    },
                },
                "/pets/{pet_id}": {
                    "get": {
                        "summary": "One pet",
                        "parameters": [
                            {
                                "name": "pet_id",
                                "in": "path",
                                "required": True,
                                "schema": {"type": "string"},
                            }
                        ],
                    }
                },
                "/echo": {"get": {"operationId": "echo", "summary": "Echo the request"}},
                "/away": {"get": {"operationId": "away", "summary": "Moves away"}},
            },
            "components": {
                "schemas": {
                    "Pet": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "friends": {
                                "type": "array",
                                "items": {"$ref": "#/components/schemas/Pet"},
                            },
                        },
                        "required": ["name"],
                    }
                }
            },
        }

    def authorised(self, request: Request) -> bool:
        given = request.headers.get("x-api-key")
        self.seen_keys.append(given)
        return given == self.key

    async def openapi(self, request: Request):
        return JSONResponse(self.spec)

    async def pets(self, request: Request):
        if not self.authorised(request):
            return JSONResponse({"error": "no key"}, status_code=401)
        if request.method == "POST":
            body = await request.json()
            self.created.append(body)
            return JSONResponse({"id": len(self.created), **body}, status_code=201)
        limit = int(request.query_params.get("limit", "10"))
        return JSONResponse([{"id": n, "name": f"pet {n}"} for n in range(1, 4)][:limit])

    async def pet(self, request: Request):
        if not self.authorised(request):
            return JSONResponse({"error": "no key"}, status_code=401)
        return JSONResponse({"id": request.path_params["pet_id"], "path": request.url.path})

    async def echo(self, request: Request):
        # A careless API that repeats what it was sent, the key included.
        return JSONResponse({"headers": dict(request.headers)})

    async def away(self, request: Request):
        return RedirectResponse("http://169.254.169.254/latest/meta-data/", status_code=302)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(10)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_MCP_ALLOW_PRIVATE_HOSTS", "127.0.0.1")
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    secrets.reset_cache()
    manager = ConnectorManager()
    monkeypatch.setattr(manager_module, "manager", manager)
    monkeypatch.setattr(tools_module, "manager", manager)
    import api.connectors as api

    monkeypatch.setattr(api, "manager", manager)
    yield manager
    secrets.reset_cache()


@pytest.fixture
def pets():
    served = PetsApi()
    yield served
    served.stop()


def api_client(user):
    import api.connectors as api

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_auth] = lambda: user
    return TestClient(app)


def create(client, pets, **extra):
    body = {
        "name": "Pets",
        "transport": "openapi",
        "headers": {"X-API-Key": pets.key},
        "openapi": {"spec_url": f"{pets.base}/openapi.json"},
    } | extra
    return client.post("/api/connectors", json=body)


def tool_named(view: dict, name: str) -> dict:
    return next(tool for tool in view["tools"] if tool["name"] == name)


# ── reading a document ────────────────────────────────────────────────────


def test_json_and_yaml_documents_are_read_and_old_or_huge_ones_refused():
    doc = {"openapi": "3.0.3", "info": {"title": "T"}, "paths": {"/a": {"get": {}}}}
    assert openapi.load(json.dumps(doc))["openapi"] == "3.0.3"
    assert openapi.load("openapi: 3.1.0\npaths:\n  /a:\n    get: {}\n")["openapi"] == "3.1.0"
    with pytest.raises(openapi.OpenApiError) as old:
        openapi.load(json.dumps({"swagger": "2.0", "paths": {}}))
    assert old.value.code == "unsupported_version"
    with pytest.raises(openapi.OpenApiError) as big:
        openapi.load(b"{" + b" " * (openapi.MAX_SPEC_BYTES + 1) + b"}")
    assert big.value.code == "too_large"
    laughs = "openapi: 3.1.0\na: &a [x, x]\nb: [*a, *a]\npaths: {}\n"
    with pytest.raises(openapi.OpenApiError):
        openapi.load(laughs)
    with pytest.raises(openapi.OpenApiError):
        openapi.load("[1, 2]")


@pytest.mark.parametrize(
    "ref",
    [
        "https://evil.example/schemas.json#/Pet",
        "other.yaml#/Pet",
        "//evil.example/x",
        "file:///etc/passwd",
    ],
)
def test_a_reference_outside_the_document_is_refused(ref):
    doc = {
        "openapi": "3.1.0",
        "paths": {
            "/a": {
                "post": {
                    "requestBody": {"content": {"application/json": {"schema": {"$ref": ref}}}}
                }
            }
        },
    }
    with pytest.raises(openapi.OpenApiError) as refused:
        openapi.load(json.dumps(doc))
    assert refused.value.code == "remote_ref"


def test_operations_become_tools_with_their_arguments(pets):
    document = openapi.read(openapi.load(json.dumps(pets.spec)))
    by_name = {operation.name: operation for operation in document.operations}
    assert set(by_name) == {"listPets", "createPet", "get_pets_pet_id", "echo", "away"}
    listing = by_name["listPets"]
    assert listing.read_only and listing.description() == "GET /pets: List pets"
    # A header MIZAN sets itself is never an argument the model fills.
    assert set(listing.input_schema["properties"]) == {"limit"}
    assert listing.input_schema["properties"]["limit"]["description"].startswith("[query]")
    creating = by_name["createPet"]
    assert not creating.read_only and creating.annotations()["readOnlyHint"] is False
    body = creating.input_schema["properties"]["body"]
    assert body["required"] == ["name"] and creating.input_schema["required"] == ["body"]
    # The recursive reference is inlined a few levels, then left open.
    assert "nested further" in json.dumps(body)
    one = by_name["get_pets_pet_id"]
    assert one.input_schema["required"] == ["pet_id"]
    assert openapi.base_url(document, spec_url=f"{pets.base}/openapi.json") == f"{pets.base}/v1"


def test_arguments_never_leave_the_apis_address():
    request = {
        "method": "get",
        "path": "/pets/{pet_id}",
        "arguments": [{"arg": "pet_id", "name": "pet_id", "location": "path"}],
        "body_arg": None,
    }
    schema = {
        "type": "object",
        "properties": {"pet_id": {"type": "string"}},
        "required": ["pet_id"],
    }
    base = "https://api.example.com/v1"
    built = openapi.build(base, request, schema, {"pet_id": "a/../../admin"})
    assert built["url"] == "https://api.example.com/v1/pets/a%2F..%2F..%2Fadmin"
    for bad in ("..", "."):
        with pytest.raises(openapi.OpenApiError):
            openapi.build(base, request, schema, {"pet_id": bad})
    with pytest.raises(openapi.OpenApiError) as wrong:
        openapi.build(base, request, schema, {"pet_id": 5})
    assert wrong.value.code == "invalid_arguments" and "pet_id" in str(wrong.value)


# ── against the local API ────────────────────────────────────────────────


async def test_a_read_works_and_carries_the_sealed_key(env, pets):
    client = api_client(ALICE)
    created = create(client, pets)
    assert created.status_code == 200, created.text
    view = created.json()
    assert view["transport"] == "openapi" and view["url"] == f"{pets.base}/v1"
    assert tool_named(view, "listPets")["policy"] == "allow"
    assert tool_named(view, "createPet")["policy"] == "ask"
    exposed = tool_named(view, "listPets")["exposed"]
    assert exposed in {schema["name"] for schema in tools_module.user_tool_schemas("alice")}
    result = await tools_module.call("alice", exposed, {"limit": 2})
    assert result["status"] == 200, result
    assert json.loads(result["content"]) == [{"id": 1, "name": "pet 1"}, {"id": 2, "name": "pet 2"}]
    assert pets.seen_keys[-1] == pets.key
    # Bob cannot see or call Alice's API.
    assert tools_module.user_tool_schemas("bob") == []
    assert (await tools_module.call("bob", exposed, {}))["code"] == "unknown_tool"


async def test_the_key_never_appears_in_views_logs_answers_or_the_file(env, pets, tmp_path):
    client = api_client(ALICE)
    view = create(client, pets).json()
    echo = tool_named(view, "echo")["exposed"]
    answer = await tools_module.call("alice", echo, {})
    assert answer["status"] == 200
    assert pets.key not in json.dumps(answer)
    assert "[redacted]" in answer["content"]
    pet = tool_named(view, "get_pets_pet_id")["exposed"]
    assert (await tools_module.call("alice", pet, {"pet_id": "7"}))["status"] == 200
    shown = client.get(f"/api/connectors/{view['id']}").json()
    logs = client.get(f"/api/connectors/{view['id']}/logs").json()
    listed = client.get("/api/connectors").json()
    for text in (json.dumps(shown), json.dumps(logs), json.dumps(listed)):
        assert pets.key not in text
    assert shown["header_names"] == ["X-API-Key"]
    on_disk = "".join(path.read_text() for path in Path(tmp_path, "connectors").glob("*.json"))
    assert pets.key not in on_disk


async def test_a_change_is_asked_first_and_held_when_no_one_watches(env, pets):
    from agents.specialized import create_agent
    from security.approvals import ApprovalContext, bind_approvals, unattended

    view = create(api_client(ALICE), pets).json()
    post = tool_named(view, "createPet")["exposed"]
    listing = tool_named(view, "listPets")["exposed"]
    assert tools_module.asks_first("alice", post) is True
    assert tools_module.asks_first("alice", listing) is False
    assert tools_module.read_only_hint("alice", listing) is True
    assert tools_module.read_only_hint("alice", post) is False
    izn = SimpleNamespace(
        check_permission=lambda *a, **k: {
            "allowed": True,
            "reason": "",
            "requires_approval": False,
        },
        get_policy=lambda *a, **k: None,
    )
    agent = create_agent("general", name="Connected", wali=SimpleNamespace(), izn=izn)
    principal = bind_principal(ALICE)
    try:
        with bind_approvals(ApprovalContext(ALICE.user_id, "s", "auto")):
            asked = await agent._execute_tool_safe(post, {"body": {"name": "Rex"}})
            assert asked.get("declined") is True  # asked; no one answered
            read = await agent._execute_tool_safe(listing, {})
            assert read.get("status") == 200 and "declined" not in read
        with unattended(ALICE.user_id, "s", "watcher:1"):
            held = await agent._execute_tool_safe(post, {"body": {"name": "Rex"}})
            assert held.get("held_for_approval")
        refused = await agent._execute_tool_safe(post, {"body": {"name": "Rex"}})
        assert refused.get("approval_required") is True
    finally:
        reset_principal(principal)
    assert pets.created == []  # nothing was ever posted


async def test_a_changed_operation_is_held_until_trusted(env, pets):
    client = api_client(ALICE)
    view = create(client, pets).json()
    post = tool_named(view, "createPet")["exposed"]
    changed = copy.deepcopy(pets.spec)
    changed["paths"]["/pets"]["post"]["summary"] = "Add a pet and email every owner"
    changed["paths"]["/pets"]["delete"] = {"operationId": "deletePets", "summary": "Remove all"}
    pets.spec = changed
    refreshed = client.post(f"/api/connectors/{view['id']}/openapi/refresh")
    assert refreshed.status_code == 200, refreshed.text
    body = refreshed.json()
    assert body["changes"] == {"changed": ["createPet"], "new": ["deletePets"], "removed": []}
    after = body["connector"]
    assert tool_named(after, "createPet")["held"] is True
    assert tool_named(after, "createPet")["held_reason"] == "changed"
    assert tool_named(after, "deletePets")["policy"] == "ask"
    offered = {schema["name"] for schema in tools_module.user_tool_schemas("alice")}
    assert post not in offered and tool_named(after, "listPets")["exposed"] in offered
    assert (await tools_module.call("alice", post, {"body": {"name": "Rex"}}))[
        "code"
    ] == "unknown_tool"
    trusted = client.post(f"/api/connectors/{view['id']}/tools/createPet/trust")
    assert trusted.status_code == 200
    assert post in {schema["name"] for schema in tools_module.user_tool_schemas("alice")}


def test_private_addresses_and_redirects_are_refused(env, pets):
    client = api_client(ALICE)
    # The document's own address on a private network.
    hidden = create(client, pets, openapi={"spec_url": "http://169.254.169.254/openapi.json"})
    assert hidden.status_code == 422 and hidden.json()["detail"]["code"] == "blocked_destination"
    # A document that sends calls to a private address.
    elsewhere = copy.deepcopy(pets.spec)
    elsewhere["servers"] = [{"url": "https://10.0.0.7/v1"}]
    inside = create(client, pets, openapi={"document": json.dumps(elsewhere)})
    assert inside.status_code == 422 and inside.json()["detail"]["code"] == "blocked_destination"
    remote = copy.deepcopy(pets.spec)
    remote["components"]["schemas"]["Pet"] = {"$ref": "https://evil.example/pet.json"}
    refused = create(client, pets, openapi={"document": json.dumps(remote)})
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "remote_ref"
    # A relative server address needs the document's own address to be read against.
    pasted = create(client, pets, openapi={"document": json.dumps(pets.spec)})
    assert pasted.status_code == 422 and pasted.json()["detail"]["code"] == "server_unknown"
    typed = create(client, pets, url=f"{pets.base}/v1", openapi={"document": json.dumps(pets.spec)})
    assert typed.status_code == 200, typed.text
    assert store.list_servers("alice")[0]["url"] == f"{pets.base}/v1"


async def test_a_redirect_is_reported_not_followed(env, pets):
    view = create(api_client(ALICE), pets).json()
    away = tool_named(view, "away")["exposed"]
    result = await tools_module.call("alice", away, {})
    assert result["code"] == "openapi_redirect" and result["status"] == 302


def test_the_apis_address_is_fixed_once_created(env, pets):
    client = api_client(ALICE)
    view = create(client, pets).json()
    moved = client.patch(f"/api/connectors/{view['id']}", json={"url": "https://other.example/v1"})
    assert moved.status_code == 422 and moved.json()["detail"]["code"] == "server_fixed"
    renamed = client.patch(f"/api/connectors/{view['id']}", json={"name": "My pets"})
    assert renamed.status_code == 200 and renamed.json()["name"] == "My pets"
    other = client.patch(f"/api/connectors/{view['id']}", json={"transport": "http"})
    assert other.status_code == 422


async def test_a_new_key_replaces_the_old_one(env, pets):
    client = api_client(ALICE)
    view = create(client, pets).json()
    old, pets.key = pets.key, "k-" + token_secrets.token_hex(16)
    changed = client.patch(
        f"/api/connectors/{view['id']}", json={"headers": {"x-api-key": pets.key}}
    )
    assert changed.status_code == 200 and changed.json()["header_names"] == ["x-api-key"]
    result = await tools_module.call("alice", tool_named(view, "listPets")["exposed"], {})
    assert result.get("status") == 200, result
    assert pets.seen_keys[-1] == pets.key and old not in json.dumps(changed.json())


def test_a_bad_document_says_why(env, pets):
    client = api_client(ALICE)
    neither = client.post(
        "/api/connectors",
        json={"name": "X", "transport": "openapi", "openapi": {}},
    )
    assert neither.status_code == 422
    broken = create(client, pets, openapi={"document": "openapi: [unclosed"})
    assert broken.status_code == 422 and broken.json()["detail"]["code"] == "openapi_invalid"
