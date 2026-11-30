"""Checking a model's tool arguments against the tool's own schema before it runs.

Ported from the Harness Engineering reference harness (``validate``): a JSON Schema
subset (object, array, integer, number, boolean, string, enum, required, nested
properties and items, ``additionalProperties: false``) checked on the arguments a
model chose, with harmless drift repaired (``"42"`` → 42, ``"true"`` → True, 7 →
``"7"``). What does not fit goes back to the model as an error it can correct; the
tool never runs on it. Constructs outside the subset pass through unchecked.
"""

from __future__ import annotations

import re
from typing import Any

_INTEGER = re.compile(r"\s*-?\d+\s*")


def _types(schema: dict) -> list[str]:
    kind = schema.get("type")
    if isinstance(kind, list):
        return [str(item) for item in kind]
    return [str(kind)] if isinstance(kind, str) else []


def check(schema: Any, value: Any, path: str = "args") -> tuple[Any, list[str]]:
    """The value with harmless drift repaired, and what does not fit the schema."""
    if not isinstance(schema, dict):
        return value, []
    types = _types(schema)
    if value is None and ("null" in types or schema.get("nullable") is True):
        return value, []
    kind = next((item for item in types if item != "null"), None)
    errors: list[str] = []
    if kind == "object":
        if not isinstance(value, dict):
            return value, [f"{path}: expected an object"]
        properties = schema.get("properties") or {}
        fixed = dict(value)
        for key, sub in properties.items():
            if key in value:
                fixed[key], found = check(sub, value[key], f"{path}.{key}")
                errors += found
            elif key in (schema.get("required") or []):
                errors.append(f"{path}.{key}: required")
        if schema.get("additionalProperties") is False:
            errors += [f"{path}.{key}: unknown argument" for key in value if key not in properties]
        return fixed, errors
    if kind == "array":
        if not isinstance(value, list):
            return value, [f"{path}: expected an array"]
        items: list[Any] = []
        for index, item in enumerate(value):
            fixed_item, found = check(schema.get("items") or {}, item, f"{path}[{index}]")
            items.append(fixed_item)
            errors += found
        return items, errors
    if kind == "integer":
        if isinstance(value, str) and _INTEGER.fullmatch(value):
            value = int(value)
        elif isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: expected an integer")
    elif kind == "number":
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                pass
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            errors.append(f"{path}: expected a number")
    elif kind == "boolean":
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            value = value.strip().lower() == "true"
        if not isinstance(value, bool):
            errors.append(f"{path}: expected true or false")
    elif kind == "string":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str):
            errors.append(f"{path}: expected a string")
    if not errors and "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']}")
    return value, errors


def problem(errors: list[str]) -> dict:
    """The tool result a model reads when its arguments do not fit."""
    shown = errors[:8]
    return {
        "error": "The arguments do not match this tool's schema ("
        + "; ".join(shown)
        + "). Nothing ran: call it again with arguments that do.",
        "invalid_arguments": shown,
    }
