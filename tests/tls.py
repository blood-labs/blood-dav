"""Optional HTTPS suite. Run python3 tests/tls.py ./build/blood-dav.

The openssl CLI generates throwaway self-signed P-256 PEM fixtures in a
temporary directory. Python trusts only the fixture for these connections.
The server uses Blood TLS and does not load OpenSSL.
"""
import base64
import contextlib
import http.client
import os
from pathlib import Path
import select
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest
import urllib.parse

from digest_client import Digest

TIMEOUT = 10
CERT = "BLOOD_DAV_TLS_CERT"
KEY = "BLOOD_DAV_TLS_KEY"
ENV = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}


def certificate(folder, name, *, ip="127.0.0.1", encoding="named_curve"):
    folder.mkdir(exist_ok=True)
    config = folder / "request.cnf"
    config.write_text(f"""[req]
prompt = no
distinguished_name = dn
x509_extensions = extensions
[dn]
CN = localhost
[extensions]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = DNS:localhost,IP:{ip}
""")
    cert = folder / (name + ".crt")
    key = folder / (name + ".key")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
                    "ec_paramgen_curve:prime256v1", "-pkeyopt", f"ec_param_enc:{encoding}",
                    "-nodes", "-days", "1",
                    "-config", config, "-keyout", key, "-out", cert],
                   check=True, capture_output=True, cwd=folder, timeout=TIMEOUT,
                   env=dict(ENV, HOME=str(folder), TMPDIR=str(folder)))
    return cert, key


@contextlib.contextmanager
def server(binary, config, root="--memory", *, bind_ip=None):
    bind = ["--bind", bind_ip] if bind_ip else []
    proc = subprocess.Popen([binary, root, *bind, "--port", "0"], stdout=subprocess.PIPE,
                            text=True, env={**ENV, **config})
    try:
        if not select.select([proc.stdout], [], [], TIMEOUT)[0]:
            raise AssertionError("server startup timeout")
        url = urllib.parse.urlsplit(proc.stdout.readline().strip())
        if url.scheme != "https" or url.hostname != (bind_ip or "127.0.0.1") or not url.port:
            raise AssertionError("expected a TLS endpoint on the requested address")
        yield proc, url.port
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        finally:
            proc.stdout.close()
        if proc.returncode:
            raise AssertionError(f"exit code {proc.returncode}")


