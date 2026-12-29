"""Perform authenticated DAV exchanges with temporary principals on loopback."""
import os
import subprocess
import sys
import tempfile
import unittest

from digest_client import Digest
from files import Server
from locks import EXCLUSIVE
from loopback import DAV
import xml.etree.ElementTree as ET


class Authentication(Server):
    environment = {"BLOOD_DAV_AUTH": "writer:test:only\neditor:local"}

    def credentials(self, pair="writer:test:only", **options):
        reply, _ = self.expect(401, "OPTIONS", "/")
        self.assertEqual(len(reply.get_all("WWW-Authenticate")), 1)
        challenge = reply["WWW-Authenticate"]
        self.assertNotIn("Basic", challenge)
        return Digest(challenge, pair, **options)

    def test_signed_absolute_form(self):
        auth = self.credentials()
        target = "http://local.example/file?mode=dav"
        self.expect(201, "PUT", target, b"absolute", Authorization=auth)
        self.assertEqual(self.expect(200, "GET", "/file", Authorization=auth)[1], b"absolute")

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

    def test_lock_creator_is_the_authenticated_account(self):
        writer, editor = self.credentials(), self.credentials("editor:local")
        # DAV:owner contains "editor". It is user-supplied descriptive XML.
        self.expect(201, "PUT", "/draft", b"saved", Authorization=writer)
        headers, _ = self.expect(200, "LOCK", "/draft", EXCLUSIVE, Authorization=writer)
        token = headers["Lock-Token"]
        for method in ("PUT", "PROPPATCH", "DELETE", "MOVE"):
            with self.subTest(method=method):
                _, body = self.expect(423, method, "/draft", b"new" if method == "PUT" else None,
                                      Authorization=editor, If=f"({token})", Destination="/next")
                err = ET.fromstring(body)
                self.assertEqual(err.findtext(f"{DAV}lock-token-submitted/{DAV}href"), "/draft")
        self.expect(403, "LOCK", "/draft", If=f"({token})", Authorization=editor)
        self.expect(403, "UNLOCK", "/draft", **{"Lock-Token": token}, Authorization=editor)
        self.assertEqual(self.expect(200, "GET", "/draft", Authorization=writer)[1], b"saved")
        self.expect(204, "PUT", "/draft", b"updated", If=f"({token})", Authorization=writer)
        self.expect(204, "UNLOCK", "/draft", **{"Lock-Token": token}, Authorization=writer)

    def test_independent_shared_owners_and_refresh(self):
        writer, editor = self.credentials(), self.credentials("editor:local")
        shared = EXCLUSIVE.replace(b"exclusive", b"shared")
        one = self.expect(201, "LOCK", "/doc", shared, Authorization=writer)[0]["Lock-Token"]
        two = self.expect(200, "LOCK", "/doc", shared, Authorization=editor)[0]["Lock-Token"]
        self.assertNotEqual(one, two)
        self.expect(423, "PUT", "/doc", b"wrong lock", If=f"({one})", Authorization=editor)
        self.expect(204, "PUT", "/doc", b"proper lock", If=f"({two})", Authorization=editor)
        head, body = self.expect(200, "LOCK", "/doc", If=f"({one})", Authorization=writer,
                                 Timeout="Second-100", Depth="1")
        self.assertNotIn("Lock-Token", head)
        root = ET.fromstring(body)
        tokens = {e.text for e in root.findall(f".//{DAV}locktoken/{DAV}href")}
        self.assertEqual(tokens, {one[1:-1], two[1:-1]})
        self.assertEqual(head["Time-Out"], "Second-100")
        self.assertEqual(head["Timeout"], root.findtext(f".//{DAV}timeout"))
        self.expect(204, "UNLOCK", "/doc", **{"Lock-Token": two}, Authorization=editor)
        self.expect(423, "PUT", "/doc", b"locked", Authorization=editor)

    def test_subtree_checks_on_both_sides(self):
        writer, editor = self.credentials(), self.credentials("editor:local")
        self.expect(201, "MKCOL", "/group", Authorization=writer)
        self.expect(201, "PUT", "/group/one", b"one", Authorization=writer)
        self.expect(201, "PUT", "/two", b"two", Authorization=editor)
        head, body = self.expect(200, "LOCK", "/group", EXCLUSIVE, Depth="infinity",
                                 Authorization=writer, Timeout="Infinite")
        token = head["Lock-Token"]
        self.assertEqual(ET.fromstring(body).findtext(f".//{DAV}lockroot/{DAV}href"), "/group/")
        self.assertEqual(head["Time-Out"], "Second-3600")
        self.expect(423, "MOVE", "/group/one", Destination="/new", If=f"({token})", Authorization=editor)
        self.expect(423, "COPY", "/two", Destination="/group/one",
                    If=f"</group/> ({token})", Authorization=editor)
        self.expect(204, "COPY", "/two", Destination="/group/one",
                    If=f"</group/> ({token})", Authorization=writer)
        self.assertEqual(self.expect(200, "GET", "/group/one", Authorization=writer)[1], b"two")

    def test_invalid_config_does_not_open_a_listener(self):
        for pair in ("", "a:", ":b", "a:b\na:c"):
            result = subprocess.run([sys.argv[1], "--memory", "--port", "0"],
                                    capture_output=True, timeout=5,
                                    env=dict(os.environ, BLOOD_DAV_AUTH=pair))
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b"127.0.0.1:", result.stdout)


class Discovery(Server):
    environment = dict(Authentication.environment, BLOOD_DAV_EXPERIMENTAL_CLASSES="1")

    def test_options_class_headers_on_challenge_and_errors(self):
        challenge, _ = self.expect(401, "OPTIONS", "*")
        self.assertEqual(challenge.get_all("DAV"), ["1, 2"])
        auth = Digest(challenge["WWW-Authenticate"], "writer:test:only")
        for status, path, body in [(200, "*", None), (415, "/", b"unexpected"), (400, "/%zz", None)]:
            reply, _ = self.expect(status, "OPTIONS", path, body, Authorization=auth)
            self.assertEqual(reply.get_all("DAV"), ["1, 2"])


class Disk(Authentication):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
