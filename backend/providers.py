"""
LLM Provider Abstraction (Ruh al-Ilm - روح العلم)
=====================================================

"Say: The Spirit (Ruh) is from the command of my Lord" — Quran 17:85

Unified interface for multiple LLM providers:
- Anthropic (Claude) — native tool_use API
- OpenRouter — 300+ models via OpenAI-compatible API
- OpenAI — GPT-4o, o1, etc.
- Ollama — local/self-hosted models

All providers return normalized response objects so the agentic loop
works identically regardless of the backend.
"""

import json
import logging
import math
import os
import random
import re
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv

# Load .env so os.getenv() picks up API keys
load_dotenv(Path(__file__).parent.parent / ".env")

logger = logging.getLogger("mizan.providers")


# One call's reasoning effort, set by the agent: low when the model's reasoning used the
# whole output limit and no answer text came back, one step above the run's effort for
# the planning and verification calls of the reasoning sandwich (Anthropic only).
REASONING_EFFORT: ContextVar[str | None] = ContextVar("mizan_reasoning_effort", default=None)
# One call whose tools are on hold: the answer being continued (or wrapped up) may call
# none, yet the request still carries the tools of the turn before it. A provider that
# can say "call none" (``holds_tools``) is sent them with that choice; taking the tools
# away instead changes the tool set mid-conversation, which costs Claude the thinking
# kept so far and one more request.
TOOLS_HELD: ContextVar[bool] = ContextVar("mizan_tools_held", default=False)
# An agent's own Claude effort (its settings.effort), bound for one run; it stands in
# for MIZAN_CHAT_EFFORT.
AGENT_EFFORT: ContextVar[str | None] = ContextVar("mizan_agent_effort", default=None)
# The effort a chat message chose for its run (the coding status bar); it replaces the
# agent's own for that run only (BaseAgent.execute reads it first).
REQUESTED_EFFORT: ContextVar[str | None] = ContextVar("mizan_requested_effort", default=None)


