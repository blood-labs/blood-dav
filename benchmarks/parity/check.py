"""Opt-in DAV behavior checks on disposable, anonymous disk roots."""
import argparse
import hashlib
import http.client
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from importlib.metadata import version
from pathlib import Path
from urllib.parse import unquote, urlsplit

# The existing server recipes use only the standard library. No timing driver.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "m4"))
from servers import HOST, start

DAV = "{DAV:}"
MARK = "{urn:dav-parity}marker"
XML = {"Content-Type": "application/xml; charset=utf-8"}
SRC, DST = "/ready.bin", "/other.bin"
A = bytes(range(256)) * 4
B, C = A[::-1], A[1:] + A[:1]
NAMES = {"blood": "blood-dav", "apache": "Apache", "dufs": "dufs",
         "webdav": "hacdias/webdav", "nginx": "nginx", "rclone": "rclone",
         "wsgidav": "WsgiDAV"}


class Outcome(Exception):
    pass


def check(ok, note, result="different"):
    if not ok:
        raise Outcome(result, note)


def properties(xml, path):
    for response in xml.findall(DAV + "response"):
        href = response.findtext(DAV + "href")
        if href is None or unquote(urlsplit(href).path) != path:
            continue
        for item in response.findall(DAV + "propstat"):
            code = item.findtext(DAV + "status", "").split()[1:2]
            if code == ["200"]:
                yield from item.findall(DAV + "prop")


