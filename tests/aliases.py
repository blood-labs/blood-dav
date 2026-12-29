"""Check URI identity, collection operations and local volume alias handling."""
import http.client
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from urllib.parse import quote
import xml.etree.ElementTree as ET

from files import Server
from locks import EXCLUSIVE
from loopback import DAV, TIMEOUT
from prop_client import CUSTOM, QUERY, SET


class Contract:
    root = None

    def lock(self, path, depth="0"):
        headers, _ = self.expect(200, "LOCK", path, EXCLUSIVE, Depth=depth)
        return headers["Lock-Token"]

    def test_request_target_path_and_query_syntax(self):
        origin = f"http://127.0.0.1:{self.port}"
        path = "/" + quote("snow 雪|[]")
        self.expect(201, "PUT", path, b"saved")
        self.expect(200, "OPTIONS", "*")
        for prefix in ("", origin):
            for suffix in ("/raw|pipe", "/raw[bracket]", '/raw"quote', "/raw{brace}",
                           path + "?bad=%", path + "?bad=%0", path + "?bad=%zz", path + "?q=[x]"):
                with self.subTest(target=prefix + suffix):
                    self.expect(400, "PUT", prefix + suffix, b"changed")
            # HTTP request targets carry UTF-8 octets as percent escapes.
            with socket.create_connection(("127.0.0.1", self.port), TIMEOUT) as conn:
                conn.sendall((f"GET {prefix}/snow%20雪%7C%5B%5D HTTP/1.1\r\n"
                              "Host: localhost\r\nConnection: close\r\n\r\n").encode())
                with http.client.HTTPResponse(conn) as reply:
                    reply.begin()
                    self.assertEqual(reply.status, 400)
                    reply.read()
            valid = prefix + path + "?x=one?two&next=/a/../b&name=%E9%9B%AA"
            self.assertEqual(self.expect(200, "GET", valid)[1], b"saved")
            self.expect(207, "PROPFIND", valid, Depth="0")
        self.expect(200, "GET", "/" + path)
        self.expect(200, "OPTIONS", origin + "?query=%20")
        self.expect(400, "OPTIONS", origin + "?query=%")

    def test_origins_and_destination_syntax(self):
        self.expect(201, "PUT", "/file", b"payload")
        origin = f"127.0.0.1:{self.port}"
        headers, _ = self.expect(201, "COPY", "/file", Destination=f"HTTP://{origin}/a%20b")
        self.assertEqual(headers["Location"], "/a%20b")
        for dest in ("//other/file", "relative", "http://user@" + origin + "/file",
                     "/bad%2Fsegment", "/bad%5Csegment", "/%2e%2e/escape", "/a#fragment",
                     "/raw|pipe", "/raw[bracket]", '/raw"quote', "/raw{brace}", "/path?q=%zz",
                     f"http://{origin}/raw|pipe"):
            self.expect(400, "MOVE", "/file", Destination=dest)
        for dest in (f"https://{origin}/other", "http://other.example/new", "http://127.0.0.1/new"):
            self.expect(502, "MOVE", "/file", Destination=dest)
        self.expect(201, "COPY", "/file", Destination="/valid%7Cpipe?query=/a/../b")
        self.assertEqual(self.expect(200, "GET", "/valid%7Cpipe")[1], b"payload")
        self.expect(403, "COPY", "/file", Destination="/%66ile")
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"payload")

    def test_collection_names_and_depth(self):
        headers, _ = self.expect(201, "MKCOL", "/a%20b")
        self.assertEqual(headers["Content-Location"], "/a%20b/")
        headers, data = self.expect(207, "PROPFIND", "/a%20b?x", Depth="0")
        self.assertEqual(headers["Content-Location"], "/a%20b/")
        self.assertEqual(ET.fromstring(data).findtext(f"{DAV}response/{DAV}href"), "/a%20b/")
        self.expect(201, "PUT", "/a%20b/file", b"content")
        self.expect(400, "MOVE", "/a%20b/", Depth="0", Destination="/moved")
        self.expect(400, "DELETE", "/a%20b", Depth="0")
        headers, _ = self.expect(201, "MOVE", "/a%20b", Depth="Infinity", Destination="/moved")
        self.assertEqual(headers["Location"], "/moved/")
        self.expect(201, "COPY", "/moved/file", Depth="1", Destination="/f")
        self.expect(201, "MOVE", "/f", Depth="0", Destination="/plain")
        self.expect(404, "GET", "/plain/")
        self.expect(404, "DELETE", "/plain/?q=1")
        self.expect(400, "PUT", "/plain/?q=1", b"ignored")
        self.expect(400, "LOCK", "/missing/", EXCLUSIVE)
        self.expect(409, "COPY", "/plain", Destination="/missing/")
        self.expect(204, "COPY", "/plain", Destination="/moved/")
        self.assertEqual(self.expect(200, "GET", "/moved")[1], b"content")
        self.expect(204, "DELETE", "/plain", Depth="0")

    def test_descendant_precondition_stops_before_publishing(self):
        self.expect(201, "MKCOL", "/tree")
        self.expect(201, "MKCOL", "/tree/sub")
        child = "/tree/sub/file%20%26%20notes"
        self.expect(201, "PUT", child, b"new")
        tag = self.expect(200, "GET", child)[0]["ETag"]
        self.expect(201, "MKCOL", "/target")
        self.expect(201, "PUT", "/target/kept", b"old")
        condition = {"If-None-Match": tag}
        for method in ("COPY", "MOVE", "DELETE"):
            dest = {} if method == "DELETE" else {"Destination": "/target/"}
            _, data = self.expect(207, method, "/tree/", **dest, **condition)
            rows = ET.fromstring(data).findall(DAV + "response")
            self.assertEqual([(row.findtext(DAV + "href"), row.findtext(DAV + "status"))
                              for row in rows], [(child, "HTTP/1.1 412 Precondition Failed")])
            self.assertEqual(self.expect(200, "GET", child)[1], b"new")
            self.assertEqual(self.expect(200, "GET", "/target/kept")[1], b"old")
        self.expect(204, "COPY", "/tree", Depth="0", Destination="/target", **condition)
        self.expect(404, "GET", "/target/kept")
        self.expect(404, "PROPFIND", "/target/sub")

    def test_case_and_normalization_follow_the_served_volume(self):
        self.expect(201, "MKCOL", "/Folder")
        for original, alternate in (("Name", "nAME"), ("é", "e\u0301")):
            with self.subTest(name=original):
                key = "/Folder/" + quote(original)
                other = "/Folder/" + quote(alternate)
                self.expect(201, "PUT", key, b"content")
                token = self.lock(key)
                tag = self.expect(200, "GET", key)[0]["ETag"]
                if self.root is None or not (self.root / "Folder" / alternate).exists():
                    # On a case-sensitive filesystem each spelling owns its own state.
                    self.expect(404, "GET", other)
                    self.expect(201, "PUT", other, b"different")
                    self.assertEqual(self.expect(200, "GET", key)[1], b"content")
                    self.expect(204, "DELETE", other)
                else:
                    self.assertEqual(self.expect(200, "GET", other)[0]["ETag"], tag)
                    self.expect(423, "PUT", other, b"blocked")
                    self.expect(423, "DELETE", other)
                    self.expect(423, "MOVE", other, Destination="/moved")
                    self.expect(403, "COPY", key, Destination=other)
                    self.expect(423, "PROPPATCH", other, SET.encode())
                    self.expect(207, "PROPPATCH", other, SET.encode(), If=f"<{other}> ({token})")
                    _, response = self.expect(207, "PROPFIND", key, QUERY.encode(), Depth="0")
                    self.assertEqual(ET.fromstring(response).findtext(".//" + CUSTOM), "A & B ")
                    self.expect(204, "PUT", other, b"authorized", If=f"<{other}> ({token} [{tag}])")
                    self.expect(412, "PUT", key, b"stale", If=f"({token})", **{"If-Match": tag})
                    self.assertEqual(self.expect(200, "GET", key)[1], b"authorized")
                self.expect(204, "UNLOCK", key, **{"Lock-Token": token})
                self.expect(204, "DELETE", key)


