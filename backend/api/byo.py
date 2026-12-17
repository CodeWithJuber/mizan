"""BYO-key + cost-cap API (Loop 4 slice 1).

Routes (all auth-gated, owner-scoped; keys are write-only over HTTP —
responses carry masked last-4 metadata, never the key):
    GET    /api/byo/keys              masked key list
    PUT    /api/byo/keys/{provider}   store/replace own key (encrypted)
    DELETE /api/byo/keys/{provider}   delete own key
    GET    /api/byo/caps              caps + alert status
    PUT    /api/byo/caps              set daily/monthly caps (alert-only
                                      unless hard_cap explicitly true)
    GET    /api/byo/usage             own usage ledger (estimates labelled)
    POST   /api/byo/forecast          pre-run cost forecast (estimate)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.artifacts import require_auth as _delegate_require_auth
from byo.store import ByoStore, MasterKeyMissing, forecast_cost
from security.auth import TokenPayload

router = APIRouter(prefix="/api/byo", tags=["byo"])

_store: ByoStore | None = None


def get_store() -> ByoStore:
    global _store
    if _store is None:
        _store = ByoStore()
    return _store


async def require_byo_auth(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> TokenPayload:
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    return await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)


class KeyIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=512)


class CapsIn(BaseModel):
    daily_usd: float | None = Field(default=None, ge=0)
    monthly_usd: float | None = Field(default=None, ge=0)
    hard_cap: bool = False


class ForecastIn(BaseModel):
    model: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


@router.get("/keys")
async def list_keys(
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    return {"keys": store.list_keys(user.user_id)}


@router.put("/keys/{provider}")
async def put_key(
    provider: str,
    body: KeyIn,
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    try:
        return store.put_key(user.user_id, provider, body.api_key)
    except MasterKeyMissing as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/keys/{provider}")
async def delete_key(
    provider: str,
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    try:
        deleted = store.delete_key(user.user_id, provider)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not deleted:
        raise HTTPException(404, "key not found")
    return {"deleted": True, "provider": provider.lower()}


@router.get("/caps")
async def get_caps(
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    return {"caps": store.get_caps(user.user_id), "status": store.cap_status(user.user_id)}


@router.put("/caps")
async def put_caps(
    body: CapsIn,
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    caps = store.set_caps(
        user.user_id,
        daily_usd=body.daily_usd,
        monthly_usd=body.monthly_usd,
        hard_cap=body.hard_cap,
    )
    return {"caps": caps, "status": store.cap_status(user.user_id)}


@router.get("/usage")
async def list_usage(
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    return {"usage": store.list_usage(user.user_id)}


@router.post("/forecast")
async def forecast(
    body: ForecastIn,
    user: TokenPayload = Depends(require_byo_auth),
    store: ByoStore = Depends(get_store),
):
    fc = forecast_cost(body.model, body.input_tokens, body.output_tokens)
    return {**fc, "cap_check": store.check_before_run(user.user_id, fc["estimated_cost_usd"])}
