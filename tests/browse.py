"""Opt-in folder listings on disposable loopback collections."""
import base64
import hashlib
from html.parser import HTMLParser
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import quote
import xml.etree.ElementTree as ET

from digest_client import Digest
from files import Server


class Index(HTMLParser):
    def __init__(self, payload):
        super().__init__()
        self.links = []
        self.tags = []
        self.feed(payload.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "a":
            self.links.append(dict(attrs)["href"])


class Default(Server):
    def test_html_accept_does_not_enable_browse(self):
        for verb in ("GET", "HEAD"):
            h, body = self.expect(405, verb, "/", Accept="text/html")
            self.assertNotIn(verb, h["Allow"])
            self.assertEqual(body, b"")
        h, _ = self.expect(200, "OPTIONS", "/")
        self.assertNotIn("GET", h["Allow"])
        self.assertEqual(h["DAV"], "1, 2, 3")


class Listing:
    def test_folder_names_links_and_html(self):
        name = 'Z <draft> & "quotes" \' #?%+ 雪'
        path = "/" + quote(name, safe="")
        self.expect(201, "MKCOL", path)
        self.expect(201, "PUT", path + path, b"nested")
        self.expect(201, "PUT", "/beta", b"123")
        self.expect(201, "PUT", "/alpha", b"x")
        h, body = self.expect(200, "GET", "/")
        self.assertEqual(h["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(h["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", h["Cache-Control"])
        style = body.split(b"<style>")[1].split(b"</style>")[0]
        digest = base64.b64encode(hashlib.sha256(style).digest()).decode()
        self.assertIn(f"style-src 'sha256-{digest}'", h["Content-Security-Policy"])
        index = Index(body)
        self.assertEqual(index.links, [path + "/", "/alpha", "/beta"])
        self.assertTrue({"draft", "script", "form", "input", "link"}.isdisjoint(index.tags))
        self.assertIn(b"&lt;draft&gt; &amp; &quot;quotes&quot; &#39;", body)
        self.assertIn(b"1 byte", body)
        self.assertIn(b"3 bytes", body)
        h, nested = self.expect(200, "GET", path + "?ignored=yes")
        self.assertEqual(h["Content-Location"], path + "/")
        self.assertEqual(self.expect(200, "GET", index.links[0])[1], nested)
        child = Index(nested)
        self.assertNotIn("draft", child.tags)
        self.assertEqual(child.links, ["/", path + path])
        self.assertEqual(self.expect(200, "GET", child.links[1])[1], b"nested")

    def test_head_validators_and_dav(self):
        h, empty = self.expect(200, "GET", "/")
        self.assertEqual(Index(empty).links, [])
        self.assertNotIn("Last-Modified", h)
        tag = h["ETag"]
        head, body = self.expect(200, "HEAD", "/")
        self.assertEqual(body, b"")
        self.assertEqual(int(head["Content-Length"]), len(empty))
        self.assertEqual(head["ETag"], tag)
        self.assertEqual(head["Content-Type"], h["Content-Type"])
        self.expect(304, "GET", "/", **{"If-None-Match": tag})
        self.expect(412, "HEAD", "/", **{"If-Match": '"stale"'})
        self.expect(412, "GET", "/", If="(<DAV:no-lock>)")
        self.expect(201, "PUT", "/item", b"file")
        updated, body = self.expect(200, "GET", "/", **{"If-None-Match": tag})
        self.assertNotEqual(updated["ETag"], tag)
        self.assertEqual(Index(body).links, ["/item"])
        self.expect(200, "GET", "/", **{"If-Modified-Since": "Fri, 01 Jan 2100 00:00:00 GMT"})
        self.assertEqual(self.expect(206, "GET", "/item", Range="bytes=1-2")[1], b"il")
        h, _ = self.expect(200, "OPTIONS", "/")
        self.assertEqual(h["DAV"], "1, 2, 3")
        self.assertTrue({"GET", "HEAD", "PROPFIND"} <= set(h["Allow"].split(", ")))
        h, xml = self.expect(207, "PROPFIND", "/", Depth="1")
        self.assertEqual(h.get_content_type(), "application/xml")
        self.assertEqual({el.text for el in ET.fromstring(xml).findall("{DAV:}response/{DAV:}href")},
                         {"/", "/item"})


class Memory(Listing, Server):
    arguments = ["--memory", "--browse"]


class Disk(Listing, Server):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arguments = ["--browse", tmp.name]
        super().setUp()


class Protected(Server):
    environment = {"BLOOD_DAV_AUTH": "reader:temporary"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        internal = folder / ".blood-dav"
        internal.mkdir(mode=0o700)
        (internal / "internal-only").write_bytes(b"temporary")
        (folder / "document").write_bytes(b"initial")
        (folder / "alias").symlink_to("document")
        self.arguments = [tmp.name, "--read-only", "--browse"]
        super().setUp()

    def test_read_only_and_internal_entries(self):
        h, denied = self.expect(401, "GET", "/")
        self.assertNotIn(b"document", denied)
        self.expect(401, "HEAD", "/")
        auth = Digest(h["WWW-Authenticate"], self.environment["BLOOD_DAV_AUTH"])
        _, root = self.expect(200, "GET", "/", Authorization=auth)
        self.assertEqual(Index(root).links, ["/document"])
        for value in (b".blood-dav", b"internal-only", b"alias"):
            self.assertNotIn(value, root)
        self.expect(403, "PUT", "/document", b"change", Authorization=auth)
        self.assertEqual(self.expect(200, "GET", "/document", Authorization=auth)[1], b"initial")
        h, _ = self.expect(200, "OPTIONS", "/", Authorization=auth)
        self.assertNotIn("DAV", h)
        self.assertEqual(h["Allow"], "OPTIONS, GET, HEAD, PROPFIND")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
