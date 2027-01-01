"""Local checks for the release gates. No network or publication."""
from pathlib import Path
import hashlib
import io
import tarfile
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import preview


class Preview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        mocked = patch.object(preview, "ROOT", self.root)
        mocked.start()
        self.addCleanup(mocked.stop)
        for name, lines in preview.pins("0.7.0").items():
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_text("\n".join(lines) + "\n")

    def test_bumps_only_active_versions(self):
        path = self.root / "README.md"
        path.write_text("Benchmark v0.7.0\n" + path.read_text())
        for version in ("0.7.1", "0.8.0"):
            preview.versions(version)
            self.assertEqual(preview.versions(), version)
            self.assertIn("Benchmark v0.7.0", path.read_text())
        for version in ("0.8.0", "0.8.2", "1.0.0"):
            with self.assertRaises(ValueError):
                preview.versions(version)

    def test_stale_pin_stops_before_writing(self):
        (self.root / "main.blood").write_text("stale")
        with self.assertRaises(ValueError):
            preview.versions("0.7.1")
        self.assertEqual(preview.project_version(self.root), "0.7.0")

    def test_manifest_covers_exactly_three_archives(self):
        paths = [self.root / f"blood-dav-v0.7.0-{target}.tar.gz" for target in preview.TARGETS]
        for path in paths:
            path.write_bytes(b"test")
        manifest = self.root / "SHA256SUMS"
        manifest.write_text("".join(f"{preview.digest(p)}  {p.name}\n" for p in paths))
        self.assertEqual(preview.verified_assets(self.root, "v0.7.0"), [*paths, manifest])
        paths[0].write_bytes(b"changed")
        with self.assertRaises(ValueError):
            preview.verified_assets(self.root, "v0.7.0")

    def test_action_pins_follow_verified_archives(self):
        folder = self.root
        lines = []
        for target in preview.TARGETS:
            archive = folder / f"blood-dav-v0.7.0-{target}.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                entry = tarfile.TarInfo(f"blood-dav-v0.7.0-{target}/blood-dav")
                entry.size = len(target)
                bundle.addfile(entry, io.BytesIO(target.encode()))
            lines.append(f"{preview.digest(archive)}  {archive.name}\n")
        (folder / "SHA256SUMS").write_text("".join(lines))

        assets = preview.verified_assets(folder, "v0.7.0")
        data = json.loads(preview.action_pins("v0.7.0", assets))
        self.assertEqual(data["version"], "v0.7.0")
        self.assertEqual(set(data["archives"]), set(preview.TARGETS))
        for target in preview.TARGETS:
            self.assertEqual(data["binaries"][target], hashlib.sha256(target.encode()).hexdigest())

    def test_pin_commit_only_changes_generated_file(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

        git("init", "-q")
        git("config", "user.name", "Fixture")
        git("config", "user.email", "fixture@example.invalid")
        git("config", "commit.gpgsign", "false")
        git("add", ".")
        git("commit", "-qm", "source")
        source = git("rev-parse", "HEAD")
        pinned = preview.release_commit(source, "v0.7.0", "pins")
        self.assertEqual(git("rev-parse", pinned + "^"), source)
        self.assertEqual(git("show", pinned + ":action/pins.json"), "pins")
        self.assertEqual(git("status", "--porcelain"), "")
        self.assertEqual(git("rev-parse", "HEAD"), source)

    def test_reject_unverified_draft(self):
        path = self.root / "README.md"
        asset = dict(name=path.name, digest="sha256:" + preview.digest(path))
        draft = dict(draft=True, prerelease=False, target_commitish="pin", assets=[asset])
        preview.verify_upload(draft, "pin", [path])
        for edit in (dict(prerelease=True), dict(draft=False), dict(target_commitish="other"),
                     dict(assets=[]), dict(assets=[dict(asset, digest="changed")])):
            with self.assertRaises(ValueError):
                preview.verify_upload(draft | edit, "pin", [path])

    def test_marketplace_requires_source_and_latest_label(self):
        listing = b'<span>v0.7.2</span> <span>Latest</span><a href="/blood-labs/blood-dav">View source code</a>'
        with patch.object(preview, "urlopen", return_value=io.BytesIO(listing)), patch("builtins.print"):
            preview.marketplace("v0.7.2")
        for page in (listing.replace(b"blood-labs", b"other"), listing.replace(b"Latest", b"Old"),
                     b'<script>v0.7.2</script>' + listing.replace(b"v0.7.2", b"v0.7.1") + b"v0.7.2"):
            with patch.object(preview, "urlopen", return_value=io.BytesIO(page)), self.assertRaises(SystemExit):
                preview.marketplace("v0.7.2")
        with patch.object(preview, "urlopen", side_effect=preview.URLError("404")), self.assertRaises(SystemExit):
            preview.marketplace("v0.7.2")

    def test_marketplace_handoff_matches_published_tag(self):
        with patch("builtins.print") as log:
            preview.marketplace_step("v0.7.3")
        output = str(log.call_args_list)
        self.assertIn("blood-labs/blood-dav/releases/edit/v0.7.3", output)
        self.assertIn("preview.py marketplace v0.7.3", output)

    def test_source_gates(self):
        for replies in (["dirty"], ["", "moved"], ["", "head", "other"], ["", "head", "head", "tag"]):
            with patch.object(preview, "output", side_effect=replies), self.assertRaises(ValueError):
                preview.check_source("head", "v0.7.0")


if __name__ == "__main__":
    unittest.main()
