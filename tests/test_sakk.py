"""Sakk: a tamper-evident, content-free receipt for every action, signed daily."""

import json
import sqlite3

import pytest

from security import sakk
from security.sakk import Sakk, merkle_proof, merkle_root, proof_root, verify_export


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    sakk._STORES.clear()
    return sakk.store()


def tamper(store: Sakk, owner: str, seq: int, **changes) -> None:
    with sqlite3.connect(store.path) as conn:
        body = json.loads(
            conn.execute(
                "SELECT body FROM receipts WHERE owner = ? AND seq = ?", (owner, seq)
            ).fetchone()[0]
        )
        body.update(changes)
        conn.execute(
            "UPDATE receipts SET body = ? WHERE owner = ? AND seq = ?",
            (json.dumps(body), owner, seq),
        )


def test_a_tool_receipt_is_returned_to_the_run_that_made_it(store):
    """The run's trace keeps each step's receipt id (Itqan, Athar)."""
    receipt = sakk.record_tool("alice", "web_search", {"q": "x"}, {"ok": True})
    assert receipt["seq"] == 1 and receipt["hash"] == store.receipts("alice")[0]["hash"]
    assert receipt["outcome"] == "done" and "x" not in json.dumps(receipt)


def test_each_receipt_links_to_the_one_before(store):
    for tool in ("web_search", "bash", "write_file"):
        store.record_tool("alice", tool, {"q": tool}, {"ok": True})
    chain = list(reversed(store.receipts("alice")))
    assert [r["seq"] for r in chain] == [1, 2, 3]
    assert chain[0]["prev"] == sakk.GENESIS
    assert chain[1]["prev"] == chain[0]["hash"] and chain[2]["prev"] == chain[1]["hash"]
    assert store.verify("alice") == {"ok": True, "receipts": 3, "head": chain[2]["hash"]}
    assert store.verify("bob") == {"ok": True, "receipts": 0, "head": None}


def test_a_changed_receipt_is_found(store):
    for tool in ("web_search", "bash", "write_file"):
        store.record_tool("alice", tool, {}, {"ok": True})
    tamper(store, "alice", 2, outcome="declined")  # rewrite history: "I never ran bash"
    found = store.verify("alice")
    assert not found["ok"] and found["broken_at"] == 2 and found["problem"] == "receipt was changed"


def test_a_removed_or_reordered_receipt_is_found(store):
    for tool in ("a", "b", "c"):
        store.record_tool("alice", tool, {}, {})
    with sqlite3.connect(store.path) as conn:
        conn.execute("DELETE FROM receipts WHERE owner = 'alice' AND seq = 2")
    assert store.verify("alice")["problem"] == "missing or reordered receipt"


def test_a_rehashed_forgery_still_breaks_the_next_link(store):
    for tool in ("a", "b", "c"):
        store.record_tool("alice", tool, {}, {})
    tamper(store, "alice", 2, tool="harmless")
    with sqlite3.connect(store.path) as conn:  # even with its own hash recomputed
        body = json.loads(conn.execute("SELECT body FROM receipts WHERE seq = 2").fetchone()[0])
        conn.execute("UPDATE receipts SET hash = ? WHERE seq = 2", (sakk.digest(body),))
    found = store.verify("alice")
    assert found["broken_at"] == 3 and found["problem"] == "link to the previous receipt is broken"


def test_the_display_line_can_be_redacted_without_breaking_the_chain(store):
    store.record_tool("alice", "bash", {"command": "ls"}, {"ok": True})
    with sqlite3.connect(store.path) as conn:
        conn.execute("UPDATE receipts SET display = ''")
    assert store.verify("alice")["ok"]


