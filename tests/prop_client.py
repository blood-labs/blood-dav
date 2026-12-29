"""Check DAV property semantics over HTTP and across disk-server restarts."""
from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import re
import select
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


D = "{DAV:}"
CUSTOM = "{urn:example}title"
PATH = "/r%C3%A9sum%C3%A9%20%26%20notes"
QUERY = """<D:propfind xmlns:D="DAV:" xmlns:note="urn:example"><D:prop>
<note:title/><D:getetag/><D:resourcetype/><note:unavailable/>
</D:prop></D:propfind>"""
SET = """<propertyupdate xmlns="DAV:" xmlns:n="urn:example"><set><prop>
<n:title xml:lang="en">A &amp; B <n:em>Ω</n:em></n:title>
</prop></set></propertyupdate>"""
ROLLBACK = """<propertyupdate xmlns="DAV:" xmlns:n="urn:example"><set><prop>
<n:title>rejected</n:title><getetag>changed</getetag>
</prop></set></propertyupdate>"""


@contextmanager
def serve(root):
    binary = Path(sys.argv[1]).resolve()
    with subprocess.Popen([binary, root, "--port", "0"], stdout=subprocess.PIPE,
                          env={"PATH": "/usr/bin:/bin"}) as proc:
        try:
            if not select.select([proc.stdout], [], [], 5)[0]:
                raise RuntimeError("readiness timeout")
            match = re.fullmatch(rb"http://127\.0\.0\.1:(\d+)/", proc.stdout.readline(128).strip())
            if not match:
                raise RuntimeError("expected a loopback URL")
            yield int(match[1])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise


