"""Check the depiction guard's word list against MIZAN's own sources.

``backend/sinaah/data/depiction.json`` is written by hand, but every form it lists
as sourced must be read in the ayah or narration it cites. ``--check`` reads the
Quran editions (``$MIZAN_DATA_DIR/quran/<name>.json``) and the English hadith
editions (``$MIZAN_DATA_DIR/hadith/eng-<book>.json``) and exits 1 with one line per
problem. Spellings added by hand are listed apart in the data and not checked.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

VIEWS = {
    "ar": "quran-simple-clean",
    "tr": "en.transliteration",
    "en": "en.sahih",
    "ur": "ur.jalandhry",
    "hi": "hi.hindi",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify every sourced form")
    parser.add_argument("--data", default=os.environ.get("MIZAN_DATA_DIR", "data"))
    args = parser.parse_args()
    from sinaah import depiction

    base = Path(args.data)
    rows: dict[str, list] = {}
    for view, name in VIEWS.items():
        path = base / "quran" / f"{name}.json"
        if path.exists():
            rows[view] = [tuple(r) for r in json.loads(path.read_text(encoding="utf-8"))]
    books: dict[str, dict[int, str]] = {}

    def hadith(collection: str, number: int) -> str:
        if collection not in books:
            path = base / "hadith" / f"eng-{collection}.json"
            books[collection] = {}
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                for h in data.get("hadiths", data) if isinstance(data, dict) else data:
                    books[collection][int(h["hadithnumber"])] = h["text"]
        return books[collection].get(number, "")

    entries = json.loads(depiction.DATA.read_text(encoding="utf-8"))["entries"]
    problems = depiction.verify(entries, rows, hadith)
    for line in problems:
        print(line)
    print(f"{len(entries)} entries, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
