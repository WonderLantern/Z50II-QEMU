# SPDX-License-Identifier: GPL-2.0-or-later
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import eg_patch_check

STOCK = b"\x01\x00stock EG fixture"


class TestEgPatchCheck(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.override = root / "private-input.bi"
        self.identity = root / "identity.json"
        self.identity.write_text(json.dumps({"fixed_modules": {"eg": {
            "size": len(STOCK),
            "sha256": hashlib.sha256(STOCK).hexdigest(),
        }}}), encoding="utf-8")

    def check(self, override):
        return eg_patch_check.check_eg_patch(override, identity=self.identity)

    def test_default_stock_summary_uses_c103_size(self):
        self.assertEqual(eg_patch_check.check_eg_patch(None),
                         "EG: stock (80,017,781 B expected; no override)")

    def test_exact_stock_bytes(self):
        self.override.write_bytes(STOCK)
        self.assertIn("EG: stock", self.check(self.override))
        self.assertIn("SHA-256 matches C1.03", self.check(self.override))

    def test_same_size_changed_bytes(self):
        self.override.write_bytes(STOCK[:-1] + b"X")
        summary = self.check(self.override)
        self.assertIn("EG: patched", summary)
        self.assertIn("SHA-256 differs", summary)
        self.assertNotIn(str(self.override), summary)
        self.assertNotIn(hashlib.sha256(self.override.read_bytes()).hexdigest(), summary)

    def test_missing_and_directory(self):
        with self.assertRaisesRegex(ValueError, "does not exist") as error:
            self.check(self.override)
        self.assertNotIn(self.override.name, str(error.exception))
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.check(self.override.parent)

    def test_wrong_size(self):
        for contents in (b"", STOCK[:-1], STOCK + b"X"):
            with self.subTest(size=len(contents)):
                self.override.write_bytes(contents)
                with self.assertRaisesRegex(ValueError, r"size .* expected"):
                    self.check(self.override)

    def test_exact_size_zeroed(self):
        self.override.write_bytes(bytes(len(STOCK)))
        with self.assertRaisesRegex(ValueError, "all zero"):
            self.check(self.override)

    def test_cli_reports_invalid_override(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            eg_patch_check.main(["--eg-patch", str(self.override)])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("does not exist", stderr.getvalue())
        self.assertNotIn(self.override.name, stderr.getvalue())

    def test_cli_reports_default_stock(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(eg_patch_check.main([]), 0)
        self.assertIn("EG: stock (80,017,781 B", stdout.getvalue())



if __name__ == "__main__":
    unittest.main()
