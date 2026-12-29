"""Exercise atomic offset writes through the public HTTP interface."""
import http.client
from pathlib import Path
import socket
import sys
import tempfile
import unittest

from cors import CORS, LOCAL, fields, preflight
from digest_client import Digest
from files import Server
from locks import EXCLUSIVE
from loopback import TIMEOUT
from prop_client import QUERY, SET


MEDIA = "application/x-sabredav-partialupdate"
APPEND = {"Content-Type": MEDIA, "X-Update-Range": "append"}


class Resume:
    def test_resume_preserves_metadata_and_checks_the_offset(self):
        prefix = bytes(range(256)) * 513
        original = {"Content-Type": "application/example", "Content-Language": "fr"}
        self.expect(201, "PUT", "/file", prefix, **original)
        self.expect(207, "PROPPATCH", "/file", SET.encode())
        before, _ = self.expect(200, "HEAD", "/file")
        offset = before["Content-Length"]
        self.assertEqual(int(offset), len(prefix))
        headers = {**APPEND, "X-Update-Range": f"bytes={offset}-", "If-Match": before["ETag"]}
        opts, _ = self.expect(200, "OPTIONS", "/file")
        self.assertIn("PATCH", opts["Allow"].split(", "))
        self.assertEqual(opts["Accept-Patch"], MEDIA)
        for path in ("/", "/missing"):
            self.assertNotIn("Accept-Patch", self.expect(200, "OPTIONS", path)[0])
        updated, _ = self.expect(204, "PATCH", "/file", b"more", **headers)
        self.assertNotEqual(updated["ETag"], before["ETag"])
        self.expect(412, "PATCH", "/file", b"more", **headers)
        del headers["If-Match"]
        self.expect(409, "PATCH", "/file", b"more", **headers)
        after, body = self.expect(200, "GET", "/file")
        self.assertEqual(after["ETag"], updated["ETag"])
        for key, value in original.items():
            self.assertEqual(after[key], value)
        self.assertEqual(body, prefix + b"more")
        xml = self.expect(207, "PROPFIND", "/file", QUERY.encode(), Depth="0")[1]
        self.assertIn("Ω".encode(), xml)

    def test_chunked_append_and_connection_reuse(self):
        self.expect(201, "PUT", "/file", b"begin")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        self.addCleanup(conn.close)
        conn.request("PATCH", "/file", iter([b"\x00", b"\xffend"]), APPEND)
        with conn.getresponse() as result:
            self.assertEqual(result.status, 204)
            result.read()
        sock = conn.sock
        self.assertIsNotNone(sock)
        conn.request("GET", "/file")
        with conn.getresponse() as result:
            self.assertEqual(result.read(), b"begin\x00\xffend")
        self.assertIs(conn.sock, sock)

    def test_errors_leave_original_intact(self):
        self.expect(201, "PUT", "/file", b"old")
        self.expect(404, "PATCH", "/missing", b"x", **APPEND)
        self.expect(405, "PATCH", "/", b"x", **APPEND)
        self.expect(400, "PATCH", "/file", b"", **APPEND)
        self.expect(400, "PATCH", "/file", b"x", **{"Content-Type": MEDIA})
        self.expect(400, "PUT", "/file", b"x", **{"Content-Range": "bytes 2-2/3"})
        for code, key, value in (
            (415, "Content-Type", "application/json"),
            (415, "Content-Encoding", "gzip"),
            (400, "Content-Range", "bytes 0-1/*"),
            (400, "X-Update-Range", "bytes=0-3"),
            (400, "X-Update-Range", "bytes=-2"),
            (409, "X-Update-Range", "bytes=0-"),
            (409, "X-Update-Range", "bytes=4-"),
        ):
            self.expect(code, "PATCH", "/file", b"x", **{**APPEND, key: value})
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"old")

    def test_interruption_competing_writes_and_lock_changes(self):
        self.expect(201, "PUT", "/file", b"old")
        for scenario, code in (("eof", 400), ("race", 409), ("lock", 423)):
            with self.subTest(scenario=scenario), socket.create_connection(
                    ("127.0.0.1", self.port), TIMEOUT) as sock:
                sock.sendall(f"PATCH /file HTTP/1.1\r\nHost: localhost\r\nContent-Type: {MEDIA}\r\n"
                             "X-Update-Range: bytes=3-\r\nContent-Length: 4\r\n"
                             "Expect: 100-continue\r\nConnection: close\r\n\r\n".encode())
                with sock.makefile("rb") as stream:
                    self.assertEqual(stream.readline(), b"HTTP/1.1 100 Continue\r\n")
                    self.assertEqual(stream.readline(), b"\r\n")
                    sock.sendall(b"tw")
                    if scenario == "race":
                        self.expect(204, "PUT", "/file", b"new")
                    elif scenario == "lock":
                        token = self.expect(200, "LOCK", "/file", EXCLUSIVE)[0]["Lock-Token"]
                    if scenario == "eof":
                        sock.shutdown(socket.SHUT_WR)
                    else:
                        sock.sendall(b"oo")
                    self.assertEqual(int(stream.readline().split()[1]), code)
                expected = b"old" if scenario == "eof" else b"new"
                self.assertEqual(self.expect(200, "GET", "/file")[1], expected)
        self.expect(423, "PATCH", "/file", b"x", **APPEND)
        self.expect(204, "PATCH", "/file", b"x", If=f"({token})", **APPEND)
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"newx")

    def test_missing_framing_and_chunked_overflow(self):
        self.expect(201, "PUT", "/file", b"a")
        for end, code in (("\r\n", 411), (f"Transfer-Encoding: chunked\r\n\r\n{self.limit:x}\r\n", 413)):
            with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
                conn.sendall(f"PATCH /file HTTP/1.1\r\nHost: localhost\r\nContent-Type: {MEDIA}\r\n"
                             f"X-Update-Range: bytes=1-\r\nConnection: close\r\n{end}".encode())
                with http.client.HTTPResponse(conn) as reply:
                    reply.begin()
                    self.assertEqual(reply.status, code)
                    reply.read()
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"a")

    def test_limits_apply_to_combined_size_before_continue(self):
        self.expect(201, "PUT", "/file", b"a")
        with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as sock:
            sock.sendall(f"PATCH /file HTTP/1.1\r\nHost: localhost\r\nContent-Type: {MEDIA}\r\n"
                         f"X-Update-Range: append\r\nContent-Length: {self.limit}\r\n"
                         "Expect: 100-continue\r\nConnection: close\r\n\r\n".encode())
            with sock.makefile("rb") as stream:
                self.assertEqual(int(stream.readline().split()[1]), 413)
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"a")


