"""Which model answers a chat that names none: a policy read from ``MIZAN_MODEL_ROUTES``.

The policy is data, not code. A JSON list of routes, tried in order; the first whose
conditions all hold names the model:

    [{"when": {"modes": ["ask", "plan"], "providers": ["anthropic"], "max_chars": 400},
      "model": "claude-haiku-5-5"}]

Every condition is optional (a route with no ``when`` always matches). Adding a model, a
provider or a rule is a settings change. An empty policy routes nothing, so the agent's
own model answers as before. A policy that does not parse raises
:class:`RoutingConfigError` where it is read (on save, and on every chat), never a silent
fallback to some other model.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

import runtime_settings

KEY = "MIZAN_MODEL_ROUTES"


class RoutingConfigError(runtime_settings.ConfigError):
    def __init__(self, message: str):
        super().__init__(KEY, message)


class When(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    modes: tuple[str, ...] | None = None
    providers: tuple[str, ...] | None = None
    max_chars: int | None = Field(default=None, ge=0)

    def holds(self, *, mode: str, provider: str, chars: int) -> bool:
        if self.modes is not None and mode not in self.modes:
            return False
        if self.providers is not None and provider not in self.providers:
            return False
        return self.max_chars is None or chars <= self.max_chars


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    when: When = When()
    model: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")


def parse(raw: str) -> tuple[Route, ...]:
    """The routes ``raw`` holds; ``RoutingConfigError`` naming the problem otherwise."""
    if not raw.strip():
        return ()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RoutingConfigError(f"not JSON: {exc.msg} at character {exc.pos}") from None
    if not isinstance(data, list):
        raise RoutingConfigError("expected a JSON list of routes")
    routes = []
    for index, item in enumerate(data):
        try:
            routes.append(Route.model_validate(item))
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"]) or "route"
            raise RoutingConfigError(f"route {index}: {where}: {first['msg']}") from None
    return tuple(routes)


def route(*, mode: str, provider: str, chars: int) -> str | None:
    """The model the current policy names for this request, or None when no route matches."""
    for candidate in parse(runtime_settings.current(KEY)):
        if candidate.when.holds(mode=mode, provider=provider, chars=chars):
            return candidate.model
    return None
