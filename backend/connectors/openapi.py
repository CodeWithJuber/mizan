"""OpenAPI 3.0/3.1 documents as connectors (transport ``openapi``, docs/connectors.md).

A person gives MIZAN an API's OpenAPI document (by its address or as a file) and each
operation becomes one tool for MIZAN's agents, ``mcp__<name>__<operation>``: its name
from ``operationId`` (else method and path), its arguments from the operation's
parameters and JSON body, its description from the summary. Nothing else in the
document reaches the model.

The document is outside text and is read as data:

- it is at most :data:`MAX_SPEC_BYTES`, JSON or YAML without anchors, and its
  ``$ref``s resolve only inside it: a reference to any other file or address is
  refused, never fetched;
- the API's address is fixed when the connector is created (the document's first
  server, or the one the person typed) and every call goes there through
  net_guard's pinned transport (public addresses, https, no redirects followed);
- the key the API wants (a header) is sealed with the connector's other secrets and
  added after the model's arguments, so the model can neither read nor replace it;
  it is taken out of anything the API answers;
- GET and HEAD are reads; every other method asks a person first (policy ``ask``) and
  is held when no one is watching;
- each tool is pinned like an MCP tool (``manager.tool_snapshot``): Amanah reads its
  description and schema, and an operation that changes in a newer document is held
  until its owner trusts it again. The method and path are in the description and each
  argument's place (path, query, header) in its schema, so moving an operation
  changes its pin.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote, unquote, urljoin, urlsplit

import yaml
from jsonschema import Draft202012Validator
from jsonschema import exceptions as schema_errors
from pydantic import BaseModel, Field

from connectors import naming, net_guard

MAX_SPEC_BYTES = 2_000_000
MAX_OPERATIONS = 100
MAX_NODES = 200_000  # values walked when reading or inlining one document
MAX_INLINE_DEPTH = 8  # $ref levels inlined into one tool's schema
MAX_RESPONSE_BYTES = 2_000_000
MAX_RESULT_CHARS = 20_000
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
READS = frozenset({"get", "head"})
# Headers MIZAN sets itself: an operation's parameter of one of these names is not offered.
RESERVED_HEADERS = frozenset(
    {"authorization", "cookie", "host", "content-length", "content-type", "accept", "connection"}
)
_VERSION = re.compile(r"^3\.[01]\.\d+")
_NAME = re.compile(r"[^A-Za-z0-9_-]+")


class OpenApiError(Exception):
    def __init__(self, message: str, code: str = "openapi_invalid"):
        super().__init__(message)
        self.code = code


class Argument(BaseModel):
    """Where one argument of a tool goes in the request."""

    arg: str
    name: str
    location: Literal["path", "query", "header"]


class Operation(BaseModel):
    """One operation, as MIZAN calls it and as the model sees it."""

    name: str
    method: str
    path: str
    summary: str = ""
    arguments: list[Argument] = Field(default_factory=list)
    body_arg: str | None = None
    input_schema: dict = Field(default_factory=dict)

    @property
    def read_only(self) -> bool:
        return self.method in READS

    def description(self) -> str:
        return f"{self.method.upper()} {self.path}" + (f": {self.summary}" if self.summary else "")

    def annotations(self) -> dict:
        hints: dict[str, bool] = {"readOnlyHint": self.read_only, "openWorldHint": True}
        if self.method == "delete":
            hints["destructiveHint"] = True
        if self.method in {"get", "head", "put", "delete"}:
            hints["idempotentHint"] = True
        return hints

    def request(self) -> dict:
        """What is stored on the tool to make the call (covered by its pin)."""
        return {
            "method": self.method,
            "path": self.path,
            "arguments": [argument.model_dump() for argument in self.arguments],
            "body_arg": self.body_arg,
        }


@dataclass
class Document:
    title: str
    version: str
    operations: list[Operation]
    skipped: list[str]
    servers: list[str]


# ── reading the document ──────────────────────────────────────────────────


class _NoAliases(yaml.SafeLoader):
    """YAML without anchors and aliases: an alias can make a small file expand into a
    huge tree when walked (a "billion laughs")."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.AliasEvent):
            raise OpenApiError("The document uses YAML aliases, which MIZAN does not read")
        event = self.peek_event()
        if getattr(event, "anchor", None):
            raise OpenApiError("The document uses YAML anchors, which MIZAN does not read")
        return super().compose_node(parent, index)