class Memory(Resume, Server):
    limit = 16 * 1024**2


class Disk(Resume, Server):
    limit = 8 * 1024**3

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.arguments = [directory.name]
        super().setUp()

    def tearDown(self):
        self.assertFalse(list((self.root / ".blood-dav").glob("upload-*")))

    def test_streaming_beyond_memory_limit(self):
        self.expect(201, "PUT", "/file", b"old")
        suffix = bytes(range(256)) * (64 * 1024 + 1)
        self.expect(204, "PATCH", "/file", suffix, **APPEND)
        self.assertEqual((self.root / "file").read_bytes(), b"old" + suffix)


class Access(Server):
    environment = {**CORS, "BLOOD_DAV_AUTH": "example:temporary"}

    def test_cors_and_authentication(self):
        headers, _ = self.expect(204, "OPTIONS", "/file", **preflight("PATCH", "X-Update-Range, If-Match"))
        self.assertIn("x-update-range", fields(headers, "Access-Control-Allow-Headers"))
        challenge, _ = self.expect(401, "PATCH", "/file", b"x", **APPEND)
        auth = Digest(challenge["WWW-Authenticate"], "example:temporary")
        self.expect(201, "PUT", "/file", b"a", Authorization=auth)
        headers, _ = self.expect(204, "PATCH", "/file", b"x", Authorization=auth, Origin=LOCAL, **APPEND)
        self.assertEqual(headers["Access-Control-Allow-Origin"], LOCAL)
        self.assertEqual(self.expect(200, "GET", "/file", Authorization=auth)[1], b"ax")


class ReadOnly(Server):
    environment = CORS
    arguments = ["--memory", "--read-only"]

    def test_no_patch(self):
        self.expect(403, "OPTIONS", "/file", **preflight("PATCH"))
        self.expect(403, "PATCH", "/file", b"x", **APPEND)
        self.assertNotIn("PATCH", self.expect(200, "OPTIONS", "*")[0]["Allow"].split(", "))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
