"""Local checks for the release gates. No network or publication."""
from pathlib import Path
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

    def test_source_gates(self):
        for replies in (["dirty"], ["", "moved"], ["", "head", "other"], ["", "head", "head", "tag"]):
            with patch.object(preview, "output", side_effect=replies), self.assertRaises(ValueError):
                preview.check_source("head", "v0.7.0")


if __name__ == "__main__":
    unittest.main()
