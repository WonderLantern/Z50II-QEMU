#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/check_snor_capture_resources.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_snor_capture_resources as snor_audit


class TestCheckSnorCaptureResources(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="snor-audit-test-")
        self.addCleanup(self._tmpdir.cleanup)
        self.root = Path(self._tmpdir.name)

    def _write_image(self, name: str, data: bytes) -> Path:
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_valid_multi_record_synthetic_scan(self) -> None:
        payload_12 = b"\x01\x02\x00\x00\x03\x04\x05\x06"
        payload_5f = b"\x11\x22\x33\x44" * 4
        payload_63 = b"\x00\x00\xaa\xbb\xcc\xdd\x00\x00"
        image = (
            snor_audit.pack_record(0x12, payload_12, version_flags=0x00000001)
            + b"\xff" * 16
            + snor_audit.pack_record(0x5F, payload_5f, version_flags=0x00000004)
            + snor_audit.pack_record(0x63, payload_63, version_flags=0x00000007)
            + snor_audit.ENDM_MARKER
            + b"\xff" * 12
        )
        snor_path = self._write_image("valid_multi.snor", image)

        report = snor_audit.audit_snor_file(snor_path)
        self.assertTrue(report["pass"])
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["record_count"], 3)
        self.assertEqual(len(report["endm_offsets"]), 1)

        rec_by_id = {rec["record_id"]: rec for rec in report["records"]}
        self.assertEqual(set(rec_by_id.keys()), {"0x12", "0x5f", "0x63"})

        rec_12 = rec_by_id["0x12"]
        self.assertEqual(rec_12["offset"], 0)
        self.assertEqual(rec_12["length"], len(payload_12))
        self.assertEqual(rec_12["nonzero_bytes"], 6)
        self.assertAlmostEqual(rec_12["nonzero_ratio"], 0.75, places=6)
        self.assertEqual(
            rec_12["sha256_prefix"],
            hashlib.sha256(payload_12).hexdigest()[:16],
        )

        rec_63 = rec_by_id["0x63"]
        self.assertEqual(rec_63["nonzero_bytes"], 4)
        self.assertAlmostEqual(rec_63["nonzero_ratio"], 0.5, places=6)
        self.assertEqual(
            rec_63["sha256_prefix"],
            hashlib.sha256(payload_63).hexdigest()[:16],
        )

    def test_highlight_key_records_4d_5f_63(self) -> None:
        image = (
            snor_audit.pack_record(0x4D, bytes(8))
            + snor_audit.pack_record(0x5F, b"\x55" * 12)
            + snor_audit.pack_record(0x63, b"\x00\x60\x01\x00")
            + snor_audit.pack_record(0x4D, b"\x00\x00\x00\x01")
        )
        snor_path = self._write_image("key_records.snor", image)

        report = snor_audit.audit_snor_file(snor_path)
        self.assertTrue(report["pass"])

        highlighted = report["highlighted_records"]
        self.assertTrue(highlighted["0x4d"]["present"])
        self.assertEqual(highlighted["0x4d"]["role"], "saved_error")
        self.assertEqual(highlighted["0x4d"]["count"], 2)
        self.assertEqual(highlighted["0x4d"]["nonzero_count"], 1)
        self.assertFalse(highlighted["0x4d"]["all_zero"])

        self.assertTrue(highlighted["0x5f"]["present"])
        self.assertEqual(highlighted["0x5f"]["role"], "upper_unit_still_table")
        self.assertEqual(highlighted["0x5f"]["nonzero_count"], 1)

        self.assertTrue(highlighted["0x63"]["present"])
        self.assertEqual(highlighted["0x63"]["role"], "capture_timing_resources")
        self.assertEqual(highlighted["0x63"]["nonzero_count"], 1)

    def test_require_ids_passes_when_present_and_nonzero(self) -> None:
        image = (
            snor_audit.pack_record(0x5F, b"\x10\x20\x30\x40")
            + snor_audit.pack_record(0x63, b"\x01\x00\x00\x00")
            + snor_audit.ENDM_MARKER
        )
        snor_path = self._write_image("require_ok.snor", image)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(["--snor", str(snor_path), "--require-ids", "0x5f,0x63"])

        self.assertEqual(rc, 0)
        self.assertIn("[PASS]", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

    def test_require_ids_rejects_all_zero_payload(self) -> None:
        image = (
            snor_audit.pack_record(0x5F, bytes(32))
            + snor_audit.pack_record(0x63, b"\xde\xad\xbe\xef")
        )
        snor_path = self._write_image("all_zero_5f.snor", image)

        report = snor_audit.audit_snor_file(snor_path, require_ids=[0x5F, 0x63])
        self.assertFalse(report["pass"])
        self.assertEqual(report["verdict"], "FAIL")
        self.assertEqual(report["all_zero_required_ids"], ["0x5f"])
        self.assertEqual(report["missing_required_ids"], [])

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(["--snor", str(snor_path), "--require-ids", "0x5f,0x63"])
        self.assertEqual(rc, 1)
        self.assertIn("0x5f", stderr.getvalue())
        self.assertIn("all-zero", stderr.getvalue())

    def test_require_ids_rejects_missing_record(self) -> None:
        image = snor_audit.pack_record(0x5F, b"\x01\x02\x03\x04")
        snor_path = self._write_image("missing_63.snor", image)

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(["--snor", str(snor_path), "--require-ids", "0x5f,0x63"])

        self.assertEqual(rc, 1)
        self.assertIn("[FAIL]", stdout.getvalue())
        self.assertIn("0x63", stderr.getvalue())
        self.assertIn("missing", stderr.getvalue())

    def test_truncated_payload_rejected(self) -> None:
        # Header declares 64-byte payload, but only 12 bytes follow.
        truncated = struct.pack("<IIII", 0x63, 4, 64, 0) + b"\xaa" * 12
        snor_path = self._write_image("truncated_payload.snor", truncated)

        report = snor_audit.audit_snor_file(snor_path)
        self.assertFalse(report["pass"])
        self.assertEqual(len(report["structural_errors"]), 1)
        self.assertIn("truncated record 0x63", report["structural_errors"][0])

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(["--snor", str(snor_path)])
        self.assertEqual(rc, 1)

    def test_truncated_header_and_corrupt_bytes_rejected(self) -> None:
        # Case A: truncated header (< 16 bytes, non-erased, non-zero).
        short_path = self._write_image("short_hdr.snor", b"\x4d\x00\x00\x00\x04\x00")
        short_report = snor_audit.audit_snor_file(short_path)
        self.assertFalse(short_report["pass"])
        self.assertIn("truncated record header", short_report["structural_errors"][0])

        # Case B: corrupt record_id exceeding valid range.
        corrupt_data = struct.pack("<IIII", 0x12345678, 0, 4, 0) + b"\x01\x02\x03\x04"
        corrupt_path = self._write_image("corrupt_id.snor", corrupt_data)
        corrupt_report = snor_audit.audit_snor_file(corrupt_path)
        self.assertFalse(corrupt_report["pass"])
        self.assertIn("corrupt record header", corrupt_report["structural_errors"][0])

    def test_empty_image_handling(self) -> None:
        empty_path = self._write_image("empty.snor", b"")

        # Without --require-ids, empty image scans cleanly with 0 records.
        report_no_req = snor_audit.audit_snor_file(empty_path)
        self.assertTrue(report_no_req["pass"])
        self.assertEqual(report_no_req["image_size"], 0)
        self.assertEqual(report_no_req["record_count"], 0)

        # With --require-ids, empty image fails due to missing required records.
        report_with_req = snor_audit.audit_snor_file(empty_path, require_ids=[0x5F, 0x63])
        self.assertFalse(report_with_req["pass"])
        self.assertEqual(report_with_req["missing_required_ids"], ["0x5f", "0x63"])

    def test_json_and_markdown_export(self) -> None:
        image = (
            snor_audit.pack_record(0x4D, bytes(4))
            + snor_audit.pack_record(0x5F, b"\x01\x02\x03\x04")
            + snor_audit.pack_record(0x63, b"\xaa\xbb\xcc\xdd\x00\x00\x00\x00")
            + snor_audit.ENDM_MARKER
        )
        snor_path = self._write_image("export_case.snor", image)
        json_out = self.root / "reports" / "audit.json"
        md_out = self.root / "reports" / "audit.md"

        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(
                [
                    "--snor",
                    str(snor_path),
                    "--require-ids",
                    "0x5f,0x63",
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )

        self.assertEqual(rc, 0)
        self.assertTrue(json_out.is_file())
        self.assertTrue(md_out.is_file())

        payload = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], snor_audit.SCHEMA_VERSION)
        self.assertEqual(payload["snor_file"], "export_case.snor")
        self.assertEqual(payload["verdict"], "PASS")
        self.assertEqual(payload["record_count"], 3)
        self.assertNotIn(str(self.root), json_out.read_text(encoding="utf-8"))

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("# SNOR_USER Capture-Resource Structural Audit", md_text)
        self.assertIn("`0x4d`", md_text)
        self.assertIn("`0x5f`", md_text)
        self.assertIn("`0x63`", md_text)
        self.assertIn("**PASS**", md_text)
        self.assertNotIn(str(self.root), md_text)

    def test_missing_snor_file_and_invalid_require_ids(self) -> None:
        missing_path = self.root / "does_not_exist.snor"
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            rc = snor_audit.main(["--snor", str(missing_path)])
        self.assertEqual(rc, 1)
        self.assertIn("does not exist", stderr.getvalue())

        valid_path = self._write_image("minimal.snor", snor_audit.pack_record(0x5F, b"\x01"))
        stderr2 = io.StringIO()
        with contextlib.redirect_stderr(stderr2):
            rc2 = snor_audit.main(["--snor", str(valid_path), "--require-ids", "0x5f,not_a_num"])
        self.assertEqual(rc2, 1)
        self.assertIn("invalid record id", stderr2.getvalue())


if __name__ == "__main__":
    unittest.main()
