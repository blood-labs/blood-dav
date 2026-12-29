"""Verify a hosted benchmark and render the archive or comparison tables."""

import argparse
import hashlib
import json
from pathlib import Path

from ci import METRICS, SERVERS, require, summary


def verified(path):
    report = json.loads(path.read_bytes())
    driver = Path(__file__).with_name("ci.py")
    require(report["schema"] == 1 and report["valid"], "incomplete report")
    require(report["driver_sha256"] == hashlib.sha256(driver.read_bytes()).hexdigest(),
            "use the driver at the measured revision")
    n = report["cycles"]
    arch = report["architecture"]
    servers = {}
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
        servers[name] = {
            "Full run (ms)": f"{total:.2f}", "Full run, p95 (ms)": f"{p95:.2f}",
            "Ready (ms)": f"{ready:.2f}", "Server CPU (ms)": f"{cpu:.2f}",
            "Ready RSS (MiB)": f"{idle / 2**20:.2f}", "Peak RSS (MiB)": f"{peak / 2**20:.2f}",
            "Runs passed": f"{n}/{n}", "Conditional": verdict,
        }
    return arch, servers


def columns(arch, servers):
    platform = {"x86_64": "x86-64", "aarch64": "Arm64"}.get(arch, arch)
    print(f"\n### {platform}\n")
    print("| Benchmark | 🩸 **blood-dav** | Apache | rclone |")
    print("| :--- | ---: | ---: | ---: |")
    for label, value in servers["blood-dav"].items():
        if label != "Conditional":
            print(f"| {label} | **{value}** | {servers['apache'][label]} | {servers['rclone'][label]} |")
    print("\nUntimed conditional writes · " + " · ".join(
        f"{name} {data['Conditional'].lower()}" for name, data in servers.items()))


def archive(reports):
    print("| CPU | Server | Ready ms | Total ms | Total p95 ms | CPU ms | Ready MiB | Peak MiB | Runs | Conditional |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    for arch, servers in reports:
        for name, data in servers.items():
            values = [data[key] for key in ("Ready (ms)", "Full run (ms)", "Full run, p95 (ms)",
                      "Server CPU (ms)", "Ready RSS (MiB)", "Peak RSS (MiB)", "Runs passed", "Conditional")]
            print("| " + " | ".join([arch, name, *values]) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--columns", action="store_true", help="show servers across the top for each CPU")
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    reports = [verified(path) for path in args.reports]
    if args.columns:
        for platform, results in reports:
            columns(platform, results)
    else:
        archive(reports)
