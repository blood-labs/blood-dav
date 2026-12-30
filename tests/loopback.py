"""Black-box checks for the native process. Only the test driver uses Python."""
import http.client
import os
import re
import select
import socket
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

TIMEOUT = 5
DAV = "{DAV:}"


class Loopback(unittest.TestCase):
    def setUp(self):
        self.process = subprocess.Popen(
            [sys.argv[1], *getattr(self, "arguments", ["--memory"]), "--port", "0"],
            env={**{k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}, **getattr(self, "environment", {})},
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop)
        self.assertTrue(select.select([self.process.stdout], [], [], TIMEOUT)[0],
                        "server did not announce a URL")
        url = self.process.stdout.readline().strip()
        prefix = getattr(self, "prefix", "")
        self.assertRegex(url, r"^http://127\.0\.0\.1:[0-9]+" + re.escape(prefix) + "/$")
        self.port = int(url.split(":")[-1].split("/")[0])
        self.assertIn(self.port, range(1, 65536))

    def stop(self):
        try:
            self.assertIsNone(self.process.poll(), "server exited early")
            self.process.terminate()
            self.process.wait(timeout=TIMEOUT)
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
        # Do not connect to a port that another process might have reclaimed.
        if hasattr(self, "port"):
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(("127.0.0.1", self.port))

    def request(self, method, path="/", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        try:
            conn.request(method, path, headers=headers)
            with conn.getresponse() as reply:
                payload = reply.read()
                self.assertEqual(int(reply.headers["Content-Length"]), len(payload))
                if method == "OPTIONS":
                    self.assertEqual(reply.headers.get_all("DAV"), ["1, 2, 3"])
                return reply.status, reply.headers, payload
        finally:
            conn.close()

    def test_collection(self):
        status, headers, body = self.request("PROPFIND", Depth="0")
        self.assertEqual(status, 207)
        self.assertEqual(headers.get_content_type(), "application/xml")
        root = ET.fromstring(body)
        self.assertEqual(root.tag, DAV + "multistatus")
        responses = root.findall(DAV + "response")
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0].findtext(DAV + "href"), "/")
        props = responses[0].find(DAV + "propstat")
        self.assertIsNotNone(props)
        self.assertEqual(props.findtext(DAV + "status"), "HTTP/1.1 200 OK")
        self.assertIsNotNone(props.find(f"{DAV}prop/{DAV}resourcetype/{DAV}collection"))

    def test_multiple_connections(self):
        status, headers, _ = self.request("OPTIONS", "*")
        self.assertEqual(status, 200)
        self.assertTrue({"OPTIONS", "PROPFIND", "GET", "PUT"}.issubset(headers["Allow"].split(", ")))
        self.assertEqual(self.request("PROPFIND", "/missing")[0], 404)
        self.assertEqual(self.request("PROPFIND", Depth="1")[0], 207)

    def test_delayed_first_request(self):
        # An idle TCP handshake, then a different active connection. The
        # first client must still work when it sends its initial bytes.
        with socket.create_connection(("127.0.0.1", self.port), timeout=TIMEOUT) as conn:
            self.assertEqual(self.request("OPTIONS", "*")[0], 200)
            self.assertFalse(select.select([conn], [], [], 0.05)[0])
            conn.sendall(b"OPTIONS * HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            with http.client.HTTPResponse(conn) as reply:
                reply.begin()
                self.assertEqual(reply.status, 200)
                self.assertIn("PROPFIND", reply.headers["Allow"])
                reply.read()

    def test_fresh_connection_after_partial_headers(self):
        # Exercise more connections than workers and both sides of a read wait.
        # Unfinished headers from a closed socket stay with that connection.
        for _ in range(12):
            with socket.create_connection(("127.0.0.1", self.port), timeout=TIMEOUT) as conn:
                conn.sendall(b"OPTIONS * HTTP/1.1\r\nHost: local")
                self.assertFalse(select.select([conn], [], [], 0.01)[0])
                conn.shutdown(socket.SHUT_WR)
                with http.client.HTTPResponse(conn) as reply:
                    reply.begin()
                    self.assertEqual(reply.status, 400)
                    reply.read()
            self.assertEqual(self.request("PROPFIND", "/", Depth="0")[0], 207)

    def test_split_request(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=TIMEOUT) as conn:
            conn.sendall(b"PROPFIND / HTTP/1.1\r\nHost: localhost\r\nDep")
            self.assertFalse(select.select([conn], [], [], 0.05)[0])
            conn.sendall(b"th: 0\r\n\r\n")
            with http.client.HTTPResponse(conn) as reply:
                reply.begin()
                self.assertEqual(reply.status, 207)
                self.assertEqual(ET.fromstring(reply.read()).tag, DAV + "multistatus")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
