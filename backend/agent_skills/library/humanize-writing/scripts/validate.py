#!/usr/bin/env python3
"""The four humanize gates, counted: python validate.py original.txt rewrite.txt

Prints JSON {"passed": bool, "gates": {...}}. Standard library only, so it runs in the
project sandbox. It reads the banned phrases from taboo-phrases.md beside it (or in
references/ next to it); copy that file into the project with this script.
MIZAN's Nazm runs the same gates in tadbir/nazm.py (humanize_gates).
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
NUMBER = re.compile(r"\d+(?:[.,:/-]\d+)*%?")
# A capitalised word not at the start of a clause (after . ! ? : ; or a line start).
NAME = re.compile(r"(?<![.!?:;]\s)(?<!^)\b[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)*", re.MULTILINE)
STOP = {
    "this", "that", "with", "from", "have", "were", "they", "their", "there", "which",
    "would", "could", "should", "about", "into", "than", "then", "them", "these", "those",
    "been", "being", "will", "your", "what", "when", "where", "while", "also", "just",
}  # fmt: skip
RHYTHM_RANGE = (8, 25)
RHYTHM_SHARE = 0.6
RHYTHM_SPREAD = 4.0
DRIFT_KEEP = 0.35


def phrases(path: Path | None = None) -> list[str]:
    """The banned phrases: each "- phrase" line of taboo-phrases.md."""
    here = Path(__file__).resolve().parent
    for candidate in (
        [path]
        if path
        else [here / "taboo-phrases.md", here.parent / "references" / "taboo-phrases.md"]
    ):
        if candidate and candidate.is_file():
            return [
                line[2:].strip().lower()
                for line in candidate.read_text(encoding="utf-8").splitlines()
                if line.startswith("- ") and line[2:].strip()
            ]
    return []


def sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE.split(text.strip()) if part.strip()]


def locked(text: str, banned: list[str] | None = None) -> set[str]:
    """Numbers and capitalised names that must stay verbatim (never a banned phrase)."""
    found = set(NUMBER.findall(text))
    skip = {phrase.lower() for phrase in banned or []}
    for sentence in sentences(text):
        found |= {
            match.strip() for match in NAME.findall(sentence) if match.strip().lower() not in skip
        }
    return found


def distinctive(text: str) -> set[str]:
    return {w.lower() for w in WORD.findall(text) if len(w) >= 4 and w.lower() not in STOP}


def gates(original: str, rewrite: str, banned: list[str]) -> dict:
    missing = sorted(fact for fact in locked(original, banned) if fact not in rewrite)
    lowered = rewrite.lower()
    found = [p for p in banned if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", lowered)]
    lengths = [len(WORD.findall(s)) for s in sentences(rewrite)]
    share = (
        sum(RHYTHM_RANGE[0] <= n <= RHYTHM_RANGE[1] for n in lengths) / len(lengths)
        if lengths
        else 0.0
    )
    spread = statistics.pstdev(lengths) if len(lengths) >= 2 else 0.0
    short = len(lengths) < 3  # too few sentences to have a rhythm
    before = distinctive(original)
    kept = len(before & distinctive(rewrite)) / len(before) if before else 1.0
    result: dict[str, dict[str, Any]] = {
        "facts": {"ok": not missing, "missing": missing},
        "banned": {"ok": not found and bool(banned), "found": found, "list": len(banned)},
        "rhythm": {
            "ok": short or (share >= RHYTHM_SHARE and spread > RHYTHM_SPREAD),
            "share_8_25": round(share, 2),
            "spread": round(spread, 1),
            "sentences": len(lengths),
        },
        "drift": {"ok": kept >= DRIFT_KEEP, "kept": round(kept, 2)},
    }
    return {"passed": all(gate["ok"] for gate in result.values()), "gates": result}


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python validate.py original.txt rewrite.txt", file=sys.stderr)
        return 2
    original = Path(argv[1]).read_text(encoding="utf-8")
    rewrite = Path(argv[2]).read_text(encoding="utf-8")
    report = gates(original, rewrite, phrases())
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
