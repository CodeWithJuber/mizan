"""Acceptance tests: Loop 14 slice 1 — novel gaps (Lane B 4/5/6).

Written before the implementation. Contract:
1. Honest uncertainty is a first-class state: counts per tag
   (verified / from-earlier / could-not-verify / contested) plus a
   what-would-change-my-mind list. It NEVER collapses to a single
   confidence percentage.
2. Needs-you home data: one auth, owner-scoped endpoint bundling
   pending approvals, cap alerts (80/100), blocked runs and
   unverified claims awaiting review. Empty state is honest
   (explicit empties + needs_you=false), other users see nothing.
3. Pre-run cost forecast surfaced for chat/research: estimate
   labelled with its assumptions, unknown model cost is None,
   never an invented number.
"""

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from security.auth import TokenPayload
from verifier.chain import content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef
from verifier.store import VerifierStore

PINNED = SourceRef(
    kind="document",
    ref="doc-1",
    edition="v1",
    content_hash=content_hash({"ref": "doc-1"}),
)


def _claim(text, tag, refs=()):
    return Claim(
        text=text,
        tag=tag,
        epistemic_label=EpistemicLabel.OBSERVATION,
        source_refs=refs,
        generator_actor_id="generator-1",
    )


def _no_confidence_anywhere(payload):
    text = json.dumps(payload).lower()
    assert "confidence" not in text
    assert "%" not in text


# --- 1. honest uncertainty ---------------------------------------------------


def test_uncertainty_counts_each_tag_and_contested_separately():
    from verifier.uncertainty import summarize_uncertainty

    items = [
        {"claim": _claim("A is true.", ClaimTag.VERIFIED, (PINNED,)).to_dict()},
        {"claim": _claim("B was true earlier.", ClaimTag.FROM_EARLIER, (PINNED,)).to_dict()},
        {"claim": _claim("C might be true.", ClaimTag.COULD_NOT_VERIFY).to_dict()},
        {
            "label": "contested",
            "claim": _claim("D is disputed.", ClaimTag.COULD_NOT_VERIFY, (PINNED,)).to_dict(),
        },
    ]
    summary = summarize_uncertainty(items)
    assert summary["counts"] == {
        "verified": 1,
        "from-earlier": 1,
        "could-not-verify": 1,
        "contested": 1,
    }
    assert summary["total"] == 4
    assert summary["state"] == "contested"
    _no_confidence_anywhere(summary)


def test_uncertainty_what_would_change_my_mind_per_unresolved_claim():
    from verifier.uncertainty import summarize_uncertainty

    items = [
        {"claim": _claim("A is true.", ClaimTag.VERIFIED, (PINNED,)).to_dict()},
        {"claim": _claim("C might be true.", ClaimTag.COULD_NOT_VERIFY).to_dict()},
        {
            "label": "contested",
            "claim": _claim("D is disputed.", ClaimTag.COULD_NOT_VERIFY, (PINNED,)).to_dict(),
        },
    ]
    summary = summarize_uncertainty(items)
    changers = summary["what_would_change_my_mind"]
    assert len(changers) == 2  # verified claim needs nothing
    joined = " ".join(c["needed"] for c in changers).lower()
    assert "pinned evidence" in joined
    assert "conflict" in joined or "disagreement" in joined
    assert {c["claim_text"] for c in changers} == {"C might be true.", "D is disputed."}


def test_uncertainty_empty_is_honest_no_claims():
    from verifier.uncertainty import summarize_uncertainty

    summary = summarize_uncertainty([])
    assert summary["total"] == 0
    assert summary["state"] == "no-claims"
    assert summary["what_would_change_my_mind"] == []
    _no_confidence_anywhere(summary)


def test_uncertainty_accepts_flat_claim_dicts():
    from verifier.uncertainty import summarize_uncertainty

    summary = summarize_uncertainty([_claim("A is true.", ClaimTag.VERIFIED, (PINNED,)).to_dict()])
    assert summary["counts"]["verified"] == 1
    assert summary["state"] == "verified"


# --- 2. needs-you ------------------------------------------------------------


def _needs_you_client(tmp_path, user_id="user-1"):
    from api.needs_you import (
        get_byo_store,
        get_verifier_store,
        require_needs_you_auth,
        router,
    )
    from byo.store import ByoStore

    verifier = VerifierStore(db_path=tmp_path / "verifier.db")
    byo = ByoStore(db_path=tmp_path / "byo.db")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_verifier_store] = lambda: verifier
    app.dependency_overrides[get_byo_store] = lambda: byo
    if user_id is not None:
        app.dependency_overrides[require_needs_you_auth] = lambda: TokenPayload(
            user_id=user_id,
            username=user_id,
            roles=["user"],
            exp=9999999999,
            iat=0,
            jti="test",
        )
    return TestClient(app, raise_server_exceptions=False), verifier, byo


