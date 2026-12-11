"""OpenAPI 3.0/3.1 documents as connectors (transport ``openapi``, docs/connectors.md).

A person gives MIZAN an API's OpenAPI document (by its address or as a file) and each
operation becomes one tool for MIZAN's agents, ``mcp__<name>__<operation>``: its name
from ``operationId`` (else method and path), its arguments from the operation's
parameters and JSON body, its description from the summary. Nothing else in the
document reaches the model.

The document is outside text and is read as data:

- the server reads it in a process of its own with CPU, memory and wall-time bounds
  (``connectors/openapi_reader.py``), never on the event loop;
- it is at most :data:`MAX_SPEC_BYTES`, :data:`MAX_NODES` values, :data:`MAX_DEPTH`
  levels and :data:`MAX_DECLARED_OPERATIONS` operations, JSON or YAML without anchors,
  and its ``$ref``s resolve only inside it: a reference to any other file or address
  is refused, never fetched; each operation's schemas inline to at most
  :data:`MAX_OPERATION_NODES` values and :data:`MAX_SCHEMA_DEPTH` levels;
- the API's address is fixed when the connector is created (the document's first
  server, or the one the person typed) and every call goes there through
  net_guard's pinned transport (public addresses, https, no redirects followed); an
  operation's path stays under that address's path (no ``.``/``..`` segment, however
  encoded) and an operation naming a server of its own is left out;
- the key the API wants (a header) is sealed with the connector's other secrets and
  set last, over any header of that name in any case; no parameter named like a sealed
  header (in any place), like an ``apiKey`` security scheme, or ``Authorization`` is
  offered, so the model can neither read nor replace the key; it is taken out of
  anything the API answers;
- a model sets only an API's own ``x-`` headers (not the routing ones) and a few
  standard ones (:func:`model_may_set`), never one that frames or routes a request;
- GET and HEAD are reads; every other method asks a person first (policy ``ask``) and
  is held when no one is watching;
- each tool is pinned like an MCP tool (``manager.tool_snapshot``): Amanah reads its
  description and schema, and an operation that changes in a newer document is held
  until its owner trusts it again. The pin covers where each argument goes (method,
  path, each argument's place and name: :meth:`Operation.request`), so moving an
  operation changes its pin.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any, Literal
from urllib.parse import quote, unquote, urljoin, urlsplit

import yaml
from jsonschema import Draft202012Validator
from jsonschema import exceptions as schema_errors
from pydantic import BaseModel, Field

from connectors import naming, net_guard

MAX_SPEC_BYTES = 2_000_000
MAX_DECLARED_OPERATIONS = 1_000  # a document declaring more is refused
MAX_OPERATIONS = 100  # the first this many become tools
MAX_NODES = 200_000  # values walked when reading or inlining one document
MAX_DEPTH = 128  # levels of nesting in the document
MAX_OPERATION_NODES = 20_000  # values inlined for one operation's arguments
MAX_SCHEMA_DEPTH = 64  # levels of nesting in one tool's inlined schema
MAX_INLINE_DEPTH = 8  # $ref levels inlined into one tool's schema
MAX_SCHEMA_TEXT = 300  # characters of each description inside a schema
MAX_NAME = 100  # characters of a parameter's name
MAX_PATH = 1_000  # characters of an operation's path
MAX_RESPONSE_BYTES = 2_000_000
MAX_RESULT_CHARS = 20_000
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
READS = frozenset({"get", "head"})
# Headers a model may set besides an API's own x- headers: none frames or routes a
# request. Everything else (Host, Content-Length, Transfer-Encoding, Connection,
# Upgrade, Proxy-*, Cookie, Content-Type, Accept, ...) MIZAN sets itself or never sends.
MODEL_HEADERS = frozenset(
    {"accept-language", "if-match", "if-none-match", "if-modified-since",
     "if-unmodified-since", "idempotency-key", "prefer"}
)  # fmt: skip
_X_HEADER = re.compile(r"x-[a-z0-9-]{1,60}")
# x- headers that proxies and frameworks read as routing, as the method or as who is
# calling, and a cloud session token.
_ROUTING_HEADERS = (
    "x-forwarded", "x-real-ip", "x-client-ip", "x-originating-ip", "x-remote-", "x-host",
    "x-original-", "x-rewrite-", "x-http-method", "x-method-override", "x-override-method",
    "x-proxy", "x-envoy-", "x-amz-security-token",
)  # fmt: skip
# Where credentials travel: never a model's argument; the connector's sealed headers
# supply it, so a required one leaves the operation callable.
CREDENTIAL_HEADERS = frozenset({"authorization"})
_OPEN = {"description": "(nested further; any value)"}
_VERSION = re.compile(r"^3\.[01]\.\d+")
_NAME = re.compile(r"[^A-Za-z0-9_-]+")
_NOT_IN_PATH = re.compile(r"[\\?#\s\x00-\x1f\x7f]")


class OpenApiError(Exception):
    def __init__(self, message: str, code: str = "openapi_invalid"):
        super().__init__(message)
        self.code = code


def _too_deep() -> OpenApiError:
    return OpenApiError(
        f"The document nests deeper than {MAX_DEPTH} levels, more than MIZAN reads", "too_deep"
    )


def _too_large() -> OpenApiError:
    return OpenApiError(
        f"The document holds more than {MAX_NODES:,} values, more than MIZAN reads", "too_large"
    )


def model_may_set(header: str) -> bool:
    """Whether a model may give this header a value: an API's own ``x-`` header that no
    proxy reads as routing, or one of :data:`MODEL_HEADERS`."""
    name = header.lower()
    if name in MODEL_HEADERS:
        return True
    return bool(_X_HEADER.fullmatch(name)) and not name.startswith(_ROUTING_HEADERS)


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

    def without(self, sealed: set[str]) -> Operation:
        """The operation with no argument whose name (lower case) is in ``sealed``."""
        dropped = {item.arg for item in self.arguments if item.name.lower() in sealed}
        if not dropped:
            return self
        schema = dict(self.input_schema)
        properties = schema.get("properties") or {}
        schema["properties"] = {k: v for k, v in properties.items() if k not in dropped}
        required = [name for name in schema.pop("required", None) or [] if name not in dropped]
        if required:
            schema["required"] = required
        kept = [item for item in self.arguments if item.arg not in dropped]
        return self.model_copy(update={"arguments": kept, "input_schema": schema})


@dataclass
class Document:
    title: str
    version: str
    operations: list[Operation]
    skipped: list[str]
    servers: list[str]

    def without(self, names: Iterable[str]) -> Document:
        """The document with no argument named like one of the connector's sealed
        headers, in any place and any case: MIZAN sends those itself."""
        sealed = {str(name).lower() for name in names}
        if not sealed:
            return self
        return replace(self, operations=[item.without(sealed) for item in self.operations])


# ── reading the document ──────────────────────────────────────────────────


# libyaml's safe loader where it is installed (about 6 times faster), else Python's.
_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _events(text: str) -> Any:
    return yaml.parse(text, Loader=_YAML_LOADER)


def _yaml(text: str) -> Any:
    """YAML without anchors or aliases (an alias makes a small file walk as a huge
    tree, a "billion laughs"), of at most MAX_NODES values and MAX_DEPTH levels, all
    counted on the parser's events before anything is built."""
    nodes = depth = 0
    try:
        events = list(_events(text))
    except yaml.MarkedYAMLError as error:
        # libyaml 0.2.6 (PyYAML 6.0.4's wheels) refuses 1,000 levels of flow nesting in
        # its scanner, before the first event reaches the count below: the same limit,
        # reached earlier, so the same answer.
        if "nesting depth" in str(error.problem or ""):
            raise _too_deep() from None
        raise
    for event in events:
        if isinstance(event, yaml.AliasEvent):
            raise OpenApiError("The document uses YAML aliases, which MIZAN does not read")
        if getattr(event, "anchor", None):
            raise OpenApiError("The document uses YAML anchors, which MIZAN does not read")
        if isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
            depth += 1
            if depth > MAX_DEPTH:
                raise _too_deep()
        elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
            depth -= 1
            continue
        elif not isinstance(event, yaml.ScalarEvent):
            continue
        nodes += 1
        if nodes > MAX_NODES:
            raise _too_large()
    built = yaml.load(text, _YAML_LOADER)  # noqa: S506 - a SafeLoader
    # As JSON would hold it (a YAML date becomes its text): what a reader process can
    # hand back is exactly what is read here.
    return json.loads(json.dumps(built, default=str))


