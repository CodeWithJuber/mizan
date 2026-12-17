"""Acceptance tests: verifier persistence + inspect API (Loop 2 slice 2).

Written before the implementation. Contract:
1. SQLite store, append-only (no update/delete API), chain verified on
   load, DB tamper detected, concurrent appends keep one valid chain.
2. Execution-tree fields (parent checkpoint, execution id, namespace)
   inside the hashed content; orphan parents rejected.
3. Read-only inspect API, anonymous denied (401), owner-scoped (other
   user's run/claim is 404, existence not leaked).
"""

import sqlite3
import threading

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.verifier_inspect import get_store, require_inspect_auth, router
from security.auth import TokenPayload
from verifier.chain import CheckpointLog, content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef
from verifier.judge import (
    Evidence,
    EvidenceStance,
    IndependentVerifier,
    ThresholdRule,
)
from verifier.store import ChainTamperError, VerifierStore, default_db_path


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
                content_hash=content_hash({"ref": "2:255"}),
            ),
        ),
        generator_actor_id="generator-1",
    )


def _verdict(claim):
    evidence = [
        Evidence(
            source_ref=SourceRef(kind="quran", ref="2:255", edition="uthmani-v1.1"),
            stance=EvidenceStance.SUPPORTS,
            excerpt_hash=content_hash({"excerpt": "2:255"}),
        )
    ]
    return IndependentVerifier(actor_id="verifier-1").verify(
        claim, evidence, ThresholdRule(min_supporting=1)
    )


@pytest.fixture()
def store(tmp_path):
    return VerifierStore(db_path=tmp_path / "verifier.db")


def _seed(store, owner="user-1"):
    claim = _claim()
    store.record_claim("run-1", claim, owner_id=owner)
    root = store.append_checkpoint("run-1", "normalize", {"input": "x"}, owner_id=owner)
    child = store.append_checkpoint(
        "run-1",
        "evidence_search",
        {"hits": ["2:255"]},
        owner_id=owner,
        parent_checkpoint_id=root.checkpoint_id,
        execution_id="retrieval-1",
        namespace="root/retrieval/quran",
    )
    store.record_verdict("run-1", _verdict(claim), owner_id=owner)
    return claim, root, child


class TestStore:
    def test_append_and_load_round_trip_verifies(self, store):
        _seed(store)
        log = store.load_log("run-1")
        assert isinstance(log, CheckpointLog)
        assert [cp.step_kind for cp in log.checkpoints] == [
            "normalize",
            "evidence_search",
        ]
        assert log.verify().ok
        assert store.verify_chain("run-1").ok

    def test_execution_tree_fields_are_hashed(self, store):
        _, root, child = _seed(store)
        assert child.parent_checkpoint_id == root.checkpoint_id
        assert child.execution_id == "retrieval-1"
        assert child.namespace == "root/retrieval/quran"
        # Mutating a tree field breaks the hash: it is inside hashed content.
        assert child.recompute_hash() == child.chain_hash

    def test_orphan_parent_rejected(self, store):
        with pytest.raises(ValueError, match="parent"):
            store.append_checkpoint(
                "run-1",
                "evidence_search",
                {},
                owner_id="user-1",
                parent_checkpoint_id="sha256:does-not-exist",
            )

    def test_no_update_or_delete_api(self, store):
        for name in ("update_checkpoint", "delete_checkpoint", "update", "delete"):
            assert not hasattr(store, name), name

    def test_db_tamper_detected_on_load(self, store):
        _seed(store)
        conn = sqlite3.connect(store.db_path)
        conn.execute(
            "UPDATE verifier_checkpoints SET payload_json=? WHERE seq=1",
            ('{"input":"tampered"}',),
        )
        conn.commit()
        conn.close()
        assert not store.verify_chain("run-1").ok
        with pytest.raises(ChainTamperError):
            store.load_log("run-1")

    def test_db_tamper_of_tree_field_detected(self, store):
        _seed(store)
        conn = sqlite3.connect(store.db_path)
        conn.execute("UPDATE verifier_checkpoints SET namespace='root/evil' WHERE seq=2")
        conn.commit()
        conn.close()
        assert not store.verify_chain("run-1").ok

    def test_concurrent_appends_keep_valid_chain(self, tmp_path):
        path = tmp_path / "verifier.db"
        VerifierStore(db_path=path).append_checkpoint("run-1", "normalize", {}, owner_id="user-1")
        errors = []

        def worker(n):
            try:
                s = VerifierStore(db_path=path)
                for i in range(10):
                    s.append_checkpoint("run-1", f"step-{n}", {"i": i}, owner_id="user-1")
            except Exception as exc:  # noqa: BLE001 - collected and asserted
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
        store = VerifierStore(db_path=path)
        log = store.load_log("run-1")
        assert len(log.checkpoints) == 41
        assert [cp.seq for cp in log.checkpoints] == list(range(1, 42))
        assert log.verify().ok

    def test_claim_and_verdict_round_trip(self, store):
        claim, _, _ = _seed(store)
        found = store.get_claim(claim.claim_id, owner_id="user-1")
        assert found is not None
        assert found["claim"]["text"] == claim.text
        assert len(found["verdicts"]) == 1
        assert found["verdicts"][0]["status"] == "pass"
        # Other owner sees nothing.
        assert store.get_claim(claim.claim_id, owner_id="user-2") is None

    def test_verdict_for_unknown_claim_rejected(self, store):
        claim = _claim()
        with pytest.raises(ValueError, match="claim"):
            store.record_verdict("run-1", _verdict(claim), owner_id="user-1")

    def test_run_owner_is_immutable(self, store):
        store.append_checkpoint("run-1", "normalize", {}, owner_id="user-1")
        with pytest.raises(ValueError, match="owner"):
            store.append_checkpoint("run-1", "normalize", {}, owner_id="user-2")

    def test_default_db_path_never_requires_root_data(self, monkeypatch):
        monkeypatch.delenv("MIZAN_VERIFIER_DB", raising=False)
        monkeypatch.delenv("MIZAN_DATA_DIR", raising=False)
        path = default_db_path()
        assert not str(path).startswith("/data")
        monkeypatch.setenv("MIZAN_DATA_DIR", "/tmp/mizan-data")
        assert str(default_db_path()) == "/tmp/mizan-data/verifier.db"
        monkeypatch.setenv("MIZAN_VERIFIER_DB", "/tmp/custom.db")
        assert str(default_db_path()) == "/tmp/custom.db"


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


