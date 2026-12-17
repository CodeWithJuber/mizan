"""Acceptance tests: provenance export + external verify (Loop 10 slice 1).

Written before the implementation. Contract:
1. GET /api/verifier/runs/{run_id}/export — auth, owner-scoped (404 for
   other users), portable JSON bundle: bundle_version, run_id, claims,
   evidence, verdicts, checkpoints, chain_head, bundle_digest.
2. scripts/verify_bundle.py — standalone, stdlib only, no repo imports.
   Offline-verifies hash chain, chain_head, truncation, tamper, claim
   tags/pinned refs. Exit 0 = consistent, 1 = verification failure,
   2 = usage/IO/parse error. Human report on stdout.
3. Honest anchor boundary: a fully re-forged bundle (recomputed chain,
   head and digest) passes as SELF-CONSISTENT ONLY without an external
   anchor; --anchor <chain_head> comparison catches it.
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.verifier_inspect import get_store, require_inspect_auth, router
from security.auth import TokenPayload
from verifier.chain import CheckpointLog, content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef
from verifier.judge import Evidence, EvidenceStance, IndependentVerifier, ThresholdRule
from verifier.store import VerifierStore

SCRIPT = Path(__file__).parent.parent / "scripts" / "verify_bundle.py"


def _claim():
    return Claim(
        text="The ayah 2:255 is Ayat al-Kursi.",
        tag=ClaimTag.VERIFIED,
        epistemic_label=EpistemicLabel.VERIFIED_TRANSMISSION,
        source_refs=(
            SourceRef(
                kind="quran",
                ref="2:255",
                edition="uthmani-v1.1",
                content_hash=content_hash({"excerpt": "2:255"}),
            ),
        ),
        generator_actor_id="generator-1",
    )


def _evidence():
    return Evidence(
        source_ref=SourceRef(kind="quran", ref="2:255", edition="uthmani-v1.1"),
        stance=EvidenceStance.SUPPORTS,
        excerpt_hash=content_hash({"excerpt": "2:255"}),
    )


@pytest.fixture()
def store(tmp_path):
    return VerifierStore(db_path=tmp_path / "verifier.db")


def _seed(store, owner="user-1", run_id="run-1"):
    claim = _claim()
    evidence = _evidence()
    verdict = IndependentVerifier(actor_id="verifier-1").verify(
        claim, [evidence], ThresholdRule(min_supporting=1)
    )
    store.append_checkpoint(run_id, "normalize", {"input": "x"}, owner_id=owner)
    store.append_checkpoint(
        run_id,
        "evidence",
        {"evidence": [{**evidence.to_dict(), "claim_id": claim.claim_id}]},
        owner_id=owner,
    )
    store.record_claim(run_id, claim, owner_id=owner)
    store.append_checkpoint(
        run_id,
        "claim",
        {"claims": [{**claim.to_dict(), "claim_id": claim.claim_id}]},
        owner_id=owner,
    )
    store.record_verdict(run_id, verdict, owner_id=owner)
    store.append_checkpoint(
        run_id, "verdict_issue", {"verdicts": [verdict.to_dict()]}, owner_id=owner
    )
    return claim, evidence, verdict


def _client(store, user_id="user-1", roles=None):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_store] = lambda: store
    if user_id is not None:
        app.dependency_overrides[require_inspect_auth] = lambda: TokenPayload(
            user_id=user_id,
            username=user_id,
            roles=roles or ["user"],
            exp=9999999999,
            iat=0,
            jti="test",
        )
    return TestClient(app, raise_server_exceptions=False)


def _export(store, user_id="user-1"):
    resp = _client(store, user_id=user_id).get("/api/verifier/runs/run-1/export")
    assert resp.status_code == 200, resp.text
    return resp


def _run_script(tmp_path, bundle, *extra):
    path = tmp_path / "bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path), *extra],
        capture_output=True,
        text=True,
        timeout=60,
    )


class TestExportApi:
    def test_export_bundle_shape(self, store):
        claim, evidence, verdict = _seed(store)
        resp = _export(store)
        assert "attachment" in resp.headers.get("content-disposition", "")
        bundle = resp.json()
        assert bundle["bundle_version"] == 2
        assert bundle["run_id"] == "run-1"
        assert [c["claim_id"] for c in bundle["claims"]] == [claim.claim_id]
        assert bundle["claims"][0]["tag"] == "verified"
        assert bundle["evidence"][0]["excerpt_hash"] == evidence.excerpt_hash
        assert bundle["verdicts"][0]["status"] == verdict.status.value
        assert bundle["verdicts"][0]["claim_id"] == claim.claim_id
        assert [c["seq"] for c in bundle["checkpoints"]] == [1, 2, 3, 4]
        log = store.load_log("run-1")
        assert bundle["chain_head"] == log.head_hash
        assert bundle["bundle_digest"].startswith("sha256:")
        # Portable: plain JSON round-trip, no server state needed.
        assert json.loads(json.dumps(bundle)) == bundle

    def test_export_anonymous_401_and_other_owner_404(self, store):
        _seed(store)
        anon = _client(store, user_id=None)
        assert anon.get("/api/verifier/runs/run-1/export").status_code == 401
        other = _client(store, user_id="user-2")
        assert other.get("/api/verifier/runs/run-1/export").status_code == 404
        assert _client(store).get("/api/verifier/runs/nope/export").status_code == 404

    def test_export_admin_allowed(self, store):
        _seed(store)
        resp = _client(store, user_id="boss", roles=["admin"]).get(
            "/api/verifier/runs/run-1/export"
        )
        assert resp.status_code == 200

    def test_export_includes_all_checkpoints_beyond_500(self, store):
        store.append_checkpoint("run-1", "normalize", {}, owner_id="user-1")
        for i in range(501):
            store.append_checkpoint("run-1", "step", {"i": i}, owner_id="user-1")
        bundle = _export(store).json()
        assert len(bundle["checkpoints"]) == 502
        assert bundle["chain_head"] == bundle["checkpoints"][-1]["chain_hash"]


class TestExternalVerifyScript:
    def test_script_is_stdlib_only_no_repo_imports(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for banned in ("from verifier", "import verifier", "from backend", "import backend"):
            assert banned not in source

    def test_valid_bundle_self_consistent_only_without_anchor(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        result = _run_script(tmp_path, bundle)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "SELF-CONSISTENT ONLY" in result.stdout
        assert "run-1" in result.stdout
        assert bundle["chain_head"] in result.stdout

    def test_anchor_match_and_mismatch(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        ok = _run_script(tmp_path, bundle, "--anchor", bundle["chain_head"])
        assert ok.returncode == 0, ok.stdout + ok.stderr
        assert "ANCHORED" in ok.stdout
        bad = _run_script(tmp_path, bundle, "--anchor", "sha256:" + "f" * 64)
        assert bad.returncode == 1
        assert "anchor" in (bad.stdout + bad.stderr).lower()

    def test_tampered_payload_fails(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        bundle["checkpoints"][0]["payload"]["input"] = "tampered"
        result = _run_script(tmp_path, bundle)
        assert result.returncode == 1
        assert "FAIL" in result.stdout

    def test_truncated_bundle_fails(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        bundle["checkpoints"] = bundle["checkpoints"][:-1]
        result = _run_script(tmp_path, bundle)
        assert result.returncode == 1
        assert "chain_head" in result.stdout

    def test_relabelled_run_fails(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        bundle["run_id"] = "run-2"
        result = _run_script(tmp_path, bundle)
        assert result.returncode == 1

    def test_tampered_claim_tag_or_unpinned_ref_fails(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        forged = copy.deepcopy(bundle)
        forged["claims"][0]["source_refs"][0]["edition"] = ""
        forged["claims"][0]["source_refs"][0]["hash"] = ""
        assert _run_script(tmp_path, forged).returncode == 1
        forged2 = copy.deepcopy(bundle)
        forged2["claims"][0]["text"] = "A different claim entirely."
        assert _run_script(tmp_path, forged2).returncode == 1

    def test_reforged_bundle_honest_without_anchor_caught_with_anchor(self, store, tmp_path):
        _seed(store)
        bundle = _export(store).json()
        original_head = bundle["chain_head"]
        # Attacker rebuilds the whole chain with a mutated payload and
        # recomputes head + digest: internally consistent, externally false.
        log = CheckpointLog(run_id=bundle["run_id"])
        for cp in bundle["checkpoints"]:
            payload = copy.deepcopy(cp["payload"])
            if cp["seq"] == 1:
                payload["input"] = "forged"
            log.append(
                cp["step_kind"],
                payload,
                supersedes=None,
                parent_checkpoint_id=None,
                execution_id=cp["execution_id"],
                namespace=cp["namespace"],
            )
        forged = copy.deepcopy(bundle)
        forged["checkpoints"] = [cp.to_dict() for cp in log.checkpoints]
        forged["chain_head"] = log.head_hash
        forged["bundle_digest"] = content_hash(
            {
                "run_id": forged["run_id"],
                "chain_head": forged["chain_head"],
                "claims": forged["claims"],
                "evidence": forged["evidence"],
                "verdicts": forged["verdicts"],
            }
        )
        assert forged["chain_head"] != original_head
        no_anchor = _run_script(tmp_path, forged)
        assert no_anchor.returncode == 0, no_anchor.stdout + no_anchor.stderr
        assert "SELF-CONSISTENT ONLY" in no_anchor.stdout
        anchored = _run_script(tmp_path, forged, "--anchor", original_head)
        assert anchored.returncode == 1

    def test_missing_file_and_bad_json_exit_2(self, tmp_path):
        missing = subprocess.run(
            [sys.executable, str(SCRIPT), str(tmp_path / "nope.json")],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert missing.returncode == 2
        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(bad)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 2
