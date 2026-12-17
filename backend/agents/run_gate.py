"""Harness run gate: per-class permissions + checkpointed agent runs.

Loop 8 slice 1, the smallest integration layer over what exists:
``security.approvals`` already classifies tools and holds unattended
actions; ``verifier.chain`` already provides the tamper-evident
checkpoint log. This module adds the typed surface Claude Code /
Hermes-class harnesses expose and Mizan lacked in one place:

- Permission modes Ask/Auto/Deny **per tool class**
  (read/edit/execute/external/destructive), default Ask for anything
  that changes state, destructive and external included.
- Hermes hard stop: an **unattended** run can never merge, push or
  send (external/destructive), even under Auto — the call is held for
  a person, never silently run and never silently dropped.
- Every plan, approval request, typed approval decision, tool call
  and tool result is a checkpoint in the verifier hash-chain, so a
  crashed run resumes from its exported bundle without repeating
  completed tool calls (idempotency keys).
- A skills registry view (source/licence/full hash) where an
  unsigned/unknown skill defaults to Ask.

Not wired into the live executor yet (slice 2): ``RunGate.execute``
takes the executor as a callable so the gate can be proven with mock
tools before it touches ``agents/base.py``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from security.approvals import SENT_OUT, always_ask_tools, tool_category
from verifier.chain import CheckpointLog

TOOL_CLASSES = ("read", "edit", "execute", "external", "destructive")
MODES = ("ask", "auto", "deny")

# Actions that speak/act outside Mizan whatever the tool is called.
_EXTERNAL_ACTIONS = frozenset({"push", "merge", "publish", "deploy", "send", "post"})
_DESTRUCTIVE_ACTIONS = frozenset({"delete", "remove", "drop", "destroy", "purge", "wipe"})
_DESTRUCTIVE_WORDS = ("delete", "remove", "drop_", "destroy", "purge", "wipe")

DEFAULT_MODES: dict[str, str] = {
    "read": "auto",
    "edit": "ask",
    "execute": "ask",
    "external": "ask",
    "destructive": "ask",
}


def classify_tool(tool_name: str, params: Mapping[str, Any] | None = None) -> str:
    """The permission class of one call. The action decides for action
    tools (``workspace_git push`` is external, ``status`` is read);
    outward-facing and destructive shapes win over the base category."""
    params = params or {}
    action = str(params.get("action") or "").strip().lower()
    if action in _DESTRUCTIVE_ACTIONS or any(w in tool_name for w in _DESTRUCTIVE_WORDS):
        return "destructive"
    if action in _EXTERNAL_ACTIONS or tool_name in always_ask_tools() or tool_name in SENT_OUT:
        return "external"
    return str(tool_category(tool_name, params=dict(params)))


@dataclass(frozen=True)
class PermissionDecision:
    tool: str
    tool_class: str
    mode: str  # the effective mode after the unattended hard stop
    allowed_now: bool
    needs_approval: bool
    blocked: bool
    reason: str


@dataclass(frozen=True)
class PermissionPolicy:
    """Ask/Auto/Deny per tool class; unset classes keep the defaults."""

    modes: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for tool_class, mode in self.modes.items():
            if tool_class not in TOOL_CLASSES:
                raise ValueError(f"unknown tool class: {tool_class!r}")
            if mode not in MODES:
                raise ValueError(f"unknown permission mode for {tool_class}: {mode!r}")

    def mode_for(self, tool_class: str) -> str:
        return self.modes.get(tool_class, DEFAULT_MODES[tool_class])

    def decide(
        self,
        tool_name: str,
        params: Mapping[str, Any] | None = None,
        *,
        attended: bool,
    ) -> PermissionDecision:
        tool_class = classify_tool(tool_name, params)
        mode = self.mode_for(tool_class)
        if mode == "deny":
            return PermissionDecision(
                tool_name,
                tool_class,
                mode,
                False,
                False,
                True,
                f"{tool_class} tools are denied by policy",
            )
        if not attended and tool_class in ("external", "destructive"):
            # Hermes pattern: nobody watching => never merge/push/send,
            # whatever the mode says. Held for a person, not refused.
            return PermissionDecision(
                tool_name,
                tool_class,
                "ask",
                False,
                True,
                False,
                f"unattended run cannot {tool_class} without a person",
            )
        if mode == "auto":
            return PermissionDecision(
                tool_name,
                tool_class,
                mode,
                True,
                False,
                False,
                f"{tool_class} tools run automatically",
            )
        return PermissionDecision(
            tool_name,
            tool_class,
            mode,
            False,
            True,
            False,
            f"{tool_class} tools ask first",
        )


@dataclass(frozen=True)
class ApprovalDecision:
    """A person's typed decision on one held call (recorded verbatim)."""

    decision: str  # "allow" | "deny"
    actor: str
    reason: str = ""

    def __post_init__(self) -> None:
        if self.decision not in ("allow", "deny"):
            raise ValueError(f"approval decision must be allow/deny, got {self.decision!r}")
        if not self.actor.strip():
            raise ValueError("approval actor must be non-empty")


@dataclass(frozen=True)
class StepResult:
    status: str  # completed | cached | held | denied
    tool: str
    idempotency_key: str
    result: Any = None
    decision: PermissionDecision | None = None


Executor = Callable[[str, dict[str, Any]], Any]


