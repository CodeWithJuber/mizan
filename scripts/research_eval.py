#!/usr/bin/env python3
"""Deep research, old against new, measured once (docs/research.md, FR-013).

The metric, fixed before any run: the share of an answer's claims that MIZAN's own
Ahl al-Dhikr finds supported by a source (Wikipedia, then a web search). Both arms'
answers are scored the same way, here, after they are written.

- old: the pipeline that served POST /api/modes/deep-research before the research
  team (planner -> workers from model memory -> aggregator), loaded from git at
  ``--old-ref``.
- new: the research team (backend/agents/research.py) through an agent's ``execute``.

The whole run stops once Iqtisad's settled cost of both arms reaches ``--budget``
($5, the owner's approval of 30 Nov 2026). It needs a model provider key
(ANTHROPIC_API_KEY or OPENROUTER_API_KEY) and network access to the sources.

    python scripts/research_eval.py --old-ref 68feb84 --out research-eval.json
    python scripts/research_eval.py --dry-run          # plumbing only: no model, no network
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# 12 English and 8 Hindi/Urdu questions (Devanagari, Urdu script and Roman), fixed
# before any measurement. None is about the deen: those are never asked of the web.
QUESTIONS = [
    ("en", "How do lithium-ion batteries degrade over time, and what slows it down?"),
    ("en", "Compare the James Webb and Hubble space telescopes: mirrors, wavelengths and orbits."),
    ("en", "What caused the 2003 Northeast blackout in North America?"),
    ("en", "How does CRISPR-Cas9 cut DNA, and what are its known off-target risks?"),
    ("en", "Compare heat pumps and gas boilers on running cost and emissions in a cold climate."),
    ("en", "What is the history of the Unicode standard and who maintains it?"),
    ("en", "How do mRNA vaccines work, and how are they stored?"),
    ("en", "What are the main differences between TCP and QUIC?"),
    ("en", "Why did the Aral Sea shrink, and what has been done to restore it?"),
    ("en", "How is the height of Mount Everest measured, and why have the figures changed?"),
    ("en", "Compare solar photovoltaic and solar thermal power plants."),
    ("en", "What is the Montreal Protocol and has the ozone layer recovered?"),
    ("hi", "भारत में मानसून कैसे बनता है और इसका कृषि पर क्या असर होता है?"),
    ("hi", "चंद्रयान-3 मिशन ने क्या खोजा?"),
    ("ur", "پاکستان میں تربیلا ڈیم کب بنا اور اس کی بجلی کی صلاحیت کتنی ہے؟"),
    ("ur", "اردو زبان کی ابتدا کیسے ہوئی؟"),
    ("hi-latn", "Delhi mein air pollution sardiyon mein kyun badh jata hai?"),
    ("hi-latn", "UPI payment system kaise kaam karta hai aur ise kisne banaya?"),
    ("hi-latn", "Taj Mahal kab aur kisne banwaya tha, aur isme kitne saal lage?"),
    ("hi-latn", "Electric scooter aur petrol scooter ka kharcha compare karo"),
]

Answer = Callable[[str], Awaitable[str]]
Score = Callable[[str, str], Awaitable[dict]]


def load_old(ref: str) -> object:
    """The old route's module, as it was at ``ref`` (read from git, never written back)."""
    source = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{ref}:backend/api/modes.py"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    if "run_deep_research" not in source:
        raise SystemExit(f"{ref} has no old pipeline (run_deep_research)")
    path = Path(tempfile.mkdtemp(prefix="research-eval-")) / "modes_old.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("modes_old", path)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def old_arm(module: object) -> Answer:
    async def answer(question: str) -> str:
        result = await module.run_deep_research(question)  # type: ignore[attr-defined]
        return str(result.answer)

    return answer


def new_arm() -> Answer:
    from unittest.mock import MagicMock

    from agents.specialized import create_agent

    izn = MagicMock()
    izn.check_permission.return_value = {"allowed": True, "reason": "", "requires_approval": False}
    agent = create_agent("general", name="ResearchEval", wali=MagicMock(), izn=izn)

    async def answer(question: str) -> str:
        result = await agent.execute(question, {"research": True, "history": []})
        return str(result.get("result") or "")

    return answer


