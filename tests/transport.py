"""Exercise the native HTTP server with the standard library."""
import http.client
import socket
import subprocess
import sys
import unittest

from loopback import Loopback, TIMEOUT


class Transport(unittest.TestCase):
    setUp = Loopback.setUp
    stop = Loopback.stop

    def connect(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        self.addCleanup(conn.close)
        return conn

    def send(self, conn, method, path, body=None):
        conn.request(method, path, body=body)
        with conn.getresponse() as response:
            status = response.status
            data = response.read()
            self.assertIsNotNone(response.getheader("Content-Length"))
        return status, data

    def test_idle_client_does_not_block_second_request(self):
        with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as slow:
            slow.sendall(b"PROPFIND / HTTP/1.1\r\nHost: loca")
            self.assertEqual(self.send(self.connect(), "OPTIONS", "/")[0], 200)
            slow.sendall(b"l\r\nDepth: 0\r\nConnection: close\r\n\r\n")
            with http.client.HTTPResponse(slow) as response:
                response.begin()
                self.assertEqual(response.status, 207)
                response.read()

    def test_chunked_body_and_reuse(self):
        conn = self.connect()
        chunks = (b"\0hello", b" ", b"world\xff" * 24000)
        self.assertEqual(self.send(conn, "PUT", "/chunked", iter(chunks))[0], 201)
        sock = conn.sock
        self.assertIsNotNone(sock)
        self.assertEqual(self.send(conn, "HEAD", "/chunked"), (200, b""))
        self.assertEqual(self.send(conn, "GET", "/chunked"), (200, b"".join(chunks)))
        self.assertIs(conn.sock, sock)

    def test_continue_then_send_body(self):
        with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
            conn.sendall(b"PUT /hello HTTP/1.1\r\nHost: localhost\r\nExpect: 100-continue\r\n"
                         b"Content-Length: 5\r\nConnection: close\r\n\r\n")
            with conn.makefile("rb") as stream:
                self.assertEqual(stream.readline(), b"HTTP/1.1 100 Continue\r\n")
                self.assertEqual(stream.readline(), b"\r\n")
                conn.sendall(b"hello")
                self.assertTrue(stream.readline().startswith(b"HTTP/1.1 201 "))
        self.assertEqual(self.send(self.connect(), "GET", "/hello"), (200, b"hello"))

    def test_interrupted_body_does_not_modify_file(self):
        c = self.connect()
        self.assertEqual(self.send(c, "PUT", "/saved", b"original")[0], 201)
        with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
            conn.sendall(b"PUT /saved HTTP/1.1\r\nHost: localhost\r\nContent-Length: 12\r\n\r\nshort")
            conn.shutdown(socket.SHUT_WR)
            with http.client.HTTPResponse(conn) as response:
                response.begin()
                self.assertEqual(response.status, 400)
                response.read()
        self.assertEqual(self.send(c, "GET", "/saved"), (200, b"original"))

    def test_second_listener_does_not_announce_occupied_port(self):
        r = subprocess.run([sys.argv[1], "--memory", "--port", str(self.port)],
                           timeout=TIMEOUT, capture_output=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, b"")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], defaultTest="Transport", verbosity=2)
