import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evidence_link_audit import audit_repository, capture_repository


class NearbyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "a.txt"
        self.src.write_bytes(b"header\r\nx\r\ny\r\n")
        self.manifest = capture_repository(self.root, {
            "evidence": [{"id": "sample", "path": "a.txt", "start": 2, "end": 3}]
        })

    def check(self, radius):
        return audit_repository(self.root, self.manifest, nearby=radius)["evidence"][0]

    def test_opt_in_and_unchanged(self):
        self.assertNotIn("nearby_matches", self.check(3))
        self.src.write_bytes(b"x\ny\n")
        self.assertNotIn("nearby_matches", self.check(0))
        match = self.check(1)
        self.assertEqual(match["issues"], ["invalid_line_range"])
        self.assertEqual(match["nearby_matches"], [{"start": 1, "end": 2}])
        self.assertFalse(match["valid"])

    def test_ambiguous_and_radius(self):
        self.src.write_bytes(b"x\ny\nx\ny\nx\ny\n")
        self.assertEqual(self.check(1)["nearby_matches"],
                         [{"start": 1, "end": 2}, {"start": 3, "end": 4}])
        self.assertEqual(len(self.check(3)["nearby_matches"]), 3)
        self.assertEqual(self.check(3)["issues"], ["content_changed"])

    def test_no_matching_window_or_missing_file(self):
        self.src.write_bytes(b"header\nx\nY")
        self.assertEqual(self.check(3)["nearby_matches"], [])
        self.src.unlink()
        self.assertNotIn("nearby_matches", self.check(3))

    def test_invalid_radius(self):
        for n in (True, 1.5, -1, 1001):
            with self.assertRaises(ValueError):
                self.check(n)

    def test_cli_suggests_without_refresh(self):
        self.src.write_bytes(b"added\nheader\nx\ny")
        path = self.root / "manifest.json"
        original = json.dumps(self.manifest)
        path.write_text(original, encoding="utf8")
        for mode, radius, status in [("--check", 1, 1), ("--capture", 1, 2), ("--check", 0, 2)]:
            run = subprocess.run(
                [sys.executable, "-m", "evidence_link_audit", "--repo", str(self.root),
                 "--evidence", str(path), mode, "--nearby", str(radius)],
                text=True, capture_output=True,
            )
            self.assertEqual(run.returncode, status, run.stderr)
            if status == 1:
                self.assertEqual(json.loads(run.stdout)["evidence"][0]["nearby_matches"],
                                 [{"start": 3, "end": 4}])
            self.assertEqual(path.read_text(encoding="utf8"), original)
