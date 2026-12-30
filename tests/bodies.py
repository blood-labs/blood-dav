"""Request-body semantics for RFC 4918 sections 8.2, 8.4 and 19."""
import codecs
import http.client
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from files import Server
from loopback import DAV, TIMEOUT


FIND = '<propfind xmlns="DAV:" xmlns:p="urn:example"><prop><p:note/></prop></propfind>'
PATCH = ('<propertyupdate xmlns="DAV:" xmlns:p="urn:example"><set><prop>'
         '<p:note>Ω &amp; 🖋<p:em>例</p:em></p:note></prop></set></propertyupdate>')
LOCK = ('<lockinfo xmlns="DAV:"><lockscope><exclusive/></lockscope>'
        '<locktype><write/></locktype><owner>Ω 🖋</owner></lockinfo>')


class BodyContract:
    def test_empty_chunked_file_and_replacement(self):
        # A zero-byte chunked PUT still stages a real file on disk.
        created, _ = self.expect(201, "PUT", "/file", iter(()))
        for method in ("HEAD", "GET"):
            headers, data = self.expect(200, method, "/file")
            self.assertEqual((headers["Content-Length"], headers["ETag"], data),
                             ("0", created["ETag"], b""))
        self.expect(416, "GET", "/file", Range="bytes=0-")
        self.expect(204, "PUT", "/file", iter([b"ab", b"cd"]), **{"If-Match": created["ETag"]})
        self.expect(412, "PUT", "/file", iter(()), **{"If-Match": created["ETag"]})
        self.assertEqual(self.expect(206, "GET", "/file", Range="bytes=1-2")[1], b"bc")
        headers, data = self.expect(200, "HEAD", "/file")
        self.assertEqual((headers["Content-Length"], data), ("4", b""))

    def test_xml_declaration_and_processing_instructions(self):
        declaration = """<?xml\tversion = '1.0'\n encoding="UTF-8" standalone='yes' ?>"""
        style = '<?xml-stylesheet type="text/css" href="local.css"?>'
        for prefix in ("", declaration, "<?xml version='1.0' standalone='no'?>"):
            with self.subTest(prefix=prefix):
                document = prefix + style + FIND.replace("<prop>", "<?client?><prop>") + "<?done ok?>"
                self.expect(207, "PROPFIND", "/", document.encode(), Depth="0")
        # The declaration grammar still applies when HTTP or a BOM provides the encoding.
        good = "<?xml version='1.0'?>"
        for prefix in ("<?xml?>", "<?XML?>", "<?xMl version='1.0'?>", "<?a:target?>", " " + good, good * 2,
                       "<?client?>" + good, "<!--before-->" + good, "<?xml encoding='UTF-8'?>",
                       "<?xml version='1.'?>", "<?xml version='1.x'?>", "<?xml version=1.0?>",
                       "<?xml version='1.0' version='1.0'?>", "<?xml version='1.0'encoding='UTF-8'?>",
                       "<?xml version='1.0' encoding='1utf'?>", "<?xml version='1.0' encoding='utf 8'?>",
                       "<?xml version='1.0' standalone='true'?>", "<?xml version='1.0' extra='x'?>",
                       "<?xml version='1.0' standalone='no' encoding='UTF-8'?>"):
            with self.subTest(prefix=prefix):
                raw = (prefix + FIND).encode()
                self.expect(400, "PROPFIND", "/", raw)
                self.expect(400, "PROPFIND", "/", raw, **{"Content-Type": "application/xml; charset=utf-8"})
                self.expect(400, "PROPFIND", "/", codecs.BOM_UTF16_BE + (prefix + FIND).encode("utf-16be"))

    def test_misplaced_declaration_has_no_side_effects(self):
        decl = "<?xml version='1.0'?>"
        self.expect(400, "PROPFIND", "/", (FIND + decl).encode())
        self.expect(400, "PROPPATCH", "/", PATCH.replace("Ω", decl).encode())
        _, result = self.expect(207, "PROPFIND", "/", FIND.encode(), Depth="0")
        self.assertIn("404", ET.fromstring(result).findtext(f".//{DAV}status"))
        self.expect(400, "LOCK", "/missing", LOCK.replace("Ω", decl).encode())
        self.expect(404, "GET", "/missing")
        self.expect(207, "PROPPATCH", "/", PATCH.replace("Ω", "<?client keep?>").encode())
        _, result = self.expect(207, "PROPFIND", "/", FIND.encode(), Depth="0")
        self.assertIn(b"<?client keep?>", result)

    def test_xml_local_names_are_checked_before_any_change(self):
        # Each of these characters may continue an XML name but cannot
        # start the local part of a QName (Namespaces in XML §4).
        for first in ("1", ".", "-", "\u00b7", "\u0301", "\u203f", "\u2040"):
            with self.subTest(first=first):
                invalid = f"<p:{first}bad/>"
                self.expect(400, "PROPFIND", "/", FIND.replace("<p:note/>", invalid).encode())
                for child in (invalid, f'<p:v p:{first}bad="1"/>', f'<p:v xmlns:{first}bad="urn:x"/>'):
                    patch = PATCH.replace("</prop>", child + "</prop>")
                    self.expect(400, "PROPPATCH", "/", patch.encode())
                owner = LOCK.replace("Ω", f'<v:{first}bad xmlns:v="urn:x"/>')
                self.expect(400, "LOCK", "/missing", owner.encode())
        self.expect(404, "GET", "/missing")
        _, response = self.expect(207, "PROPFIND", "/", FIND.encode(), Depth="0")
        self.assertIn("404", ET.fromstring(response).findtext(f".//{DAV}status"))
        name = "É1.-\u00b7\u0301雪"
        for verb, xml in (("PROPPATCH", PATCH), ("PROPFIND", FIND)):
            _, data = self.expect(207, verb, "/", xml.replace("p:note", f"p:{name}").encode())
            self.assertIsNotNone(ET.fromstring(data).find(f".//{{urn:example}}{name}"))

    def test_xml_encodings(self):
        variants = (
            ("utf-8", b"", "text/xml; charset=utf-8"),
            ("utf-8", b"", r'text/xml; charset="UTF\-8"'),
            ("utf-8", b"", r'application/xml; profile="x\";charset=other"; charset=utf-8'),
            ("utf-8", b"", 'text/xml; profile="urn:t;charset=other"'),
            ("utf-8", codecs.BOM_UTF8, "application/xml"),
            ("utf-16le", codecs.BOM_UTF16_LE, 'text/xml; charset="UTF-16"'),
            ("utf-16be", codecs.BOM_UTF16_BE, "application/xml"),
            ("utf-16le", b"", "Application/XML; Charset=UTF-16LE"),
            ("utf-16le", b"", 'application/xml;\tprofile="a;b";; charset="UTF-16LE"'),
            ("utf-16be", b"", "text/xml; charset=utf-16be"),
        )
        for i, (codec, bom, media) in enumerate(variants):
            with self.subTest(codec=codec, bom=bom):
                path = f"/doc-{i}"
                label = "utf-16" if bom and codec.startswith("utf-16") else codec

                def encode(text):
                    return bom + (f'<?xml version="1.0" encoding="{label}"?>' + text).encode(codec)

                headers = {"Content-Type": media}
                self.expect(201, "PUT", path, b"file")
                self.expect(207, "PROPPATCH", path, encode(PATCH), **headers)
                reply, data = self.expect(207, "PROPFIND", path, encode(FIND), Depth="0", **headers)
                self.assertEqual(reply.get_content_charset(), "utf-8")
                note = ET.fromstring(data).find(".//{urn:example}note")
                self.assertEqual(note.text, "Ω & 🖋")
                self.assertEqual(note.findtext("{urn:example}em"), "例")
                lock, xml = self.expect(200, "LOCK", path, encode(LOCK), **headers)
                self.assertEqual(ET.fromstring(xml).findtext(f".//{DAV}owner"), "Ω 🖋")
                self.expect(204, "UNLOCK", path, **{"Lock-Token": lock["Lock-Token"]})

    def test_malformed_xml_on_early_method_errors(self):
        self.expect(201, "PUT", "/file", b"original")
        stale = {"If-Match": '"stale"'}
        for method, valid in (("PROPFIND", FIND), ("PROPPATCH", PATCH), ("LOCK", LOCK)):
            with self.subTest(method=method):
                self.expect(412, method, "/file", valid.encode(), **stale)
                self.expect(400, method, "/file", b"<broken>", **stale)
                if method != "LOCK":
                    self.expect(404, method, "/missing", valid.encode())
                    self.expect(400, method, "/missing", b"<unbound:tag/>")
        self.expect(404, "PROPFIND", "/missing")
        self.expect(412, "PUT", "/file", b"<broken>", **stale, **{"Content-Type": "text/xml"})
        headers, _ = self.expect(200, "LOCK", "/file", LOCK.encode())
        self.expect(423, "PROPPATCH", "/file", PATCH.encode())
        self.expect(400, "PROPPATCH", "/file", b"<broken>")
        self.expect(204, "UNLOCK", "/file", **{"Lock-Token": headers["Lock-Token"]})
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"original")
        _, reply = self.expect(207, "PROPFIND", "/file", FIND.encode(), Depth="0")
        self.assertIn("404", ET.fromstring(reply).findtext(f".//{DAV}status"))

    def test_lockinfo_allows_one_owner_and_ignores_extensions(self):
        for old, new in (("<owner>", "<owner/><owner>"), ("<owner>", "text<owner>"),
                         ("<lockscope>", "<lockscope>text"), ("<locktype>", "<locktype>text"),
                         ("<exclusive/>", "<exclusive>text</exclusive>"),
                         ("<write/>", "<write>text</write>")):
            with self.subTest(fragment=new):
                self.expect(400, "LOCK", "/new", LOCK.replace(old, new).encode())
                self.expect(404, "GET", "/new")
        extra = '<x:extra xmlns:x="urn:x">text<owner>ignored</owner></x:extra>'
        owner = '<owner xml:lang="" id="a\r\nb&#9;c">one<href>/contact</href>two</owner>'
        doc = LOCK.replace("<owner>Ω 🖋</owner>", extra + owner)
        headers, body = self.expect(201, "LOCK", "/new", doc.encode())
        item = ET.fromstring(body).find(f".//{DAV}owner")
        self.assertEqual(item.get("{http://www.w3.org/XML/1998/namespace}lang"), "")
        self.assertEqual(item.get("id"), "a b\tc")
        self.assertEqual("".join(item.itertext()), "one/contacttwo")
        self.expect(204, "UNLOCK", "/new", **{"Lock-Token": headers["Lock-Token"]})

    def test_invalid_xml_encoding(self):
        for data, media, code in (
            (FIND.encode("utf-16le"), "application/xml; charset=utf-16", 400),
            (codecs.BOM_UTF8, "text/xml", 400),
            (codecs.BOM_UTF16_LE, "text/xml", 400),
            (codecs.BOM_UTF16_BE + b"\x00", "text/xml", 400),
            (codecs.BOM_UTF16_LE + b"\x00\xd8", "application/xml", 400),
            (codecs.BOM_UTF16_BE + b"\xdc\x00", "application/xml", 400),
            (FIND.encode().replace(b"note", b"n\xff"), "text/xml", 400),
            (FIND.encode().replace(b"note", b"n\x00"), "text/xml", 400),
            (FIND.encode(), "text/plain", 415),
            (FIND.encode(), 'text/xml; charset="utf-8"; charset=UTF-8', 400),
            (FIND.encode(), 'application/xml; charset=""', 400),
            (FIND.encode(), 'application/xml; profile="unfinished', 400),
            (FIND.encode(), 'text/xml; charset="utf-8"suffix', 400),
            (FIND.encode(), "text/xml; charset=iso-8859-2", 415),
            (b'<?xml version="1.0" encoding="iso-8859-2"?>' + FIND.encode(), "application/xml", 415),
        ):
            with self.subTest(media=media, prefix=data[:12]):
                self.expect(code, "PROPFIND", "/", data, **{"Content-Type": media})
        self.expect(415, "PROPFIND", "/", FIND.encode(), **{"Content-Encoding": "gzip"})
        self.expect(400, "LOCK", "/missing", codecs.BOM_UTF16_LE + b"\x00\xd8")
        self.expect(404, "GET", "/missing")
        self.expect(400, "PROPPATCH", "/", PATCH.encode().replace("Ω".encode(), b"\xff"))
        _, data = self.expect(207, "PROPFIND", "/", FIND.encode(), Depth="0")
        self.assertIn("404", ET.fromstring(data).findtext(f".//{DAV}status"))

    def test_method_bodies(self):
        file = codecs.BOM_UTF16_LE + b"\x00\xd8"
        self.expect(201, "PUT", "/file", file, **{"Content-Type": "application/xml"})
        for method in ("OPTIONS", "GET", "HEAD", "MKCOL", "DELETE", "COPY", "MOVE"):
            with self.subTest(method=method):
                path = "/new" if method == "MKCOL" else "/file"
                headers = {"Destination": "/copy"} if method in ("COPY", "MOVE") else {}
                self.expect(415, method, path, b"unexpected", **headers)
        self.assertEqual(self.expect(200, "GET", "/file")[1], file)
        self.expect(404, "GET", "/copy")
        self.expect(404, "PROPFIND", "/new")
        lock, _ = self.expect(200, "LOCK", "/file", LOCK.encode())
        token = lock["Lock-Token"]
        self.expect(415, "UNLOCK", "/file", b"unexpected", **{"Lock-Token": token})
        self.expect(423, "PUT", "/file", b"blocked")
        self.expect(200, "LOCK", "/file", If=f"({token})")
        self.expect(204, "UNLOCK", "/file", **{"Lock-Token": token})
        self.expect(207, "PROPFIND", "/file")
        self.expect(400, "PROPPATCH", "/file")
        self.expect(501, "UNKNOWN", "/file", b"unknown")

    def test_content_coding_on_put(self):
        self.expect(201, "PUT", "/file", b"original", **{"Content-Encoding": "Identity"})
        for body in (b"", b"encoded", b"x" * (1048576 + 1)):
            with self.subTest(length=len(body)):
                headers, _ = self.expect(415, "PUT", "/file", body, **{"Content-Encoding": "gzip"})
                self.assertEqual(headers.get("Accept-Encoding"), "identity")
                self.assertEqual(self.expect(200, "GET", "/file")[1], b"original")
        # File PUT data stays opaque, including a document with a DTD.
        raw = b'<!DOCTYPE memo><memo>sample</memo>'
        self.expect(204, "PUT", "/file", raw, **{"Content-Type": "application/xml"})
        self.assertEqual(self.expect(200, "GET", "/file")[1], raw)

    def test_dav_body_media_and_dtd_policy(self):
        self.expect(201, "PUT", "/file", b"data")
        for method, doc, success in (("PROPFIND", FIND, 207), ("PROPPATCH", PATCH, 207), ("LOCK", LOCK, 200)):
            with self.subTest(method=method):
                for media in ("text/plain", "application/xml; charset=unknown"):
                    reply, _ = self.expect(415, method, "/file", doc.encode(), **{"Content-Type": media})
                    self.assertIsNone(reply.get("Accept-Encoding"))
                dtd = b'<!DOCTYPE ' + doc.split(' ', 1)[0][1:].encode() + b'>'
                self.expect(400, method, "/file", dtd + doc.encode(), **{"Content-Type": "text/xml"})
                reply, _ = self.expect(success, method, "/file", doc.encode())
                if method == "LOCK":
                    self.expect(204, "UNLOCK", "/file", **{"Lock-Token": reply["Lock-Token"]})
        self.expect(207, "PROPFIND", "/file", codecs.BOM_UTF8 + FIND.encode(),
                    **{"Content-Type": "application/xml; charset=unknown"})

    def test_chunked_body_keeps_next_exchange_aligned(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        try:
            conn.request("OPTIONS", "/", iter((b"one", b"two")), encode_chunked=True)
            with conn.getresponse() as reply:
                self.assertEqual(reply.status, 415)
                self.assertFalse(reply.will_close)
                reply.read()
            raw = codecs.BOM_UTF16_BE + FIND.encode("utf-16be")
            conn.request("PROPFIND", "/", iter((raw[:1], raw[1:])), encode_chunked=True)
            with conn.getresponse() as reply:
                self.assertEqual(reply.status, 207)
                self.assertEqual(ET.fromstring(reply.read()).tag, DAV + "multistatus")
        finally:
            conn.close()


class Memory(BodyContract, Server):
    pass


class Disk(BodyContract, Server):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


class ReadOnly(Server):
    arguments = ["--memory", "--read-only"]

    def test_access_denial_precedes_xml_errors(self):
        for method in ("PROPPATCH", "LOCK"):
            self.expect(403, method, "/", b"<broken>")


class Protected(Server):
    environment = {"BLOOD_DAV_AUTH": "test:local"}

    def test_challenge_precedes_xml_errors(self):
        for method in ("PROPFIND", "PROPPATCH", "LOCK"):
            self.expect(401, method, "/", b"<broken>")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
