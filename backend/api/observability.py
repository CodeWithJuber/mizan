"""Observability summary API (Loop 11 slice 1).

    GET /api/observability/summary   admin only

Aggregates only (request ring, provider usage/cost totals, verifier verdict
counts) — no per-user rows, prompts, or credentials. Anonymous is 401 here,
not only via the app-wide gate, so the router is safe on a bare app.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException

from api.artifacts import require_auth as _delegate_require_auth
from byo.store import default_db_path as byo_db_path
from observability import RING, build_summary
from security.auth import TokenPayload
from verifier.store import default_db_path as verifier_db_path

router = APIRouter(prefix="/api/observability", tags=["observability"])


async def require_admin(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None),
) -> TokenPayload:
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    user = await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)
    if not user.has_role("admin"):
        raise HTTPException(403, "Admin access required")
    return user


def get_summary() -> dict:
    return dict(
        build_summary(
            ring=RING,
            byo_db_path=byo_db_path(),
            verifier_db_path=verifier_db_path(),
        )
    )


@router.get("/summary")
async def observability_summary(
    user: TokenPayload = Depends(require_admin),
    summary: dict = Depends(get_summary),
):
    # Role check at the endpoint too: aggregates are admin-only even if the
    # auth dependency is swapped (tests, alternate mounts).
    if not user.has_role("admin"):
        raise HTTPException(403, "Admin access required")
    return summary
