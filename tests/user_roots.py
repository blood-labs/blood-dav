"""User-specific WebDAV roots on disk and in memory."""
import http.client
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from cors import CORS, LOCAL, preflight
from digest_client import Digest
from files import Server
from locks import EXCLUSIVE
from loopback import DAV, TIMEOUT
from partial_uploads import MEDIA
from prop_client import CUSTOM, QUERY, SET


ACCOUNTS = "first:a\nsecond:b\nreader:c"
FOLDERS = "reader:docs:ro\nsecond:team-B:rw\nfirst:team-A:rw"
CONFIG = {**CORS, "BLOOD_DAV_AUTH": ACCOUNTS, "BLOOD_DAV_USER_ROOTS": FOLDERS}


class Accounts(Server):
    environment = CONFIG

    def sign_in(self):
        def challenge():
            headers, _ = self.expect(401, "OPTIONS", "*")
            return headers["WWW-Authenticate"]

        self.first = Digest(challenge(), "first:a")
        self.second = Digest(challenge(), "second:b", userhash=True)
        self.reader = Digest(challenge(), "reader:c")


class Contract:
    def test_browser_shows_only_the_current_accounts_files(self):
        self.expect(201, "PUT", "/a.txt", b"one", Authorization=self.first)
        self.expect(201, "PUT", "/b.txt", b"two", Authorization=self.second)
        for user, own, other in [(self.first, b"a.txt", b"b.txt"), (self.second, b"b.txt", b"a.txt")]:
            headers, page = self.expect(200, "GET", "/", Authorization=user)
            self.assertEqual(headers.get_content_type(), "text/html")
            self.assertIn(own, page)
            self.assertNotIn(other, page)
        _, page = self.expect(200, "GET", "/", Authorization=self.reader)
        self.assertNotIn(b"a.txt", page)
        self.assertNotIn(b"b.txt", page)

    def test_files_properties_and_destinations(self):
        first, second = self.first, self.second
        tag = self.expect(201, "PUT", "/note", b"one", Authorization=first)[0]["ETag"]
        self.expect(404, "GET", "/note", Authorization=second)
        self.expect(201, "PUT", "/note", b"two", Authorization=second)
        self.expect(412, "PUT", "/note", b"wrong", Authorization=second, **{"If-Match": tag})
        self.expect(207, "PROPPATCH", "/note", SET.encode(), Authorization=first)
        self.expect(201, "COPY", "/note", Destination="/copy", Authorization=first)
        self.expect(201, "MOVE", "/copy", Destination="/moved", Authorization=first)
        self.expect(404, "GET", "/moved", Authorization=second)
        self.assertEqual(self.expect(200, "GET", "/moved", Authorization=first)[1], b"one")
        self.assertEqual(self.expect(200, "GET", "/note", Authorization=second)[1], b"two")
        for account, expected in ((first, {"/", "/note", "/moved"}), (second, {"/", "/note"})):
            _, xml = self.expect(207, "PROPFIND", "/", Depth="infinity", Authorization=account)
            hrefs = {e.text for e in ET.fromstring(xml).findall(f"{DAV}response/{DAV}href")}
            self.assertEqual(hrefs, expected)
            _, xml = self.expect(207, "PROPFIND", "/note", QUERY.encode(), Authorization=account)
            self.assertEqual(bool(ET.fromstring(xml).findtext(".//" + CUSTOM)), account is first)
        self.expect(404, "GET", "/team-A/note", Authorization=second)
        self.expect(409, "COPY", "/note", Destination="/team-A/note", Authorization=second)
        self.expect(204, "DELETE", "/note", Authorization=second)
        self.assertEqual(self.expect(200, "GET", "/note", Authorization=first)[1], b"one")

    def test_locks_in_identical_urls(self):
        for user in (self.first, self.second):
            self.expect(201, "PUT", "/same", b"start", Authorization=user)
        token = self.expect(200, "LOCK", "/same", EXCLUSIVE, Authorization=self.first)[0]["Lock-Token"]
        self.expect(423, "PUT", "/same", b"blocked", Authorization=self.first)
        self.expect(204, "PUT", "/same", b"allowed", Authorization=self.second)
        self.expect(412, "PUT", "/same", b"blocked", If=f"({token})", Authorization=self.second)
        _, body = self.expect(207, "PROPFIND", "/same", Authorization=self.second)
        self.assertNotIn(token[1:-1].encode(), body)
        self.expect(200, "LOCK", "/same", EXCLUSIVE, Authorization=self.second)
        self.expect(204, "UNLOCK", "/same", Authorization=self.first, **{"Lock-Token": token})

    def test_preflight_and_read_only_account(self):
        # Preflight has no credentials. Authorization still applies to the real request.
        self.expect(204, "OPTIONS", "/doc", **preflight("PUT", "Authorization"))
        h, _ = self.expect(403, "PUT", "/doc", Origin=LOCAL, Authorization=self.reader)
        self.assertEqual(h["Access-Control-Allow-Origin"], LOCAL)
        self.expect(201, "PUT", "/doc", b"ok", Origin=LOCAL, Authorization=self.first)
        for path in ("*", "/"):
            h, _ = self.expect(200, "OPTIONS", path, Authorization=self.reader)
            self.assertNotIn("DAV", h)
            self.assertNotIn("LOCK", h["Allow"])
            self.assertEqual(self.expect(200, "OPTIONS", path, Authorization=self.first)[0]["DAV"], "1, 2, 3")
        errors, _ = self.expect(415, "OPTIONS", "/", b"unexpected", Authorization=self.reader)
        self.assertNotIn("DAV", errors)
        for method in ["DELETE", "MKCOL", "COPY", "MOVE", "PROPPATCH", "LOCK", "UNLOCK"]:
            self.expect(403, method, "/doc", Authorization=self.reader)
        self.expect(404, "GET", "/doc", Authorization=self.reader)

    def test_resume_only_changes_the_selected_folder(self):
        self.expect(201, "PUT", "/same", b"one", Authorization=self.first)
        self.expect(201, "PUT", "/same", b"two", Authorization=self.second)
        headers = {"Content-Type": MEDIA, "X-Update-Range": "bytes=3-"}
        self.expect(403, "PATCH", "/same", b"?", Authorization=self.reader, **headers)
        self.expect(204, "PATCH", "/same", b"!", Authorization=self.first, **headers)
        self.expect(204, "PATCH", "/same", iter([b".", b"."]), Authorization=self.second, **headers)
        self.assertEqual(self.expect(200, "GET", "/same", Authorization=self.first)[1], b"one!")
        self.assertEqual(self.expect(200, "GET", "/same", Authorization=self.second)[1], b"two..")

    def test_interleaved_uploads_keep_their_original_account(self):
        with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
            auth = self.first.sign("PUT", "/overlap")
            conn.sendall((f"PUT /overlap HTTP/1.1\r\nHost: localhost\r\nAuthorization: {auth}\r\n"
                          "Expect: 100-continue\r\nTransfer-Encoding: chunked\r\n\r\n").encode())
            with conn.makefile("rb") as stream:
                self.assertEqual(stream.readline(), b"HTTP/1.1 100 Continue\r\n")
                self.assertEqual(stream.readline(), b"\r\n")
                conn.sendall(b"2\r\na1\r\n")
                self.expect(201, "PUT", "/overlap", b"b", Authorization=self.second)
                conn.sendall(b"2\r\na2\r\n0\r\n\r\n")
                self.assertTrue(stream.readline().startswith(b"HTTP/1.1 201 "))
        self.assertEqual(self.expect(200, "GET", "/overlap", Authorization=self.first)[1], b"a1a2")
        self.assertEqual(self.expect(200, "GET", "/overlap", Authorization=self.second)[1], b"b")

    def test_staged_upload_and_account_switch(self):
        body = b"a" * (2**20 + 1)
        self.expect(201, "PUT", "/same", body, Authorization=self.first)
        self.expect(201, "PUT", "/same", iter([b"one", b"two"]), Authorization=self.second)
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        self.addCleanup(client.close)
        for user, expected in [(self.first, body), (self.second, b"onetwo"), (self.first, body)]:
            client.request("GET", "/same", headers={"Authorization": user.sign("GET", "/same")})
            with client.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), expected)
                self.assertFalse(response.will_close)


