#!/usr/bin/env python3
"""Eval gate (Loop 11 slice 1): sealed mini-eval + verifier suites must pass.

Runs the deterministic suites that stand in for the sealed mini-eval in CI
(the locked eval set itself is hash-anchored and never copied into the repo;
see backend/imtihan/locked_eval.py) plus the verifier trust-core suites.
Score = suites passed / suites run; below --threshold the gate is red
(exit 1). No suites is red too — an empty gate proves nothing.

Negative control: --negative-control runs a deliberately broken fixture and
exits 0 only if the gate correctly goes red on it. A gate that cannot go
red is not a gate (BurhanKit: failures first, kill test stands).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SUITES = (
    "tests/test_verifier_trust_core.py",
    "tests/test_verifier_demo.py",
    "tests/test_verifier_store_api.py",
    "tests/test_deep_research_ledger.py",
    "tests/test_imtihan.py",
)


def evaluate(results: dict[str, bool], *, threshold: float) -> dict:
    """Pure verdict: score and pass/fail for a {suite: passed} map."""
    total = len(results)
    score = (sum(1 for ok in results.values() if ok) / total) if total else 0.0
    return {
        "suites": total,
        "passed_suites": sum(1 for ok in results.values() if ok),
        "score": score,
        "threshold": threshold,
        "passed": bool(total) and score >= threshold,
    }


def run_suites(suites: list[str]) -> dict[str, bool]:
    results: dict[str, bool] = {}
    for suite in suites:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", suite, "-q", "-p", "no:cacheprovider"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        results[suite] = proc.returncode == 0
        status = "PASS" if results[suite] else "FAIL"
        print(f"{status} {suite}")
        if not results[suite]:
            tail = (proc.stdout + proc.stderr).strip().splitlines()[-15:]
            print("\n".join(tail))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", action="append", dest="suites", help="suite path (repeatable)")
    parser.add_argument("--threshold", type=float, default=1.0)
    parser.add_argument(
        "--negative-control",
        action="store_true",
        help="run a deliberately broken fixture; exit 0 only if the gate goes red",
    )
    args = parser.parse_args(argv)

    if args.negative_control:
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "test_broken_fixture.py"
            broken.write_text(
                "def test_deliberately_broken():\n    assert False, 'negative control'\n"
            )
            verdict = evaluate(run_suites([str(broken)]), threshold=args.threshold)
        if verdict["passed"]:
            print("FAIL negative control: gate stayed green on a broken fixture")
            return 1
        print("PASS negative control: gate went red on a broken fixture")
        return 0

    suites = args.suites or list(DEFAULT_SUITES)
    verdict = evaluate(run_suites(suites), threshold=args.threshold)
    print(
        f"eval gate: {verdict['passed_suites']}/{verdict['suites']} suites, "
        f"score {verdict['score']:.3f}, threshold {verdict['threshold']:.3f} -> "
        f"{'PASS' if verdict['passed'] else 'FAIL'}"
    )
    return 0 if verdict["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
