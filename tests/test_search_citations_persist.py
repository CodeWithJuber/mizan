"""Acceptance tests: search citations persist to verifier chain (Loop 6 slice 2).

Contract (network always mocked, store is a tmp sqlite file):
1. POST /api/search/citations persists the run owner-scoped: a
   search-query checkpoint, one search-evidence checkpoint per pinned
   result, one search-claim checkpoint per claim (claim recorded in the
   store), and a final search-bundle checkpoint. The response carries
   run_id, persisted=True, chain verification, and each claim_id.
2. The persisted trail chain-verifies from the store and belongs to
   the caller only (run_owner), so the inspect/export routes can read
   it back owner-scoped.
3. A search-engine error (502) persists nothing.
4. A persistence failure never fakes provenance: the search result is
   still returned with persisted=False, run_id/chain None, and the
   error named — no invented chain.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.search_citations import get_search_fn, get_search_store, require_search_auth
from api.search_citations import router as search_router
from security.auth import TokenPayload
from verifier.store import VerifierStore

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


async def _fake_search(query):
    return {"query": query, "results": [PARIS, LONDON], "status": 200}


def _client(search_fn, store, user_id="user-9"):
    app = FastAPI()
    app.include_router(search_router)
    app.dependency_overrides[get_search_fn] = lambda: search_fn
    app.dependency_overrides[get_search_store] = lambda: store
    app.dependency_overrides[require_search_auth] = lambda: TokenPayload(
        user_id=user_id,
        username=user_id,
        roles=[],
        exp=9999999999,
        iat=0,
        jti="test",
    )
    return TestClient(app, raise_server_exceptions=False)


def test_search_run_persists_to_chain_owner_scoped(tmp_path):
    store = VerifierStore(tmp_path / "verifier.db")
    client = _client(_fake_search, store)
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is True
    assert body["run_id"]
    assert body["chain"]["ok"] is True
    assert body["claims"][0]["claim_id"]
    assert body["claims"][0]["label"] == "contested"

    assert store.run_owner(body["run_id"]) == "user-9"
    kinds = [cp.step_kind for cp in store.list_checkpoints(body["run_id"])]
    assert kinds == [
        "search-query",
        "search-evidence",
        "search-evidence",
        "search-claim",
        "search-bundle",
    ]
    assert body["chain"]["checked"] == len(kinds)
    verification = store.verify_chain(body["run_id"])
    assert verification.ok and verification.checked == len(kinds)
    claims = store.list_claims(body["run_id"])
    assert [c["claim_id"] for c in claims] == [body["claims"][0]["claim_id"]]
    # Evidence checkpoints carry the pinned hash, not just the URL.
    evidence = [
        cp.payload["evidence"]
        for cp in store.list_checkpoints(body["run_id"])
        if cp.step_kind == "search-evidence"
    ]
    assert {e["url"] for e in evidence} == {PARIS["url"], LONDON["url"]}
    assert all(e["excerpt_hash"].startswith("sha256:") for e in evidence)


def test_search_engine_error_persists_nothing(tmp_path):
    store = VerifierStore(tmp_path / "verifier.db")

    async def failing_search(query):
        return {"error": "The search engine did not answer (HTTP 202)", "query": query}

    client = _client(failing_search, store)
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 502
    trail = store.owner_trail("user-9")
    assert trail["checkpoints"] == [] and trail["claims"] == []


def test_persistence_failure_is_labelled_never_faked(tmp_path):
    class BrokenStore:
        def append_checkpoint(self, *args, **kwargs):
            raise OSError("disk full")

    client = _client(_fake_search, BrokenStore())
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is False
    assert body["run_id"] is None
    assert body["chain"] is None
    assert "disk full" in body["persistence_error"]
    # The search result itself is still honest and complete.
    assert body["claims"][0]["label"] == "contested"
    assert len(body["evidence"]) == 2


def test_partial_persistence_is_labelled_partial_not_orphaned(tmp_path):
    """Failure mid-run: no claim_id dressed as proof, trail marked partial."""
    real = VerifierStore(tmp_path / "verifier.db")

    class FlakyStore:
        def __init__(self):
            self.calls = 0

        def append_checkpoint(self, run_id, kind, payload, **kwargs):
            self.calls += 1
            if kind == "search-bundle":
                raise OSError("disk full at bundle")
            return real.append_checkpoint(run_id, kind, payload, **kwargs)

        def record_claim(self, *args, **kwargs):
            return real.record_claim(*args, **kwargs)

        def verify_chain(self, run_id):
            return real.verify_chain(run_id)

    client = _client(_fake_search, FlakyStore())
    resp = client.post(
        "/api/search/citations",
        json={"query": "eiffel tower", "claims": ["The Eiffel Tower is in Paris"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is False
    assert body["partial"] is True
    assert body["run_id"]
    assert "claim_id" not in body["claims"][0]
    kinds = [cp.step_kind for cp in real.list_checkpoints(body["run_id"])]
    assert kinds[-1] == "search-incomplete"
    assert real.verify_chain(body["run_id"]).ok