class Fixture:
    def __init__(self, port, root, record):
        self.port, self.root, self.record = port, root, record

    def request(self, verb, path=SRC, data=None, headers=None):
        conn = http.client.HTTPConnection(HOST, self.port, timeout=5)
        try:
            conn.request(verb, path, data, {"Connection": "close", **(headers or {})})
            with conn.getresponse() as response:
                self.record["http"].append([verb, response.status])
                return response.status, response.headers, response.read()
        finally:
            conn.close()

    def verify(self, path, expected, result="different", note="GET or disk bytes differ"):
        code, headers, body = self.request("GET", path)
        file = self.root / path[1:]
        if expected is None:
            check(code == 404 and not file.exists(), "Expected resource absence", result)
        else:
            via_get = code == 200 and body == expected
            on_disk = file.is_file() and file.read_bytes() == expected
            if not via_get or not on_disk:
                self.record.update(get_matches=via_get, disk_matches=on_disk)
                raise Outcome(result, note)
        return headers.get("ETag", "")

    def files(self):
        folder = "/folder/"
        path = folder + "bytes.bin"
        directory = self.root / folder[1:]
        check(self.request("MKCOL", folder)[0] == 201 and directory.is_dir(),
              "Collection creation failed")
        check(self.request("PUT", path, A)[0] == 201, "Binary creation failed")
        self.verify(path, A)
        check(self.request("DELETE", path)[0] in (200, 204), "File DELETE failed")
        self.verify(path, None)
        check(self.request("DELETE", folder)[0] in (200, 204) and not directory.exists(),
              "Collection DELETE failed")
        # A browser index may still be served at a missing collection URL.
        if self.request("GET", folder)[0] != 404:
            self.record["note"] = "Collection removed on disk, index URL did not return 404"

    def depth(self):
        code, _, body = self.request("PROPFIND", "/", headers={"Depth": "1"})
        check(code == 207, "Expected a multistatus")
        xml = ET.fromstring(body)
        check(xml.tag == DAV + "multistatus", "Wrong XML root")

        def types(path):
            return [elem.find(DAV + "collection") is not None
                    for prop in properties(xml, path) for elem in prop.findall(DAV + "resourcetype")]

        check(True in types("/") and False in types(SRC), "Missing collection or file properties")

    def byte_range(self):
        code, headers, body = self.request("GET", headers={"Range": "bytes=17-86"})
        check(code == 206 and headers.get("Content-Range") == f"bytes 17-86/{len(A)}"
              and body == A[17:87], "Expected 206, Content-Range and exact bytes")

    def transfer(self, verb, preserve=False):
        headers = {"Destination": f"http://{HOST}:{self.port}{DST}"}
        if preserve:
            check(self.request("PUT", DST, B)[0] == 201, "Could not seed destination", "blocked")
            self.verify(DST, B, "blocked")
            headers["Overwrite"] = "F"
        code = self.request(verb, headers=headers)[0]
        if preserve:
            check(code == 412, "Expected 412 for existing destination")
        else:
            check(code in (201, 204), "Destination creation failed")
            if code == 204:
                self.record["note"] = "Returned 204 on new destination"
        self.verify(DST, B if preserve else A)
        self.verify(SRC, A if preserve or verb == "COPY" else None)

    def dead_property(self):
        patch = (b'<D:propertyupdate xmlns:D="DAV:" xmlns:P="urn:dav-parity"><D:set>'
                 b'<D:prop><P:marker>indigo</P:marker></D:prop></D:set></D:propertyupdate>')
        query = (b'<D:propfind xmlns:D="DAV:" xmlns:P="urn:dav-parity">'
                 b'<D:prop><P:marker/></D:prop></D:propfind>')
        code, _, body = self.request("PROPPATCH", data=patch, headers=XML)
        check(code == 207, "Expected PROPPATCH multistatus")

        def props(data, field):
            xml = ET.fromstring(data)
            check(xml.tag == DAV + "multistatus", "Wrong XML root")
            codes = [s.text.split()[1:2] for s in xml.iter(DAV + "status") if s.text]
            self.record[field] = [int(c[0]) for c in codes if c and c[0].isdigit()]
            return list(properties(xml, SRC))

        patch_ok = any(p.find(MARK) is not None for p in props(body, "patch_status"))
        code, _, body = self.request("PROPFIND", data=query, headers={**XML, "Depth": "0"})
        check(code == 207, "Expected property readback multistatus")
        found = any(p.findtext(MARK) == "indigo" for p in props(body, "read_status"))
        check(found, "Marker absent or changed on readback")
        check(patch_ok, "Missing successful marker propstat in PROPPATCH")

    @staticmethod
    def active(body, token, scope):
        for lock in ET.fromstring(body).iter(DAV + "activelock"):
            if (lock.findtext(DAV + "locktoken/" + DAV + "href") == token[1:-1]
                    and lock.find(DAV + "lockscope/" + DAV + scope) is not None
                    and lock.find(DAV + "locktype/" + DAV + "write") is not None):
                return True
        return False

    def acquire(self, scope="exclusive", owner="one", setup=False):
        body = (f'<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:{scope}/></D:lockscope>'
                f'<D:locktype><D:write/></D:locktype><D:owner>{owner}</D:owner></D:lockinfo>')
        code, headers, xml = self.request("LOCK", data=body.encode(),
                                         headers={**XML, "Timeout": "Second-60", "Depth": "0"})
        status = "blocked" if setup else "different"
        token = headers.get("Lock-Token", "").strip()
        check(code == 200, "Lock request declined", status)
        check(re.fullmatch(r"<[^<>\s]+>", token), "No usable Lock-Token", status)
        if not setup:
            check(self.active(xml, token, scope), "No matching active write lock in XML")
        return token

    def conflict(self, setup=False):
        token = self.acquire(setup=True)
        code = self.request("PUT", data=B)[0]
        result = "blocked" if setup else "different"
        self.verify(SRC, A, result, "Tokenless PUT changed locked bytes")
        check(code == 423, "Expected 423 on tokenless write", result)
        return token

    def unlock(self, token):
        check(self.request("UNLOCK", headers={"Lock-Token": token})[0] == 204, "Expected 204 on UNLOCK")

    def release(self):
        # Establish a denied write in this fixture before testing release.
        self.unlock(self.conflict(setup=True))
        check(self.request("PUT", data=B)[0] in (200, 201, 204), "Write after UNLOCK failed")
        self.verify(SRC, B)

    def shared(self):
        one = self.acquire("shared")
        two = self.acquire("shared", "two")
        check(one != two, "Shared lock tokens coincide")
        self.unlock(one)
        self.unlock(two)

    def refresh(self):
        token = self.acquire(setup=True)
        code, _, body = self.request("LOCK", headers={"If": f"({token})", "Timeout": "Second-120"})
        check(code == 200 and self.active(body, token, "exclusive"), "Expected matching refreshed lock")

    def create_only(self):
        headers = {"If-None-Match": "*"}
        check(self.request("PUT", DST, A, headers)[0] == 201, "Create on absent path failed")
        self.verify(DST, A)
        code = self.request("PUT", DST, B, headers)[0]
        self.verify(DST, A, note="Duplicate creation changed stored bytes")
        check(code == 412, "Expected 412 on duplicate creation")

    def stale(self):
        # Create after startup so server launch time cannot age the original ETag.
        check(self.request("PUT", DST, A)[0] == 201, "Could not seed original", "blocked")
        tag = self.verify(DST, A, "blocked")
        if tag.startswith("W/"):
            time.sleep(1.15)  # Same grace period as the M4 disk harness.
            tag = self.verify(DST, A, "blocked")
        check(re.fullmatch(r'"[^"]*"', tag), "No strong initial ETag", "blocked")
        code = self.request("PUT", DST, B)[0]
        check(code in (200, 201, 204), "Could not replace original", "blocked")
        current = self.verify(DST, B, "blocked")
        code = self.request("PUT", DST, C, {"If-Match": tag})[0]
        self.record["tag_reused"] = tag == current
        self.verify(DST, B, note="Old ETag write changed edited bytes")
        check(code == 412, "Expected 412 for stale edit")


