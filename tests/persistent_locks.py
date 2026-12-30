"""HTTP restart contracts for disposable disk roots."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET

from digest_client import Digest
from files import Server
from locks import EXCLUSIVE
from loopback import DAV, TIMEOUT
from prop_client import CUSTOM, QUERY, SET, serve


AUTH = {"BLOOD_DAV_AUTH": "one:temporary-a\ntwo:temporary-b"}
MAPPED = {**AUTH, "BLOOD_DAV_USER_ROOTS": "one:first:rw\ntwo:second:rw"}
FLAG = "--persist-locks"


class Persistent(Server):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / ".blood-dav" / "locks.v1"

    @contextmanager
    def running(self, env=None, persist=True):
        with serve(self.root, *([FLAG] if persist else []), environment=env) as self.port:
            yield

    def refused(self, env=None, persist=True):
        args = [sys.argv[1], self.root, "--port", "0"]
        if persist:
            args.append(FLAG)
        result = subprocess.run(args, env={"PATH": "/usr/bin:/bin", **(env or {})},
                                capture_output=True, timeout=TIMEOUT)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"--persist-locks", result.stderr)
        self.assertNotIn(b"temporary-", result.stderr)
        self.assertNotIn(b"urn:uuid:", result.stderr)

    def accounts(self):
        return [Digest(self.expect(401, "OPTIONS", "*")[0]["WWW-Authenticate"], pair)
                for pair in AUTH["BLOOD_DAV_AUTH"].splitlines()]

    def lock(self, path, code=201, *, shared=False, seconds=60, **headers):
        xml = EXCLUSIVE.replace(b"exclusive", b"shared") if shared else EXCLUSIVE
        xml = xml.replace(b"editor", b'<e:name xmlns:e="urn:example">A &amp; B</e:name>')
        h, _ = self.expect(code, "LOCK", path, xml, Timeout=f"Second-{seconds}", **headers)
        return h["Lock-Token"]

    def discover(self, path, **headers):
        body = b'<propfind xmlns="DAV:"><prop><lockdiscovery/></prop></propfind>'
        _, xml = self.expect(207, "PROPFIND", path, body, Depth="0", **headers)
        return {e.findtext(f"{DAV}locktoken/{DAV}href"): e
                for e in ET.fromstring(xml).iter(DAV + "activelock")}

    def test_off_by_default_and_recovery_after_lost_token(self):
        with self.running(persist=False):
            token = self.lock("/draft")
        self.assertFalse(self.state.exists())
        with self.running():
            self.expect(412, "LOCK", "/draft", If=f"({token})")
            fresh = self.lock("/draft", 200)
            self.assertNotEqual(fresh, token)
            self.expect(204, "PUT", "/draft", b"edit", If=f"({fresh})")
        self.refused(persist=False)
        with self.running():
            self.expect(204, "UNLOCK", "/draft", **{"Lock-Token": fresh})
        with self.running(persist=False):
            self.expect(204, "PUT", "/draft", b"done")

    def test_refresh_owner_depth_and_scope_survive(self):
        with self.running(AUTH):
            one, two = self.accounts()
            self.expect(201, "MKCOL", "/a%20b", Authorization=one)
            self.expect(201, "PUT", "/a%20b/doc", b"v1", Authorization=one)
            token = self.lock("/a%20b", 200, Authorization=one, Depth="infinity")
        with self.running(AUTH):
            one, two = self.accounts()
            active = self.discover("/a%20b/doc", Authorization=one)[token[1:-1]]
            self.assertEqual(active.findtext(f"{DAV}lockroot/{DAV}href"), "/a%20b/")
            self.assertEqual(active.findtext(f"{DAV}depth"), "infinity")
            self.assertEqual(active.findtext(f"{DAV}owner/{{urn:example}}name"), "A & B")
            self.assertIsNotNone(active.find(f"{DAV}lockscope/{DAV}exclusive"))
            self.expect(423, "PUT", "/a%20b/doc", b"blocked", Authorization=two, If=f"({token})")
            self.expect(403, "LOCK", "/a%20b", Authorization=two, If=f"({token})")
            self.expect(403, "UNLOCK", "/a%20b", Authorization=two, **{"Lock-Token": token})
            self.expect(200, "LOCK", "/a%20b", Authorization=one, If=f"({token})", Timeout="Second-600")
            self.expect(204, "PUT", "/a%20b/doc", b"edit", If=f"({token})", Authorization=one)
        with self.running(AUTH):
            one, two = self.accounts()
            active = self.discover("/a%20b", Authorization=one)[token[1:-1]]
            self.assertGreater(int(active.findtext(DAV + "timeout").split("-")[1]), 60)
            self.expect(204, "UNLOCK", "/a%20b", Authorization=one, **{"Lock-Token": token})
        with self.running(AUTH):
            one, two = self.accounts()
            self.assertFalse(self.discover("/a%20b/doc", Authorization=two))
            self.expect(204, "PUT", "/a%20b/doc", b"ok", Authorization=two)

    def test_shared_locks_and_expiration(self):
        with self.running(AUTH):
            one, two = self.accounts()
            first = self.lock("/file", shared=True, Depth="0", Authorization=one)
            second = self.lock("/file", 200, shared=True, Depth="0", Authorization=two)
        with self.running(AUTH):
            one, two = self.accounts()
            locks = self.discover("/file", Authorization=one)
            self.assertEqual(set(locks), {first[1:-1], second[1:-1]})
            for lock in locks.values():
                self.assertIsNotNone(lock.find(f"{DAV}lockscope/{DAV}shared"))
                self.assertEqual(lock.findtext(DAV + "depth"), "0")
            self.expect(204, "PUT", "/file", b"one", If=f"({first})", Authorization=one)
            self.expect(204, "PUT", "/file", b"two", If=f"({second})", Authorization=two)
            self.expect(200, "LOCK", "/file", If=f"({first})", Authorization=one, Timeout="Second-1")
        time.sleep(1.1)
        with self.running(AUTH):
            one, two = self.accounts()
            self.assertEqual(set(self.discover("/file", Authorization=one)), {second[1:-1]})
            self.expect(412, "LOCK", "/file", Authorization=one, If=f"({first})")
            self.expect(204, "UNLOCK", "/file", Authorization=two, **{"Lock-Token": second})

    def test_per_user_roots_and_reassignment(self):
        for name in ("first", "second"):
            (self.root / name).mkdir()
        with self.running(MAPPED):
            one, two = self.accounts()
            first = self.lock("/note", Authorization=one)
            second = self.lock("/note", Authorization=two)
        self.refused({**AUTH, "BLOOD_DAV_USER_ROOTS": "two:first:rw\none:second:rw"})
        with self.running(MAPPED):
            one, two = self.accounts()
            self.assertEqual(set(self.discover("/note", Authorization=one)), {first[1:-1]})
            self.assertEqual(set(self.discover("/note", Authorization=two)), {second[1:-1]})
            self.expect(423, "PUT", "/note", b"x", Authorization=one)
            self.expect(412, "PUT", "/note", b"x", Authorization=two, If=f"({first})")
            self.expect(200, "LOCK", "/note", If=f"({first})", Authorization=one, Timeout="Second-1")
            self.expect(204, "UNLOCK", "/note", Authorization=two, **{"Lock-Token": second})
        time.sleep(1.1)
        with self.running(MAPPED):
            for user in self.accounts():
                self.assertFalse(self.discover("/note", Authorization=user))
                self.expect(204, "PUT", "/note", b"ok", Authorization=user)

    def test_tree_changes_and_recreated_names(self):
        with self.running():
            self.expect(201, "MKCOL", "/folder")
            child = self.lock("/folder/child")
            moved = self.lock("/from")
            replaced = self.lock("/into")
            retained = self.lock("/stay")
        with self.running():
            self.expect(204, "DELETE", "/folder", If=f"</folder/child> ({child})")
            self.expect(201, "MKCOL", "/folder")
            self.expect(201, "PUT", "/folder/child", b"new")
            self.expect(204, "MOVE", "/from", Destination="/into",
                        If=f"</from> ({moved}) </into> ({replaced})")
            self.expect(201, "PUT", "/from", b"new")
            overwritten = self.lock("/copy")
            self.expect(204, "COPY", "/stay", Destination="/copy", If=f"</copy> ({overwritten})")
        with self.running():
            for path in ("/folder/child", "/from", "/into", "/copy"):
                self.assertFalse(self.discover(path))
                self.expect(204, "PUT", path, b"fresh")
            self.assertEqual(set(self.discover("/stay")), {retained[1:-1]})

    def test_lock_staging_failure_rolls_back_properties_before_restart(self):
        for method in ("DELETE", "MOVE", "COPY"):
            with self.subTest(method=method):
                path = "/" + method.lower()
                with self.running():
                    self.expect(201, "PUT", path, b"original")
                    self.expect(207, "PROPPATCH", path, SET.encode())
                    token = self.lock(path, code=200)
                    headers = {"If": f"({token})"}
                    if method != "DELETE":
                        self.expect(201, "PUT", "/source", b"replacement")
                        headers = {"Destination": path, "If": f"<{path}> ({token})"}
                    # The lock journal cannot be staged after the property
                    # journal has been written. No file may have moved yet.
                    pending = self.state.with_name("locks.pending")
                    pending.mkdir()
                    self.expect(507, method, path if method == "DELETE" else "/source", **headers)
                    self.expect(503, "GET", path)
                    for name in ("properties.pending", "properties.before", "properties.committed"):
                        self.assertFalse(self.state.with_name(name).exists())
                self.refused()
                pending.rmdir()
                with self.running():
                    self.assertEqual(self.expect(200, "GET", path)[1], b"original")
                    xml = self.expect(207, "PROPFIND", path, QUERY.encode(), Depth="0")[1]
                    self.assertEqual(ET.fromstring(xml).find(".//" + CUSTOM).text, "A & B ")
                    self.assertEqual(set(self.discover(path)), {token[1:-1]})
                    self.expect(423, "PUT", path, b"blocked")
                    self.expect(204, "DELETE", path, If=f"({token})")
                    if method != "DELETE":
                        self.assertEqual(self.expect(200, "GET", "/source")[1], b"replacement")
                        self.expect(204, "DELETE", "/source")

    def test_unreadable_or_wrong_state_and_failed_save(self):
        with self.running():
            token = self.lock("/file")
            original = self.state.read_bytes()
            self.assertEqual(self.state.stat().st_mode & 0o077, 0)
            self.state.rename(self.state.with_suffix(".saved"))
            self.state.mkdir()
            self.expect(507, "UNLOCK", "/file", **{"Lock-Token": token})
            self.expect(423, "PUT", "/file", b"blocked")
            self.expect(507, "LOCK", "/absent", EXCLUSIVE)
            self.expect(404, "GET", "/absent")
        self.refused()
        self.state.rmdir()
        self.state.write_bytes(original[:-1])
        self.refused()
        self.state.unlink()
        self.state.symlink_to("locks.saved")
        self.refused()
        self.state.unlink()
        self.state.with_suffix(".saved").rename(self.state)
        self.refused(AUTH)
        with self.running():
            self.assertEqual(set(self.discover("/file")), {token[1:-1]})


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1], verbosity=2)
