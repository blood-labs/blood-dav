"""Real HTTP contract tests, shared by memory and temporary disk collections."""
import base64
import concurrent.futures
import http.client
import socket
import sys
import tempfile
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
        self.expect(401, "PROPFIND", "/")
        self.expect(207, "PROPFIND", "/", Authorization=auth, Depth="0")
        self.expect(403, "PUT", "/doc", b"x", Authorization=auth)
        self.expect(404, "GET", "/doc", Authorization=auth)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
