"""Lock discovery, collection membership and conditional operations over HTTP."""
import sys
import unittest
import xml.etree.ElementTree as ET

from files import Server
from loopback import DAV

EXCLUSIVE = (b'<lockinfo xmlns="DAV:"><lockscope><exclusive/></lockscope>'
             b'<locktype><write/></locktype><owner>editor</owner></lockinfo>')


class Locks(Server):
    def lock(self, path, depth="0", shared=False, code=200):
        body = EXCLUSIVE.replace(b"exclusive", b"shared") if shared else EXCLUSIVE
        headers, data = self.expect(code, "LOCK", path, body, Depth=depth, Timeout="Second-45")
        token = headers["Lock-Token"]
        self.assertEqual(ET.fromstring(data).findtext(f".//{DAV}locktoken/{DAV}href"), token[1:-1])
        return token

    def test_parent_and_descendant_rules(self):
        self.expect(201, "MKCOL", "/dir")
        self.expect(201, "PUT", "/dir/f", b"ok")
        token = self.lock("/dir")
        self.expect(204, "PUT", "/dir/f", b"ok again")
        self.expect(423, "PUT", "/dir/g", b"new child")
        self.expect(201, "PUT", "/dir/g", b"new child",
                    If=f"<http://127.0.0.1:{self.port}/dir/> ({token})")
        self.expect(204, "UNLOCK", "/dir", **{"Lock-Token": token})
        child = self.lock("/dir/f")
        self.expect(423, "DELETE", "/dir")
        self.expect(204, "DELETE", "/dir", If=f"</dir/f> ({child})")
        self.expect(404, "GET", "/dir/f")

    def test_create_and_shared_locks(self):
        first = self.lock("/draft", shared=True, code=201)
        second = self.lock("/draft", shared=True)
        self.expect(423, "LOCK", "/draft", EXCLUSIVE)
        self.expect(204, "PUT", "/draft", b"edit", If=f"({second})")
        self.expect(204, "UNLOCK", "/draft", **{"Lock-Token": first})
        self.expect(423, "PUT", "/draft", b"no token")
        self.expect(204, "UNLOCK", "/draft", **{"Lock-Token": second})
        self.assertEqual(self.expect(200, "GET", "/draft")[1], b"edit")

    def test_token_and_etag_must_both_match(self):
        token = self.lock("/doc", code=201)
        tag = self.expect(200, "GET", "/doc")[0]["ETag"]
        self.expect(204, "PUT", "/doc", b"first edit", If=f"({token} [{tag}])")
        self.expect(412, "PUT", "/doc", b"late edit", If=f"({token} [{tag}])")
        self.expect(200, "LOCK", "/doc", If=f"({token})", Timeout="Second-60")
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"first edit")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
