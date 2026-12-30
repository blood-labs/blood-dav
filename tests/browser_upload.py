"""The optional picker uses create-only WebDAV PUT in the displayed folder."""
import base64
import hashlib
import http.client
from pathlib import Path
import socket
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from urllib.parse import quote

from browse import Index
from files import Server
from locks import EXCLUSIVE
from loopback import TIMEOUT
from user_roots import Accounts


CREATE = {"If-None-Match": "*", "Content-Type": "application/octet-stream"}
OPTIONS = ["--browse", "--upload"]


class Upload:
    prefix = "/team"

    def test_picker_and_create_only_put(self):
        folder = self.prefix + "/" + quote('Q & "1" <dir> #? 雪', safe="") + "/"
        name = quote("résumé <b> & #? +%' 雪.bin", safe="")
        path = folder + name
        self.expect(201, "MKCOL", folder)
        self.expect(405, "PUT", folder[:-1], b"duplicate", **CREATE)
        h, page = self.expect(200, "GET", folder[:-1] + "?query")
        tags = Index(page).tags
        self.assertNotIn("dir", tags)
        self.assertEqual(tags.count("form"), 1)
        self.assertEqual(tags.count("script"), 1)
        self.assertIn(f'data-folder="{folder}"'.encode(), page)
        self.assertIn(b'type="file"', page)
        self.assertIn(b'<progress', page)
        self.assertIn(b'role="status"', page)
        self.assertIn(b'>Cancel</button>', page)
        policy = h["Content-Security-Policy"]
        for tag in ("script", "style"):
            text = page.split(f"<{tag}>".encode())[1].split(f"</{tag}>".encode())[0]
            digest = base64.b64encode(hashlib.sha256(text).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", policy)
        for rule in ("default-src 'none'", "connect-src 'self'", "form-action 'none'", "base-uri 'none'"):
            self.assertIn(rule, policy)
        self.assertNotIn("unsafe-inline", policy)
        self.assertIn(b"setRequestHeader('If-None-Match', '*')", page)
        head, payload = self.expect(200, "HEAD", folder)
        self.assertEqual(payload, b"")
        self.assertEqual(int(head["Content-Length"]), len(page))
        self.assertEqual(head["Content-Security-Policy"], policy)
        self.assertEqual(head["ETag"], h["ETag"])
        _, xml = self.expect(207, "PROPFIND", folder, Depth="0", If=f'([{h["ETag"]}])')
        self.assertEqual(ET.fromstring(xml).findtext(".//{DAV:}getetag"), h["ETag"])
        self.expect(304, "GET", folder, **{"If-None-Match": h["ETag"]})
        headers, _ = self.expect(200, "OPTIONS", folder)
        self.assertIn("GET", headers["Allow"])
        self.assertEqual(headers["DAV"], "1, 2, 3")

        original = bytes([0, 1, 255, 0, 42, 128])
        self.expect(201, "PUT", path, original, **CREATE)
        self.expect(412, "PUT", path, b"second", **CREATE)
        self.assertEqual(self.expect(200, "GET", path)[1], original)
        _, updated = self.expect(200, "GET", folder, **{"If-None-Match": h["ETag"]})
        self.assertIn(path, Index(updated).links)
        self.assertNotIn("b", Index(updated).tags)
        self.expect(201, "PUT", folder + "empty", b"", **CREATE)
        self.assertEqual(self.expect(200, "GET", folder + "empty")[1], b"")

    def test_locks_quota_and_size_limit(self):
        self.expect(201, "MKCOL", "/team/locked/")
        self.expect(200, "LOCK", "/team/locked/", EXCLUSIVE, Depth="infinity")
        self.expect(423, "PUT", "/team/locked/item", b"a", **CREATE)
        self.expect(404, "GET", "/team/locked/item")
        self.expect(507, "PUT", "/team/full", b"x" * 11, **CREATE)
        self.expect(404, "GET", "/team/full")
        self.expect(413, "PUT", "/team/large", **CREATE, **{"Content-Length": str(self.limit + 1)})
        self.expect(404, "GET", "/team/large")

    def test_interrupted_transfer_never_publishes_partial_bytes(self):
        self.expect(201, "PUT", "/team/old", b"saved", **CREATE)
        for target in ("old", "new"):
            with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
                conn.sendall((f"PUT /team/{target} HTTP/1.1\r\nHost: localhost\r\n"
                              "If-None-Match: *\r\nContent-Type: application/octet-stream\r\n"
                              "Content-Length: 9\r\n\r\nshort").encode())
                conn.shutdown(socket.SHUT_WR)
                with http.client.HTTPResponse(conn) as response:
                    response.begin()
                    self.assertEqual(response.status, 400)
                    response.read()
        self.expect(404, "GET", "/team/new")
        self.assertEqual(self.expect(200, "GET", "/team/old")[1], b"saved")
        self.expect(201, "PUT", "/team/new", b"retry", **CREATE)


class Memory(Upload, Server):
    limit = 2**24
    arguments = ["--memory", *OPTIONS, "--prefix", Upload.prefix, "--quota", "10"]


class Disk(Upload, Server):
    limit = 2**33

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arguments = [tmp.name, *OPTIONS, "--prefix", self.prefix, "--quota", "10", "--persist-locks"]
        super().setUp()


class Mapped(Accounts):
    arguments = ["--memory", *OPTIONS]

    def test_controls_and_permissions_follow_each_account(self):
        self.sign_in()
        self.expect(401, "GET", "/")
        self.expect(401, "PUT", "/item", b"x", **CREATE)
        for user, writable in ((self.first, True), (self.reader, False), (self.second, True)):
            h, page = self.expect(200, "GET", "/", Authorization=user)
            for tag in ("script", "form", "input", "progress"):
                self.assertEqual(tag in Index(page).tags, writable)
            self.assertEqual("connect-src" in h["Content-Security-Policy"], writable)
        self.expect(201, "PUT", "/item", b"one", Authorization=self.first, **CREATE)
        self.expect(403, "PUT", "/item", b"denied", Authorization=self.reader, **CREATE)
        self.expect(404, "GET", "/item", Authorization=self.reader)
        self.expect(201, "PUT", "/item", b"two", Authorization=self.second, **CREATE)
        self.assertEqual(self.expect(200, "GET", "/item", Authorization=self.first)[1], b"one")
        self.assertEqual(self.expect(200, "GET", "/item", Authorization=self.second)[1], b"two")


class MappedDisk(Mapped):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for folder in ("team-A", "team-B", "docs"):
            (Path(tmp.name) / folder).mkdir()
        self.arguments = [tmp.name, *OPTIONS]
        super().setUp()


class ReadOnly(Server):
    arguments = ["--memory", *OPTIONS, "--read-only"]

    def test_global_read_only_hides_form_and_forbids_put(self):
        _, page = self.expect(200, "GET", "/")
        self.assertTrue({"script", "form", "input", "progress"}.isdisjoint(Index(page).tags))
        self.expect(403, "PUT", "/item", b"denied", **CREATE)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