class TestInspectApi:
    def test_anonymous_denied_401(self, store):
        _seed(store)
        client = _client(store, user_id=None)
        for url in (
            "/api/verifier/runs/run-1/checkpoints",
            "/api/verifier/runs/run-1/verify",
            f"/api/verifier/claims/{_claim().claim_id}",
        ):
            assert client.get(url).status_code == 401, url

    def test_list_checkpoints_and_verify(self, store):
        _, root, child = _seed(store)
        client = _client(store)
        resp = client.get("/api/verifier/runs/run-1/checkpoints")
        assert resp.status_code == 200
        body = resp.json()
        assert body["run_id"] == "run-1"
        assert [c["step_kind"] for c in body["checkpoints"]] == [
            "normalize",
            "evidence_search",
        ]
        assert body["checkpoints"][1]["parent_checkpoint_id"] == root.checkpoint_id
        assert body["checkpoints"][1]["namespace"] == "root/retrieval/quran"
        assert body["chain_head"] == child.chain_hash

        resp = client.get("/api/verifier/runs/run-1/verify")
        assert resp.status_code == 200
        assert resp.json() == {
            "run_id": "run-1",
            "ok": True,
            "checked": 2,
            "first_broken_seq": None,
            "reason": None,
        }

    def test_get_claim_with_verdict(self, store):
        claim, _, _ = _seed(store)
        client = _client(store)
        resp = client.get(f"/api/verifier/claims/{claim.claim_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["claim"]["claim_id"] == claim.claim_id
        assert body["verdicts"][0]["status"] == "pass"

    def test_other_users_run_is_404(self, store):
        claim, _, _ = _seed(store)
        client = _client(store, user_id="user-2")
        assert client.get("/api/verifier/runs/run-1/checkpoints").status_code == 404
        assert client.get("/api/verifier/runs/run-1/verify").status_code == 404
        assert client.get(f"/api/verifier/claims/{claim.claim_id}").status_code == 404

    def test_unknown_run_and_claim_404(self, store):
        client = _client(store)
        assert client.get("/api/verifier/runs/nope/checkpoints").status_code == 404
        assert client.get("/api/verifier/claims/sha256:nope").status_code == 404

    def test_tampered_chain_reports_not_ok_not_500(self, store):
        _seed(store)
        conn = sqlite3.connect(store.db_path)
        conn.execute("UPDATE verifier_checkpoints SET payload_json='{}' WHERE seq=1")
        conn.commit()
        conn.close()
        client = _client(store)
        resp = client.get("/api/verifier/runs/run-1/verify")
        assert resp.status_code == 200
        assert resp.json()["ok"] is False
        assert resp.json()["first_broken_seq"] == 1

    def test_read_only_no_write_methods(self, store):
        _seed(store)
        client = _client(store)
        assert client.post("/api/verifier/runs/run-1/checkpoints").status_code == 405
        assert client.delete("/api/verifier/runs/run-1/checkpoints").status_code == 405
