"""Provider wiring: BYO keys + cost caps + usage ledger on the chat path.

Loop 4 slice 2. Thin adapter over ``providers.create_provider`` (forge
impact: 488 impacted files — the factory gets one optional ``api_key``
parameter, nothing else moves).

Contract:
- Key resolution is ``resolve_provider_key``: user BYO > server env >
  honest :class:`NoProviderKey`. The key is passed to the factory and
  never logged, never put in metadata.
- Caps are checked before the call (alert-only by default). A user-set
  hard cap that is already exceeded raises :class:`CapBlocked` before
  the provider is even constructed; otherwise the alert state rides in
  ``last_metadata`` after the call.
- Every ``create()`` call records a usage-ledger entry from the
  response's reported usage (estimate-labelled cost, unknown model =
  None).
- Loop 5: ``stream()`` is metered too. Completion records reported
  usage; cancelled/error/timeout streams still record an entry with
  status and char-estimated tokens (labelled ``tokens_estimated``),
  because partial work may already have been billed upstream. Errors
  surface typed (:class:`ProviderStreamError` /
  :class:`ProviderTimeoutError`); the stream is bounded by
  ``MIZAN_CHAT_STREAM_TIMEOUT_SECONDS`` (default 300, clamped) checked
  between chunks — a provider blocked inside one chunk read is still
  bounded by agents/base provider deadlines, stated honestly.
"""

from __future__ import annotations

import logging
import math
import os
import time
from collections.abc import Callable
from typing import Any

from byo.store import PROVIDER_ENV_KEYS, ByoStore, resolve_provider_key

logger = logging.getLogger("mizan.byo.wiring")

STREAM_TIMEOUT_ENV = "MIZAN_CHAT_STREAM_TIMEOUT_SECONDS"
DEFAULT_STREAM_TIMEOUT_SECONDS = 300.0


class ProviderStreamError(RuntimeError):
    """Provider stream failed; original message preserved, type is ours."""


class ProviderTimeoutError(ProviderStreamError):
    """Stream exceeded its bounded timeout between chunks."""


def stream_timeout_seconds(override: float | None = None) -> float:
    raw = override
    if raw is None:
        try:
            raw = float(os.getenv(STREAM_TIMEOUT_ENV, "") or DEFAULT_STREAM_TIMEOUT_SECONDS)
        except ValueError:
            raw = DEFAULT_STREAM_TIMEOUT_SECONDS
    return min(3600.0, max(0.01, float(raw)))


def _estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4) if text else 0


def _messages_text(system: Any, messages: Any) -> str:
    parts = [str(system or "")]
    for message in messages or []:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(str(block.get("text", "")) for block in content if isinstance(block, dict))
    return "\n".join(parts)


class CapBlocked(RuntimeError):
    """User-set hard cap already exceeded; provider was not called."""

    def __init__(self, cap_check: dict):
        self.cap_check = cap_check
        super().__init__(cap_check.get("reason") or "hard cap reached")


def _usage_tokens(usage: dict | None) -> tuple[int, int]:
    usage = usage or {}
    raw_value = usage.get("raw")
    raw: dict = raw_value if isinstance(raw_value, dict) else usage

    def pick(*names: str) -> int:
        for source in (usage, raw):
            for name in names:
                value = source.get(name)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    return value
        return 0

    return (
        pick("input", "input_tokens", "prompt_tokens"),
        pick("output", "output_tokens", "completion_tokens"),
    )


