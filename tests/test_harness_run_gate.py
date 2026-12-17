"""Loop 8 slice 1: harness permissions, checkpoints, skills registry.

Acceptance (written before code):
1. Ask/Auto/Deny per tool class; destructive/external default Ask;
   an unattended run can never merge/push/send, even under Auto.
2. Typed approval decisions land in the verifier hash-chain; a run
   resumes after a simulated crash without repeating completed calls.
3. Skills registry lists source/licence/hash; unsigned = Ask.
"""

import pytest

from agent_skills.loader import AgentSkill
from agents.run_gate import (
    ApprovalDecision,
    PermissionPolicy,
    RunGate,
    classify_tool,
    skill_registry,
)


def test_classify_tool_classes():
    assert classify_tool("workspace_read", {"path": "a.py"}) == "read"
    assert classify_tool("workspace_edit", {"path": "a.py"}) == "edit"
    assert classify_tool("workspace_run", {"command": "ls"}) == "execute"
    assert classify_tool("workspace_git", {"action": "push"}) == "external"
    assert classify_tool("workspace_git", {"action": "merge"}) == "external"
    assert classify_tool("send_sms", {"to": "x"}) == "external"
    assert classify_tool("workspace_pull_request", {}) == "external"
    assert classify_tool("delete_file", {"path": "a.py"}) == "destructive"
    assert classify_tool("workspace_git", {"action": "status"}) == "read"


def test_default_policy_asks_for_destructive_and_external():
    policy = PermissionPolicy()
    for tool, params in [
        ("delete_file", {"path": "a"}),
        ("send_sms", {}),
        ("workspace_run", {"command": "ls"}),
    ]:
        decision = policy.decide(tool, params, attended=True)
        assert decision.mode == "ask" and decision.needs_approval
        assert not decision.allowed_now
    read = policy.decide("workspace_read", {"path": "a"}, attended=True)
    assert read.mode == "auto" and read.allowed_now


def test_per_class_modes_auto_and_deny():
    policy = PermissionPolicy(modes={"edit": "auto", "execute": "deny"})
    assert policy.decide("workspace_edit", {"path": "a"}, attended=True).allowed_now
    denied = policy.decide("workspace_run", {"command": "ls"}, attended=True)
    assert denied.mode == "deny" and denied.blocked and not denied.needs_approval
    with pytest.raises(ValueError):
        PermissionPolicy(modes={"edit": "sometimes"})


@pytest.mark.parametrize(
    ("tool", "params"),
    [
        ("workspace_git", {"action": "push"}),
        ("workspace_git", {"action": "merge"}),
        ("workspace_pull_request", {}),
        ("send_sms", {}),
        ("place_call", {}),
        ("delete_file", {"path": "a"}),
    ],
)
def test_unattended_never_merges_pushes_or_sends_even_under_auto(tool, params):
    policy = PermissionPolicy(
        modes={cls: "auto" for cls in ("read", "edit", "execute", "external", "destructive")}
    )
    decision = policy.decide(tool, params, attended=False)
    assert not decision.allowed_now
    assert decision.needs_approval  # held for a person, Hermes pattern
    # Attended + Auto may proceed: the hard stop is about nobody watching.
    assert policy.decide(tool, params, attended=True).allowed_now


def _gate(attended=True, policy=None):
    return RunGate(run_id="run-1", attended=attended, policy=policy or PermissionPolicy())


def test_typed_approval_recorded_as_checkpoint_and_chain_verifies():
    gate = _gate()
    gate.plan(["edit a.py"])
    calls = []
    held = gate.execute(
        "workspace_edit",
        {"path": "a.py"},
        lambda tool, params: calls.append(tool) or {"ok": True},
        idempotency_key="step-1",
    )
    assert held.status == "held" and calls == []
    done = gate.execute(
        "workspace_edit",
        {"path": "a.py"},
        lambda tool, params: calls.append(tool) or {"ok": True},
        idempotency_key="step-1",
        approval=ApprovalDecision(decision="allow", actor="juber", reason="reviewed"),
    )
    assert done.status == "completed" and calls == ["workspace_edit"]
    kinds = [cp.step_kind for cp in gate.log.checkpoints]
    assert kinds == ["plan", "approval_requested", "approval", "tool_call", "tool_result"]
    approval = gate.log.checkpoints[2].payload
    assert approval["decision"] == "allow" and approval["actor"] == "juber"
    assert approval["tool"] == "workspace_edit" and approval["tool_class"] == "edit"
    assert gate.log.verify().ok


