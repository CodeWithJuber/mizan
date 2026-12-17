"""Acceptance tests: verifier demo flow + sealed mini-eval (Loop 2 slice 3).

Written before the implementation. Contract:
1. POST /api/verifier/demo/run (auth, owner-scoped, deterministic, no LLM):
   question + answer + pinned evidence (excerpt_hash computed server-side)
   + tagged claims -> run with question/evidence/claim/verdict checkpoints,
   independent judge verdicts, bundle with chain_head + verify result.
2. Rejected (422): self-grading actor (normalized), verified/from-earlier
   claim whose source ref has no matching pinned evidence excerpt,
   unpinned evidence (no edition). Duplicate evidence never inflates the
   threshold (deduped, verdict could-not-verify at min_supporting=2).
3. Morphology: Arabic word annotated deterministically offline via the
   existing qca analyzer, provenance labelled, in its own checkpoint.
4. Sealed mini-eval fixture: 10 cases, expected verdicts frozen by hash;
   score reported against the plain baseline (citations present = pass).
"""

import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.verifier_demo import router as demo_router
from api.verifier_inspect import get_store, require_inspect_auth
from api.verifier_inspect import router as inspect_router
from security.auth import TokenPayload
from verifier.demo import DemoRejected, run_demo
from verifier.store import VerifierStore

FIXTURE = Path(__file__).parent / "fixtures" / "verifier_mini_eval.json"
# Sealed: editing a case without updating this hash fails the suite.
FIXTURE_SHA256 = "87cf7b1946f45c6ad24f4f47e3008ad746b57cacb77e970efb184fa0cfdbf311"