@dataclass
class RunGate:
    """One agent run: permission decisions + hash-chained checkpoints."""

    run_id: str
    attended: bool = True
    policy: PermissionPolicy = field(default_factory=PermissionPolicy)
    log: CheckpointLog = field(init=False)
    _completed: dict[str, Any] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.log = CheckpointLog(run_id=self.run_id)

    @classmethod
    def resume(
        cls,
        bundle: Mapping[str, Any],
        *,
        attended: bool,
        policy: PermissionPolicy | None = None,
    ) -> RunGate:
        """Rebuild a gate from an exported bundle (chain verified first).

        Completed idempotency keys and their results are recovered from
        ``tool_result`` checkpoints, so re-running the same step list
        after a crash skips finished calls instead of repeating them.
        """
        log = CheckpointLog.from_dict(dict(bundle))  # raises if tampered
        gate = cls(run_id=log.run_id, attended=attended, policy=policy or PermissionPolicy())
        gate.log = log
        for checkpoint in log.checkpoints:
            if checkpoint.step_kind == "tool_result":
                gate._completed[checkpoint.payload["idempotency_key"]] = checkpoint.payload[
                    "result"
                ]
        return gate

    def export(self) -> dict[str, Any]:
        return dict(self.log.to_dict())

    def plan(self, steps: Sequence[str]) -> None:
        self.log.append("plan", {"steps": list(steps), "attended": self.attended})

    def execute(
        self,
        tool_name: str,
        params: Mapping[str, Any],
        executor: Executor,
        *,
        idempotency_key: str,
        approval: ApprovalDecision | None = None,
    ) -> StepResult:
        if idempotency_key in self._completed:
            return StepResult(
                "cached", tool_name, idempotency_key, result=self._completed[idempotency_key]
            )
        decision = self.policy.decide(tool_name, params, attended=self.attended)
        if decision.blocked:
            self.log.append(
                "tool_denied",
                {
                    "tool": tool_name,
                    "tool_class": decision.tool_class,
                    "idempotency_key": idempotency_key,
                    "reason": decision.reason,
                },
            )
            return StepResult("denied", tool_name, idempotency_key, decision=decision)
        if decision.needs_approval:
            if approval is None:
                self.log.append(
                    "approval_requested",
                    {
                        "tool": tool_name,
                        "tool_class": decision.tool_class,
                        "params": dict(params),
                        "idempotency_key": idempotency_key,
                        "reason": decision.reason,
                    },
                )
                return StepResult("held", tool_name, idempotency_key, decision=decision)
            self.log.append(
                "approval",
                {
                    "tool": tool_name,
                    "tool_class": decision.tool_class,
                    "idempotency_key": idempotency_key,
                    "decision": approval.decision,
                    "actor": approval.actor,
                    "reason": approval.reason,
                },
            )
            if approval.decision == "deny":
                self.log.append(
                    "tool_denied",
                    {
                        "tool": tool_name,
                        "tool_class": decision.tool_class,
                        "idempotency_key": idempotency_key,
                        "reason": f"denied by {approval.actor}",
                    },
                )
                return StepResult("denied", tool_name, idempotency_key, decision=decision)
        self.log.append(
            "tool_call",
            {
                "tool": tool_name,
                "tool_class": decision.tool_class,
                "params": dict(params),
                "idempotency_key": idempotency_key,
            },
        )
        # If the executor raises (crash), the tool_call checkpoint stands
        # with no tool_result: resume retries this step, and only this one.
        result = executor(tool_name, dict(params))
        self.log.append(
            "tool_result",
            {"tool": tool_name, "idempotency_key": idempotency_key, "result": result},
        )
        self._completed[idempotency_key] = result
        return StepResult("completed", tool_name, idempotency_key, result=result, decision=decision)

    def run_steps(
        self,
        steps: Iterable[tuple[str, Mapping[str, Any], str]],
        executor: Executor,
        *,
        approvals: Mapping[str, ApprovalDecision] | None = None,
    ) -> list[StepResult]:
        approvals = approvals or {}
        return [
            self.execute(tool, params, executor, idempotency_key=key, approval=approvals.get(key))
            for tool, params, key in steps
        ]


def skill_registry(
    skills: Iterable[Any], *, trusted: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """Registry view over discovered skills: source, licence, full hash.

    Signed = bundled with Mizan, or pinned by the user's trust store to
    the exact current content digest. Anything else is unknown/unsigned
    and defaults to Ask — a skill is instructions, so it never earns
    silent Auto by merely existing on disk.
    """
    trusted = trusted or {}
    entries = []
    for skill in skills:
        signed = skill.scope == "bundled" or trusted.get(skill.name) == skill.digest
        entries.append(
            {
                "name": skill.name,
                "source": f"{skill.scope}:{skill.directory}",
                "licence": skill.license or None,
                "hash": "sha256:" + hashlib.sha256(skill.body.encode("utf-8")).hexdigest(),
                "signed": signed,
                "permission": "auto" if signed else "ask",
            }
        )
    return entries


def installed_skill_registry(user_id: str, workspace_id: str | None = None) -> list[dict[str, Any]]:
    """Registry over every installed skill (bundled + user + project)."""
    from agent_skills import loader

    return skill_registry(
        loader.all_skills(user_id, workspace_id), trusted=loader.trusted_skills(user_id)
    )
