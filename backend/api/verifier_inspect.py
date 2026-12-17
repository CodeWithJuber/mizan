"""Verifier inspect API — read-only trail views (Loop 2 slice 2, spec §6).

Routes (all auth-gated, owner-scoped; other users' runs/claims are 404):
    GET /api/verifier/runs/{run_id}/checkpoints  trail in chain order
    GET /api/verifier/runs/{run_id}/verify       chain verification report
    GET /api/verifier/claims/{claim_id}          claim + its verdicts
    GET /api/verifier/runs/{run_id}/export       provenance bundle JSON

No write methods: the trail is append-only through the pipeline, never
through HTTP. Anonymous access is denied here (401) and again by the
app-wide ``enforce_api_access`` dependency in api/main.py.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse

from api.artifacts import require_auth as _delegate_require_auth
from security.auth import TokenPayload
from verifier.export import build_export_bundle
from verifier.store import ChainTamperError, VerifierStore

router = APIRouter(prefix="/api/verifier", tags=["verifier"])

_store: VerifierStore | None = None


def get_store() -> VerifierStore:
    """One store per process, created lazily so import never touches disk."""
    global _store
    if _store is None:
        _store = VerifierStore()
    return _store


async def require_inspect_auth(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> TokenPayload:
    # Anonymous is 401 here, not only via the app-wide gate, so the router
    # is safe even mounted on a bare app. Credential validation itself
    # delegates to api.main.require_auth (artifacts pattern).
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    return await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)


def _owned_run(store: VerifierStore, run_id: str, user: TokenPayload) -> None:
    owner = store.run_owner(run_id)
    if owner is None or (owner != user.user_id and not user.has_role("admin")):
        raise HTTPException(404, "run not found")


@router.get("/runs/{run_id}/checkpoints")
async def list_run_checkpoints(
    run_id: str,
    limit: int = Query(500, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_inspect_auth),
    store: VerifierStore = Depends(get_store),
):
    _owned_run(store, run_id, user)
    checkpoints = store.list_checkpoints(run_id, limit=limit, offset=offset)
    log = store.load_log(run_id, verify=False)
    return {
        "run_id": run_id,
        "chain_head": log.head_hash,
        "checkpoints": [{"checkpoint_id": cp.checkpoint_id, **cp.to_dict()} for cp in checkpoints],
    }


@router.get("/runs/{run_id}/verify")
async def verify_run_chain(
    run_id: str,
    user: TokenPayload = Depends(require_inspect_auth),
    store: VerifierStore = Depends(get_store),
):
    _owned_run(store, run_id, user)
    result = store.verify_chain(run_id)
    return {
        "run_id": run_id,
        "ok": result.ok,
        "checked": result.checked,
        "first_broken_seq": result.first_broken_seq,
        "reason": result.reason,
    }


@router.get("/claims/{claim_id}")
async def get_claim(
    claim_id: str,
    user: TokenPayload = Depends(require_inspect_auth),
    store: VerifierStore = Depends(get_store),
):
    found = store.get_claim(claim_id, owner_id=user.user_id, is_admin=user.has_role("admin"))
    if found is None:
        raise HTTPException(404, "claim not found")
    return found


@router.get("/runs/{run_id}/export")
async def export_run_bundle(
    run_id: str,
    user: TokenPayload = Depends(require_inspect_auth),
    store: VerifierStore = Depends(get_store),
):
    """Portable provenance bundle (Loop 10): claims/evidence/verdicts/
    checkpoints/chain_head, verifiable offline by scripts/verify_bundle.py."""
    _owned_run(store, run_id, user)
    try:
        bundle = build_export_bundle(store, run_id)
    except ChainTamperError as exc:
        raise HTTPException(409, f"trail failed verification, not exported: {exc}") from exc
    safe_run_id = "".join(c if c.isalnum() or c in "-_" else "-" for c in run_id)
    return JSONResponse(
        content=bundle,
        headers={
            "Content-Disposition": f'attachment; filename="mizan-verifier-{safe_run_id}.json"'
        },
    )
