"""Real HTTP contract tests, shared by memory and temporary disk collections."""
from digest_client import Digest
from prop_client import CUSTOM, QUERY, SET, serve
import concurrent.futures
from contextlib import closing
import http.client
from email.utils import formatdate, parsedate_to_datetime
import socket
import sys
import tempfile
from pathlib import Path
import threading
import unittest
import xml.etree.ElementTree as ET

import loopback


class Server(unittest.TestCase):
    setUp = loopback.Loopback.setUp
    stop = loopback.Loopback.stop

    def call(self, method, path, body=None, **headers):
        if isinstance(headers.get("Authorization"), Digest):
            headers["Authorization"] = headers["Authorization"].sign(method, path)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=loopback.TIMEOUT)
        try:
            conn.request(method, path, body=body, headers=headers)
            with conn.getresponse() as reply:
                return reply.status, reply.headers, reply.read()
        finally:
            conn.close()

    def expect(self, code, *args, **kwargs):
        status, headers, body = self.call(*args, **kwargs)
        self.assertEqual(status, code, (args[:2], body[:160]))
        return headers, body


class Contract:
    def test_method_errors_precede_dav_and_http_conditions(self):
        self.expect(201, "MKCOL", "/folder")
        created, _ = self.expect(201, "PUT", "/file", b"initial")
        conditions = {"If": '(["not-current"])', "If-Match": '"stale"'}
        for code, method, path, fields in (
            (405, "GET", "/folder", {}),
            (405, "MKCOL", "/folder", {}),
            (405, "PUT", "/folder", {}),
            (404, "COPY", "/missing", {}),
            (409, "PUT", "/missing/child", {}),
            (409, "MOVE", "/file", {"Destination": "/missing/child"}),
            (400, "COPY", "/file", {"Destination": "/new", "Overwrite": "invalid"}),
            (400, "PROPFIND", "/file", {"Depth": "3"}),
            (415, "PATCH", "/file", {"Content-Type": "application/octet-stream"}),
            (412, "PUT", "/file", {}),
        ):
            with self.subTest(method=method, path=path):
                self.expect(code, method, path, **conditions, **fields)
        current, data = self.expect(200, "GET", "/file")
        self.assertEqual((current["ETag"], data), (created["ETag"], b"initial"))
        self.expect(404, "GET", "/new")

    def test_upload_time_and_replacement(self):
        tag = None
        for i, (data, stamp) in enumerate([(b"abc", 0), (b"def", 1680000000),
                                           (b"a" * 1048577, 1680000010)]):
            before = tag
            h, _ = self.expect(204 if i else 201, "PUT", "/sync", data,
                               **{"X-OC-Mtime": str(stamp), "Content-Type": "text/plain"})
            self.assertEqual(h.get_all("X-OC-Mtime"), ["accepted"])
            tag = h["ETag"]
            self.assertTrue(tag and tag != before)
            date = formatdate(stamp, usegmt=True)
            self.assertEqual(h["Last-Modified"], date)
            h, result = self.expect(200, "GET", "/sync")
            self.assertEqual((result, h["Last-Modified"], h["ETag"]), (data, date, tag))
            _, xml = self.expect(207, "PROPFIND", "/sync", Depth="0")
            self.assertEqual(ET.fromstring(xml).findtext(".//{DAV:}getlastmodified"), date)
        # An older time cannot move the validator backwards on replacement.
        h, _ = self.expect(204, "PUT", "/sync", b"new", **{"X-OC-Mtime": "42"})
        self.assertNotIn("X-OC-Mtime", h)
        self.assertGreater(parsedate_to_datetime(h["Last-Modified"]).timestamp(), stamp)

    def test_rejected_upload_time_keeps_original_resource(self):
        h, _ = self.expect(201, "PUT", "/sync", iter([b"a", b"bc"]), **{"X-OC-Mtime": "10"})
        self.assertEqual(h["Last-Modified"], formatdate(10, usegmt=True))
        for raw in ("", "-1", "+1", "12.5", "1 2", "9999999999", "18446744073709551616"):
            self.expect(400, "PUT", "/sync", b"bad", **{"X-OC-Mtime": raw})
        self.expect(400, "PUT", "/sync", b"bad", **{"X-OC-Mtime": "20", "x-oc-mtime": "30"})
        failed, _ = self.expect(412, "PUT", "/sync", b"bad",
                                **{"X-OC-Mtime": "20", "If-Match": '"old"', "Content-Type": "text/plain"})
        self.assertNotIn("X-OC-Mtime", failed)
        after, data = self.expect(200, "GET", "/sync")
        self.assertEqual(data, b"abc")
        self.assertEqual(after["ETag"], h["ETag"])
        self.assertEqual(after["Last-Modified"], h["Last-Modified"])
        self.assertNotEqual(after["Content-Type"], "text/plain")

    def test_get_and_head_share_one_explicit_length(self):
        media = 'text/plain; note="Content-Length: example"'
        self.expect(201, "PUT", "/note", b"hello", **{"Content-Type": media})
        for method, expected in (("HEAD", b""), ("GET", b"hello")):
            headers, body = self.expect(200, method, "/note")
            self.assertEqual(headers.get_all("Content-Length"), ["5"])
            self.assertEqual(headers["Content-Type"], media)
            self.assertEqual(body, expected)

    def test_discovery_per_resource(self):
        self.expect(201, "MKCOL", "/dir")
        self.expect(201, "PUT", "/dir/file", b"abc")
        for path, allowed, denied in [
            ("/", {"PROPFIND", "LOCK"}, {"DELETE", "COPY", "GET", "PUT", "MKCOL"}),
            ("/dir", {"PROPFIND", "MOVE", "DELETE"}, {"HEAD", "GET", "PUT", "MKCOL"}),
            ("/dir/file", {"GET", "HEAD", "PUT", "COPY"}, {"MKCOL"}),
            ("/missing", {"MKCOL", "PUT"}, {"HEAD", "PROPFIND", "PROPPATCH"}),
        ]:
            opts = self.expect(200, "OPTIONS", path)[0]
            self.assertEqual(opts.get_all("DAV"), ["1, 2, 3"])
            methods = set(opts["Allow"].split(", "))
            self.assertTrue(allowed <= methods)
            self.assertFalse(methods & denied)
            for method in denied & {"GET", "HEAD", "MKCOL"}:
                if path != "/missing":
                    self.assertEqual(self.expect(405, method, path)[0]["Allow"], opts["Allow"])
        for depth, expected in [("0", {"/"}), ("1", {"/", "/dir/"}),
                                ("infinity", {"/", "/dir/", "/dir/file"})]:
            _, body = self.expect(207, "PROPFIND", "/", Depth=depth)
            hrefs = {item.text for item in ET.fromstring(body).findall("{DAV:}response/{DAV:}href")}
            self.assertEqual(hrefs, expected)

    def test_method_before_preconditions(self):
        conditional = {"If-None-Match": "*"}
        for verb in ("GET", "HEAD", "MKCOL"):
            allow = self.expect(200, "OPTIONS", "/")[0]["Allow"]
            self.assertEqual(self.expect(405, verb, "/", **conditional)[0]["Allow"], allow)
        self.expect(501, "UNKNOWN", "/", **conditional)
        self.expect(404, "GET", "/missing", **{"If-Match": "*"})

    def test_options_distinguishes_dav_and_representation_conditions(self):
        headers, _ = self.expect(201, "PUT", "/file", b"data")
        tag = headers["ETag"]
        for path in ("/file", "*", "/unmapped"):
            self.expect(200, "OPTIONS", path, **{"If-Match": '"stale"'})
            self.expect(200, "OPTIONS", path, **{"If-None-Match": "*"})
            self.expect(200, "OPTIONS", path, If=f"</file> ([{tag}])")
            rejected, _ = self.expect(412, "OPTIONS", path, If="</file> (<DAV:no-lock>)")
            self.assertEqual(rejected.get_all("DAV"), ["1, 2, 3"])
            self.expect(400, "OPTIONS", path, If="()")
        self.expect(412, "OPTIONS", "/file", If="(<DAV:no-lock>)")
        self.expect(200, "OPTIONS", "/file", If=f"([{tag}])")

    def test_preflight_errors_win_over_validators(self):
        self.expect(201, "PUT", "/a", b"old")
        self.expect(201, "MKCOL", "/dir")
        stale = {"If-Match": '"absent"'}
        for code, verb, path, extra in (
            (404, "DELETE", "/missing", {}),
            (409, "PUT", "/missing/child", {}),
            (409, "MKCOL", "/missing/child", {}),
            (405, "PUT", "/dir", {}),
            (400, "PUT", "/a", {"Content-Range": "bytes 0-1/2"}),
            (400, "PUT", "/a", {"Content-Type": "bad"}),
            (400, "COPY", "/a", {}),
            (400, "COPY", "/a", {"Destination": "/b", "Overwrite": "invalid"}),
            (409, "COPY", "/a", {"Destination": "/missing/child"}),
            (502, "MOVE", "/a", {"Destination": "http://elsewhere.test/b"}),
            (400, "DELETE", "/dir", {"Depth": "0"}),
            (400, "MOVE", "/dir", {"Depth": "0", "Destination": "/b"}),
            (400, "PROPFIND", "/", {"Depth": "2"}),
        ):
            with self.subTest(method=verb, url=path, extra=extra):
                self.expect(code, verb, path, **extra, **stale)
        self.expect(412, "MOVE", "/a", Destination="/b", **stale)
        self.assertEqual(self.expect(200, "GET", "/a")[1], b"old")
        self.expect(404, "GET", "/b")

    def test_legacy_dates(self):
        headers, _ = self.expect(201, "PUT", "/timed", b"dated")
        dt = parsedate_to_datetime(headers["Last-Modified"])
        for stamp in [dt.strftime("%A, %d-%b-%y %H:%M:%S GMT"), dt.ctime()]:
            self.expect(304, "GET", "/timed", **{"If-Modified-Since": stamp})
            self.assertEqual(self.expect(200, "GET", "/timed", Range="bytes=0-0",
                                         **{"If-Range": stamp})[1], b"dated")

    def test_resume_requires_strong_validator(self):
        first, _ = self.expect(201, "PUT", "/partial", b"version1")
        second, _ = self.expect(204, "PUT", "/partial", b"updated2")
        for value in (first["Last-Modified"], second["Last-Modified"], first["ETag"],
                      "W/" + second["ETag"], "not-a-validator"):
            reply, data = self.expect(200, "GET", "/partial", Range="bytes=3-",
                                      **{"If-Range": value})
            self.assertIsNone(reply.get("Content-Range"))
            self.assertEqual(data, b"updated2")
        reply, data = self.expect(206, "GET", "/partial", Range="ByTeS=3-",
                                  **{"If-Range": second["ETag"]})
        self.assertEqual((reply["Content-Range"], data), ("bytes 3-7/8", b"ated2"))

    def test_repeated_list_headers(self):
        headers, _ = self.expect(201, "PUT", "/multi", b"body")
        for header, other, status in [
            ("If-None-Match", headers["ETag"], 304), ("If-Match", headers["ETag"], 200),
            ("If-Match", '"stale"', 412), ("Accept", "text/plain", 200),
            ("Content-Type", "text/plain", 400), ("Depth", "0", 400),
        ]:
            with self.subTest(field=header), closing(
                    http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)) as c:
                c.putrequest("GET", "/multi")
                c.putheader(header, '"old"' if header.startswith('If') else other)
                c.putheader(header.lower(), other)
                c.endheaders()
                with c.getresponse() as reply:
                    self.assertEqual(reply.status, status)
                    reply.read()

    def test_absolute_request_and_authority(self):
        uri = "http://dav.test:8080/file"
        self.expect(201, "PUT", uri, b"example", Host="ignored.test")
        self.assertEqual(self.expect(200, "GET", uri + "?alt=1")[1], b"example")
        self.expect(201, "COPY", uri, Host="ignored.test", Destination="http://dav.test:8080/copy")
        self.expect(502, "COPY", uri, Host="ignored.test", Destination="http://ignored.test/foreign")
        self.expect(207, "PROPFIND", "http://dav.test?ignored", Depth="0")
        self.expect(200, "OPTIONS", "http://dav.test")
        for target in ["https://dav.test/file", "http://bad@host/file", "ftp://dav.test/file"]:
            self.expect(400, "GET", target)
        for host in ["not a host", "user@site", "[:::", "site:port"]:
            self.expect(400, "GET", "/file", Host=host)
        self.expect(414, "GET", "/" + "a" * 8192)
        self.expect(431, "GET", "/file", Large="a" * 16384)

    def test_collections(self):
        self.expect(409, "PUT", "/dir/file", b"x")
        self.expect(201, "MKCOL", "/dir/")
        name = "/dir/%E2%98%83%20and%20%26"
        data = bytes(range(256)) * 3
        self.expect(201, "PUT", name, data)
        self.expect(201, "COPY", name, Destination=f"http://127.0.0.1:{self.port}/copy")
        self.expect(412, "COPY", name, Destination="/copy", Overwrite="F")
        self.expect(201, "MOVE", "/copy", Destination="/moved")
        self.expect(404, "GET", "/copy")
        self.assertEqual(self.expect(200, "GET", "/moved")[1], data)
        self.expect(201, "COPY", "/dir", Destination="/clone")
        self.assertEqual(self.expect(200, "GET", name.replace("dir", "clone"))[1], data)
        self.expect(204, "DELETE", "/dir")
        self.expect(404, "GET", name)

    def test_empty_file_reads_ranges_and_replacement(self):
        self.expect(201, "PUT", "/empty", b"")
        headers, data = self.expect(200, "GET", "/empty")
        self.assertEqual((headers["Content-Length"], data), ("0", b""))
        head, body = self.expect(200, "HEAD", "/empty")
        self.assertEqual((head["Content-Length"], head["ETag"], body), ("0", headers["ETag"], b""))
        response, _ = self.expect(416, "GET", "/empty", Range="bytes=0-")
        self.assertEqual(response["Content-Range"], "bytes */0")
        self.expect(204, "PUT", "/empty", b"contents", **{"If-Match": headers["ETag"]})
        self.expect(412, "DELETE", "/empty", **{"If-Match": headers["ETag"]})
        self.assertEqual(self.expect(200, "GET", "/empty")[1], b"contents")

    def test_subtree_edits_keep_independent_properties(self):
        def title(path):
            _, xml = self.expect(207, "PROPFIND", path, QUERY.encode(), Depth="0")
            return ET.fromstring(xml).findtext(".//" + CUSTOM)

        for folder in ("/src", "/dest", "/dest2"):
            self.expect(201, "MKCOL", folder)
            self.expect(201, "PUT", folder + "/child", b"data")
            self.expect(207, "PROPPATCH", folder + "/child", SET.replace("A &amp; B ", folder).encode())
        self.expect(412, "COPY", "/src", Destination="/dest", Overwrite="F")
        self.assertEqual(title("/dest/child"), "/dest")
        self.expect(204, "COPY", "/src", Destination="/dest")
        self.assertEqual(title("/dest/child"), "/src")
        self.expect(207, "PROPPATCH", "/dest/child", SET.encode())
        self.expect(201, "MOVE", "/dest", Destination="/renamed")
        self.assertEqual(title("/renamed/child"), "A & B ")
        self.expect(204, "DELETE", "/renamed")
        self.expect(201, "MKCOL", "/renamed")
        self.expect(201, "PUT", "/renamed/child", b"new")
        self.assertFalse(title("/renamed/child"))
        self.assertEqual(title("/src/child"), "/src")
        self.assertEqual(title("/dest2/child"), "/dest2")

    def test_overwrite_across_file_and_collection_types(self):
        for method in ("COPY", "MOVE"):
            with self.subTest(method=method):
                self.expect(201, "MKCOL", "/folder")
                self.expect(201, "PUT", "/folder/child", b"inside")
                self.expect(201, "PUT", "/file", b"outside")
                self.expect(412, method, "/folder", Destination="/file", Overwrite="F")
                self.assertEqual(self.expect(200, "GET", "/file")[1], b"outside")
                self.expect(204, method, "/folder", Destination="/file")
                self.assertEqual(self.expect(200, "GET", "/file/child")[1], b"inside")
                self.expect(201, "PUT", "/new", b"replacement")
                self.expect(204, method, "/new", Destination="/file")
                self.expect(404, "GET", "/file/child")
                self.assertEqual(self.expect(200, "GET", "/file")[1], b"replacement")
                code = 204 if method == "COPY" else 404
                for path in ("/new", "/folder"):
                    self.expect(code, "DELETE", path)
                self.expect(204, "DELETE", "/file")

    def test_range_and_cache(self):
        self.expect(201, "PUT", "/bytes", b"0123456789")
        headers, body = self.expect(200, "HEAD", "/bytes")
        self.assertEqual((body, headers["Content-Length"]), (b"", "10"))
        self.expect(304, "GET", "/bytes", **{"If-None-Match": headers["ETag"]})
        self.expect(304, "GET", "/bytes", **{"If-Modified-Since": headers["Last-Modified"]})
        partial, body = self.expect(206, "GET", "/bytes", Range="bytes=2-4")
        self.assertEqual((partial["Content-Range"], body), ("bytes 2-4/10", b"234"))
        self.assertEqual(self.expect(206, "GET", "/bytes", Range="bytes=-2")[1], b"89")
        self.expect(416, "GET", "/bytes", Range="bytes=10-")
        self.expect(200, "GET", "/bytes", Range="bytes=-2", **{"If-Range": '"stale"'})

    def test_slow_writer_is_rechecked_at_commit(self):
        self.expect(201, "PUT", "/doc", b"start")
        tag = self.expect(200, "GET", "/doc")[0]["ETag"]
        with socket.create_connection(("127.0.0.1", self.port), loopback.TIMEOUT) as slow:
            slow.sendall(f"PUT /doc HTTP/1.1\r\nHost: localhost\r\nIf-Match: {tag}\r\n"
                         "Expect: 100-continue\r\nContent-Length: 5\r\nConnection: close\r\n\r\n".encode())
            with slow.makefile("rb") as ack:
                self.assertIn(b"100 Continue", ack.readline())
                self.assertEqual(ack.readline(), b"\r\n")
                slow.sendall(b"s")
                self.expect(204, "PUT", "/doc", b"winner", **{"If-Match": tag})
                slow.sendall(b"tale")
                self.assertIn(b" 412 ", ack.readline())
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"winner")
        self.expect(204, "DELETE", "/doc")
        self.expect(412, "PUT", "/doc", b"late", **{"If-Match": "*"})
        self.expect(404, "GET", "/doc")

    def test_delete_against_replacement_and_recreation(self):
        self.expect(201, "PUT", "/control", b"same")
        for i in range(6):
            self.expect(201, "PUT", "/race", b"original")
            tag = self.expect(200, "GET", "/race")[0]["ETag"]
            barrier = threading.Barrier(2, timeout=loopback.TIMEOUT)

            def mutate(method):
                barrier.wait()
                return self.call(method, "/race", b"replacement" if method == "PUT" else None,
                                 **{"If-Match": tag})[0]

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                put, delete = pool.map(mutate, ["PUT", "DELETE"])
            self.assertEqual(sorted([put, delete]), [204, 412])
            if put == 204:
                self.assertEqual(self.expect(200, "GET", "/race")[1], b"replacement")
                self.expect(204, "DELETE", "/race")
            self.expect(404, "GET", "/race")
            self.expect(201, "PUT", "/race", b"original")
            new = self.expect(200, "GET", "/race")[0]["ETag"]
            self.assertNotEqual(tag, new)
            self.expect(412, "DELETE", "/race", **{"If-Match": tag})
            self.expect(204, "DELETE", "/race", **{"If-Match": new})
        self.assertEqual(self.expect(200, "GET", "/control")[1], b"same")

    def test_one_winner_per_revision(self):
        self.expect(201, "PUT", "/sibling", b"control")
        for i in range(6):
            guard = {"If-None-Match": "*"} if not i else {"If-Match": tag}
            barrier = threading.Barrier(2, timeout=loopback.TIMEOUT)

            def publish(data):
                barrier.wait()
                return self.call("PUT", "/doc", data, **guard)[0], data

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                outcomes = sorted(pool.map(publish, [f"left{i}".encode(), f"right{i}".encode()]))
            self.assertEqual([code for code, data in outcomes], [204 if i else 201, 412])
            headers, current = self.expect(200, "GET", "/doc")
            tag = headers["ETag"]
            self.assertTrue(tag.startswith('"') and tag.endswith('"'))
            self.assertEqual(current, outcomes[0][1])
        self.assertEqual(self.expect(200, "GET", "/sibling")[1], b"control")


