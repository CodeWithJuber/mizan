"""Acceptance tests: deep research evidence ledger (Loop 9 slice 1).

Written before the implementation. Contract (search + planner mocked,
no network):
1. A run writes a plan checkpoint first (question, angles, claims,
   budget, explicit counter-evidence query).
2. Every accepted source becomes its own evidence checkpoint with a
   pinned ref (url + retrieved edition + excerpt hash computed here).
3. A counter-evidence step runs an explicit disconfirming query.
4. Claims bind to evidence: unsupported = could-not-verify,
   support+contradiction = contested. Claims persist in the store.
5. Budget cap (max sources / cost estimate) stops gracefully: partial
   report labelled incomplete, never silently complete.
6. Final bundle chain-verifies and persists in the verifier store.
"""

from verifier.chain import CheckpointLog
from verifier.deep_research_ledger import ResearchBudget, run_deep_research_ledger
from verifier.store import VerifierStore

RETRIEVED = "2026-12-17T02:45:00+00:00"
PARIS = {
    "title": "Eiffel Tower",
    "url": "https://example.org/eiffel",
    "snippet": "The Eiffel Tower is a landmark in Paris, France.",
}
MYTH = {
    "title": "Tower myth",
    "url": "https://example.net/tower-myth",
    "snippet": "The claim Eiffel Tower landmark Paris France is false and a myth.",
}
PLAN = {
    "effort": "deep",
    "angles": ["Eiffel Tower location", "Eiffel Tower history"],
    "claims": [
        "Eiffel Tower landmark Paris France",
        "Eiffel Tower built from cheese",
    ],
}


def make_search(calls):
    def search(query):
        calls.append(query)
        if "counter" in query or "disconfirm" in query:
            return [MYTH]
        return [PARIS]

    return search


def run(tmp_path, budget=None, plan=None, calls=None):
    store = VerifierStore(tmp_path / "verifier.db")
    report = run_deep_research_ledger(
        store,
        run_id="run-9-1",
        owner_id="juber",
        question="Where is the Eiffel Tower?",
        plan=plan or PLAN,
        search=make_search(calls if calls is not None else []),
        budget=budget or ResearchBudget(max_sources=10, max_cost_usd=1.0),
        retrieved_at=RETRIEVED,
    )
    return store, report


def test_plan_evidence_counter_and_bundle_checkpoints(tmp_path):
    calls = []
    store, report = run(tmp_path, calls=calls)
    kinds = [cp.step_kind for cp in store.list_checkpoints("run-9-1")]
    assert kinds[0] == "research-plan"
    assert "research-evidence" in kinds
    assert "research-counter-search" in kinds
    assert kinds[-1] == "research-bundle"
    # Explicit disconfirming query actually ran.
    assert any("counter" in q or "disconfirm" in q for q in calls)
    plan_cp = store.list_checkpoints("run-9-1")[0]
    assert plan_cp.payload["counter_query"]
    assert plan_cp.payload["budget"]["max_sources"] == 10
    # Evidence checkpoints carry pinned refs + hashes.
    evidence = [
        cp.payload["evidence"]
        for cp in store.list_checkpoints("run-9-1")
        if cp.step_kind == "research-evidence"
    ]
    assert evidence
    for item in evidence:
        assert item["source_ref"]["edition"] == f"retrieved:{RETRIEVED}"
        assert item["source_ref"]["hash"].startswith("sha256:")
        assert item["excerpt_hash"] == item["source_ref"]["hash"]
    assert report["complete"] is True
    assert report["incomplete"] is False


def test_claims_bound_unsupported_and_contested(tmp_path):
    store, report = run(tmp_path)
    by_text = {c["claim"]["text"]: c for c in report["claims"]}
    # Support (Paris) + contradiction (myth) on same claim = contested.
    assert by_text["Eiffel Tower landmark Paris France"]["label"] == "contested"
    assert by_text["Eiffel Tower landmark Paris France"]["claim"]["tag"] == "could-not-verify"
    # No overlapping evidence = unsupported, never verified.
    assert by_text["Eiffel Tower built from cheese"]["label"] == "unsupported"
    assert by_text["Eiffel Tower built from cheese"]["claim"]["tag"] == "could-not-verify"
    # Claims persisted in verifier store.
    claim_cps = [cp for cp in store.list_checkpoints("run-9-1") if cp.step_kind == "research-claim"]
    assert len(claim_cps) == 2
    for cp in claim_cps:
        assert store.get_claim(cp.payload["claim_id"], owner_id="juber") is not None


def test_budget_source_cap_partial_incomplete(tmp_path):
    store, report = run(
        tmp_path,
        budget=ResearchBudget(max_sources=1, max_cost_usd=10.0),
    )
    assert report["complete"] is False
    assert report["incomplete"] is True
    assert report["stopped_reason"] == "max_sources"
    assert report["sources_used"] == 1
    bundle_cp = store.list_checkpoints("run-9-1")[-1]
    assert bundle_cp.payload["incomplete"] is True
    assert bundle_cp.payload["stopped_reason"] == "max_sources"


def test_budget_cost_cap_partial_incomplete(tmp_path):
    _store, report = run(
        tmp_path,
        budget=ResearchBudget(
            max_sources=10,
            max_cost_usd=0.015,
            cost_per_search_usd=0.01,
            cost_per_source_usd=0.01,
        ),
    )
    assert report["incomplete"] is True
    assert report["stopped_reason"] == "max_cost"
    assert report["estimated_cost_usd"] <= 0.015


def test_bundle_chain_verifies_and_persists(tmp_path):
    store, report = run(tmp_path)
    assert report["chain"]["ok"] is True
    bundle = report["bundle"]
    log = CheckpointLog.from_dict(bundle)  # raises if chain broken
    assert log.head_hash == bundle["chain_head"]
    # Reopened store still verifies (persistence, not in-memory only).
    reopened = VerifierStore(tmp_path / "verifier.db")
    assert reopened.verify_chain("run-9-1").ok is True
    assert reopened.load_log("run-9-1").to_dict()["chain_head"] == bundle["chain_head"]


def test_search_failure_is_honest_incomplete(tmp_path):
    store = VerifierStore(tmp_path / "verifier.db")

    def boom(_query):
        raise RuntimeError("search down")

    report = run_deep_research_ledger(
        store,
        run_id="run-9-fail",
        owner_id="juber",
        question="Where is the Eiffel Tower?",
        plan=PLAN,
        search=boom,
        budget=ResearchBudget(max_sources=10, max_cost_usd=1.0),
        retrieved_at=RETRIEVED,
    )
    assert report["incomplete"] is True
    assert report["claims"][0]["label"] == "unsupported"
    kinds = [cp.step_kind for cp in store.list_checkpoints("run-9-fail")]
    assert "research-search-failed" in kinds
    assert store.verify_chain("run-9-fail").ok is True
