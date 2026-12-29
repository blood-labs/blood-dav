#!/usr/bin/env python3
"""Interleave anonymous WebDAV fixtures on one unprivileged Linux runner. See ci.md."""
import argparse
import hashlib
import http.client
import itertools
import json
import math
import os
from pathlib import Path
import platform
import random
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET

HOST = "127.0.0.1"
SERVERS = ("blood-dav", "rclone", "apache")
FILES = {f"/file-{i}": bytes([i]) * 4096 for i in range(10)}
DAV = "{DAV:}"
FIND = b'<D:propfind xmlns:D="DAV:"><D:prop><D:resourcetype/></D:prop></D:propfind>'
CLOCK = time.perf_counter_ns
METRICS = ("ready_ms", "work_ms", "stop_ms", "total_ms", "cpu_ms",
           "idle_rss_bytes", "peak_rss_bytes")


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def rss(pid, field):
    # wait4.ru_maxrss on Linux can include the Python parent's pre-exec pages.
    with Path(f"/proc/{pid}/status").open() as status:
        for line in status:
            if line.startswith(field + ":"):
                _, kib, unit = line.split()
                require(unit == "kB" and int(kib) > 0, f"invalid {field}")
                return int(kib) * 1024
    raise ValueError(f"unavailable {field}")


def ms(start):
    return round((CLOCK() - start) / 1_000_000, 5)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def environment(tmp):
    env = dict(PATH=os.defpath, LC_ALL="C", HOME=str(tmp), TMPDIR=str(tmp))
    if "LD_LIBRARY_PATH" in os.environ:
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    return env


def command(name, binary, root, port, modules, mpm):
    if name == "blood-dav":
        return [binary, root, "--port", str(port)]
    if name == "rclone":
        return [binary, "serve", "webdav", root, "--addr", f"{HOST}:{port}",
                "--config", "/dev/null", "--cache-dir", root.parent, "--log-level", "ERROR"]
    # Ubuntu apache2-bin: unixd is built in. -X keeps the chosen MPM in one process.
    conf = root.parent / "apache.conf"
    loads = "\n".join(f'LoadModule {mod}_module "{modules}/mod_{mod}.so"' for mod in
                      (f"mpm_{mpm}", "authz_core", "dav", "dav_fs"))
    conf.write_text(f'''ServerRoot "{root.parent}"
{loads}
ServerName {HOST}
Listen {HOST}:{port}
User #{os.geteuid()}
Group #{os.getegid()}
DefaultRuntimeDir "{root.parent}"
PidFile apache.pid
ErrorLog errors.log
DavLockDB locks
DocumentRoot "{root}"
<Directory />
    Require all denied
</Directory>
<Directory "{root}">
    Options None
    AllowOverride None
    Require all granted
    DAV On
</Directory>
''')
    return [binary, "-X", "-f", conf]


