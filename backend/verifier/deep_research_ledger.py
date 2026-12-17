"""Deep research evidence ledger (Loop 9 slice 1).

Smallest integration layer over what already exists: the deep-research
team (``agents.research``: angles, cost cap) proposes the plan, search
results are pinned by ``verifier.search_citations``, claims bind there,
and every step lands as a hash-chained checkpoint in
``verifier.store``. This module adds the ledger discipline only:

- plan checkpoint first, with budget + explicit counter-evidence query;
- one evidence checkpoint per accepted source (pinned ref + hash);
- a counter-evidence search step (disconfirming query, always run
  unless the budget already stopped the run);
- claims bound to evidence (unsupported = could-not-verify,
  support + contradiction = contested) and persisted as claims;
- budget cap on sources and estimated cost: stopping is graceful and
  the partial report is labelled incomplete, never silently complete;
- final bundle checkpoint; the bundle chain-verifies from the store.

Honesty limits: cost is an *estimate* from caller-supplied per-search /
per-source rates, not settled spend (that is Iqtisad's job in the live
path). Claim binding inherits the term-overlap heuristic limits of
``search_citations``. Search and planning are injected callables, so
this layer is deterministic and testable with mocks; wiring it into
the live chat turn is a later slice.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from verifier.claims import Claim
from verifier.search_citations import SearchEvidence, assess_claim, evidence_from_result
from verifier.store import VerifierStore

SearchFn = Callable[[str], list[dict[str, Any]]]


@dataclass(frozen=True)
class ResearchBudget:
    """Hard caps for one ledger run; estimates, labelled as such."""

    max_sources: int
    max_cost_usd: float
    cost_per_search_usd: float = 0.01
    cost_per_source_usd: float = 0.005

    def __post_init__(self) -> None:
        if self.max_sources < 0 or self.max_cost_usd < 0:
            raise ValueError("budget caps must be non-negative")
        if self.cost_per_search_usd < 0 or self.cost_per_source_usd < 0:
            raise ValueError("budget rates must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_sources": self.max_sources,
            "max_cost_usd": self.max_cost_usd,
            "cost_per_search_usd": self.cost_per_search_usd,
            "cost_per_source_usd": self.cost_per_source_usd,
            "cost_is_estimate": True,
        }


def counter_query(question: str) -> str:
    """Explicit disconfirming query — counter-evidence is searched, not hoped for."""
    return f"{question} counter-evidence criticism disconfirming contrary evidence"


def run_deep_research_ledger(
    store: VerifierStore,
    *,
    run_id: str,
    owner_id: str,
    question: str,
    plan: dict[str, Any],
    search: SearchFn,
    budget: ResearchBudget,
    generator_actor_id: str = "deep-research-ledger",
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Run one ledgered deep-research pass and return the report bundle."""
    if not question.strip():
        raise ValueError("deep research needs a question")
    angles = [str(a).strip() for a in plan.get("angles") or [] if str(a).strip()]
    if not angles:
        angles = [question]
    claim_texts = [str(c).strip() for c in plan.get("claims") or [] if str(c).strip()]
    stamp = retrieved_at or datetime.now(UTC).isoformat()
    c_query = counter_query(question)

    store.append_checkpoint(
        run_id,
        "research-plan",
        {
            "question": question,
            "effort": str(plan.get("effort") or "deep"),
            "angles": angles,
            "claims": claim_texts,
            "budget": budget.to_dict(),
            "counter_query": c_query,
        },
        owner_id=owner_id,
        namespace="root/research",
    )

    evidence: list[SearchEvidence] = []
    seen: set[str] = set()
    estimated = 0.0
    dropped = 0
    stopped_reason: str | None = None
    failures: list[str] = []

    def collect(query: str, *, angle: str, counter: bool) -> None:
        nonlocal estimated, dropped, stopped_reason
        if stopped_reason is not None:
            return
        if estimated + budget.cost_per_search_usd > budget.max_cost_usd:
            stopped_reason = "max_cost"
            return
        estimated += budget.cost_per_search_usd
        try:
            results = search(query)
        except Exception as exc:  # noqa: BLE001 - a failed search is recorded, not fatal
            failures.append(f"{angle}: {type(exc).__name__}: {exc}"[:300])
            store.append_checkpoint(
                run_id,
                "research-search-failed",
                {"angle": angle, "query": query, "counter": counter, "error": failures[-1]},
                owner_id=owner_id,
                namespace="root/research",
            )
            return
        if counter:
            store.append_checkpoint(
                run_id,
                "research-counter-search",
                {"query": query, "results": len(results)},
                owner_id=owner_id,
                namespace="root/research",
            )
        for result in results:
            if len(evidence) >= budget.max_sources:
                stopped_reason = "max_sources"
                return
            if estimated + budget.cost_per_source_usd > budget.max_cost_usd:
                stopped_reason = "max_cost"
                return
            try:
                item = evidence_from_result(result, retrieved_at=stamp)
            except ValueError:
                dropped += 1
                continue
            if item.excerpt_hash in seen:
                continue
            seen.add(item.excerpt_hash)
            estimated += budget.cost_per_source_usd
            evidence.append(item)
            store.append_checkpoint(
                run_id,
                "research-evidence",
                {
                    "angle": angle,
                    "query": query,
                    "counter": counter,
                    "evidence": item.to_dict(),
                },
                owner_id=owner_id,
                namespace="root/research",
            )

    for angle in angles:
        collect(angle, angle=angle, counter=False)
        if stopped_reason is not None:
            break
    if stopped_reason is None:
        collect(c_query, angle="counter-evidence", counter=True)

    claims: list[dict[str, Any]] = []
    for text in claim_texts:
        assessed = assess_claim(text, evidence, generator_actor_id=generator_actor_id)
        claim = Claim.from_dict(assessed["claim"])
        claim_id = store.record_claim(run_id, claim, owner_id=owner_id)
        store.append_checkpoint(
            run_id,
            "research-claim",
            {
                "claim_id": claim_id,
                "label": assessed["label"],
                "disagreement": assessed["disagreement"],
                "method": assessed["method"],
                "heuristic": True,
                "claim": assessed["claim"],
            },
            owner_id=owner_id,
            namespace="root/research",
        )
        claims.append({**assessed, "claim_id": claim_id})

    incomplete = stopped_reason is not None or bool(failures)
    store.append_checkpoint(
        run_id,
        "research-bundle",
        {
            "complete": not incomplete,
            "incomplete": incomplete,
            "stopped_reason": stopped_reason,
            "failures": failures,
            "sources_used": len(evidence),
            "dropped_results": dropped,
            "estimated_cost_usd": round(estimated, 6),
            "claim_labels": [c["label"] for c in claims],
        },
        owner_id=owner_id,
        namespace="root/research",
    )
    log = store.load_log(run_id)  # verifies chain on load
    verification = log.verify()
    return {
        "run_id": run_id,
        "question": question,
        "complete": not incomplete,
        "incomplete": incomplete,
        "stopped_reason": stopped_reason,
        "failures": failures,
        "sources_used": len(evidence),
        "dropped_results": dropped,
        "estimated_cost_usd": round(estimated, 6),
        "counter_query": c_query,
        "evidence": [item.to_dict() for item in evidence],
        "claims": claims,
        "chain": {"ok": verification.ok, "checked": verification.checked},
        "bundle": log.to_dict(),
    }
