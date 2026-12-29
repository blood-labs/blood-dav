"""Real HTTP contract tests, shared by memory and temporary disk collections."""
import base64
import concurrent.futures
import http.client
import socket
import sys
import tempfile
from pathlib import Path
import threading
import unittest

import loopback


class Server(unittest.TestCase):
    setUp = loopback.Loopback.setUp
    stop = loopback.Loopback.stop

    def call(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=loopback.TIMEOUT)
        try:
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as reply:
                return reply.status, reply.headers, reply.read()
        finally:
            conn.close()

    def expect(self, code, *args, **kwargs):
        status, headers, body = self.call(*args, **kwargs)
        self.assertEqual(status, code, (args[:2], body[:160]))
        return headers, body


class Contract:
    def test_collections(self):
        self.expect(409, "PUT", "/dir/file", b"x")
        self.expect(201, "MKCOL", "/dir/")
        name = "/dir/%E2%98%83%20and%20%26"
        data = bytes(range(256)) * 3
        self.expect(201, "PUT", name, data)
        self.expect(201, "COPY", name, Destination=f"http://127.0.0.1:{self.port}/copy")
        self.expect(412, "COPY", name, Destination="/copy", Overwrite="F")
        self.expect(201, "MOVE", "/copy", Destination="/moved")
        self.expect(404, "GET", "/copy")
        self.assertEqual(self.expect(200, "GET", "/moved")[1], data)
        self.expect(201, "COPY", "/dir", Destination="/clone")
        self.assertEqual(self.expect(200, "GET", name.replace("dir", "clone"))[1], data)
        self.expect(204, "DELETE", "/dir")
        self.expect(404, "GET", name)

    def test_empty_file_reads_ranges_and_replacement(self):
        self.expect(201, "PUT", "/empty", b"")
        headers, data = self.expect(200, "GET", "/empty")
        self.assertEqual((headers["Content-Length"], data), ("0", b""))
        head, body = self.expect(200, "HEAD", "/empty")
        self.assertEqual((head["Content-Length"], head["ETag"], body), ("0", headers["ETag"], b""))
        response, _ = self.expect(416, "GET", "/empty", Range="bytes=0-")
        self.assertEqual(response["Content-Range"], "bytes */0")
        self.expect(204, "PUT", "/empty", b"contents", **{"If-Match": headers["ETag"]})
        self.expect(412, "DELETE", "/empty", **{"If-Match": headers["ETag"]})
        self.assertEqual(self.expect(200, "GET", "/empty")[1], b"contents")

    def test_overwrite_across_file_and_collection_types(self):
        for method in ("COPY", "MOVE"):
            with self.subTest(method=method):
                self.expect(201, "MKCOL", "/folder")
                self.expect(201, "PUT", "/folder/child", b"inside")
                self.expect(201, "PUT", "/file", b"outside")
                self.expect(412, method, "/folder", Destination="/file", Overwrite="F")
                self.assertEqual(self.expect(200, "GET", "/file")[1], b"outside")
                self.expect(204, method, "/folder", Destination="/file")
                self.assertEqual(self.expect(200, "GET", "/file/child")[1], b"inside")
                self.expect(201, "PUT", "/new", b"replacement")
                self.expect(204, method, "/new", Destination="/file")
                self.expect(404, "GET", "/file/child")
                self.assertEqual(self.expect(200, "GET", "/file")[1], b"replacement")
                code = 204 if method == "COPY" else 404
                for path in ("/new", "/folder"):
                    self.expect(code, "DELETE", path)
                self.expect(204, "DELETE", "/file")

    def test_range_and_cache(self):
        self.expect(201, "PUT", "/bytes", b"0123456789")
        headers, body = self.expect(200, "HEAD", "/bytes")
        self.assertEqual((body, headers["Content-Length"]), (b"", "10"))
        self.expect(304, "GET", "/bytes", **{"If-None-Match": headers["ETag"]})
        self.expect(304, "GET", "/bytes", **{"If-Modified-Since": headers["Last-Modified"]})
        partial, body = self.expect(206, "GET", "/bytes", Range="bytes=2-4")
        self.assertEqual((partial["Content-Range"], body), ("bytes 2-4/10", b"234"))
        self.assertEqual(self.expect(206, "GET", "/bytes", Range="bytes=-2")[1], b"89")
        self.expect(416, "GET", "/bytes", Range="bytes=10-")
        self.expect(200, "GET", "/bytes", Range="bytes=-2", **{"If-Range": '"stale"'})

    def test_slow_writer_is_rechecked_at_commit(self):
        self.expect(201, "PUT", "/doc", b"start")
        tag = self.expect(200, "GET", "/doc")[0]["ETag"]
        with socket.create_connection(("127.0.0.1", self.port), loopback.TIMEOUT) as slow:
            slow.sendall(f"PUT /doc HTTP/1.1\r\nHost: localhost\r\nIf-Match: {tag}\r\n"
                         "Expect: 100-continue\r\nContent-Length: 5\r\nConnection: close\r\n\r\n".encode())
            with slow.makefile("rb") as ack:
                self.assertIn(b"100 Continue", ack.readline())
                self.assertEqual(ack.readline(), b"\r\n")
                slow.sendall(b"s")
                self.expect(204, "PUT", "/doc", b"winner", **{"If-Match": tag})
                slow.sendall(b"tale")
                self.assertIn(b" 412 ", ack.readline())
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"winner")
        self.expect(204, "DELETE", "/doc")
        self.expect(412, "PUT", "/doc", b"late", **{"If-Match": "*"})
        self.expect(404, "GET", "/doc")

    def test_delete_against_replacement_and_recreation(self):
        self.expect(201, "PUT", "/control", b"same")
        for i in range(6):
            self.expect(201, "PUT", "/race", b"original")
            tag = self.expect(200, "GET", "/race")[0]["ETag"]
            barrier = threading.Barrier(2, timeout=loopback.TIMEOUT)

            def mutate(method):
                barrier.wait()
                return self.call(method, "/race", b"replacement" if method == "PUT" else None,
                                 **{"If-Match": tag})[0]

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                put, delete = pool.map(mutate, ["PUT", "DELETE"])
            self.assertEqual(sorted([put, delete]), [204, 412])
            if put == 204:
                self.assertEqual(self.expect(200, "GET", "/race")[1], b"replacement")
                self.expect(204, "DELETE", "/race")
            self.expect(404, "GET", "/race")
            self.expect(201, "PUT", "/race", b"original")
            new = self.expect(200, "GET", "/race")[0]["ETag"]
            self.assertNotEqual(tag, new)
            self.expect(412, "DELETE", "/race", **{"If-Match": tag})
            self.expect(204, "DELETE", "/race", **{"If-Match": new})
        self.assertEqual(self.expect(200, "GET", "/control")[1], b"same")

    def test_one_winner_per_revision(self):
        self.expect(201, "PUT", "/sibling", b"control")
        for i in range(6):
            guard = {"If-None-Match": "*"} if not i else {"If-Match": tag}
            barrier = threading.Barrier(2, timeout=loopback.TIMEOUT)

            def publish(data):
                barrier.wait()
                return self.call("PUT", "/doc", data, **guard)[0], data

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = sorted(pool.map(publish, [f"left{i}".encode(), f"right{i}".encode()]))
            self.assertEqual([code for code, data in outcomes], [204 if i else 201, 412])
            headers, current = self.expect(200, "GET", "/doc")
            tag = headers["ETag"]
            self.assertTrue(tag.startswith('"') and tag.endswith('"'))
            self.assertEqual(current, outcomes[0][1])
        self.assertEqual(self.expect(200, "GET", "/sibling")[1], b"control")


