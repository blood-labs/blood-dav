"""Perform authenticated DAV exchanges with temporary principals on loopback."""
import os
import subprocess
import sys
import tempfile
import unittest

from digest_client import Digest
from files import Server


class Authentication(Server):
    environment = {"BLOOD_DAV_AUTH": "writer:test:only\neditor:local"}

    def credentials(self, pair="writer:test:only", **options):
        reply, _ = self.expect(401, "OPTIONS", "/")
        self.assertEqual(len(reply.get_all("WWW-Authenticate")), 1)
        challenge = reply["WWW-Authenticate"]
        self.assertNotIn("Basic", challenge)
        return Digest(challenge, pair, **options)

    def test_digest_and_private_names(self):
        first = self.credentials()
        second = self.credentials("editor:local", userhash=True)
        name = "/entry%20one,other?mode=local"
        self.expect(201, "PUT", name, b"ok", Authorization=first)
        self.assertEqual(self.expect(200, "GET", name, Authorization=second)[1], b"ok")
        self.expect(401, "PUT", name, b"discard", Authorization=self.credentials("writer:wrong"))
        self.expect(401, "GET", name, Authorization=first.sign("GET", "/elsewhere"))
        self.assertEqual(self.expect(200, "GET", name, Authorization=first)[1], b"ok")

    def test_counted_requests_on_separate_connections(self):
        client = self.credentials()
        first = client.sign("PROPFIND", "/")
        second = client.sign("PROPFIND", "/")
        self.expect(207, "PROPFIND", "/", Authorization=second)
        self.expect(207, "PROPFIND", "/", Authorization=first)
        self.expect(401, "PROPFIND", "/", Authorization=first)
        self.expect(401, "GET", "/", Authorization='Basic d3JpdGVyOnRlc3Q6b25seQ==')
        bad = client.sign("PROPFIND", "/") + ', realm="blood-dav"'
        self.expect(401, "PROPFIND", "/", Authorization=bad)

    def test_invalid_config_does_not_open_a_listener(self):
        for pair in ("", "a:", ":b", "a:b\na:c"):
            result = subprocess.run([sys.argv[1], "--memory", "--port", "0"],
                                    capture_output=True, timeout=5,
                                    env=dict(os.environ, BLOOD_DAV_AUTH=pair))
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"127.0.0.1:", result.stdout)


class Disk(Authentication):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
