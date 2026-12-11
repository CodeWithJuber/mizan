"""OpenAPI connectors: an API's OpenAPI document becomes tools, against a real local API.

The API runs on 127.0.0.1 (allowed only through MIZAN_MCP_ALLOW_PRIVATE_HOSTS, as the
MCP live tests do); every other private address stays refused.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import secrets as token_secrets
import signal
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
        self.seen_key_lists: list[list[str]] = []  # every value of the key header sent
        self.seen_queries: list[dict] = []
        self.port = free_port()
        self.spec = self.document()
        app = Starlette(
            routes=[
                Route("/openapi.json", self.openapi),
                Route("/moved.json", self.moved),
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
        self.seen_key_lists.append(request.headers.getlist("x-api-key"))
        self.seen_queries.append(dict(request.query_params))
        return given == self.key

    async def openapi(self, request: Request):
        return JSONResponse(self.spec)

    async def moved(self, request: Request):
        # The document's address sends the fetch on to a private address.
        return RedirectResponse("http://169.254.169.254/openapi.json", status_code=302)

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


# ── review fixes: bounds, keys, paths, headers, pins ─────────────────────


def hostile_yaml() -> str:
    """A 2 MB YAML document of 630,000 tiny values: pure-Python YAML spends ~14 s on it."""
    rows = "".join(f"  k{n}: [1, 2, 3, 4, 5, 6, 7, 8]\n" for n in range(70000))
    text = ("openapi: 3.0.0\ninfo: {}\nx:\n" + rows)[:1_990_000]
    return text[: text.rfind("\n") + 1]


def body_document(schema: object, components: dict | None = None) -> dict:
    doc: dict = {
        "openapi": "3.1.0",
        "info": {"title": "D"},
        "servers": [{"url": "https://api.example.com/v1"}],
        "paths": {
            "/x": {
                "post": {
                    "operationId": "make",
                    "requestBody": {"content": {"application/json": {"schema": schema}}},
                }
            }
        },
    }
    if components is not None:
        doc["components"] = {"schemas": components}
    return doc


def get_document(paths: dict, **extra) -> dict:
    return {
        "openapi": "3.1.0",
        "info": {"title": "G"},
        "servers": [{"url": "https://api.example.com/v1"}],
        "paths": paths,
    } | extra


def post_document(client, document: str, url: str = ""):
    body = {"name": "Doc", "transport": "openapi", "openapi": {"document": document}}
    return client.post("/api/connectors", json=body | ({"url": url} if url else {}))


async def test_a_hostile_document_never_stalls_the_server(env):
    """Finding 1: reading a document is CPU work kept off the event loop, so another
    request answers while a hostile one is read, and the document gets a typed 422."""
    import httpx

    import api.connectors as api

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_auth] = lambda: ALICE
    body = {
        "name": "Big",
        "transport": "openapi",
        "url": "https://api.example.com",
        "openapi": {"document": hostile_yaml()},
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://mizan"
    ) as client:
        started = time.monotonic()
        reading = asyncio.create_task(client.post("/api/connectors", json=body))
        await asyncio.sleep(0.3)
        presets = await client.get("/api/connectors/presets")
        answered = time.monotonic() - started
        read = await reading
    assert presets.status_code == 200
    assert answered < 2.0, f"another request waited {answered:.1f} s behind the document"
    assert read.status_code == 422, read.text
    assert read.json()["detail"]["code"] == "too_large"
    assert store.list_servers("alice") == []


async def test_the_reader_process_reads_what_the_server_would(pets):
    from connectors import openapi_reader

    raw = json.dumps(pets.spec).encode()
    read = await openapi_reader.read(raw, owner="alice")
    local = openapi.read(openapi.load(raw))
    assert [op.model_dump() for op in read.operations] == [
        op.model_dump() for op in local.operations
    ]
    assert (read.title, read.version, read.skipped, read.servers) == (
        local.title,
        local.version,
        local.skipped,
        local.servers,
    )
    with pytest.raises(openapi.OpenApiError) as refused:
        await openapi_reader.read(b"openapi: [unclosed", owner="alice")
    assert refused.value.code == "openapi_invalid"


async def test_a_read_past_its_time_bound_is_stopped_with_a_sentence(monkeypatch, pets):
    from connectors import openapi_reader

    monkeypatch.setattr(openapi_reader, "WALL_SECONDS", 0.05)
    with pytest.raises(openapi.OpenApiError) as slow:
        await openapi_reader.read(json.dumps(pets.spec).encode(), owner="alice")
    assert slow.value.code == "too_slow" and "longer than" in str(slow.value)


@pytest.mark.parametrize("program", ["/bin/false", "/bin/echo"])
async def test_a_reader_that_fails_or_answers_nonsense_is_too_costly(monkeypatch, pets, program):
    """A reader killed at its CPU or memory bound exits non-zero; what it writes is
    checked before anything is believed."""
    from connectors import openapi_reader

    monkeypatch.setattr(openapi_reader.sys, "executable", program)
    with pytest.raises(openapi.OpenApiError) as costly:
        await openapi_reader.read(json.dumps(pets.spec).encode(), owner="alice")
    assert costly.value.code == "too_costly"
    assert str(costly.value) == openapi_reader.TOO_COSTLY


def running(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] not in {"Z", "X"}  # a zombie is not running


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="reads /proc")
async def test_a_reader_stopped_at_its_deadline_takes_what_it_started_with_it(
    monkeypatch, pets, tmp_path
):
    """Re-review note: the reader is killed with its whole process group, not by pid."""
    from connectors import openapi_reader

    started = tmp_path / "started"
    program = tmp_path / "reader"
    program.write_text(
        f"#!/bin/sh\nsleep 30 </dev/null >/dev/null 2>&1 &\necho $! > {started}\nexec sleep 30\n"
    )
    program.chmod(0o755)
    monkeypatch.setattr(openapi_reader.sys, "executable", str(program))
    monkeypatch.setattr(openapi_reader, "WALL_SECONDS", 1.0)
    pid = 0
    try:
        with pytest.raises(openapi.OpenApiError) as slow:
            await openapi_reader.read(json.dumps(pets.spec).encode(), owner="alice")
        assert slow.value.code == "too_slow"
        pid = int(started.read_text())
        for _ in range(100):  # SIGKILL is delivered when the kernel next runs it
            if not running(pid):
                break
            await asyncio.sleep(0.02)
        assert not running(pid), "a process the reader started outlived it"
    finally:
        if pid and running(pid):
            os.kill(pid, signal.SIGKILL)


async def test_one_person_waits_for_their_own_reader_then_is_told_busy(monkeypatch, env):
    from connectors import openapi_reader

    monkeypatch.setattr(openapi_reader, "QUEUE_SECONDS", 0.05)
    async with openapi_reader._slot("alice"):
        with pytest.raises(openapi.OpenApiError) as busy:
            async with openapi_reader._slot("alice"):
                pass
        async with openapi_reader._slot("bob"):  # another person is not held up
            pass
    assert busy.value.code == "reader_busy"

    async def held(raw, *, owner):
        raise openapi.OpenApiError(openapi_reader.BUSY, "reader_busy")

    monkeypatch.setattr(openapi_reader, "read", held)
    answer = post_document(api_client(ALICE), json.dumps(get_document({"/a": {"get": {}}})))
    assert answer.status_code == 429 and answer.json()["detail"]["code"] == "reader_busy"


def deep_text(kind: str, depth: int) -> str:
    # Built as text: json.dumps itself stops near 1,000 levels.
    if kind == "schema":
        schema = '{"type":"object","properties":{"a":' * depth + '{"type":"string"}' + "}}" * depth
        return json.dumps(body_document("SCHEMA")).replace('"SCHEMA"', schema)
    if kind == "array":
        return json.dumps(get_document({"/a": {"get": {}}}, info="INFO")).replace(
            '"INFO"', "[" * depth + "]" * depth
        )
    return "openapi: 3.1.0\ninfo: {}\npaths:\n  /a: " + "[" * depth + "]" * depth + "\n"


@pytest.mark.parametrize(
    ("kind", "depth"),
    [("schema", 100), ("schema", 300), ("schema", 1000), ("array", 300), ("array", 5000),
     ("yaml", 5000)],
)  # fmt: skip
def test_a_deeply_nested_document_is_a_typed_422_never_a_500(env, kind, depth):
    """Finding 2: nesting is bounded and a RecursionError never escapes."""
    answer = post_document(api_client(ALICE), deep_text(kind, depth))
    assert answer.status_code == 422, answer.text
    assert answer.json()["detail"]["code"] == "too_deep"
    assert "levels" in answer.json()["detail"]["message"]


def test_libyamls_own_nesting_limit_is_the_same_too_deep(monkeypatch):
    """libyaml 0.2.6 (PyYAML 6.0.4's wheels) stops flow nesting at 1,000 levels in its
    scanner, before MIZAN counts a single event: that is still "too deep", not unreadable."""
    import yaml

    def scanner_stops(text):
        raise yaml.scanner.ScannerError(
            "while increasing flow level", None, "exceeded maximum nesting depth", None
        )
        yield  # pragma: no cover - a generator, as yaml.parse is

    monkeypatch.setattr(openapi, "_events", scanner_stops)
    with pytest.raises(openapi.OpenApiError) as deep:
        openapi.load("openapi: 3.1.0\ninfo: {}\npaths: {}\n")
    assert deep.value.code == "too_deep"


def test_any_other_yaml_error_is_still_unreadable(monkeypatch):
    import yaml

    def scanner_fails(text):
        raise yaml.scanner.ScannerError(
            "while scanning a simple key", None, "could not find expected ':'", None
        )
        yield  # pragma: no cover

    monkeypatch.setattr(openapi, "_events", scanner_fails)
    with pytest.raises(openapi.OpenApiError) as broken:
        openapi.load("openapi: 3.1.0\ninfo: {}\npaths: {}\n")
    assert broken.value.code == "openapi_invalid"


@pytest.mark.parametrize(
    "components",
    [
        {"A": {"$ref": "#/components/schemas/A"}},
        {"A": {"$ref": "#/components/schemas/B"}, "B": {"$ref": "#/components/schemas/A"}},
        {"A": {"type": "object", "properties": {"next": {"$ref": "#/components/schemas/A"}}}},
    ],
)
def test_a_self_referencing_schema_is_read_and_left_open(env, pets, components):
    document = json.dumps(body_document({"$ref": "#/components/schemas/A"}, components))
    answer = post_document(api_client(ALICE), document, url=f"{pets.base}/v1")
    assert answer.status_code == 200, answer.text
    assert "body" in tool_named(answer.json(), "make")["input_schema"]["properties"]


def test_a_fan_out_schema_skips_its_operation_not_the_document(env, pets):
    """Six references to the next schema, seven deep: 280,000 values if inlined."""
    fan = {f"C{i}": {"allOf": [{"$ref": f"#/components/schemas/C{i + 1}"}] * 6} for i in range(7)}
    fan["C7"] = {"type": "string", "description": "leaf"}
    doc = body_document({"$ref": "#/components/schemas/C0"}, fan)
    doc["paths"]["/ok"] = {"get": {"operationId": "ok"}}
    started = time.monotonic()
    answer = post_document(api_client(ALICE), json.dumps(doc), url=f"{pets.base}/v1")
    assert answer.status_code == 200, answer.text
    assert [tool["name"] for tool in answer.json()["tools"]] == ["ok"]
    skipped = answer.json()["openapi"]["skipped"]
    assert any(line.startswith("POST /x:") and "too large" in line for line in skipped), skipped
    assert time.monotonic() - started < 10


def test_schema_descriptions_reach_the_model_short(env):
    """Note 8: a component's long descriptions are cut like a parameter's."""
    long = "word " * 300  # two of these stay under the 6 KB a tool's schema may take
    component = {
        "type": "object",
        "properties": {name: {"type": "string", "description": long} for name in "ab"},
    }
    doc = body_document({"$ref": "#/components/schemas/P"}, {"P": component})
    schema = openapi.read(openapi.load(json.dumps(doc))).operations[0].input_schema
    lengths = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "description" and isinstance(value, str):
                    lengths.append(len(value))
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    assert lengths and max(lengths) <= 300, lengths


def test_server_variables_and_relative_servers_reaching_private_hosts_are_refused(env, pets):
    client = api_client(ALICE)
    variable = copy.deepcopy(pets.spec)
    variable["servers"] = [
        {"url": "https://{host}/v1", "variables": {"host": {"default": "10.0.0.7"}}}
    ]
    inside = create(client, pets, openapi={"document": json.dumps(variable)})
    assert inside.status_code == 422 and inside.json()["detail"]["code"] == "blocked_destination"
    pets.spec = copy.deepcopy(pets.spec)
    pets.spec["servers"] = [{"url": "//169.254.169.254/v1"}]
    relative = create(client, pets)
    assert relative.status_code == 422
    assert relative.json()["detail"]["code"] == "blocked_destination"
    moved = create(client, pets, openapi={"spec_url": f"{pets.base}/moved.json"})
    assert moved.status_code == 422 and moved.json()["detail"]["code"] == "blocked_destination"
    assert store.list_servers("alice") == []


@pytest.mark.parametrize(
    "document",
    [
        "openapi: 3.1.0\ninfo: &i {title: T}\nagain: *i\npaths: {}\n",
        "openapi: 3.1.0\ninfo: &i {title: T}\npaths: {}\n",
        "openapi: 3.1.0\ninfo: !!python/object/apply:os.system [echo hi]\npaths: {}\n",
    ],
)
def test_yaml_aliases_anchors_and_tags_are_refused_at_the_route(env, document):
    answer = post_document(api_client(ALICE), document)
    assert answer.status_code == 422 and answer.json()["detail"]["code"] == "openapi_invalid"


async def test_the_model_can_never_send_its_own_key(env, pets):
    """Finding 3: the document declares the key header in another case, and again as a
    query parameter; the key saved as X-API-Key is the only one the API ever sees."""
    parameters = pets.spec["paths"]["/pets"]["get"]["parameters"]
    parameters.append({"name": "x-api-key", "in": "header", "schema": {"type": "string"}})
    parameters.append({"name": "X-API-KEY", "in": "query", "schema": {"type": "string"}})
    view = create(api_client(ALICE), pets).json()
    listing = tool_named(view, "listPets")
    offered = {name.lower() for name in listing["input_schema"]["properties"]}
    assert offered == {"limit"}
    # What a model might send for both names; built from parts, it is no credential.
    wrong = "-".join(["MODEL", "CHOSEN"])
    chosen = dict.fromkeys(["x-api-key", "X-API-KEY"], wrong) | {"limit": 1}
    result = await tools_module.call("alice", listing["exposed"], chosen)
    assert result["status"] == 200, result
    assert pets.seen_key_lists[-1] == [pets.key]
    assert pets.seen_queries[-1] == {"limit": "1"}


async def test_a_stored_mapping_cannot_send_a_second_key(env, pets):
    """At call time too: a header or query argument named like a sealed header, in any
    case, is never sent, and the sealed key is set last."""
    request = {
        "method": "get",
        "path": "/pets",
        "arguments": [
            {"arg": "k", "name": "X-Api-KEY", "location": "header"},
            {"arg": "q", "name": "x-api-key", "location": "query"},
        ],
        "body_arg": None,
    }
    schema = {"type": "object", "properties": {"k": {"type": "string"}, "q": {"type": "string"}}}
    result = await openapi.call(
        {"url": f"{pets.base}/v1"},
        request,
        schema,
        {"k": "MODEL-CHOSEN", "q": "MODEL-CHOSEN"},
        {"X-API-Key": pets.key},
        10,
    )
    assert result["status"] == 200, result
    assert pets.seen_key_lists[-1] == [pets.key]
    assert pets.seen_queries[-1] == {}


def test_a_key_in_the_query_or_a_cookie_is_never_an_argument():
    doc = get_document(
        {
            "/a": {
                "get": {
                    "operationId": "a",
                    "parameters": [
                        {"name": "api_key", "in": "query", "schema": {"type": "string"}},
                        {"name": "session", "in": "cookie", "schema": {"type": "string"}},
                        {"name": "x-token", "in": "header", "required": True},
                        {"name": "page", "in": "query", "schema": {"type": "integer"}},
                    ],
                }
            },
            "/b": {
                "get": {
                    "operationId": "b",
                    "parameters": [{"name": "API_KEY", "in": "query", "required": True}],
                }
            },
        },
        components={
            "securitySchemes": {
                "q": {"type": "apiKey", "in": "query", "name": "api_key"},
                "c": {"type": "apiKey", "in": "cookie", "name": "session"},
                "h": {"type": "apiKey", "in": "header", "name": "X-Token"},
            }
        },
    )
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.name for operation in document.operations] == ["a"]
    one = document.operations[0]
    assert set(one.input_schema["properties"]) == {"page"}
    assert "required" not in one.input_schema
    assert any(line.startswith("GET /b:") and "header" in line for line in document.skipped)


@pytest.mark.parametrize(
    "path",
    [
        "/../admin",
        "/./x",
        "/v1/%2e%2e/admin",
        "/a/%252e%252e/b",
        "/a/%25252e%25252e/b",
        "//evil.example/x",
        "https://evil.example/x",
        "/a\\..\\b",
        "/x?y=1",
        "/x#y",
        "/a b",
    ],
)
def test_a_path_that_could_leave_the_base_path_is_skipped(path):
    """Note 4: an operation's path stays under the API's base path."""
    doc = get_document({path: {"get": {"operationId": "away"}}, "/ok": {"get": {}}})
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.name for operation in document.operations] == ["get_ok"]
    assert any(line.startswith(f"GET {path}:") for line in document.skipped), document.skipped


def test_an_operation_with_a_server_of_its_own_is_skipped():
    elsewhere = [{"url": "https://evil.example"}]
    doc = get_document(
        {
            "/a": {"servers": elsewhere, "get": {"operationId": "a"}},
            "/b": {"get": {"operationId": "b", "servers": elsewhere}},
            "/c": {"get": {"operationId": "c", "servers": [{"url": "https://api.example.com/v1"}]}},
        }
    )
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.name for operation in document.operations] == ["c"]
    assert sum("server of its own" in line for line in document.skipped) == 2


@pytest.mark.parametrize("path", ["/../admin", "/%2e%2e/admin", "0/admin", "/a/./b"])
def test_a_stored_path_cannot_leave_the_base_path(path):
    request = {"method": "get", "path": path, "arguments": [], "body_arg": None}
    with pytest.raises(openapi.OpenApiError) as left:
        openapi.build("https://api.example.com/v1", request, {"type": "object"}, {})
    assert left.value.code == "invalid_arguments"


def test_headers_that_frame_or_route_a_request_are_never_arguments():
    """Note 5: only x- headers (not the routing ones) and a short list are offered."""
    refused = [
        "Host", "Content-Length", "Transfer-Encoding", "TE", "Connection", "Upgrade",
        "Keep-Alive", "Trailer", "Proxy-Authorization", "Proxy-Connection", "Cookie",
        "Authorization", "Content-Type", "Accept", "X-Forwarded-For", "X-Forwarded-Host",
        "X-Real-IP", "X-HTTP-Method-Override", "X-Original-URL",
    ]  # fmt: skip
    allowed = ["X-Request-Id", "Accept-Language", "Idempotency-Key", "If-Match"]
    parameters = [{"name": name, "in": "header"} for name in refused + allowed]
    doc = get_document(
        {
            "/a": {"get": {"operationId": "a", "parameters": parameters}},
            "/b": {
                "get": {
                    "operationId": "b",
                    "parameters": [{"name": "Transfer-Encoding", "in": "header", "required": True}],
                }
            },
        }
    )
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.name for operation in document.operations] == ["a"]
    assert set(document.operations[0].input_schema["properties"]) == set(allowed)
    assert any(line.startswith("GET /b:") for line in document.skipped)
    request = {
        "method": "get",
        "path": "/a",
        "arguments": [{"arg": "u", "name": "Upgrade", "location": "header"}],
        "body_arg": None,
    }
    with pytest.raises(openapi.OpenApiError) as framing:
        openapi.build("https://api.example.com", request, {"type": "object"}, {"u": "h2c"})
    assert framing.value.code == "invalid_arguments"


@pytest.mark.parametrize(
    "path", ["/a/..;/b", "/..;x=1/admin", "/a/.;x/b", "/v1/%2e%2e;/admin", "/a/..%3B/b"]
)
def test_a_dot_segment_with_parameters_is_skipped_and_refused(path):
    """Re-review note: servers that strip ``;`` parameters read ``..;x`` as ``..``."""
    doc = get_document(
        {path: {"get": {"operationId": "away"}}, "/ok": {"get": {}}, "/m;v=2": {"get": {}}}
    )
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.path for operation in document.operations] == ["/ok", "/m;v=2"]
    assert any(line.startswith(f"GET {path}:") for line in document.skipped), document.skipped
    request = {"method": "get", "path": path, "arguments": [], "body_arg": None}
    with pytest.raises(openapi.OpenApiError) as left:
        openapi.build("https://api.example.com/v1", request, {"type": "object"}, {})
    assert left.value.code == "invalid_arguments"


@pytest.mark.parametrize("value", ["..;x", ".;", "..;"])
def test_a_path_argument_that_reads_as_a_dot_segment_is_refused(value):
    request = {
        "method": "get",
        "path": "/a/{x}",
        "arguments": [{"arg": "x", "name": "x", "location": "path"}],
        "body_arg": None,
    }
    with pytest.raises(openapi.OpenApiError) as left:
        openapi.build("https://api.example.com/v1", request, {"type": "object"}, {"x": value})
    assert left.value.code == "invalid_arguments"
    built = openapi.build("https://api.example.com/v1", request, {"type": "object"}, {"x": "m;v"})
    assert built["url"] == "https://api.example.com/v1/a/m%3Bv"


REFUSED_TOO = ["X-Amz-Security-Token", "X-HTTP-Method-Override", "X-Method-Override",
               "X-Override-Method"]  # fmt: skip


def test_a_session_token_and_method_overrides_are_never_arguments():
    """Re-review note: a credential header and every method-override spelling."""
    parameters = [{"name": name, "in": "header"} for name in [*REFUSED_TOO, "X-Request-Id"]]
    doc = get_document(
        {
            "/a": {"get": {"operationId": "a", "parameters": parameters}},
            **{
                f"/r{index}": {
                    "get": {
                        "operationId": f"r{index}",
                        "parameters": [{"name": name, "in": "header", "required": True}],
                    }
                }
                for index, name in enumerate(REFUSED_TOO)
            },
        }
    )
    document = openapi.read(openapi.load(json.dumps(doc)))
    assert [operation.name for operation in document.operations] == ["a"]
    assert set(document.operations[0].input_schema["properties"]) == {"X-Request-Id"}
    assert sum(line.startswith("GET /r") for line in document.skipped) == len(REFUSED_TOO)
    for name in REFUSED_TOO:
        assert not openapi.model_may_set(name) and not openapi.model_may_set(name.lower())
        request = {
            "method": "get",
            "path": "/a",
            "arguments": [{"arg": "h", "name": name, "location": "header"}],
            "body_arg": None,
        }
        with pytest.raises(openapi.OpenApiError) as stored:
            openapi.build("https://api.example.com", request, {"type": "object"}, {"h": "DELETE"})
        assert stored.value.code == "invalid_arguments"


def test_a_moved_argument_is_held_even_when_the_listing_looks_the_same():
    """Note 6: where each argument goes is part of the pin."""

    def doc(query_name: str) -> str:
        parameters = [
            {"name": "x", "in": "path", "required": True, "schema": {"type": "string"}},
            {"name": query_name, "in": "query", "schema": {"type": "string"}},
        ]
        return json.dumps(
            get_document({"/a/{x}": {"get": {"operationId": "a", "parameters": parameters}}})
        )

    first = openapi.read(openapi.load(doc("query_x")))
    second = openapi.read(openapi.load(doc("x")))
    assert openapi.listed(first) == openapi.listed(second)  # what the model sees
    assert openapi.requests_of(first) != openapi.requests_of(second)  # where values go
    server = {"id": "s1", "slug": "api", "name": "API", "tools": [], "pins": {}, "headers": ""}
    tools, pins, _ = manager_module.openapi_snapshot(server, first)
    server |= {"tools": tools, "pins": pins, "pin_version": 2}
    again, kept, _ = manager_module.openapi_snapshot(server, second)
    assert again[0].get("held") == "changed" and kept == pins


def test_build_never_raises_a_recursion_error():
    schema = {
        "type": "object",
        "properties": {"body": {"type": "array", "items": {"$ref": "#/properties/body"}}},
    }
    request = {"method": "post", "path": "/x", "arguments": [], "body_arg": "body"}
    deep: list = []
    for _ in range(5000):
        deep = [deep]
    with pytest.raises(openapi.OpenApiError) as nested:
        openapi.build("https://api.example.com", request, schema, {"body": deep})
    assert nested.value.code == "invalid_arguments"


def test_a_document_with_too_many_operations_is_refused():
    paths = {f"/p{n}": {"get": {}} for n in range(openapi.MAX_DECLARED_OPERATIONS + 1)}
    with pytest.raises(openapi.OpenApiError) as many:
        openapi.read(openapi.load(json.dumps(get_document(paths))))
    assert many.value.code == "too_many_operations"
    first = {f"/p{n}": {"get": {}} for n in range(150)}
    document = openapi.read(openapi.load(json.dumps(get_document(first))))
    assert len(document.operations) == openapi.MAX_OPERATIONS