class Memory(Contract, Server):
    pass


class Disk(Contract, Server):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


class ReadOnly(Server):
    arguments = ["--memory", "--read-only"]
    environment = {"BLOOD_DAV_AUTH": "example:test"}

    def test_access(self):
        auth = "Basic " + base64.b64encode(b"example:test").decode()
        headers, _ = self.expect(401, "PROPFIND", "/")
        self.assertIn("Basic", headers["WWW-Authenticate"])
        self.expect(401, "GET", "/", Authorization="Basic bWlzc2luZw==")
        self.expect(207, "PROPFIND", "/", Authorization=auth, Depth="0")
        opts = self.expect(200, "OPTIONS", "/", Authorization=auth)[0]
        self.assertEqual(set(opts["Allow"].split(", ")), {"OPTIONS", "HEAD", "GET", "PROPFIND"})
        self.assertIsNone(opts.get("DAV"))
        for verb in ["PUT", "DELETE", "MKCOL", "COPY", "MOVE", "PROPPATCH", "LOCK", "UNLOCK"]:
            with self.subTest(verb=verb):
                self.expect(401, verb, "/doc")
                self.expect(403, verb, "/doc", Authorization=auth)
        self.expect(404, "GET", "/doc", Authorization=auth)


class ReadOnlyDisk(ReadOnly):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "saved"
        self.file.write_bytes(b"persistent")
        self.arguments = [directory.name, "--read-only"]
        super().setUp()

    def test_read_existing(self):
        auth = "Basic " + base64.b64encode(b"example:test").decode()
        self.assertEqual(self.expect(200, "GET", "/saved", Authorization=auth)[1], b"persistent")
        self.expect(403, "PUT", "/saved", b"denied", Authorization=auth)
        self.assertEqual(self.file.read_bytes(), b"persistent")
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
