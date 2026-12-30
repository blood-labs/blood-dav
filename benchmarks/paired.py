"""Run the hosted blood-dav fixture against release builds on one machine."""
import argparse
from contextlib import closing, contextmanager
import http.client
import itertools
import json
import math
import os
from pathlib import Path
import platform
import random
import select
import socket
import subprocess
import sys
import tempfile
from xml.etree.ElementTree import ParseError

import ci


RELEASES = {"v0.5.0": "a1814c3052e0a24dae73284f373866b3a432be61",
            "v0.6.0": "d8f181db7f4ad34e1e6b1f465d7163e92e077556"}
PHASES = ("ready_ms", "work_ms", "stop_ms", "total_ms", "cpu_ms")
METHODS = {"PUT_201": 10, "PROPFIND_207": 1, "GET_200": 10, "DELETE_204": 10, "GET_404": 10}
SEED = 4918


def orders(names, cycles):
    """Every permutation occurs once per block, including the reverse order."""
    block = list(itertools.permutations(names))
    ci.require(cycles > 0 and cycles % len(block) == 0, "use complete permutation blocks")
    rng = random.Random(SEED)
    for _ in range(cycles // len(block)):
        rng.shuffle(block)
        yield from block


class Client(ci.Client):
    measuring = False
    typed = False

    def request(self, method, path, *args, **kwargs):
        if self.typed and method == "PUT":
            kwargs["Content-Type"] = "text/plain"
        start = ci.CLOCK()
        response = super().request(method, path, *args, **kwargs)
        if self.measuring:
            elapsed = ci.ms(start)
            self.timings.setdefault(f"{method}_{response[0]}", []).append(elapsed)
        return response


@contextmanager
def watch(pid):
    if sys.platform == "darwin":
        with closing(select.kqueue()) as queue:
            queue.control([select.kevent(pid, filter=select.KQ_FILTER_PROC,
                                         flags=select.KQ_EV_ADD, fflags=select.KQ_NOTE_EXIT)], 0, 0)
            yield queue
    else:
        fd = os.pidfd_open(pid)
        try:
            yield fd
        finally:
            os.close(fd)


def ready(client, handle):
    deadline = ci.CLOCK() + 5_000_000_000
    while True:
        try:
            client.listing(0)
            return
        except ConnectionRefusedError:
            ci.require(ci.CLOCK() < deadline, "listener timed out")
            ci.require(not select.select([handle], [], [], .00025)[0], "early exit")


@contextmanager
def server(binary, root, row, storage="disk"):
    """Match ci.exercise, substituting kqueue on macOS and collecting method times."""
    with socket.socket() as probe:
        probe.bind((ci.HOST, 0))
        port = probe.getsockname()[1]
    target = "--memory" if storage == "memory" else root
    cmd = ci.command("blood-dav", binary, target, port, None, None)
    env = ci.environment(root.parent)
    with (root.parent / "diagnostic").open("wb") as log:
        launch = ci.CLOCK()
        with subprocess.Popen(cmd, cwd=root.parent, env=env, start_new_session=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log) as proc:
            try:
                with watch(proc.pid) as handle:
                    client = Client(port)
                    try:
                        ready(client, handle)
                        row["ready_ms"] = ci.ms(launch)
                        if sys.platform == "linux":
                            row["idle_rss_bytes"] = ci.rss(proc.pid, "VmRSS")
                        yield client
                        if sys.platform == "linux":
                            row["peak_rss_bytes"] = ci.rss(proc.pid, "VmHWM")
                    finally:
                        row["requests"] = client.count
                        ci.stop(proc, handle, row)
            finally:
                if proc.returncode is None:
                    proc.kill()
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind((ci.HOST, port))
        row["port_released"] = True


def trial(binary, directory, storage, typed, validate=False):
    row = {"result": "failed"}
    start = ci.CLOCK()
    try:
        with tempfile.TemporaryDirectory(dir=directory, prefix="dav-") as tmp:
            root = Path(tmp) / "files"
            root.mkdir()
            with server(binary, root, row, storage) as client:
                client.typed = typed
                if validate:
                    client.validators(row)
                    ci.require(row["passed"], "conditional write checks failed")
                else:
                    client.timings = row["methods_ms"] = {}
                    client.measuring = True
                    work = ci.CLOCK()
                    client.fixture(root)
                    row["work_ms"] = ci.ms(work)
            if storage == "memory":
                ci.require(not any(root.iterdir()), "memory fixture populated the disk root")
        ci.require(not Path(tmp).exists(), "fixture still exists")
        row["result"] = "ok"
    except (OSError, ValueError, http.client.HTTPException, ParseError) as error:
        row["error"] = str(error) if isinstance(error, ValueError) else type(error).__name__
    row["total_ms"] = ci.ms(start)
    return row


def complete(row):
    return (row["result"] == "ok" and row["port_released"] and not row["forced_stop"]
            and row["exit"] == 0)


def summarize(rows):
    """Check the raw evidence before allowing any row into a comparison."""
    for row in rows:
        ci.require(complete(row) and row["requests"] == 42, "incomplete fixture")
        timings = row["methods_ms"]
        ci.require({k: len(v) for k, v in timings.items()} == METHODS, "wrong method counts")
        for value in itertools.chain((row[k] for k in PHASES), *timings.values()):
            ci.require(math.isfinite(value) and value >= 0, "invalid timing")
    result = {k: ci.summary([r[k] for r in rows]) for k in PHASES}
    for method in METHODS:
        result[method + "_ms"] = ci.summary([t for row in rows for t in row["methods_ms"][method]])
    return result


def compare(results, cycles):
    for name, group in results.items():
        ci.require(complete(group["validators"]) and group["validators"]["passed"],
                   f"{name} failed conditional write checks")
    for name, group in results.items():
        ci.require(len(group["samples"]) == cycles, f"{name} missing samples")
    summary = {name: summarize(group["samples"]) for name, group in results.items()}
    candidate = results["candidate"]["samples"]
    for name in results.keys() - {"candidate"}:
        changes = {}
        for key in PHASES:
            values = [round(b[key] - a[key], 5) for a, b in zip(results[name]["samples"], candidate)]
            changes[key] = dict(**ci.summary(values), candidate_faster=sum(v < 0 for v in values))
        summary[name]["candidate_minus_reference_ms"] = changes
    return summary


def table(summary):
    print("| Build | Ready | Work | Stop | Full fixture | Server CPU |")
    print("|---|---:|---:|---:|---:|---:|")
    for name, values in summary.items():
        cells = [" / ".join(f"{values[k][p]:.3f}" for p in ("p50", "p95", "p99")) for k in PHASES]
        print("|", name, "|", " | ".join(cells), "|")


def measure(binaries, directory, sequence, storage, typed):
    results = {name: dict(validators=trial(binary, directory, storage, typed, validate=True), samples=[])
               for name, binary in binaries.items()}
    if not all(complete(r["validators"]) for r in results.values()):
        return results
    for order in sequence:
        for name in order:
            results[name]["samples"].append(trial(binaries[name], directory, storage, typed))
    return results


def identify(name, binary, directory):
    identity = ci.identify(binary, "--version", directory)
    actual = identity["version"]
    ci.require(actual.startswith("blood-dav "), "unexpected executable")
    if name in RELEASES:
        ci.require(actual == "blood-dav " + name[1:], f"wrong {name} executable")
    identity["commit"] = RELEASES.get(name, os.getenv("GITHUB_SHA"))
    return identity


def fixtures(args, binaries, report):
    report["workload"] = dict(storage=args.storage, connections="close", files=len(ci.FILES),
                              put_content_type="text/plain" if args.typed else None,
                              bytes_per_file=len(ci.FILES["/file-0"]), requests=42, auth="none")
    report[args.storage] = measure(binaries, args.output.resolve().parent, report["order"], args.storage, args.typed)
    summary = report["summary"] = compare(report[args.storage], args.cycles)
    label = "text/plain" if args.typed else "untyped"
    print(f"### {args.storage} · {label} PUT · {args.cycles} runs per build · p50 / p95 / p99 in ms\n")
    table(summary)


def run(description, benchmark, *, controls=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--baseline", type=Path, required=True, help="v0.5.0 binary")
    parser.add_argument("--previous", type=Path, help="also include v0.6.0")
    parser.add_argument("--candidate", type=Path, required=True)
    if controls:
        parser.add_argument("--storage", choices=("disk", "memory"), default="disk")
        parser.add_argument("--typed", action="store_true", help="send Content-Type text/plain on PUT")
    parser.add_argument("--cycles", type=int, default=36)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform not in ("darwin", "linux") or os.geteuid() == 0:
        parser.error("run unprivileged on Linux with pidfds or macOS")
    binaries = {"v0.5.0": args.baseline.resolve()}
    if args.previous:
        binaries["v0.6.0"] = args.previous.resolve()
    binaries["candidate"] = args.candidate.resolve()
    if args.cycles < 1 or args.cycles % math.factorial(len(binaries)):
        parser.error(f"--cycles must be a positive multiple of {math.factorial(len(binaries))}")
    sequence = list(orders(binaries, args.cycles))
    directory = args.output.resolve().parent
    directory.mkdir(parents=True, exist_ok=True)
    report = dict(schema=1, run=os.getenv("GITHUB_RUN_ID"), attempt=os.getenv("GITHUB_RUN_ATTEMPT"),
                  image=os.getenv("ImageOS"), image_version=os.getenv("ImageVersion"),
                  system=platform.system(), kernel=platform.release(), architecture=platform.machine(),
                  python=platform.python_version(), driver_sha256=ci.digest(Path(sys.argv[0])),
                  paired_sha256=ci.digest(Path(__file__)),
                  fixture_sha256=ci.digest(Path(ci.__file__)), seed=SEED, cycles=args.cycles,
                  order=sequence, builds={}, valid=False)
    try:
        for name, binary in binaries.items():
            report["builds"][name] = identify(name, binary, directory)
        benchmark(args, binaries, report)
        report["valid"] = True
    except (OSError, subprocess.SubprocessError, ValueError, http.client.HTTPException, ParseError) as error:
        report["error"] = str(error) if isinstance(error, ValueError) else type(error).__name__
        print(report["error"], file=sys.stderr)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return int(not report["valid"])


if __name__ == "__main__":
    sys.exit(run(__doc__, fixtures, controls=True))