def load(raw: bytes | str) -> dict:
    """The document as data. Raises OpenApiError."""
    data = raw.encode() if isinstance(raw, str) else raw
    if len(data) > MAX_SPEC_BYTES:
        raise OpenApiError(
            f"The document is larger than {MAX_SPEC_BYTES // 1_000_000} MB", "too_large"
        )
    text = data.decode("utf-8", errors="replace").lstrip("﻿")
    try:
        doc = json.loads(text) if text.lstrip().startswith("{") else yaml.load(text, _NoAliases)  # noqa: S506 - a SafeLoader
    except OpenApiError:
        raise
    except (ValueError, yaml.YAMLError, RecursionError):
        raise OpenApiError("The document is not JSON or YAML MIZAN can read") from None
    if not isinstance(doc, dict):
        raise OpenApiError("The document is not an OpenAPI object")
    version = str(doc.get("openapi") or "")
    if not _VERSION.match(version):
        raise OpenApiError(
            "Only OpenAPI 3.0 and 3.1 documents are read"
            + (" (this one is Swagger 2.0)" if doc.get("swagger") else ""),
            "unsupported_version",
        )
    _check_refs(doc)
    return doc


def _check_refs(doc: Any) -> None:
    """Every reference stays inside the document; nothing is ever fetched."""
    stack, seen = [doc], 0
    while stack:
        node = stack.pop()
        seen += 1
        if seen > MAX_NODES:
            raise OpenApiError("The document is too large to read", "too_large")
        if isinstance(node, dict):
            for key in ("$ref", "$dynamicRef"):
                ref = node.get(key)
                if ref is not None and (not isinstance(ref, str) or not ref.startswith("#")):
                    raise OpenApiError(
                        f"The document refers to {str(ref)[:120]!r} outside itself; MIZAN "
                        "reads only references inside the document",
                        "remote_ref",
                    )
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def _pointer(doc: dict, ref: str) -> Any:
    if ref in ("#", "#/"):
        return doc
    if not ref.startswith("#/"):
        raise OpenApiError(f"The reference {ref[:120]!r} is not a JSON pointer", "bad_ref")
    node: Any = doc
    for raw in ref[2:].split("/"):
        part = unquote(raw).replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            raise OpenApiError(f"The reference {ref[:120]!r} points at nothing", "bad_ref")
    return node


