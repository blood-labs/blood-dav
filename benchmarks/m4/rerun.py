"""Repeat the unauthenticated macOS disk comparison using preinstalled tools."""
import argparse
import ctypes
import http.client
import json
import os
import random
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from time import perf_counter_ns as clock, sleep
from urllib.parse import unquote, urlsplit

import psutil

from servers import HOST, SERVERS, sizes, start

SEED = 20261229
DAV = "{DAV:}"
SUCCESS = (200, 201, 204)
rng = random.Random(SEED)
SMALL = [rng.randbytes(4096) for _ in range(2)]
LARGE = [rng.randbytes(1 << 20) for _ in range(2)]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def exchange(port, method, path="/", data=None, extra=None, connected=None):
    conn = connected or http.client.HTTPConnection(HOST, port, timeout=5)
    headers = {"Connection": "close", "Accept-Encoding": "identity"}
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    headers.update(extra or {})
    try:
        conn.request(method, path, body=data, headers=headers)
        with conn.getresponse() as response:
            body = response.read()
            length = response.getheader("Content-Length")
            require(length is None or len(body) == int(length), "wrong response length")
            return response.status, {k.lower(): v for k, v in response.getheaders()}, body
    finally:
        conn.close()


def validate_xml(reply, child=False):
    code, headers, body = reply
    require(code == 207, f"PROPFIND HTTP {code}")
    media = headers.get("content-type", "").lower().split(";")[0].strip()
    require(media in ("text/xml", "application/xml"), "wrong XML media type")
    xml = ET.fromstring(body)
    require(xml.tag == DAV + "multistatus", "missing DAV multistatus")
    responses = xml.findall(DAV + "response")
    require(child or len(responses) == 1, "Depth 0 response count")
    by_path = {}
    for item in responses:
        href = item.findtext(DAV + "href")
        require(href is not None, "missing href")
        props = [p.find(DAV + "prop") for p in item.findall(DAV + "propstat")
                 if p.findtext(DAV + "status", "").split()[1:2] == ["200"]]
        by_path[unquote(urlsplit(href).path)] = [p for p in props if p is not None]
    collection = DAV + "resourcetype/" + DAV + "collection"
    require(any(p.find(collection) is not None for p in by_path.get("/", [])), "missing root")
    if child:
        require(any(p.find(DAV + "resourcetype") is not None and p.find(collection) is None
                    for p in by_path.get("/ready.bin", [])), "missing file")


def first(proc, port, t, prop, sample):
    while True:
        require(proc.poll() is None and clock() - t < 5_000_000_000, "startup failed")
        conn = http.client.HTTPConnection(HOST, port, timeout=5)
        try:
            conn.connect()
            break
        except ConnectionRefusedError:
            conn.close()
            sleep(.0005)
    connected = clock()
    if prop:
        validate_xml(exchange(port, "PROPFIND", extra={"Depth": "0"}, connected=conn))
    else:
        status, _, data = exchange(port, "GET", "/ready.bin", connected=conn)
        require(status == 200 and data == SMALL[0], "initial GET failed")
    sample.extend([connected - t, clock() - t])


def readback(port, root, path, expected):
    code, _, body = exchange(port, "GET", path)
    f = root / path[1:]
    return [code == 200 and body == expected, f.is_file() and f.read_bytes() == expected]


def seed(port, root, path, data):
    require(exchange(port, "PUT", path, data)[0] in SUCCESS, "setup PUT")
    code, headers, body = exchange(port, "GET", path)
    require(code == 200 and body == data and (root / path[1:]).read_bytes() == data, "setup GET")
    return headers.get("etag", "")


def condition(port, root, case):
    path = "/" + case + ".bin"
    old, new = SMALL[0], SMALL[1] if case == "same_size" else SMALL[1] + b"+"
    reused = None
    if case != "create_only_new":
        tag = seed(port, root, path, old)
    if case.startswith("create_only"):
        headers = {"If-None-Match": "*"}
    elif case == "mismatch":
        headers = {"If-Match": '"definitely-not-current"'}
    else:
        if tag.startswith("W/"):
            sleep(1.15)
            code, fields, body = exchange(port, "GET", path)
            require(code == 200 and body == old, "changed during validator wait")
            tag = fields.get("etag", "")
        require(tag.startswith('"'), "no strong ETag")
        headers = {"If-Match": tag}
        if case in ("stale", "same_size"):
            reused = seed(port, root, path, new) == tag
            old, new = new, old
    expected = new if case in ("create_only_new", "match") else old
    code = exchange(port, "PUT", path, new, headers)[0]
    return [code, *readback(port, root, path, expected), reused]


def rejections(port, root, rec, count):
    cases = [("exists", {"If-None-Match": "*"}),
             ("wrong_tag", {"If-Match": '"definitely-not-current"'})]
    if rec["trial"] % 2 == 0:
        cases.reverse()
    for name, headers in cases:
        path = "/reject-" + name + ".bin"
        seed(port, root, path, SMALL[0])
        times = []
        for i in range(-2, count):
            t = clock()
            code = exchange(port, "PUT", path, SMALL[1], headers)[0]
            elapsed = clock() - t
            matches = readback(port, root, path, SMALL[0])
            if code != 412 or not all(matches):
                rec[name] = {"failed": [code, *matches]}
                break
            if i >= 0:
                times.append(elapsed)
        else:
            rec[name] = {"times": times}


