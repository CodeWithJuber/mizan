"""Search + claim-level citations API (Loop 6 slices 1-2).

    POST /api/search/citations  {query, claims[]} ->
        claims + pinned evidence + disagreement state + persisted run

Auth-gated and owner-scoped (anonymous is 401 here, not only via the
app-wide gate). Search reuses the existing DuckDuckGo scrape skill —
snippets only, rate-limited; an engine error is an honest 502, never
an empty result dressed as "nothing found", and persists nothing.
Binding is the labelled term-overlap heuristic in
``verifier.search_citations``. Slice 2 persists each run into the
verifier store as hash-chained checkpoints (search-query, one
search-evidence per pinned result, one search-claim per claim, final
search-bundle), so the inspect/export routes read the same trail.
A persistence failure returns the result labelled ``persisted: False``
with the error named — provenance is never faked.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.artifacts import require_auth as _delegate_require_auth
from api.verifier_inspect import get_store as _get_verifier_store
from security.auth import TokenPayload
from verifier.claims import Claim
from verifier.search_citations import bind_claims
from verifier.store import VerifierStore

router = APIRouter(prefix="/api/search", tags=["search"])

SearchFn = Callable[[str], Awaitable[dict[str, Any]]]


async def _default_search(query: str) -> dict[str, Any]:
    from skills.builtin.web_browse import WebBrowseSkill

    return dict(await WebBrowseSkill().search(query))


def get_search_fn() -> SearchFn:
    return _default_search


def get_search_store() -> VerifierStore:
    # Same process-wide store the inspect/export routes read, so a
    # persisted search run is immediately inspectable by its owner.
    return _get_verifier_store()


async def require_search_auth(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None),
) -> TokenPayload:
    if not authorization and not x_api_key:
        raise HTTPException(401, "Authentication required")
    return await _delegate_require_auth(authorization=authorization, x_api_key=x_api_key)


class CitationsIn(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    claims: list[str] = Field(min_length=1, max_length=20)


def _persist_run(
    store: VerifierStore, *, run_id: str, owner_id: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """Append one search run to the verifier chain; return its proof."""
    store.append_checkpoint(
        run_id,
        "search-query",
        {
            "query": payload["query"],
            "retrieved_at": payload["retrieved_at"],
            "method": payload["method"],
            "heuristic": True,
            "dropped_results": payload["dropped_results"],
        },
        owner_id=owner_id,
        namespace="root/search",
    )
    for item in payload["evidence"]:
        store.append_checkpoint(
            run_id,
            "search-evidence",
            {"query": payload["query"], "evidence": item},
            owner_id=owner_id,
            namespace="root/search",
        )
    for assessed in payload["claims"]:
        claim_id = store.record_claim(run_id, Claim.from_dict(assessed["claim"]), owner_id=owner_id)
        assessed["claim_id"] = claim_id
        store.append_checkpoint(
            run_id,
            "search-claim",
            {
                "claim_id": claim_id,
                "label": assessed["label"],
                "disagreement": assessed["disagreement"],
                "method": assessed["method"],
                "heuristic": True,
                "claim": assessed["claim"],
            },
            owner_id=owner_id,
            namespace="root/search",
        )
    store.append_checkpoint(
        run_id,
        "search-bundle",
        {
            "query": payload["query"],
            "sources_used": len(payload["evidence"]),
            "dropped_results": payload["dropped_results"],
            "claim_labels": [c["label"] for c in payload["claims"]],
        },
        owner_id=owner_id,
        namespace="root/search",
    )
    verification = store.verify_chain(run_id)
    return {
        "run_id": run_id,
        "persisted": True,
        "chain": {"ok": verification.ok, "checked": verification.checked},
    }


@router.post("/citations")
async def search_citations(
    body: CitationsIn,
    user: TokenPayload = Depends(require_search_auth),
    search_fn: SearchFn = Depends(get_search_fn),
    store: VerifierStore = Depends(get_search_store),
) -> dict[str, Any]:
    found = await search_fn(body.query)
    if found.get("error"):
        raise HTTPException(502, f"search failed: {found['error']}")
    payload = bind_claims(
        body.query,
        body.claims,
        list(found.get("results") or []),
        generator_actor_id=f"search:{user.user_id}",
    )
    run_id = f"search-{uuid.uuid4().hex}"
    try:
        proof = _persist_run(store, run_id=run_id, owner_id=user.user_id, payload=payload)
    except Exception as exc:  # noqa: BLE001 - labelled, never faked
        # A mid-run failure leaves a partial trail: mark it incomplete
        # in-chain (best effort) and never present a claim_id as proof.
        for assessed in payload["claims"]:
            assessed.pop("claim_id", None)
        partial = False
        try:
            store.append_checkpoint(
                run_id,
                "search-incomplete",
                {"error": f"{type(exc).__name__}: {exc}"[:300]},
                owner_id=user.user_id,
                namespace="root/search",
            )
            partial = True
        except Exception:  # noqa: BLE001 - store unreachable, nothing persisted
            partial = False
        proof = {
            "run_id": run_id if partial else None,
            "persisted": False,
            "partial": partial,
            "chain": None,
            "persistence_error": f"{type(exc).__name__}: {exc}"[:300],
        }
    return {"owner_id": user.user_id, **payload, **proof}
