"""Needs-you home data + pre-run forecast (Loop 14 slice 1).

Lane B gaps 5/6 (cost caps alert-only, ADHD-first external structure):
one owner-scoped bundle of everything waiting on the user — pending
approvals, cap alerts at 80/100, blocked runs, unverified claims
awaiting review — instead of drip-feed alerts. Empty means empty:
``needs_you=false`` with explicit empty lists, never a fabricated
"all good" score.

Forecast: pre-run estimate for chat/research, assumptions stated,
unknown model cost is None (never invented). Alert-only caps warn;
blocking only on the user's explicit hard cap (standing rule).
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.artifacts import require_auth as _delegate_require_auth
from byo.store import ByoStore, forecast_cost
from security.auth import TokenPayload
from verifier.store import VerifierStore
from verifier.uncertainty import summarize_uncertainty

router = APIRouter(prefix="/api/needs-you", tags=["needs-you"])

_verifier_store: VerifierStore | None = None
_byo_store: ByoStore | None = None


def get_verifier_store() -> VerifierStore:
    global _verifier_store
    if _verifier_store is None:
        _verifier_store = VerifierStore()
    return _verifier_store


def get_byo_store() -> ByoStore:
    global _byo_store
    if _byo_store is None:
        _byo_store = ByoStore()
    return _byo_store


async def require_needs_you_auth(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> TokenPayload:
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    return await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)


def _pending_approvals(checkpoints: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decided = {
        (c["run_id"], str(c["payload"].get("idempotency_key") or ""))
        for c in checkpoints
        if c["step_kind"] == "approval"
    }
    pending = []
    for checkpoint in checkpoints:
        if checkpoint["step_kind"] != "approval_requested":
            continue
        payload = checkpoint["payload"]
        key = (checkpoint["run_id"], str(payload.get("idempotency_key") or ""))
        if key in decided:
            continue
        pending.append(
            {
                "run_id": checkpoint["run_id"],
                "tool": payload.get("tool"),
                "tool_class": payload.get("tool_class"),
                "idempotency_key": payload.get("idempotency_key"),
                "reason": payload.get("reason"),
            }
        )
    return pending


def build_needs_you(verifier: VerifierStore, byo: ByoStore, user_id: str) -> dict[str, Any]:
    trail = verifier.owner_trail(user_id)
    pending = _pending_approvals(trail["checkpoints"])
    blocked_runs = [
        {"run_id": run_id, "reason": "waiting on your approval"}
        for run_id in sorted({a["run_id"] for a in pending})
    ]
    unverified = [
        {
            "claim_id": claim.get("claim_id"),
            "run_id": claim.get("run_id"),
            "text": claim.get("text"),
            "tag": claim.get("tag"),
        }
        for claim in trail["claims"]
        if claim.get("tag") == "could-not-verify"
        and claim.get("claim_id") not in trail["verdicted_claim_ids"]
    ]
    cap_status = byo.cap_status(user_id)
    cap_alerts = [
        {
            "window": window,
            "alert": cap_status[window]["alert"],
            "cap_usd": cap_status[window]["cap_usd"],
            "spent_usd": cap_status[window]["spent_usd"],
            "hard_cap": cap_status["hard_cap"],
            "cost_estimated": True,
        }
        for window in ("daily", "monthly")
        if cap_status[window]["alert"] in ("warning_80", "exceeded_100")
    ]
    counts = {
        "pending_approvals": len(pending),
        "cap_alerts": len(cap_alerts),
        "blocked_runs": len(blocked_runs),
        "unverified_claims": len(unverified),
    }
    return {
        "needs_you": any(counts.values()),
        "counts": counts,
        "pending_approvals": pending,
        "cap_alerts": cap_alerts,
        "blocked_runs": blocked_runs,
        "unverified_claims": unverified,
        "uncertainty": summarize_uncertainty(trail["claims"]),
    }


@router.get("")
async def needs_you(
    user: TokenPayload = Depends(require_needs_you_auth),
    verifier: VerifierStore = Depends(get_verifier_store),
    byo: ByoStore = Depends(get_byo_store),
):
    return build_needs_you(verifier, byo, user.user_id)


# Assumed output sizes per kind — stated in every response, never hidden.
_OUTPUT_TOKENS = {"chat": 800, "research": 4000}


class ForecastIn(BaseModel):
    kind: str = Field(pattern=r"^(chat|research)$")
    model: str
    prompt_chars: int = Field(ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


@router.post("/forecast")
async def pre_run_forecast(
    body: ForecastIn,
    user: TokenPayload = Depends(require_needs_you_auth),
    byo: ByoStore = Depends(get_byo_store),
):
    # ~4 chars/token is a rough heuristic, labelled as an assumption.
    input_tokens = math.ceil(body.prompt_chars / 4)
    output_tokens = body.output_tokens or _OUTPUT_TOKENS[body.kind]
    forecast = forecast_cost(body.model, input_tokens, output_tokens)
    return {
        "kind": body.kind,
        **forecast,
        "assumptions": [
            "input tokens estimated at ~4 chars/token from prompt_chars",
            f"output tokens assumed {output_tokens} for {body.kind}"
            if body.output_tokens is None
            else f"output tokens {output_tokens} as supplied",
            "cost is an estimate from the price table, not settled spend",
        ],
        "cap_check": byo.check_before_run(user.user_id, forecast["estimated_cost_usd"]),
    }