def load(raw: bytes | str) -> dict:
    """The document as data. Raises OpenApiError."""
    data = raw.encode() if isinstance(raw, str) else raw
    if len(data) > MAX_SPEC_BYTES:
        raise OpenApiError(
            f"The document is larger than {MAX_SPEC_BYTES // 1_000_000} MB", "too_large"
        )
    text = data.decode("utf-8", errors="replace").lstrip("﻿")
    try:
        doc = json.loads(text) if text.lstrip().startswith("{") else _yaml(text)
    except OpenApiError:
        raise
    except RecursionError:
        raise _too_deep() from None
    except (ValueError, TypeError, yaml.YAMLError):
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
    """Every reference stays inside the document (nothing is ever fetched), and the
    document is at most MAX_NODES values and MAX_DEPTH levels."""
    stack: list[tuple[Any, int]] = [(doc, 1)]
    seen = 0
    while stack:
        node, depth = stack.pop()
        seen += 1
        if seen > MAX_NODES:
            raise _too_large()
        if isinstance(node, (dict, list)) and depth > MAX_DEPTH:
            raise _too_deep()
        if isinstance(node, dict):
            for key in ("$ref", "$dynamicRef"):
                ref = node.get(key)
                if ref is not None and (not isinstance(ref, str) or not ref.startswith("#")):
                    raise OpenApiError(
                        f"The document refers to {str(ref)[:120]!r} outside itself; MIZAN "
                        "reads only references inside the document",
                        "remote_ref",
                    )
            stack.extend((value, depth + 1) for value in node.values())
        elif isinstance(node, list):
            stack.extend((item, depth + 1) for item in node)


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