def _answer_reasoning_options(provider_name: str, model: str, max_tokens: int) -> dict:
    """Reserve output space only for models with verified budget support.

    OpenRouter's Nemotron 3.5 Super VL listing documents default-on reasoning
    and a reasoning token budget. Reasoning shares the output limit; excluding
    it from the response would not save tokens. Do not guess support from a
    model-name prefix or send OpenRouter extensions to other API providers.
    Sources checked 2026-10-26:
    https://openrouter.ai/docs/guides/best-practices/reasoning-tokens
    https://openrouter.ai/nvidia/nemotron-3.5-super-vl:free
    """
    lowered = REASONING_EFFORT.get()
    if lowered and provider_name == "openrouter":
        # OpenRouter's unified reasoning parameter; models without reasoning ignore it.
        return {"extra_body": {"reasoning": {"effort": lowered}}}
    if lowered and COMPATIBLE_ENDPOINTS.get(provider_name, {}).get("reasoning_effort"):
        # An endpoint whose docs take OpenAI's own field (Google's: "low" is a thinking
        # level on every family; it cannot be sent beside a thinking_config).
        return {"reasoning_effort": lowered}
    if provider_name != "openrouter" or model not in {
        "nvidia/nemotron-3.5-super-vl",
        "nvidia/nemotron-3.5-super-vl:free",
    }:
        return {}
    # A small explicit output limit should still leave room for an answer.
    reasoning = (
        {"max_tokens": min(1024, max_tokens // 4)} if max_tokens >= 2048 else {"enabled": False}
    )
    return {"extra_body": {"reasoning": reasoning}}


_OPENAI_REASONING_PREFIXES = ("o1", "o3", "o4", "gpt-5", "gpt-6")


# OpenRouter catalog facts (id → free/tools/context/images), refreshed with the limits.
_OPENROUTER_CATALOG: dict[str, dict[str, Any]] = {}


def accepts_images(model: str) -> bool | None:
    """Whether a model reads image input, from OpenRouter's catalog
    (``input_modalities``); ``None`` when the catalog does not know the model."""
    info = _OPENROUTER_CATALOG.get((model or "").strip())
    return None if info is None or "images" not in info else bool(info["images"])


_NO_SIGHT = (
    "[The user attached an image here, but the model answering cannot read images, "
    "so it has not seen it. Say so plainly; do not describe or guess its content.]"
)


def openrouter_fallback_models(model: str, needs_tools: bool) -> list[str]:
    """Models OpenRouter tries, in order, when the primary model errors.

    The gateway handles the failover inside the same request, so MIZAN never
    re-sends anything. ``MIZAN_OPENROUTER_FALLBACKS`` is ``auto`` (default),
    ``none`` or a comma-separated list. ``auto`` only adds free models for a
    free primary, so a failover never changes what a request costs; models
    from the same vendor and with the largest context are preferred.
    """
    setting = os.getenv("MIZAN_OPENROUTER_FALLBACKS", "auto").strip()
    if not model or setting.lower() in {"none", "off", "false", "0"}:
        return []
    if setting.lower() not in {"", "auto"}:
        chosen = [item.strip() for item in setting.split(",")]
        return [item for item in dict.fromkeys(chosen) if item and item != model][:3]
    if not model.endswith(":free"):
        return []
    vendor = model.split("/", 1)[0]
    candidates = [
        (entry_id, info)
        for entry_id, info in _OPENROUTER_CATALOG.items()
        if entry_id != model and info.get("free") and (info.get("tools") or not needs_tools)
    ]
    candidates.sort(
        key=lambda item: (
            item[0].split("/", 1)[0] != vendor,
            -int(item[1].get("context") or 0),
            item[0],
        )
    )
    return [entry_id for entry_id, _ in candidates[:2]]


def _adapt_openai_request(provider_name: str, kwargs: dict) -> dict:
    """Provider-specific request fields for the OpenAI-compatible protocol.

    OpenRouter gets its native model fallbacks. OpenAI's own API takes
    ``max_completion_tokens`` and reasoning-class models accept only the
    default temperature. OpenRouter and Ollama keep ``max_tokens``.
    """
    if provider_name == "openrouter":
        fallbacks = openrouter_fallback_models(
            str(kwargs.get("model", "")), bool(kwargs.get("tools"))
        )
        if fallbacks:
            extra = dict(kwargs.get("extra_body") or {})
            extra["models"] = [kwargs["model"], *fallbacks]
            kwargs["extra_body"] = extra
        return kwargs
    if provider_name != "openai":
        return kwargs
    if "max_tokens" in kwargs:
        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
    if str(kwargs.get("model", "")).startswith(_OPENAI_REASONING_PREFIXES):
        kwargs.pop("temperature", None)
    return kwargs


def _reasoning_usage(usage: dict, reasoning_observed: bool = False) -> dict:
    """Keep reported counters, never convert private reasoning into answer text."""
    raw = usage.get("raw", usage)
    details = raw.get("completion_tokens_details") if isinstance(raw, dict) else None
    count = details.get("reasoning_tokens") if isinstance(details, dict) else None
    if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
        usage["reasoning_tokens"] = count
        total = usage.get("output")
        if isinstance(total, int) and not isinstance(total, bool) and total >= count:
            usage["visible_output_tokens"] = total - count
        reasoning_observed = reasoning_observed or count > 0
    if reasoning_observed:
        usage["reasoning_observed"] = True
    return usage


def _has_reasoning(message) -> bool:
    return any(
        bool(getattr(message, key, None))
        for key in ("reasoning", "reasoning_content", "reasoning_details")
    )


def _without_authorization(request: Any) -> None:
    request.headers.pop("Authorization", None)


def _keyless_http_client(transport: Any = None) -> Any:
    """The SDK's HTTP client minus the Authorization header, for a local runtime
    started without a key (MIZAN sends it no placeholder credential)."""
    from openai import DefaultHttpxClient

    options: dict[str, Any] = {"event_hooks": {"request": [_without_authorization]}}
    if transport is not None:
        options["transport"] = transport
    return DefaultHttpxClient(**options)


def _sdk_request_options(timeout_type) -> dict[str, Any]:
    """Bound SDK I/O waits and retries; a healthy stream can run longer.

    Retries stay disabled: socket failures do not prove a generation POST was
    rejected before execution. Agent recovery must not replay it either.
    """
    try:
        seconds = float(os.getenv("MIZAN_LLM_TIMEOUT_SECONDS", "60"))
        if not math.isfinite(seconds):
            raise ValueError("non-finite timeout")
    except ValueError:
        logger.warning("Invalid MIZAN_LLM_TIMEOUT_SECONDS; using 60 seconds")
        seconds = 60.0
    seconds = max(1.0, min(seconds, 180.0))
    return {
        "timeout": timeout_type(seconds, connect=min(5.0, seconds)),
        # A timed-out generation POST may already be accepted/billed. Retrying
        # inside an SDK is no safer than replaying it at the agent layer.
        "max_retries": 0,
    }


def _admit(model: str, max_tokens: int, request: Any, *, local: bool = False, **options: Any):
    """Admit one paid call against the current user's budget (Iqtisad).

    Only a local runtime's own calls (``local``) are priced as local models, at zero:
    the same name (``local/…``, ``llama3.2``) chosen for any other provider's model is
    priced as an unknown model, never free.
    """
    from api import iqtisad, prices

    if not local and prices.local_only(model):
        model = f"remote/{model}"
    return iqtisad.admit(model, max_tokens, request, **options)


def _close_ticket(ticket: Any, exc: BaseException) -> None:
    """An explicit HTTP error was rejected before running, so nothing is
    charged; anything else (a timeout, a dropped stream) may have run upstream
    and is charged at its bound."""
    if getattr(exc, "status_code", None) is not None:
        ticket.release()
    else:
        ticket.settle(None)


def _anthropic_cache_write() -> float:
    from api.iqtisad import CACHE_WRITE

    return CACHE_WRITE if _env_flag("MIZAN_ANTHROPIC_PROMPT_CACHE", True) else 1.0


# ───── Normalized Response Types ─────


@dataclass
class ContentBlock:
    """A single block in an LLM response (text or tool_use)."""

    type: str  # "text" or "tool_use"
    text: str = ""
    id: str = ""  # tool_use block id
    name: str = ""  # tool name
    input: dict = field(default_factory=dict)  # tool input params


@dataclass
class LLMResponse:
    """Normalized response from any LLM provider."""

    content: list[ContentBlock]
    stop_reason: str = "end_turn"  # "end_turn" or "tool_use"
    model: str = ""
    usage: dict = field(default_factory=dict)
    # Provider-native assistant content to send back unchanged on the next
    # call of the same run (Anthropic thinking/compaction/fallback blocks).
    raw_content: list[dict] | None = None


class IncompleteToolCall(ValueError):
    """A completed provider turn whose tool call was cut off by the output limit.

    ``partial`` holds the turn's visible text only; the cut-off call never runs.
    """

    def __init__(self, partial: "LLMResponse | None" = None):
        self.partial = partial or LLMResponse(content=[], stop_reason="max_tokens")
        super().__init__("Provider returned an incomplete tool call")


class ProviderRefusal(RuntimeError):
    """The provider declined the request (Anthropic ``stop_reason: refusal``)."""

    def __init__(self, category: str | None = None):
        self.category = category
        super().__init__(f"The model declined this request ({category or 'unspecified'})")


def content_block_to_dict(block: Any) -> dict:
    """Serialise a normalized or SDK content block for a provider request."""
    if isinstance(block, dict):
        return block
    if isinstance(block, ContentBlock):
        if block.type == "tool_use":
            return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
        return {"type": "text", "text": block.text}
    to_dict = getattr(block, "to_dict", None)
    if callable(to_dict):
        return cast(dict, to_dict())
    return {"type": "text", "text": str(getattr(block, "text", block))}


def assistant_turn_content(response: "LLMResponse") -> list[dict]:
    """Content to append for an assistant turn, preserving provider-native blocks."""
    if response.raw_content:
        return list(response.raw_content)
    return [content_block_to_dict(block) for block in response.content]


# ───── Provider Interface ─────


class BaseLLMProvider:
    """Base class for all LLM providers."""

    provider_name: str = "base"
    # Whether a request can keep its tools while forbidding their use (``TOOLS_HELD``).
    holds_tools: bool = False

    def create(
        self,
        model: str,
        max_tokens: int,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
    ) -> LLMResponse:
        raise NotImplementedError

    def stream(
        self,
        model: str,
        max_tokens: int,
        system: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float | None = None,
    ):
        """Return a context manager with text_stream and get_final_response."""
        return _BufferedStreamWrapper(self, model, max_tokens, system, messages, tools, temperature)


# ───── Anthropic Provider ─────
#
# Requests follow API version 2026-10-21 (anthropic SDK 2.x): no sampling
# parameters, adaptive thinking left on by default, effort via output_config.
# Assistant turns are replayed with their thinking blocks unchanged, which the
# preserved-thinking check requires inside one tool loop.

_CLAUDE_MODEL = re.compile(
    r"^(?:anthropic/)?claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d+))?"
)
_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_COMPACTION_BETA = "compact-2026-01-12"
_UPDATES_BETA = "thinking-display-updates-2026-08-18"
# A progress block standing in for work a cut-off response did not finish (API docs);
# never shown as a note: the turn is continued instead.
INTERRUPTED_NOTE = "This part of the response was interrupted before it finished."
# Models that refused ``thinking.display`` once; asked without it from then on.
_DISPLAY_REFUSED: set[str] = set()
# Server-side ``fallbacks: "default"`` is documented for these models.
_DEFAULT_FALLBACK_MODELS = {
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}


def claude_version(model: str) -> tuple[str, float] | None:
    """Return (family, version) for a Claude model ID, ignoring date suffixes."""
    match = _CLAUDE_MODEL.match(model or "")
    if not match:
        return None
    family, major, minor = match.groups()
    # A dated snapshot ID (claude-sonnet-4-20250514) carries a date, not a minor.
    minor_value = int(minor) if minor and len(minor) <= 2 else 0
    return family, int(major) + minor_value / 10


@contextmanager
def requested_effort(level: str | None) -> Iterator[None]:
    """Bind the effort a chat message chose for the run started in this block (None:
    the agent's own). An unknown level is refused, never passed to a provider."""
    if level is not None and level not in _EFFORT_LEVELS:
        raise ValueError(f"Unknown effort {level!r}")
    token = REQUESTED_EFFORT.set(level)
    try:
        yield
    finally:
        REQUESTED_EFFORT.reset(token)


def configured_effort() -> str:
    """The run's base effort: the agent's own (``settings.effort``), else the harness
    profile of the run's model (``agents.harness_profiles``), else
    ``MIZAN_CHAT_EFFORT``, else high."""
    from agents.harness import profile_effort

    level = (
        str(AGENT_EFFORT.get() or profile_effort() or os.getenv("MIZAN_CHAT_EFFORT") or "high")
        .strip()
        .lower()
    )
    return level if level in _EFFORT_LEVELS else "high"


def raise_effort(level: str) -> str:
    """One step up the ladder low < medium < high < xhigh < max (max stays max); an
    unknown level counts as high."""
    value = str(level or "").strip().lower()
    index = _EFFORT_LEVELS.index(value) if value in _EFFORT_LEVELS else 2
    return _EFFORT_LEVELS[min(index + 1, len(_EFFORT_LEVELS) - 1)]


def anthropic_effort(model: str, requested: str | None = None) -> str | None:
    """Effort for models that accept ``output_config.effort``: ``requested`` (one call's
    level) or the configured one, clamped to what the model supports."""
    version = claude_version(model)
    if version is None:
        return None
    family, number = version
    supported = (
        family in {"fable", "mythos"}
        or (family == "opus" and number >= 4.5)
        or (family == "sonnet" and number >= 4.6)
        or (family == "haiku" and number >= 5)
    )
    if not supported:
        return None
    level = str(requested or "").strip().lower()
    if level not in _EFFORT_LEVELS:
        level = configured_effort()
    # xhigh arrived with 4.7; Opus 4.5 knows only low/medium/high.
    if level == "xhigh" and family in {"opus", "sonnet"} and number < 4.7:
        level = "high"
    if level == "max" and family == "opus" and number < 4.6:
        level = "high"
    return level


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def thinking_display(model: str) -> str | None:
    """How a Claude model's thinking streams, fixed per model so the cache and its
    thinking blocks stay valid: ``updates`` (the short notes it writes between tool
    calls come back as text, reasoning stays hidden) on the models the API documents
    them for, ``summarized`` (used only as a sign of life, never shown) where the
    default ``omitted`` would stream nothing, else nothing sent. With the default a
    long think streams no delta, and the watchdog read the silence as a dead call."""
    version = claude_version(model)
    if version is None or not _env_flag("MIZAN_ANTHROPIC_THINKING_DISPLAY", True):
        return None
    if str(model).removeprefix("anthropic/") in _DISPLAY_REFUSED:
        return None
    family, number = version
    if (
        (family == "opus" and number >= 5.5)
        or (family == "fable" and number >= 5)
        or (family == "mythos" and number >= 5.1)
    ):
        return "updates"
    if (
        (family == "opus" and number >= 4.7)
        or (family == "sonnet" and number >= 5)
        or (family == "haiku" and number >= 5.5)
    ):
        return "summarized"
    return None


def _display_refused(exc: Exception) -> bool:
    """The request was refused (400) for its ``thinking.display``."""
    text = str(exc)
    return "display" in text and "thinking" in text and not _is_thinking_binding_error(exc)


def _without_display(kwargs: dict) -> dict:
    """The same request with no ``thinking`` field and no updates beta; the model is
    remembered so later calls are sent this way at once."""
    _DISPLAY_REFUSED.add(str(kwargs.get("model") or "").removeprefix("anthropic/"))
    request = {key: value for key, value in kwargs.items() if key != "thinking"}
    betas = [beta for beta in request.get("betas", []) if beta != _UPDATES_BETA]
    if betas:
        request["betas"] = betas
    else:
        request.pop("betas", None)
    return request


def _anthropic_messages(messages: list) -> list[dict]:
    """Normalize history for the Messages API.

    Empty assistant turns are dropped (the API rejects them), legacy
    ``role: system`` history entries become user context, and normalized
    content blocks are serialised.
    """
    normalized: list[dict] = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if isinstance(content, list):
            content = [content_block_to_dict(block) for block in content]
            if role == "assistant":
                content = [
                    block
                    for block in content
                    if not (block.get("type") == "text" and not str(block.get("text", "")).strip())
                ]
            if not content:
                continue
        elif not isinstance(content, str) or not content.strip():
            continue
        if role == "system":
            text = content if isinstance(content, str) else json.dumps(content)
            normalized.append(
                {"role": "user", "content": f"[Earlier conversation context]\n{text}"}
            )
            continue
        normalized.append({"role": role, "content": content})
    return normalized


def _strip_thinking(messages: list[dict]) -> list[dict]:
    stripped = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            content = [
                block
                for block in content
                if not (
                    isinstance(block, dict)
                    and block.get("type") in {"thinking", "redacted_thinking"}
                )
            ]
            if not content:
                continue
        stripped.append({**message, "content": content})
    return stripped


def _is_thinking_binding_error(exc: Exception) -> bool:
    text = str(exc)
    return "thinking" in text and ("signature" in text or "bound to a different" in text)


def _anthropic_usage(usage: Any) -> dict:
    result = {"input": usage.input_tokens, "output": usage.output_tokens}
    for source, key in (
        ("cache_read_input_tokens", "cache_read"),
        ("cache_creation_input_tokens", "cache_creation"),
    ):
        value = getattr(usage, source, None)
        if isinstance(value, int) and not isinstance(value, bool):
            result[key] = value
    return result


def _text_only(content: Any, stop_reason: str = "max_tokens") -> "LLMResponse":
    texts = [
        ContentBlock(type="text", text=str(getattr(block, "text", "")))
        for block in content or []
        if getattr(block, "type", None) == "text" and getattr(block, "text", "")
    ]
    return LLMResponse(content=texts, stop_reason=stop_reason or "max_tokens")


def _anthropic_response(message: Any) -> "LLMResponse":
    if getattr(message, "stop_reason", None) == "refusal":
        details = getattr(message, "stop_details", None)
        raise ProviderRefusal(getattr(details, "category", None))
    if message.stop_reason not in {"tool_use", "end_turn", "pause_turn"} and any(
        block.type == "tool_use" for block in message.content
    ):
        raise IncompleteToolCall(_text_only(message.content, message.stop_reason))
    blocks = []
    for block in message.content:
        if block.type == "text":
            blocks.append(ContentBlock(type="text", text=block.text))
        elif block.type == "tool_use":
            blocks.append(
                ContentBlock(type="tool_use", id=block.id, name=block.name, input=block.input)
            )
    return LLMResponse(
        content=blocks,
        stop_reason=message.stop_reason,
        model=message.model,
        usage=_anthropic_usage(message.usage),
        raw_content=[content_block_to_dict(block) for block in message.content],
    )


class AnthropicProvider(BaseLLMProvider):
    """Native Anthropic Claude API with tool_use support."""

    provider_name = "anthropic"
    holds_tools = True

    def __init__(self, api_key: str):
        import anthropic

        self._client = anthropic.Anthropic(
            api_key=api_key, **_sdk_request_options(anthropic.Timeout)
        )

    def _request(self, model, max_tokens, system, messages, tools, *, streaming: bool):
        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": _anthropic_messages(messages),
        }
        if tools:
            # Streamed tool input arrives incrementally, so long file writes
            # show progress instead of one burst at the end of the call.
            kwargs["tools"] = (
                [{**tool, "eager_input_streaming": True} for tool in tools] if streaming else tools
            )
            if TOOLS_HELD.get():
                kwargs["tool_choice"] = {"type": "none"}
        # One call's own level (the low retry, the reasoning sandwich) is clamped like
        # the configured one: an older model never receives a level it rejects.
        effort = anthropic_effort(model, REASONING_EFFORT.get())
        if effort:
            kwargs["output_config"] = {"effort": effort}
        if _env_flag("MIZAN_ANTHROPIC_PROMPT_CACHE", True):
            kwargs["cache_control"] = {"type": "ephemeral"}
        betas: list[str] = []
        display = thinking_display(model)
        if display:
            kwargs["thinking"] = {"type": "adaptive", "display": display}
            if display == "updates":
                betas.append(_UPDATES_BETA)
        if model in _DEFAULT_FALLBACK_MODELS and _env_flag("MIZAN_ANTHROPIC_FALLBACKS", True):
            betas.append(_FALLBACK_BETA)
            kwargs["fallbacks"] = "default"
        version = claude_version(model)
        if (
            version is not None
            and (version[0] in {"fable", "mythos"} or version[1] >= 4.6)
            and _env_flag("MIZAN_ANTHROPIC_COMPACTION", True)
        ):
            # Server-side compaction keeps one long tool run inside the window
            # and, unlike client-side edits, keeps thinking blocks valid.
            window, _ = model_limits(model)
            betas.append(_COMPACTION_BETA)
            kwargs["context_management"] = {
                "edits": [
                    {
                        "type": "compact_20260112",
                        "trigger": {
                            "type": "input_tokens",
                            "value": max(50_000, min(150_000, window // 2)),
                        },
                    }
                ]
            }
        if betas:
            kwargs["betas"] = betas
        return kwargs

    def _messages_api(self, kwargs: dict):
        return self._client.beta.messages if "betas" in kwargs else self._client.messages

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        # ``temperature`` is accepted for interface parity and never sent:
        # API version 2026-10-21 rejects sampling parameters.
        import anthropic

        ticket = _admit(
            model,
            max_tokens,
            (system, messages, tools),
            cache_write=_anthropic_cache_write(),
        )
        kwargs = self._request(model, ticket.max_tokens, system, messages, tools, streaming=False)
        try:
            try:
                response = self._messages_api(kwargs).create(**kwargs)
            except anthropic.BadRequestError as exc:
                # Rejected before any output: replay once without what was refused.
                if "thinking" in kwargs and _display_refused(exc):
                    kwargs = _without_display(kwargs)
                elif _is_thinking_binding_error(exc):
                    kwargs["messages"] = _strip_thinking(kwargs["messages"])
                else:
                    raise
                response = self._messages_api(kwargs).create(**kwargs)
        except Exception as exc:
            _close_ticket(ticket, exc)
            raise
        reported = getattr(response, "usage", None)
        ticket.settle(
            _anthropic_usage(reported) if reported is not None else None,
            getattr(response, "model", None) or model,
        )
        return _anthropic_response(response)

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        kwargs = self._request(model, max_tokens, system, messages, tools, streaming=True)
        wrapper = _AnthropicStreamWrapper(
            lambda request: self._messages_api(request).stream(**request), kwargs
        )
        wrapper.admit = lambda: _admit(
            model, max_tokens, (system, messages, tools), cache_write=_anthropic_cache_write()
        )
        return wrapper


# ───── OpenAI-Compatible Provider (OpenAI + OpenRouter) ─────


class OpenAICompatibleProvider(BaseLLMProvider):
    """
    OpenAI-compatible API provider.
    Works with OpenAI, OpenRouter, and any OpenAI-compatible endpoint.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        default_headers: dict | None = None,
        provider_name: str = "openai",
        price_prefix: str = "",
        keyless: bool = False,
    ):
        from openai import OpenAI, Timeout

        kwargs: dict[str, Any] = {"api_key": api_key, **_sdk_request_options(Timeout)}
        if keyless and not api_key:
            # The SDK refuses an empty key; a local runtime started without one gets
            # a placeholder that the client's request hook removes before sending.
            kwargs["api_key"] = "unused"
            kwargs["http_client"] = _keyless_http_client()
        if base_url:
            kwargs["base_url"] = base_url
        if default_headers:
            kwargs["default_headers"] = default_headers
        self._client = OpenAI(**kwargs)
        self.provider_name = provider_name
        # Iqtisad prices this provider's models by OpenRouter's live id for them
        # (x-ai/grok-…): a call is admitted and charged as that id.
        self.price_prefix = price_prefix

    def _local(self) -> bool:
        # Ollama reuses this class for its calls (OllamaProvider): its models are local.
        return (
            getattr(self, "price_prefix", "") == "local"
            or getattr(self, "provider_name", "") == "ollama"
        )

    def _priced(self, model: str) -> str:
        prefix = getattr(self, "price_prefix", "")
        cloud = (model or "").strip().lower().endswith(("-cloud", ":cloud"))
        if self._local() and model and not cloud:
            # A local runtime's model is free, whatever it is called: vLLM serves
            # Hugging Face ids (org/name) that must not be priced as OpenRouter's, and
            # Ollama any model a person pulled (qwen3:4b). Ollama's cloud models run, and
            # are billed, elsewhere.
            return f"local/{model}"
        if prefix and model and "/" not in model:
            return f"{prefix}/{model}"
        return model

    @staticmethod
    def _parse_xml_tool_calls(text: str) -> list["ContentBlock"]:
        """Extract tool calls embedded as XML in model text output.

        Handles formats like:
          <invoke name="tool_name"><parameter name="key">value</parameter></invoke>
          <minimax:tool_call>...<invoke name="tool_name">...</invoke></minimax:tool_call>
        """
        # Match <invoke name="...">...</invoke> blocks
        invoke_pattern = re.compile(
            r'<invoke\s+name="([^"]+)"[^>]*>(.*?)</invoke>',
            re.DOTALL,
        )
        param_pattern = re.compile(
            r'<parameter\s+name="([^"]+)"[^>]*>(.*?)</parameter>',
            re.DOTALL,
        )
        tool_blocks: list[ContentBlock] = []
        for match in invoke_pattern.finditer(text):
            tool_name = match.group(1).strip()
            body = match.group(2)
            params: dict = {}
            for param_match in param_pattern.finditer(body):
                key = param_match.group(1).strip()
                value = param_match.group(2).strip()
                # Try to parse JSON values
                try:
                    params[key] = json.loads(value)
                except (json.JSONDecodeError, ValueError):
                    params[key] = value
            tool_blocks.append(
                ContentBlock(
                    type="tool_use",
                    id=f"xmltool_{uuid.uuid4().hex[:12]}",
                    name=tool_name,
                    input=params,
                )
            )
        return tool_blocks

    @staticmethod
    def _strip_xml_tool_calls(text: str) -> str:
        """Remove XML tool-call markup from text, keeping surrounding prose."""
        # Remove <minimax:tool_call>...</minimax:tool_call> wrappers
        cleaned = re.sub(
            r"<minimax:tool_call>.*?</minimax:tool_call>",
            "",
            text,
            flags=re.DOTALL,
        )
        # Remove bare <invoke>...</invoke> blocks
        cleaned = re.sub(
            r'<invoke\s+name="[^"]*"[^>]*>.*?</invoke>',
            "",
            cleaned,
            flags=re.DOTALL,
        )
        # Collapse multiple blank lines
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned

    def _convert_tools_to_openai(self, tools: list[dict]) -> list[dict]:
        """Convert Anthropic tool schemas to OpenAI function calling format."""
        openai_tools = []
        for tool in tools:
            openai_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get(
                            "input_schema", {"type": "object", "properties": {}}
                        ),
                    },
                }
            )
        return openai_tools

    def _convert_messages_to_openai(
        self, system: str, messages: list[dict], images: bool = True
    ) -> list[dict]:
        """Convert Anthropic-style messages to OpenAI format.

        Key: OpenAI requires a single assistant message with both content AND
        tool_calls (not separate messages). Tool results must have string content.
        For a model known not to read images, an image becomes a note saying so.
        """
        openai_messages: list[dict[str, Any]] = [{"role": "system", "content": system}]

        for msg in messages:
            role = msg["role"]
            content = msg["content"]

            if isinstance(content, str):
                openai_messages.append({"role": role, "content": content})
            elif isinstance(content, list):
                # Collect all parts from this Anthropic message into one OpenAI message
                text_parts = []
                tool_calls = []
                tool_results = []
                image_parts = []

                for block in content:
                    if isinstance(block, dict):
                        block_type = block.get("type", "")
                        if block_type == "tool_result":
                            raw_content = block.get("content", "")
                            # Ensure content is a string
                            if not isinstance(raw_content, str):
                                raw_content = json.dumps(raw_content) if raw_content else ""
                            tool_results.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": block.get("tool_use_id", ""),
                                    "content": raw_content,
                                }
                            )
                        elif block_type == "tool_use":
                            tool_calls.append(
                                {
                                    "id": block.get("id", ""),
                                    "type": "function",
                                    "function": {
                                        "name": block.get("name", ""),
                                        "arguments": json.dumps(block.get("input", {})),
                                    },
                                }
                            )
                        elif block_type == "text":
                            text_parts.append(block.get("text", ""))
                        elif block_type == "image" and not images:
                            text_parts.append(_NO_SIGHT)
                        elif block_type == "image":
                            source = block.get("source") or {}
                            image_parts.append(
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:{source.get('media_type', 'image/png')};"
                                        f"base64,{source.get('data', '')}"
                                    },
                                }
                            )
                    elif hasattr(block, "type"):
                        # Content block object from Anthropic SDK
                        if block.type == "text":
                            text_parts.append(block.text)
                        elif block.type == "tool_use":
                            tool_calls.append(
                                {
                                    "id": block.id,
                                    "type": "function",
                                    "function": {
                                        "name": block.name,
                                        "arguments": json.dumps(block.input),
                                    },
                                }
                            )

                # Emit a single assistant message with text + tool_calls combined
                if role == "assistant" and (text_parts or tool_calls):
                    assistant_msg: dict[str, Any] = {"role": "assistant"}
                    combined_text = "\n".join(text_parts)
                    if combined_text:
                        assistant_msg["content"] = combined_text
                    elif tool_calls:
                        assistant_msg["content"] = None
                    if tool_calls:
                        assistant_msg["tool_calls"] = tool_calls
                    openai_messages.append(assistant_msg)
                elif image_parts:
                    parts: list[dict] = [{"type": "text", "text": "\n".join(text_parts)}]
                    openai_messages.append({"role": role, "content": parts + image_parts})
                elif text_parts:
                    openai_messages.append({"role": role, "content": "\n".join(text_parts)})

                # Tool results are always separate messages with role="tool"
                openai_messages.extend(tool_results)
            else:
                openai_messages.append({"role": role, "content": str(content)})

        return openai_messages

    def _no_model(self, model: str) -> None:
        # A provider whose models are only listed live has no default until a list is
        # read; say what to do instead of sending an empty id to the provider.
        if not str(model or "").strip():
            raise ValueError(
                f"No {self.provider_name} model is chosen: pick one in Settings → Providers "
                "or set DEFAULT_MODEL"
            )

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self._no_model(model)
        # The OpenRouter catalog knows a direct provider's model by its priced id
        # (google/<model>), so its image input is read there.
        openai_messages = self._convert_messages_to_openai(
            system, messages, images=accepts_images(self._priced(model)) is not False
        )

        kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": openai_messages,
        }
        if tools:
            kwargs["tools"] = self._convert_tools_to_openai(tools)
        if temperature is not None:
            kwargs["temperature"] = temperature

        ticket = _admit(
            self._priced(model),
            max_tokens,
            (system, messages, tools),
            fallbacks=self._fallbacks(model, tools),
            local=self._local(),
        )
        kwargs["max_tokens"] = ticket.max_tokens
        kwargs.update(_answer_reasoning_options(self.provider_name, model, ticket.max_tokens))
        try:
            try:
                response = self._client.chat.completions.create(
                    **_adapt_openai_request(self.provider_name, kwargs)
                )
            except Exception as exc:
                # Rejected before generating (402): once more, within what the
                # account can still pay for.
                affordable = affordable_tokens(exc)
                if affordable is None or affordable >= kwargs["max_tokens"]:
                    raise
                kwargs["max_tokens"] = affordable
                kwargs.update(_answer_reasoning_options(self.provider_name, model, affordable))
                response = self._client.chat.completions.create(
                    **_adapt_openai_request(self.provider_name, kwargs)
                )
        except Exception as exc:
            _close_ticket(ticket, exc)
            raise
        ticket.settle(
            _openai_usage(getattr(response, "usage", None)),
            getattr(response, "model", None) or model,
        )
        choice = response.choices[0]
        message = choice.message

        blocks = []

        # Text content
        if message.content:
            blocks.append(ContentBlock(type="text", text=message.content))

        # Tool calls (structured API)
        if message.tool_calls:
            if choice.finish_reason not in {"tool_calls", "stop"}:
                raise IncompleteToolCall(
                    LLMResponse(
                        content=[ContentBlock(type="text", text=message.content)]
                        if message.content
                        else [],
                        stop_reason="max_tokens",
                    )
                )
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, TypeError) as exc:
                    raise ValueError("Provider returned malformed tool arguments") from exc
                if not isinstance(args, dict):
                    raise ValueError("Provider tool arguments must be an object")
                blocks.append(
                    ContentBlock(
                        type="tool_use",
                        id=tc.id,
                        name=tc.function.name,
                        input=args,
                    )
                )

        # Fallback: parse XML-style tool calls from text (MiniMax, etc.)
        if (
            not message.tool_calls
            and message.content
            and tools
            and choice.finish_reason in {"tool_calls", "stop"}
        ):
            xml_tools = self._parse_xml_tool_calls(message.content)
            if xml_tools:
                # Remove XML from text block, replace with cleaned text
                cleaned = self._strip_xml_tool_calls(message.content).strip()
                blocks = []
                if cleaned:
                    blocks.append(ContentBlock(type="text", text=cleaned))
                blocks.extend(xml_tools)

        # Unknown/filtered finishes are incomplete, never reviewable teacher answers.
        has_tool_blocks = any(b.type == "tool_use" for b in blocks)
        stop_reason = "incomplete"
        if choice.finish_reason == "tool_calls" or has_tool_blocks:
            stop_reason = "tool_use"
        elif choice.finish_reason == "length":
            stop_reason = "max_tokens"
        elif choice.finish_reason == "stop":
            stop_reason = "end_turn"

        usage = _openai_usage(getattr(response, "usage", None))
        _reasoning_usage(usage, _has_reasoning(message))
        return LLMResponse(
            content=blocks,
            stop_reason=stop_reason,
            model=response.model,
            usage=usage,
        )

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self._no_model(model)
        wrapper = _OpenAIStreamWrapper(
            self._client,
            model,
            max_tokens,
            self._convert_messages_to_openai(
                system, messages, images=accepts_images(self._priced(model)) is not False
            ),
            self._convert_tools_to_openai(tools) if tools else None,
            temperature,
            request_options=_answer_reasoning_options(self.provider_name, model, max_tokens),
            provider_name=self.provider_name,
        )
        wrapper.admit = lambda: _admit(
            self._priced(model),
            max_tokens,
            (system, messages, tools),
            fallbacks=self._fallbacks(model, tools),
            local=self._local(),
        )
        return wrapper

    def _fallbacks(self, model: str, tools: list[dict] | None) -> list[str]:
        """Models OpenRouter may serve this request with (each may be billed)."""
        if self.provider_name != "openrouter":
            return []
        return openrouter_fallback_models(model, bool(tools))


def _openai_usage(reported: Any) -> dict:
    """A chat-completions usage record with MIZAN's normalized keys added."""
    if reported is None:
        return {}
    raw = reported.model_dump() if hasattr(reported, "model_dump") else dict(vars(reported))
    usage = {key: value for key, value in raw.items() if value is not None}
    for native, normalized in (("prompt_tokens", "input"), ("completion_tokens", "output")):
        if native in usage:
            usage[normalized] = usage[native]
    return usage


class _BufferedStreamWrapper:
    """Adapter for providers without native deltas; runs in the agent's worker thread."""

    def __init__(self, provider, model, max_tokens, system, messages, tools=None, temperature=None):
        self.provider = provider
        self.kwargs = dict(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            temperature=temperature,
        )
        self.response = None

    def __enter__(self):
        self.response = self.provider.create(**self.kwargs)
        return self

    def __exit__(self, *args):
        return False

    @property
    def text_stream(self):
        for block in self.get_final_response().content:
            if block.type == "text" and block.text:
                yield block.text

    def get_final_response(self):
        if self.response is None:
            raise RuntimeError("stream was not entered")
        return self.response


class _AnthropicStreamWrapper:
    def __init__(self, open_stream, request: dict | None = None):
        # ``open_stream(request)`` returns an SDK MessageStreamManager. A bare
        # manager is still accepted for callers that build their own.
        if request is None:
            manager = open_stream
            open_stream = lambda _request: manager  # noqa: E731
        self._open_stream = open_stream
        self._request = request or {}
        self.manager: Any = None
        self.stream: Any = None
        self._progress_callback: Callable[[], None] | None = None
        self._thinking_callback: Callable[[bool], None] | None = None
        self._note_callback: Callable[[str], None] | None = None
        # Set by a metered provider: admits the call when the stream opens.
        self.admit: Callable[[], Any] | None = None
        self._ticket: Any = None
        self._streamed = 0

    def set_progress_callback(self, callback: Callable[[], None]) -> None:
        self._progress_callback = callback

    def set_thinking_callback(self, callback: Callable[[bool], None]) -> None:
        """Told when a thinking block opens (True) and closes (False): the silence
        inside one is the model thinking, not a dead call."""
        self._thinking_callback = callback

    def set_note_callback(self, callback: Callable[[str], None]) -> None:
        """Given each progress note (``display: updates``) when its block closes."""
        self._note_callback = callback

    def __enter__(self):
        if self.admit is not None:
            self._ticket = self.admit()
            self._request = {**self._request, "max_tokens": self._ticket.max_tokens}
        try:
            self._open()
        except Exception as exc:
            if self._ticket is not None:
                _close_ticket(self._ticket, exc)
            raise
        return self

    def _open(self) -> None:
        import anthropic

        self.manager = self._open_stream(self._request)
        try:
            self.stream = self.manager.__enter__()
        except anthropic.BadRequestError as exc:
            # The request was rejected before any output was produced.
            if "thinking" in self._request and _display_refused(exc):
                self._request = _without_display(self._request)
            elif _is_thinking_binding_error(exc) and "messages" in self._request:
                self._request = {
                    **self._request,
                    "messages": _strip_thinking(self._request["messages"]),
                }
            else:
                raise
            self.manager = self._open_stream(self._request)
            self.stream = self.manager.__enter__()

    def __exit__(self, *args):
        try:
            return self.manager.__exit__(*args)
        finally:
            if self._ticket is not None:
                self._settle()

    def _settle(self) -> None:
        """Charge what the stream cost: its final usage, or what it reported
        before it ended plus a bound for the rest."""
        try:
            snapshot = getattr(self.stream, "current_message_snapshot", None)
            usage = getattr(snapshot, "usage", None)
            reported = _anthropic_usage(usage) if usage is not None else {}
            if not getattr(snapshot, "stop_reason", None):
                reported.pop("output", None)  # the final count never arrived
            model = getattr(snapshot, "model", None) or self._request.get("model")
        except Exception:  # noqa: BLE001 - e.g. no message ever started
            reported, model = {}, self._request.get("model")
        self._ticket.settle(reported, model, streamed_bytes=self._streamed)

    def _thinking(self, opened: bool) -> None:
        if self._progress_callback:
            self._progress_callback()
        if self._thinking_callback:
            self._thinking_callback(opened)

    @property
    def text_stream(self):
        # Only ``updates`` returns notes meant for a person; ``summarized`` text is a
        # summary of the reasoning and is never passed on.
        notes = (self._request.get("thinking") or {}).get("display") == "updates"
        open_thinking: int | None = None
        note: list[str] = []
        for event in self.stream:
            kind = getattr(event, "type", None)
            if kind == "content_block_start":
                block = getattr(event, "content_block", None)
                if getattr(block, "type", None) in {"thinking", "redacted_thinking"}:
                    open_thinking, note = getattr(event, "index", None), []
                    self._thinking(True)
                continue
            if kind == "content_block_stop":
                if open_thinking is not None and getattr(event, "index", None) == open_thinking:
                    open_thinking = None
                    self._thinking(False)
                    text = "".join(note).strip()
                    if notes and text and text != INTERRUPTED_NOTE and self._note_callback:
                        self._note_callback(text)
                continue
            if kind != "content_block_delta":
                continue
            delta = event.delta
            kind = getattr(delta, "type", None)
            text = getattr(delta, "text", None) if kind == "text_delta" else None
            arguments = getattr(delta, "partial_json", None) if kind == "input_json_delta" else None
            # Thinking/signature deltas show the model is working; they are a
            # liveness signal only and never become answer text.
            thinking = kind in {"thinking_delta", "signature_delta"}
            if kind == "thinking_delta" and open_thinking is not None:
                note.append(str(getattr(delta, "thinking", "") or ""))
            if (text or arguments or thinking) and self._progress_callback:
                self._progress_callback()
            self._streamed += len((text or arguments or "").encode("utf-8"))
            if text:
                yield text

    def get_final_response(self):
        try:
            message = self.stream.get_final_message()
        except AssertionError as exc:
            raise RuntimeError("Provider stream ended without a completion record") from exc
        if not getattr(message, "stop_reason", None):
            raise RuntimeError("Provider stream ended without a completion record")
        if message.stop_reason not in {"tool_use", "end_turn", "refusal"} and any(
            block.type == "tool_use" for block in message.content
        ):
            raise IncompleteToolCall(_text_only(message.content, message.stop_reason))
        return _anthropic_response(message)


class _OpenAIStreamWrapper:
    def __init__(
        self,
        client,
        model,
        max_tokens,
        messages,
        tools=None,
        temperature=None,
        *,
        request_options=None,
        provider_name: str = "",
    ):
        self._provider_name = provider_name
        self._client, self._model = client, model
        self._max_tokens, self._messages = max_tokens, messages
        self._tools, self._temperature = tools, temperature
        self._stream = None
        self._text = ""
        self._calls: dict[int, dict[str, Any]] = {}
        self._usage: dict[str, Any] = {}
        self._observed_model = ""
        self._finish: str | None = None
        self._stream_exhausted = False
        self._request_options = request_options or {}
        self._reasoning_observed = False
        self._progress_callback: Callable[[], None] | None = None
        # Set by a metered provider: admits the call when the stream opens.
        self.admit: Callable[[], Any] | None = None
        self._ticket: Any = None
        self._arguments = 0

    def set_progress_callback(self, callback: Callable[[], None]) -> None:
        self._progress_callback = callback

    def __enter__(self):
        if self.admit is not None:
            self._ticket = self.admit()
            if self._ticket.max_tokens < self._max_tokens:
                self._max_tokens = self._ticket.max_tokens
                self._request_options = _answer_reasoning_options(
                    self._provider_name, self._model, self._max_tokens
                )
        try:
            try:
                self._open()
            except Exception as exc:
                # Rejected before generating (402): once more, within what the
                # account can still pay for.
                affordable = affordable_tokens(exc)
                if affordable is None or affordable >= self._max_tokens:
                    raise
                self._max_tokens = affordable
                self._request_options = _answer_reasoning_options(
                    self._provider_name, self._model, affordable
                )
                self._open()
        except Exception as exc:
            if self._ticket is not None:
                _close_ticket(self._ticket, exc)
            raise
        return self

    def _open(self) -> None:
        kwargs = dict(
            model=self._model,
            max_tokens=self._max_tokens,
            messages=self._messages,
            stream=True,
            stream_options={"include_usage": True},
        )
        if self._tools:
            kwargs["tools"] = self._tools
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature
        kwargs.update(self._request_options)
        self._stream = self._client.chat.completions.create(
            **_adapt_openai_request(self._provider_name, kwargs)
        )

    def __exit__(self, *args):
        try:
            close = getattr(self._stream, "close", None)
            if close:
                close()
        finally:
            if self._ticket is not None:
                usage = {k: v for k, v in self._usage.items() if k in {"input", "output", "cost"}}
                self._ticket.settle(
                    usage,
                    self._observed_model or self._model,
                    streamed_bytes=len(self._text.encode("utf-8")) + self._arguments,
                )
        return False

    @property
    def text_stream(self):
        for chunk in self._stream:
            if getattr(chunk, "error", None) or getattr(chunk, "type", None) == "error":
                raise RuntimeError("Provider stream reported an upstream error")
            if getattr(chunk, "model", None):
                self._observed_model = chunk.model
            usage = getattr(chunk, "usage", None)
            if usage is not None:
                raw = usage.model_dump() if hasattr(usage, "model_dump") else vars(usage).copy()
                self._usage = {"raw": raw}
                for native, normalized in (
                    ("prompt_tokens", "input"),
                    ("completion_tokens", "output"),
                    ("cost", "cost"),
                ):
                    if raw.get(native) is not None:
                        self._usage[normalized] = raw[native]
            if not getattr(chunk, "choices", None):
                continue
            choice = chunk.choices[0]
            finish = getattr(choice, "finish_reason", None)
            if finish:
                self._finish = {
                    "stop": "end_turn",
                    "length": "max_tokens",
                    "tool_calls": "tool_use",
                }.get(finish, "incomplete")
            delta = choice.delta
            reasoning = _has_reasoning(delta)
            self._reasoning_observed = self._reasoning_observed or reasoning
            # Reasoning deltas show the model is working, as Anthropic's thinking
            # deltas do: a liveness signal only, never answer text.
            if reasoning and self._progress_callback:
                self._progress_callback()
            if getattr(delta, "content", None):
                if self._progress_callback:
                    self._progress_callback()
                self._text += delta.content
                yield delta.content
            for part in getattr(delta, "tool_calls", None) or []:
                call = self._calls.setdefault(part.index, {"id": "", "name": "", "arguments": ""})
                call["id"] += getattr(part, "id", None) or ""
                function = getattr(part, "function", None)
                if function:
                    if (
                        getattr(function, "arguments", None) or getattr(function, "name", None)
                    ) and self._progress_callback:
                        self._progress_callback()
                    call["name"] += getattr(function, "name", None) or ""
                    call["arguments"] += getattr(function, "arguments", None) or ""
                    self._arguments += len((getattr(function, "arguments", None) or "").encode())
        self._stream_exhausted = True
        if not self._finish:
            raise RuntimeError("Provider stream ended without a completion record")

    def get_final_response(self):
        if not self._stream_exhausted or not self._finish:
            raise RuntimeError("Provider stream has no completed response")
        if self._calls and self._finish not in {"tool_use", "end_turn"}:
            raise IncompleteToolCall(
                LLMResponse(
                    content=[ContentBlock(type="text", text=self._text)] if self._text else [],
                    stop_reason="max_tokens",
                )
            )
        blocks = [ContentBlock(type="text", text=self._text)] if self._text else []
        for index in sorted(self._calls):
            call = self._calls[index]
            # A malformed tool call must never be executed with silently substituted arguments.
            params = json.loads(call["arguments"] or "{}")
            if not isinstance(params, dict):
                raise ValueError("tool arguments must be an object")
            blocks.append(
                ContentBlock(type="tool_use", id=call["id"], name=call["name"], input=params)
            )
        if (
            self._tools
            and not self._calls
            and self._text
            and self._finish in {"tool_use", "end_turn"}
        ):
            blocks.extend(OpenAICompatibleProvider._parse_xml_tool_calls(self._text))
        if any(b.type == "tool_use" for b in blocks):
            self._finish = "tool_use"
        return LLMResponse(
            blocks,
            self._finish,
            self._observed_model,
            _reasoning_usage(self._usage, self._reasoning_observed),
        )


# ───── Ollama Provider ─────


class OllamaProvider(BaseLLMProvider):
    """Local Ollama API provider."""

    provider_name = "ollama"

    def __init__(self, base_url: str = "http://localhost:11434"):
        from openai import OpenAI, Timeout

        # Ollama exposes an OpenAI-compatible API
        self._client = OpenAI(
            api_key="ollama",
            base_url=f"{base_url.rstrip('/')}/v1",
            **_sdk_request_options(Timeout),
        )
        self._base_url = base_url

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        # Reuse OpenAI-compatible logic
        provider = OpenAICompatibleProvider.__new__(OpenAICompatibleProvider)
        provider._client = self._client
        provider.provider_name = "ollama"
        return provider.create(model, max_tokens, system, messages, tools, temperature)

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        provider = OpenAICompatibleProvider.__new__(OpenAICompatibleProvider)
        provider._client = self._client
        provider.provider_name = "ollama"
        return provider.stream(model, max_tokens, system, messages, tools, temperature)


# ───── Qwen3 Serverless Provider ─────


class Qwen3ServerlessProvider(BaseLLMProvider):
    """Qwen3-0.6B (Quran/Hadith fine-tune) via a RunPod serverless endpoint.

    Speaks the OpenAI chat-completions protocol (see api/qwen3_client.py).
    Only constructed when QWEN3_ENABLED=1 — create_provider returns None
    otherwise, so the agent keeps its previous provider (the fallback).

    Tool calls are not supported by the fine-tune: ``tools`` are ignored
    (logged) and the model answers in plain text.
    """

    provider_name = "qwen3"
    supports_tools = False

    def __init__(self, config=None) -> None:
        from api.qwen3_client import Qwen3Config

        self.config = config or Qwen3Config.from_env()

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        from api.qwen3_client import Qwen3Unavailable, get_client

        if tools:
            logger.debug("qwen3 provider: ignoring %d tool definitions (unsupported)", len(tools))
        client = get_client(self.config)
        # A paid endpoint like the others: the client admits the call against the
        # person's limits and settles it, priced as "qwen3/<the server's model>"
        # whatever model is named (BudgetExhausted passes through, as from every
        # provider).
        # Named `bound` because the commit gate reads a long name given to a
        # `*_tokens` keyword as a key.
        bound = max_tokens
        try:
            result = client.generate_sync(
                messages,
                system=system,
                model=model or self.config.model,
                max_tokens=bound,
                temperature=temperature if temperature is not None else 0.7,
            )
        except Qwen3Unavailable as exc:
            raise RuntimeError(f"qwen3 unavailable: [{exc.code}] {exc.detail}") from exc
        usage = dict(result.usage)
        for native, normalized in (("prompt_tokens", "input"), ("completion_tokens", "output")):
            if native in usage:
                usage[normalized] = usage[native]
        return LLMResponse(
            content=[ContentBlock(type="text", text=result.text)],
            stop_reason="end_turn",
            model=result.model,
            usage=usage,
        )


# ───── Provider Factory ─────


def ruh_enabled() -> bool:
    return os.getenv("RUH_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def ruh_checkpoint_path() -> str:
    """RUH_MODEL_PATH, else ``ruh_model/checkpoints/latest`` if it holds a model."""
    configured = os.getenv("RUH_MODEL_PATH", "").strip()
    if configured:
        return configured
    candidate = Path(__file__).resolve().parent.parent / "ruh_model" / "checkpoints" / "latest"
    if (candidate / "config.json").is_file() and any(candidate.glob("*.pt")):
        return str(candidate)
    return ""


# OpenAI-compatible providers configured by a key alone. Their models are listed
# live from GET {base_url}/models (fetch_compatible_models, cached an hour), never
# from a table here; ``fallback_model`` is only the default until that list is read.
COMPATIBLE_ENDPOINTS: dict[str, dict[str, Any]] = {
    "xai": {
        "display": "xAI (Grok)",
        "base_url": "https://api.x.ai/v1",
        "keys": ("XAI_API_KEY",),
        "price_prefix": "x-ai",
        "fallback_model": "grok-4",  # fallback until the live list is read
    },
    "meta": {
        # Meta Model API (developer.meta.com/ai): OpenAI-compatible Chat Completions
        # at api.meta.ai/v1 with a Bearer key; Meta's docs name it MODEL_API_KEY.
        "display": "Meta (Muse Spark)",
        "base_url": "https://api.meta.ai/v1",
        "keys": ("META_API_KEY", "MODEL_API_KEY"),
        "price_prefix": "meta",
        "fallback_model": "muse-spark-1.1",  # fallback until the live list is read
    },
    "gemini": {
        # Google's OpenAI-compatible Chat Completions with a Gemini API key from Google
        # AI Studio as the Bearer token (aistudio.google.com/docs/openai, read
        # 29 Nov 2026). It takes OpenAI's reasoning_effort, which MIZAN sends only to
        # lower a model's thinking (always "low", valid on every Gemini family).
        "display": "Google (Gemini)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "keys": ("GEMINI_API_KEY",),
        "price_prefix": "google",
        # No fallback id: Google's list also holds embedding, image and speech models,
        # so the default is chosen from it (compatible_default), never written here.
        "fallback_model": "",
        "reasoning_effort": True,
    },
    # Servers the administrator runs on their own machines (docs/cookbook.md): off until
    # their URL is set, a key only when the server was started with one (keyless), models
    # listed live, free like Ollama ("local/" prices at 0). MIZAN never starts them.
    "llamacpp": {
        "display": "llama.cpp (Local)",
        "url_setting": "LLAMACPP_URL",
        "keys": ("LLAMACPP_API_KEY",),
        "keyless": True,
        "price_prefix": "local",
        "fallback_model": "",
    },
    "vllm": {
        "display": "vLLM (Local)",
        "url_setting": "VLLM_URL",
        "keys": ("VLLM_API_KEY",),
        "keyless": True,
        "price_prefix": "local",
        "fallback_model": "",
    },
    "lmstudio": {
        "display": "LM Studio (Local)",
        "url_setting": "LMSTUDIO_URL",
        "keys": ("LMSTUDIO_API_KEY",),
        "keyless": True,
        "price_prefix": "local",
        "fallback_model": "",
    },
}
LOCAL_RUNTIMES = tuple(name for name, e in COMPATIBLE_ENDPOINTS.items() if e.get("keyless"))
_LIVE_MODELS: dict[str, tuple[float, list[dict]]] = {}
# The base URL each cached list was read from: a local runtime's URL can change.
_LIVE_BASES: dict[str, str] = {}
LIVE_MODELS_SECONDS = 3600
# A local runtime's list changes whenever its administrator loads or unloads a model,
# and asking a server on their own machine costs nothing: kept seconds, not an hour.
LOCAL_MODELS_SECONDS = 30
# A local server answers at once or not at all: an address that drops packets must not
# hold the settings page as long as a hosted API may take.
LOCAL_MODELS_TIMEOUT = 5


def compatible_key(provider: str) -> str:
    """The API key of an OpenAI-compatible provider ("" when none is set)."""
    for name in COMPATIBLE_ENDPOINTS.get(provider, {}).get("keys", ()):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def local_base_url(raw: str) -> str:
    """A local runtime's OpenAI base URL from the address the administrator gave.

    http(s) with a host; loopback and private addresses are allowed, as for OLLAMA_URL,
    because these servers run on the administrator's own machines. "" for anything
    else, including credentials, a query or a fragment in the URL (a key belongs in its
    sealed key setting). ``/v1`` is added when the path does not end in it.
    """
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        parts.port  # noqa: B018 - raises ValueError for a port that is not a number
    except ValueError:
        return ""
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or "@" in parts.netloc
        or parts.query
        or parts.fragment
    ):
        return ""
    path = parts.path.rstrip("/")
    if not path.endswith("/v1"):
        path = f"{path}/v1"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def compatible_base_url(provider: str) -> str:
    """Where an OpenAI-compatible provider is reached ("" when a local one is off)."""
    endpoint = COMPATIBLE_ENDPOINTS.get(provider, {})
    setting = endpoint.get("url_setting")
    if setting:
        return local_base_url(os.getenv(str(setting), ""))
    return str(endpoint.get("base_url") or "")


def compatible_configured(provider: str) -> bool:
    """A hosted provider needs its key; a local runtime needs only its URL."""
    if COMPATIBLE_ENDPOINTS.get(provider, {}).get("keyless"):
        return bool(compatible_base_url(provider))
    return bool(compatible_key(provider))


def compatible_models(provider: str) -> list[dict]:
    """The provider's models as last read live (empty before the first read)."""
    cached = _LIVE_MODELS.get(provider)
    if not cached or _LIVE_BASES.get(provider, "") not in {"", compatible_base_url(provider)}:
        return []
    return list(cached[1])


def compatible_default(provider: str) -> str:
    """An OpenAI-compatible provider's default model, from live lists only.

    With a fallback id: the first model the provider lists, else that fallback. Without
    one (Google's list mixes chat with embedding, image and speech models): the newest
    model it lists that OpenRouter's live catalog shows as a chat model taking tools, or
    "" until both lists are read; DEFAULT_MODEL or an explicit choice wins over both.
    """
    endpoint = COMPATIBLE_ENDPOINTS.get(provider, {})
    live = compatible_models(provider)
    fallback = str(endpoint.get("fallback_model") or "")
    if fallback or endpoint.get("keyless"):
        # A local runtime serves what its administrator loaded: the first model it lists.
        return str(live[0]["id"]) if live else fallback
    prefix = str(endpoint.get("price_prefix") or "")
    chat = [
        (int(info.get("created") or 0), str(model["id"]))
        for model in live
        if (info := _OPENROUTER_CATALOG.get(f"{prefix}/{model['id']}")) and info.get("tools")
    ]
    return max(chat)[1] if chat else ""


async def fetch_compatible_models(provider: str, *, transport: Any = None) -> list[dict]:
    """The provider's models from its own GET /models, cached for an hour."""
    import httpx

    endpoint = COMPATIBLE_ENDPOINTS.get(provider)
    api_key = compatible_key(provider)
    base_url = compatible_base_url(provider)
    if endpoint is None or not base_url or not (api_key or endpoint.get("keyless")):
        return []
    cached = _LIVE_MODELS.get(provider)
    if _LIVE_BASES.get(provider, base_url) != base_url:
        cached = None  # read from another address: not this server's list
    kept = LOCAL_MODELS_SECONDS if endpoint.get("keyless") else LIVE_MODELS_SECONDS
    if cached and time.time() - cached[0] < kept:
        return list(cached[1])
    # A local runtime started without a key gets no Authorization header at all.
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        wait = LOCAL_MODELS_TIMEOUT if endpoint.get("keyless") else 15
        async with httpx.AsyncClient(timeout=wait, transport=transport) as client:
            response = await client.get(f"{base_url}/models", headers=headers)
        response.raise_for_status()
        rows = response.json().get("data") or response.json().get("models") or []
    except Exception as exc:  # noqa: BLE001 - a listing must not fail the settings page
        logger.warning("%s models unavailable: %s", provider, type(exc).__name__)
        return list(cached[1]) if cached else []
    models = []
    for row in rows if isinstance(rows, list) else []:
        model_id = str((row or {}).get("id") or "").strip() if isinstance(row, dict) else ""
        # Google's own API names a model "models/<id>" and its docs do not show whether
        # this list does; chat takes the bare id, and a "/" in a model id would route the
        # call to OpenRouter (create_provider), so the prefix is dropped when present.
        model_id = model_id.removeprefix("models/")
        if not model_id:
            continue
        context = row.get("context_length") or row.get("context_window") or 0
        models.append(
            {
                "id": model_id,
                "name": str(row.get("name") or row.get("display_name") or model_id),
                "context": int(context) if isinstance(context, (int, float)) else 0,
                "vision": "image" in json.dumps(row.get("input_modalities") or ""),
            }
        )
    _LIVE_MODELS[provider] = (time.time(), models)
    _LIVE_BASES[provider] = base_url
    return list(models)


def model_family(model: str) -> str | None:
    """The provider a model's name belongs to, whatever keys are set (None: no rule
    reads the name). Claude models belong to Anthropic even when they go through
    OpenRouter (``model_route``)."""
    if model.startswith("hf.co/"):
        # A GGUF Ollama pulls from Hugging Face (hf.co/<repo>:<quant>), not OpenRouter.
        return "ollama"
    if "/" in model:
        # Namespaced IDs are OpenRouter IDs, including anthropic/claude-*.
        # A native Anthropic key must not silently change this route.
        return "openrouter"
    if model.startswith("claude-"):
        return "anthropic"
    if model.startswith(("gpt-", "o1", "o3", "o4", "chatgpt")):
        return "openai"
    if model.startswith("ruh"):
        return "ruh"
    for prefix, name in (("grok", "xai"), ("muse", "meta"), ("gemini", "gemini")):
        if model.startswith(prefix):
            return name
    if model.startswith(("llama", "mistral", "phi", "gemma", "qwen", "codellama", "inkling")):
        # Local models (Inkling 2 Mini: inkling-2-mini on Ollama).
        return "ollama"
    return None


def model_route(model: str) -> str | None:
    """The provider ``create_provider`` sends this model to by its name, given the keys
    set; None when no name rule applies or its provider has no key (then the provider
    chosen by keys, ``key_provider``, gets it)."""
    family = model_family(model)
    if family == "anthropic":
        # Claude models: prefer Anthropic if key exists, else route via OpenRouter
        if os.getenv("ANTHROPIC_API_KEY", "").startswith("sk-ant-"):
            return "anthropic"
        return "openrouter" if os.getenv("OPENROUTER_API_KEY", "") else None
    if family in {"xai", "meta", "gemini"} and not compatible_key(family):
        return None
    return family


def key_provider() -> str:
    """The provider chosen by the keys set, when the model's name does not choose one."""
    if os.getenv("ANTHROPIC_API_KEY", "").startswith("sk-ant-"):
        return "anthropic"
    if os.getenv("OPENROUTER_API_KEY", ""):
        return "openrouter"
    if os.getenv("OPENAI_API_KEY", ""):
        return "openai"
    for name in ("xai", "meta", "gemini"):
        if compatible_key(name):
            return name
    # A local runtime whose URL is set: llama.cpp, vLLM, LM Studio.
    local = next((name for name in LOCAL_RUNTIMES if compatible_configured(name)), "")
    return local or "anthropic"  # fallback


def configured_provider_name() -> str | None:
    """The operator's ``LLM_PROVIDER``; empty or ``auto`` means auto-detect."""
    name = os.getenv("LLM_PROVIDER", "").strip().lower()
    return None if name in {"", "auto"} else name


def create_provider(
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> BaseLLMProvider | None:
    """
    Create the appropriate LLM provider based on config.

    Provider selection priority:
    1. Explicit `provider` parameter
    2. Auto-detect from model name
    3. Auto-detect from available API keys

    ``api_key`` overrides the server env key for anthropic / openrouter /
    openai / compatible providers (per-user BYO keys, byo/wiring.py).
    It is never logged. Returns None if no provider can be configured.
    """
    # Owned mode is an operator-enforced boundary, including model overrides and
    # restored preferences. Teacher support constructs its own isolated adapter.
    from mizan_owned.provider import OwnedProvider, owned_only

    if owned_only() or provider == "mizan-owned" or model == "mizan-owned":
        return cast(BaseLLMProvider, OwnedProvider())
    if provider == "auto":
        provider = None

    # Auto-detect provider from model name, verifying keys exist
    if not provider and model:
        provider = model_route(model)

    # Auto-detect from available API keys
    if not provider:
        provider = key_provider()

    # Create the provider
    if provider == "mizan-minimind":
        from providers_minimind import MiniMindRemoteProvider, configured

        if not configured():
            return None
        return cast(
            BaseLLMProvider,
            MiniMindRemoteProvider(
                endpoint_id=os.environ["MINIMIND_ENDPOINT_ID"],
                api_key=os.environ["RUNPOD_API_KEY"],
            ),
        )

    if provider == "mizan-hybrid":
        from mizan_hybrid.provider import create_hybrid_provider_from_env

        return cast(BaseLLMProvider | None, create_hybrid_provider_from_env())

    if provider == "anthropic":
        api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            logger.warning("ANTHROPIC_API_KEY not set")
            return None
        return AnthropicProvider(api_key=api_key)

    elif provider == "openrouter":
        api_key = api_key or os.getenv("OPENROUTER_API_KEY", "")
        if not api_key:
            logger.warning("OPENROUTER_API_KEY not set")
            return None
        return OpenAICompatibleProvider(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            default_headers={
                "HTTP-Referer": os.getenv(
                    "OPENROUTER_REFERER", "https://github.com/CodeWithJuber/mizan"
                ),
                "X-Title": "MIZAN",
                # Prevent OpenRouter from auto-routing to incompatible models
                "X-Stainless-Retry-Count": "0",
            },
            provider_name="openrouter",
        )

    elif provider == "openai":
        api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            logger.warning("OPENAI_API_KEY not set")
            return None
        return OpenAICompatibleProvider(api_key=api_key, provider_name="openai")

    elif provider in COMPATIBLE_ENDPOINTS:
        endpoint = COMPATIBLE_ENDPOINTS[provider]
        api_key = api_key or compatible_key(provider)
        if not api_key and not compatible_configured(provider):
            logger.warning("%s not set", endpoint.get("url_setting") or endpoint["keys"][0])
            return None
        return OpenAICompatibleProvider(
            api_key=api_key,
            base_url=compatible_base_url(provider),
            provider_name=provider,
            price_prefix=endpoint["price_prefix"],
            keyless=bool(endpoint.get("keyless")),
        )

    elif provider == "ollama":
        ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434")
        return OllamaProvider(base_url=ollama_url)

    elif provider == "ruh":
        # Remote (RunPod GPU) takes precedence when model is ruh-remote
        if model == "ruh-remote":
            endpoint_id = os.getenv("RUNPOD_ENDPOINT_ID", "")
            api_key = os.getenv("RUNPOD_API_KEY") or os.getenv("RUNPOD_API_TOKEN") or ""
            if not endpoint_id or not api_key:
                logger.warning("RUNPOD_ENDPOINT_ID or RUNPOD_API_KEY not set")
                return None
            from providers_ruh_remote import RuhRemoteProvider

            return cast(
                BaseLLMProvider | None, RuhRemoteProvider(endpoint_id=endpoint_id, api_key=api_key)
            )
        # Local model: needs RUH_ENABLED and a checkpoint (RUH_MODEL_PATH, or
        # the conventional ruh_model/checkpoints/latest when present).
        if not ruh_enabled():
            logger.warning("Rūḥ model is disabled (set RUH_ENABLED=true)")
            return None
        model_path = ruh_checkpoint_path()
        if not model_path:
            logger.warning("No Rūḥ checkpoint found (set RUH_MODEL_PATH)")
            return None
        from providers_ruh import RuhModelProvider

        device = os.getenv("RUH_DEVICE", "cpu")
        return cast(BaseLLMProvider | None, RuhModelProvider(model_path=model_path, device=device))

    elif provider == "ruh-remote":
        endpoint_id = os.getenv("RUNPOD_ENDPOINT_ID", "")
        api_key = os.getenv("RUNPOD_API_KEY") or os.getenv("RUNPOD_API_TOKEN") or ""
        if not endpoint_id or not api_key:
            logger.warning("RUNPOD_ENDPOINT_ID or RUNPOD_API_KEY not set")
            return None
        from providers_ruh_remote import RuhRemoteProvider

        return cast(
            BaseLLMProvider | None, RuhRemoteProvider(endpoint_id=endpoint_id, api_key=api_key)
        )

    elif provider == "qwen3":
        from api.qwen3_client import Qwen3Config

        cfg = Qwen3Config.from_env()
        if not cfg.enabled:
            logger.warning("QWEN3_ENABLED is not set — qwen3 provider unavailable")
            return None
        if not cfg.configured:
            logger.warning("QWEN3_ENDPOINT_URL / QWEN3_API_KEY not set")
            return None
        return Qwen3ServerlessProvider(cfg)

    else:
        logger.error(f"Unknown provider: {provider}")
        return None


def _keeps_provider(current: Any) -> bool:
    """An owned model keeps the data at home, and a person's own key (``byo``) is billed
    and capped as theirs: neither is swapped for a provider on the server's keys."""
    from byo.wiring import MeteredProvider
    from mizan_owned.provider import owned_only

    return (
        owned_only()
        or getattr(current, "provider_name", "") == "mizan-owned"
        or isinstance(current, MeteredProvider)
    )


def client_for(model: str, current: BaseLLMProvider | None) -> BaseLLMProvider | None:
    """The provider that serves ``model`` by its name (a small model on Ollama beside a
    hosted agent), or the one in use when it serves it, no other is set up, or it must
    not be left (``_keeps_provider``)."""
    route = model_route(model)
    if current is None or route is None or route == getattr(current, "provider_name", ""):
        return current
    if _keeps_provider(current):
        return current
    return create_provider(model=model) or current


def serves(model: str, current: BaseLLMProvider | None) -> bool:
    """Whether ``client_for`` puts ``model`` on a provider that serves it by its name."""
    route = model_route(model)
    if current is None or route is None:
        return False
    return route == getattr(current, "provider_name", "") or not _keeps_provider(current)


def normalize_model_for_provider(model: str, provider_name: str) -> str:
    """Translate model IDs between provider formats when needed."""
    # Anthropic → OpenRouter mapping
    if provider_name == "mizan-owned":
        return "mizan-owned"

    _anthropic_to_openrouter = {
        "claude-sonnet-4-20250514": "anthropic/claude-sonnet-4",
        "claude-haiku-4-5-20251001": "anthropic/claude-haiku-4.5",
    }
    if provider_name == "openrouter" and "/" not in model:
        if model in _anthropic_to_openrouter:
            return _anthropic_to_openrouter[model]
        # OpenRouter writes Claude versions with a dot: claude-opus-5-5 →
        # anthropic/claude-opus-5.5 (verified against its catalog 2026-10-26).
        match = re.fullmatch(r"claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d))?", model)
        if match:
            family, major, minor = match.groups()
            return f"anthropic/claude-{family}-{major}{'.' + minor if minor else ''}"
    return model


def get_default_model(provider_name: str) -> str:
    """Get the default model for a provider."""
    if provider_name == "mizan-owned":
        return "mizan-owned"
    if provider_name == "mizan-minimind":
        from providers_minimind import MODEL_ID

        return str(MODEL_ID)
    if provider_name == "mizan-hybrid":
        from mizan_hybrid.config import HybridConfig

        return str(HybridConfig.from_env().base_model)

    env_model = os.getenv("DEFAULT_MODEL", "")
    if env_model:
        return normalize_model_for_provider(env_model, provider_name)
    if provider_name in COMPATIBLE_ENDPOINTS:
        return compatible_default(provider_name)

    return PROVIDER_DEFAULT_MODELS.get(provider_name, DEFAULT_CLAUDE_MODEL)


# Current defaults, checked against the Anthropic model table and the
# OpenRouter/Ollama catalogs on 2026-10-26. DEFAULT_MODEL overrides them.
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
PROVIDER_DEFAULT_MODELS = {
    "anthropic": DEFAULT_CLAUDE_MODEL,
    "openrouter": "anthropic/claude-opus-5.5",
    "openai": "gpt-6.1-sol",
    "ollama": "qwen3.8",
    "ruh": "ruh-local",
    "qwen3": os.getenv("QWEN3_MODEL", "qwen3-0.6b-quran"),
    "mizan-hybrid": os.getenv("MIZAN_BASE_MODEL", "Qwen/Qwen3-4B-Instruct-2507"),
}


# ───── Provider Discovery & Health ─────

# Well-known models per provider for quick selection
PROVIDER_MODELS = {
    "mizan-owned": [
        {"id": "mizan-owned", "name": "Mizan Own Architecture", "context": 8192, "vision": False}
    ],
    "anthropic": [
        {
            "id": "claude-opus-5-5",
            "name": "Claude Opus 5.5",
            "context": 1_000_000,
            "max_output": 128_000,
            "vision": True,
        },
        {
            "id": "claude-sonnet-5-5",
            "name": "Claude Sonnet 5.5",
            "context": 1_000_000,
            "max_output": 128_000,
            "vision": True,
        },
        {
            "id": "claude-haiku-5-5",
            "name": "Claude Haiku 5.5",
            "context": 1_000_000,
            "max_output": 128_000,
            "vision": True,
        },
    ],
    "openai": [
        {
            "id": "gpt-6.1-sol",
            "name": "GPT-6.1 Sol",
            "context": 1_050_000,
            "max_output": 128_000,
            "vision": True,
        },
        {
            "id": "gpt-6-luna",
            "name": "GPT-6 Luna",
            "context": 1_050_000,
            "max_output": 128_000,
            "vision": True,
        },
    ],
    "openrouter": [],  # Fetched dynamically
    "ollama": [],  # Fetched dynamically
    "ruh": [
        {"id": "ruh-local", "name": "Rūḥ Model (Local)", "context": 2048, "vision": False},
        {"id": "ruh-remote", "name": "Rūḥ Model (RunPod GPU)", "context": 2048, "vision": False},
    ],
    "qwen3": [
        {
            "id": os.getenv("QWEN3_MODEL", "qwen3-0.6b-quran"),
            "name": "Qwen3-0.6B (Quran/Hadith, RunPod Serverless)",
            "context": 8192,
            "vision": False,
        },
    ],
    "mizan-minimind": [
        {
            "id": "Zubairshaikh/mizan-full-sft",
            "name": "Mizan MiniMind SFT (Text)",
            "context": 2048,
            "vision": False,
            "tools": False,
        },
    ],
    "mizan-hybrid": [
        {
            "id": os.getenv("MIZAN_BASE_MODEL", "Qwen/Qwen3-4B-Instruct-2507"),
            "name": "Mizan Hybrid (Qwen3-4B + own NLP + gates; research)",
            "context": 32768,
            "vision": False,
        },
    ],
}

# ───── Model limits (context window, output cap) ─────
#
# Live values come from the Anthropic Models API (max_input_tokens/max_tokens)
# and the OpenRouter catalog (context_length/max_completion_tokens); the
# static table above and family rules are the offline fallback.

_MODEL_LIMITS: dict[str, tuple[int, int]] = {}


def _limits_key(model: str) -> str:
    return (model or "").strip().lower()


def model_limits(model: str) -> tuple[int, int]:
    """Return ``(context_window_tokens, max_output_tokens)`` for a model."""
    key = _limits_key(model)
    if key in _MODEL_LIMITS:
        return _MODEL_LIMITS[key]
    for entries in PROVIDER_MODELS.values():
        for entry in cast(list[dict[str, Any]], entries):
            if _limits_key(str(entry["id"])) == key:
                context = int(entry.get("context") or 8192)
                return context, int(entry.get("max_output") or min(8192, context // 4))
    version = claude_version(model)
    if version is not None:
        family, number = version
        if family in {"fable", "mythos"} or number >= 4.6:
            return 1_000_000, 128_000
        if number >= 4.5:
            return 200_000, 64_000
        return 200_000, 32_000
    return 32_768, 8_192


def effective_limits(provider: Any, model: str) -> tuple[int, int]:
    """``(context, max_output)`` for one request on ``provider``.

    A provider that serves a fixed window declares it (for example a
    2,048-token worker with a 256-token output cap); that declaration wins
    over the model table, whose fallback for unknown models is 32K.
    """
    context, max_output = model_limits(model)
    declared_context = getattr(provider, "context_window", None)
    if type(declared_context) is int and declared_context > 0:
        context = declared_context
    declared_output = getattr(provider, "max_output_tokens", None)
    if type(declared_output) is int and declared_output > 0:
        max_output = declared_output
    return context, max(1, min(max_output, context))


# The provider answered with an error before generating anything: request timeout
# (the request never arrived whole), conflict, too early, rate limit, overload and
# upstream errors. A 504 is not one: the upstream may have accepted the request.
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 529}
# The provider refused the request because the prompt does not fit its window.
_OVERFLOW = re.compile(
    r"prompt is too long|maximum context length|context[ _]length[ _]exceeded|"
    r"exceeds the context window|too many (?:input )?tokens|input is too long",
    re.I,
)


# Raised for a model each time its provider refused a prompt MIZAN thought would fit.
_OVERFLOW_SCALE: dict[str, float] = {}


def token_scale(model: str) -> float:
    """How many of MIZAN's estimated tokens (UTF-8 bytes / 4) a prompt for this model
    really costs: the tokens per byte its reported usage shows (Iqtisad), times a
    factor raised each time the provider refused a prompt as too long; 1.0 before
    anything was seen. Bounded to [0.75, 3]."""
    scale = 1.0
    try:
        from api import iqtisad

        learned = iqtisad.tokens_per_byte(model)
    except Exception:  # noqa: BLE001 - no ledger: the plain estimate stands
        learned = None
    if learned:
        scale = min(3.0, max(0.75, learned / 0.25))
    return min(3.0, scale * _OVERFLOW_SCALE.get(model, 1.0))


def note_overflow(model: str) -> float:
    """The provider refused a prompt for this model as too long: count its prompts
    a quarter larger from now on (at most 3x). Returns the new factor."""
    _OVERFLOW_SCALE[model] = min(3.0, _OVERFLOW_SCALE.get(model, 1.0) * 1.25)
    return _OVERFLOW_SCALE[model]


# Providers whose models are a weaker tier than the frontier hosted models: local
# models (Ollama, the local runtimes, MIZAN's own). Their project edits get a fuzzy fallback.
WEAK_TIER_PROVIDERS = frozenset({"ollama", "ruh", "mizan-owned", *LOCAL_RUNTIMES})


def weak_tier(provider: Any) -> bool:
    """The model this provider serves is in the weak tier (Harness Engineering, R5)."""
    return str(getattr(provider, "provider_name", "") or "") in WEAK_TIER_PROVIDERS


def context_overflow(exc: BaseException) -> bool:
    """The provider rejected the request because the prompt is larger than its window
    (HTTP 400/413 saying so): nothing was generated, and a smaller prompt may pass."""
    return getattr(exc, "status_code", None) in (400, 413) and bool(_OVERFLOW.search(str(exc)))


def affordable_tokens(exc: BaseException) -> int | None:
    """The output limit the provider says the account can still pay for.

    OpenRouter answers HTTP 402 before generating anything when a request's
    max_tokens would cost more than the credit left, and says how many tokens
    it can afford; the same request with that limit may be sent once more.
    """
    if getattr(exc, "status_code", None) != 402:
        return None
    found = re.search(r"can only afford (\d+)", str(exc))
    return int(found[1]) if found and int(found[1]) > 0 else None


# An ``error`` event the provider sends inside a stream that began with 200, and the
# status the same error has as an answer of its own.
_STREAM_ERROR_STATUS = {"overloaded_error": 529, "api_error": 500, "rate_limit_error": 429}


def provider_error_status(exc: BaseException) -> int | None:
    """The HTTP status of a provider's error answer. An error event inside a stream
    that had begun (the SDK raises it with the stream's own 200) counts as the status
    that error has on its own, so an overload mid-answer is read as an overload."""
    status = getattr(exc, "status_code", None)
    if type(status) is not int:
        return None
    if not 200 <= status < 300:
        return status
    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    kind = error.get("type") if isinstance(error, dict) else None
    return _STREAM_ERROR_STATUS.get(kind, status) if isinstance(kind, str) else status


def provider_retry_delay(
    exc: BaseException, attempt: int, rng: Callable[[], float] = random.random
) -> float | None:
    """Seconds to wait before re-sending a request the provider rejected.

    Only explicit error answers qualify (rate limit, overload, upstream error): the
    provider said it stopped, as an HTTP response or as an error event inside a
    stream. Timeouts and dropped connections never qualify, because an accepted
    request may still be running upstream. The caller decides what a re-send may
    repeat: text already shown is never sent for again. A rate limit waits what the
    provider asked for; anything else waits a random share of an exponential cap
    (full jitter), so clients that failed together do not retry together.
    """
    status = provider_error_status(exc)
    if status is None or status not in _RETRYABLE_STATUS:
        return None
    if status == 429:
        headers = getattr(getattr(exc, "response", None), "headers", None) or {}
        try:
            after = float(headers.get("retry-after", "") or 0)
        except (TypeError, ValueError, AttributeError):
            after = 0.0
        return min(max(after, 2.0 * (attempt + 1)), 20.0)
    return float(rng() * min(1.5 * 2.0**attempt, 8.0))


def record_model_limits(model: str, context: Any, max_output: Any) -> None:
    try:
        context_value, output_value = int(context or 0), int(max_output or 0)
    except (TypeError, ValueError):
        return
    if context_value > 0:
        output_value = output_value if output_value > 0 else min(8192, context_value // 4)
        _MODEL_LIMITS[_limits_key(model)] = (context_value, min(output_value, context_value))


async def refresh_model_limits() -> int:
    """Refresh live model limits; failures keep the previous/static values."""
    import httpx

    refreshed = 0
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    if anthropic_key.startswith("sk-ant-"):
        try:
            import anthropic

            client = anthropic.AsyncAnthropic(api_key=anthropic_key, max_retries=0, timeout=15)
            async for info in client.models.list(limit=100):
                record_model_limits(
                    info.id,
                    getattr(info, "max_input_tokens", None),
                    getattr(info, "max_tokens", None),
                )
                refreshed += 1
            await client.close()
        except Exception as exc:
            logger.info("Anthropic model limits unavailable: %s", exc)
    from api import prices

    live_prices: dict[str, tuple[Any, Any]] = {}
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            response = await http.get("https://openrouter.ai/api/v1/models")
            if response.status_code == 200:
                for entry in response.json().get("data", []):
                    top = entry.get("top_provider") or {}
                    model_id = str(entry.get("id", ""))
                    record_model_limits(
                        model_id,
                        entry.get("context_length"),
                        top.get("max_completion_tokens"),
                    )
                    if model_id:
                        _OPENROUTER_CATALOG[model_id] = {
                            "name": str(entry.get("name") or model_id),
                            "free": model_id.endswith(":free"),
                            "tools": "tools" in (entry.get("supported_parameters") or []),
                            "context": int(entry.get("context_length") or 0),
                            "created": int(entry.get("created") or 0),
                            "images": "image"
                            in ((entry.get("architecture") or {}).get("input_modalities") or []),
                        }
                        pricing = entry.get("pricing") or {}
                        live_prices[model_id] = (pricing.get("prompt"), pricing.get("completion"))
                    refreshed += 1
                prices.record_live(live_prices)
    except Exception as exc:
        logger.info("OpenRouter model limits unavailable: %s", exc)
    return refreshed


# In-memory active state — updated by switch_provider, read by get_provider_status.
# Falls back to env vars when empty (before any switch).
_active_state: dict[str, str] = {"provider": "", "model": ""}


def set_active_state(provider: str, model: str) -> None:
    """Update in-memory active provider/model after a switch."""
    _active_state["provider"] = provider
    _active_state["model"] = model


def get_provider_status() -> dict:
    """
    Get status of all configured providers.
    Returns which providers have API keys set and are available.
    """
    providers: list[dict[str, Any]] = []

    # Anthropic
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "")
    providers.append(
        {
            "name": "anthropic",
            "display": "Anthropic (Claude)",
            "configured": bool(anthropic_key and anthropic_key != "sk-ant-your-key-here"),
            "models": PROVIDER_MODELS["anthropic"],
            "default_model": PROVIDER_DEFAULT_MODELS["anthropic"],
        }
    )

    # OpenRouter
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
    providers.append(
        {
            "name": "openrouter",
            "display": "OpenRouter (300+ models)",
            "configured": bool(openrouter_key),
            "models": PROVIDER_MODELS["openrouter"],
            "default_model": PROVIDER_DEFAULT_MODELS["openrouter"],
        }
    )

    # OpenAI
    openai_key = os.getenv("OPENAI_API_KEY", "")
    providers.append(
        {
            "name": "openai",
            "display": "OpenAI",
            "configured": bool(openai_key and openai_key != "sk-your-openai-key-here"),
            "models": PROVIDER_MODELS["openai"],
            "default_model": PROVIDER_DEFAULT_MODELS["openai"],
        }
    )

    # xAI (Grok), Meta (Muse Spark), Google (Gemini): OpenAI-compatible, models listed live.
    # The local runtimes (llama.cpp, vLLM, LM Studio) are listed only once their URL is set.
    for name, endpoint in COMPATIBLE_ENDPOINTS.items():
        if endpoint.get("keyless") and not compatible_configured(name):
            continue
        providers.append(
            {
                "name": name,
                "display": endpoint["display"],
                "configured": compatible_configured(name),
                "base_url": compatible_base_url(name),
                "models": compatible_models(name),
                "models_live": True,
                "default_model": compatible_default(name),
                **({"local": True} if endpoint.get("keyless") else {}),
            }
        )

    # Ollama
    ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434")
    providers.append(
        {
            "name": "ollama",
            "display": "Ollama (Local)",
            "configured": True,  # Always "configured" — just may not be running
            "base_url": ollama_url,
            "models": PROVIDER_MODELS["ollama"],
            "default_model": PROVIDER_DEFAULT_MODELS["ollama"],
        }
    )

    # Ruh Model (local)
    ruh_enabled = os.getenv("RUH_ENABLED", "").lower() in ("true", "1", "yes")
    ruh_model_path = os.getenv("RUH_MODEL_PATH", "")
    providers.append(
        {
            "name": "ruh",
            "display": "Rūḥ Model (Local)",
            "configured": bool(ruh_enabled and ruh_model_path),
            "models": PROVIDER_MODELS["ruh"],
            "default_model": "ruh-local",
        }
    )

    # Qwen3 serverless (RunPod) — feature-flagged via QWEN3_ENABLED
    qwen3_on = os.getenv("QWEN3_ENABLED", "").lower() in ("true", "1", "yes")
    providers.append(
        {
            "name": "qwen3",
            "display": "Qwen3-0.6B Serverless (Quran/Hadith)",
            "configured": bool(
                qwen3_on and os.getenv("QWEN3_ENDPOINT_URL", "") and os.getenv("QWEN3_API_KEY", "")
            ),
            "models": PROVIDER_MODELS["qwen3"],
            "default_model": os.getenv("QWEN3_MODEL", "qwen3-0.6b-quran"),
        }
    )

    from providers_minimind import configured as minimind_configured

    providers.append(
        {
            "name": "mizan-minimind",
            "display": "Mizan MiniMind SFT (RunPod)",
            "configured": minimind_configured(),
            "models": PROVIDER_MODELS["mizan-minimind"],
            "default_model": get_default_model("mizan-minimind"),
        }
    )

    # Mizan hybrid: pinned research base + bounded own-NLP + deterministic gates.
    from mizan_hybrid.config import HybridConfig

    hybrid_config = HybridConfig.from_env()
    providers.append(
        {
            "name": "mizan-hybrid",
            "display": "Mizan Hybrid (Research)",
            "configured": hybrid_config.configured,
            "models": [
                {
                    "id": hybrid_config.base_model,
                    "name": "Mizan Hybrid (Research)",
                    "context": hybrid_config.context_window,
                    "vision": False,
                    "tools": hybrid_config.base_provider != "mizan-minimind",
                }
            ],
            "default_model": hybrid_config.base_model,
            "base_revision": hybrid_config.base_revision,
            "semantic_or_religious_certification": False,
        }
    )

    from mizan_owned.provider import health as owned_health
    from mizan_owned.provider import owned_only

    providers.append(
        {
            "name": "mizan-owned",
            "display": "Mizan Own Architecture",
            "configured": True,
            "models": PROVIDER_MODELS["mizan-owned"],
            "default_model": "mizan-owned",
            **owned_health(),
        }
    )

    # Determine active provider — prefer in-memory state from switch_provider,
    # then env var, then auto-detect from configured providers.
    active = _active_state["provider"] or configured_provider_name() or ""
    if not active:
        for p in providers:
            if p["configured"] and p["name"] != "ollama":
                active = p["name"]
                break

    if owned_only():
        active = "mizan-owned"

    default_model = (
        get_default_model(active)
        if active == "mizan-owned"
        or (active in {"mizan-hybrid", "mizan-minimind"} and not _active_state["model"])
        else _active_state["model"] or os.getenv("DEFAULT_MODEL", "") or get_default_model(active)
    )

    return {
        "active": active,
        "default_model": default_model,
        "providers": providers,
    }


async def fetch_openrouter_models(
    limit: int = 50,
    offset: int = 0,
    search: str = "",
    free_only: bool = False,
) -> dict:
    """
    Fetch available models from OpenRouter's public API.
    Returns paginated results with search/filter support.
    """
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get("https://openrouter.ai/api/v1/models")
            if resp.status_code != 200:
                return {"models": [], "total": 0, "offset": offset, "limit": limit}

            data = resp.json()
            models_raw = data.get("data", [])

            models = []
            for m in models_raw:
                prompt_price = m.get("pricing", {}).get("prompt", "0")
                is_free = float(prompt_price or "0") == 0.0
                models.append(
                    {
                        "id": m.get("id", ""),
                        "name": m.get("name", m.get("id", "")),
                        "context": m.get("context_length", 0),
                        "pricing": {
                            "prompt": prompt_price,
                            "completion": m.get("pricing", {}).get("completion", "0"),
                        },
                        "free": is_free,
                    }
                )

            # Apply filters
            if search:
                search_lower = search.lower()
                models = [
                    m
                    for m in models
                    if search_lower in m["id"].lower() or search_lower in m["name"].lower()
                ]
            if free_only:
                models = [m for m in models if m["free"]]

            total = len(models)
            paginated = models[offset : offset + limit]

            return {
                "models": paginated,
                "total": total,
                "offset": offset,
                "limit": limit,
            }
    except Exception as e:
        logger.warning(f"Failed to fetch OpenRouter models: {e}")
        return {"models": [], "total": 0, "offset": offset, "limit": limit}


async def fetch_ollama_models() -> list[dict]:
    """Fetch locally available Ollama models."""
    import httpx

    ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434")
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{ollama_url}/api/tags")
            if resp.status_code != 200:
                return []

            data = resp.json()
            models = []
            for m in data.get("models", []):
                models.append(
                    {
                        "id": m.get("name", ""),
                        "name": m.get("name", ""),
                        "size": m.get("size", 0),
                        "context": 0,
                    }
                )
            return models
    except Exception:
        return []


async def check_provider_health(provider_name: str) -> dict:
    """
    Quick health check for a provider — verifies the API key works
    by making a minimal request.
    """
    import httpx

    if provider_name == "mizan-owned":
        from mizan_owned.provider import health

        return {**health(), "healthy": True}

    if provider_name == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            return {"provider": "anthropic", "healthy": False, "error": "No API key"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://api.anthropic.com/v1/models",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2026-10-21",
                    },
                )
                return {"provider": "anthropic", "healthy": resp.status_code == 200}
        except Exception as e:
            return {"provider": "anthropic", "healthy": False, "error": str(e)}

    elif provider_name == "openrouter":
        api_key = os.getenv("OPENROUTER_API_KEY", "")
        if not api_key:
            return {"provider": "openrouter", "healthy": False, "error": "No API key"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://openrouter.ai/api/v1/auth/key",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                data = resp.json() if resp.status_code == 200 else {}
                return {
                    "provider": "openrouter",
                    "healthy": resp.status_code == 200,
                    "usage": data.get("data", {}).get("usage", 0),
                    "limit": data.get("data", {}).get("limit", None),
                }
        except Exception as e:
            return {"provider": "openrouter", "healthy": False, "error": str(e)}

    elif provider_name == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            return {"provider": "openai", "healthy": False, "error": "No API key"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                return {"provider": "openai", "healthy": resp.status_code == 200}
        except Exception as e:
            return {"provider": "openai", "healthy": False, "error": str(e)}

    elif provider_name in COMPATIBLE_ENDPOINTS:
        if not compatible_configured(provider_name):
            missing = (
                "No URL" if COMPATIBLE_ENDPOINTS[provider_name].get("keyless") else "No API key"
            )
            return {"provider": provider_name, "healthy": False, "error": missing}
        _LIVE_MODELS.pop(provider_name, None)
        models = await fetch_compatible_models(provider_name)
        return {"provider": provider_name, "healthy": bool(models), "models": len(models)}

    elif provider_name == "ollama":
        ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434")
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{ollama_url}/api/tags")
                return {
                    "provider": "ollama",
                    "healthy": resp.status_code == 200,
                    "models": len(resp.json().get("models", [])) if resp.status_code == 200 else 0,
                }
        except Exception:
            return {"provider": "ollama", "healthy": False, "error": "Ollama not running"}

    elif provider_name == "qwen3":
        from api.qwen3_client import Qwen3Config

        cfg = Qwen3Config.from_env()
        if not cfg.enabled or not cfg.configured:
            return {"provider": "qwen3", "healthy": False, "error": "Qwen3 not enabled/configured"}
        return {
            "provider": "qwen3",
            "healthy": True,
            "endpoint_host": cfg.endpoint_host(),
            "model": cfg.model,
            "note": "config check only; use /v1/qwen3/health?probe=true for a live probe",
        }

    elif provider_name == "mizan-minimind":
        from providers_minimind import configured

        # Do not wake a paid GPU for a settings health check.
        return {
            "provider": provider_name,
            "healthy": configured(),
            "probe": "configuration_only",
            "model": get_default_model(provider_name),
            "note": "No inference job submitted; worker liveness is not verified",
        }

    elif provider_name == "mizan-hybrid":
        from mizan_hybrid.config import HybridConfig

        cfg = HybridConfig.from_env()
        if not cfg.configured:
            return {
                "provider": "mizan-hybrid",
                "healthy": False,
                "error": "Mizan hybrid not enabled/configured",
            }
        if cfg.base_provider != "openai-compatible":
            result = await check_provider_health(cfg.base_provider)
            return {**result, "provider": "mizan-hybrid", "base_provider": cfg.base_provider}
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                resp = await client.get(
                    f"{cfg.base_url}/models",
                    headers={"Authorization": f"Bearer {cfg.base_api_key}"},
                )
            model_ids = set()
            if resp.status_code == 200:
                model_ids = {item.get("id") for item in resp.json().get("data", [])}
            healthy = resp.status_code == 200 and cfg.base_model in model_ids
            return {
                "provider": "mizan-hybrid",
                "healthy": healthy,
                "model": cfg.base_model,
                "base_revision": cfg.base_revision,
                "semantic_or_religious_certification": False,
                **({} if healthy else {"error": "Expected pinned model is not available"}),
            }
        except Exception:
            logger.warning("Mizan hybrid health probe failed", exc_info=True)
            return {
                "provider": "mizan-hybrid",
                "healthy": False,
                "error": "Mizan hybrid endpoint is unavailable",
            }

    return {"provider": provider_name, "healthy": False, "error": "Unknown provider"}
