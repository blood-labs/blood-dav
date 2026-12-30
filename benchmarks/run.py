#!/usr/bin/env python3
"""Run validated WebDAV workloads against fresh loopback child processes."""
import argparse
import base64
import concurrent.futures
import contextlib
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import platform
import re
import secrets
import selectors
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET

from launchers import check_args, prepare

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from digest_client import Digest

MIB = 1 << 20
DAV = "{DAV:}"
HOST = "127.0.0.1"
CLOCK = time.perf_counter
SERVERS = ("blood-dav", "apache", "nginx", "rclone", "hacdias", "dufs", "wsgidav")
GROUPS = ("lifecycle", "conditions", "small", "listing", "transfer", "mixed")
QUICK = dict(cycles=5, files=25, listings=[10, 32], repeats=3, size=2*MIB, transfers=2, rounds=2)
FULL = dict(cycles=1000, files=10000, listings=[10, 1000, 10000], repeats=10,
            size=1024*MIB, transfers=3, rounds=32)


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Unsupported(Exception):
    pass


def elapsed(start):
    return round((CLOCK() - start) * 1000, 5)


def summary(values):
    data = sorted(values)
    return dict(count=len(data), **{
        f"p{p}": data[math.ceil(p * len(data) / 100) - 1] for p in (50, 95, 99)
    })


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for part in iter(lambda: src.read(MIB), b""):
            h.update(part)
    return h.hexdigest()


def idle_bytes(pid):
    try:
        return 1024 * int(subprocess.check_output(
            ["ps", "-o", "rss=", "-p", str(pid)], stderr=subprocess.DEVNULL, timeout=3))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def stop(proc, sample):
    # wait4 provides peak RSS and CPU for this particular child, not previous runs.
    started = CLOCK()
    # Popen.terminate polls and can reap a child that exited early, losing its
    # usage statistics. Keep ownership of this exact, unreaped child until wait4.
    with contextlib.suppress(ProcessLookupError):
        os.kill(proc.pid, signal.SIGTERM)
    while True:
        pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
        if pid:
            break
        if CLOCK() - started > 5:
            with contextlib.suppress(ProcessLookupError):
                os.kill(proc.pid, signal.SIGKILL)
            _, status, usage = os.wait4(proc.pid, 0)
            sample["forced_stop"] = True
            break
        time.sleep(0.0002)
    proc.returncode = os.waitstatus_to_exitcode(status)
    sample.update(stop_ms=elapsed(started), exit=proc.returncode,
                  cpu_ms=round(1000 * (usage.ru_stime + usage.ru_utime), 5),
                  peak_rss_bytes=usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024))
    check(proc.returncode in (-15, 0, 143), f"unexpected server exit {proc.returncode}")


class Client:
    def __init__(self, port, auth, sample, pid):
        self.port, self.auth, self.sample = port, auth, sample
        self.pid = pid
        self.lock = threading.Lock()
        self.peers = []

    def worker(self, index):
        if index == 0 or not isinstance(self.auth, Digest):
            return self
        return self.peers[index - 1]

    def request(self, method, path, expected, *, label=None, body=None, headers=None,
                verify=None, authenticated=True, realm=None, observe=None):
        fields = {"Connection": "close", **(headers or {})}
        if authenticated:
            fields["Authorization"] = (self.auth.sign(method, path)
                                       if isinstance(self.auth, Digest) else self.auth)
        start = CLOCK()
        conn = http.client.HTTPConnection(HOST, self.port, timeout=120)
        try:
            conn.request(method, path, body, fields)
            with conn.getresponse() as res:
                if not authenticated:
                    self.challenge = res.getheader("WWW-Authenticate", "")
                if observe:
                    self.sample["conditions"][observe] = res.status
                if realm:
                    check(realm in res.getheader("WWW-Authenticate", ""), "unexpected challenge")
                if res.status in (405, 501) and method == "PROPFIND":
                    raise Unsupported(f"PROPFIND returned {res.status}")
                check(res.status in expected, f"{method} {path} returned {res.status}, expected {expected}")
                if verify is None:
                    payload = res.read()
                else:
                    for block in verify:
                        check(res.read(len(block)) == block, f"content mismatch on {path}")
                    check(res.read(1) == b"", f"unexpected trailing bytes on {path}")
                    payload = None
                if label:
                    ms = elapsed(start)
                    with self.lock:
                        self.sample["latencies_ms"].setdefault(label, []).append(ms)
                return payload, res.getheader("ETag")
        finally:
            conn.close()

    def put(self, name, data, *, replace=False, label=None):
        self.request("PUT", name, (200, 204) if replace else (201,), body=data, label=label)

    def get(self, name, data, label=None):
        return self.request("GET", name, (200,), label=label, verify=[data])[1]


