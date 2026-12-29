"""Exercise an explicit listener on loopback only. Other IPs use native policy tests."""
import os
import subprocess
import sys
import unittest

from files import Server
from loopback import TIMEOUT

ORIGIN = "http://localhost:5173"


class ExplicitLoopback(Server):
    # Server checks the advertised host, actual ephemeral port and teardown.
    arguments = ["--bind", "127.0.0.1", "--memory"]
    environment = {"BLOOD_DAV_CORS_ORIGINS": ORIGIN}

    def test_cors_and_conditional_writes(self):
        preflight = {"Access-Control-Request-Method": "PUT",
                     "Access-Control-Request-Headers": "If-None-Match, If-Match"}
        h, _ = self.expect(204, "OPTIONS", "/doc", Origin=ORIGIN, **preflight)
        self.assertEqual(h["Access-Control-Allow-Origin"], ORIGIN)
        h, _ = self.expect(201, "PUT", "/doc", b"original", Origin=ORIGIN, **{"If-None-Match": "*"})
        stale, _ = self.expect(412, "PUT", "/doc", b"obsolete", Origin=ORIGIN, **{"If-Match": '"old"'})
        self.assertEqual(stale["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(stale["ETag"], h["ETag"])
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"original")

    def test_occupied_port_has_no_fallback(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
        other = subprocess.run([sys.argv[1], *self.arguments, "--port", str(self.port)],
                               capture_output=True, env=env, timeout=TIMEOUT)
        self.assertNotEqual(other.returncode, 0)
        self.assertEqual(other.stdout, b"")
        self.expect(200, "OPTIONS", "/")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