def _seed_needs_you(verifier, byo, owner="user-1"):
    # Held approval: requested, never decided -> pending + blocked run.
    verifier.append_checkpoint(
        "run-held",
        "approval_requested",
        {
            "tool": "send_email",
            "tool_class": "external",
            "idempotency_key": "k1",
            "reason": "external sends always ask",
        },
        owner_id=owner,
    )
    # Decided approval: requested then approved -> not pending.
    verifier.append_checkpoint(
        "run-done",
        "approval_requested",
        {"tool": "edit_file", "tool_class": "edit", "idempotency_key": "k2", "reason": "ask"},
        owner_id=owner,
    )
    verifier.append_checkpoint(
        "run-done",
        "approval",
        {"tool": "edit_file", "idempotency_key": "k2", "decision": "allow", "actor": owner},
        owner_id=owner,
    )
    # Unverified claim awaiting review.
    verifier.record_claim(
        "run-held",
        _claim("Unverified thing.", ClaimTag.COULD_NOT_VERIFY),
        owner_id=owner,
    )
    # Cap at warning_80: spent 0.85 of 1.0 daily (estimate-labelled ledger).
    byo.set_caps(owner, daily_usd=1.0, monthly_usd=None, hard_cap=False)
    byo.record_usage(
        owner,
        provider="anthropic",
        model="claude-sonnet-5",
        input_tokens=1_000_000,
        output_tokens=0,
    )


def test_needs_you_bundles_approvals_caps_blocked_and_unverified(tmp_path):
    client, verifier, byo = _needs_you_client(tmp_path)
    _seed_needs_you(verifier, byo)
    resp = client.get("/api/needs-you")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["needs_you"] is True
    assert [a["tool"] for a in body["pending_approvals"]] == ["send_email"]
    assert body["pending_approvals"][0]["run_id"] == "run-held"
    assert [r["run_id"] for r in body["blocked_runs"]] == ["run-held"]
    assert [c["text"] for c in body["unverified_claims"]] == ["Unverified thing."]
    alerts = {(a["window"], a["alert"]) for a in body["cap_alerts"]}
    assert alerts  # 80 or 100 alert present, exact spend is price-table dependent
    assert all(a["alert"] in ("warning_80", "exceeded_100") for a in body["cap_alerts"])
    assert body["counts"]["pending_approvals"] == 1


def test_needs_you_empty_state_is_honest(tmp_path):
    client, _, _ = _needs_you_client(tmp_path)
    resp = client.get("/api/needs-you")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["needs_you"] is False
    assert body["pending_approvals"] == []
    assert body["cap_alerts"] == []
    assert body["blocked_runs"] == []
    assert body["unverified_claims"] == []


def test_needs_you_owner_scoped_and_anonymous_401(tmp_path):
    client, verifier, byo = _needs_you_client(tmp_path, user_id="user-2")
    _seed_needs_you(verifier, byo, owner="user-1")
    body = client.get("/api/needs-you").json()
    assert body["needs_you"] is False
    assert body["pending_approvals"] == []
    assert body["unverified_claims"] == []

    anon, _, _ = _needs_you_client(tmp_path, user_id=None)
    assert anon.get("/api/needs-you").status_code == 401


# --- 3. pre-run forecast -----------------------------------------------------


def _forecast_client(tmp_path):
    from api.needs_you import get_byo_store, require_needs_you_auth, router
    from byo.store import ByoStore

    byo = ByoStore(db_path=tmp_path / "byo.db")
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_byo_store] = lambda: byo
    app.dependency_overrides[require_needs_you_auth] = lambda: TokenPayload(
        user_id="user-1",
        username="user-1",
        roles=["user"],
        exp=9999999999,
        iat=0,
        jti="test",
    )
    return TestClient(app, raise_server_exceptions=False), byo


def test_forecast_chat_and_research_labelled_estimate(tmp_path):
    client, _ = _forecast_client(tmp_path)
    for kind in ("chat", "research"):
        resp = client.post(
            "/api/needs-you/forecast",
            json={"kind": kind, "model": "claude-sonnet-5", "prompt_chars": 4000},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["kind"] == kind
        assert body["cost_estimated"] is True
        assert body["estimated_cost_usd"] is not None
        assert body["assumptions"]  # token assumptions stated, not hidden
        assert body["cap_check"]["allowed"] is True  # alert-only default


def test_forecast_unknown_model_cost_is_none_not_invented(tmp_path):
    client, _ = _forecast_client(tmp_path)
    resp = client.post(
        "/api/needs-you/forecast",
        json={"kind": "chat", "model": "no-such-model-xyz", "prompt_chars": 400},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["estimated_cost_usd"] is None
    assert body["cost_estimated"] is True