def drain(stream):
    while stream.read(16384):
        pass


def read_port(stream, log_mode):
    end = CLOCK() + 10
    data = b""
    with selectors.DefaultSelector() as events:
        events.register(stream, selectors.EVENT_READ)
        while len(data) < 8192 and events.select(max(0, end - CLOCK())):
            chunk = os.read(stream.fileno(), 1024)
            check(chunk, "server quit before announcing a URL")
            data += chunk
            pattern = rb"http://127\.0\.0\.1:([0-9]{1,5})/"
            match = re.search(pattern, data) if log_mode else re.fullmatch(pattern, data.strip())
            if match:
                return int(match[1])
            if not log_mode and b"\n" in data:
                break
    raise ValueError("no loopback URL announced within 10s")


@contextlib.contextmanager
def server(args, mode, sample, clients=1):
    with tempfile.TemporaryDirectory(prefix="blood-dav-bench-") as tmp:
        root = Path(tmp) / "files"
        root.mkdir()
        user = secrets.token_hex(8)
        pair = user + ":" + secrets.token_hex(16)
        auth = "Basic " + base64.b64encode(pair.encode()).decode()
        env = dict(PATH=os.environ.get("PATH", os.defpath), HOME=tmp, TMPDIR=tmp,
                   BLOOD_DAV_AUTH=pair)
        command, port = prepare(args, mode, root, env)
        log_mode = args.server == "rclone" and not args.adapter
        challenge = user if (log_mode or port) else None
        started = CLOCK()
        err = subprocess.STDOUT if log_mode else subprocess.DEVNULL
        with subprocess.Popen(command, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              stderr=err, env=env, cwd=tmp) as proc:
            try:
                if port is None:
                    port = read_port(proc.stdout, log_mode)
                    sample["announce_ms"] = elapsed(started)
                    # Drain program logs outside the measured request path.
                    if log_mode:
                        threading.Thread(target=drain, args=(proc.stdout,), daemon=True).start()
                check(0 < port <= 65535, "invalid port")
                client = Client(port, auth, sample, proc.pid)
                while True:
                    try:
                        client.request("HEAD", "/missing", (401,), authenticated=False, realm=challenge)
                        break
                    except ConnectionRefusedError:
                        if args.server != "apache" or CLOCK() - started >= 5:
                            raise
                        time.sleep(0.001)
                if args.server == "blood-dav":
                    client.auth = Digest(client.challenge, pair)
                sample["auth"] = "Digest SHA-256" if isinstance(client.auth, Digest) else "Basic"
                client.request("HEAD", "/missing", (404,))
                if isinstance(client.auth, Digest):
                    # Give each independent client its own server challenge. A slow
                    # worker must not fall behind other workers on a shared counter.
                    for _ in range(1, clients):
                        peer = Client(port, None, sample, proc.pid)
                        peer.lock = client.lock
                        peer.request("HEAD", "/missing", (401,), authenticated=False)
                        peer.auth = Digest(peer.challenge, pair)
                        peer.request("HEAD", "/missing", (404,))
                        client.peers.append(peer)
                sample["ready_ms"] = elapsed(started)
                yield client
            finally:
                stop(proc, sample)
                if port and port <= 65535:
                    with socket.socket() as probe:
                        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        probe.bind((HOST, port))
                sample["release_ms"] = elapsed(started)


def lifecycle(c, _):
    c.put("/check", b"hi")
    c.get("/check", b"hi")


