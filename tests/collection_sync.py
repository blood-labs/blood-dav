"""Initial and incremental RFC 6578 reports against disposable loopback roots."""
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from cors import CORS, LOCAL, preflight
from files import Server
from locks import EXCLUSIVE
from loopback import DAV
from partial_uploads import APPEND
from prop_client import CUSTOM, ROLLBACK, SET, serve
from user_roots import Accounts


def report(token="", level="1", limit=None, prop="<getetag/>"):
    count = "" if limit is None else f"<limit><nresults>{limit}</nresults></limit>"
    return (f'<sync-collection xmlns="DAV:"><sync-token>{token}</sync-token>'
            f'<sync-level>{level}</sync-level>{count}<prop>{prop}</prop></sync-collection>')


class Client:
    call, expect = Server.call, Server.expect

    def sync(self, path="/", token="", level="1", limit=None, prop="<getetag/>", **headers):
        h, body = self.expect(207, "REPORT", path, report(token, level, limit, prop), **headers)
        self.assertEqual(h.get_content_type(), "application/xml")
        root = ET.fromstring(body)
        self.assertEqual(root.tag, DAV + "multistatus")
        tokens = root.findall(DAV + "sync-token")
        self.assertEqual(len(tokens), 1)
        self.assertTrue(tokens[0].text.startswith("urn:"))
        responses = {}
        for row in root.findall(DAV + "response"):
            href = row.findtext(DAV + "href")
            self.assertNotIn(href, responses)
            self.assertNotEqual(path, href)
            status = row.findtext(DAV + "status")
            if status is not None:
                self.assertEqual(status, "HTTP/1.1 404 Not Found")
                self.assertIsNone(row.find(DAV + "propstat"))
                responses[href] = None
            else:
                self.assertIsNotNone(row.find(DAV + "propstat"))
                responses[href] = row
        return tokens[0].text, responses

    def invalid(self, path, token, **headers):
        _, body = self.expect(403, "REPORT", path, report(token), **headers)
        self.assertIsNotNone(ET.fromstring(body).find(DAV + "valid-sync-token"))