def test_no_content_is_kept_only_keyed_digests(store):
    secret = "my private note about my health"
    store.record_tool("alice", "remember", {"note": secret}, {"saved": secret})
    with open(store.path, "rb") as handle:
        assert secret.encode() not in handle.read()
    receipt = store.receipts("alice")[0]
    assert receipt["params"] == store.mac("alice", {"note": secret})
    assert receipt["params"] != store.mac("bob", {"note": secret})  # each owner has a key
    import hashlib

    plain = hashlib.sha256(sakk.canonical({"note": secret})).hexdigest()
    assert receipt["params"] != plain  # a guess cannot be checked without the key


@pytest.mark.parametrize(
    "result,state",
    [
        ({"held_for_approval": "a" * 32}, "held"),
        ({"error": "The user declined this action", "declined": True}, "declined"),
        ({"error": "Permission denied"}, "error"),
        ({"stdout": "ok"}, "done"),
        ("plain text", "done"),
    ],
)
def test_outcomes(result, state):
    assert sakk.outcome(result) == state


def test_values_json_cannot_hold_still_get_a_digest(store):
    store.record_tool("alice", "x", {"blob": b"\x00\x01", "big": 2**70}, float("nan"))
    assert store.verify("alice")["ok"]


@pytest.mark.parametrize("count", [1, 2, 3, 5, 8])
def test_every_leaf_proves_its_way_to_the_root(count):
    leaves = [f"leaf-{i}".encode() for i in range(count)]
    root = merkle_root(leaves).hex()
    for index, leaf in enumerate(leaves):
        assert proof_root(leaf, merkle_proof(leaves, index)) == root
    assert proof_root(b"not a leaf", merkle_proof(leaves, 0)) != root


def test_the_signed_daily_root_proves_a_chain_offline(store):
    for owner in ("alice", "bob", "carol"):
        store.record_tool(owner, "web_search", {}, {})
    root = store.sign_day("2026-10-27")
    assert root["leaves"] == 3 and store.sign_day("2026-10-27") == root  # once per day
    exported = store.export("bob")
    found = verify_export(json.loads(json.dumps(exported)))
    assert found == {"ok": True, "receipts": 1, "included": True, "signed": True, "problems": []}

    forged = json.loads(json.dumps(exported))
    forged["receipts"][0]["body"]["tool"] = "something else"
    assert not verify_export(forged)["ok"]
    other_key = json.loads(json.dumps(exported))
    other_key["public_key"] = Sakk(str(store.path) + ".other").public_key()
    assert verify_export(other_key)["signed"] is False


async def test_a_tool_call_writes_its_receipt_whatever_happens(store, monkeypatch):
    from agents.base import BaseAgent
    from security.auth import TokenPayload, bind_principal, reset_principal

    monkeypatch.setattr("agents.base.create_provider", lambda **kwargs: None)
    agent = BaseAgent(name="Sakk test")

    async def refused(tool_name, params):
        return {"error": "Permission denied: not allowed"}

    async def raises(tool_name, params):
        raise RuntimeError("boom")

    binding = bind_principal(TokenPayload("alice", "alice", ["user"], 0, 0, "t"))
    try:
        monkeypatch.setattr(agent, "_execute_tool_checked", refused)
        assert (await agent._execute_tool_safe("bash", {"command": "rm -rf /"}))["error"]
        monkeypatch.setattr(agent, "_execute_tool_checked", raises)
        with pytest.raises(RuntimeError):
            await agent._execute_tool_safe("bash", {})
    finally:
        reset_principal(binding)
    chain = store.receipts("alice")
    assert [(r["tool"], r["outcome"]) for r in reversed(chain)] == [
        ("bash", "error"),
        ("bash", "error"),
    ]


# ── the public scorecard ────────────────────────────────────────────────


def finished_run():
    return {
        "id": "run-1",
        "status": "complete",
        "created_at": 1793100000.0,
        "model": "test-model",
        "repeats": 1,
        "blocks": ["arithmetic"],
        "result": {
            "results": [{"prompt": "SECRET PROMPT", "answer": "SECRET ANSWER", "pass": True}],
            "report": {
                "blocks": {
                    "arithmetic": {"tasks": 6, "base": {"rate": 0.5}, "mizan": {"rate": 1.0}}
                },
                "index": {"base": {"score": 0.5}, "mizan": {"score": 1.0}},
                "cost": {"mizan": {"cost_usd": 0.01}},
            },
        },
    }