class Memory(Contract, Accounts):
    arguments = ["--memory", "--browse"]

    def setUp(self):
        super().setUp()
        self.sign_in()


class Disk(Contract, Accounts):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("docs", "team-A", "team-B"):
            (self.root / name).mkdir()
        (self.root / "docs" / "public").write_bytes(b"read me")
        self.arguments = [folder.name, "--browse"]
        super().setUp()
        self.sign_in()

    def test_staging_location_and_early_refusal(self):
        self.assertEqual(self.expect(200, "GET", "/public", Authorization=self.reader)[1], b"read me")
        for user, code in [(self.reader, 403), (self.first, 100)]:
            with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as c:
                auth = user.sign("PUT", "/upload")
                c.sendall((f"PUT /upload HTTP/1.1\r\nHost: localhost\r\nAuthorization: {auth}\r\n"
                           "Expect: 100-continue\r\nContent-Length: 1048577\r\n\r\n").encode())
                with c.makefile("rb") as stream:
                    self.assertTrue(stream.readline().startswith(f"HTTP/1.1 {code} ".encode()))
                    if code == 100:
                        self.assertTrue(list((self.root / "team-A" / ".blood-dav").iterdir()))
                for folder in (self.root, self.root / "team-B", self.root / "docs"):
                    self.assertFalse((folder / ".blood-dav").exists())


class GlobalReadOnly(Accounts):
    arguments = ["--read-only", "--memory"]

    def test_global_read_only_wins(self):
        self.sign_in()
        self.expect(403, "OPTIONS", "/file", **preflight("PUT"))
        self.expect(403, "PUT", "/file", b"data", Authorization=self.first)
        self.assertNotIn("DAV", self.expect(200, "OPTIONS", "*", Authorization=self.first)[0])


class Configuration(unittest.TestCase):
    def reject(self, root, folders, accounts="name:example"):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_DAV_")}
        env["BLOOD_DAV_USER_ROOTS"] = folders
        if accounts is not None:
            env["BLOOD_DAV_AUTH"] = accounts
        proc = subprocess.run([sys.argv[1], root, "--port", "0"], env=env,
                              capture_output=True, timeout=TIMEOUT)
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, b"")

    def test_reject_incomplete_config(self):
        self.reject("--memory", "name:team:rw", None)
        self.reject("--memory", b"name:team:\xff")
        self.reject("--memory", "name:team:rw", "name:example\nextra:example")
        for raw in ["", "name:team", "name:team:x", "name:..:rw", "name:team/folder:rw",
                    "name:.blood-dav:rw", "name:team:rw\nname:B:rw", "user:team:ro"]:
            self.reject("--memory", raw)

    def test_reject_ambiguous_disk_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            (root / "alias").symlink_to(root / "data")
            (root / "file").touch()
            for name in ("missing", "DATA", "alias", "file"):
                self.reject(directory, f"name:{name}:rw")
            self.reject(directory, "name:data:rw\nother:DATA:ro", "name:one\nother:two")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