class Contract(Client):
    environment = CORS

    def test_discovery_and_conditions(self):
        for path in ("/", "*"):
            self.assertIn("REPORT", self.expect(200, "OPTIONS", path)[0]["Allow"])
        names = "<prop><sync-token/><supported-report-set/></prop>"
        for query in (names, "<propname/>", "<allprop/>", "<allprop/><include><sync-token/><supported-report-set/></include>"):
            body = f'<propfind xmlns="DAV:">{query}</propfind>'
            _, xml = self.expect(207, "PROPFIND", "/", body, Depth="0")
            root = ET.fromstring(xml)
            value = root.findtext(".//" + DAV + "sync-token")
            if query == "<allprop/>":
                self.assertIsNone(value)
                self.assertIsNone(root.find(".//" + DAV + "supported-report-set"))
            elif query == "<propname/>":
                self.assertEqual(value, "")
                self.assertIsNotNone(root.find(".//" + DAV + "supported-report-set"))
            else:
                self.assertIsNotNone(root.find(f".//{DAV}report/{DAV}sync-collection"))
                self.assertEqual(self.sync(), (value, {}))
                token = value
        tag = f"</> (<{token}>)"
        self.expect(201, "PUT", "/x", b"x", If=tag)
        self.expect(412, "PUT", "/y", b"y", If=tag)
        self.expect(412, "OPTIONS", "/", If=f"(<{token}>)")
        self.assertNotIn("REPORT", self.expect(200, "OPTIONS", "/x")[0]["Allow"])
        self.expect(403, "REPORT", "/x", report())
        self.expect(404, "REPORT", "/y", report())
        patch = '<propertyupdate xmlns="DAV:"><remove><prop><sync-token/></prop></remove></propertyupdate>'
        self.assertIn(b"403 Forbidden", self.expect(207, "PROPPATCH", "/", patch)[1])

    def test_edits_transient_deletion_and_remap(self):
        self.expect(201, "PUT", "/x", b"one")
        token, rows = self.sync()
        self.assertEqual(set(rows), {"/x"})
        original = rows["/x"].findtext(".//" + DAV + "getetag")
        self.assertTrue(original)
        self.expect(412, "PUT", "/x", b"fail", **{"If-Match": '"bad"'})
        self.expect(207, "PROPPATCH", "/x", ROLLBACK)
        self.assertEqual(self.sync(token=token), (token, {}))
        self.expect(204, "PUT", "/x", b"two")
        self.expect(204, "PATCH", "/x", b"!", **APPEND)
        self.expect(201, "PUT", "/temporary", b"a")
        self.expect(204, "DELETE", "/temporary")
        current, rows = self.sync(token=token)
        self.assertNotEqual(token, current)
        self.assertEqual(set(rows), {"/x", "/temporary"})
        self.assertIsNone(rows["/temporary"])
        self.assertNotEqual(rows["/x"].findtext(".//" + DAV + "getetag"), original)
        self.expect(204, "PROPPATCH", "/x", SET.encode(), Prefer="return=minimal")
        patched, rows = self.sync(token=current, prop='<title xmlns="urn:example"/>')
        self.assertIsNotNone(rows["/x"].find(".//" + CUSTOM))
        self.expect(204, "DELETE", "/x")
        self.expect(201, "PUT", "/x", b"new")
        self.assertIsNotNone(self.sync(token=patched)[1]["/x"])
        h, _ = self.expect(201, "LOCK", "/created", EXCLUSIVE)
        self.expect(204, "UNLOCK", "/created", **{"Lock-Token": h["Lock-Token"]})
        self.assertIn("/created", self.sync(token=patched)[1])

    def test_tree_copy_move_delete_and_levels(self):
        self.expect(201, "MKCOL", "/one")
        self.expect(201, "PUT", "/one/a", b"a")
        self.expect(201, "MKCOL", "/two")
        self.expect(201, "PUT", "/two/b", b"b")
        before, rows = self.sync(level="infinite", prop="<sync-token/>")
        self.assertEqual(set(rows), {"/one/", "/one/a", "/two/", "/two/b"})
        old_two = rows["/two/"].findtext(".//" + DAV + "sync-token")
        one, _ = self.sync("/one/")
        self.invalid("/two/", one)
        self.expect(204, "COPY", "/one", Destination="/two")
        self.invalid("/two/", old_two)
        self.assertEqual(self.sync("/one/", one), (one, {}))
        self.assertEqual(set(self.sync(token=before)[1]), {"/two/"})
        copied, changes = self.sync(token=before, level="infinite")
        self.assertEqual(set(changes), {"/two/", "/two/a", "/two/b"})
        self.assertIsNone(changes["/two/b"])
        self.expect(201, "MOVE", "/two", Destination="/three")
        moved, rows = self.sync(token=copied, level="infinite")
        self.assertEqual(set(rows), {"/two/", "/three/", "/three/a"})
        self.assertIsNone(rows["/two/"])
        self.expect(204, "DELETE", "/three")
        self.assertEqual(self.sync(token=moved, level="infinite")[1], {"/three/": None})
        self.expect(204, "DELETE", "/one")
        self.expect(201, "MKCOL", "/one")
        self.invalid("/one/", one)

    def test_limits_validation_and_preferences(self):
        token, _ = self.sync()
        for p in ("/a", "/b"):
            self.expect(201, "PUT", p, b"data")
        for prior in ("", token):
            _, body = self.expect(507, "REPORT", "/", report(prior, limit=1))
            self.assertIsNotNone(ET.fromstring(body).find(DAV + "number-of-matches-within-limits"))
            self.assertEqual(len(self.sync(token=prior, limit=2)[1]), 2)
        for body in ("", "<bad", report(level="infinity"), report(limit="0"), report(limit="-1"),
                     report().replace("<sync-token></sync-token>", ""),
                     report().replace("<prop>", "<prop/><prop>"), report().replace("<prop><getetag/></prop>", "")):
            self.expect(400, "REPORT", "/", body)
        self.expect(403, "REPORT", "/", '<other xmlns="DAV:"/>')
        self.expect(400, "REPORT", "/", report(), Depth="1")
        self.expect(415, "REPORT", "/", report(), **{"Content-Type": "text/plain"})
        self.invalid("/", "urn:example:unknown")
        self.expect(204, "OPTIONS", "/", **preflight("REPORT", "Content-Type, Depth, Prefer"))
        h, body = self.expect(207, "REPORT", "/", report(prop="<missing/>"), Depth="0",
                              Prefer="return=minimal", Origin=LOCAL, **{"Content-Type": "application/xml"})
        self.assertEqual(h["Preference-Applied"], "return=minimal")
        self.assertEqual(h["Access-Control-Allow-Origin"], LOCAL)
        self.assertNotIn(b"404", body)
        self.assertEqual(body.count(b"200 OK"), 2)


class Memory(Contract, Server):
    pass


class Disk(Contract, Server):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.arguments = [folder.name]
        super().setUp()


class Restart(Client, unittest.TestCase):
    def test_read_only_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "saved").write_bytes(b"disk")
            with serve(folder) as self.port:
                token, _ = self.sync()
            with serve(folder, "--read-only", environment=CORS) as self.port:
                self.invalid("/", token)
                self.assertEqual(set(self.sync()[1]), {"/saved"})
                self.expect(204, "OPTIONS", "/", **preflight("REPORT", "Depth"))
                self.expect(403, "DELETE", "/saved")
        with serve("--memory", "--read-only") as self.port:
            self.assertEqual(self.sync()[1], {})


class Prefix(Client, Server):
    prefix = "/team"
    arguments = ["--memory", "--prefix", prefix, "--browse", "--omit-etags"]

    def test_encoded_hrefs_parent_listing_and_omission(self):
        self.expect(201, "MKCOL", "/team/a")
        token, _ = self.sync("/team/")
        self.expect(201, "PUT", "/team/a/%26%20x", b"contents")
        _, rows = self.sync("/team/", token, "infinite", prop="<getetag/><getcontentlength/>")
        self.assertEqual(set(rows), {"/team/a/", "/team/a/%26%20x"})
        for row in rows.values():
            self.assertEqual(row.findtext(".//" + DAV + "getetag"), "")
            self.assertTrue(row.findtext(".//" + DAV + "getcontentlength"))


class Owners(Client, Accounts):
    def test_dedicated_roots(self):
        self.sign_in()
        self.expect(401, "REPORT", "/", report())
        first, _ = self.sync(Authorization=self.first)
        self.invalid("/", first, Authorization=self.second)
        self.expect(201, "PUT", "/x", b"x", Authorization=self.second)
        self.assertEqual(self.sync(token=first, Authorization=self.first), (first, {}))
        self.assertEqual(self.sync(Authorization=self.reader)[1], {})


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
