"""Run the Imtihan from the command line.

    cd backend && python -m imtihan --blocks exactness,scripture --repeats 1 --out report.json
    cd backend && python -m imtihan --lite --repeats 3
    cd backend && python -m imtihan --freeze-lite      # after a lite task was changed
    cd backend && python -m imtihan --capability       # MIZAN's gates alone, no model
    cd backend && python -m imtihan --ab current lean --repeats 3   # two harness profiles

It uses the provider configured in the environment, the same way the server does.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from agents.specialized import create_agent
from security.izn import IznPermission

from . import ab, capability, lite, report, runner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m imtihan", description=__doc__)
    parser.add_argument("--blocks", help="comma-separated blocks (default: all)")
    parser.add_argument("--repeats", type=int, default=1, help="attempts per task (1-5)")
    parser.add_argument("--lite", action="store_true", help="run only the frozen lite set")
    parser.add_argument(
        "--freeze-lite", action="store_true", help="hash the lite set's tasks again and exit"
    )
    parser.add_argument(
        "--reselect", action="store_true", help="with --freeze-lite: draw the lite set anew"
    )
    parser.add_argument("--out", help="write the full result as JSON to this file")
    parser.add_argument("--list", action="store_true", help="list the blocks and exit")
    parser.add_argument(
        "--capability",
        action="store_true",
        help="run only the capability checks of MIZAN's gates (no model needed)",
    )
    parser.add_argument(
        "--ab",
        nargs=2,
        metavar=("A", "B"),
        help="harness A/B test of two profiles (a saved name, or current): MIZAN only, "
        "on the lite set unless --blocks is given",
    )
    args = parser.parse_args(argv)
    if args.capability:
        found = asyncio.run(capability.run())
        print(report.capability_markdown(found))
        return 0 if found["passed"] == found["total"] else 1
    if args.list:
        for entry in runner.catalog():
            print(f"{entry['block']}: {entry['tasks']} tasks")
        return 0
    if args.freeze_lite:
        try:
            manifest = lite.freeze(lite.candidates(), reselect=args.reselect)
        except lite.LiteChanged as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"Froze {len(manifest['tasks'])} lite tasks in {lite.PATH}")
        return 0
    try:
        runner.load_tasks(lite_set=args.lite)
    except lite.LiteChanged as exc:
        print(str(exc), file=sys.stderr)
        return 1
    agent = create_agent("khalifah", izn=IznPermission())
    if getattr(agent, "ai_client", None) is None:
        print("No language model is configured (set a provider key).", file=sys.stderr)
        return 2
    blocks = [b.strip() for b in args.blocks.split(",") if b.strip()] if args.blocks else None
    if args.ab:
        try:
            found = asyncio.run(
                ab.run_ab(
                    agent,
                    owner="imtihan-cli",
                    a=args.ab[0],
                    b=args.ab[1],
                    blocks=blocks,
                    repeats=args.repeats,
                )
            )
        except (ValueError, RuntimeError) as exc:  # an unknown profile, a changed lite task
            print(str(exc), file=sys.stderr)
            return 1
        print(ab.markdown(found))
        if args.out:
            Path(args.out).write_text(json.dumps(found, ensure_ascii=False, indent=2, default=str))
        return 0

    def progress(done: int, total: int, task_id: str) -> None:
        print(f"[{done}/{total}] {task_id}", file=sys.stderr, flush=True)

    result = asyncio.run(
        runner.run_suite(
            agent,
            owner="imtihan-cli",
            blocks=blocks,
            repeats=args.repeats,
            progress=progress,
            lite_set=args.lite,
        )
    )
    print(report.markdown(result["report"]))
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