class _TooLarge(Exception):
    """One operation's schemas inline to more than MAX_OPERATION_NODES values."""


class _Inliner:
    """Replaces internal references by what they point at, a few levels deep; a
    reference that loops, or nests deeper, becomes an open schema, as does anything
    deeper than MAX_SCHEMA_DEPTH levels. Descriptions are cut to MAX_SCHEMA_TEXT."""

    def __init__(self, doc: dict):
        self.doc = doc
        self.budget = MAX_NODES
        self.operation_budget = MAX_OPERATION_NODES

    def resolve(self, node: Any) -> Any:
        """One object, its own reference followed (for parameters and bodies)."""
        for _ in range(MAX_INLINE_DEPTH):
            if not (isinstance(node, dict) and isinstance(node.get("$ref"), str)):
                return node
            node = _pointer(self.doc, node["$ref"])
        return {}

    def inline(self, node: Any, trail: tuple[str, ...] = (), depth: int = 0) -> Any:
        self.budget -= 1
        self.operation_budget -= 1
        if self.budget < 0:
            raise OpenApiError("The document's schemas are too large to read", "too_large")
        if self.operation_budget < 0:
            raise _TooLarge
        if isinstance(node, (dict, list)) and depth >= MAX_SCHEMA_DEPTH:
            return dict(_OPEN) if isinstance(node, dict) else []
        if isinstance(node, list):
            return [self.inline(item, trail, depth + 1) for item in node]
        if not isinstance(node, dict):
            return node
        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref in trail or len(trail) >= MAX_INLINE_DEPTH:
                return dict(_OPEN)
            target = self.inline(_pointer(self.doc, ref), (*trail, ref), depth)
            siblings = {key: value for key, value in node.items() if key != "$ref"}
            merged = dict(target) if isinstance(target, dict) else {}
            merged.update(self.inline(siblings, trail, depth))
            return merged
        return {
            key: value[:MAX_SCHEMA_TEXT]
            if key == "description" and isinstance(value, str)
            else self.inline(value, trail, depth + 1)
            for key, value in node.items()
            if key not in {"$dynamicRef", "$dynamicAnchor", "$id", "$schema", "xml"}
        }


def _schema(value: Any) -> dict:
    """A JSON schema the model may be given (an invalid one becomes open, and so does
    one larger than a tool's whole schema may be: ``naming.input_schema`` would not
    keep it, so it is not checked)."""
    schema = value if isinstance(value, dict) else {}
    if len(json.dumps(schema)) > naming.MAX_SCHEMA_BYTES:
        return {"description": str(schema.get("description") or "")[:200]}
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
            schema = inliner.inline(_mapping(entry).get("schema") or {})
            return _schema(schema), bool(body.get("required")), True
    return None, False, False


def _not_offered(place: str, name: str, keys: set[tuple[str, str]]) -> str | None:
    """None when the model may fill this parameter, else why not: "" when MIZAN
    supplies it from the connector's sealed headers, so even a required one keeps the
    operation callable."""
    lower = name.lower()
    if len(name) > MAX_NAME:
        return f"has a parameter whose name is longer than {MAX_NAME} characters"
    if (place, lower) in keys:
        if place == "header":
            return ""
        return f"needs the API's key in its {place} ({name!r}); MIZAN sends a key only in a header"
    if place == "cookie":
        return f"needs the cookie {name!r}, which MIZAN does not send"
    if place == "header" and lower in CREDENTIAL_HEADERS:
        return ""
    if place == "header" and not model_may_set(name):
        return f"needs the header {name!r}, which MIZAN does not let a model set"
    return None


