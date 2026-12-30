"""RFC 4331 properties and logical byte accounting on disposable roots."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from files import Server
from locks import EXCLUSIVE
from loopback import DAV
from partial_uploads import APPEND
from prop_client import CUSTOM, QUERY as CUSTOM_QUERY, SET, serve
from user_roots import Accounts


PROPS = "<quota-used-bytes/><quota-available-bytes/>"
QUERY = f'<propfind xmlns="DAV:"><prop>{PROPS}</prop></propfind>'


class Checks:
    def space(self, used, free, path="/", **headers):
        _, xml = self.expect(207, "PROPFIND", path, QUERY, Depth="0", **headers)
        response = ET.fromstring(xml).find(f"{DAV}response")
        ps = response.find(f"{DAV}propstat")
        self.assertEqual(ps.findtext(f"{DAV}status"), "HTTP/1.1 200 OK")
        for key, expected in (("used", used), ("available", free)):
            self.assertEqual(ps.findtext(f"{DAV}prop/{DAV}quota-{key}-bytes"), str(expected))

    def full(self, *args, **kwargs):
        h, body = self.expect(507, *args, **kwargs)
        self.assertEqual(h.get_content_type(), "application/xml")
        self.assertNotIn("X-OC-Mtime", h)
        error = ET.fromstring(body)
        self.assertEqual(error.tag, DAV + "error")
        self.assertIsNotNone(error.find(DAV + "quota-not-exceeded"))


class Contract(Checks):
    def test_collection_properties(self):
        self.space(0, 10)
        self.expect(201, "MKCOL", "/folder")
        self.expect(201, "PUT", "/file", b"123")
        self.space(3, 7, "/folder/")
        _, body = self.expect(207, "PROPFIND", "/", QUERY, Depth="1")
        for r in ET.fromstring(body):
            expected = "404 Not Found" if r.findtext(DAV + "href") == "/file" else "200 OK"
            self.assertEqual(r.findtext(f"{DAV}propstat/{DAV}status"), "HTTP/1.1 " + expected)
        for selection, results in (("<allprop/>", []), ("<propname/>", [None, None]),
                                   (f"<allprop/><include>{PROPS}</include>", ["3", "7"])):
            request = f'<propfind xmlns="DAV:">{selection}</propfind>'
            _, xml = self.expect(207, "PROPFIND", "/", request, Depth="0")
            self.assertEqual([e.text for e in ET.fromstring(xml).iter()
                              if e.tag.startswith(DAV + "quota-")], results)
        for op in ("set", "remove"):
            update = f'<propertyupdate xmlns="DAV:"><{op}><prop>{PROPS}</prop></{op}></propertyupdate>'
            _, xml = self.expect(207, "PROPPATCH", "/", update)
            self.assertIn(b"403 Forbidden", xml)
        self.space(3, 7)

    def test_upload_replace_and_append(self):
        h, _ = self.expect(201, "PUT", "/a", b"1234", **{"Content-Type": "text/plain", "X-OC-Mtime": "1"})
        self.expect(201, "PUT", "/b", iter([b"567", b"890"]))
        self.space(10, 0)
        self.expect(412, "PUT", "/a", b"stale", **{"If-Match": '"old"'})
        self.full("PUT", "/a", iter([b"abc", b"de"]),
                  **{"Content-Type": "text/html", "X-OC-Mtime": "2", "If-Match": h["ETag"]})
        self.full("PATCH", "/a", b"!", **APPEND)
        self.full("PUT", "/large", b"x" * 1048577)
        self.expect(404, "GET", "/large")
        after, data = self.expect(200, "GET", "/a")
        self.assertEqual(data, b"1234")
        self.assertEqual(after["Content-Type"], "text/plain")
        for field in ("ETag", "Last-Modified"):
            self.assertEqual(after[field], h[field])
        self.expect(204, "PUT", "/a", b"same")
        self.expect(204, "PUT", "/a", b"a")
        self.space(7, 3)
        self.expect(204, "PATCH", "/a", iter([b"bc", b"d"]), **APPEND)
        self.assertEqual(self.expect(200, "GET", "/a")[1], b"abcd")
        self.space(10, 0)
        self.expect(204, "DELETE", "/b")
        self.expect(201, "PUT", "/new", b"123456")
        self.space(10, 0)

    def test_copy_move_and_subtree_replacement(self):
        self.expect(201, "MKCOL", "/a")
        self.expect(201, "MKCOL", "/a/b")
        self.expect(201, "PUT", "/a/b/n", b"1234")
        self.expect(201, "PUT", "/a/m", b"x")
        self.expect(201, "PUT", "/old", b"keep")
        self.full("COPY", "/a", Destination="/copy")
        self.expect(404, "GET", "/copy")
        self.expect(412, "COPY", "/a", Destination="/old", Overwrite="F")
        self.assertEqual(self.expect(200, "GET", "/old")[1], b"keep")
        self.expect(201, "COPY", "/a", Destination="/empty", Depth="0")
        self.space(9, 1, "/empty")
        self.expect(204, "COPY", "/a", Destination="/old")
        self.space(10, 0)
        self.expect(201, "MOVE", "/old", Destination="/new")
        self.space(10, 0)
        self.expect(204, "MOVE", "/new/m", Destination="/a")
        self.space(5, 5)
        self.expect(204, "DELETE", "/new")
        self.space(1, 9)
        self.expect(204, "COPY", "/a", Destination="/empty")
        self.space(2, 8)

    def test_failed_overwrite_preserves_destination_and_properties(self):
        self.expect(201, "MKCOL", "/src")
        self.expect(201, "PUT", "/src/file", b"123456")
        h, _ = self.expect(201, "PUT", "/dst", b"safe")
        self.expect(207, "PROPPATCH", "/dst", SET.encode())
        self.full("COPY", "/src", Destination="/dst")
        current, data = self.expect(200, "GET", "/dst")
        self.assertEqual((current["ETag"], data), (h["ETag"], b"safe"))
        _, xml = self.expect(207, "PROPFIND", "/dst", CUSTOM_QUERY, Depth="0")
        self.assertIsNotNone(ET.fromstring(xml).find(".//" + CUSTOM))
        self.space(10, 0)
        self.expect(204, "MOVE", "/src", Destination="/dst")
        self.space(6, 4)

    def test_competing_uploads_at_commit(self):
        # Complete another upload while the first request is still streaming.
        def chunks():
            yield b"abc"
            self.expect(201, "PUT", "/winner", b"12345")
            yield b"def"

        self.full("PUT", "/slow", chunks())
        self.expect(404, "GET", "/slow")
        self.space(5, 5)
        self.expect(201, "PUT", "/slow", b"abcde")
        h, _ = self.expect(200, "LOCK", "/winner", EXCLUSIVE)
        self.expect(423, "PUT", "/winner", b"locked")
        self.expect(204, "UNLOCK", "/winner", **{"Lock-Token": h["Lock-Token"]})
        self.space(10, 0)


class Memory(Contract, Server):
    arguments = ["--memory", "--quota", "10"]


class Disk(Contract, Server):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.arguments = [folder.name, "--quota", "10"]
        super().setUp()

    def tearDown(self):
        self.assertEqual(list((Path(self.arguments[0]) / ".blood-dav").glob("upload-*")), [])


class Restart(Checks, Server):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_restart_and_lower_limit(self):
        (self.root / "file").write_bytes(b"start")
        (self.root / "alias").symlink_to("file")
        with serve(self.root) as self.port:
            _, xml = self.expect(207, "PROPFIND", "/", QUERY, Depth="0")
            self.assertIn(b"404 Not Found", xml)
            self.expect(201, "PUT", "/typed", b"abc", **{"Content-Language": "fr"})
        with serve(self.root, "--quota", "4") as self.port:
            self.space(8, 0)
            self.expect(204, "PUT", "/file", b"less")
            self.full("PUT", "/another", b"!")
            self.space(7, 0)
            self.expect(204, "DELETE", "/file")
            self.expect(204, "PATCH", "/typed", b"d", **APPEND)
        with serve(self.root, "--quota", "4", "--read-only") as self.port:
            self.space(4, 0)
            self.expect(403, "PUT", "/typed", b"write")
            self.assertEqual(self.expect(200, "GET", "/typed")[1], b"abcd")


class Zero(Checks, Server):
    arguments = ["--memory", "--quota", "0"]

    def test_zero_byte_limit(self):
        self.expect(201, "MKCOL", "/folder")
        self.expect(201, "PUT", "/empty", b"")
        self.full("PUT", "/empty", b"x")
        self.space(0, 0)


class Dedicated(Checks, Accounts):
    arguments = ["--memory", "--quota", "3"]

    def test_independent_roots(self):
        self.sign_in()
        self.expect(201, "PUT", "/file", b"one", Authorization=self.first)
        self.full("PUT", "/extra", b"!", Authorization=self.first)
        self.space(0, 3, Authorization=self.second)
        self.expect(201, "PUT", "/file", b"b", Authorization=self.second)
        self.space(3, 0, Authorization=self.first)
        self.space(1, 2, Authorization=self.second)
        self.space(0, 3, Authorization=self.reader)
        self.expect(403, "PUT", "/file", b"x", Authorization=self.reader)


class DedicatedDisk(Dedicated):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("docs", "team-A", "team-B"):
            (Path(folder.name) / name).mkdir()
        self.arguments = [folder.name, "--quota", "3"]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
