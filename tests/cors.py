"""Exercise browser-shaped exchanges on loopback without a browser dependency."""
import contextlib
import http.client
import os
import subprocess
import sys
import tempfile
import unittest

from digest_client import Digest
from files import Server
from locks import EXCLUSIVE
from loopback import TIMEOUT

LOCAL = "http://localhost:5173"
APP = "https://app.example"
CORS = {"BLOOD_DAV_CORS_ORIGINS": f"{LOCAL}, {APP}"}
METHOD = "Access-Control-Request-Method"
NAMES = "Access-Control-Request-Headers"


def fields(headers, key):
    return {name.strip().lower() for name in headers[key].split(",")}


def preflight(method, names=None, origin=LOCAL):
    headers = {"Origin": origin, METHOD: method}
    if names is not None:
        headers[NAMES] = names
    return headers


class Configuration(unittest.TestCase):
    def test_invalid_before_listen(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
        for raw in ("", "*", "null", "http://localhost:99999", f"{APP}, *",
                    f"{LOCAL}/", f"{APP},{APP}", f"{LOCAL}\r\nOther: field"):
            with self.subTest(raw=raw):
                result = subprocess.run([sys.argv[1], "--memory", "--port", "0"],
                                        env=dict(clean, BLOOD_DAV_CORS_ORIGINS=raw),
                                        capture_output=True, timeout=TIMEOUT)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")


class Disabled(Server):
    def test_no_cors_by_default(self):
        for method, kw in [("OPTIONS", preflight("PUT")), ("PROPFIND", {"Origin": APP})]:
            h, _ = self.expect(200 if method == "OPTIONS" else 207, method, "/", **kw)
            self.assertNotIn("Vary", h)
            self.assertFalse(any(k.lower().startswith("access-control-") for k in h))


class Browser(Server):
    environment = CORS

    def check_origin(self, h, origin, *, options=False):
        vary = {"origin", METHOD.lower(), NAMES.lower()} if options else {"origin"}
        self.assertEqual(fields(h, "Vary"), vary)
        if origin is None:
            self.assertFalse(any(k.lower().startswith("access-control-") for k in h))
        else:
            self.assertEqual(h.get_all("Access-Control-Allow-Origin"), [origin])
            self.assertEqual(h.get_all("Access-Control-Allow-Credentials"), ["true"])

    def test_preflight_and_following_requests_on_one_socket(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        with contextlib.closing(c):
            c.connect()
            sock = c.sock
            c.request("OPTIONS", "/new", headers=preflight("MKCOL"))
            with c.getresponse() as reply:
                self.assertEqual((reply.status, reply.read()), (204, b""))
                self.check_origin(reply.headers, LOCAL, options=True)
                self.assertEqual(reply.headers["Access-Control-Allow-Methods"], "MKCOL")
                self.assertNotIn("Allow", reply.headers)
            for value in (APP, None, "null", LOCAL + "0", LOCAL + "/", LOCAL, "https://app.example.invalid"):
                c.request("PROPFIND", "/", headers={"Origin": value} if value else {})
                with c.getresponse() as reply:
                    self.assertEqual(reply.status, 207)
                    self.assertNotIn(b"/new", reply.read())
                    self.check_origin(reply.headers, value if value in (LOCAL, APP) else None)
                    self.assertNotIn("Access-Control-Allow-Methods", reply.headers)
                    self.assertIs(c.sock, sock)

    def test_wrong_origin_method_or_requested_header(self):
        for request in [preflight("PUT", origin="null"), preflight("PUT", origin="https://other.example"),
                        preflight("put"), preflight("POST"), preflight("LOCK", "If, X-Unknown"),
                        preflight("MOVE", "Destination,,Overwrite"), preflight("GET", "*")]:
            with self.subTest(request=request):
                h, _ = self.expect(403, "OPTIONS", "/", **request)
                self.check_origin(h, None, options=True)
        h, _ = self.expect(400, "OPTIONS", "/", b"unexpected", **preflight("PUT"))
        self.check_origin(h, None, options=True)

    def test_actual_options_lock_and_body_failure(self):
        h, _ = self.expect(200, "OPTIONS", "/", Origin=APP)
        self.check_origin(h, APP, options=True)
        self.assertIn("PROPFIND", h["Allow"])
        self.assertNotIn("Access-Control-Allow-Methods", h)
        self.assertEqual(h["DAV"], "1, 2, 3")
        h, _ = self.expect(201, "LOCK", "/item", EXCLUSIVE, Origin=LOCAL)
        self.check_origin(h, LOCAL)
        self.assertIn("lock-token", fields(h, "Access-Control-Expose-Headers"))
        self.expect(204, "UNLOCK", "/item", Origin=LOCAL, **{"Lock-Token": h["Lock-Token"]})
        h, _ = self.expect(413, "PUT", "/item", Origin=APP, **{"Content-Length": str(2**24 + 1)})
        self.check_origin(h, APP)


class Protected(Server):
    environment = {**CORS, "BLOOD_DAV_AUTH": "writer:temporary"}

    def test_authentication_and_conditionals(self):
        names = "AUTHORIZATION, Content-Type, Depth, If, If-Match, Lock-Token, Range, X-OC-Mtime"
        h, _ = self.expect(204, "OPTIONS", "/new", **preflight("PUT", names))
        self.assertNotIn("WWW-Authenticate", h)
        self.assertNotIn("Allow", h)
        self.assertEqual(h["Access-Control-Allow-Origin"], LOCAL)
        self.assertEqual(h["Access-Control-Allow-Credentials"], "true")
        self.assertEqual(h["Access-Control-Allow-Methods"], "PUT")
        self.assertLessEqual(set(names.lower().split(", ")), fields(h, "Access-Control-Allow-Headers"))
        self.expect(401, "OPTIONS", "/", **{METHOD: "PUT"})
        self.expect(401, "OPTIONS", "/", Origin=LOCAL)
        self.expect(401, "PUT", "/new", b"blocked", **preflight("PUT"))
        h, _ = self.expect(401, "PUT", "/new", b"blocked", Origin=APP)
        self.assertEqual(h["Access-Control-Allow-Origin"], APP)
        self.assertLessEqual({"etag", "dav", "www-authenticate", "content-range", "allow"},
                             fields(h, "Access-Control-Expose-Headers"))
        auth = Digest(h["WWW-Authenticate"], "writer:temporary")
        kw = {"Origin": LOCAL, "Authorization": auth}
        data = bytes(range(256)) * 513
        h, _ = self.expect(201, "PUT", "/new", data, **kw, **{"If-None-Match": "*", "X-OC-Mtime": "1"})
        self.assertIn("x-oc-mtime", fields(h, "Access-Control-Expose-Headers"))
        self.assertEqual(h["X-OC-Mtime"], "accepted")
        self.assertEqual(h["Access-Control-Allow-Origin"], LOCAL)
        tag = h["ETag"]
        for status, method, headers in [(412, "PUT", {"If-Match": '"stale"'}),
                                        (304, "GET", {"If-None-Match": tag}),
                                        (206, "GET", {"Range": "bytes=2-70000"}), (200, "GET", {})]:
            h, body = self.expect(status, method, "/new", b"stale" if method == "PUT" else None,
                                  **kw, **headers)
            self.assertEqual(h["ETag"], tag)
            self.assertEqual(h["Access-Control-Allow-Origin"], LOCAL)
            self.assertEqual(h["Vary"], "Origin")
            self.assertEqual(body, {200: data, 206: data[2:70001]}.get(status, b""))


class ProtectedDisk(Protected):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


class ReadOnly(Server):
    environment = CORS
    arguments = ["--memory", "--read-only"]

    def test_read_only_preflight_and_actual(self):
        h, _ = self.expect(204, "OPTIONS", "/", **preflight("PROPFIND", "depth"))
        self.assertEqual(h["Access-Control-Allow-Methods"], "PROPFIND")
        self.assertNotIn("DAV", h)
        h, _ = self.expect(403, "OPTIONS", "/", **preflight("PUT"))
        self.assertNotIn("Access-Control-Allow-Origin", h)
        h, _ = self.expect(403, "PUT", "/file", b"blocked", Origin=APP)
        self.assertEqual(h["Access-Control-Allow-Origin"], APP)
        self.expect(404, "GET", "/file")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