class Memory(Contract, Server):
    pass


class Restart(Server):
    def setUp(self):
        # Each server lifetime is managed by serve below.
        pass

    def test_upload_time_persists_after_restart(self):
        with tempfile.TemporaryDirectory() as root:
            with serve(root) as self.port:
                self.expect(201, "PUT", "/file", b"x", **{"X-OC-Mtime": "1234567890"})
            self.assertEqual((Path(root) / "file").stat().st_mtime_ns, 1234567890000000000)
            with serve(root) as self.port:
                h, _ = self.expect(200, "HEAD", "/file")
                self.assertEqual(h["Last-Modified"], formatdate(1234567890, usegmt=True))


class Disk(Contract, Server):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.arguments = [directory.name]
        super().setUp()


class OmittedETags(Server):
    arguments = ["--memory", "--browse", "--omit-etags"]

    def expect(self, *args, **kwargs):
        headers, body = super().expect(*args, **kwargs)
        self.assertNotIn("ETag", headers)
        return headers, body

    def test_edits_and_conditional_reads(self):
        create = {"If-None-Match": "*"}
        self.expect(201, "PUT", "/file", b"one", **create)
        self.expect(412, "PUT", "/file", b"two", **create)
        headers, body = self.expect(200, "GET", "/file")
        self.assertEqual(body, b"one")
        self.assertIn("Last-Modified", headers)
        self.expect(200, "HEAD", "/file")
        self.expect(304, "GET", "/file", **create)
        self.expect(204, "PUT", "/file", b"two", **{"If-Match": "*"})
        self.expect(412, "PUT", "/file", b"bad", **{"If-Match": '"stale"'})
        self.expect(412, "PUT", "/file", b"bad", If='(["stale"])')
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"two")
        self.assertEqual(self.expect(206, "GET", "/file", Range="bytes=1-")[1], b"wo")
        self.expect(204, "PATCH", "/file", b"!", **{
            "Content-Type": "application/x-sabredav-partialupdate", "X-Update-Range": "bytes=3-"})
        self.assertEqual(self.expect(200, "GET", "/file")[1], b"two!")
        self.expect(200, "GET", "/")
        self.expect(200, "HEAD", "/")
        self.expect(304, "GET", "/", **create)

    def test_discovery_omits_only_the_live_tag(self):
        self.expect(201, "PUT", "/file", b"one")
        for mode in ("allprop", "propname"):
            query = f'<propfind xmlns="DAV:"><{mode}/></propfind>'.encode()
            _, body = self.expect(207, "PROPFIND", "/", query, Depth="1")
            xml = ET.fromstring(body)
            self.assertIn("/file", [node.text for node in xml.findall("{DAV:}response/{DAV:}href")])
            self.assertIsNone(xml.find(".//{DAV:}getetag"))
            self.assertIsNotNone(xml.find(".//{DAV:}getlastmodified"))
        query = (b'<propfind xmlns="DAV:"><prop><getetag/><getlastmodified/>'
                 b'</prop></propfind>')
        _, body = self.expect(207, "PROPFIND", "/file", query, Depth="0")
        groups = {g.findtext("{DAV:}status"): g.find("{DAV:}prop")
                  for g in ET.fromstring(body).findall(".//{DAV:}propstat")}
        self.assertTrue(groups["HTTP/1.1 200 OK"].findtext("{DAV:}getlastmodified"))
        self.assertIsNone(groups["HTTP/1.1 200 OK"].find("{DAV:}getetag"))
        missing = groups["HTTP/1.1 404 Not Found"].find("{DAV:}getetag")
        self.assertIsNotNone(missing)
        self.assertIsNone(missing.text)


