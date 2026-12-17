"""Search + claim-level citations (Loop 6 slice 1).

A search result becomes pinned evidence (url, retrieved_at, excerpt,
excerpt_hash computed server-side — a client-supplied hash is never
trusted), and a claim binds to evidence only when the excerpt actually
overlaps the claim's content terms.

Honesty limits, stated plainly: the binding check is a deterministic
term-overlap *heuristic* (``term-overlap-heuristic-v1``), not semantic
entailment. It can miss paraphrases and can be fooled by keyword
stuffing. That is why every result carries ``heuristic: True``, why an
unsupported claim is ``could-not-verify`` (never ``verified``), and why
supporting + contradicting excerpts yield ``contested`` with both
sides shown instead of a silent pick. The underlying search today is a
DuckDuckGo HTML scrape (``skills.builtin.web_browse``): snippets only,
no full-text fetch, rate-limited, no ranking guarantee.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from verifier.chain import content_hash
from verifier.claims import Claim, ClaimTag, EpistemicLabel, SourceRef

METHOD = "term-overlap-heuristic-v1"
# A claim binds only when most of its content terms appear in the
# excerpt; below this the honest label is unsupported.
MIN_COVERAGE = 0.6

_STOPWORDS = frozenset(
    "a an the is are was were be been in on at of to for and or it its "
    "this that with as by from has have had not no".split()
)
_NEGATIONS = frozenset("not no never false incorrect denies denied myth wrong untrue".split())
_TOKEN = re.compile(r"\w+", re.UNICODE)


def _terms(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(text.casefold()) if t not in _STOPWORDS}


@dataclass(frozen=True)
class SearchEvidence:
    """One search result pinned as evidence at retrieval time."""

    url: str
    title: str
    excerpt: str
    retrieved_at: str
    excerpt_hash: str

    @property
    def source_ref(self) -> SourceRef:
        # Edition pins the retrieval moment: a web page can change, so
        # the claim stands on the excerpt as retrieved, not the live URL.
        return SourceRef(
            kind="web",
            ref=self.url,
            edition=f"retrieved:{self.retrieved_at}",
            content_hash=self.excerpt_hash,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "excerpt": self.excerpt,
            "retrieved_at": self.retrieved_at,
            "excerpt_hash": self.excerpt_hash,
            "source_ref": self.source_ref.to_dict(),
        }


def evidence_from_result(
    result: dict[str, Any], *, retrieved_at: str | None = None
) -> SearchEvidence:
    """Pin one raw search result; the hash is always computed here."""
    url = str(result.get("url", "")).strip()
    if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
        raise ValueError(f"search result url must be http(s): {url!r}")
    excerpt = str(result.get("snippet") or result.get("excerpt") or "").strip()
    if not excerpt:
        raise ValueError("search result excerpt must be non-empty")
    return SearchEvidence(
        url=url,
        title=str(result.get("title", "")).strip(),
        excerpt=excerpt,
        retrieved_at=retrieved_at or datetime.now(UTC).isoformat(),
        excerpt_hash=content_hash(excerpt),
    )


def _stance(claim_terms: set[str], item: SearchEvidence) -> dict[str, Any]:
    excerpt_terms = _terms(item.excerpt)
    matched = sorted(claim_terms & excerpt_terms)
    coverage = len(matched) / len(claim_terms) if claim_terms else 0.0
    # Negation is read from the raw excerpt tokens (stopword removal
    # would drop "not"/"no" before we could see them).
    raw_terms = set(_TOKEN.findall(item.excerpt.casefold()))
    if coverage >= MIN_COVERAGE and raw_terms & _NEGATIONS:
        stance = "contradicts"
    elif coverage >= MIN_COVERAGE:
        stance = "supports"
    else:
        stance = "neutral"
    return {
        **item.to_dict(),
        "stance": stance,
        "matched_terms": matched,
        "coverage": round(coverage, 4),
    }


def assess_claim(
    claim_text: str,
    evidence: list[SearchEvidence],
    *,
    generator_actor_id: str,
) -> dict[str, Any]:
    """Bind one claim to evidence; never verified without real overlap."""
    claim_terms = _terms(claim_text)
    assessed = [_stance(claim_terms, item) for item in evidence]
    supporting = [e for e in assessed if e["stance"] == "supports"]
    contradicting = [e for e in assessed if e["stance"] == "contradicts"]
    disagreement = bool(supporting and contradicting)
    if disagreement:
        label, tag = "contested", ClaimTag.COULD_NOT_VERIFY
        bound = supporting + contradicting
    elif supporting:
        label, tag = "supported", ClaimTag.VERIFIED
        bound = supporting
    else:
        label, tag = "unsupported", ClaimTag.COULD_NOT_VERIFY
        bound = []
    by_url = {item.url: item for item in evidence}
    claim = Claim(
        text=claim_text,
        tag=tag,
        epistemic_label=EpistemicLabel.OBSERVATION,
        source_refs=tuple(by_url[e["url"]].source_ref for e in bound),
        generator_actor_id=generator_actor_id,
    )
    return {
        "label": label,
        "disagreement": disagreement,
        "method": METHOD,
        "heuristic": True,
        "claim": claim.to_dict(),
        "evidence": assessed,
    }


def bind_claims(
    query: str,
    claim_texts: list[str],
    results: list[dict[str, Any]],
    *,
    retrieved_at: str | None = None,
    generator_actor_id: str = "search-citations",
) -> dict[str, Any]:
    """Pin every result once, then assess each claim against the set.

    Results that cannot be pinned (bad URL, empty excerpt) are dropped
    and counted, never silently turned into evidence.
    """
    stamp = retrieved_at or datetime.now(UTC).isoformat()
    evidence: list[SearchEvidence] = []
    dropped = 0
    for result in results:
        try:
            evidence.append(evidence_from_result(result, retrieved_at=stamp))
        except ValueError:
            dropped += 1
    return {
        "query": query,
        "retrieved_at": stamp,
        "method": METHOD,
        "heuristic": True,
        "dropped_results": dropped,
        "evidence": [item.to_dict() for item in evidence],
        "claims": [
            assess_claim(text, evidence, generator_actor_id=generator_actor_id)
            for text in claim_texts
        ],
    }