class _Inliner:
    """Replaces internal references by what they point at, a few levels deep; a
    reference that loops, or nests deeper, becomes an open schema."""

    def __init__(self, doc: dict):
        self.doc = doc
        self.budget = MAX_NODES

    def resolve(self, node: Any) -> Any:
        """One object, its own reference followed (for parameters and bodies)."""
        for _ in range(MAX_INLINE_DEPTH):
            if not (isinstance(node, dict) and isinstance(node.get("$ref"), str)):
                return node
            node = _pointer(self.doc, node["$ref"])
        return {}

    def inline(self, node: Any, trail: tuple[str, ...] = ()) -> Any:
        self.budget -= 1
        if self.budget < 0:
            raise OpenApiError("The document's schemas are too large to read", "too_large")
        if isinstance(node, list):
            return [self.inline(item, trail) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref in trail or len(trail) >= MAX_INLINE_DEPTH:
                return {"description": "(nested further; any value)"}
            target = self.inline(_pointer(self.doc, ref), (*trail, ref))
            siblings = {key: value for key, value in node.items() if key != "$ref"}
            merged = dict(target) if isinstance(target, dict) else {}
            merged.update(self.inline(siblings, trail))
            return merged
        return {
            key: self.inline(value, trail)
            for key, value in node.items()
            if key not in {"$dynamicRef", "$dynamicAnchor", "$id", "$schema", "xml"}
        }


def _schema(value: Any) -> dict:
    """A JSON schema the model may be given (an invalid one becomes open)."""
    schema = value if isinstance(value, dict) else {}
    try:
        Draft202012Validator.check_schema(schema)
    except schema_errors.SchemaError:
        return {"description": str(schema.get("description") or "")[:200]}
    return schema


def _tool_name(operation: dict, method: str, path: str, used: set[str]) -> str:
    given = operation.get("operationId")
    base = given if isinstance(given, str) and given.strip() else f"{method}_{path}"
    name = re.sub(r"_+", "_", _NAME.sub("_", base)).strip("_")[:48] or method
    unique, counter = name, 2
    while unique in used:
        unique, counter = f"{name}_{counter}", counter + 1
    used.add(unique)
    return unique


def _json_body(inliner: _Inliner, body: Any) -> tuple[dict | None, bool, bool]:
    """(schema, required, readable): the operation's JSON body, if it has one."""
    body = inliner.resolve(body)
    if not isinstance(body, dict):
        return None, False, True
    content = body.get("content") if isinstance(body.get("content"), dict) else {}
    if not content:
        return None, False, True
    for media, entry in content.items():
        kind = str(media).split(";")[0].strip().lower()
        if kind == "application/json" or kind.endswith("+json"):
            schema = inliner.inline((entry or {}).get("schema") or {})
            return _schema(schema), bool(body.get("required")), True
    return None, False, False


def _operation(
    inliner: _Inliner, path: str, method: str, raw: dict, shared: list, used: set[str]
) -> Operation | str:
    """The operation, or why it is left out."""
    by_place: dict[tuple[str, str], dict] = {}
    for item in [*shared, *(raw.get("parameters") or [])]:
        parameter = inliner.resolve(item)
        if isinstance(parameter, dict) and isinstance(parameter.get("name"), str):
            by_place[(str(parameter.get("in")), parameter["name"])] = parameter
    properties: dict[str, dict] = {}
    required: list[str] = []
    arguments: list[Argument] = []
    for (place, name), parameter in by_place.items():
        if place == "cookie" or (place == "header" and name.lower() in RESERVED_HEADERS):
            if parameter.get("required"):
                return f"needs the {place} {name!r}, which MIZAN sets itself"
            continue
        if place not in {"path", "query", "header"}:
            continue
        arg = name if name not in properties and name != "body" else f"{place}_{name}"
        schema = _schema(inliner.inline(parameter.get("schema") or {}))
        said = " ".join(str(parameter.get("description") or "").split())[:300]
        properties[arg] = {**schema, "description": f"[{place}] {said}".strip()}
        arguments.append(Argument(arg=arg, name=name, location=place))  # type: ignore[arg-type]
        if place == "path" or parameter.get("required"):
            required.append(arg)
    body, body_required, readable = _json_body(inliner, raw.get("requestBody"))
    if not readable:
        if (inliner.resolve(raw.get("requestBody")) or {}).get("required"):
            return "takes a body that is not JSON"
        body = None
    body_arg = None
    if body is not None:
        body_arg = "body" if "body" not in properties else "request_body"
        properties[body_arg] = {**body, "description": "[body] The request's JSON body"}
        if body_required:
            required.append(body_arg)
    summary = raw.get("summary") or raw.get("description") or ""
    schema = naming.input_schema(
        {"type": "object", "properties": properties, "required": required}
        if required
        else {"type": "object", "properties": properties}
    )
    return Operation(
        name=_tool_name(raw, method, path, used),
        method=method,
        path=path,
        summary=" ".join(str(summary).split())[:500],
        arguments=arguments,
        body_arg=body_arg,
        input_schema=schema,
    )


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _items(value: Any) -> list:
    return value if isinstance(value, list) else []


def read(doc: dict) -> Document:
    """The document's operations, at most :data:`MAX_OPERATIONS`. Raises OpenApiError."""
    inliner = _Inliner(doc)
    paths = _mapping(doc.get("paths"))
    operations: list[Operation] = []
    skipped: list[str] = []
    used: set[str] = set()
    for path, item in paths.items():
        item = inliner.resolve(item)
        if not isinstance(item, dict) or not str(path).startswith("/"):
            continue
        shared = _items(item.get("parameters"))
        for method in METHODS:
            raw = item.get(method)
            if not isinstance(raw, dict):
                continue
            label = f"{method.upper()} {path}"
            if len(operations) >= MAX_OPERATIONS:
                skipped.append(f"{label}: more than {MAX_OPERATIONS} operations")
                continue
            found = _operation(inliner, str(path), method, raw, shared, used)
            if isinstance(found, str):
                skipped.append(f"{label}: {found}")
            else:
                operations.append(found)
    if not operations:
        raise OpenApiError("The document describes no operation MIZAN can call", "no_operations")
    info = _mapping(doc.get("info"))
    return Document(
        title=" ".join(str(info.get("title") or "").split())[:60],
        version=str(info.get("version") or "")[:40],
        operations=operations,
        skipped=skipped[:50],
        servers=_servers(doc),
    )


def _servers(doc: dict) -> list[str]:
    found = []
    for server in doc.get("servers") or []:
        if not isinstance(server, dict) or not isinstance(server.get("url"), str):
            continue
        url = server["url"]
        for name, variable in (server.get("variables") or {}).items():
            if isinstance(variable, dict) and variable.get("default") is not None:
                url = url.replace("{" + str(name) + "}", str(variable["default"]))
        found.append(url)
    return found


def base_url(document: Document, given: str = "", spec_url: str = "") -> str:
    """The API's address: the one the person typed, else the document's first server
    (a relative one read against the document's own address). Raises OpenApiError."""
    candidate = given.strip() or (document.servers[0] if document.servers else "")
    if candidate and spec_url and not urlsplit(candidate).scheme:
        candidate = urljoin(spec_url, candidate)
    parts = urlsplit(candidate)
    if not candidate or not parts.scheme or not parts.hostname or "{" in candidate:
        raise OpenApiError(
            "The document names no full address for the API: enter it as the server URL",
            "server_unknown",
        )
    if parts.query or parts.fragment:
        raise OpenApiError("The API's address cannot have a query or a fragment", "server_invalid")
    return candidate.rstrip("/")


# ── as tools ──────────────────────────────────────────────────────────────


@dataclass
class _Listed:
    """What ``manager.tool_snapshot`` reads from a tool."""

    name: str
    description: str
    input_schema: dict
    annotations: dict


def listed(document: Document) -> list[_Listed]:
    return [
        _Listed(
            name=operation.name,
            description=operation.description(),
            input_schema=operation.input_schema,
            annotations=operation.annotations(),
        )
        for operation in document.operations
    ]


def requests_of(document: Document) -> dict[str, dict]:
    return {operation.name: operation.request() for operation in document.operations}


# ── a call ────────────────────────────────────────────────────────────────


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, str)):
        return str(value)
    raise OpenApiError("Path and header values must be text, numbers or true/false")


