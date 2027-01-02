"""Exercise one lost PUT reply on a loopback listener with disposable storage."""

import concurrent.futures
import http.client
import socket
import sys
import tempfile
import threading
import unittest

from files import Server
from locks import EXCLUSIVE
from loopback import TIMEOUT


class LostReply:
    def lost_put(self, body):
        with socket.create_connection(("127.0.0.1", self.port), timeout=TIMEOUT) as client:
            client.sendall(b"PUT /doc HTTP/1.1\r\nHost: localhost\r\nContent-Length: "
                           + str(len(body)).encode() + b"\r\n\r\n" + body)
            self.assertEqual(client.recv(1), b"")
        headers, actual = self.expect(200, "GET", "/doc")
        self.assertEqual(actual, body)
        tag = headers["ETag"]
        self.assertTrue(tag)
        self.expect(412, "PUT", "/doc", b"retry", **{"If-None-Match": "*"})
        updated, _ = self.expect(204, "PUT", "/doc", b"next", **{"If-Match": tag})
        headers, actual = self.expect(200, "GET", "/doc")
        self.assertEqual((headers["ETag"], actual), (updated["ETag"], b"next"))
        self.assertNotEqual(tag, updated["ETag"])

    def test_creation_after_rejection(self):
        self.expect(201, "MKCOL", "/other")
        self.expect(412, "PUT", "/doc", b"rejected", **{"If-Match": "*"})
        self.lost_put(b"\x00committed\xff")

    def test_replacement_of_existing_resource(self):
        created, _ = self.expect(201, "LOCK", "/doc", EXCLUSIVE)
        self.expect(204, "UNLOCK", "/doc", **{"Lock-Token": created["Lock-Token"]})
        self.lost_put(b"x" * 1048577)

    def test_only_one_concurrent_connection_loses_its_reply(self):
        ready = threading.Barrier(4, timeout=TIMEOUT)

        def create(i):
            ready.wait()
            try:
                return self.call("PUT", f"/item{i}", bytes([i]))[0]
            except http.client.RemoteDisconnected:
                return None

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertCountEqual(pool.map(create, range(4)), [None, 201, 201, 201])
        for i in range(4):
            self.assertEqual(self.expect(200, "GET", f"/item{i}")[1], bytes([i]))


class Memory(LostReply, Server):
    arguments = ["--memory", "--drop-after-put"]


class Disk(LostReply, Server):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.arguments = [root.name, "--drop-after-put"]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