def test_publishing_keeps_only_aggregates_and_chains_the_report(store):
    from imtihan import scorecard

    entry = scorecard.publish(finished_run())
    published = json.dumps(scorecard.view())
    assert "SECRET" not in published and "results" not in entry["report"]
    assert entry["report_sha256"] == scorecard.report_digest(entry["report"])
    receipt = store.receipts("system")[0]
    assert receipt["kind"] == "scorecard" and receipt["report"] == entry["report_sha256"]
    with pytest.raises(ValueError):
        scorecard.publish({**finished_run(), "status": "running"})
    assert scorecard.unpublish("run-1") and scorecard.view()["latest"] is None


def test_public_routes_need_no_login_and_private_ones_do(tmp_path, monkeypatch, store):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DB_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    import api.main as main
    from imtihan import scorecard
    from security.auth import MizanAuth

    scorecard.publish(finished_run())
    auth = MizanAuth("sakk-test-signing-key-" * 4, data_dir=str(tmp_path / "users"))
    alice = auth.create_user("alice", "test-password", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    client = TestClient(main.app)

    public = client.get("/api/public/reliability")
    assert public.status_code == 200 and "SECRET" not in public.text
    assert public.json()["latest"]["run_id"] == "run-1"
    assert client.get("/api/public/reliability/run-1").json()["model"] == "test-model"
    assert client.get("/api/public/reliability/nope").status_code == 404
    assert len(client.get("/api/public/sakk").json()["public_key"]) == 43
    assert client.get("/api/sakk").status_code == 401

    headers = {"Authorization": "Bearer " + auth.create_token(alice)}
    store.record_tool(alice.id, "web_search", {"q": "Asr"}, {"ok": True})
    mine = client.get("/api/sakk", headers=headers).json()["receipts"]
    assert [r["display"] for r in mine] == ["web_search · done"]
    assert client.get("/api/sakk/verify", headers=headers).json()["ok"] is True
    export = client.get("/api/sakk/export", headers=headers)
    assert "attachment" in export.headers["content-disposition"]
    assert export.json()["format"] == "mizan-sakk/1"
    assert client.get("/api/sakk/verify/all", headers=headers).status_code == 403
    assert client.post("/api/imtihan/runs/run-1/publish", headers=headers).status_code == 403


def plain(store: Sakk, owner: str, kind: str, fields: dict, display: str = "") -> None:
    """A receipt as a version before keyed digests wrote it: words in plain text."""
    from datetime import UTC, datetime

    with sqlite3.connect(store.path) as conn:
        last = conn.execute(
            "SELECT seq, hash FROM receipts WHERE owner = ? ORDER BY seq DESC LIMIT 1", (owner,)
        ).fetchone()
        seq = last[0] + 1 if last else 1
        at = datetime.now(UTC).isoformat(timespec="milliseconds")
        body = {"v": 1, "owner": owner, "seq": seq, "at": at, "kind": kind, **fields}
        body["prev"] = last[1] if last else sakk.GENESIS
        conn.execute(
            "INSERT INTO receipts VALUES (?,?,?,?,?,?,?)",
            (owner, seq, at, kind, json.dumps(body), sakk.digest(body), display),
        )


def test_a_persons_words_reach_the_chain_only_as_keyed_digests(store):
    """A self-pause's reason, a browsed address, what a page held and the digests of what
    it showed, a connector's name, an Ollama tag: each a digest under the owner's key
    (testable against a guess only with it); the readable line sits beside the chain,
    outside the hash. MIZAN's own tool names stay as they are."""
    from security import waqf
    from tadbir import shahid

    words, page = "away at the heron lake", "https://heron.example.org/a?q=heron"
    form, text = "POST https://heron.example.org/buy", "1" * 64
    pause = {"id": "a" * 32, "scope": "own_unattended", "target": "alice", "reason": words}
    waqf._receipt("alice", "pause", pause)
    step = {"do": "goto", "ok": True, "url": page, "held": [form], "text_sha256": text}
    shahid._witness("alice", {"steps": [step]}, [form])
    store.record_tool("alice", "mcp__heronbox__lookup", {"q": 1}, {"ok": True})
    store.record_tool("alice", "web_search", {"q": 1}, {"ok": True})
    store.record(
        "alice", "system", {"action": "ollama_pull", "tag": "heron:8b"}, "pull", keyed=("tag",)
    )
    pulled, builtin, connector, browse, paused = store.receipts("alice")  # newest first
    bodies = [{k: v for k, v in r.items() if k != "display"} for r in store.receipts("alice")]
    assert "heron" not in json.dumps(bodies)
    mac = store.mac
    assert paused["reason"] == mac("alice", words) and paused["keyed"] == ["reason"]
    assert browse["url"] == mac("alice", page) and browse["held"] == mac("alice", [form])
    assert browse["approved"] == mac("alice", [form]) and browse["text_sha256"] == mac(
        "alice", text
    )
    assert browse["state_sha256"] is None  # nothing there, nothing keyed
    assert connector["tool"] == "connector"
    assert connector["named"] == mac("alice", "mcp__heronbox__lookup")
    assert builtin["tool"] == "web_search" and "named" not in builtin
    assert pulled["tag"] == mac("alice", "heron:8b")
    assert "heron" in browse["display"] and "heronbox" in connector["display"]  # for the person
    assert store.verify("alice")["ok"]


def test_closing_a_chain_takes_out_old_words_and_still_verifies(store):
    """A deleted person's chain is closed: the fields that held their words in plain text
    in receipts written before keyed digests go, with the ids and digests that would let
    the kept hash test a guess of them; every display line is cleared; the closing
    receipt counts what was taken out, and the key is retired. The chain verifies (an
    erased receipt by its links, which the next receipt and the signed head pin), online
    and offline, and marking one more receipt erased is a change it finds."""
    from security import waqf

    plain(store, "alice", "waqf", {"action": "pause", "pause": "a" * 32, "reason": "old heron"})
    plain(store, "alice", "tool", {"tool": "mcp__heronbox__x", "params": "b" * 64}, "heronbox")
    held = {"held": "d" * 32, "tool": "bash", "decision": "allow", "params_sha256": "e" * 64}
    plain(store, "alice", "held_decision", held, "bash · allowed by you")
    plain(store, "alice", "tool", {"tool": "web_search", "params": "f" * 64}, "web_search")
    pause = {"id": "c" * 32, "scope": "own_unattended", "target": "alice", "reason": "new heron"}
    waqf._receipt("alice", "pause", pause)
    store.record_tool("bob", "mcp__heronbox__x", {}, {})  # another person's chain: untouched

    assert store.close("alice") == {"erased": 3, "keys": 1}
    assert store.close("alice") == {"erased": 0, "keys": 0}  # a retry: nothing left to do

    with sqlite3.connect(store.path) as conn:
        rows = conn.execute(
            "SELECT body, display FROM receipts WHERE owner = 'alice' ORDER BY seq"
        ).fetchall()
        keys = conn.execute("SELECT COUNT(*) FROM keys WHERE owner = 'alice'").fetchone()[0]
    bodies = [json.loads(body) for body, _ in rows]
    assert all("heron" not in body + display for body, display in rows)
    assert [display for _, display in rows[:5]] == [""] * 5  # every line before the close
    assert bodies[0]["erased"] == ["pause", "reason"] and bodies[0]["action"] == "pause"
    assert bodies[1]["erased"] == ["params", "tool"]
    assert bodies[2]["erased"] == ["held", "params_sha256"] and bodies[2]["tool"] == "bash"
    assert "erased" not in bodies[3] and "erased" not in bodies[4]  # nothing of theirs
    assert [b["kind"] for b in bodies[5:]] == ["account_erased"] * 2
    assert [b["erased"] for b in bodies[5:]] == [3, 3]
    assert keys == 0 and store.receipts("bob")[0]["named"]
    found = store.verify("alice")
    assert found["ok"] and found["receipts"] == 7 and found["erased"] == 3, found

    store.sign_day()
    exported = store.export("alice")
    assert exported["digest_key"] is None  # retired, and never made again
    offline = verify_export(json.loads(json.dumps(exported)))
    assert offline["ok"] and offline["erased"] == 3 and offline["included"], offline
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM keys WHERE owner = 'alice'").fetchone()[0] == 0

    tamper(store, "alice", 4, erased=["params"])  # hide what MIZAN did as "erased"
    changed = store.verify("alice")
    assert not changed["ok"] and changed["problem"] == "more receipts erased than the chain closed"
    forged = json.loads(json.dumps(exported))
    forged["receipts"][3]["body"]["erased"] = ["params"]
    assert not verify_export(forged)["ok"]


def test_nothing_is_written_for_an_owner_whose_chain_is_closed(store, caplog):
    """A run that finishes after its owner's account was deleted writes no receipt: no row,
    no new key (the digest key was deleted on purpose), no readable address in a display
    line. The refusal is logged without a word of what it would have held."""
    import logging

    store.record_tool("zed", "web_search", {"q": 1}, {"ok": True})
    store.close("zed")

    def rows():
        with sqlite3.connect(store.path) as conn:
            return (
                conn.execute("SELECT COUNT(*) FROM receipts WHERE owner = 'zed'").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM keys WHERE owner = 'zed'").fetchone()[0],
                conn.execute(
                    "SELECT COUNT(*) FROM receipts WHERE display LIKE '%secret%'"
                ).fetchone()[0],
            )

    before = rows()
    assert before[1] == 0
    secret = "https://secret.example/late"
    with caplog.at_level(logging.DEBUG):
        store.record(
            "zed", "browse", {"do": "goto", "url": secret}, f"Shahid goto {secret}", keyed=("url",)
        )
        assert store.record_tool("zed", "web_search", {"q": secret}, {"ok": True}) is None
        sakk.record("zed", "browse", {"url": secret}, f"Shahid goto {secret}", keyed=("url",))
    assert rows() == before
    assert "secret.example" not in caplog.text and "late" not in caplog.text
    assert "chain is closed" in caplog.text
    from security.sakk import ChainClosed

    with pytest.raises(ChainClosed):
        store.append("zed", "tool", {"tool": "x"})
    with pytest.raises(ChainClosed):
        store.mac("zed", secret)  # nobody makes the key again
    assert rows() == before
    assert store.verify("zed")["ok"]
    # another person's chain is untouched, and a closed owner may be closed again (a retry)
    store.record_tool("bob", "web_search", {}, {})
    assert store.receipts("bob") and store.close("zed")["erased"] == 0


def test_a_new_checkpoint_is_signed_when_a_chain_moves(tmp_path):
    from security import sakk

    store = sakk.Sakk(str(tmp_path / "moving.db"))
    empty = store.sign_day("2026-10-27")
    assert empty["leaves"] == 0
    store.append("alice", "tool", {"tool": "web_search"}, "searched")
    moved = store.sign_day("2026-10-27")  # the same day, but alice's chain moved
    assert moved["leaves"] == 1 and moved["root"] != empty["root"]
    assert store.sign_day("2026-10-27") == moved  # nothing moved: nothing new signed
    assert [root["root"] for root in store.roots()] == [moved["root"], empty["root"]]
    proof = store.proof("alice")
    assert proof is not None and proof["root"] == moved["root"] and proof["leaf"]
    assert sakk.verify_export(store.export("alice"))["ok"]
