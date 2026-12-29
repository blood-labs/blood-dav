"""Verify a hosted benchmark's summaries and print one Markdown table."""

import hashlib
import json
import sys
from pathlib import Path

from ci import METRICS, SERVERS, require, summary


def table(path):
    report = json.loads(path.read_bytes())
    driver = Path(__file__).with_name("ci.py")
    require(report["schema"] == 1 and report["valid"], "incomplete report")
    require(report["driver_sha256"] == hashlib.sha256(driver.read_bytes()).hexdigest(),
            "use the driver at the measured revision")
    n = report["cycles"]
    arch = report["architecture"]
    rows = []
    for name in SERVERS:
        result = report["results"][name]
        trials = result["samples"]
        require(len(trials) == n and not (result["not_run"] or result["failures"]), "missing run")
        require(all(t["result"] == "ok" and t["requests"] == 42 and t["port_released"]
                    and not t["forced_stop"] for t in trials), "incomplete fixture")
        data = {k: summary([t[k] for t in trials]) for k in METRICS}
        require(data == result["summary"], "percentile mismatch")
        ready, _, _, total, cpu, idle, peak = [data[k]["p50"] for k in METRICS]
        p95 = data["total_ms"]["p95"]
        checks = result["validators"]
        require(checks["result"] == "ok", "missing conditional checks")
        basic = (checks["duplicate_status"] == checks["mismatch_status"] == 412
                 and checks["first_preserved"] and checks["mismatch_preserved"])
        verdict = "Pass" if checks["passed"] else "Incomplete" if basic and not checks["strong_etag"] else "Fail"
        rows.append(f"| {arch} | {name} | {ready:.2f} | {total:.2f} | {p95:.2f} | {cpu:.2f} "
                    f"| {idle / 2**20:.2f} | {peak / 2**20:.2f} | {n}/{n} | {verdict} |")
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python3 benchmarks/ci_table.py REPORT.json [...]")
    rows = [row for path in sys.argv[1:] for row in table(Path(path))]
    print("| CPU | Server | Ready ms | Total ms | Total p95 ms | CPU ms | Ready MiB | Peak MiB | Runs | Conditional |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    print(*rows, sep="\n")
