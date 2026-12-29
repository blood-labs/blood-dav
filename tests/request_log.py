"""Opt-in request summaries must leave the startup URL machine-readable."""
from contextlib import contextmanager
import http.client
import os
import select
import socket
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
            self.lines = err.decode().splitlines()

    def check_lines(self, *expected):
        self.assertEqual(len(self.lines), len(expected), self.lines)
        for line, fields in zip(self.lines, expected):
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

    def test_challenge_and_routed_uri(self):
        account = "test:disposable"
        with self.running("--memory", "--log", account=account) as conn:
            conn.request("OPTIONS", "*")
            with conn.getresponse() as r:
                self.assertEqual(r.status, 401)
                auth = Digest(r.headers["WWW-Authenticate"], account)
                r.read()
            path = f"http://127.0.0.1:{conn.port}/file?key=hidden"
            conn.request("PUT", path, b"contents", {"Authorization": auth.sign("PUT", path)})
            with conn.getresponse() as r:
                self.assertEqual(r.status, 201)
                r.read()
        self.check_lines("401 OPTIONS *", "201 PUT /file")

    def test_early_failure_and_unparsed_input(self):
        with self.running("--memory", "--log") as conn:
            conn.request("HEAD", "/" + "x" * 500)
            with conn.getresponse() as r:
                self.assertEqual(r.status, 404)
                r.read()
            with socket.create_connection(("127.0.0.1", conn.port), TIMEOUT) as sock:
                sock.sendall(b"Bad Request\r\nX-Private: hidden\r\n\r\n")
                with http.client.HTTPResponse(sock) as r:
                    r.begin()
                    self.assertEqual(r.status, 400)
                    r.read()
        self.check_lines("404 HEAD [long-path]", "400 - -")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