class OmittedETagsDisk(OmittedETags):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # Capture a real strong validator before restarting with omission enabled.
        with serve(directory.name) as self.port:
            self.saved_tag = Server.expect(self, 201, "PUT", "/saved", b"old")[0]["ETag"]
        self.arguments = [directory.name, "--browse", "--omit-etags"]
        super().setUp()

    def test_previous_validator_still_controls_reads_and_writes(self):
        tag = self.saved_tag
        self.assertTrue(tag.startswith('"'))
        self.expect(304, "GET", "/saved", **{"If-None-Match": tag})
        self.expect(206, "GET", "/saved", Range="bytes=0-1", **{"If-Range": tag})
        self.expect(204, "PUT", "/saved", b"new", If=f'([{tag}])', **{"If-Match": tag})
        self.expect(412, "PUT", "/saved", b"bad", **{"If-Match": tag})
        self.assertEqual(self.expect(200, "GET", "/saved", Range="bytes=0-1",
                                     **{"If-Range": tag})[1], b"new")


class DisabledClasses(Server):
    environment = {"BLOOD_DAV_EXPERIMENTAL_CLASSES": "0"}

    def test_omit_for_control_run(self):
        self.assertIsNone(self.expect(200, "OPTIONS", "/")[0].get("DAV"))
        self.expect(207, "PROPFIND", "/", Depth="0")