CASES = {
    "files": ("MKCOL, binary PUT/GET, DELETE", Fixture.files),
    "depth1": ("Depth 1 XML", Fixture.depth),
    "range": ("Byte range", Fixture.byte_range),
    "copy": ("COPY", lambda f: f.transfer("COPY")),
    "move": ("MOVE", lambda f: f.transfer("MOVE")),
    "copy_f": ("COPY with Overwrite F", lambda f: f.transfer("COPY", True)),
    "move_f": ("MOVE with Overwrite F", lambda f: f.transfer("MOVE", True)),
    "property": ("Dead property round trip", Fixture.dead_property),
    "exclusive": ("Exclusive lock grant", Fixture.acquire),
    "conflict": ("Locked write rejected", Fixture.conflict),
    "unlock": ("UNLOCK then write", Fixture.release),
    "shared": ("Two shared locks", Fixture.shared),
    "refresh": ("Refresh existing lock", Fixture.refresh),
    "create_only": ("Create only", Fixture.create_only),
    "stale": ("Stale same-size edit rejected", Fixture.stale),
}


TRIALS = {"stale": 5}


def observe(server, args, case):
    row = {"status": "match", "http": []}
    stopped = []
    try:
        with tempfile.TemporaryDirectory(prefix="dav-parity-") as tmp:
            folder = Path(tmp).resolve()
            with start(server, folder, args, A, stopped) as (proc, port, _):
                f = Fixture(port, folder / "root", row)
                deadline = time.monotonic() + 6
                while True:
                    try:
                        f.verify(SRC, A, "blocked")
                        break
                    except ConnectionRefusedError:
                        if proc.poll() is not None or time.monotonic() >= deadline:
                            raise
                        time.sleep(.005)
                case(f)
    except Outcome as outcome:
        row["status"], row["note"] = outcome.args
    except ET.ParseError:
        row.update(status="different", note="Expected well-formed DAV XML")
    except (OSError, RuntimeError, http.client.HTTPException) as exc:
        row.update(status="error", note=type(exc).__name__)
    if stopped and stopped[-1] not in (0, -15, 143):
        row["teardown"] = "SIGTERM timeout" if stopped[-1] is None else "Unexpected exit"
    return row


