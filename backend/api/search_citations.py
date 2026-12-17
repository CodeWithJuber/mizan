"""Search + claim-level citations API (Loop 6 slice 1).

    POST /api/search/citations  {query, claims[]} ->
        claims + pinned evidence + disagreement state

Auth-gated and owner-scoped (stateless: a run belongs to the caller
and is returned only to them; anonymous is 401 here, not only via the
app-wide gate). Search reuses the existing DuckDuckGo scrape skill —
snippets only, rate-limited; an engine error is an honest 502, never
an empty result dressed as "nothing found". Binding is the labelled
term-overlap heuristic in ``verifier.search_citations``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from api.artifacts import require_auth as _delegate_require_auth
from security.auth import TokenPayload
from verifier.search_citations import bind_claims

router = APIRouter(prefix="/api/search", tags=["search"])

SearchFn = Callable[[str], Awaitable[dict[str, Any]]]


async def _default_search(query: str) -> dict[str, Any]:
    from skills.builtin.web_browse import WebBrowseSkill

    return dict(await WebBrowseSkill().search(query))


def get_search_fn() -> SearchFn:
    return _default_search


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


@router.post("/citations")
async def search_citations(
    body: CitationsIn,
    user: TokenPayload = Depends(require_search_auth),
    search_fn: SearchFn = Depends(get_search_fn),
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
    return {"owner_id": user.user_id, **payload}
