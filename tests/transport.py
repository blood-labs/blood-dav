"""Exercise the native HTTP server with the standard library."""
import contextlib
import email.utils
import http.client
import socket
import select
import signal
import tempfile
import time
from pathlib import Path
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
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

    def test_date_on_final_responses(self):
        conn = self.connect()
        for method, headers, expected in (
            ("PUT", {}, 201),
            ("HEAD", {}, 200),
            ("GET", {"If-None-Match": "*"}, 304),
            ("DELETE", {}, 204),
            ("GET", {}, 404),
            ("GET", {"Content-Length": "invalid"}, 400),
        ):
            with self.subTest(status=expected):
                started = int(time.time())
                conn.request(method, "/date", headers=headers)
                with conn.getresponse() as reply:
                    reply.read()
                    self.assertEqual(reply.status, expected)
                    dates = reply.headers.get_all("Date", [])
                    self.assertEqual(len(dates), 1)
                    stamp = email.utils.parsedate_to_datetime(dates[0])
                    self.assertEqual(dates[0], email.utils.format_datetime(stamp, usegmt=True))
                    self.assertLessEqual(started, stamp.timestamp())
                    self.assertLessEqual(stamp.timestamp(), time.time())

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

    def test_disk_uploads_and_cleanup(self):
        # Exercise both framing paths, including a transfer exceeding the memory cap.
        with tempfile.TemporaryDirectory() as directory:
            proc = subprocess.Popen([sys.argv[1], directory, "--port", "0"],
                                    stdout=subprocess.PIPE, text=True)
            try:
                self.assertTrue(select.select([proc.stdout], [], [], TIMEOUT)[0])
                port = int(proc.stdout.readline().strip().split(":")[-1][:-1])
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT)
                self.addCleanup(conn.close)
                data = bytes(range(256)) * (68 * 1024)
                self.assertEqual(self.send(conn, "PUT", "/large", data)[0], 201)
                self.assertEqual(self.send(conn, "GET", "/large"), (200, data))
                pieces = [data[:777], data[777:65536]]
                self.assertEqual(self.send(conn, "PUT", "/small", iter(pieces))[0], 201)
                self.assertEqual(self.send(conn, "GET", "/small"), (200, data[:65536]))

                # Staging is discarded when the body is interrupted or the commit fails.
                with socket.create_connection(("127.0.0.1", port), TIMEOUT) as sock:
                    sock.sendall(b"PUT /small HTTP/1.1\r\nHost: localhost\r\n"
                                 b"Content-Length: 2000000\r\n\r\npartial")
                    sock.shutdown(socket.SHUT_WR)
                    with http.client.HTTPResponse(sock) as response:
                        response.begin()
                        self.assertEqual(response.status, 400)
                        response.read()
                # The client can inspect the directory as soon as the reply arrives.
                for _ in range(8):
                    conn.request("PUT", "/small", iter(pieces), {"If-Match": '"old"'})
                    with conn.getresponse() as response:
                        self.assertEqual(response.status, 412)
                        self.assertFalse(list(Path(directory, ".blood-dav").glob("upload-*")))
                        response.read()
                self.assertEqual(Path(directory, "small").read_bytes(), data[:65536])
                conn.close()
            finally:
                proc.terminate()
                proc.wait(timeout=TIMEOUT)
                proc.stdout.close()

    def test_shutdown_cancels_an_active_upload(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(signal=number), tempfile.TemporaryDirectory() as directory:
                target = Path(directory, "saved")
                target.write_bytes(b"original")
                proc = subprocess.Popen([sys.argv[1], directory, "--port", "0"],
                                        stdout=subprocess.PIPE, text=True)
                try:
                    self.assertTrue(select.select([proc.stdout], [], [], TIMEOUT)[0])
                    port = int(proc.stdout.readline().strip().split(":")[-1][:-1])
                    with socket.create_connection(("127.0.0.1", port), TIMEOUT) as sock:
                        sock.sendall(b"PUT /saved HTTP/1.1\r\nHost: localhost\r\nExpect: 100-continue\r\n"
                                     b"Content-Length: 2000000\r\n\r\n")
                        with sock.makefile("rb") as stream:
                            self.assertEqual(stream.readline(), b"HTTP/1.1 100 Continue\r\n")
                            self.assertEqual(stream.readline(), b"\r\n")
                            sock.sendall(b"partial")
                            self.assertTrue(list(Path(directory, ".blood-dav").glob("upload-*")))
                            # Leave requests waiting both in workers and the listener backlog.
                            with contextlib.ExitStack() as clients:
                                for _ in range(10):
                                    idle = clients.enter_context(socket.create_connection(("127.0.0.1", port), TIMEOUT))
                                    idle.sendall(b"GET /saved HTTP/1.1\r\n")
                                sock.sendall(b"x" * 262144)
                                proc.send_signal(number)
                                self.assertEqual(proc.wait(timeout=TIMEOUT), 0)
                    self.assertEqual(target.read_bytes(), b"original")
                    self.assertFalse(list(Path(directory, ".blood-dav").glob("upload-*")))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    proc.stdout.close()

    def test_second_listener_does_not_announce_occupied_port(self):
        r = subprocess.run([sys.argv[1], "--memory", "--port", str(self.port)],
                           timeout=TIMEOUT, capture_output=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(r.stdout, b"")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], defaultTest="Transport", verbosity=2)
