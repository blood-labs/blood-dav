"""Measure a complete local test fixture with an already-installed server.

Run next to run.py. Only starts servers on loopback with disposable data.
Does not include an app build, network provisioning or hosted runner costs.
"""
import argparse
import json
from pathlib import Path
import platform
import random
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET

import run


def fixture(client, replace):
    for i in range(10):
        client.put(f"/file-{i}", run.payload(i))
    body, _ = client.request("PROPFIND", "/", (207,), headers={"Depth": "1"})
    root = ET.fromstring(body)
    run.check(root.tag == run.DAV + "multistatus", "invalid DAV response")
    hrefs = [urllib.parse.urlsplit(item.findtext(run.DAV + "href", "")).path
             for item in root.findall(run.DAV + "response")]
    run.check(sorted(hrefs) == ["/"] + [f"/file-{i}" for i in range(10)], "bad hrefs")
    for i in range(10):
        name = f"/file-{i}"
        client.get(name, run.payload(i))
        if replace:
            client.put(name, run.payload(i + 10), replace=True)
            client.get(name, run.payload(i + 10))
        client.request("DELETE", name, (200, 204))
        client.request("HEAD", name, (404,))


def job(args, replace):
    data = {}
    start = run.CLOCK()
    try:
        with run.server(args, "disk", data) as client:
            start_work = run.CLOCK()
            fixture(client, replace)
            data["work_ms"] = run.elapsed(start_work)
        data["result"] = "ok"
    except Exception as error:
        data.update(result="failed", reason=str(error))
    data["total_ms"] = run.elapsed(start)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("blood-dav", "apache", "rclone"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--replace", action="store_true", help="also require correct overwrite status and bytes")
    parser.add_argument("--rounds", type=int, default=35)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    order = ["blood-dav", "apache", "rclone"]
    commands, results = {}, {}
    for name in order:
        binary = getattr(args, name.replace("-", "_")).resolve(strict=True)
        commands[name] = argparse.Namespace(server=name, adapter=None, binary=binary,
                                             mode="disk", version_label="recorded by digest")
        run.check_args(parser, commands[name])
        results[name] = dict(sha256=run.digest(binary), samples=[])
    rng = random.Random(4918)
    for _ in range(args.rounds):
        rng.shuffle(order)
        for name in order:
            results[name]["samples"].append(job(commands[name], args.replace))
    failed = False
    for name, row in results.items():
        passed = [s for s in row["samples"] if s["result"] == "ok"]
        row["failures"] = args.rounds - len(passed)
        failed |= row["failures"] > 0
        if passed:
            row["summary"] = {k: run.summary([s[k] for s in passed]) for k in
                              ("total_ms", "ready_ms", "work_ms", "stop_ms", "cpu_ms", "peak_rss_bytes")}
        print(name, len(passed), "/", args.rounds)
    report = dict(schema=1, replace=args.replace, platform=platform.platform(), python=sys.version.split()[0],
                  finished_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), results=results)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