class ExperimentalClasses(Server):
    environment = {"BLOOD_DAV_EXPERIMENTAL_CLASSES": "1"}

    def test_writable_opt_in(self):
        for target in ("*", "/"):
            self.assertEqual(self.expect(200, "OPTIONS", target)[0].get("DAV"), "1, 2, 3")


class ReadOnly(Server):
    arguments = ["--memory", "--read-only"]
    environment = {"BLOOD_DAV_AUTH": "example:test", "BLOOD_DAV_EXPERIMENTAL_CLASSES": "1"}

    def test_access(self):
        headers, _ = self.expect(401, "PROPFIND", "/")
        self.assertNotIn("Basic", headers["WWW-Authenticate"])
        auth = Digest(headers["WWW-Authenticate"], "example:test")
        self.expect(401, "GET", "/", Authorization="Basic bWlzc2luZw==")
        self.expect(207, "PROPFIND", "/", Authorization=auth, Depth="0")
        opts = self.expect(200, "OPTIONS", "/", Authorization=auth)[0]
        self.assertEqual(set(opts["Allow"].split(", ")), {"OPTIONS", "PROPFIND", "REPORT"})
        self.assertIsNone(opts.get("DAV"))
        _, body = self.expect(207, "PROPFIND", "/", Authorization=auth, Depth="0")
        prop = ET.fromstring(body).find(".//{DAV:}supportedlock")
        self.assertIsNotNone(prop)
        self.assertEqual(len(prop), 0)
        for verb in ["PUT", "DELETE", "MKCOL", "COPY", "MOVE", "PROPPATCH", "LOCK", "UNLOCK"]:
            with self.subTest(verb=verb):
                self.expect(401, verb, "/doc")
                self.expect(403, verb, "/doc", Authorization=auth)
        self.expect(404, "GET", "/doc", Authorization=auth)


class ReadOnlyDisk(ReadOnly):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "saved"
        self.file.write_bytes(b"persistent")
        self.arguments = [directory.name, "--read-only"]
        super().setUp()

    def test_read_existing(self):
        headers, _ = self.expect(401, "GET", "/saved")
        auth = Digest(headers["WWW-Authenticate"], "example:test")
        self.assertEqual(self.expect(200, "GET", "/saved", Authorization=auth)[1], b"persistent")
        self.expect(403, "PUT", "/saved", b"denied", Authorization=auth)
        self.assertEqual(self.file.read_bytes(), b"persistent")
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