class HTTPS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.scratch.cleanup)
        cls.folder = Path(cls.scratch.name)
        cls.cert, cls.key = certificate(cls.folder, "localhost")
        cls.env = {CERT: str(cls.cert), KEY: str(cls.key)}
        cls.ctx = ssl.create_default_context(cafile=str(cls.cert))
        cls.ctx.set_alpn_protocols(["http/1.1"])

    def request(self, c, method, path, status, body=None, **headers):
        c.request(method, path, body=body, headers=headers)
        with c.getresponse() as reply:
            payload = reply.read()
            self.assertEqual(reply.status, status)
            return payload

    def test_config_errors_before_listening(self):
        other_cert, other_key = certificate(self.folder, "other")
        bad = self.folder / "invalid.pem"
        bad.write_text("not a PEM file")
        blocked = (
            ({CERT: str(self.cert)}, "--memory"),
            ({KEY: str(self.key)}, "--memory"),
            ({CERT: "", KEY: ""}, "--memory"),
            ({CERT: str(self.cert), KEY: str(self.folder / "missing.key")}, "--memory"),
            ({CERT: str(other_cert), KEY: str(bad)}, "--memory"),
            ({CERT: str(self.cert), KEY: str(other_key)}, "--memory"),
            (self.env, self.folder),
        )
        for n, (env, root) in enumerate(blocked):
            with self.subTest(case=n):
                p = subprocess.run([sys.argv[1], root, "--port", "0"],
                                   env={**ENV, **env}, capture_output=True, timeout=TIMEOUT)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(p.stdout, b"")
                self.assertIn(b"could not load TLS identity", p.stderr)
                self.assertNotIn(os.fsencode(self.folder), p.stderr)

    def test_explicit_ec_parameters_report_a_safe_hint_before_listening(self):
        cert, key = certificate(self.folder, "explicit", encoding="explicit")
        env = {**ENV, CERT: str(cert), KEY: str(key), "BLOOD_DAV_AUTH": "tester:private-fixture"}
        expected = (b"blood-dav: could not load TLS identity. Check the PEM certificate and "
                    b"matching unencrypted key. For P-256 on macOS, try "
                    b"-pkeyopt ec_param_enc:named_curve.\n")
        with tempfile.TemporaryDirectory() as disk:
            for root in ("--memory", disk):
                with self.subTest(memory=root == "--memory"):
                    proc = subprocess.run([sys.argv[1], root, "--port", "0", "--log"],
                                          env=env, capture_output=True, timeout=TIMEOUT)
                    self.assertEqual(proc.returncode, 1)
                    self.assertEqual(proc.stdout, b"")
                    self.assertEqual(proc.stderr, expected)

    def test_libressl_short_p256_identity(self):
        # Force the encoding shape without waiting for a random key to
        # begin with zero. OpenSSL derives the public point and signs the
        # certificate. No fixture identity survives the temporary directory.
        def sequence(body):
            size = bytes([len(body)])
            return b"\x30" + (b"\x81" if len(body) >= 128 else b"") + size + body

        def pem(label, data):
            encoded = base64.b64encode(data)
            lines = [encoded[i:i+64] for i in range(0, len(encoded), 64)]
            return b"\n".join([b"-----BEGIN " + label + b"-----", *lines,
                               b"-----END " + label + b"-----", b""])

        def openssl(*args):
            return subprocess.run(["openssl", *args], check=True, capture_output=True,
                                  cwd=self.folder, env=ENV, timeout=TIMEOUT).stdout

        curve = bytes.fromhex("06082a8648ce3d030107")
        algorithm = sequence(bytes.fromhex("06072a8648ce3d0201") + curve)
        cert = self.folder / "short.crt"
        key = self.folder / "short.key"
        env = {CERT: str(cert), KEY: str(key)}
        for width in (31, 30, 24):
            value = b"\x01" + os.urandom(width - 1)
            canonical = sequence(b"\x02\x01\x01\x04\x20" + value.rjust(32, b"\0") + b"\xa0\x0a" + curve)
            key.write_bytes(pem(b"EC PRIVATE KEY", canonical))
            openssl("req", "-new", "-x509", "-key", key, "-days", "1", "-config", "request.cnf", "-out", cert)
            point = openssl("pkey", "-in", key, "-pubout", "-outform", "DER")[-65:]
            self.assertEqual(point[0], 4)
            inner = sequence(b"\x02\x01\x01\x04" + bytes([width]) + value + b"\xa1\x44\x03\x42\0" + point)
            short = sequence(b"\x02\x01\0" + algorithm + b"\x04" + bytes([len(inner)]) + inner)
            key.write_bytes(pem(b"PRIVATE KEY", short))
            ctx = ssl.create_default_context(cafile=str(cert))
            with tempfile.TemporaryDirectory() as disk:
                for root in ("--memory", disk):
                    with self.subTest(width=width, memory=root == "--memory"), \
                            server(sys.argv[1], env, root) as (_, port):
                        conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=ctx)
                        with contextlib.closing(conn):
                            self.request(conn, "PROPFIND", "/", 207, **{"Depth": "0"})

                # Normalization must preserve the embedded point and leave
                # certificate matching to TLS. Never accept trailing DER.
                for name, chain, data in (
                    ("wrong certificate", self.cert, short),
                    ("wrong point", cert, short[:-1] + bytes([short[-1] ^ 1])),
                    ("trailing byte", cert, short + b"\0"),
                    ("truncated", cert, short[:-1]),
                ):
                    key.write_bytes(pem(b"PRIVATE KEY", data))
                    for root in ("--memory", disk):
                        with self.subTest(width=width, invalid=name, memory=root == "--memory"):
                            result = subprocess.run([sys.argv[1], root, "--port", "0"],
                                                    env={**ENV, **env, CERT: str(chain)},
                                                    capture_output=True, timeout=TIMEOUT)
                            self.assertEqual(result.returncode, 1)
                            self.assertEqual(result.stdout, b"")
                            self.assertIn(b"could not load TLS identity", result.stderr)

    def test_memory_session(self):
        with server(sys.argv[1], self.env) as (_, port):
            c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
            with contextlib.closing(c):
                c.connect()
                self.assertEqual(c.sock.version(), "TLSv1.3")
                self.assertEqual(c.sock.selected_alpn_protocol(), "http/1.1")
                c.request("PROPFIND", "/", headers={"Depth": "0"})
                with c.getresponse() as reply:
                    self.assertEqual(reply.status, 207)
                    self.assertIn(b"multistatus", reply.read())
                sock = c.sock
                parts = [b"x" * 110, b"\0\xff" * 40000]
                self.request(c, "PUT", "/item", 201, iter(parts))
                self.assertEqual(self.request(c, "HEAD", "/item", 200), b"")
                self.assertEqual(self.request(c, "GET", "/item", 200), b"".join(parts))
                self.assertEqual(self.request(c, "GET", "https://localhost/item", 200), b"".join(parts))
                self.request(c, "DELETE", "/item", 204)
                self.assertIs(sock, c.sock)

    def test_disk_stream_and_conditional_cleanup(self):
        with tempfile.TemporaryDirectory() as root, server(sys.argv[1], self.env, root) as (_, port):
            c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
            with contextlib.closing(c):
                data = bytes(range(256)) * 8193
                self.request(c, "PUT", "/large", 201, data)
                self.assertEqual(self.request(c, "GET", "/large", 200), data)
                part = self.request(c, "GET", "/large", 206, Range="bytes=65535-133333")
                self.assertEqual(part, data[65535:133334])
                self.request(c, "PUT", "/large", 412, iter([b"stale"]), **{"If-Match": '"stale"'})
                self.assertEqual(Path(root, "large").read_bytes(), data)
                self.assertFalse(list(Path(root, ".blood-dav").glob("upload-*")))

    def secure_socket(self, port):
        raw = socket.create_connection(("127.0.0.1", port), TIMEOUT)
        return self.ctx.wrap_socket(raw, server_hostname="127.0.0.1", suppress_ragged_eofs=False)

    def test_close_notify_and_pipelining(self):
        with server(sys.argv[1], self.env) as (_, port), self.secure_socket(port) as conn:
            conn.sendall(b"PUT /p HTTP/1.1\r\nHost: localhost\r\nContent-Length: 5\r\n\r\n"
                         b"helloGET /p HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            reply = bytearray()
            while data := conn.recv(4096):
                reply.extend(data)
            self.assertIn(b"HTTP/1.1 201 ", reply)
            self.assertIn(b"HTTP/1.1 200 ", reply)
            self.assertTrue(reply.endswith(b"hello"))

    def test_reject_cleartext_and_stop_with_pending_handshake(self):
        with server(sys.argv[1], self.env) as (proc, port):
            with socket.create_connection(("127.0.0.1", port), TIMEOUT) as raw:
                raw.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                with contextlib.suppress(ConnectionResetError):
                    self.assertNotIn(b"HTTP/", raw.recv(1024))
            with socket.create_connection(("127.0.0.1", port), TIMEOUT):
                c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
                with contextlib.closing(c):
                    self.request(c, "OPTIONS", "/", 200)
                    proc.terminate()
                    self.assertEqual(proc.wait(timeout=3), 0)

    def test_cancel_incomplete_upload(self):
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=sig), tempfile.TemporaryDirectory() as root:
                doc = Path(root, "saved")
                doc.write_bytes(b"original")
                with server(sys.argv[1], self.env, root) as (proc, port), self.secure_socket(port) as conn:
                    conn.sendall(b"PUT /saved HTTP/1.1\r\nHost: localhost\r\nExpect: 100-continue\r\n"
                                 b"Content-Length: 2000000\r\n\r\n")
                    self.assertEqual(conn.recv(2048), b"HTTP/1.1 100 Continue\r\n\r\n")
                    conn.sendall(b"partial")
                    self.assertTrue(list(Path(root, ".blood-dav").glob("upload-*")))
                    proc.send_signal(sig)
                    self.assertEqual(proc.wait(timeout=3), 0)
                    self.assertEqual(doc.read_bytes(), b"original")
                    self.assertFalse(list(Path(root, ".blood-dav").glob("upload-*")))

    def test_cors_and_tls_authentication(self):
        origin = "https://app.example"
        pair = "writer:temporary"
        env = {**self.env, "BLOOD_DAV_AUTH": pair, "BLOOD_DAV_CORS_ORIGINS": origin}
        with server(sys.argv[1], env, bind_ip="127.0.0.1") as (_, port):
            c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
            with contextlib.closing(c):
                auth = "Basic " + base64.b64encode(pair.encode()).decode()
                for method, status, extra in [
                    ("OPTIONS", 204, {"Access-Control-Request-Method": "PROPFIND",
                                      "Access-Control-Request-Headers": "authorization, depth"}),
                    ("PROPFIND", 401, {}),
                    ("PROPFIND", 207, {"Authorization": auth, "Depth": "0"}),
                ]:
                    c.request(method, "/", headers={"Origin": origin, **extra})
                    with c.getresponse() as reply:
                        self.assertEqual(reply.status, status)
                        self.assertEqual(reply.headers["Access-Control-Allow-Origin"], origin)
                        self.assertEqual(reply.headers["Access-Control-Allow-Credentials"], "true")
                        if status == 401:
                            schemes = reply.headers.get_all("WWW-Authenticate")
                            self.assertEqual([s.split()[0] for s in schemes], ["Digest", "Basic"])
                        reply.read()

    def test_basic_over_tls(self):
        pair = "sample:temporary-test-password"
        env = {**self.env, "BLOOD_DAV_AUTH": pair}
        with server(sys.argv[1], env) as (_, port):
            c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
            with contextlib.closing(c):
                c.request("GET", "/secret")
                with c.getresponse() as reply:
                    self.assertEqual(reply.status, 401)
                    schemes = reply.headers.get_all("WWW-Authenticate")
                    self.assertEqual([s.split()[0] for s in schemes], ["Digest", "Basic"])
                    digest = Digest(schemes[0], pair)
                    reply.read()
                auth = "Basic " + base64.b64encode(pair.encode()).decode()
                self.request(c, "PUT", "/secret", 201, b"test", Authorization=auth)
                self.assertEqual(self.request(c, "GET", "/secret", 200, Authorization=auth), b"test")
                self.assertEqual(self.request(c, "GET", "/secret", 200,
                                              Authorization=digest.sign("GET", "/secret")), b"test")

    def test_user_roots_survive_restart(self):
        from prop_client import CUSTOM, QUERY, SET
        import xml.etree.ElementTree as ET

        pairs = ["one:local", "two:local"]
        auth = ["Basic " + base64.b64encode(p.encode()).decode() for p in pairs]
        env = {**self.env, "BLOOD_DAV_AUTH": "\n".join(pairs),
               "BLOOD_DAV_USER_ROOTS": "one:folder1:rw\ntwo:folder2:rw"}
        with tempfile.TemporaryDirectory() as root:
            for folder in ["folder1", "folder2"]:
                Path(root, folder).mkdir()
            for restart in (False, True):
                with server(sys.argv[1], env, root) as (_, port):
                    c = http.client.HTTPSConnection("127.0.0.1", port, timeout=TIMEOUT, context=self.ctx)
                    with contextlib.closing(c):
                        for i, data in enumerate((b"first", b"second")):
                            if not restart:
                                self.request(c, "PUT", "/file", 201, data, Authorization=auth[i])
                                if i == 0:
                                    self.request(c, "PROPPATCH", "/file", 207, SET.encode(), Authorization=auth[i])
                            self.assertEqual(self.request(c, "GET", "/file", 200, Authorization=auth[i]), data)
                            xml = self.request(c, "PROPFIND", "/file", 207, QUERY.encode(), Authorization=auth[i])
                            self.assertEqual(bool(ET.fromstring(xml).findtext(".//" + CUSTOM)), i == 0)
                self.assertEqual(Path(root, "folder1", "file").read_bytes(), b"first")
                self.assertEqual(Path(root, "folder2", "file").read_bytes(), b"second")
                self.assertFalse(Path(root, ".blood-dav").exists())

    def test_refuse_before_continue(self):
        env = {**self.env, "BLOOD_DAV_AUTH": "sample:temporary-test-password"}
        with tempfile.TemporaryDirectory() as root, server(sys.argv[1], env, root) as (_, port):
            with self.secure_socket(port) as conn:
                conn.sendall(b"PUT /doc HTTP/1.1\r\nHost: localhost\r\nExpect: 100-continue\r\n"
                             b"Content-Length: 2000000\r\n\r\n")
                with conn.makefile("rb") as stream:
                    self.assertTrue(stream.readline().startswith(b"HTTP/1.1 401 "))
            self.assertFalse(list(Path(root, ".blood-dav").glob("upload-*")))
            self.assertFalse(Path(root, "doc").exists())


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
