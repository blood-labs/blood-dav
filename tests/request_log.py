"""Opt-in request summaries must leave the startup URL machine-readable."""
from contextlib import contextmanager
import http.client
import os
import select
import subprocess
import sys
import tempfile
import unittest

from digest_client import Digest
from loopback import TIMEOUT


class RequestLog(unittest.TestCase):
    @contextmanager
    def running(self, *options, account=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
        if account:
            env["BLOOD_DAV_AUTH"] = account
        with subprocess.Popen([sys.argv[1], "--port", "0", *options], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            conn = None
            try:
                self.assertTrue(select.select([proc.stdout], [], [], TIMEOUT)[0])
                url = proc.stdout.readline().decode()
                self.assertRegex(url, r"^http://127\.0\.0\.1:[0-9]+/\n$")
                port = int(url.split(":")[-1].split("/")[0])
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
                yield conn
            finally:
                if conn:
                    conn.close()
                proc.terminate()
                try:
                    out, err = proc.communicate(timeout=TIMEOUT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise
            self.assertEqual((proc.returncode, out), (0, b""))
            self.stderr = err

    def check_lines(self, *expected, separate_connections=False):
        lines = self.stderr.decode().splitlines()
        self.assertEqual(len(lines), len(expected), lines)
        if separate_connections:
            lines.sort()
            expected = sorted(expected)
        for line, fields in zip(lines, expected):
            prefix, duration = line.rsplit(" ", 1)
            self.assertEqual(prefix, fields)
            self.assertRegex(duration, r"^[0-9]+us$")

    def test_default_is_quiet(self):
        with self.running("--memory") as conn:
            conn.request("GET", "/missing")
            with conn.getresponse() as r:
                self.assertEqual(r.status, 404)
                r.read()
        self.check_lines()

    def test_keep_alive_and_disk_streams(self):
        with tempfile.TemporaryDirectory() as directory:
            for store in ["--memory", directory]:
                with self.subTest(store=store):
                    data = b"private payload" * 80000
                    with self.running("--log", store) as conn:
                        conn.request("PUT", "/a%20b?token=hidden", data, {"Expect": "100-continue"})
                        with conn.getresponse() as r:
                            self.assertEqual(r.status, 201)
                            r.read()
                        first = conn.sock
                        conn.request("GET", "/a%20b")
                        with conn.getresponse() as r:
                            self.assertEqual(r.read(), data)
                        conn.request("PUT", "/a%20b", b"old", {"If-Match": '"stale"'})
                        with conn.getresponse() as r:
                            self.assertEqual(r.status, 412)
                            r.read()
                        self.assertIs(conn.sock, first)
                        conn.request("PROPFIND", "/", headers={"Depth": "1"})
                        with conn.getresponse() as r:
                            self.assertEqual(r.status, 207)
                            r.read()
                    self.check_lines("201 PUT /a%20b", "200 GET /a%20b",
                                     "412 PUT /a%20b", "207 PROPFIND /")

    def test_compact_conditional_writes(self):
        path = "/distinctive%20filename.kdbx?query=hidden"
        with tempfile.TemporaryDirectory() as directory:
            for store in ["--memory", directory]:
                with self.subTest(store=store):
                    with self.running("--log-compact", store) as conn:
                        conn.connect()
                        first = conn.sock

                        def put(data, status, headers):
                            conn.request("PUT", path, data, {"X-Private": "hidden", **headers})
                            with conn.getresponse() as r:
                                self.assertEqual(r.status, status)
                                r.read()
                                self.assertIs(conn.sock, first)
                                return r.getheader("ETag")

                        create = {"If-None-Match": "*"}
                        tag = put(b"saved", 201, {**create, "Expect": "100-continue"})
                        self.assertIsNotNone(tag)
                        put(b"duplicate", 412, create)
                        put(b"edited", 204, {"If-Match": tag})
                        put(b"stale", 412, {"If-Match": tag})
                    self.assertEqual(self.stderr, b"PUT 201\nPUT 412\nPUT 204\nPUT 412\n")

    def test_compact_without_etags(self):
        requests = [
            ("PUT", b"first", {"If-None-Match": "*"}, 201),
            ("PUT", b"again", {"If-None-Match": "*"}, 412),
            ("PUT", b"saved", {"If-Match": "*"}, 204),
            ("PUT", b"stale", {"If-Match": '"other"'}, 412),
            ("GET", None, {}, 200),
        ]
        with tempfile.TemporaryDirectory() as directory:
            for store in ["--memory", directory]:
                with self.subTest(store=store):
                    with self.running("--log-compact", "--omit-etags", store) as conn:
                        for method, data, headers, status in requests:
                            conn.request(method, "/private.txt", data, headers)
                            with conn.getresponse() as reply:
                                self.assertEqual(reply.status, status)
                                self.assertIsNone(reply.getheader("ETag"))
                                body = reply.read()
                                if method == "GET":
                                    self.assertEqual(body, b"saved")
                                    self.assertIsNotNone(reply.getheader("Last-Modified"))
                    self.assertEqual(self.stderr, b"PUT 201\nPUT 412\nPUT 204\nPUT 412\nGET 200\n")

    def challenge_and_routed_uri(self, mode):
        account = "test:disposable"
        with self.running("--memory", mode, account=account) as conn:
            conn.request("OPTIONS", "*")
            with conn.getresponse() as r:
                self.assertEqual(r.status, 401)
                self.assertTrue(r.will_close)
                auth = Digest(r.headers["WWW-Authenticate"], account)
                r.read()
            path = f"http://127.0.0.1:{conn.port}/file?key=hidden"
            conn.request("PUT", path, b"contents", {"Authorization": auth.sign("PUT", path)})
            with conn.getresponse() as r:
                self.assertEqual(r.status, 201)
                r.read()

    def test_challenge_and_routed_uri(self):
        self.challenge_and_routed_uri("--log")
        # The challenge closes its socket. Separate workers can finish logging
        # in either order, but both exact records must appear once.
        self.check_lines("401 OPTIONS *", "201 PUT /file", separate_connections=True)
        self.challenge_and_routed_uri("--log-compact")
        self.assertCountEqual(self.stderr.splitlines(keepends=True), [b"OPTIONS 401\n", b"PUT 201\n"])

    def early_failure_and_unparsed_input(self, mode):
        with self.running("--memory", mode) as conn:
            conn.request("HEAD", "/" + "x" * 500)
            with conn.getresponse() as r:
                self.assertEqual(r.status, 404)
                r.read()
            # Logging follows the response write. Two workers can complete
            # their writes in either order, so exercise both on one socket.
            self.assertIsNotNone(conn.sock)
            conn.sock.sendall(b"Bad Request\r\nX-Private: hidden\r\n\r\n")
            with http.client.HTTPResponse(conn.sock) as r:
                r.begin()
                self.assertEqual(r.status, 400)
                r.read()

    def test_early_failure_and_unparsed_input(self):
        self.early_failure_and_unparsed_input("--log")
        self.check_lines("404 HEAD [long-path]", "400 - -")
        self.early_failure_and_unparsed_input("--log-compact")
        self.assertEqual(self.stderr, b"HEAD 404\n- 400\n")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
