"""Read the compact M4 samples and write a comparison CSV to stdout."""
import csv
import json
import math
import statistics
import sys
from pathlib import Path

NS = 1_000_000
MIB = 1 << 20


def quantiles(samples):
    """Median plus nearest-rank p95 and p99, all in milliseconds."""
    values = sorted(samples)
    return (round(statistics.median(v / NS for v in values), 6),
            round(values[math.ceil(.95 * len(values)) - 1] / NS, 6),
            round(values[math.ceil(.99 * len(values)) - 1] / NS, 6))


def passed(case, outcome):
    code, *evidence = outcome
    if case in ("depth0", "depth1"):
        return code == 207 and evidence[0]
    accepted = {"create_only_new": (201,), "match": (200, 201, 204)}
    return code in accepted.get(case, (412,)) and all(evidence[:2])


def summary(name, rows):
    out = {"server": name}

    def times(key, samples):
        out[key + "_n"] = len(samples)
        if samples:
            for suffix, value in zip(("median", "p95", "p99"), quantiles(samples)):
                out[f"{key}_{suffix}_ms"] = value

    for phase, label in (("GET", "get"), ("PROPFIND", "prop")):
        samples = [s for r in rows if r["kind"] == phase for s in r["samples"]]
        times("first_" + label, [s[1] for s in samples])
        times("stop_after_" + label, [s[2] for s in samples if s[2] is not None])
        out["timeouts_after_" + label] = sum(s[2] is None for s in samples)

    checks = [passed(k, v) for r in rows for k, v in r.get("checks", {}).items()]
    out.update(checks_passed=sum(checks), checks_total=len(checks))
    for op, label in (("4KiB", "small"), ("1MiB", "large"), ("4MiB", "stream")):
        batches = [r[op] for r in rows if op in r]
        pairs = [s for batch in batches for s in batch["pairs"]]
        if not pairs:
            continue
        out[label + "_overwrite_http"] = "/".join(map(str, sorted({s[2] for s in pairs})))
        for i, method in enumerate(("put", "get")):
            durations = [s[i] for s in pairs]
            times(label + "_" + method, durations)
            if op != "4KiB":
                total = len(pairs) * (4 if op == "4MiB" else 1)
                out[label + "_" + method + "_MiB_s"] = round(total * 1e9 / sum(durations), 3)
        out[label + "_cpu_ms_pair"] = round(sum(b["cpu"] for b in batches) / len(pairs) / NS, 6)

    for op, label in (("PF0", "prop0"), ("exists", "reject_exists"),
                      ("wrong_tag", "reject_wrong_tag")):
        batches = [r[op] for r in rows if op in r and "failed" not in r[op]]
        samples = [t for b in batches for t in b["times"]]
        times(label, samples)
        if op == "PF0" and samples:
            out["prop0_cpu_ms_request"] = round(sum(b["cpu"] for b in batches) / len(samples) / NS, 6)

    idle = [r for r in rows if r["kind"] == "STREAM"]
    out["idle_n"] = len(idle)
    if idle:
        for key in ("rss", "physical"):
            out["idle_" + key + "_MiB"] = round(statistics.median(r[key] for r in idle) / MIB, 6)
    for r in rows:
        if r["kind"] == "SIZE":
            out.update(raw_bytes=r["raw"], tar_gzip_bytes=r["archive"])
            if "stripped" in r:
                out.update(gzip_bytes=r["gzip"], stripped_bytes=r["stripped"],
                           stripped_tar_gzip_bytes=r["stripped_archive"])
    return out


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("samples.jsonl")
    data = [json.loads(line) for line in path.read_text().splitlines()]
    rows = [summary(name, [r for r in data if r["server"] == name])
            for name in sorted({r["server"] for r in data})]
    # Compare equal amounts of verified work. Missing or zero CPU stays blank.
    blood = next((r for r in rows if r["server"] == "blood"), {})
    for key in ("small", "large", "stream", "prop0"):
        field = key + ("_cpu_ms_request" if key == "prop0" else "_cpu_ms_pair")
        baseline = blood.get(field)
        for row in rows:
            if baseline and row.get(field):
                row[key + "_cpu_vs_blood"] = round(row[field] / baseline, 4)
    fields = list(dict.fromkeys(k for row in rows for k in row))
    writer = csv.DictWriter(sys.stdout, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