def identify(name, args):
    if name == "wsgidav":
        if not os.access(Path(sys.prefix) / "bin/wsgidav", os.X_OK):
            raise FileNotFoundError
        return version("WsgiDAV") + " / Cheroot " + version("cheroot")
    commands = {"blood": (args.blood, "--version"), "apache": ("/usr/sbin/httpd", "-v")}
    if name not in commands:
        flag = {"dufs": "--version", "nginx": "-v", "rclone": "version", "webdav": "version"}
        commands[name] = (args.bin_dir / name, flag[name])
    with tempfile.TemporaryDirectory() as tmp:
        text = subprocess.check_output(commands[name], cwd=tmp, stdin=subprocess.DEVNULL,
                                       env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.defpath},
                                       stderr=subprocess.STDOUT, timeout=6, text=True)
    match = re.search(r"\d+\.\d+\.\d+(?:-dev)?", text.partition("\n")[0])
    if not match:
        raise ValueError("unrecognized version")
    return match.group()


def run(args):
    report = {"system": platform.system(), "macOS": platform.mac_ver()[0],
              "arch": platform.machine(), "python": platform.python_version(), "servers": {}}
    for name in (NAMES if args.bin_dir else ["blood"]):
        entry = report["servers"][name] = {}
        try:
            entry["version"] = identify(name, args)
        except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
            entry["unavailable"] = type(exc).__name__
            continue
        if name == "blood":
            entry["sha256"] = hashlib.sha256(args.blood.read_bytes()).hexdigest()
    print(json.dumps(report), flush=True)
    failed = False
    for name, entry in report["servers"].items():
        if "unavailable" in entry:
            failed = True
            continue
        for key, (_, fn) in CASES.items():
            count = TRIALS.get(key, 1)
            for trial in range(1, count + 1):
                row = observe(name, args, fn)
                if row["status"] == "error" or "teardown" in row:
                    failed = True
                print(json.dumps(dict(server=name, case=key, trial=trial, **row)), flush=True)
    return int(failed)


def table(path):
    with path.open() as source:
        servers = json.loads(next(source))["servers"]
        trials = {}
        for row in map(json.loads, source):
            trials.setdefault((row["server"], row["case"]), []).append(row)

    def line(items):
        print("| " + " | ".join(items) + " |")

    def cell(name, key):
        if "unavailable" in servers[name]:
            return "N/A"
        rows = trials.get((name, key), [])
        if [r["trial"] for r in rows] != list(range(1, TRIALS.get(key, 1) + 1)):
            return "Partial"
        states = [r["status"] for r in rows]
        if "error" in states:
            return "Error"
        if "blocked" in states:
            return "Blocked" if len(set(states)) == 1 else "Partial"
        if len(rows) > 1:
            return f"{states.count('match')}/{len(rows)}"
        r = rows[0]
        if r["status"] == "different" and r["http"][-1][1] in (405, 501):
            return str(r["http"][-1][1])
        return {"match": "Yes", "different": "No"}[r["status"]]

    line(["Test"] + [NAMES[s] for s in servers])
    line(["---"] + [":---:"] * len(servers))
    for key, (title, _) in CASES.items():
        line([title] + [cell(s, key) for s in servers])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--binary", dest="blood", type=Path, help="blood-dav executable")
    choice.add_argument("--table", type=Path, help="render an existing JSONL report as Markdown")
    parser.add_argument("--bin-dir", type=Path, help="also run all six preinstalled macOS peers")
    args = parser.parse_args()
    os.umask(0o077)
    if args.table:
        if args.bin_dir:
            parser.error("--bin-dir requires --binary")
        table(args.table)
    else:
        args.blood = args.blood.resolve()
        if args.bin_dir:
            args.bin_dir = args.bin_dir.resolve()
        sys.exit(run(args))
