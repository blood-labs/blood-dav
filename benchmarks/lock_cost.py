"""Compare default and persistent disk locks on disposable loopback roots."""
import argparse
from contextlib import closing
import http.client
import math
from pathlib import Path
import re
import select
import statistics
import subprocess
import tempfile
from time import perf_counter_ns
import xml.etree.ElementTree as ET

LOCK = b'<lockinfo xmlns="DAV:"><lockscope><exclusive/></lockscope><locktype><write/></locktype></lockinfo>'


def trial(binary, root, persistent, seed=False):
    command = [binary, root, "--port", "0"]
    if persistent:
        command.append("--persist-locks")
    start = perf_counter_ns()
    with subprocess.Popen(command, env={"PATH": "/usr/bin:/bin"}, stdout=subprocess.PIPE) as proc:
        try:
            assert select.select([proc.stdout], [], [], 5)[0]
            url = re.fullmatch(rb"http://127\.0\.0\.1:(\d+)/", proc.stdout.readline().strip())
            assert url
            with closing(http.client.HTTPConnection("127.0.0.1", int(url[1]), timeout=5)) as conn:
                def call(method, path, code=200, data=None, **headers):
                    conn.request(method, path, data, headers)
                    with conn.getresponse() as reply:
                        result = reply.read()
                        assert reply.status == code, (method, reply.status)
                        return reply.headers, result

                if seed:
                    call("LOCK", "/held", data=LOCK)
                    return
                _, xml = call("PROPFIND", "/held", 207, Depth="0")
                found = ET.fromstring(xml).find(".//{DAV:}activelock")
                assert (found is not None) == persistent
                discovered = perf_counter_ns()
                headers, _ = call("LOCK", "/edit", data=LOCK)
                acquired = perf_counter_ns()
                token = headers["Lock-Token"]
                call("LOCK", "/edit", If=f"({token})")
                refreshed = perf_counter_ns()
                call("UNLOCK", "/edit", 204, **{"Lock-Token": token})
                released = perf_counter_ns()
                return (discovered - start, acquired - discovered, refreshed - acquired, released - refreshed)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            assert proc.returncode == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve(strict=True)
    samples = {False: [], True: []}
    with tempfile.TemporaryDirectory() as tmp:
        for enabled in samples:
            root = Path(tmp) / str(enabled)
            root.mkdir()
            for name in ("held", "edit"):
                (root / name).write_bytes(b"test")
            trial(binary, root, enabled, seed=True)
        for i in range(36):
            for enabled in (i % 2 == 0, i % 2 == 1):
                values = trial(binary, Path(tmp) / str(enabled), enabled)
                if i:
                    samples[enabled].append(values)
    for enabled, runs in samples.items():
        for label, values in zip(("startup+PROPFIND", "LOCK", "refresh", "UNLOCK"), zip(*runs)):
            p95 = sorted(values)[math.ceil(.95 * len(values)) - 1]
            print(f"persist={enabled} {label} median {statistics.median(values)/1e6:.3f} ms p95 {p95/1e6:.3f} ms")
