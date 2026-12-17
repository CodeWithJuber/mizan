"""Acceptance tests: search + claim-level citations (Loop 6 slice 1).

Written before the implementation. Contract (network always mocked):
1. A search result becomes an evidence item with a pinned source ref:
   url, retrieved_at, excerpt, and excerpt_hash computed server-side
   (client-supplied hashes are never trusted).
2. Claim-citation binding is a deterministic term-overlap heuristic,
   labelled as such: a claim is supported only by evidence whose
   excerpt actually overlaps the claim's content terms. Unsupported
   claims are could-not-verify, never verified.
3. Disagreement: supporting + contradicting excerpts on one claim give
   a contested label with both sides shown — no silent pick.
4. API: POST /api/search/citations is auth-gated (anon 401),
   owner-scoped, and returns claims + evidence + disagreement state.
   A search-engine error is an honest 502, not an empty result.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.search_citations import get_search_fn, require_search_auth
from api.search_citations import router as search_router
from security.auth import TokenPayload
from verifier.chain import content_hash
from verifier.search_citations import (
    assess_claim,
    bind_claims,
    evidence_from_result,
)

RETRIEVED = "2026-12-17T02:40:00+00:00"

PARIS = {
    "title": "Eiffel Tower",
    "url": "https://example.org/eiffel",
    "snippet": "The Eiffel Tower is a landmark in Paris, France.",
}
LONDON = {
    "title": "Tower myth",
    "url": "https://example.net/tower-myth",
    "snippet": "The Eiffel Tower is not in Paris; claims about Paris are false.",
}
UNRELATED = {
    "title": "Cooking",
    "url": "https://example.org/cooking",
    "snippet": "Fresh basil improves tomato sauce and pasta dishes.",
}


def _evidence(*results):
    return [evidence_from_result(r, retrieved_at=RETRIEVED) for r in results]


def test_result_becomes_pinned_evidence_with_server_side_hash():
    item = evidence_from_result(
        {**PARIS, "excerpt_hash": "sha256:" + "0" * 64}, retrieved_at=RETRIEVED
    )
    assert item.url == PARIS["url"]
    assert item.retrieved_at == RETRIEVED
    assert item.excerpt == PARIS["snippet"]
    # Hash is computed here from the excerpt, never taken from the input.
    assert item.excerpt_hash == content_hash(PARIS["snippet"])
    ref = item.source_ref
    assert ref.kind == "web"
    assert ref.ref == PARIS["url"]
    assert ref.is_pinned
    assert ref.content_hash == item.excerpt_hash


def test_supported_claim_binds_only_overlapping_evidence():
    result = assess_claim(
        "The Eiffel Tower is in Paris",
        _evidence(PARIS, UNRELATED),
        generator_actor_id="search-1",
    )
    assert result["label"] == "supported"
    assert result["claim"]["tag"] == "verified"
    assert result["method"] == "term-overlap-heuristic-v1"
    assert result["heuristic"] is True
    bound_urls = [e["url"] for e in result["evidence"] if e["stance"] == "supports"]
    assert bound_urls == [PARIS["url"]]
    refs = result["claim"]["source_refs"]
    assert [r["ref"] for r in refs] == [PARIS["url"]]


def test_unsupported_claim_is_could_not_verify_never_verified():
    result = assess_claim(
        "The Eiffel Tower is 330 metres tall",
        _evidence(PARIS, UNRELATED),
        generator_actor_id="search-1",
    )
    assert result["label"] == "unsupported"
    assert result["claim"]["tag"] == "could-not-verify"
    assert not [e for e in result["evidence"] if e["stance"] == "supports"]


def test_disagreement_is_contested_with_both_sides_shown():
    result = assess_claim(
        "The Eiffel Tower is in Paris",
        _evidence(PARIS, LONDON),
        generator_actor_id="search-1",
    )
    assert result["label"] == "contested"
    assert result["claim"]["tag"] == "could-not-verify"
    assert result["disagreement"] is True
    stances = {e["url"]: e["stance"] for e in result["evidence"]}
    assert stances[PARIS["url"]] == "supports"
    assert stances[LONDON["url"]] == "contradicts"
    # Both pinned refs stay visible; no silent pick of a winner.
    assert {r["ref"] for r in result["claim"]["source_refs"]} == {
        PARIS["url"],
        LONDON["url"],
    }


def test_bind_claims_over_mocked_search_results():
    payload = bind_claims(
        "eiffel tower paris",
        ["The Eiffel Tower is in Paris", "The tower was built in 1889"],
        [PARIS, UNRELATED],
        retrieved_at=RETRIEVED,
        generator_actor_id="search-1",
    )
    assert payload["query"] == "eiffel tower paris"
    assert [c["label"] for c in payload["claims"]] == ["supported", "unsupported"]
    assert len(payload["evidence"]) == 2
    assert payload["evidence"][0]["excerpt_hash"] == content_hash(PARIS["snippet"])


def _client(search_fn, user_id="user-1"):
    app = FastAPI()
    app.include_router(search_router)
    app.dependency_overrides[get_search_fn] = lambda: search_fn
    if user_id is not None:
        app.dependency_overrides[require_search_auth] = lambda: TokenPayload(
            user_id=user_id,
            username=user_id,
            roles=[],
            exp=9999999999,
            iat=0,
            jti="test",
        )
    return TestClient(app, raise_server_exceptions=False)


async def _fake_search(query):
    return {"query": query, "results": [PARIS, LONDON], "status": 200}


def test_api_returns_claims_evidence_and_disagreement_owner_scoped():
    client = _client(_fake_search, user_id="user-9")
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["owner_id"] == "user-9"
    assert body["claims"][0]["label"] == "contested"
    assert body["claims"][0]["disagreement"] is True
    assert len(body["evidence"]) == 2
    assert all(e["excerpt_hash"].startswith("sha256:") for e in body["evidence"])
    assert all(e["retrieved_at"] for e in body["evidence"])


def test_api_anonymous_is_401():
    client = _client(_fake_search, user_id=None)
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 401


def test_api_search_engine_error_is_honest_502_not_empty():
    async def failing_search(query):
        return {"error": "The search engine did not answer (HTTP 202)", "query": query}

    client = _client(failing_search)
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 502
    assert "did not answer" in resp.text