def conditions(c, _):
    # Record both rejection status and actual stored bytes. A failed duplicate
    # create cannot contaminate the separate stale-write case.
    report = c.sample["conditions"] = {}
    create = {"If-None-Match": "*"}
    observed = (200, 201, 204, 412)
    c.request("PUT", "/duplicate", (201,), body=b"first", headers=create)
    c.request("PUT", "/duplicate", observed, body=b"other", headers=create,
              observe="duplicate_status")
    report["first_preserved"] = c.request("GET", "/duplicate", (200,))[0] == b"first"
    c.put("/version", b"first")
    first = c.get("/version", b"first")
    check(first and first.startswith('"') and first.endswith('"'), "missing strong ETag")
    condition = {"If-Match": first}
    c.request("PUT", "/version", observed, body=b"later", headers=condition,
              observe="current_status")
    second = c.get("/version", b"later")
    check(second and second != first, "unchanged ETag")
    c.request("PUT", "/version", observed, body=b"stale", headers=condition,
              observe="stale_status")
    report["newer_preserved"] = c.request("GET", "/version", (200,))[0] == b"later"
    check(report["duplicate_status"] == 412 and report["first_preserved"] and
          report["current_status"] in (200, 204) and report["stale_status"] == 412 and
          report["newer_preserved"], "unexpected conditional write results")


def payload(index):
    return index.to_bytes(8, "big") * 512


def small(c, spec):
    count = spec["files"]
    for i in range(count):
        c.put(f"/file-{i}", payload(i), label="create")
    for i in range(count):
        name = f"/file-{i}"
        c.get(name, payload(i), label="read")
        changed = payload(i + count)
        c.put(name, changed, replace=True, label="replace")
        c.get(name, changed, label="verify_replace")
        c.request("DELETE", name, (200, 204), label="delete")
        c.request("HEAD", name, (404,), label="verify_delete")


def listing(c, spec):
    count = spec["entries"]
    for i in range(count):
        c.put(f"/file-{i}", payload(i))
    expected = {f"/file-{i}" for i in range(count)} | {"/"}
    for _ in range(spec["repeats"]):
        body, _ = c.request("PROPFIND", "/", (207,), headers={"Depth": "1"}, label="list")
        root = ET.fromstring(body)
        check(root.tag == DAV + "multistatus", "wrong XML root")
        seen = set()
        for item in root.findall(DAV + "response"):
            href = urllib.parse.urlsplit(item.findtext(DAV + "href", "")).path
            check(href not in seen, "duplicate href")
            seen.add(href)
            props = [ps.find(DAV + "prop") for ps in item.findall(DAV + "propstat")
                     if " 200 " in ps.findtext(DAV + "status", "")]
            name = "resourcetype/" + DAV + "collection" if href == "/" else "getcontentlength"
            matches = [prop.find(DAV + name) for prop in props if prop is not None]
            check(any(m is not None and (href == "/" or m.text == "4096") for m in matches),
                  f"wrong properties for {href}")
        check(seen == expected, "incomplete listing")


def blocks(size, iteration):
    for offset in range(0, size, 65536):
        yield (iteration.to_bytes(4, "big") + offset.to_bytes(4, "big")) * 8192


def transfer(c, spec):
    total = spec["size"]
    for i in range(spec["transfers"]):
        c.request("PUT", "/blob", (201,), body=blocks(total, i),
                  headers={"Content-Length": str(total)}, label="upload")
        c.request("GET", "/blob", (200,), verify=blocks(total, i), label="download")
        c.request("DELETE", "/blob", (200, 204))
    c.sample["throughput_mib_s"] = {
        key: round(total * spec["transfers"] * 1000 / MIB / sum(times), 3)
        for key, times in c.sample["latencies_ms"].items()
    }


def mixed(c, spec):
    gate = threading.Barrier(spec["clients"], timeout=15)

    def worker(index):
        client = c.worker(index)
        name = f"/client-{index}"
        gate.wait()
        for i in range(spec["rounds"]):
            data = payload(index * spec["rounds"] + i)
            client.put(name, data, replace=i > 0, label="write")
            for _ in range(3):
                client.get(name, data, label="read")

    with concurrent.futures.ThreadPoolExecutor(spec["clients"]) as pool:
        list(pool.map(worker, range(spec["clients"])))