class Client:
    def __init__(self, port):
        self.port = port
        self.count = 0

    def request(self, method, path, body=None, expected=None, **headers):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers={"Connection": "close", **headers})
            with conn.getresponse() as reply:
                data = reply.read()
                self.count += 1
                if expected is not None:
                    require(reply.status in expected, f"{method} {path}: HTTP {reply.status}")
                return reply.status, data, reply.getheader("ETag")
        finally:
            conn.close()

    def listing(self, depth):
        _, data, _ = self.request("PROPFIND", "/", FIND, (207,), Depth=str(depth),
                                  **{"Content-Type": "application/xml"})
        tree = ET.fromstring(data)
        require(tree.tag == DAV + "multistatus", "invalid DAV multistatus")
        found = {}
        for item in tree.findall(DAV + "response"):
            path = urllib.parse.urlsplit(item.findtext(DAV + "href", "")).path
            require(path not in found, "duplicate href")
            for propstat in item.findall(DAV + "propstat"):
                kind = propstat.find(DAV + "prop/" + DAV + "resourcetype")
                if kind is not None and propstat.findtext(DAV + "status", "").split()[1:2] == ["200"]:
                    found[path] = kind.find(DAV + "collection") is not None
                    break
            require(path in found, f"no successful DAV resourcetype for {path}")
        expected = {"/": True}
        if depth:
            expected.update(dict.fromkeys(FILES, False))
        require(found == expected, f"incorrect Depth {depth} listing")

    def fixture(self, root):
        for path, payload in FILES.items():
            self.request("PUT", path, payload, (201,))
        self.listing(1)
        for path, payload in FILES.items():
            _, data, _ = self.request("GET", path, expected=(200,))
            require(data == payload, f"GET bytes differ on {path}")
            self.request("DELETE", path, expected=(204,))
            self.request("GET", path, expected=(404,))
        require(all(not (root / path[1:]).exists() for path in FILES), "file remains on disk")
        require(self.count == 42, f"unexpected request count {self.count}")

    def validators(self, row):
        # Keep a failed create probe independent of the stale-overwrite probe.
        self.request("PUT", "/create", b"first", (201,))
        row["duplicate_status"] = self.request("PUT", "/create", b"duplicate",
                                               **{"If-None-Match": "*"})[0]
        row["first_preserved"] = self.request("GET", "/create", expected=(200,))[1] == b"first"
        self.request("PUT", "/mismatch", b"saved", (201,))
        row["mismatch_status"] = self.request("PUT", "/mismatch", b"discard",
                                              **{"If-Match": '"never-issued"'})[0]
        row["mismatch_preserved"] = self.request("GET", "/mismatch", expected=(200,))[1] == b"saved"
        self.request("PUT", "/version", b"one", (201,))
        _, data, etag = self.request("GET", "/version", expected=(200,))
        require(data == b"one", "incorrect initial representation")
        row["strong_etag"] = bool(etag and etag.startswith('"') and etag.endswith('"'))
        if not row["strong_etag"]:
            row["skipped"] = "current and stale If-Match require an immediately usable strong ETag"
            row["etag"] = "weak" if etag and etag.startswith('W/"') else "missing or invalid"
        else:
            headers = {"If-Match": etag}
            row["current_status"] = self.request("PUT", "/version", b"second", **headers)[0]
            _, data, current = self.request("GET", "/version", expected=(200,))
            row["current_written"] = data == b"second"
            row["etag_updated"] = bool(current and current != etag)
            row["stale_status"] = self.request("PUT", "/version", b"stale", **headers)[0]
            row["second_preserved"] = self.request("GET", "/version", expected=(200,))[1] == b"second"
        row["passed"] = (row["duplicate_status"] == 412 and row["first_preserved"]
                         and row["mismatch_status"] == 412 and row["mismatch_preserved"]
                         and row["strong_etag"] and row["current_status"] in (200, 204)
                         and row["current_written"] and row["etag_updated"]
                         and row["stale_status"] == 412 and row["second_preserved"])


def stop(proc, pidfd, row):
    # wait4 must own the unreaped child. Popen.poll()/terminate() may consume its usage.
    started = CLOCK()
    exited = bool(select.select([pidfd], [], [], 0)[0])
    if not exited:
        os.kill(proc.pid, signal.SIGTERM)
    forced = not select.select([pidfd], [], [], 5)[0]
    if forced:
        os.kill(proc.pid, signal.SIGKILL)
    _, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    row.update(stop_ms=ms(started), exit=proc.returncode, forced_stop=forced,
               cpu_ms=round((usage.ru_utime + usage.ru_stime) * 1000, 5))
    require(not exited and not forced and proc.returncode in (0, -signal.SIGTERM, 143),
            f"unexpected exit {proc.returncode}, early={exited}, forced={forced}")


def exercise(proc, port, root, row, validate):
    try:
        pidfd = os.pidfd_open(proc.pid)
    except OSError:
        proc.kill()
        raise
    client = Client(port)
    try:
        deadline = CLOCK() + 5_000_000_000
        while True:
            try:
                client.listing(0)
                break
            except ConnectionRefusedError:
                require(CLOCK() < deadline, "listener timed out")
                require(not select.select([pidfd], [], [], 0.00025)[0], "exit before readiness")
        row["ready_ms"] = ms(row.pop("_launch"))
        row["idle_rss_bytes"] = rss(proc.pid, "VmRSS")
        start = CLOCK()
        if validate:
            client.validators(row)
        else:
            client.fixture(root)
        row["work_ms"] = ms(start)
        row["peak_rss_bytes"] = rss(proc.pid, "VmHWM")
    finally:
        row["requests"] = client.count
        try:
            stop(proc, pidfd, row)
        finally:
            os.close(pidfd)
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((HOST, port))
            row["port_released"] = True


