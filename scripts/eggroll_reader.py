"""Tune an installed Ruh reader with EGGROLL (no backpropagation) and measure it.

EGGROLL (``tadbir.ruh_reader.eggroll``, after arXiv:2511.16652) moves the reader's
linear layers by low-rank evolution strategies toward a score no gradient reaches:
the share of the seeds' development reads whose combined posterior (Lughah × the
reader, the installed fit) picks the true language. Then the held-out reads, never
seen by the tuning, are read before and after.

Nothing is installed. With ``--out DIR`` the tuned weights are written there as
``current.pt`` with a ``current.json`` naming the run, so the reader's own measurement
reads them like any other version (``scripts/ruh_reader_eval.py --evaluate DIR``) and
the gate decides; installing stays the administrator's step.

    cd backend && python ../scripts/eggroll_reader.py --reader $MIZAN_DATA_DIR/models/ruh_reader \\
        --steps 20 --population 32 --rank 4 --sigma 0.01 --lr 0.01 --out /tmp/eggroll-reader
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))


def _accuracy_and_loss(reads, fit) -> dict:
    right, loss = 0, 0.0
    for read in reads:
        row = read.combined(fit)
        right += int(max(range(len(row)), key=row.__getitem__) == read.truth)
        top = max(row)
        loss -= row[read.truth] - (top + math.log(sum(math.exp(v - top) for v in row)))
    n = max(1, len(reads))
    return {"reads": len(reads), "accuracy": right / n, "log_loss": loss / n}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--reader", type=Path, required=True, help="folder with current.pt/json")
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--population", type=int, default=32)
    parser.add_argument("--rank", type=int, default=4)
    parser.add_argument("--sigma", type=float, default=0.01)
    parser.add_argument("--lr", type=float, default=0.01)
    parser.add_argument("--shaping", choices=["sign", "centred"], default="sign")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--out", type=Path, help="write the tuned reader here (never installed)")
    args = parser.parse_args()

    import torch

    from tadbir import ruh_reader
    from tadbir.ruh_reader import eggroll, net

    torch.set_num_threads(args.threads)
    manifest = json.loads((args.reader / "current.json").read_text(encoding="utf-8"))
    model = net.load(args.reader / "current.pt").eval()
    languages = list(manifest["languages"])
    rows = ruh_reader.seeds()
    if manifest.get("corpus_sha256") != ruh_reader.corpus_digest(rows):
        raise SystemExit("this reader was trained on other seeds")
    fold = ruh_reader.held_out_lughah(rows)

    def reads_of(part: str):
        chosen = [r for r in rows if ruh_reader.part(ruh_reader.group_of(r[0])) == part]
        return ruh_reader.read_with_lughah(chosen, languages, fold)

    dev, held = reads_of("dev"), reads_of("held_out")
    fit = ruh_reader.Fit(**manifest["fit"])
    ruh_reader.score_reads(model, held, languages)
    before = _accuracy_and_loss(held, fit)
    settings = eggroll.Settings(
        population=args.population,
        sigma=args.sigma,
        rank=args.rank,
        lr=args.lr,
        shaping=args.shaping,
    )
    fitness = eggroll.decision_accuracy(dev, languages, fit)
    history = eggroll.tune(
        model,
        fitness,
        settings,
        args.steps,
        seed=args.seed,
        report=lambda seen: print(json.dumps(seen), file=sys.stderr),
    )
    ruh_reader.score_reads(model, held, languages)
    after = _accuracy_and_loss(held, fit)
    report = {
        "settings": settings.__dict__,
        "steps": args.steps,
        "seed": args.seed,
        "development_accuracy": [round(h["fitness"], 4) for h in history],
        "held_out": {"before": before, "after": after},
        "installed": False,
    }
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        net.save(model, args.out / "current.pt")
        tuned = {
            **manifest,
            "eggroll": report,
            "version": f"{manifest.get('version', 'v')}+eggroll",
        }
        (args.out / "current.json").write_text(json.dumps(tuned, indent=1), encoding="utf-8")
        report["written"] = str(args.out)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