def build(base: str, request: dict, schema: dict, arguments: Any) -> dict:
    """The request one call makes (method, url, query, headers, json). Raises
    OpenApiError when the arguments do not fit the tool or would leave the API."""
    if not isinstance(arguments, dict):
        raise OpenApiError("The arguments must be an object", "invalid_arguments")
    errors = sorted(Draft202012Validator(schema).iter_errors(arguments), key=lambda e: e.path)
    if errors:
        first = errors[0]
        where = "/".join(str(part) for part in first.absolute_path) or "the arguments"
        raise OpenApiError(f"{where}: {first.message[:200]}", "invalid_arguments")
    path = str(request["path"])
    query: list[tuple[str, str]] = []
    headers: dict[str, str] = {}
    for item in request.get("arguments") or []:
        argument = Argument.model_validate(item)
        if argument.arg not in arguments:
            continue
        value = arguments[argument.arg]
        if argument.location == "path":
            text = _scalar(value)
            if text in {"", ".", ".."}:
                raise OpenApiError(f"{argument.arg} cannot be {text!r}", "invalid_arguments")
            path = path.replace("{" + argument.name + "}", quote(text, safe=""))
        elif argument.location == "query":
            values = value if isinstance(value, list) else [value]
            query.extend((argument.name, _scalar(each)) for each in values if each is not None)
        else:
            text = _scalar(value)
            if "\n" in text or "\r" in text:
                raise OpenApiError(f"{argument.arg} cannot hold a line break", "invalid_arguments")
            headers[argument.name] = text
    if "{" in path:
        raise OpenApiError("A path argument is missing", "invalid_arguments")
    url = base + path
    parts, home = urlsplit(url), urlsplit(base)
    if (parts.scheme, parts.netloc) != (home.scheme, home.netloc) or not parts.path.startswith(
        home.path
    ):
        raise OpenApiError("The call would leave the API's address", "invalid_arguments")
    body_arg = request.get("body_arg")
    built: dict = {"method": str(request["method"]).upper(), "url": url, "params": query}
    built["headers"] = headers
    if body_arg and body_arg in arguments:
        built["json"] = arguments[body_arg]
    return built


