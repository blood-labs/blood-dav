"""Alternate two release binaries on the same disposable in-memory workloads."""
import argparse
from collections import defaultdict
from contextlib import closing
import http.client
from pathlib import Path
import re
import select
from statistics import median
import subprocess
from time import perf_counter_ns
import xml.etree.ElementTree as ET


PAYLOAD = bytes(range(256)) * 32768
RANGE = {"Range": "bytes=1048576-1052671"}
QUERY = b'<propfind xmlns="DAV:"><prop><getetag/></prop></propfind>'
SIBLINGS = 1000


def trial(binary, samples):
    cmd = [binary, "--memory", "--port", "0"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, env={"PATH": "/usr/bin:/bin"}) as proc:
        try:
            if not select.select([proc.stdout], [], [], 5)[0]:
                raise TimeoutError("server startup")
            url = re.fullmatch(rb"http://127\.0\.0\.1:(\d+)/", proc.stdout.readline().strip())
            if not url:
                raise RuntimeError("expected a loopback URL")
            with closing(http.client.HTTPConnection("127.0.0.1", int(url[1]), timeout=10)) as conn:
                exercise(conn, samples)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            if proc.returncode:
                raise RuntimeError(f"server exit {proc.returncode}")


def exercise(conn, samples):
    def call(method, path, code, data=None, *, sample=None, **headers):
        start = perf_counter_ns()
        conn.request(method, path, data, headers)
        with conn.getresponse() as response:
            result = response.read()
            duration = perf_counter_ns() - start
            if response.status != code:
                raise RuntimeError((method, path, response.status, code))
            if sample:
                samples[sample].append(duration / 1e6)
            return result

    call("PUT", "/large", 201, PAYLOAD)
    call("MKCOL", "/docs", 201)
    for i in range(SIBLINGS):
        call("PUT", f"/docs/{i}", 201, b"data", **{"Content-Type": "text/plain"})

    for i in range(31):
        data = call("GET", "/large", 206, sample="range" if i else None, **RANGE)
        if data != PAYLOAD[1048576:1052672]:
            raise ValueError("wrong range bytes")
        call("COPY", "/docs/0", 201, Destination="/copy", sample="copy" if i else None)
        call("MOVE", "/copy", 201, Destination="/moved", sample="move" if i else None)
        if call("GET", "/moved", 200) != b"data":
            raise ValueError("wrong moved bytes")
        call("DELETE", "/moved", 204, sample="delete" if i else None)
        call("GET", "/moved", 404)

    for i in range(11):
        data = call("PROPFIND", "/docs", 207, QUERY, Depth="1", sample="list" if i else None)
        root = ET.fromstring(data)
        # The directory itself may carry a 404 propstat for getetag.
        children = {node.findtext("{DAV:}href"): node.findtext(".//{DAV:}getetag")
                    for node in root.findall("{DAV:}response")}
        if len(children) != SIBLINGS + 1 or "/docs/" not in children or not all(
                children.get(f"/docs/{index}") for index in range(SIBLINGS)):
            raise ValueError("incomplete listing")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    runs = [(args.before.resolve(), defaultdict(list)), (args.after.resolve(), defaultdict(list))]
    for _ in range(4):
        for binary, samples in runs:
            trial(binary, samples)
        runs.reverse()
    print("operation samples per build / median milliseconds before and after")
    (_, before), (_, after) = runs
    for operation in before:
        print(operation, len(before[operation]), f"{median(before[operation]):.4f}", f"{median(after[operation]):.4f}")


if __name__ == "__main__":
    main()
