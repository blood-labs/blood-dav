"""Run matched SIGTERM trials or tabulate the two revisions' stored exit times."""
import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from summarize import quantiles

HERE = Path(__file__).resolve().parent


def measure(before, after, out):
    from rerun import SEED, measure as trial

    order = random.Random(SEED)
    executables = {"before": before.resolve(strict=True), "after": after.resolve(strict=True)}
    with out.open("x") as target:
        for run in range(1, 21):
            samples = defaultdict(list)
            for i in range(50):
                # Finish one process before starting the other. Randomize within each pair.
                for side in order.sample(list(executables), 2):
                    args = SimpleNamespace(blood=executables[side], bin_dir=None)
                    samples[side].append(trial(args, "blood", "GET", run, i, None))
            for side, values in samples.items():
                rec = dict(side=side, run=run, samples=values)
                print(json.dumps(rec, separators=(",", ":")), file=target, flush=True)


def report(before, after, pairs):
    groups = defaultdict(list)
    for side, path in (("before", before), ("after", after)):
        for row in map(json.loads, path.read_text().splitlines()):
            if row["server"] == "blood" and row["kind"] in ("GET", "PROPFIND"):
                groups[row["kind"], side].extend(row["samples"])
    for row in map(json.loads, pairs.read_text().splitlines()):
        groups["paired_GET", row["side"]].extend(row["samples"])
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["workload", "revision", "trials", "timeouts", "nonzero_exits",
                     "p50_ms", "p95_ms", "p99_ms", "max_ms", "at_or_above_5ms"])
    for key in ("GET", "PROPFIND", "paired_GET"):
        for side in ("before", "after"):
            group = groups[key, side]
            times = [s[2] for s in group if s[2] is not None]
            writer.writerow([key, side, len(group), len(group) - len(times),
                             sum(s[3] not in (0, None) for s in group),
                             *(quantiles(times) if times else ("", "", "")),
                             max(times) / 1e6 if times else "",
                             sum(t >= 5_000_000 for t in times)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--pairs", type=Path, default=HERE / "paired.jsonl")
    parser.add_argument("--before", type=Path, default=HERE / "before.jsonl")
    parser.add_argument("--after", type=Path, default=HERE / "samples.jsonl")
    args = parser.parse_args()
    if args.measure:
        measure(*args.measure, args.pairs)
    else:
        report(args.before, args.after, args.pairs)