class Memory(Contract, Server):
    pass


class Disk(Contract, Server):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.arguments = [directory.name]
        super().setUp()

    def test_parent_aliases_cannot_escape_resource_locks(self):
        self.expect(201, "MKCOL", "/Folder")
        self.expect(201, "PUT", "/Folder/file", b"protected")
        self.expect(201, "PUT", "/source", b"source")
        token = self.lock("/Folder/", "infinity")
        if not (self.root / "folder").exists():
            self.expect(201, "MKCOL", "/folder")
            self.expect(201, "PUT", "/folder/new", b"distinct")
            self.expect(423, "PUT", "/Folder/new", b"denied")
            return
        self.expect(423, "PUT", "/folder/new", b"denied")
        self.expect(423, "MKCOL", "/foLder/sub")
        self.expect(423, "COPY", "/source", Destination="/folder/new")
        self.expect(423, "MOVE", "/source", Destination="/folder/fILe")
        self.expect(423, "DELETE", "/FOLDER")
        self.expect(204, "UNLOCK", "/folder/", **{"Lock-Token": token})
        self.expect(403, "MOVE", "/Folder", Destination="/folder/sub")
        self.assertEqual(self.expect(200, "GET", "/Folder/file")[1], b"protected")
        self.expect(204, "DELETE", "/folder/file")
        self.expect(201, "PUT", "/Folder/FILE", b"after removal")
        self.lock("/Folder/file")
        self.expect(423, "PUT", "/folder/FILE", b"denied")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