def _payload(**overrides):
    payload = {
        "question": "Is 2:255 Ayat al-Kursi?",
        "answer_text": "Yes, 2:255 is Ayat al-Kursi.",
        "generator_actor_id": "generator-1",
        "verifier_actor_id": "verifier-1",
        "min_supporting": 1,
        "evidence": [
            {
                "claim_index": 0,
                "source_kind": "quran",
                "source_ref": "2:255",
                "edition": "uthmani-v1.1",
                "excerpt": "اللَّهُ لَا إِلَٰهَ إِلَّا هُوَ الْحَيُّ الْقَيُّومُ",
                "stance": "supports",
            }
        ],
        "claims": [
            {
                "text": "2:255 is Ayat al-Kursi.",
                "tag": "verified",
                "epistemic_label": "verified-transmission",
                "source_refs": [{"kind": "quran", "ref": "2:255", "edition": "uthmani-v1.1"}],
            }
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture()
def store(tmp_path):
    return VerifierStore(db_path=tmp_path / "verifier.db")


def _client(store, user_id="user-1"):
    app = FastAPI()
    app.include_router(demo_router)
    app.include_router(inspect_router)
    app.dependency_overrides[get_store] = lambda: store
    if user_id is not None:
        app.dependency_overrides[require_inspect_auth] = lambda: TokenPayload(
            user_id=user_id,
            username=user_id,
            roles=["user"],
            exp=9999999999,
            iat=0,
            jti="test",
        )
    return TestClient(app, raise_server_exceptions=False)


class TestDemoFlow:
    def test_happy_path_bundle_verifies(self, store):
        bundle = run_demo(store, owner_id="user-1", payload=_payload())
        assert bundle["overall_verdict"] == "supported"
        assert bundle["verify"]["ok"] is True
        assert bundle["chain_head"] == bundle["checkpoints"][-1]["chain_hash"]
        kinds = [cp["step_kind"] for cp in bundle["checkpoints"]]
        assert kinds == ["question", "evidence", "claim", "verdict_issue"]
        claim = bundle["claims"][0]
        assert claim["tag"] == "verified"
        assert claim["verdict"]["status"] == "pass"
        # excerpt_hash computed server-side, pinned into the claim source.
        excerpt_hash = bundle["evidence"][0]["excerpt_hash"]
        assert excerpt_hash.startswith("sha256:") and len(excerpt_hash) == 71
        assert claim["source_refs"][0]["hash"] == excerpt_hash
        # Audit bundle round-trips through the slice-1 verifier.
        from verifier.chain import CheckpointLog

        log = CheckpointLog.from_dict(bundle["audit_bundle"])
        assert log.head_hash == bundle["chain_head"]

    def test_idempotent_retry_same_run(self, store):
        first = run_demo(store, owner_id="user-1", payload=_payload())
        second = run_demo(store, owner_id="user-1", payload=_payload())
        assert first["run_id"] == second["run_id"]
        assert first["chain_head"] == second["chain_head"]
        assert len(second["checkpoints"]) == len(first["checkpoints"])

    def test_self_grading_rejected_even_respelt(self, store):
        with pytest.raises(DemoRejected, match="cannot verify"):
            run_demo(
                store,
                owner_id="user-1",
                payload=_payload(verifier_actor_id=" Generator-1 "),
            )

    def test_unpinned_verified_claim_rejected(self, store):
        payload = _payload(evidence=[])
        with pytest.raises(DemoRejected, match="pinned"):
            run_demo(store, owner_id="user-1", payload=payload)

    def test_unpinned_evidence_rejected(self, store):
        payload = _payload()
        payload["evidence"][0]["edition"] = ""
        with pytest.raises(DemoRejected, match="edition"):
            run_demo(store, owner_id="user-1", payload=payload)

    def test_duplicate_evidence_does_not_inflate_threshold(self, store):
        payload = _payload(min_supporting=2)
        payload["evidence"] = [payload["evidence"][0], dict(payload["evidence"][0])]
        bundle = run_demo(store, owner_id="user-1", payload=payload)
        assert bundle["claims"][0]["verdict"]["status"] == "could-not-verify"
        assert bundle["overall_verdict"] == "insufficient_evidence"
        assert bundle["deduped_evidence"] == 1

    def test_contradiction_fails_overall(self, store):
        payload = _payload()
        payload["evidence"].append(
            {
                "claim_index": 0,
                "source_kind": "document",
                "source_ref": "counter-1",
                "edition": "v1",
                "excerpt": "A pinned counter-source.",
                "stance": "contradicts",
            }
        )
        bundle = run_demo(store, owner_id="user-1", payload=payload)
        assert bundle["claims"][0]["verdict"]["status"] == "fail"
        assert bundle["overall_verdict"] == "contradicted"

    def test_morphology_checkpoint_labelled(self, store):
        bundle = run_demo(store, owner_id="user-1", payload=_payload(morphology_word="كتب"))
        kinds = [cp["step_kind"] for cp in bundle["checkpoints"]]
        assert "root_extract" in kinds
        morph = bundle["morphology"]
        assert morph["word"] == "كتب"
        assert morph["root"] == "كتب"
        assert morph["root_provenance"] == "verified"
        assert morph["pattern_provenance"] == "heuristic"  # never oversold
        assert bundle["verify"]["ok"] is True


class TestDemoApi:
    def test_anonymous_denied_401(self, store):
        client = _client(store, user_id=None)
        assert client.post("/api/verifier/demo/run", json=_payload()).status_code == 401

    def test_post_run_and_owner_scoped_inspect(self, store):
        client = _client(store)
        resp = client.post("/api/verifier/demo/run", json=_payload())
        assert resp.status_code == 200, resp.text
        bundle = resp.json()
        assert bundle["verify"]["ok"] is True
        # Other user cannot inspect the run (404, existence not leaked).
        other = _client(store, user_id="user-2")
        url = f"/api/verifier/runs/{bundle['run_id']}/verify"
        assert other.get(url).status_code == 404
        assert client.get(url).json()["ok"] is True

    def test_rejections_are_422_with_reason(self, store):
        client = _client(store)
        resp = client.post(
            "/api/verifier/demo/run",
            json=_payload(verifier_actor_id="generator-1"),
        )
        assert resp.status_code == 422
        assert "cannot verify" in resp.json()["detail"]


class TestSealedMiniEval:
    def test_fixture_is_sealed(self):
        digest = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
        assert digest == FIXTURE_SHA256

    def test_mini_eval_scores_vs_plain_baseline(self, store):
        cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
        assert len(cases) == 10
        verifier_correct = 0
        baseline_correct = 0
        failures = []
        for case in cases:
            # Plain baseline rule: citations present = pass, else CNV.
            baseline = "pass" if case["payload"]["evidence"] else "could-not-verify"
            if baseline == case["expected_status"]:
                baseline_correct += 1
            try:
                bundle = run_demo(store, owner_id="eval", payload=case["payload"])
                got = bundle["claims"][0]["verdict"]["status"]
            except DemoRejected:
                got = "rejected"
            if got == case["expected_status"]:
                verifier_correct += 1
            else:
                failures.append((case["name"], case["expected_status"], got))
        # Failures first: any miss is named, never averaged away.
        assert failures == [], f"mini-eval failures: {failures}"
        assert verifier_correct == 10
        assert baseline_correct < verifier_correct
        print(
            f"mini-eval: verifier {verifier_correct}/10, "
            f"plain citations-present baseline {baseline_correct}/10"
        )