def trial(args, name, binary, validate=False):
    row = {"result": "failed"}
    started = CLOCK()
    try:
        with tempfile.TemporaryDirectory(dir=args.output.parent, prefix="dav-") as workspace:
            tmp = Path(workspace)
            root = tmp / "files"
            root.mkdir()
            with socket.socket() as probe:
                probe.bind((HOST, 0))
                port = probe.getsockname()[1]
            cmd = command(name, binary, root, port, args.modules, args.apache_mpm)
            env = environment(tmp)
            with (tmp / "diagnostic").open("wb") as log:
                row["_launch"] = CLOCK()
                with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=log, cwd=tmp, env=env, start_new_session=True) as proc:
                    try:
                        exercise(proc, port, root, row, validate)
                    except Exception:
                        for path in (tmp / "diagnostic", tmp / "errors.log"):
                            if path.exists():
                                msg = path.read_text(errors="replace").strip().replace(str(tmp), "<tmp>")
                                if msg:
                                    row[path.name] = msg[-512:]
                        raise
        require(not tmp.exists(), "test directory remains")
        row["result"] = "ok"
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
    row["total_ms"] = ms(started)
    row.pop("_launch", None)
    return row


def summary(values):
    data = sorted(values)
    return {f"p{p}": data[math.ceil(len(data) * p / 100) - 1] for p in (50, 95, 99)}


def identify(binary, flag, parent):
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        version = subprocess.check_output([binary, flag], env=environment(tmp), cwd=tmp,
                                          text=True, stderr=subprocess.STDOUT, timeout=10)
    return dict(version=version.strip().splitlines()[0], bytes=binary.stat().st_size,
                sha256=digest(binary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=Path("build/blood-dav"))
    parser.add_argument("--rclone", type=Path, required=True)
    parser.add_argument("--apache", type=Path, required=True)
    parser.add_argument("--apache-mpm", choices=("prefork", "event"), default="prefork")
    parser.add_argument("--modules", type=Path, required=True)
    parser.add_argument("--cycles", type=int, default=36)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or os.geteuid() == 0 or not hasattr(os, "pidfd_open"):
        parser.error("requires unprivileged Linux with pidfds")
    if args.cycles < 1:
        parser.error("cycles must be positive")
    args.output = args.output.resolve()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.modules = args.modules.resolve()
    tools = dict(zip(SERVERS, (args.binary, args.rclone, args.apache)))
    report = dict(schema=1, commit=os.getenv("GITHUB_SHA"), run=os.getenv("GITHUB_RUN_ID"),
                  attempt=os.getenv("GITHUB_RUN_ATTEMPT"), image=os.getenv("ImageOS"),
                  image_version=os.getenv("ImageVersion"), architecture=platform.machine(),
                  kernel=platform.release(), python=platform.python_version(),
                  cpus=len(os.sched_getaffinity(0)), cycles=args.cycles, seed=4918,
                  started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  driver_sha256=digest(Path(__file__)),
                  workload=dict(auth="none", storage="disk", connections="close", files=len(FILES),
                                bytes_per_file=4096, requests=42, apache=f"{args.apache_mpm} -X"),
                  results={}, order=[])
    for name, flag in zip(SERVERS, ("--version", "version", "-v")):
        binary = tools[name] = tools[name].resolve()
        result = report["results"][name] = dict(samples=[])
        try:
            result.update(identify(binary, flag, args.output.parent))
            result["validators"] = trial(args, name, binary, validate=True)
        except (OSError, subprocess.SubprocessError) as exc:
            result["setup_error"] = str(exc)
            result["validators"] = dict(result="not run")
    rng = random.Random(report["seed"])
    while len(report["order"]) < args.cycles:
        block = list(itertools.permutations(SERVERS))
        rng.shuffle(block)
        for order in block[:args.cycles - len(report["order"])]:
            report["order"].append(order)
            for name in order:
                result = report["results"][name]
                if "setup_error" not in result:
                    result["samples"].append(trial(args, name, tools[name]))
    valid = True
    for name, result in report["results"].items():
        rows = result["samples"]
        result["failures"] = sum(s["result"] != "ok" for s in rows)
        result["not_run"] = args.cycles - len(rows)
        if result["failures"] == result["not_run"] == 0:
            result["summary"] = {m: summary([s[m] for s in rows]) for m in METRICS}
        valid &= "summary" in result and result["validators"]["result"] == "ok"
        print(name, result.get("version", result.get("setup_error")), "failures", result["failures"],
              "not run", result["not_run"], "validators", result["validators"].get("passed"),
              result.get("summary"))
    report["valid"] = valid
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return int(not valid)


if __name__ == "__main__":
    sys.exit(main())
