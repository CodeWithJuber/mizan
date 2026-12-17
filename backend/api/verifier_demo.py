"""Verifier demo API — one deterministic offline run (Loop 2 slice 3).

    POST /api/verifier/demo/run

Auth-gated and owner-scoped like the inspect API: the run belongs to
the caller, other users get 404 on inspect, anonymous gets 401 here
(not only via the app-wide gate). Trust-rule rejections are 422 with
the reason; nothing is recorded for a rejected payload. The flow
itself lives in ``verifier.demo`` (no LLM, no network).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.verifier_inspect import get_store, require_inspect_auth
from security.auth import TokenPayload
from verifier.demo import DemoRejected, run_demo
from verifier.store import VerifierStore

router = APIRouter(prefix="/api/verifier", tags=["verifier"])


class DemoEvidenceIn(BaseModel):
    claim_index: int = 0
    source_kind: str
    source_ref: str
    edition: str = ""
    excerpt: str
    stance: str


class DemoSourceRefIn(BaseModel):
    kind: str
    ref: str
    edition: str = ""


class DemoClaimIn(BaseModel):
    text: str
    tag: str
    epistemic_label: str
    source_refs: list[DemoSourceRefIn] = Field(default_factory=list)


class DemoRunIn(BaseModel):
    question: str
    answer_text: str
    generator_actor_id: str
    verifier_actor_id: str
    min_supporting: int = 1
    morphology_word: str | None = None
    evidence: list[DemoEvidenceIn] = Field(default_factory=list)
    claims: list[DemoClaimIn]


@router.post("/demo/run")
async def demo_run(
    body: DemoRunIn,
    user: TokenPayload = Depends(require_inspect_auth),
    store: VerifierStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        return dict(run_demo(store, owner_id=user.user_id, payload=body.model_dump()))
    except DemoRejected as exc:
        raise HTTPException(422, str(exc)) from exc
