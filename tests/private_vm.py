"""Private IPv4 integration test for the network-isolated Linux package guest only."""
import base64
import http.client
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import unittest

from tls import CERT, ENV, KEY, TIMEOUT, certificate, server

ORIGIN = "https://client.example"
AUTH = {"BLOOD_DAV_AUTH": "fixture:temporary"}
BASIC = "Basic " + base64.b64encode(b"fixture:temporary").decode()


class PrivateListener(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Never run these binds on a developer machine or a hosted CI runner.
        if (sys.platform != "linux" or os.getppid() != 1 or not Path("/expected-version").is_file()
                or os.listdir("/sys/class/net") != ["lo"]):
            raise RuntimeError("requires the isolated scripts/linux/init guest")

    def exercise(self, ip, root, env, ctx):
        with server(sys.argv[1], env, root, bind_ip=ip) as (_, port):
            def request(method, path, status, fields=None, body=None, *, authenticated=True):
                client = http.client.HTTPSConnection(ip, port, context=ctx, timeout=TIMEOUT)
                headers = {"Origin": ORIGIN, **(fields or {})}
                if authenticated:
                    headers["Authorization"] = BASIC
                try:
                    client.request(method, path, body, headers)
                    with client.getresponse() as reply:
                        payload = reply.read()
                        self.assertEqual(reply.status, status, (method, path))
                        self.assertEqual(reply.headers["Access-Control-Allow-Origin"], ORIGIN)
                        self.assertEqual(reply.headers["Access-Control-Allow-Credentials"], "true")
                        return reply.headers, payload
                finally:
                    client.close()

            request("OPTIONS", "/", 401, authenticated=False)
            request("OPTIONS", "/", 204, {"Access-Control-Request-Method": "PROPFIND",
                    "Access-Control-Request-Headers": "Authorization, Depth"}, authenticated=False)
            self.assertEqual(request("OPTIONS", "/", 200)[0]["DAV"], "1, 2, 3")
            self.assertIn(b"multistatus", request("PROPFIND", "/", 207, {"Depth": "1"})[1])
            data = bytes(range(256)) * 16
            request("PUT", "/file", 201, {"If-None-Match": "*"}, data)
            headers, received = request("GET", "/file", 200)
            self.assertEqual(received, data)
            tag = headers["ETag"]
            self.assertTrue(tag and not tag.startswith("W/"))
            request("PUT", "/file", 204, {"If-Match": tag}, data[::-1])
            request("PUT", "/file", 412, {"If-Match": tag}, data)
            request("MOVE", "/file", 201, {"Destination": f"https://{ip}:{port}/moved"})
            self.assertEqual(request("GET", "/moved", 200)[1], data[::-1])
            request("DELETE", "/moved", 204)

    def test_private_and_shared_addresses(self):
        for ip in ("100.80.42.1", "192.168.43.2"):
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                cert, key = certificate(folder, "private", ip=ip)
                tls = {CERT: str(cert), KEY: str(key)}
                for settings in ({}, AUTH, tls):
                    with self.subTest(ip=ip, configured=sorted(settings)):
                        result = subprocess.run([sys.argv[1], "--memory", "--read-only",
                                                 "--bind", ip, "--port", "0"],
                                                env={**ENV, **settings}, capture_output=True, timeout=TIMEOUT)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, b"")
                ctx = ssl.create_default_context(cafile=str(cert))
                ctx.minimum_version = ssl.TLSVersion.TLSv1_3
                env = {**tls, **AUTH, "BLOOD_DAV_CORS_ORIGINS": ORIGIN}
                disk = folder / "root"
                disk.mkdir()
                for root in (disk, "--memory"):
                    with self.subTest(ip=ip, memory=root == "--memory"):
                        self.exercise(ip, root, env, ctx)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
