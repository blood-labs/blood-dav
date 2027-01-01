"""Local checks for the release gates. No network or publication."""
from pathlib import Path
import hashlib
import io
import tarfile
import json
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
        action = self.root / "action"
        action.mkdir()
        pins = action / "pins.json"
        pins.write_text('{"version":"v0.6.0"}')
        guide = action / "README.md"
        guide.write_text("setup/v0.6.0 setup-v0.6.0 server v0.6.0")

        def download(args, check):
            folder = Path(args[-1])
            lines = []
            for target in preview.TARGETS:
                archive = folder / f"blood-dav-v0.7.0-{target}.tar.gz"
                with tarfile.open(archive, "w:gz") as bundle:
                    entry = tarfile.TarInfo(f"blood-dav-v0.7.0-{target}/blood-dav")
                    entry.size = len(target)
                    bundle.addfile(entry, io.BytesIO(target.encode()))
                lines.append(f"{preview.digest(archive)}  {archive.name}\n")
            (folder / "SHA256SUMS").write_text("".join(lines))

        with patch.object(preview.sp, "run", side_effect=download):
            preview.pin_action()
        data = json.loads(pins.read_text())
        self.assertEqual(data["version"], "v0.7.0")
        self.assertEqual(set(data["archives"]), set(preview.TARGETS))
        for target in preview.TARGETS:
            self.assertEqual(data["binaries"][target], hashlib.sha256(target.encode()).hexdigest())
        self.assertEqual(guide.read_text(), "setup/v0.6.0 setup-v0.6.0 server v0.7.0")

    def test_source_gates(self):
        for replies in (["dirty"], ["", "moved"], ["", "head", "other"], ["", "head", "head", "tag"]):
            with patch.object(preview, "output", side_effect=replies), self.assertRaises(ValueError):
                preview.check_source("head", "v0.7.0")


if __name__ == "__main__":
    unittest.main()
