"""The model a person picks for a chat: which are listed, and the check a pick passes.

Listed (``GET /api/models``): the models of each provider configured on this server,
from the provider's live list where it has one (OpenRouter's catalog, an
OpenAI-compatible endpoint's ``GET /models``, Ollama's tags) and MIZAN's own table
otherwise, each with the price per million tokens Iqtisad charges (``api.prices``).

Checked (``/api/chat/stream``'s ``model_override``, before the chat is created or
anything is saved), with the provider ``create_provider`` would send it to:

- ``model_invalid``: not the shape of a model id;
- ``model_unknown``: no provider serves the name: no name rule reads it and the
  provider chosen by keys does not list it, or the provider's live list was read
  and does not hold it (before a list is read the provider itself is the judge);
- ``model_not_configured``: the provider that serves it has no key or address here
  (a Grok name never falls through to another provider's key).

Under ``MIZAN_OWNED_ONLY`` every choice is replaced by the owned model, so none is refused.
"""

from __future__ import annotations

import os
import re
from typing import Any

import providers

_SHAPE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}")
DISPLAY = {
    "anthropic": "Anthropic",
    "openrouter": "OpenRouter",
    "openai": "OpenAI",
    "ollama": "Ollama",
    "ruh": "Rūḥ",
    "mizan-owned": "MIZAN",
}


class ModelRefused(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _unknown(model: str) -> ModelRefused:
    return ModelRefused(
        "model_unknown",
        f"No provider on this server serves a model named {model!r}. Pick one from the list.",
    )


def _not_configured(provider: str) -> ModelRefused:
    return ModelRefused(
        "model_not_configured",
        f"This model needs {display(provider)}, which is not set up on this server. "
        "Pick another model, or ask an administrator to add it.",
    )


def display(provider: str) -> str:
    endpoint = providers.COMPATIBLE_ENDPOINTS.get(provider)
    if endpoint:
        return str(endpoint.get("display") or provider)
    return DISPLAY.get(provider, provider)


def configured(provider: str, model: str = "") -> bool:
    """Whether this server can call ``provider`` (for ``model``, where it matters)."""
    if provider == "anthropic":
        return os.getenv("ANTHROPIC_API_KEY", "").startswith("sk-ant-")
    if provider == "openrouter":
        return bool(os.getenv("OPENROUTER_API_KEY", ""))
    if provider == "openai":
        return bool(os.getenv("OPENAI_API_KEY", ""))
    if provider in providers.COMPATIBLE_ENDPOINTS:
        return bool(providers.compatible_configured(provider))
    if provider == "ollama":
        # Its default address is only a guess: listed and allowed once it is set.
        return bool(os.getenv("OLLAMA_URL", ""))
    if provider == "ruh":
        if model == "ruh-remote":
            return bool(
                os.getenv("RUNPOD_ENDPOINT_ID", "")
                and (os.getenv("RUNPOD_API_KEY") or os.getenv("RUNPOD_API_TOKEN"))
            )
        return bool(providers.ruh_enabled()) and bool(providers.ruh_checkpoint_path())
    return provider == "mizan-owned"


def _live(provider: str) -> set[str] | None:
    """The ids the provider's live list holds, or None before it was read."""
    if provider == "openrouter":
        return set(providers._OPENROUTER_CATALOG) or None
    if provider in providers.COMPATIBLE_ENDPOINTS:
        return {str(row["id"]) for row in providers.compatible_models(provider)} or None
    return None


def _named(provider: str) -> set[str]:
    """MIZAN's own table and the defaults for this provider."""
    ids = {str(row["id"]) for row in providers.PROVIDER_MODELS.get(provider, [])}
    ids.add(providers.get_default_model(provider))
    return {item for item in ids if item}


def check(model: str) -> str:
    """The provider a chosen model goes to, or ``ModelRefused`` with a typed code."""
    from mizan_owned.provider import owned_only

    if owned_only() or model == "mizan-owned":
        return "mizan-owned"
    if not _SHAPE.fullmatch(model or "") or ".." in model:
        raise ModelRefused("model_invalid", "That is not a model id. Pick one from the list.")
    family: str | None = providers.model_family(model)
    route: str | None = providers.model_route(model)
    if family is not None and route is None:
        raise _not_configured(family)
    if route is None:
        # No name rule reads it: it goes to the provider chosen by keys, which must list it.
        route = str(providers.key_provider())
        if model not in (_live(route) or set()) | _named(route):
            raise _unknown(model)
    else:
        live = _live(route)
        if live is not None and model not in live | _named(route):
            raise _unknown(model)
    if not configured(route, model):
        raise _not_configured(route)
    return route


# --- what the picker lists ------------------------------------------------------


def _row(provider: str, model: dict, default: str) -> dict[str, Any]:
    from api import prices

    model_id = str(model.get("id") or "")
    price = prices.lookup(model_id) or (
        prices.lookup(f"local/{model_id}") if model.get("local") else None
    )
    context = model.get("context") or 0
    return {
        "id": model_id,
        "name": str(model.get("name") or model_id),
        "provider": provider,
        "provider_name": display(provider),
        "input_per_million": price[0] if price else None,
        "output_per_million": price[1] if price else None,
        "context": int(context) if isinstance(context, (int, float)) else 0,
        "vision": bool(model.get("vision") or model.get("images")),
        "default": model_id == default,
    }


async def available() -> list[dict[str, Any]]:
    """Every model a person may pick here, provider by provider."""
    from mizan_owned.provider import owned_only

    status = providers.get_provider_status()
    default = str(status.get("default_model") or "")
    if owned_only():
        return [_row("mizan-owned", providers.PROVIDER_MODELS["mizan-owned"][0], default)]
    rows: list[dict[str, Any]] = []
    for name in ("anthropic", "openai"):
        if configured(name):
            rows += [_row(name, model, default) for model in providers.PROVIDER_MODELS[name]]
    if configured("openrouter"):
        rows += [
            _row("openrouter", {"id": model_id, **info}, default)
            for model_id, info in sorted(providers._OPENROUTER_CATALOG.items())
        ]
    for name, endpoint in providers.COMPATIBLE_ENDPOINTS.items():
        if configured(name):
            local = bool(endpoint.get("keyless"))
            rows += [
                _row(name, {**model, "local": local}, default)
                for model in await providers.fetch_compatible_models(name)
            ]
    if configured("ollama"):
        rows += [
            _row("ollama", {**model, "local": True}, default)
            for model in await providers.fetch_ollama_models()
        ]
    rows += [
        _row("ruh", model, default)
        for model in providers.PROVIDER_MODELS["ruh"]
        if configured("ruh", str(model["id"]))
    ]
    return rows


def search(rows: list[dict[str, Any]], words: str) -> list[dict[str, Any]]:
    needles = words.lower().split()
    return [
        row
        for row in rows
        if all(
            needle in f"{row['id']} {row['name']} {row['provider_name']}".lower()
            for needle in needles
        )
    ]
