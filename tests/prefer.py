"""RFC 8144 discovery and property update preferences."""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from cors import CORS, LOCAL, fields, preflight
from files import Server
from loopback import DAV
from prop_client import QUERY, ROLLBACK, SET


MISSING = '<propfind xmlns="DAV:"><prop><missing/></prop></propfind>'
MINIMAL = "return=minimal"
NO_ROOT = "depth-noroot"


class Find:
    environment = CORS

    def test_default_and_minimal_missing(self):
        for query in (MISSING, MISSING.replace("<missing/>", "<resourcetype/><missing/>")):
            h, xml = self.expect(207, "PROPFIND", "/", query, Depth="0")
            self.assertIn(b"404 Not Found", xml)
            self.assertNotIn("Preference-Applied", h)
            h, xml = self.expect(207, "PROPFIND", "/", query, Depth="0", Prefer=NO_ROOT,
                                 prefer=MINIMAL, Origin=LOCAL)
            self.assertEqual(h["Preference-Applied"], MINIMAL)
            self.assertIn("preference-applied", fields(h, "Access-Control-Expose-Headers"))
            self.assertNotIn(b"404", xml)
            root = ET.fromstring(xml)
            self.assertEqual(root.findtext(f"{DAV}response/{DAV}href"), "/")
            self.assertEqual(root.findtext(f".//{DAV}status"), "HTTP/1.1 200 OK")
            self.assertEqual(len(root.find(f".//{DAV}prop")), int(query != MISSING))
        h, xml = self.expect(207, "PROPFIND", "/", MISSING, Prefer='opt="a,return=minimal"')
        self.assertNotIn("Preference-Applied", h)
        self.assertIn(b"404 Not Found", xml)
        h, _ = self.expect(204, "OPTIONS", "/", **preflight("PROPFIND", "Prefer, Depth"))
        self.assertIn("prefer", fields(h, "Access-Control-Allow-Headers"))

    def test_empty_result(self):
        h, xml = self.expect(207, "PROPFIND", "/", Prefer=NO_ROOT)
        self.assertEqual(h["Preference-Applied"], NO_ROOT)
        self.assertEqual(len(ET.fromstring(xml)), 0)


class Updates(Find):
    def test_combined_prefs_and_all_depths(self):
        self.expect(201, "MKCOL", "/dir")
        self.expect(201, "PUT", "/dir/file", b"abc")
        for headers, expected in (({"Depth": "1"}, {"/dir/"}), ({}, {"/dir/", "/dir/file"}),
                                  ({"Depth": "Infinity"}, {"/dir/", "/dir/file"})):
            h, xml = self.expect(207, "PROPFIND", "/", QUERY, Prefer='DePtH-nOrOoT, return="minimal"', **headers)
            self.assertEqual(fields(h, "Preference-Applied"), {MINIMAL, NO_ROOT})
            root = ET.fromstring(xml)
            self.assertEqual({e.text for e in root.iter(DAV + "href")}, expected)
            self.assertNotIn(b"404", xml)
            self.assertEqual(len(list(root.iter(DAV + "getetag"))), int("/dir/file" in expected))
        h, xml = self.expect(207, "PROPFIND", "/dir/file", QUERY, Prefer="return=representation", prefer=MINIMAL)
        self.assertNotIn("Preference-Applied", h)
        self.assertIn(b"404", xml)

    def test_compact_success_and_verbose_rollback(self):
        h, body = self.expect(204, "PROPPATCH", "/", SET.encode(), Prefer=MINIMAL)
        self.assertEqual(body, b"")
        self.assertEqual(h["Preference-Applied"], MINIMAL)
        h, body = self.expect(207, "PROPPATCH", "/", ROLLBACK, Prefer=MINIMAL)
        self.assertNotIn("Preference-Applied", h)
        self.assertIn(b"403 Forbidden", body)
        self.assertIn(b"424 Failed Dependency", body)
        _, xml = self.expect(207, "PROPFIND", "/", QUERY, Prefer=MINIMAL)
        self.assertIn(b"A &amp; B", xml)
        self.assertNotIn(b"rejected", xml)
        self.expect(207, "PROPPATCH", "/", SET.encode(), Prefer=NO_ROOT)


class DiskServer(Server):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.arguments = [folder.name, *getattr(self, "options", [])]
        super().setUp()


class Disk(Updates, DiskServer):
    pass


class Memory(Updates, Server):
    pass


class ReadOnly(Find):
    def test_no_permission_change(self):
        self.expect(403, "PROPPATCH", "/", SET.encode(), Prefer=MINIMAL)


class ReadOnlyDisk(ReadOnly, DiskServer):
    options = ["--read-only"]


class ReadOnlyMemory(ReadOnly, Server):
    arguments = ["--memory", "--read-only"]


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