class _MeteredStream:
    """Stream context wrapper: passthrough + exactly one ledger entry."""

    def __init__(self, owner: MeteredProvider, ctx: Any, model: str, prompt_text: str):
        self._owner = owner
        self._ctx = ctx
        self._model = model
        self._prompt_text = prompt_text
        self._streamed = ""
        self._recorded = False
        self._final: Any = None
        self._entered: Any = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._entered if self._entered is not None else self._ctx, name)

    def __enter__(self):
        try:
            self._entered = self._ctx.__enter__()
        except Exception as exc:
            self._record("error")
            raise ProviderStreamError(str(exc) or type(exc).__name__) from exc
        return self

    def __exit__(self, *exc_info):
        try:
            return self._ctx.__exit__(*exc_info)
        finally:
            if not self._recorded:
                self._record("cancelled")

    @property
    def text_stream(self):
        deadline = time.monotonic() + self._owner._stream_timeout
        try:
            for chunk in self._entered.text_stream:
                if time.monotonic() > deadline:
                    self._record("timeout")
                    raise ProviderTimeoutError(
                        f"provider stream exceeded {self._owner._stream_timeout:g}s bound"
                    )
                self._streamed += chunk or ""
                yield chunk
        except GeneratorExit:
            self._record("cancelled")
            raise
        except ProviderStreamError:
            raise
        except Exception as exc:
            self._record("error")
            raise ProviderStreamError(str(exc) or type(exc).__name__) from exc
        self._record("completed")

    def get_final_response(self):
        if self._final is not None:
            return self._final
        self._final = self._entered.get_final_response()
        return self._final

    def _record(self, status: str) -> None:
        if self._recorded:
            return
        self._recorded = True
        input_tokens = output_tokens = 0
        tokens_estimated = True
        model = self._model
        if status == "completed":
            try:
                final = self.get_final_response()
                input_tokens, output_tokens = _usage_tokens(getattr(final, "usage", None))
                model = getattr(final, "model", "") or model
                tokens_estimated = not (input_tokens or output_tokens)
            except Exception:  # noqa: BLE001 - estimate below, labelled
                input_tokens = output_tokens = 0
        if tokens_estimated:
            input_tokens = input_tokens or _estimate_tokens(self._prompt_text)
            output_tokens = output_tokens or _estimate_tokens(self._streamed)
        try:
            entry = self._owner._store.record_usage(
                self._owner._user_id,
                self._owner.provider_name,
                model,
                input_tokens,
                output_tokens,
                status=status,
                tokens_estimated=tokens_estimated,
            )
        except Exception:  # noqa: BLE001 - ledger failure must not eat the answer
            logger.exception("byo stream usage recording failed status=%s", status)
            return
        cap_check = self._owner._store.check_before_run(self._owner._user_id, None)
        self._owner.last_metadata = {
            "key_source": self._owner.key_source,
            "cap_alert": cap_check["alert"],
            "cap_allowed": cap_check["allowed"],
            "usage_entry_id": entry["id"],
            "input_tokens": entry["input_tokens"],
            "output_tokens": entry["output_tokens"],
            "estimated_cost_usd": entry["estimated_cost_usd"],
            "cost_estimated": True,
            "tokens_estimated": tokens_estimated,
            "price_source": entry["price_source"],
            "stream_status": status,
        }
        logger.info(
            "byo metered stream provider=%s key_source=%s status=%s cap_alert=%s",
            self._owner.provider_name,
            self._owner.key_source,
            status,
            cap_check["alert"],
        )


class MeteredProvider:
    """Wraps a provider: records usage + cap metadata after create()/stream()."""

    def __init__(
        self,
        inner: Any,
        *,
        store: ByoStore,
        user_id: str,
        provider_name: str,
        key_source: str,
        cap_check: dict,
        stream_timeout: float | None = None,
    ):
        self._inner = inner
        self._store = store
        self._user_id = user_id
        self.provider_name = provider_name
        self.key_source = key_source
        self._stream_timeout = stream_timeout_seconds(stream_timeout)
        self.last_metadata: dict = {
            "key_source": key_source,
            "cap_alert": cap_check["alert"],
            "cap_allowed": cap_check["allowed"],
        }

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        response = self._inner.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            tools=tools,
            temperature=temperature,
        )
        input_tokens, output_tokens = _usage_tokens(getattr(response, "usage", None))
        entry = self._store.record_usage(
            self._user_id,
            self.provider_name,
            getattr(response, "model", "") or model,
            input_tokens,
            output_tokens,
        )
        # Re-check after recording so metadata shows the post-call alert.
        cap_check = self._store.check_before_run(self._user_id, None)
        self.last_metadata = {
            "key_source": self.key_source,
            "cap_alert": cap_check["alert"],
            "cap_allowed": cap_check["allowed"],
            "usage_entry_id": entry["id"],
            "input_tokens": entry["input_tokens"],
            "output_tokens": entry["output_tokens"],
            "estimated_cost_usd": entry["estimated_cost_usd"],
            "cost_estimated": True,
            "price_source": entry["price_source"],
        }
        logger.info(
            "byo metered call provider=%s key_source=%s cap_alert=%s",
            self.provider_name,
            self.key_source,
            cap_check["alert"],
        )
        return response

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        try:
            ctx = self._inner.stream(
                model=model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                tools=tools,
                temperature=temperature,
            )
        except Exception as exc:
            raise ProviderStreamError(str(exc) or type(exc).__name__) from exc
        return _MeteredStream(self, ctx, model, _messages_text(system, messages))


