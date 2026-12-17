"""Claim-layer model (Loop 2 slice 1).

Every claim the verifier touches carries three things, always:

- an honesty tag — ``verified`` / ``from-earlier`` / ``could-not-verify``
  (the house claim-grading rule; the verifier spec defines no L0–L3
  ladder, so the tags are the ladder),
- source refs — where the claim's support lives, with edition/version
  so provenance can be pinned (spec §3.1 ``provenance``),
- an epistemic label — which strand of knowledge the claim rests on
  (Mizan protocol: observation / reason / verified transmission /
  intuition / private inspiration). Strands are never conflated: a
  private-inspiration claim cannot silently wear a verified tag
  without sources, because the tag rules below require them.

Claims are immutable and content-addressed: ``claim_id`` is the hash of
the canonical claim dict, so two identical claims are the same claim
and any edit is a different claim.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import Any

from verifier.chain import content_hash, is_valid_content_hash


def normalize_actor_id(value: str) -> str:
    """Canonical actor id: stripped + casefolded, invisible chars rejected.

    Self-grading compares normalized ids, so ``Alice`` / `` alice `` /
    ``alice\\n`` are the same actor (Lane G bypass). Zero-width and other
    format/control characters are rejected outright rather than stripped,
    so an id cannot smuggle invisible distinctions.
    """
    if not isinstance(value, str):
        raise ValueError("actor id must be a string")
    for char in value:
        if unicodedata.category(char) in ("Cf", "Cc") and char not in "\t\n\r":
            raise ValueError(f"actor id contains invisible/control character U+{ord(char):04X}")
    normalized = value.strip().casefold()
    if not normalized:
        raise ValueError("actor id must be non-empty")
    if any(char.isspace() for char in normalized):
        raise ValueError("actor id must not contain whitespace")
    return normalized


class ClaimTag(Enum):
    VERIFIED = "verified"
    FROM_EARLIER = "from-earlier"
    COULD_NOT_VERIFY = "could-not-verify"


class EpistemicLabel(Enum):
    OBSERVATION = "observation"
    REASON = "reason"
    VERIFIED_TRANSMISSION = "verified-transmission"
    INTUITION = "intuition"
    PRIVATE_INSPIRATION = "private-inspiration"


@dataclass(frozen=True)
class SourceRef:
    """A pinned pointer to evidence: kind + ref + edition/version."""

    kind: str  # quran | hadith | lexicon | rule | document | ...
    ref: str  # e.g. "2:255", a hadith collection+number, a rule id
    edition: str = ""  # corpus/rule-pack edition; empty = unpinned
    # Spec §3.1 provenance hash: content hash of the pinned excerpt.
    # Empty = unpinned; a verified/from-earlier claim may not carry one.
    content_hash: str = ""

    def __post_init__(self) -> None:
        if not self.kind.strip() or not self.ref.strip():
            raise ValueError("SourceRef kind and ref must be non-empty")
        if self.content_hash and not is_valid_content_hash(self.content_hash):
            raise ValueError("SourceRef content_hash must be sha256:<64 lowercase hex>")

    @property
    def is_pinned(self) -> bool:
        return bool(self.edition.strip()) and is_valid_content_hash(self.content_hash)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "ref": self.ref,
            "edition": self.edition,
            "hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SourceRef:
        return cls(
            kind=data["kind"],
            ref=data["ref"],
            edition=data.get("edition", ""),
            content_hash=data.get("hash", data.get("content_hash", "")),
        )


@dataclass(frozen=True)
class Claim:
    text: str
    tag: ClaimTag
    epistemic_label: EpistemicLabel
    source_refs: tuple[SourceRef, ...]
    generator_actor_id: str

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise ValueError("claim text must be non-empty")
        object.__setattr__(self, "generator_actor_id", normalize_actor_id(self.generator_actor_id))
        # Strands are never conflated: intuition / private inspiration can
        # be reported honestly, but never wear a verified tag.
        if self.tag is ClaimTag.VERIFIED and self.epistemic_label in (
            EpistemicLabel.INTUITION,
            EpistemicLabel.PRIVATE_INSPIRATION,
        ):
            raise ValueError(
                f"epistemic label {self.epistemic_label.value!r} cannot wear a verified tag"
            )
        # The honesty rule, enforced in code: a claim may only wear a
        # verified/from-earlier tag if it points at pinned sources
        # (edition + content hash, spec §3.1). could-not-verify is the
        # honest null and needs none.
        if self.tag is not ClaimTag.COULD_NOT_VERIFY:
            if not self.source_refs:
                raise ValueError(f"claim tagged {self.tag.value!r} requires source_refs")
            for ref in self.source_refs:
                if not ref.edition.strip():
                    raise ValueError(
                        f"claim tagged {self.tag.value!r} requires pinned source_refs with edition"
                    )
                if not is_valid_content_hash(ref.content_hash):
                    raise ValueError(
                        f"claim tagged {self.tag.value!r} requires pinned "
                        "source_refs with content_hash"
                    )

    @property
    def claim_id(self) -> str:
        return str(content_hash(self.to_dict()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "tag": self.tag.value,
            "epistemic_label": self.epistemic_label.value,
            "source_refs": [ref.to_dict() for ref in self.source_refs],
            "generator_actor_id": self.generator_actor_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Claim:
        return cls(
            text=data["text"],
            tag=ClaimTag(data["tag"]),
            epistemic_label=EpistemicLabel(data["epistemic_label"]),
            source_refs=tuple(SourceRef.from_dict(ref) for ref in data["source_refs"]),
            generator_actor_id=data["generator_actor_id"],
        )
