# SPDX-License-Identifier: GPL-2.0-or-later
"""Comprehensive unit tests for tools/m4_e2e_verify.py (pure stdlib, zero binaries)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
for _path in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import m4_capture_runner as capture_runner
import m4_e2e_verify as e2e
import nef_decode_bridge as decode_bridge


MOCK_DECODER_VALID_SRC = """\
import struct
import sys
from pathlib import Path

_, _inp, out_path = sys.argv
width, height = 5600, 3728
header = f"P5\\n{width} {height}\\n16383\\n".encode("ascii")
row = struct.pack(f">{width}H", *[(1000 + ((i * 7) % 12000)) for i in range(width)])
Path(out_path).write_bytes(header + row * height)
"""

MOCK_DECODER_BLACK_SRC = """\
import sys
from pathlib import Path

_, _inp, out_path = sys.argv
width, height = 5600, 3728
header = f"P5\\n{width} {height}\\n255\\n".encode("ascii")
Path(out_path).write_bytes(header + bytes(width * height))
"""


def _write_mock_decoder(directory: Path, name: str, source: str) -> str:
    script = directory / name
    script.write_text(source, encoding="utf-8")
    return f'"{sys.executable}" "{script}" "{{input}}" "{{output}}"'


def _no_decoders_probe(_decoder_cmd: str | None = None) -> dict:
    return {
        "tool": "nef_decode_bridge",
        "decoders": {
            "rawpy": {
                "available": False,
                "he_capable": False,
                "version": None,
                "libraw_version": None,
                "detail": "not installed",
            },
            "dcraw_emu": {"available": False, "path": None, "role": "nef_pixel_decoder"},
            "darktable-cli": {"available": False, "path": None, "role": "nef_pixel_decoder"},
            "exiftool": {"available": False, "path": None, "role": "metadata"},
            "pillow": {"available": False, "version": None},
            "decoder_cmd": {
                "configured": False,
                "available": False,
                "valid_template": False,
                "template": None,
                "executable": None,
                "resolved_executable": None,
                "detail": "not configured",
            },
        },
        "available_nef_decoders": [],
        "has_nef_pixel_decoder": False,
        "preferred_nef_decoder": None,
    }


def _stage_by_name(report: dict, name: str) -> dict:
    for stage in report["stages"]:
        if stage["name"] == name:
            return stage
    raise AssertionError(f"stage {name!r} not found in {[s['name'] for s in report['stages']]}")


class TestM4E2EVerify(unittest.TestCase):
    """11-case positive and negative test suite for the M4 5-stage DoD pipeline."""

    def test_01_dry_run_combo_pass_with_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t01-") as tmp:
            root = Path(tmp)
            out_dir = root / "run"
            json_out = root / "report.json"
            md_out = root / "report.md"

            rc = e2e.main(
                [
                    "--dry-run",
                    "--mode",
                    "combo",
                    "--out-dir",
                    str(out_dir),
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(json_out.is_file())
            self.assertTrue(md_out.is_file())

            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(report["M4_DOD_PASS"])
            self.assertEqual(report["verdict"], "M4_DOD_PASS")
            self.assertEqual(report["mode"], "combo")
            self.assertTrue(report["liveview_recovered"])
            self.assertTrue(report["dedup_ok"])
            self.assertEqual(report["jpg_count"], 3)
            self.assertEqual(report["nef_count"], 3)
            self.assertEqual(
                [s["name"] for s in report["stages"]],
                ["preflight", "combo3x3", "sd_export", "container_and_pixel_audit", "report"],
            )
            self.assertEqual(len(report["files"]), 6)

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("**VERDICT: M4_DOD_PASS**", md_text)
            self.assertIn("## Pipeline Stages", md_text)
            self.assertIn("## Captured Media Files", md_text)
            self.assertIn("DSC_0001.JPG", md_text)
            self.assertIn("DSC_0003.NEF", md_text)

    def test_02_dry_run_split_pass(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t02-") as tmp:
            root = Path(tmp)
            json_out = root / "split.json"

            rc = e2e.main(
                [
                    "--dry-run",
                    "--mode",
                    "split",
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 0)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(report["M4_DOD_PASS"])
            self.assertEqual(report["mode"], "split")
            self.assertEqual(
                [s["name"] for s in report["stages"]],
                [
                    "preflight",
                    "capture_jpg3",
                    "capture_nef3",
                    "sd_export",
                    "container_and_pixel_audit",
                    "report",
                ],
            )
            self.assertEqual(len(report["shots"]), 6)
            self.assertTrue(_stage_by_name(report, "capture_jpg3")["liveview_recovered"])
            self.assertTrue(_stage_by_name(report, "capture_nef3")["liveview_recovered"])

    def test_03_dry_run_mock_decoder_cmd_require_pixel_decode_pass(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t03-") as tmp:
            root = Path(tmp)
            json_out = root / "strict.json"
            decoder_cmd = _write_mock_decoder(root, "mock_valid_decoder.py", MOCK_DECODER_VALID_SRC)

            rc = e2e.main(
                [
                    "--dry-run",
                    "--mode",
                    "combo",
                    "--decoder-cmd",
                    decoder_cmd,
                    "--require-pixel-decode",
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 0)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(report["M4_DOD_PASS"])
            self.assertTrue(report["require_pixel_decode"])
            self.assertEqual(len(report["files"]), 6)
            for row in report["files"]:
                self.assertEqual(row["container_status"], "passed")
                self.assertEqual(row["pixel_decode_status"], "passed")
                self.assertTrue(row["pass"])

    def test_04_negative_missing_one_jpg_fails_audit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t04-") as tmp:
            root = Path(tmp)
            sd_img = capture_runner.build_scenario_sd_image(
                root / "missing_jpg.img", jpg_count=2, nef_count=3
            )
            json_out = root / "out.json"

            rc = e2e.main(
                [
                    "--dry-run",
                    "--sd-image",
                    str(sd_img),
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            audit_stage = _stage_by_name(report, "container_and_pixel_audit")
            self.assertFalse(audit_stage["ok"])
            self.assertTrue(any("found 2 JPG, minimum is 3" in err for err in audit_stage["errors"]))

    def test_05_negative_missing_one_nef_fails_audit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t05-") as tmp:
            root = Path(tmp)
            sd_img = capture_runner.build_scenario_sd_image(
                root / "missing_nef.img", jpg_count=3, nef_count=2
            )
            json_out = root / "out.json"

            rc = e2e.main(
                [
                    "--dry-run",
                    "--sd-image",
                    str(sd_img),
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            audit_stage = _stage_by_name(report, "container_and_pixel_audit")
            self.assertFalse(audit_stage["ok"])
            self.assertTrue(any("found 2 NEF, minimum is 3" in err for err in audit_stage["errors"]))

    def test_06_negative_duplicate_sha256_fails_dedup_gate(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t06-") as tmp:
            root = Path(tmp)
            dup_jpg = capture_runner.build_synthetic_dx_jpeg(variant=1)
            files = [
                ("DSC_0001.JPG", dup_jpg),
                ("DSC_0002.JPG", dup_jpg),  # exact duplicate SHA-256
                ("DSC_0003.JPG", capture_runner.build_synthetic_dx_jpeg(variant=3)),
                ("DSC_0001.NEF", capture_runner.build_synthetic_dx_he_nef(variant=1)),
                ("DSC_0002.NEF", capture_runner.build_synthetic_dx_he_nef(variant=2)),
                ("DSC_0003.NEF", capture_runner.build_synthetic_dx_he_nef(variant=3)),
            ]
            sd_img = root / "dup_sha.img"
            sd_img.write_bytes(capture_runner.build_synthetic_fat32_image(files))
            json_out = root / "out.json"

            rc = e2e.main(
                [
                    "--dry-run",
                    "--sd-image",
                    str(sd_img),
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            self.assertFalse(report["dedup_ok"])
            sd_stage = _stage_by_name(report, "sd_export")
            self.assertFalse(sd_stage["ok"])
            self.assertEqual(len(sd_stage["duplicate_hashes"]), 1)

    def test_07_negative_post_shot_err_hash_fails_liveview_recovered(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t07-") as tmp:
            root = Path(tmp)
            json_out = root / "err_hud.json"
            err_frame = capture_runner.make_ppm_frame(stripe_row=24, color=(200, 10, 10))
            real_sha256 = hashlib.sha256

            class _FakeHash:
                def __init__(self, digest: str) -> None:
                    self._digest = digest

                def hexdigest(self) -> str:
                    return self._digest

            def _patched_sha256(data: bytes = b"") -> object:
                if data == err_frame:
                    return _FakeHash("84adbe84e6da" + "0" * 52)
                return real_sha256(data)

            mock_qmp = capture_runner.MockQmp(post_frame_factory=lambda _shot: err_frame)
            with patch.object(capture_runner, "MockQmp", return_value=mock_qmp), patch.object(
                capture_runner.hashlib, "sha256", side_effect=_patched_sha256
            ):
                rc = e2e.main(
                    [
                        "--dry-run",
                        "--out-dir",
                        str(root / "run"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            self.assertFalse(report["liveview_recovered"])
            cap_stage = _stage_by_name(report, "combo3x3")
            self.assertFalse(cap_stage["liveview_recovered"])
            self.assertTrue(any(shot["is_err"] for shot in cap_stage["shots"]))

    def test_08_negative_post_shot_black_frame_fails_liveview_recovered(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t08-") as tmp:
            root = Path(tmp)
            json_out = root / "black_hud.json"
            black_frame = capture_runner.make_black_ppm_frame()
            mock_qmp = capture_runner.MockQmp(post_frame_factory=lambda _shot: black_frame)

            with patch.object(capture_runner, "MockQmp", return_value=mock_qmp):
                rc = e2e.main(
                    [
                        "--dry-run",
                        "--out-dir",
                        str(root / "run"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            self.assertFalse(report["liveview_recovered"])
            cap_stage = _stage_by_name(report, "combo3x3")
            self.assertFalse(cap_stage["liveview_recovered"])
            self.assertTrue(any(shot["is_black"] for shot in cap_stage["shots"]))

    def test_09_negative_mock_decoder_all_black_fails_pixel_audit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t09-") as tmp:
            root = Path(tmp)
            json_out = root / "black_decode.json"
            decoder_cmd = _write_mock_decoder(root, "mock_black_decoder.py", MOCK_DECODER_BLACK_SRC)

            rc = e2e.main(
                [
                    "--dry-run",
                    "--decoder-cmd",
                    decoder_cmd,
                    "--require-pixel-decode",
                    "--out-dir",
                    str(root / "run"),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            audit_stage = _stage_by_name(report, "container_and_pixel_audit")
            self.assertFalse(audit_stage["ok"])
            nef_rows = [f for f in report["files"] if f["kind"] == "nef"]
            self.assertEqual(len(nef_rows), 3)
            for row in nef_rows:
                self.assertEqual(row["pixel_decode_status"], "failed")
                self.assertTrue(any("all-black" in err for err in row["errors"]))

    def test_10_negative_require_pixel_decode_no_decoder_fails_cleanly(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t10-") as tmp:
            root = Path(tmp)
            json_out = root / "no_decoder.json"

            with patch.object(decode_bridge, "probe_decoders", side_effect=_no_decoders_probe):
                rc = e2e.main(
                    [
                        "--dry-run",
                        "--require-pixel-decode",
                        "--out-dir",
                        str(root / "run"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["M4_DOD_PASS"])
            audit_stage = _stage_by_name(report, "container_and_pixel_audit")
            self.assertFalse(audit_stage["ok"])
            nef_rows = [f for f in report["files"] if f["kind"] == "nef"]
            self.assertEqual(len(nef_rows), 3)
            for row in nef_rows:
                self.assertEqual(row["pixel_decode_status"], "unavailable")
                self.assertFalse(row["pass"])

    def test_11_negative_missing_qmp_or_sd_image_without_dry_run_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory(prefix="m4-e2e-t11-") as tmp:
            root = Path(tmp)
            dummy_sd = root / "card.img"
            dummy_sd.write_bytes(b"")

            for argv in (
                ["--out-dir", str(root / "r1")],
                ["--qmp-socket", "tcp:127.0.0.1:4444", "--out-dir", str(root / "r2")],
                ["--sd-image", str(dummy_sd), "--out-dir", str(root / "r3")],
            ):
                stderr_buf = io.StringIO()
                with contextlib.redirect_stderr(stderr_buf):
                    with self.assertRaises(SystemExit) as ctx:
                        e2e.main(argv)
                self.assertNotEqual(ctx.exception.code, 0)
                self.assertIn("required unless --dry-run", stderr_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
