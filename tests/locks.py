"""Lock discovery, collection membership and conditional operations over HTTP."""
import sys
import tempfile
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

    def test_case_insensitive_dav_keywords_preserve_token_identity(self):
        self.expect(201, "MKCOL", "/a")
        self.expect(201, "MKCOL", "/b")
        self.expect(412, "COPY", "/a", Destination="/b", Overwrite="f")
        self.expect(204, "COPY", "/a", Destination="/b", Overwrite="t")
        reply, _ = self.expect(200, "LOCK", "/a", EXCLUSIVE, Depth="Infinity", Timeout="second-31")
        self.assertEqual(reply["Timeout"], "Second-31")
        token = reply["Lock-Token"]
        self.expect(412, "PUT", "/a/file", b"blocked", If=f"</a/> (not{token})")
        self.expect(201, "PUT", "/a/file", b"ok", If=f"</a/> (NOT<DAV:no-lock> {token})")

    def test_unmapped_members_have_no_lock_state(self):
        self.expect(201, "MKCOL", "/group")
        headers, _ = self.expect(201, "PUT", "/group/file", b"saved")
        token = self.lock("/group", "infinity")
        tag = headers["ETag"]
        # Both an absent child and the collection spelling of a file are unmapped.
        for path in ("/group/missing", "/group/file/"):
            with self.subTest(path=path):
                self.expect(412, "GET", "/group/file", If=f"<{path}> ({token})")
                self.expect(412, "GET", "/group/file", If=f"<{path}> ([{tag}])")
                self.expect(200, "GET", "/group/file", If=f"<{path}> (Not {token} Not [{tag}])")
        for condition in (f"({token})", f"</group/> ({token})"):
            _, body = self.expect(412, "LOCK", "/group/missing", If=condition)
            self.assertIsNotNone(ET.fromstring(body).find(DAV + "lock-token-matches-request-uri"))
        _, body = self.expect(409, "UNLOCK", "/group/missing", **{"Lock-Token": token})
        self.assertIsNotNone(ET.fromstring(body).find(DAV + "lock-token-matches-request-uri"))
        self.expect(423, "PUT", "/group/file", b"still locked")
        self.expect(404, "GET", "/group/missing")
        # Matching a token and submitting it are separate operations (§10.4.1).
        self.expect(412, "PUT", "/group/new", b"unmapped", If=f"({token})")
        self.expect(423, "PUT", "/group/new", b"no token")
        self.expect(201, "PUT", "/group/new", b"created", If=f"</group/> ({token})")
        self.expect(201, "PUT", "/group/other", b"created", If=f"(Not {token})")
        self.expect(204, "PUT", "/group/new", b"edited", If=f"({token})")
        # A mapped child can refresh or remove the inherited lock.
        head, _ = self.expect(200, "LOCK", "/group/new", If=f"({token})", Depth="1")
        self.assertNotIn("Lock-Token", head)
        self.expect(204, "UNLOCK", "/group/new", **{"Lock-Token": token})
        self.expect(204, "PUT", "/group/file", b"unlocked")

    def test_refresh_explains_only_scope_or_token_mismatch(self):
        for path in ("/one", "/two"):
            self.expect(201, "PUT", path, b"saved")
        token = self.lock("/one")
        headers, body = self.expect(412, "LOCK", "/two", If=f"({token})")
        self.assertEqual(headers["Content-Type"].split(";")[0], "application/xml")
        self.assertIsNotNone(ET.fromstring(body).find(DAV + "lock-token-matches-request-uri"))
        # A valid token and a false ETag must not be reported as a token mismatch.
        _, body = self.expect(412, "LOCK", "/one", If=f'({token} ["old"])')
        self.assertNotIn(b"lock-token-matches-request-uri", body)
        self.expect(200, "LOCK", "/one", If=f"({token})")
        self.expect(204, "UNLOCK", "/one", **{"Lock-Token": token})
        _, body = self.expect(412, "LOCK", "/one", If=f"({token})")
        self.assertIsNotNone(ET.fromstring(body).find(DAV + "lock-token-matches-request-uri"))
        self.expect(204, "PUT", "/one", b"unlocked")

    def test_dav_if_opaque_etag(self):
        self.expect(201, "PUT", "/opaque", b"saved")
        for tag in ('"a]b"', 'W/"a]b"', '"a>b"', 'W/"a>b"', '"a,b"', '""'):
            self.expect(412, "GET", "/opaque", If=f"([{tag}])")
            self.expect(200, "GET", "/opaque", If=f"(Not [{tag}])")
        for field in ('([bad])', '(["a"b])', '([W/])'):
            self.expect(400, "GET", "/opaque", If=field)

    def test_if_field_syntax_is_checked_before_mutation(self):
        self.expect(201, "PUT", "/doc", b"saved")
        for field in ('(Not <not a URI>)', '(Not <relative>)', '(Not </doc>)',
                      '(Not <urn:bad%zz>)', '(Not <urn:test#fragment>)',
                      '(Not ["bad tag"])', '(Not [W/"bad\ttag"])',
                      '</in valid> (Not <DAV:no-lock>)', '<relative> (Not <DAV:no-lock>)',
                      '</a/../doc> (Not <DAV:no-lock>)', '</a/.%2E/doc> (Not <DAV:no-lock>)',
                      '<//host/doc> (Not <DAV:no-lock>)',
                      '</doc> (Not <DAV:no-lock>) </doc> (Not <urn:bad token>)'):
            with self.subTest(field=field):
                self.expect(400, "PUT", "/doc", b"changed", If=field)
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"saved")
        # Valid but unrecognized URIs do not identify local state.
        self.expect(412, "GET", "/doc", If="(<opaquelocktoken:abc>)")
        self.expect(200, "GET", "/doc", If="<urn:other:resource> (Not <urn:test:a%20b>)")
        self.expect(200, "GET", "/doc", If="<http://other.invalid/doc> (Not <DAV:no-lock>)")
        token = self.lock("/doc")
        for raw in ("<bad token>", "</doc>", "<urn:test#fragment>", token + token):
            with self.subTest(raw=raw):
                self.expect(400, "UNLOCK", "/doc", **{"Lock-Token": raw})
        self.expect(409, "UNLOCK", "/doc", **{"Lock-Token": "<urn:valid:unknown>"})
        self.expect(204, "UNLOCK", "/doc", **{"Lock-Token": token})

    def test_dav_lock_error_elements_and_timeout(self):
        self.expect(201, "PUT", "/a%20b", b"one")
        head, body = self.expect(200, "LOCK", "/a%20b", EXCLUSIVE, Timeout="Second-43, Infinite")
        self.assertEqual(head["Time-Out"], "Second-43")
        self.assertEqual(ET.fromstring(body).findtext(f".//{DAV}timeout"), head["Timeout"])
        _, body = self.expect(423, "LOCK", "/a%20b", EXCLUSIVE)
        self.assertEqual(ET.fromstring(body).findtext(f"{DAV}no-conflicting-lock/{DAV}href"), "/a%20b")
        _, body = self.expect(409, "UNLOCK", "/other", **{"Lock-Token": head["Lock-Token"]})
        self.assertIsNotNone(ET.fromstring(body).find(DAV + "lock-token-matches-request-uri"))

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

    def test_tagged_alternatives_and_token_submission(self):
        token = self.lock("/doc", code=201)
        before = self.expect(200, "GET", "/doc")[0]["ETag"]
        # All groups must parse. One true group satisfies the precondition.
        self.expect(400, "PUT", "/doc", b"bad", If=f"</doc> ({token}) </x> ()")
        self.expect(412, "PUT", "/doc", b"no", If=f"</doc> (Not {token}) </x> (<DAV:no-lock>)")
        self.expect(423, "PUT", "/doc", b"missing token", If=f"</doc> ([{before}])")
        self.expect(204, "PUT", "/doc", b"first", If=f"</x> (<DAV:no-lock>) </doc> ({token})")
        self.expect(204, "PUT", "/doc", b"second",
                    If=f"</doc> (Not {token}) </x> (Not <DAV:no-lock>)")
        self.expect(204, "PUT", "/doc", b"third",
                    If=f"</doc> (Not <DAV:no-lock>) </x> ({token})")
        self.assertEqual(self.expect(200, "GET", "/doc")[1], b"third")

    def test_descendant_conflicts_report_paths_without_changing_the_trees(self):
        child = "/locked/file%20%26%20notes"
        self.expect(201, "MKCOL", "/locked")
        self.expect(201, "PUT", child, b"locked")
        token = self.lock(child)
        self.expect(201, "MKCOL", "/source")
        self.expect(201, "PUT", "/source/a", b"untouched")
        for method, path, destination in (("COPY", "/source", "/locked"),
                                          ("MOVE", "/source", "/locked"),
                                          ("MOVE", "/locked", "/source"),
                                          ("LOCK", "/locked", None)):
            with self.subTest(method=method, path=path):
                if method == "LOCK":
                    headers, data = self.expect(207, method, path, EXCLUSIVE, Depth="infinity")
                    self.assertNotIn("Lock-Token", headers)
                else:
                    headers, data = self.expect(207, method, path, Destination=destination)
                self.assertEqual(headers.get_content_type(), "application/xml")
                tree = ET.fromstring(data)
                self.assertEqual(tree.tag, DAV + "multistatus")
                statuses = [(node.findtext(DAV + "href"), node.findtext(DAV + "status"))
                            for node in tree.findall(DAV + "response")]
                expected = [(child, "HTTP/1.1 423 Locked")]
                if method == "LOCK":
                    expected.append((path + "/", "HTTP/1.1 424 Failed Dependency"))
                self.assertCountEqual(statuses, expected)
                self.assertEqual(self.expect(200, "GET", child)[1], b"locked")
                self.assertEqual(self.expect(200, "GET", "/source/a")[1], b"untouched")
        self.expect(201, "PUT", "/locked/sibling", b"still unlocked")
        self.expect(423, "PUT", child, b"still locked")
        self.expect(204, "UNLOCK", child, **{"Lock-Token": token})
        self.expect(204, "MOVE", "/source", Destination="/locked")
        self.assertEqual(self.expect(200, "GET", "/locked/a")[1], b"untouched")

    def test_shallow_shared_token_does_not_cover_subtree(self):
        self.expect(201, "MKCOL", "/group")
        self.expect(201, "MKCOL", "/group/sub")
        self.expect(201, "PUT", "/group/sub/child%20file", b"saved")
        self.expect(201, "PUT", "/other", b"other")
        deep = self.lock("/group", "infinity", shared=True)
        top = self.lock("/group", shared=True)
        sub = self.lock("/group/sub", shared=True)
        field = f"</group/> ({top}) </group/sub/> ({sub})"
        for method, path, dest in (("MOVE", "/group", "/other"),
                                   ("MOVE", "/other", "/group"),
                                   ("COPY", "/other", "/group")):
            with self.subTest(method=method, path=path):
                _, body = self.expect(207, method, path, Destination=dest, If=field)
                member = ET.fromstring(body).find(DAV + "response")
                self.assertEqual(member.findtext(DAV + "href"), "/group/sub/child%20file")
                self.assertEqual(member.findtext(DAV + "status"), "HTTP/1.1 423 Locked")
        self.expect(423, "DELETE", "/group", If=field)
        self.assertEqual(self.expect(200, "GET", "/group/sub/child%20file")[1], b"saved")
        self.assertEqual(self.expect(200, "GET", "/other")[1], b"other")
        # A single submitted infinity token can cover the entire tree.
        self.expect(204, "DELETE", "/group", If=f"({deep})")

    def test_separate_shared_tokens_cover_each_changed_resource(self):
        self.expect(201, "MKCOL", "/group")
        self.expect(201, "PUT", "/group/one", b"one")
        self.expect(201, "PUT", "/group/two", b"two")
        self.lock("/group", "infinity", shared=True)
        parent = self.lock("/group", shared=True)
        one = self.lock("/group/one", shared=True)
        two = self.lock("/group/two", shared=True)
        self.expect(423, "DELETE", "/group/one", If=f"({one})")
        self.expect(423, "DELETE", "/group/one", If=f"</group/> ({parent})")
        self.expect(204, "DELETE", "/group/one", If=f"</group/> ({parent}) </group/one> ({one})")
        self.expect(204, "DELETE", "/group", If=f"</group/> ({parent}) </group/two> ({two})")

    def test_nested_shared_scope_and_new_children(self):
        self.expect(201, "MKCOL", "/parent")
        self.expect(201, "MKCOL", "/parent/group")
        self.lock("/parent/group", "infinity", shared=True)
        top = self.lock("/parent/group", shared=True)
        field = f"</parent/group/> ({top})"
        self.expect(201, "PUT", "/parent/group/new", b"created", If=field)
        self.expect(423, "PUT", "/parent/group/new", b"now locked", If=field)
        self.expect(423, "DELETE", "/parent", If=field)
        child = self.lock("/parent/group/new", shared=True)
        self.expect(204, "DELETE", "/parent", If=f"{field} </parent/group/new> ({child})")

    def test_copy_move_and_delete_lock_lifecycle(self):
        def discovered(path):
            _, data = self.expect(207, "PROPFIND", path, Depth="0")
            return [f"<{e.text}>" for e in ET.fromstring(data).findall(f".//{DAV}locktoken/{DAV}href")]

        self.expect(201, "MKCOL", "/dst")
        self.expect(201, "MKCOL", "/next")
        self.expect(201, "PUT", "/file", b"source")
        source = self.lock("/file")
        dest = self.lock("/dst", "infinity")
        other = self.lock("/next", "infinity")
        # A copy reads its locked source and inherits the destination collection's lock.
        self.expect(423, "COPY", "/file", Destination="/dst/copy")
        self.expect(201, "COPY", "/file", Destination="/dst/copy", If=f"</dst/> ({dest})")
        self.assertEqual(discovered("/dst/copy"), [dest])
        self.assertEqual(discovered("/file"), [source])
        # A move changes both sides. The source lock never follows the resource.
        for field in (f"({source})", f"</dst/> ({dest})"):
            self.expect(423, "MOVE", "/file", Destination="/dst/moved", If=field)
        self.expect(201, "MOVE", "/file", Destination="/dst/moved",
                    If=f"</file> ({source}) </dst/> ({dest})")
        self.assertEqual(discovered("/dst/moved"), [dest])
        self.expect(201, "PUT", "/file", b"recreated")
        self.assertEqual(discovered("/file"), [])
        self.expect(201, "MOVE", "/dst/moved", Destination="/next/file",
                    If=f"</dst/> ({dest}) </next/> ({other})")
        self.assertEqual(discovered("/next/file"), [other])
        self.expect(201, "MOVE", "/next/file", Destination="/free", If=f"({other})")
        self.assertEqual(discovered("/free"), [])
        self.expect(204, "DELETE", "/dst", If=f"({dest})")
        self.expect(201, "MKCOL", "/dst")
        self.assertEqual(discovered("/dst/"), [])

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


class DiskLocks(Locks):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.arguments = [root.name]
        super().setUp()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
