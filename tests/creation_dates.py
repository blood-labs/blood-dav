"""Creation dates are independent of modification times and editable XML."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from files import Server
from locks import EXCLUSIVE
from loopback import DAV
from partial_uploads import APPEND
from prop_client import serve
from user_roots import Accounts


class Dates:
    def born(self, path, status=200, **headers):
        query = '<propfind xmlns="DAV:"><prop><creationdate/></prop></propfind>'
        _, body = self.expect(207, "PROPFIND", path, query, Depth="0", **headers)
        result = ET.fromstring(body).find(f"{DAV}response/{DAV}propstat")
        self.assertEqual(int(result.findtext(DAV + "status").split()[1]), status)
        value = result.findtext(f"{DAV}prop/{DAV}creationdate")
        if status == 200:
            self.assertTrue(value.endswith("Z"))
            datetime.fromisoformat(value[:-1] + "+00:00")
        return value


class Contract(Dates):
    def test_dates_survive_edits_and_moves(self):
        before = datetime.now(timezone.utc)
        self.expect(201, "MKCOL", "/a")
        self.expect(201, "PUT", "/a/x", b"old", **{"X-OC-Mtime": "0"})
        folder, file = self.born("/a"), self.born("/a/x")
        for value in (folder, file):
            instant = datetime.fromisoformat(value[:-1] + "+00:00")
            self.assertTrue(before <= instant <= datetime.now(timezone.utc))
        for selection in ("allprop", "propname"):
            body = f'<propfind xmlns="DAV:"><{selection}/></propfind>'
            _, xml = self.expect(207, "PROPFIND", "/a/", body, Depth="1")
            values = [e.text for e in ET.fromstring(xml).iter(DAV + "creationdate")]
            self.assertEqual(values, [folder, file] if selection == "allprop" else [None, None])
        self.expect(412, "PUT", "/a/x", b"no", **{"If-Match": '"other"'})
        self.expect(204, "PUT", "/a/x", b"new", **{"Content-Type": "text/plain"})
        self.expect(204, "PATCH", "/a/x", b"+", **APPEND)
        for op in ("set", "remove"):
            patch = f'<propertyupdate xmlns="DAV:"><{op}><prop><creationdate/></prop></{op}></propertyupdate>'
            _, xml = self.expect(207, "PROPPATCH", "/a/x", patch)
            self.assertIn(b"403 Forbidden", xml)
        self.expect(201, "MOVE", "/a", Destination="/b")
        self.assertEqual((self.born("/b"), self.born("/b/x")), (folder, file))
        self.expect(201, "COPY", "/b", Destination="/c")
        self.assertNotEqual(self.born("/c"), folder)
        self.assertNotEqual(self.born("/c/x"), file)
        self.expect(201, "COPY", "/b", Destination="/empty", Depth="0")
        self.assertNotEqual(self.born("/empty"), folder)
        self.expect(404, "GET", "/empty/x")
        self.expect(204, "MOVE", "/b", Destination="/c")
        self.assertEqual(self.born("/c/x"), file)
        self.expect(204, "DELETE", "/c")
        self.expect(201, "PUT", "/c", b"new")
        self.assertNotEqual(self.born("/c"), folder)

    def test_creation_by_lock(self):
        h, _ = self.expect(201, "LOCK", "/new", EXCLUSIVE, Depth="0")
        before = self.born("/new")
        self.expect(204, "UNLOCK", "/new", **{"Lock-Token": h["Lock-Token"]})
        self.assertEqual(self.born("/new"), before)


class Memory(Contract, Server):
    def test_memory_root(self):
        self.born("/")


class Disk(Contract, Server):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arguments = [tmp.name]
        super().setUp()


class Restart(Dates, unittest.TestCase):
    call, expect = Server.call, Server.expect

    def test_only_known_dates_survive_restart(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name, "existing").write_bytes(b"old")
        with serve(tmp.name) as self.port:
            dates = self.create_files()
        with serve(tmp.name, "--read-only") as self.port:
            self.born("/existing", 404)
            self.assertEqual([self.born(p) for p in ("/box", "/box/x")], dates)

    def create_files(self):
        self.born("/", 404)
        self.born("/existing", 404)
        self.expect(204, "PUT", "/existing", b"edited")
        self.expect(201, "MKCOL", "/box")
        self.expect(201, "COPY", "/existing", Destination="/box/x")
        return [self.born(p) for p in ("/box", "/box/x")]


class Isolation(Dates, Accounts):
    def test_separate_owners(self):
        self.sign_in()
        self.expect(201, "PUT", "/x", b"x", Authorization=self.first)
        date = self.born("/x", Authorization=self.first)
        self.expect(201, "PUT", "/x", b"x", Authorization=self.second)
        self.assertNotEqual(date, self.born("/x", Authorization=self.second))
        self.assertEqual(date, self.born("/x", Authorization=self.first))


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
