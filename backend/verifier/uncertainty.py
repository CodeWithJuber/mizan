"""Honest uncertainty as a first-class state (Loop 14 slice 1, Lane B gap 4).

An answer's uncertainty is reported as counts per honesty tag —
verified / from-earlier / could-not-verify / contested — plus, for
every unresolved claim, what evidence would change the verdict. It
never collapses to a single confidence percentage: a fluent number
would hide exactly the disagreement and missing evidence the user
needs to see (disagreement is shown, not averaged away).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

_TAGS = ("verified", "from-earlier", "could-not-verify", "contested")

_NEEDED = {
    "could-not-verify": (
        "pinned evidence (source + edition + content hash) that supports or refutes this claim"
    ),
    "contested": (
        "an independent pinned source resolving the conflict between the "
        "supporting and contradicting evidence (disagreement shown, not averaged)"
    ),
    "from-earlier": "a fresh pinned source confirming this still holds now",
}


def _claim_dict(item: Any) -> tuple[dict[str, Any], str]:
    """Accept flat claim dicts and assess_claim-style {label, claim} rows."""
    if not isinstance(item, dict):
        return {}, ""
    label = str(item.get("label") or "")
    claim = item.get("claim")
    if isinstance(claim, dict):
        return claim, label
    return item, label


def summarize_uncertainty(items: Iterable[Any]) -> dict[str, Any]:
    """Tag counts + what-would-change-my-mind. No confidence number, ever."""
    counts = {tag: 0 for tag in _TAGS}
    claims: list[dict[str, Any]] = []
    changers: list[dict[str, Any]] = []
    for item in items:
        claim, label = _claim_dict(item)
        text = str(claim.get("text") or "")
        tag = str(claim.get("tag") or "could-not-verify")
        # Contested is its own state: counted once, not also as
        # could-not-verify, so the counts sum to the claim total.
        state = "contested" if label == "contested" else tag
        if state not in counts:
            state = "could-not-verify"
        counts[state] += 1
        needed = _NEEDED.get(state)
        claims.append(
            {
                "text": text,
                "tag": tag,
                "state": state,
                "what_would_change_my_mind": needed,
            }
        )
        if needed:
            changers.append({"claim_text": text, "state": state, "needed": needed})
    total = sum(counts.values())
    if total == 0:
        state = "no-claims"
    elif counts["contested"]:
        state = "contested"
    elif counts["could-not-verify"]:
        state = "unverified-present"
    elif counts["from-earlier"]:
        state = "from-earlier-present"
    else:
        state = "verified"
    return {
        "counts": counts,
        "total": total,
        "state": state,
        "claims": claims,
        "what_would_change_my_mind": changers,
    }