class Properties(unittest.TestCase):
    def request(self, port, method, expected, body="", path=PATH, **headers):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            if method in ("PROPFIND", "PROPPATCH"):
                headers["Content-Type"] = "application/xml; charset=utf-8"
            client.request(method, path, body.encode(), headers=headers)
            with client.getresponse() as reply:
                data = reply.read()
                self.assertEqual(reply.status, expected, (method, path, data))
                if expected == 207:
                    self.assertEqual(reply.headers.get_content_type(), "application/xml")
                    tree = ET.fromstring(data)
                    self.assertEqual(tree.tag, D + "multistatus")
                    return tree
                return data
        finally:
            client.close()

    def properties(self, tree, path=PATH):
        self.assertEqual(tree.findtext(D + "response/" + D + "href"), path)
        result = {}
        for group in tree.findall(D + "response/" + D + "propstat"):
            status = int(group.findtext(D + "status").split()[1])
            for prop in group.find(D + "prop"):
                result[prop.tag] = status, prop
        return result

    def verify(self, port, path=PATH):
        result = self.properties(self.request(port, "PROPFIND", 207, QUERY, path, Depth="0"), path)
        self.assertEqual(result[CUSTOM][0], 200)
        title = result[CUSTOM][1]
        self.assertEqual(title.text, "A & B ")
        self.assertEqual(title.findtext("{urn:example}em"), "Ω")
        self.assertEqual(title.get("{http://www.w3.org/XML/1998/namespace}lang"), "en")
        self.assertEqual(result["{urn:example}unavailable"][0], 404)
        self.assertEqual(result[D + "resourcetype"][0], 200)
        self.assertEqual(result[D + "getetag"][0], 200)
        return result[D + "getetag"][1].text

    def exercise(self, port):
        self.request(port, "PUT", 201, "contents")
        set_result = self.properties(self.request(port, "PROPPATCH", 207, SET))
        self.assertEqual(set_result[CUSTOM][0], 200)
        before = self.verify(port)
        result = self.properties(self.request(port, "PROPPATCH", 207, ROLLBACK))
        self.assertEqual(result[D + "getetag"][0], 403)
        self.assertEqual(result[CUSTOM][0], 424)
        self.assertEqual(self.verify(port), before)
        self.request(port, "PROPPATCH", 400, "<broken>")
        self.assertEqual(self.request(port, "GET", 200), b"contents")
        self.request(port, "COPY", 201, Destination="/copy")
        self.request(port, "MOVE", 201, path="/copy", Destination="/moved")
        self.verify(port, "/moved")
        self.request(port, "DELETE", 204, path="/moved")
        self.request(port, "PUT", 201, "different", path="/moved")
        current = self.properties(self.request(port, "PROPFIND", 207, QUERY, "/moved", Depth="0"), "/moved")
        self.assertEqual(current[CUSTOM][0], 404)

    def test_memory(self):
        with serve("--memory") as port:
            self.exercise(port)
        with serve("--memory") as port:
            self.request(port, "PROPFIND", 404, QUERY, Depth="0")

    def test_replacement_timestamps_follow_destination_urls(self):
        named = '<propfind xmlns="DAV:"><prop><getlastmodified/></prop></propfind>'
        earlier = "Sat, 01 Jan 2000 00:00:00 GMT"
        with tempfile.TemporaryDirectory() as root:
            for name, value, when in (("source", "incoming", 1), ("target", "old", 946684800),
                                      ("single", "old", 946684800), ("file", "incoming", 1),
                                      ("copy", "old", 946684800), ("unrelated", "epoch", 0)):
                directory = Path(root, name)
                directory.mkdir()
                file = directory / "file"
                file.write_text(value)
                os.utime(file, (when, when))
            with serve(root) as port:
                self.request(port, "COPY", 204, path="/source/file", Destination="/copy/file")
                self.request(port, "GET", 304, path="/source/file", **{"If-Modified-Since": earlier})
                self.request(port, "MOVE", 204, path="/source", Destination="/target")
                self.request(port, "PUT", 201, "another", path="/unrelated/sibling")
                self.request(port, "MOVE", 204, path="/file/file", Destination="/single/file")
                self.request(port, "MOVE", 201, path="/unrelated/sibling", Destination="/unrelated/new")
            with serve(root) as port:
                for path in ("/target/file", "/single/file", "/copy/file"):
                    data = self.request(port, "GET", 200, path=path, **{"If-Modified-Since": earlier})
                    self.assertEqual(data, b"incoming")
                    tree = self.request(port, "PROPFIND", 207, named, path, Depth="0")
                    code, value = self.properties(tree, path)[D + "getlastmodified"]
                    self.assertEqual(code, 200)
                    self.assertEqual(self.request(port, "GET", 304, path=path,
                                                  **{"If-Modified-Since": value.text}), b"")
                self.assertEqual(Path(root, "unrelated", "file").stat().st_mtime, 0)

    def test_hard_links_keep_their_other_names_unchanged(self):
        with tempfile.TemporaryDirectory() as root:
            original = Path(root, "original")
            original.write_text("shared")
            os.utime(original, (1, 1))
            os.link(original, Path(root, "link"))
            with serve(root) as port:
                self.request(port, "MOVE", 403, path="/link", Destination="/other")
                self.request(port, "COPY", 201, path="/link", Destination="/other")
                for path in ("/link", "/original", "/other"):
                    self.assertEqual(self.request(port, "GET", 200, path=path), b"shared")
                self.assertEqual(original.stat().st_mtime, 1)

    def test_disk_publication_failure_blocks_until_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            metadata = Path(root) / ".blood-dav"
            current = metadata / "properties.v1"
            prior = metadata / "test-snapshot"
            with serve(root) as port:
                self.request(port, "PUT", 201, "original")
                self.request(port, "PROPPATCH", 207, SET)
                # This test owns the entire temporary root. A directory in
                # place of the sidecar forces the final rename to fail.
                current.rename(prior)
                current.mkdir()
                self.request(port, "DELETE", 507)
                self.assertTrue((metadata / "properties.committed").is_file())
                self.request(port, "PUT", 503, "too early")
            current.rmdir()
            prior.rename(current)
            with serve(root) as port:
                self.request(port, "PUT", 201, "replacement")
                props = self.properties(self.request(port, "PROPFIND", 207, QUERY, Depth="0"))
                self.assertEqual(props[CUSTOM][0], 404)
                self.assertFalse((metadata / "properties.committed").exists())

    def test_epoch_timestamp_matches_get(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "epoch"
            file.write_bytes(b"file")
            os.utime(file, (0, 0))
            with serve(root) as port:
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", "/epoch")
                    with conn.getresponse() as reply:
                        self.assertEqual(reply.status, 200)
                        modified = reply.headers["Last-Modified"]
                        self.assertEqual(modified, "Thu, 01 Jan 1970 00:00:00 GMT")
                finally:
                    conn.close()
                named = '<propfind xmlns="DAV:"><prop><getlastmodified/></prop></propfind>'
                for body in ("", named):
                    tree = self.request(port, "PROPFIND", 207, body, "/epoch", Depth="0")
                    code, value = self.properties(tree, "/epoch")[D + "getlastmodified"]
                    self.assertEqual((code, value.text), (200, modified))

    def test_rejected_tree_operations_preserve_data_and_properties(self):
        with tempfile.TemporaryDirectory() as root:
            blocked = Path(root, "blocked")
            blocked.mkdir()
            (blocked / "snow & 雪").symlink_to("child")
            member = "/blocked/snow%20%26%20%E9%9B%AA"
            snapshot = Path(root, ".blood-dav", "properties.v1")
            with serve(root) as port:
                self.request(port, "MKCOL", 201, path="/other")
                self.request(port, "PUT", 201, "one", "/blocked/child")
                self.request(port, "PUT", 201, "two", "/other/file")
                for path in ("/blocked/child", "/other/file"):
                    self.request(port, "PROPPATCH", 207, SET, path)
                before = snapshot.read_bytes()
                for method, src, target in (("COPY", "/blocked", "/other"),
                                            ("MOVE", "/blocked", "/other"),
                                            ("COPY", "/other", "/blocked"),
                                            ("MOVE", "/other", "/blocked"),
                                            ("DELETE", "/blocked", None)):
                    with self.subTest(method=method, src=src):
                        headers = {"Destination": target} if target else {}
                        tree = self.request(port, method, 207, path=src, **headers)
                        responses = tree.findall(D + "response")
                        self.assertEqual(len(responses), 1)
                        self.assertEqual(responses[0].findtext(D + "href"), member)
                        self.assertEqual(responses[0].findtext(D + "status"), "HTTP/1.1 403 Forbidden")
                        self.assertEqual(snapshot.read_bytes(), before)
                        self.assertFalse(snapshot.with_name("properties.pending").exists())
                        self.assertFalse(any(snapshot.parent.glob("tree-*")))
                        self.verify(port, "/blocked/child")
                        self.verify(port, "/other/file")
                        self.assertEqual(self.request(port, "GET", 200, path="/blocked/child"), b"one")
                        self.assertEqual(self.request(port, "GET", 200, path="/other/file"), b"two")
            with serve(root) as port:
                self.verify(port, "/blocked/child")
                self.verify(port, "/other/file")

    def test_disk_restart(self):
        with tempfile.TemporaryDirectory() as root:
            with serve(root) as port:
                self.exercise(port)
            with serve(root) as port:
                self.verify(port)
                listing = self.request(port, "PROPFIND", 207, QUERY, "/", Depth="1")
                paths = [node.text for node in listing.findall(D + "response/" + D + "href")]
                self.assertCountEqual(paths, ["/", PATH, "/moved"])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