def test_approval_deny_blocks_and_is_checkpointed():
    gate = _gate()
    result = gate.execute(
        "send_sms",
        {"to": "x"},
        lambda tool, params: {"sent": True},
        idempotency_key="sms-1",
        approval=ApprovalDecision(decision="deny", actor="juber"),
    )
    assert result.status == "denied"
    assert [cp.step_kind for cp in gate.log.checkpoints] == ["approval", "tool_denied"]
    assert gate.log.verify().ok


def test_resume_after_crash_does_not_repeat_completed_calls():
    calls = []

    def executor(tool, params):
        calls.append(params["path"])
        if params["path"] == "b.py" and calls.count("b.py") == 1:
            raise RuntimeError("simulated crash")
        return {"path": params["path"]}

    policy = PermissionPolicy(modes={"edit": "auto"})
    gate = _gate(policy=policy)
    gate.plan(["edit a", "edit b"])
    steps = [
        ("workspace_edit", {"path": "a.py"}, "step-a"),
        ("workspace_edit", {"path": "b.py"}, "step-b"),
    ]
    with pytest.raises(RuntimeError):
        gate.run_steps(steps, executor)
    assert calls == ["a.py", "b.py"]

    resumed = RunGate.resume(gate.export(), attended=True, policy=policy)
    results = resumed.run_steps(steps, executor)
    # a.py served from the checkpoint, b.py retried once: no repeat of a.
    assert calls == ["a.py", "b.py", "b.py"]
    assert [r.status for r in results] == ["cached", "completed"]
    assert results[0].result == {"path": "a.py"}
    assert resumed.log.verify().ok
    kinds = [cp.step_kind for cp in resumed.log.checkpoints]
    assert kinds.count("tool_result") == 2


def test_resume_rejects_tampered_bundle():
    gate = _gate(policy=PermissionPolicy(modes={"edit": "auto"}))
    gate.execute(
        "workspace_edit", {"path": "a.py"}, lambda t, p: {"ok": True}, idempotency_key="s1"
    )
    bundle = gate.export()
    bundle["checkpoints"][0]["payload"]["tool"] = "send_sms"
    with pytest.raises(ValueError):
        RunGate.resume(bundle, attended=True)


def _skill(name, scope, license_="MIT", body="do the thing"):
    return AgentSkill(
        name=name,
        description="d",
        scope=scope,
        body=body,
        directory=f"/skills/{name}",
        license=license_,
    )


def test_skills_registry_source_licence_hash_and_unsigned_asks():
    bundled = _skill("bundled-one", "bundled")
    user = _skill("user-one", "user", license_="")
    trusted = _skill("trusted-one", "user")
    entries = {
        e["name"]: e
        for e in skill_registry([bundled, user, trusted], trusted={trusted.name: trusted.digest})
    }
    assert entries["bundled-one"]["source"] == "bundled:/skills/bundled-one"
    assert entries["bundled-one"]["licence"] == "MIT"
    assert entries["bundled-one"]["hash"].startswith("sha256:")
    assert len(entries["bundled-one"]["hash"]) == len("sha256:") + 64
    assert entries["bundled-one"]["permission"] == "auto"
    assert entries["trusted-one"]["permission"] == "auto"
    # Unknown/unsigned (and no licence declared): Ask, never silent Auto.
    assert entries["user-one"]["permission"] == "ask"
    assert entries["user-one"]["signed"] is False
    # A trusted pin that no longer matches the content falls back to Ask.
    changed = _skill("trusted-one", "user", body="changed body")
    entry = skill_registry([changed], trusted={trusted.name: trusted.digest})[0]
    assert entry["permission"] == "ask"