def ahl_scorer(store_dir: str) -> Score:
    """Every claim of the answer asked of MIZAN's sources (Ahl al-Dhikr)."""
    from core.adaptive import AdaptiveStateStore
    from skills.builtin.web_browse import WebBrowseSkill
    from tadbir import ahl_dhikr, isnad, lughah

    store = AdaptiveStateStore(str(Path(store_dir) / "adaptive.db"))
    web = WebBrowseSkill()

    async def score(question: str, answer: str) -> dict:
        ledger = isnad.ledger(answer)  # no evidence: every claim starts as the model's word
        if not ledger:
            return {"claims": 0, "supported": 0, "contradicted": 0}
        findings, _heard = await ahl_dhikr.consult(
            question,
            ledger,
            store=store,
            user_id="research-eval",
            language=lughah.language(question),
            web=web.search,
            answer=answer,
        )
        return {
            "claims": len(ledger),
            "supported": sum(1 for f in findings if f.verdict == "supported"),
            "contradicted": sum(1 for f in findings if f.verdict == "contradicted"),
        }

    return score


async def run(arms: dict[str, Answer], score: Score, budget: float, spent: Callable[[], float]):
    rows = []
    for language, question in QUESTIONS:
        for name, answer in arms.items():
            if spent() >= budget:
                return rows, True
            started = time.perf_counter()
            try:
                text = await answer(question)
                graded = await score(question, text)
                error = ""
            except Exception as exc:  # noqa: BLE001 - one failed question is a row, not the run
                text, graded, error = (
                    "",
                    {"claims": 0, "supported": 0, "contradicted": 0},
                    str(exc)[:200],
                )
            rows.append(
                {
                    "arm": name,
                    "language": language,
                    "question": question,
                    **graded,
                    "seconds": round(time.perf_counter() - started, 1),
                    **({"error": error} if error else {}),
                }
            )
    return rows, False


def table(rows: list[dict]) -> dict:
    """Share of claims supported per arm, overall and by English vs Hindi/Urdu."""
    found: dict[str, dict] = {}
    for row in rows:
        for key in (row["arm"], f"{row['arm']}:{'en' if row['language'] == 'en' else 'hi/ur'}"):
            cell = found.setdefault(
                key, {"answers": 0, "claims": 0, "supported": 0, "contradicted": 0}
            )
            cell["answers"] += 1
            for field in ("claims", "supported", "contradicted"):
                cell[field] += int(row.get(field) or 0)
    for cell in found.values():
        cell["share_supported"] = (
            round(cell["supported"] / cell["claims"], 3) if cell["claims"] else None
        )
    return found


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--old-ref", default="68feb84", help="a commit that still has the old pipeline"
    )
    parser.add_argument(
        "--budget", type=float, default=5.0, help="stop once both arms spent this (USD)"
    )
    parser.add_argument("--out", default="research-eval.json")
    parser.add_argument(
        "--dry-run", action="store_true", help="stub answers and scores: plumbing only"
    )
    args = parser.parse_args()

    if args.dry_run:

        async def stub_answer(question: str) -> str:
            return f"A stub answer to: {question}"

        async def stub_score(_question: str, _answer: str) -> dict:
            return {"claims": 2, "supported": 1, "contradicted": 0}

        arms = {"old": stub_answer, "new": stub_answer}
        rows, stopped = asyncio.run(run(arms, stub_score, args.budget, lambda: 0.0))
    else:
        from api import iqtisad

        old = load_old(args.old_ref)
        arms = {"old": old_arm(old), "new": new_arm()}
        with tempfile.TemporaryDirectory(prefix="research-eval-store-") as store_dir:
            scorer = ahl_scorer(store_dir)

            async def measured():
                with iqtisad.bind_run():
                    return await run(
                        arms,
                        scorer,
                        args.budget,
                        lambda: float((iqtisad.run_spend() or {}).get("usd") or 0.0),
                    )

            rows, stopped = asyncio.run(measured())
    report = {
        "metric": "share of answer claims Ahl al-Dhikr finds supported by a source",
        "questions": len(QUESTIONS),
        "rows": rows,
        "stopped_by_budget": stopped,
        "summary": table(rows),
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for key, cell in sorted(report["summary"].items()):
        print(
            f"{key:12} answers {cell['answers']:3}  claims {cell['claims']:4}  supported {cell['share_supported']}"
        )
    print(f"written to {args.out}" + (" (stopped at the budget)" if stopped else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
