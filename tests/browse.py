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
from locks import EXCLUSIVE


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

    def test_collection_properties_and_preconditions_use_the_rendered_page(self):
        self.expect(201, "MKCOL", "/d")
        h, body = self.expect(200, "GET", "/d/")
        tag = h["ETag"]
        expected = {"getetag": tag, "getcontenttype": h["Content-Type"], "getcontentlength": str(len(body))}
        selected = "<prop>" + "".join(f"<{name}/>" for name in expected) + "</prop>"
        for path, depth in (("/d/", "0"), ("/", "1")):
            for selection in (selected, "<allprop/>", "<propname/>"):
                query = f'<propfind xmlns="DAV:">{selection}</propfind>'
                _, xml = self.expect(207, "PROPFIND", path, query, Depth=depth)
                result = next(r for r in ET.fromstring(xml) if r.findtext("{DAV:}href") == "/d/")
                for name, value in expected.items():
                    actual = result.findtext("{DAV:}propstat/{DAV:}prop/{DAV:}" + name)
                    self.assertEqual(actual, "" if selection == "<propname/>" else value)
        for method, code in (("GET", 200), ("PROPFIND", 207), ("OPTIONS", 200)):
            self.expect(code, method, "/d/", If=f"([{tag}])")
        self.expect(207, "PROPFIND", "/d/", **{"If-Match": tag})
        self.expect(201, "PUT", "/d/a", b"data", If=f"</d/> ([{tag}])")
        self.expect(412, "GET", "/d/", If=f"([{tag}])")
        self.expect(412, "PROPFIND", "/d/", **{"If-Match": tag})
        self.expect(412, "PUT", "/d/b", b"data", If=f"</d/> ([{tag}])")
        self.expect(404, "GET", "/d/b")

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
        _, xml = self.expect(207, "PROPFIND", "/", Depth="0", Authorization=auth)
        self.assertEqual(ET.fromstring(xml).findtext(".//{DAV:}getcontentlength"), str(len(root)))
        for value in (b".blood-dav", b"internal-only", b"alias"):
            self.assertNotIn(value, root)
        self.expect(403, "PUT", "/document", b"change", Authorization=auth)
        self.assertEqual(self.expect(200, "GET", "/document", Authorization=auth)[1], b"initial")
        h, _ = self.expect(200, "OPTIONS", "/", Authorization=auth)
        self.assertNotIn("DAV", h)
        self.assertEqual(h["Allow"], "OPTIONS, GET, HEAD, PROPFIND, REPORT")


class Prefixed(Server):
    prefix = "/dav/team"
    arguments = ["--memory", "--prefix", prefix + "/", "--browse"]

    def test_collection_and_public_links(self):
        base = self.prefix
        path = base + "/a%20b"
        self.expect(200, "OPTIONS", "*")
        for outside in ("/", "/dav", "/dav/Team/", base + "2/"):
            self.expect(404, "PROPFIND", outside, Depth="0")
            self.expect(404, "PUT", outside + "file", b"wrong")
        self.expect(400, "PUT", base + "/%2Eblood-dav", b"wrong")
        self.expect(400, "PUT", base + "/%2e%2e/file", b"wrong")
        self.expect(201, "MKCOL", path)
        self.expect(201, "PUT", path + "/x", b"data")
        h, body = self.expect(200, "GET", base + "?ignored=1")
        self.assertEqual(h["Content-Location"], base + "/")
        self.assertEqual(Index(body).links, [path + "/"])
        self.assertEqual(Index(self.expect(200, "GET", path)[1]).links, [base + "/", path + "/x"])
        _, xml = self.expect(207, "PROPFIND", base + "/", Depth="infinity")
        self.assertEqual({e.text for e in ET.fromstring(xml).findall("{DAV:}response/{DAV:}href")},
                         {base + "/", path + "/", path + "/x"})
        patch = (b'<propertyupdate xmlns="DAV:" xmlns:n="urn:test"><set><prop>'
                 b'<n:note>/leave/unchanged</n:note></prop></set></propertyupdate>')
        _, xml = self.expect(207, "PROPPATCH", path, patch)
        self.assertEqual(ET.fromstring(xml).findtext("{DAV:}response/{DAV:}href"), path + "/")
        _, xml = self.expect(207, "PROPFIND", path, Depth="0")
        self.assertEqual(ET.fromstring(xml).findtext(".//{urn:test}note"), "/leave/unchanged")
        if self.arguments[0] != "--memory":
            root = Path(self.arguments[0])
            self.assertEqual((root / "a b" / "x").read_bytes(), b"data")
            self.assertFalse((root / "dav").exists())

    def test_destination_tagged_if_and_lock_urls(self):
        origin = f"http://127.0.0.1:{self.port}"
        path = self.prefix + "/two%20words"
        self.expect(201, "PUT", path, b"data")
        self.expect(403, "MOVE", path, Destination=origin + "/outside")
        self.expect(403, "COPY", path, Destination=self.prefix + "2/file")
        self.expect(502, "COPY", path, Destination="http://other.invalid" + path)
        h, _ = self.expect(201, "COPY", origin + path, Destination=origin + path + "2")
        self.assertEqual(h["Location"], path + "2")
        h, _ = self.expect(201, "MOVE", path + "2", Destination=path + "3")
        self.assertEqual(h["Location"], path + "3")
        self.assertEqual(self.expect(200, "GET", path + "3")[1], b"data")
        h, body = self.expect(200, "LOCK", path, EXCLUSIVE)
        token = h["Lock-Token"]
        tagged = f"<{origin}{path}> ({token})"
        for xml in (body, self.expect(200, "LOCK", path, If=tagged)[1],
                    self.expect(207, "PROPFIND", path, Depth="0")[1]):
            self.assertEqual(ET.fromstring(xml).findtext(".//{DAV:}lockroot/{DAV:}href"), path)
        _, error = self.expect(423, "PUT", path, b"blocked")
        self.assertEqual(ET.fromstring(error).findtext(".//{DAV:}href"), path)
        self.expect(412, "PUT", path, b"blocked", If=f"</two%20words> ({token})")
        self.expect(204, "PUT", path, b"changed", If=tagged)
        self.expect(204, "UNLOCK", path, **{"Lock-Token": token})


class PrefixedDisk(Prefixed):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arguments = [tmp.name, "--prefix", self.prefix, "--browse"]
        super().setUp()


class PrefixedAuth(Server):
    prefix = "/dav"
    arguments = ["--memory", "--prefix", prefix]
    environment = {"BLOOD_DAV_AUTH": "writer:temporary", "BLOOD_DAV_CORS_ORIGINS": "https://app.example"}

    def test_digest_and_preflight_use_public_target(self):
        fields = {"Origin": "https://app.example", "Access-Control-Request-Method": "PUT"}
        self.expect(204, "OPTIONS", "/dav/file", **fields)
        h, _ = self.expect(404, "OPTIONS", "/file", **fields)
        self.assertNotIn("Access-Control-Allow-Origin", h)
        h, _ = self.expect(401, "PUT", "/dav/file", b"blocked")
        auth = Digest(h["WWW-Authenticate"], self.environment["BLOOD_DAV_AUTH"])
        self.expect(201, "PUT", "/dav/file", b"data", Authorization=auth)
        self.expect(404, "GET", "/file", Authorization=auth)
        self.assertEqual(self.expect(200, "GET", "/dav/file", Authorization=auth)[1], b"data")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