def trial(args, mode, spec, fn):
    sample = {"latencies_ms": {}}
    begin = CLOCK()
    try:
        clients = spec["clients"] if fn == mixed else 1
        with server(args, mode, sample, clients) as client:
            if fn != lifecycle:
                sample["idle_rss_bytes"] = idle_bytes(client.pid)
            start = CLOCK()
            fn(client, spec)
            sample["work_ms"] = elapsed(start)
        sample["result"] = "ok"
    except Unsupported as exc:
        sample.update(result="unsupported", reason=str(exc))
    except Exception as exc:
        sample.update(result="failed", reason=f"{type(exc).__name__}: {exc}")
    sample["total_ms"] = elapsed(begin)
    if sample["result"] == "ok":
        latencies = sample["latencies_ms"]
        sample["percentiles_ms"] = {k: summary(v) for k, v in latencies.items()}
        if fn in (small, mixed):
            n = sum(len(rows) for rows in latencies.values())
            sample["verified_requests_s"] = round(1000*n / sample["work_ms"], 3)
    return sample


def suite(args, mode, config):
    result = {}
    for fn in (lifecycle, conditions, small, listing, transfer, mixed):
        if fn.__name__ not in args.only:
            continue
        cases = [{}]
        if fn == mixed:
            cases = [{"clients": n} for n in (1, 8, 32)]
        if fn == listing:
            cases = [{"entries": n} for n in config["listings"]]
        for case in cases:
            key = fn.__name__ + "".join(f"-{n}" for n in case.values())
            count = config["cycles"] if fn == lifecycle else 1
            samples = []
            for _ in range(count):
                row = trial(args, mode, {**config, **case}, fn)
                samples.append(row)
                if len(samples) == 1 and row["result"] != "ok":
                    break
            state = "failed" if any(r["result"] == "failed" for r in samples) else samples[0]["result"]
            result[key] = dict(result=state, samples=samples)
            if state == "ok" and fn == lifecycle:
                result[key]["summary"] = {k: summary([s[k] for s in samples])
                                          for k in ("announce_ms", "ready_ms", "stop_ms", "total_ms", "cpu_ms", "peak_rss_bytes")
                                          if k in samples[0]}
            reason = next((s["reason"] for s in samples if s.get("reason")), "")
            print(f"{mode} {key} {state} {reason}".rstrip(), file=sys.stderr)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--mode", choices=("disk", "memory", "both"), default="both")
    parser.add_argument("--full", action="store_true", help="1,000 lifecycles, 10k files and 1 GiB transfers")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cycles", type=int, help="override lifecycle sample count")
    parser.add_argument("--only", nargs="+", choices=GROUPS, default=GROUPS)
    parser.add_argument("--server", choices=SERVERS, default="blood-dav")
    parser.add_argument("--adapter", type=Path, help="local launcher for a selected reference server")
    parser.add_argument("--version-label", help="pinned version and build configuration")
    args = parser.parse_args()
    check_args(parser, args)
    args.binary = args.binary.resolve(strict=True)
    if args.adapter:
        args.adapter = args.adapter.resolve(strict=True)
    config = (FULL if args.full else QUICK).copy()
    if args.cycles is not None:
        if args.cycles < 1:
            parser.error("--cycles must be positive")
        config["cycles"] = args.cycles
    modes = ("disk", "memory") if args.mode == "both" else (args.mode,)
    report = dict(schema=1, server=args.server, version=args.version_label,
                  started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  platform=platform.platform(), architecture=platform.machine(),
                  logical_cpus=os.cpu_count(), driver_python=platform.python_version(),
                  driver_sha256=digest(Path(__file__)),
                  launcher_sha256=digest(Path(__file__).with_name("launchers.py")),
                  binary_bytes=args.binary.stat().st_size, binary_sha256=digest(args.binary),
                  adapter_sha256=digest(args.adapter) if args.adapter else None,
                  full=args.full, config=config,
                  runs={mode: suite(args, mode, config) for mode in modes})
    data = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(data)
    else:
        print(data, end="")
    return int(any(r["result"] == "failed" for m in report["runs"].values() for r in m.values()))


if __name__ == "__main__":
    sys.exit(main())