def create_provider_for_user(
    store: ByoStore,
    user_id: str,
    provider: str,
    model: str | None = None,
    *,
    factory: Callable[..., Any] | None = None,
    forecast_usd: float | None = None,
    stream_timeout_seconds: float | None = None,
) -> MeteredProvider:
    """Resolve key (BYO > env > NoProviderKey), check caps, build metered.

    Hard-cap block raises CapBlocked before construction. Alert-only caps
    never block; their state is in ``last_metadata``.
    """
    resolved = resolve_provider_key(store, user_id, provider)
    cap_check = store.check_before_run(user_id, forecast_usd)
    if not cap_check["allowed"]:
        raise CapBlocked(cap_check)
    if factory is None:
        from providers import create_provider as _default_factory  # noqa: PLC0415

        factory = _default_factory

    inner = factory(provider=resolved.provider, model=model, api_key=resolved.key)
    if inner is None:
        raise RuntimeError(f"provider {resolved.provider} could not be constructed")
    return MeteredProvider(
        inner,
        store=store,
        user_id=user_id,
        provider_name=resolved.provider,
        key_source=resolved.source,
        cap_check=cap_check,
        stream_timeout=stream_timeout_seconds,
    )


def chat_metered_provider(
    agent: Any,
    user_id: str,
    *,
    store: ByoStore | None = None,
    factory: Callable[..., Any] | None = None,
    stream_timeout_seconds: float | None = None,
) -> MeteredProvider | None:
    """Metered provider for the main chat turn, or None to keep existing.

    Loop 5 slice 1: the chat agent's provider resolves user BYO > server
    env > honest NoProviderKey; a user-set hard cap raises CapBlocked
    before construction. Providers that need no key (ollama/ruh/...) are
    left alone (None). Caller swaps ``agent.ai_client`` for the turn and
    restores it after; admin/shared template agents must not be swapped.
    """
    provider_name = getattr(getattr(agent, "ai_client", None), "provider_name", None)
    if provider_name not in PROVIDER_ENV_KEYS:
        return None
    return create_provider_for_user(
        store if store is not None else ByoStore(),
        user_id,
        str(provider_name),
        getattr(agent, "ai_model", None) or None,
        factory=factory,
        stream_timeout_seconds=stream_timeout_seconds,
    )


_BILLING_FIELDS = (
    "key_source",
    "cap_alert",
    "cap_allowed",
    "usage_entry_id",
    "input_tokens",
    "output_tokens",
    "estimated_cost_usd",
    "cost_estimated",
    "tokens_estimated",
    "price_source",
    "stream_status",
)


def chat_billing_metadata(metered: MeteredProvider | None) -> dict:
    """Whitelisted billing dict for chat_complete / saved metadata.

    Loop 5 slice 2: the cap alert and usage that used to live only on
    ``last_metadata`` now reach the user. Scope is honest — after a call
    the usage is the LAST provider call of the turn (a turn may make
    several), never a turn total; before any call only the cap-check
    state rides along and no usage number is invented. No metered
    provider (admin/shared template, keyless) returns {} (the frame
    carries an empty billing object; the client drops it). Unknown
    metadata fields never leak.
    """
    if metered is None:
        return {}
    metadata = getattr(metered, "last_metadata", None) or {}
    billing = {field: metadata[field] for field in _BILLING_FIELDS if field in metadata}
    billing["provider"] = metered.provider_name
    if billing.get("usage_entry_id") is None:
        # No recorded call yet: cap state only, stale usage never rides.
        for field in _BILLING_FIELDS[3:]:
            billing.pop(field, None)
        billing["scope"] = "cap_check_only"
    else:
        billing["scope"] = "last_provider_call"
    return billing