def batch(actor, port, root, op, corpus, count):
    path = "/" + op + ".bin"

    def once(i):
        if op == "PF0":
            t = clock()
            validate_xml(exchange(port, "PROPFIND", extra={"Depth": "0"}))
            return clock() - t
        data = corpus[i % 2]
        t = clock()
        put = exchange(port, "PUT", path, data)
        elapsed = clock() - t
        require(put[0] in SUCCESS, f"PUT failed with HTTP {put[0]}")
        t = clock()
        code, _, body = exchange(port, "GET", path)
        require(code == 200 and body == data, "GET failed or bytes differ")
        get_time = clock() - t
        require((root / path[1:]).read_bytes() == data, "incorrect file on disk")
        return [elapsed, get_time, put[0]]

    once(0)
    once(1)
    before = actor.cpu_times()
    samples = [once(i) for i in range(count)]
    after = actor.cpu_times()
    cpu = round(1e9 * ((after.user - before.user) + (after.system - before.system)))
    return {"cpu": cpu, "times" if op == "PF0" else "pairs": samples}


def work(actor, port, root, rec, small, large):
    checks = rec["checks"] = {}
    for depth in (0, 1):
        reply = exchange(port, "PROPFIND", extra={"Depth": str(depth)})
        try:
            validate_xml(reply, child=depth == 1)
            valid = True
        except (ValueError, ET.ParseError):
            valid = False
        checks[f"depth{depth}"] = [reply[0], valid]
    ops = [("4KiB", SMALL, small), ("1MiB", LARGE, large)]
    if checks["depth0"][1]:
        ops.append(("PF0", None, small))
    offset = (rec["trial"] - 1) % len(ops)
    for op, data, n in ops[offset:] + ops[:offset]:
        rec[op] = batch(actor, port, root, op, data, n)
    for key in ("create_only_new", "create_only_existing", "mismatch", "match", "stale"):
        checks[key] = condition(port, root, key)


def idle(actor, rec):
    # Darwin RUSAGE_INFO_V2 starts with a 16-byte UUID, then 18 uint64 values.
    # ri_phys_footprint is the eighth uint64 after the UUID (sys/resource.h).
    usage = (ctypes.c_uint64 * 20)()
    query = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage
    t = clock()
    for delay in (.25, .5, 1.0):
        sleep(max(0, delay - (clock() - t) / 1e9))
        require(query(actor.pid, 2, ctypes.byref(usage)) == 0, "proc_pid_rusage failed")
        rec.update(rss=actor.memory_info().rss, physical=usage[9])
        actor.num_threads()


def measure(args, name, phase, run, trial, stream):
    rec = dict(server=name, kind=phase, trial=trial)
    if phase != "STREAM":
        rec["run"] = run
    sample = []
    prop = phase == "PROPFIND"
    with tempfile.TemporaryDirectory(prefix="m4-dav-") as tmp:
        d = Path(tmp).resolve()
        root = d / "root"
        with start(name, d, args, None if prop else SMALL[0], sample) as (proc, port, t):
            first(proc, port, t, prop, sample)
            if phase == "WORK":
                work(psutil.Process(proc.pid), port, root, rec, 20, 5)
            elif phase == "REJECT":
                rejections(port, root, rec, 20)
            elif phase == "REVALIDATE":
                rec["checks"] = {"same_size": condition(port, root, "same_size")}
            elif phase == "STREAM":
                actor = psutil.Process(proc.pid)
                idle(actor, rec)
                rec["4MiB"] = batch(actor, port, root, "stream", stream, 5)
    if phase in ("GET", "PROPFIND"):
        return sample
    require(sample[-1] is not None, "SIGTERM timeout outside lifecycle")
    return rec


def records(args):
    # Each pass resets the shuffle seed. Only the third pass omits warm work.
    for run in range(1, 2 if args.smoke else 4):
        order = random.Random(SEED)
        phases = ["GET", "PROPFIND"]
        if run < 3:
            phases.extend(["WORK", "REJECT", "REVALIDATE"])
        for phase in phases:
            names = [n for n in args.servers if not (phase == "PROPFIND" and n == "nginx")]
            lifecycle = phase in ("GET", "PROPFIND")
            groups = {name: [] for name in names}
            count = 1 if args.smoke else (35 if lifecycle else 5)
            for trial in range(1, count + 1):
                order.shuffle(names)
                for name in names:
                    row = measure(args, name, phase, run, trial, None)
                    if lifecycle:
                        groups[name].append(row)
                    else:
                        yield row
            if lifecycle:
                for name, samples in groups.items():
                    yield dict(server=name, run=run, kind=phase, samples=samples)
    order = random.Random(SEED)
    payload = random.Random(SEED)
    stream = [payload.randbytes(4 << 20) for _ in range(2)]
    names = list(args.servers)
    for trial in range(1, 2 if args.smoke else 6):
        order.shuffle(names)
        for name in names:
            yield measure(args, name, "STREAM", None, trial, stream)
    for name in args.servers:
        yield sizes(name, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blood", type=Path, default=Path("build/blood-dav"))
    parser.add_argument("--bin-dir", type=Path, default=Path("bin"))
    parser.add_argument("--servers", nargs="+", choices=SERVERS, default=SERVERS)
    parser.add_argument("--smoke", action="store_true", help="one round of each workload")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.blood = args.blood.resolve()
    args.bin_dir = args.bin_dir.resolve()
    os.umask(0o077)
    with args.out.open("x") as target:
        for row in records(args):
            print(json.dumps(row, separators=(",", ":")), file=target, flush=True)