def _operation(
    inliner: _Inliner,
    path: str,
    method: str,
    raw: dict,
    shared: list,
    used: set[str],
    keys: set[tuple[str, str]],
) -> Operation | str:
    """The operation, or why it is left out."""
    by_place: dict[tuple[str, str], dict] = {}
    for item in [*shared, *_items(raw.get("parameters"))]:
        parameter = inliner.resolve(item)
        if isinstance(parameter, dict) and isinstance(parameter.get("name"), str):
            by_place[(str(parameter.get("in")), parameter["name"])] = parameter
    properties: dict[str, dict] = {}
    required: list[str] = []
    arguments: list[Argument] = []
    for (place, name), parameter in by_place.items():
        if place not in {"path", "query", "header", "cookie"}:
            continue
        why = _not_offered(place, name, keys)
        if why is not None:
            if why and (place == "path" or parameter.get("required")):
                return why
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
        if _mapping(inliner.resolve(raw.get("requestBody"))).get("required"):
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


def path_problem(path: str) -> str:
    """Why an operation's path could leave the API's base path, or "". It must start
    with one /, and hold no . or .. segment, \\, ?, #, space or // however many times
    it is percent-encoded (a server decoding twice must not find one either)."""
    if len(path) > MAX_PATH:
        return f"its path is longer than {MAX_PATH:,} characters"
    if not path.startswith("/") or path.startswith("//"):
        return "its path does not start with a single /"
    text = path
    for _ in range(4):
        decoded = unquote(text)
        if decoded == text:
            break
        text = decoded
    else:
        return "its path is percent-encoded too many times"
    if _NOT_IN_PATH.search(text) or "//" in text:
        return "its path holds a character a path may not (\\, ?, #, a space or //)"
    if any(_dot_segment(segment) for segment in text.split("/")):
        return "its path has a . or .. segment, which could leave the API's address"
    return ""


def _dot_segment(segment: str) -> bool:
    # Servers that strip ;parameters (Tomcat, Jetty) read "..;x" as "..".
    return segment.split(";", 1)[0] in {".", ".."}


def _own_server(servers: list[str], *places: dict) -> str:
    """Why an operation that names a server of its own (on its path or itself) is left
    out, or "": every call goes to the one address fixed when the connector is made."""
    home = servers[0] if servers else None
    for place in places:
        own = _servers(place)
        if own and own[0] != home:
            return "it names a server of its own, which MIZAN does not call"
    return ""


def _key_parameters(inliner: _Inliner, doc: dict) -> set[tuple[str, str]]:
    """(place, lower-case name) of each API key the document's security schemes name."""
    schemes = _mapping(_mapping(doc.get("components")).get("securitySchemes"))
    found = set()
    for value in schemes.values():
        scheme = _mapping(inliner.resolve(value))
        place, name = scheme.get("in"), scheme.get("name")
        if scheme.get("type") == "apiKey" and place in {"header", "query", "cookie"}:
            if isinstance(name, str):
                found.add((str(place), name.lower()))
    return found


def read(doc: dict) -> Document:
    """The document's operations: the first :data:`MAX_OPERATIONS` become tools, and a
    document declaring more than :data:`MAX_DECLARED_OPERATIONS` is refused. Raises
    OpenApiError (never RecursionError)."""
    try:
        return _read(doc)
    except RecursionError:
        raise _too_deep() from None


