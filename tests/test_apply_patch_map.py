# SPDX-License-Identifier: GPL-2.0-or-later
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools" / "apply_patch_map.py"
BASE = bytes.fromhex("0001020304050607")
EXPECTED = bytes.fromhex("00a1020304efee07")


class TestApplyPatchMap(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = self.root / "input.bin"
        self.base.write_bytes(BASE)
        self.patch_map = self.root / "patch.json"
        self.output = self.root / "output.bin"
        self.report = self.root / "report.json"
        self.spec = {
            "base_size": len(BASE),
            "base_sha256": hashlib.sha256(BASE).hexdigest().upper(),
            "expected_out_sha256": hashlib.sha256(EXPECTED).hexdigest(),
            "hunks": [
                {"name": "later", "offset": "0x5", "expect_hex": "0506", "write_hex": "EFEE"},
                {"name": "earlier", "offset": 1, "expect_hex": "0102", "write_hex": "a102"},
            ],
        }

    def run_tool(self, *args, output=True):
        self.patch_map.write_text(json.dumps(self.spec), encoding="utf-8")
        command = [sys.executable, str(TOOL), "--base", str(self.base),
                   "--patch-map", str(self.patch_map)]
        if output:
            command.extend(["--output", str(self.output)])
        return subprocess.run([*command, *map(str, args)], capture_output=True, text=True)

    def assert_failed(self, result, message):
        self.assertNotEqual(result.returncode, 0, result)
        self.assertIn(message, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.base.read_bytes(), BASE)
        self.assertFalse(self.report.exists())
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def read_report(self):
        return json.loads(self.report.read_text(encoding="utf-8"))

    def test_apply_checks_hashes_and_reports_actual_changed_bytes(self):
        self.output.write_bytes(b"prior output")
        result = self.run_tool("--json-out", self.report)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_bytes(), EXPECTED)
        self.assertEqual(self.base.read_bytes(), BASE)
        self.assertEqual(self.read_report(), {
            "base_sha256": hashlib.sha256(BASE).hexdigest(),
            "output_sha256": hashlib.sha256(EXPECTED).hexdigest(),
            "hunk_count": 2,
            "bytes_changed": 3,
            "status": "applied",
        })
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_verify_only_checks_result_without_writing_image(self):
        result = self.run_tool("--verify-only", "--json-out", self.report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(self.read_report()["status"], "verified")
        self.assertEqual(self.read_report()["output_sha256"], hashlib.sha256(EXPECTED).hexdigest())
        self.assertEqual(self.base.read_bytes(), BASE)

        result = self.run_tool("--verify-only", output=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.output.exists())

    def test_expect_mismatch_preserves_existing_output(self):
        self.output.write_bytes(b"prior output")
        self.spec["hunks"][0]["expect_hex"] = "0500"
        result = self.run_tool("--json-out", self.report)
        self.assert_failed(result, "expect_hex mismatch")
        self.assertEqual(self.output.read_bytes(), b"prior output")

    def test_out_of_bounds(self):
        self.spec["hunks"][0]["offset"] = 7
        self.assert_failed(self.run_tool(), "out of bounds")
        self.assertFalse(self.output.exists())

    def test_overlapping_hunks(self):
        self.spec["hunks"][0]["offset"] = "0x2"
        self.assert_failed(self.run_tool(), "overlapping")
        self.assertFalse(self.output.exists())

    def test_adjacent_hunks_can_end_at_exact_image_size_without_hash_fields(self):
        self.spec = {
            "base_size": len(BASE),
            "hunks": [
                {"offset": "0X7", "expect_hex": "07", "write_hex": "a0"},
                {"offset": 6, "expect_hex": "06", "write_hex": "b0"},
            ],
        }
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.output.read_bytes(), BASE[:6] + b"\xb0\xa0")

    def test_base_size_and_digests(self):
        for key, value in (
            ("base_size", len(BASE) + 1),
            ("base_sha256", "0" * 64),
            ("expected_out_sha256", "0" * 64),
        ):
            with self.subTest(key=key):
                original = self.spec[key]
                self.spec[key] = value
                args = ["--verify-only"] if key == "expected_out_sha256" else []
                self.assert_failed(self.run_tool(*args), f"{key} mismatch")
                self.assertFalse(self.output.exists())
                self.spec[key] = original

    def test_bad_hunk_fields(self):
        for key, value, message in (
            ("offset", True, ".offset"),
            ("offset", -1, ".offset"),
            ("offset", "12", ".offset"),
            ("expect_hex", "", ".expect_hex"),
            ("expect_hex", "0x05", ".expect_hex"),
            ("write_hex", "abc", ".write_hex"),
            ("write_hex", "00", "equal lengths"),
        ):
            with self.subTest(key=key, value=value):
                hunk = self.spec["hunks"][0]
                original = hunk[key]
                hunk[key] = value
                self.assert_failed(self.run_tool(), message)
                self.assertFalse(self.output.exists())
                hunk[key] = original

    def test_refuses_source_as_output_or_report(self):
        self.assert_failed(self.run_tool("--output", self.base, output=False), "aliases")
        self.assert_failed(self.run_tool("--verify-only", "--json-out", self.base), "aliases")
        self.assertFalse(self.output.exists())

    def test_refuses_hard_link_to_source(self):
        try:
            os.link(self.base, self.output)
        except OSError as error:
            self.skipTest(f"temporary filesystem lacks hard links: {error}")
        self.assert_failed(self.run_tool(), "aliases")
        self.assertTrue(self.output.samefile(self.base))

    def test_refuses_symlink_to_source(self):
        try:
            self.output.symlink_to(self.base)
        except OSError as error:
            self.skipTest(f"temporary filesystem lacks symlink support: {error}")
        self.assert_failed(self.run_tool(), "aliases")
        self.assertTrue(self.output.is_symlink())

    def test_refuses_same_path_for_image_and_report(self):
        self.assert_failed(self.run_tool("--json-out", self.output), "aliases")
        self.assertFalse(self.output.exists())

    def test_failed_atomic_replace_cleans_temp_file(self):
        self.output.mkdir()
        result = self.run_tool("--json-out", self.report)
        self.assert_failed(result, "apply_patch_map:")
        self.assertTrue(self.output.is_dir())
        self.assertEqual(list(self.output.iterdir()), [])

    def test_eg_metadata_checks_size_and_reports_digest_difference(self):
        config = self.root / "eg-config.json"
        eg = {"size": len(BASE), "sha256": hashlib.sha256(BASE).hexdigest()}
        config.write_text(json.dumps({"fixed_modules": {"eg": eg}}), encoding="utf-8")

        result = self.run_tool("--verify-only", "--check-eg-config", config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("EG: patched", result.stdout)
        self.assertFalse(self.output.exists())

        eg["size"] += 1
        config.write_text(json.dumps({"fixed_modules": {"eg": eg}}), encoding="utf-8")
        self.assert_failed(self.run_tool("--check-eg-config", config), "EG output size")
        self.assertFalse(self.output.exists())

    def test_apply_requires_output(self):
        self.assert_failed(self.run_tool(output=False), "--output is required")


if __name__ == "__main__":
    unittest.main()