def same_origin_hook(base: str):
    """Every request of a call goes to the API's own origin, re-checked by net_guard."""
    home = urlsplit(base)

    async def hook(request: Any) -> None:
        url = str(request.url)
        parts = urlsplit(url)
        if (parts.scheme, parts.hostname, parts.port) != (home.scheme, home.hostname, home.port):
            raise net_guard.BlockedDestination("A call may only go to the API's own address")
        await net_guard.check_url(url, require_https=True)

    return hook


async def call(
    server: dict, request: dict, schema: dict, arguments: Any, secret_headers: dict, timeout: float
) -> dict:
    """One call of an operation: the API's answer (status, content), never followed
    elsewhere. Raises OpenApiError."""
    import httpx2

    base = str(server.get("url") or "")
    built = build(base, request, schema, arguments)
    # The sealed key goes last: an argument can never replace or read it.
    headers = {**built.pop("headers"), **secret_headers, "Accept": "application/json, */*;q=0.5"}
    try:
        await net_guard.check_url(base, require_https=True)
        async with httpx2.AsyncClient(
            transport=net_guard.pinned_transport(),
            follow_redirects=False,
            timeout=httpx2.Timeout(timeout, connect=min(timeout, 15.0)),
            event_hooks={"request": [same_origin_hook(base)]},
        ) as client:
            async with client.stream(**built, headers=headers) as response:
                body = await _bounded(response)
                status = response.status_code
                kind = response.headers.get("content-type", "")
    except net_guard.BlockedDestination as exc:
        raise OpenApiError(str(exc), "blocked_destination") from None
    except httpx2.HTTPError as exc:
        raise OpenApiError(f"The API could not be reached: {type(exc).__name__}") from None
    return answer(status, kind, body)


async def _bounded(response: Any) -> bytes:
    received = bytearray()
    async for chunk in response.aiter_bytes():
        received.extend(chunk)
        if len(received) > MAX_RESPONSE_BYTES:
            raise OpenApiError("The API's answer is too long", "too_long")
    return bytes(received)


def answer(status: int, kind: str, body: bytes) -> dict:
    text = body.decode("utf-8", errors="replace")
    out: dict[str, Any] = {"status": status, "content": text[:MAX_RESULT_CHARS]}
    if kind:
        out["content_type"] = kind.split(";")[0].strip()[:100]
    if len(text) > MAX_RESULT_CHARS:
        out["truncated"] = True
    if 300 <= status < 400:
        out["error"] = (
            f"The API answered with a redirect (HTTP {status}), which MIZAN does not follow"
        )
        out["code"] = "openapi_redirect"
    elif status >= 400:
        out["error"] = f"The API answered HTTP {status}"
        out["code"] = f"openapi_http_{status}"
    return out


async def fetch(url: str, timeout: float = 20.0) -> bytes:
    """A document from its address: https, public, at most three redirects (each
    re-checked), at most :data:`MAX_SPEC_BYTES`. Raises OpenApiError."""
    import httpx2

    async def hook(request: Any) -> None:
        await net_guard.check_url(str(request.url), require_https=True)

    try:
        await net_guard.check_url(url, require_https=True)
        async with httpx2.AsyncClient(
            transport=net_guard.pinned_transport(),
            follow_redirects=True,
            max_redirects=3,
            timeout=httpx2.Timeout(timeout, connect=min(timeout, 10.0)),
            event_hooks={"request": [hook]},
        ) as client:
            async with client.stream(
                "GET", url, headers={"Accept": "application/json, application/yaml, */*"}
            ) as response:
                if response.status_code != 200:
                    raise OpenApiError(
                        f"The document's address answered HTTP {response.status_code}",
                        "spec_unavailable",
                    )
                received = bytearray()
                async for chunk in response.aiter_bytes():
                    received.extend(chunk)
                    if len(received) > MAX_SPEC_BYTES:
                        raise OpenApiError(
                            f"The document is larger than {MAX_SPEC_BYTES // 1_000_000} MB",
                            "too_large",
                        )
                return bytes(received)
    except net_guard.BlockedDestination as exc:
        raise OpenApiError(str(exc), "blocked_destination") from None
    except httpx2.HTTPError as exc:
        raise OpenApiError(
            f"The document could not be fetched: {type(exc).__name__}", "spec_unavailable"
        ) from None