def _read(doc: dict) -> Document:
    inliner = _Inliner(doc)
    paths = _mapping(doc.get("paths"))
    servers = _servers(doc)
    keys = _key_parameters(inliner, doc)
    operations: list[Operation] = []
    skipped: list[str] = []
    used: set[str] = set()
    declared = 0
    for key, item in paths.items():
        item = inliner.resolve(item)
        if not isinstance(item, dict):
            continue
        path = str(key)
        shared = _items(item.get("parameters"))
        for method in METHODS:
            raw = item.get(method)
            if not isinstance(raw, dict):
                continue
            declared += 1
            if declared > MAX_DECLARED_OPERATIONS:
                raise OpenApiError(
                    f"The document declares more than {MAX_DECLARED_OPERATIONS:,} operations; "
                    "MIZAN reads documents with up to that many",
                    "too_many_operations",
                )
            label = f"{method.upper()} {path[:200]}"
            if len(operations) >= MAX_OPERATIONS:
                skipped.append(f"{label}: more than {MAX_OPERATIONS} operations")
                continue
            why = path_problem(path) or _own_server(servers, item, raw)
            if why:
                skipped.append(f"{label}: {why}")
                continue
            inliner.operation_budget = MAX_OPERATION_NODES
            try:
                found = _operation(inliner, path, method, raw, shared, used, keys)
            except _TooLarge:
                found = (
                    "its schemas are too large for one tool "
                    f"(more than {MAX_OPERATION_NODES:,} values)"
                )
            if isinstance(found, str):
                skipped.append(f"{label}: {found}")
            else:
                operations.append(found)
    if not operations:
        why = f" ({skipped[0]})" if skipped else ""
        raise OpenApiError(
            f"The document describes no operation MIZAN can call{why}", "no_operations"
        )
    info = _mapping(doc.get("info"))
    return Document(
        title=" ".join(str(info.get("title") or "").split())[:60],
        version=str(info.get("version") or "")[:40],
        operations=operations,
        skipped=skipped[:50],
        servers=servers,
    )


def _servers(doc: dict) -> list[str]:
    found = []
    for server in _items(doc.get("servers"))[:20]:
        if not isinstance(server, dict) or not isinstance(server.get("url"), str):
            continue
        url = server["url"][:500]
        for name, variable in _mapping(server.get("variables")).items():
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


def build(
    base: str, request: dict, schema: dict, arguments: Any, sealed: Iterable[str] = ()
) -> dict:
    """The request one call makes (method, url, query, headers, json). Raises
    OpenApiError when the arguments do not fit the tool or would leave the API. An
    argument named like one of ``sealed`` (the connector's sealed headers, any case,
    any place) is never sent: MIZAN sends the sealed value itself."""
    if not isinstance(arguments, dict):
        raise OpenApiError("The arguments must be an object", "invalid_arguments")
    try:
        errors = sorted(
            Draft202012Validator(schema).iter_errors(arguments),
            key=lambda error: [str(part) for part in error.absolute_path],
        )
    except RecursionError:
        raise OpenApiError(
            "The arguments nest deeper than MIZAN checks", "invalid_arguments"
        ) from None
    if errors:
        first = errors[0]
        where = "/".join(str(part) for part in first.absolute_path) or "the arguments"
        raise OpenApiError(f"{where}: {first.message[:200]}", "invalid_arguments")
    path = str(request["path"])
    if path_problem(path):
        raise OpenApiError(
            "The operation's path could leave the API's address; read the document again",
            "invalid_arguments",
        )
    keys = {str(name).lower() for name in sealed}
    query: list[tuple[str, str]] = []
    headers: dict[str, str] = {}
    for item in request.get("arguments") or []:
        argument = Argument.model_validate(item)
        if argument.arg not in arguments or argument.name.lower() in keys:
            continue
        value = arguments[argument.arg]
        if argument.location == "path":
            text = _scalar(value)
            if text == "" or _dot_segment(text):
                raise OpenApiError(f"{argument.arg} cannot be {text!r}", "invalid_arguments")
            path = path.replace("{" + argument.name + "}", quote(text, safe=""))
        elif argument.location == "query":
            values = value if isinstance(value, list) else [value]
            query.extend((argument.name, _scalar(each)) for each in values if each is not None)
        else:
            if not model_may_set(argument.name):
                raise OpenApiError(
                    f"{argument.arg} is the header {argument.name!r}, which MIZAN does not "
                    "let a model set",
                    "invalid_arguments",
                )
            text = _scalar(value)
            if "\n" in text or "\r" in text:
                raise OpenApiError(f"{argument.arg} cannot hold a line break", "invalid_arguments")
            headers[argument.name] = text
    if "{" in path:
        raise OpenApiError("A path argument is missing", "invalid_arguments")
    url = base + path
    parts, home = urlsplit(url), urlsplit(base)
    # Segment by segment: a base of /v1 holds /v1 and /v1/pets, never /v10.
    inside = parts.path == home.path or parts.path.startswith(home.path.rstrip("/") + "/")
    if (parts.scheme, parts.netloc) != (home.scheme, home.netloc) or not inside:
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
    built = build(base, request, schema, arguments, secret_headers)
    # The sealed key goes last and replaces a header of its name in any case: an
    # argument can never send a second value, replace or read it.
    headers = httpx2.Headers(built.pop("headers"))
    for name, value in secret_headers.items():
        headers[name] = value
    headers["Accept"] = "application/json, */*;q=0.5"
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
