# SPDX-License-Identifier: GPL-2.0-or-later
"""Comprehensive unit tests for tools/m5_v11_full_verify.py (pure stdlib, zero binaries)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import m5_hud_audit
import m5_precapture_runner as runner
import m5_v11_full_verify as full_verify
import nef_decode_bridge


MOCK_DECODER_SCRIPT = """\
import argparse
from pathlib import Path
import struct

parser = argparse.ArgumentParser()
parser.add_argument("--width", type=int, default=5600)
parser.add_argument("--height", type=int, default=3728)
parser.add_argument("input_path")
parser.add_argument("output_path")
args = parser.parse_args()

w, h = args.width, args.height
header = f"P5\\n{w} {h}\\n16383\\n".encode("ascii")
row_a = struct.pack(">H", 1600) * w
row_b = struct.pack(">H", 12800) * w
half = h // 2
with Path(args.output_path).open("wb") as fh:
    fh.write(header)
    fh.write(row_a * half)
    fh.write(row_b * (h - half))
"""


class TestM5V11FullVerify(unittest.TestCase):
    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        self.out_dir = self.root / "run_out"

    def _run_cli(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = full_verify.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    # 1. --dry-run full 6-scenario + synthetic 4-mode v18 HUD pipeline PASS
    def test_01_dry_run_full_six_scenarios_and_v18_hud_pass(self) -> None:
        json_out = self.root / "report.json"
        md_out = self.root / "report.md"
        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stderr)
        self.assertTrue(json_out.is_file())
        self.assertTrue(md_out.is_file())

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["M5_DOD_PASS"])
        self.assertEqual(report["verdict"], "M5_DOD_PASS")
        self.assertEqual(report["scenarios"], list(full_verify.DEFAULT_SCENARIOS))
        self.assertEqual(report["errors"], [])

        stages = report["stages"]
        self.assertTrue(stages["plugin_check"]["pass"])
        self.assertTrue(stages["v18_hud_audit"]["pass"])
        self.assertEqual(stages["v18_hud_audit"]["unique_sha256_count"], 4)
        self.assertTrue(stages["precapture_ladder"]["pass"])
        self.assertEqual(stages["precapture_ladder"]["scenarios_passed"], 6)
        self.assertEqual(stages["precapture_ladder"]["total_jpg"], 0)
        self.assertEqual(stages["precapture_ladder"]["total_nef"], 2 + 4 + 18 + 0 + 2 + 16)
        self.assertTrue(stages["pixel_decode"]["pass"])

        # Verify Markdown report structure
        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("**VERDICT: M5_DOD_PASS**", md_text)
        self.assertIn("## Summary Matrix", md_text)
        self.assertIn("`plugin_check`", md_text)
        self.assertIn("`v18_hud`", md_text)
        for sc in full_verify.DEFAULT_SCENARIOS:
            self.assertIn(f"`precapture:{sc}`", md_text)
        self.assertIn("`pixel_decode`", md_text)
        self.assertIn("`M5_DOD_PASS`", md_text)

    # 2. --dry-run with --scenarios 1+1,3+1,15+3 subset PASS
    def test_02_dry_run_subset_scenarios_pass(self) -> None:
        json_out = self.root / "subset.json"
        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1,3+1,15+3",
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 0, stderr)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["M5_DOD_PASS"])
        self.assertEqual(report["scenarios"], ["1+1", "3+1", "15+3"])
        ladder = report["stages"]["precapture_ladder"]
        self.assertEqual(ladder["scenarios_total"], 3)
        self.assertEqual(ladder["scenarios_passed"], 3)
        self.assertEqual(ladder["total_nef"], 2 + 4 + 18)
        self.assertEqual(ladder["total_jpg"], 0)

    # 3. --dry-run with mock --decoder-cmd + --require-pixel-decode PASS
    def test_03_dry_run_mock_decoder_cmd_require_pixel_decode_pass(self) -> None:
        decoder_py = self.root / "mock_decoder.py"
        decoder_py.write_text(MOCK_DECODER_SCRIPT, encoding="utf-8")
        decoder_cmd = f'"{sys.executable}" "{decoder_py}" {{input}} {{output}}'
        json_out = self.root / "decode_pass.json"

        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--decoder-cmd", decoder_cmd,
            "--require-pixel-decode",
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 0, stderr)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["M5_DOD_PASS"])
        decode_stage = report["stages"]["pixel_decode"]
        self.assertTrue(decode_stage["pass"])
        self.assertEqual(decode_stage["status"], "pass")
        self.assertEqual(decode_stage["nef_checked"], 2)
        self.assertEqual(decode_stage["nef_passed"], 2)
        self.assertEqual(decode_stage["nef_failed"], 0)

    # 4. --v18-live-json ingestion (valid passing JSON -> PASS; failing JSON -> exit 1)
    def test_04_v18_live_json_pass_and_fail(self) -> None:
        passing_live = self.root / "v18_pass.json"
        passing_live.write_text(
            json.dumps(
                {
                    "pass": True,
                    "roi": {"x": 650, "y": 392, "w": 70, "h": 38},
                    "modes": {
                        "pass": True,
                        "unique_sha256_count": 4,
                        "modes": {
                            m: {"pass": True, "all_black": False, "sha256": f"{idx:064x}"}
                            for idx, m in enumerate(full_verify.DEFAULT_REQUIRED_MODES, start=1)
                        },
                    },
                    "per_mode_roi_diff": {
                        "view15": {"pass": True, "diff_pixels": 412, "diff_ratio": 0.1548},
                        "view18": {"pass": True, "diff_pixels": 398, "diff_ratio": 0.1496},
                    },
                    "errors": [],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        out_pass = self.root / "live_pass.json"
        code_ok, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--v18-live-json", str(passing_live),
            "--out-dir", str(self.out_dir / "pass_case"),
            "--json-out", str(out_pass),
        )
        self.assertEqual(code_ok, 0)
        rep_ok = json.loads(out_pass.read_text(encoding="utf-8"))
        self.assertTrue(rep_ok["M5_DOD_PASS"])
        self.assertEqual(rep_ok["stages"]["v18_hud_audit"]["mode"], "v18_live_json")

        failing_live = self.root / "v18_fail.json"
        failing_live.write_text(
            json.dumps(
                {
                    "pass": False,
                    "errors": ["mode view15: ROI diff too small"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        out_fail = self.root / "live_fail.json"
        code_bad, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--v18-live-json", str(failing_live),
            "--out-dir", str(self.out_dir / "fail_case"),
            "--json-out", str(out_fail),
        )
        self.assertEqual(code_bad, 1)
        rep_bad = json.loads(out_fail.read_text(encoding="utf-8"))
        self.assertFalse(rep_bad["M5_DOD_PASS"])
        self.assertFalse(rep_bad["stages"]["v18_hud_audit"]["pass"])

    # 5. Negative: v18 HUD view15 identical to stock (zero ROI diff) fails v18_hud_audit (exit 1)
    def test_05_negative_v18_hud_view15_identical_to_stock_fails(self) -> None:
        hud_dir = self.root / "hud_zero_diff"
        stock_json, patched_json = full_verify.build_synthetic_v18_hud_manifests(hud_dir)
        # Overwrite patched_view15.ppm with exact stock_view15.ppm -> zero ROI diff on view15.
        (hud_dir / "patched_view15.ppm").write_bytes((hud_dir / "stock_view15.ppm").read_bytes())

        json_out = self.root / "zero_diff.json"
        code, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--stock-modes-json", str(stock_json),
            "--patched-modes-json", str(patched_json),
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        hud_stage = report["stages"]["v18_hud_audit"]
        self.assertFalse(hud_stage["pass"])
        self.assertEqual(hud_stage["per_mode_roi_diff"]["view15"]["diff_pixels"], 0)
        self.assertTrue(any("view15" in e for e in hud_stage["errors"]))

    # 6. Negative: v18 HUD frame hitting known Err hash (84adbe84e6da...) fails v18_hud_audit (exit 1)
    def test_06_negative_v18_hud_err_hash_fails(self) -> None:
        hud_dir = self.root / "hud_err_hash"
        stock_json, patched_json = full_verify.build_synthetic_v18_hud_manifests(hud_dir)
        orig_load_frame = m5_hud_audit.load_frame

        def fake_load_frame(path: Path) -> m5_hud_audit.FrameImage:
            frame = orig_load_frame(path)
            if path.name == "patched_view16.ppm":
                return m5_hud_audit.FrameImage(
                    width=frame.width,
                    height=frame.height,
                    rgb=frame.rgb,
                    file_sha256="84adbe84e6da" + "0" * 52,
                    pixel_sha256=frame.pixel_sha256,
                    format_name=frame.format_name,
                )
            return frame

        json_out = self.root / "err_hash.json"
        with patch.object(m5_hud_audit, "load_frame", side_effect=fake_load_frame):
            code, _stdout, _stderr = self._run_cli(
                "--dry-run",
                "--scenarios", "1+1",
                "--stock-modes-json", str(stock_json),
                "--patched-modes-json", str(patched_json),
                "--out-dir", str(self.out_dir),
                "--json-out", str(json_out),
            )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        hud_stage = report["stages"]["v18_hud_audit"]
        self.assertFalse(hud_stage["pass"])
        self.assertTrue(any("84adbe84e6da" in e for e in hud_stage["errors"]))

    # 7. Negative: 15+3 scenario containing 1 leaked standalone JPG fails precapture_ladder (exit 1)
    def test_07_negative_15_plus_3_leaked_jpg_fails(self) -> None:
        bad_sd = runner.build_scenario_sd_image(
            self.root / "leak_jpg.img",
            nef_count=18,
            jpg_count=1,
            start_seq=1,
        )
        json_out = self.root / "leak_jpg.json"
        code, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "15+3",
            "--sd-image", str(bad_sd),
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        ladder = report["stages"]["precapture_ladder"]
        self.assertFalse(ladder["pass"])
        self.assertEqual(ladder["total_jpg"], 1)
        self.assertTrue(any("RAW-only violation" in e for e in ladder["errors"]))

    # 8. Negative: cancel scenario leaking 1 NEF file fails precapture_ladder (exit 1)
    def test_08_negative_cancel_leaked_nef_fails(self) -> None:
        bad_sd = runner.build_scenario_sd_image(
            self.root / "cancel_leak.img",
            nef_count=1,
            jpg_count=0,
            start_seq=1,
        )
        json_out = self.root / "cancel_leak.json"
        code, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "cancel",
            "--sd-image", str(bad_sd),
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        ladder = report["stages"]["precapture_ladder"]
        self.assertFalse(ladder["pass"])
        self.assertEqual(ladder["total_nef"], 1)
        self.assertTrue(any("expected exactly 0 NEF, found 1" in e for e in ladder["errors"]))

    # 9. Negative: 15+3 scenario with duplicate frame SHA-256 fails deduplication gate (exit 1)
    def test_09_negative_15_plus_3_duplicate_sha256_fails(self) -> None:
        files: list[tuple[str, bytes]] = []
        dup_blob = runner.build_synthetic_dx_nef(frame_id=1)
        for seq in range(1, 19):
            blob = dup_blob if seq in (1, 2) else runner.build_synthetic_dx_nef(frame_id=seq)
            files.append((f"DSC_{seq:04d}.NEF", blob))
        bad_sd = self.root / "dup_sha.img"
        bad_sd.write_bytes(runner.build_synthetic_fat32_image(files))

        json_out = self.root / "dup_sha.json"
        code, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "15+3",
            "--sd-image", str(bad_sd),
            "--out-dir", str(self.out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        ladder = report["stages"]["precapture_ladder"]
        self.assertFalse(ladder["pass"])
        self.assertTrue(any("duplicate SHA-256" in e for e in ladder["errors"]))

    # 10. Negative: --require-pixel-decode without any decoder available fails cleanly (exit 1)
    def test_10_negative_require_pixel_decode_without_decoder_fails(self) -> None:
        empty_probe = {
            "tool": "nef_decode_bridge",
            "decoders": {
                "rawpy": {"available": False, "he_capable": False},
                "dcraw_emu": {"available": False, "path": None},
                "darktable-cli": {"available": False, "path": None},
                "exiftool": {"available": False, "path": None},
                "pillow": {"available": False},
                "decoder_cmd": {"configured": False, "available": False, "detail": "not configured"},
            },
            "available_nef_decoders": [],
            "has_nef_pixel_decoder": False,
            "preferred_nef_decoder": None,
        }
        json_out = self.root / "no_decoder.json"
        with patch.object(nef_decode_bridge, "probe_decoders", return_value=empty_probe):
            code, _stdout, _stderr = self._run_cli(
                "--dry-run",
                "--scenarios", "1+1",
                "--require-pixel-decode",
                "--out-dir", str(self.out_dir),
                "--json-out", str(json_out),
            )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["M5_DOD_PASS"])
        decode_stage = report["stages"]["pixel_decode"]
        self.assertFalse(decode_stage["pass"])
        self.assertEqual(decode_stage["status"], "fail")
        self.assertTrue(any("no independent NEF pixel decoder available" in e for e in decode_stage["errors"]))

    # 11. Negative: invalid --scenarios name exits non-zero with clear error message
    def test_11_negative_invalid_scenarios_name_fails(self) -> None:
        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1,bogus_scenario",
            "--out-dir", str(self.out_dir),
        )
        self.assertNotEqual(code, 0)
        self.assertIn("bogus_scenario", stderr)
        self.assertIn("invalid scenario", stderr.lower())

    # 12. Stage 1 --zplugin validation (valid .zplugin.json -> PASS; invalid -> FAIL)
    def test_12_zplugin_stage1_valid_and_invalid(self) -> None:
        valid_zplugin = self.root / "combo_v11.zplugin.json"
        valid_zplugin.write_text(
            json.dumps(
                {
                    "base_size": 4096,
                    "hunks": [
                        {
                            "name": "v18_hud_hook",
                            "offset": "0x100",
                            "expect_hex": "1f2003d5",
                            "write_hex": "000080d2",
                        },
                        {
                            "name": "precapture_raw_only",
                            "offset": "0x200",
                            "expect_hex": "e00300aa",
                            "write_hex": "20008052",
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        out_ok = self.root / "zplugin_ok.json"
        code_ok, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--zplugin", str(valid_zplugin),
            "--scenarios", "1+1",
            "--out-dir", str(self.out_dir / "zp_ok"),
            "--json-out", str(out_ok),
        )
        self.assertEqual(code_ok, 0, stderr)
        rep_ok = json.loads(out_ok.read_text(encoding="utf-8"))
        self.assertTrue(rep_ok["M5_DOD_PASS"])
        p_stage = rep_ok["stages"]["plugin_check"]
        self.assertTrue(p_stage["pass"])
        self.assertEqual(p_stage["mode"], "zplugin")
        self.assertEqual(p_stage["patch_count"], 2)
        self.assertEqual(len(p_stage["sha256"]), 64)

        bad_zplugin = self.root / "broken.zplugin.json"
        bad_zplugin.write_text('{"base_size": 16, "hunks": []}', encoding="utf-8")
        out_bad = self.root / "zplugin_bad.json"
        code_bad, _stdout, _stderr = self._run_cli(
            "--dry-run",
            "--zplugin", str(bad_zplugin),
            "--scenarios", "1+1",
            "--out-dir", str(self.out_dir / "zp_bad"),
            "--json-out", str(out_bad),
        )
        self.assertEqual(code_bad, 1)
        rep_bad = json.loads(out_bad.read_text(encoding="utf-8"))
        self.assertFalse(rep_bad["M5_DOD_PASS"])
        self.assertFalse(rep_bad["stages"]["plugin_check"]["pass"])

    def _make_mock_u16le_decoder(self, name: str, *, width: int = 16, height: int = 8) -> Path:
        py_script = self.root / f"{name}.py"
        py_script.write_text(
            "from pathlib import Path\n"
            "import struct, sys\n"
            "out = Path(sys.argv[2])\n"
            f"w, h = {width}, {height}\n"
            "rows = bytearray()\n"
            "for y in range(h):\n"
            "    for x in range(w):\n"
            "        rows += struct.pack('<H', (200 + x * 13 + y * 29) % 16384)\n"
            "out.write_bytes(bytes(rows))\n",
            encoding="utf-8",
        )
        if sys.platform.startswith("win"):
            wrapper = self.root / f"{name}.cmd"
            wrapper.write_text(
                f'@echo off\r\n"{sys.executable}" "{py_script}" "%~1" "%~2"\r\n',
                encoding="utf-8",
            )
            return wrapper
        wrapper = self.root / f"{name}.sh"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" "$1" "$2"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        return wrapper

    # 13. --scenario-sd-map supports per-scenario SD images and exported directories (k=v & JSON)
    def test_13_scenario_sd_map_images_and_directories(self) -> None:
        sd_1p1 = runner.build_scenario_sd_image(
            self.root / "sd_1p1.img", nef_count=2, jpg_count=0, start_seq=1
        )
        dir_3p1 = self.root / "exp_3p1"
        dcim_3p1 = dir_3p1 / "DCIM" / "100NZ502"
        dcim_3p1.mkdir(parents=True, exist_ok=True)
        for seq in range(1, 5):
            (dcim_3p1 / f"DSC_{seq:04d}.NEF").write_bytes(
                runner.build_synthetic_dx_nef(frame_id=100 + seq)
            )
        dir_cancel = self.root / "exp_cancel"
        (dir_cancel / "DCIM" / "100NZ502").mkdir(parents=True, exist_ok=True)

        # Comma-separated k=v format
        kv_map = f"1+1={sd_1p1},3+1={dir_3p1},cancel={dir_cancel}"
        json_out = self.root / "sd_map_kv.json"
        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1,3+1,cancel",
            "--scenario-sd-map", kv_map,
            "--out-dir", str(self.out_dir / "kv"),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 0, stderr)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["M5_DOD_PASS"])
        ladder = report["stages"]["precapture_ladder"]
        self.assertEqual(ladder["scenarios_passed"], 3)
        self.assertEqual(ladder["total_nef"], 6)
        self.assertEqual(ladder["scenarios"]["1+1"]["export"]["input_kind"], "sd_image")
        self.assertEqual(ladder["scenarios"]["3+1"]["export"]["input_kind"], "directory")

        # JSON file format
        map_file = self.root / "sd_map.json"
        map_file.write_text(
            json.dumps({"1+1": str(sd_1p1), "3+1": str(dir_3p1), "cancel": str(dir_cancel)}),
            encoding="utf-8",
        )
        json_out2 = self.root / "sd_map_json.json"
        code2, _stdout2, stderr2 = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1,3+1,cancel",
            "--scenario-sd-map", str(map_file),
            "--out-dir", str(self.out_dir / "json"),
            "--json-out", str(json_out2),
        )
        self.assertEqual(code2, 0, stderr2)
        self.assertTrue(json.loads(json_out2.read_text(encoding="utf-8"))["M5_DOD_PASS"])

    # 14. --nef-decoder-exe and --require-nef-pixels passthrough to m5_plugin_audit
    def test_14_nef_decoder_exe_and_require_nef_pixels_passthrough(self) -> None:
        dec_exe = self._make_mock_u16le_decoder("v11_u16le", width=16, height=8)
        sd_1p1 = runner.build_scenario_sd_image(
            self.root / "sd_pix_1p1.img",
            nef_count=2,
            jpg_count=0,
            start_seq=1,
            width=16,
            height=8,
        )
        sd_cancel = runner.build_scenario_sd_image(
            self.root / "sd_pix_cancel.img",
            nef_count=0,
            jpg_count=0,
            start_seq=1,
            width=16,
            height=8,
        )
        rep_ok = full_verify.run_full_verify(
            scenarios=("1+1", "cancel"),
            scenario_sd_images={"1+1": sd_1p1, "cancel": sd_cancel},
            out_dir=self.out_dir / "pix_pass",
            nef_decoder_exe=dec_exe,
            require_nef_pixels=True,
            expected_geometry=(16, 8),
            dry_run=True,
        )
        self.assertTrue(rep_ok["M5_DOD_PASS"], rep_ok["errors"])
        sc_sum = {s["scenario"]: s for s in rep_ok["stages"]["precapture_ladder"]["scenario_summary"]}
        self.assertEqual(sc_sum["1+1"]["pixel_decode_passed_count"], 2)
        self.assertEqual(sc_sum["cancel"]["pixel_decode_passed_count"], 0)

        # Strict --require-nef-pixels without --nef-decoder-exe must fail 1+1
        rep_fail = full_verify.run_full_verify(
            scenarios=("1+1",),
            scenario_sd_images={"1+1": sd_1p1},
            out_dir=self.out_dir / "pix_fail",
            require_nef_pixels=True,
            expected_geometry=(16, 8),
            dry_run=True,
        )
        self.assertFalse(rep_fail["M5_DOD_PASS"])
        self.assertTrue(any("pixel decode" in e for e in rep_fail["errors"]))

    # 15. Timing audit JSON compatibility (m5_precapture_timing_audit.py passed/violations/schema_version)
    def test_15_timing_audit_json_passed_and_violations_compat(self) -> None:
        timing_pass = self.root / "timing_pass.json"
        timing_pass.write_text(
            json.dumps(
                {
                    "schema_version": "m4-5y-v2",
                    "status": "PASS",
                    "passed": True,
                    "scenario": "1+1",
                    "checks": {"triggers": "PASS", "fifo_ordering": "PASS"},
                    "counts": {"saved_total_frames": 2},
                    "violations": [],
                }
            ),
            encoding="utf-8",
        )
        out_ok = self.root / "with_timing_pass.json"
        code_ok, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--timing-json", str(timing_pass),
            "--out-dir", str(self.out_dir / "t_ok"),
            "--json-out", str(out_ok),
        )
        self.assertEqual(code_ok, 0, stderr)
        rep_ok = json.loads(out_ok.read_text(encoding="utf-8"))
        self.assertTrue(rep_ok["M5_DOD_PASS"])
        self.assertTrue(rep_ok["stages"]["timing_audit"]["pass"])
        self.assertEqual(rep_ok["stages"]["timing_audit"]["schema"], "m4-5y-v2")

        timing_fail = self.root / "timing_fail.json"
        timing_fail.write_text(
            json.dumps(
                {
                    "schema_version": "m4-5y-v2",
                    "status": "FAIL",
                    "passed": False,
                    "scenario": "1+1",
                    "checks": {"fifo_ordering": "FAIL"},
                    "violations": [
                        {
                            "check": "fifo_ordering",
                            "code": "history_fifo_order",
                            "message": "History frames enqueued out of DMA order.",
                            "frame_ids": ["f1", "f2"],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        out_bad = self.root / "with_timing_fail.json"
        code_bad, _stdout2, _stderr2 = self._run_cli(
            "--dry-run",
            "--scenarios", "1+1",
            "--timing-json", str(timing_fail),
            "--out-dir", str(self.out_dir / "t_bad"),
            "--json-out", str(out_bad),
        )
        self.assertEqual(code_bad, 1)
        rep_bad = json.loads(out_bad.read_text(encoding="utf-8"))
        self.assertFalse(rep_bad["M5_DOD_PASS"])
        self.assertFalse(rep_bad["stages"]["timing_audit"]["pass"])
        self.assertEqual(rep_bad["stages"]["timing_audit"]["violation_count"], 1)
        self.assertTrue(any("history_fifo_order" in e for e in rep_bad["errors"]))

    # 16. Privacy sanitization + end-to-end chaining into m5_regression_matrix.py
    def test_16_dry_run_report_sanitized_and_passes_regression_matrix_privacy_gate(self) -> None:
        import m5_regression_matrix as matrix

        json_out = self.root / "v11_clean.json"
        md_out = self.root / "v11_clean.md"
        code, _stdout, stderr = self._run_cli(
            "--dry-run",
            "--out-dir", str(self.out_dir / "privacy_e2e"),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stderr)
        agg = matrix.aggregate_matrix(v11_json=json_out, allow_partial=True)
        self.assertTrue(agg["privacy_clean"], agg["privacy_leaks"])
        self.assertEqual(agg["gates"]["privacy"]["status"], "PASS")
        self.assertEqual(agg["gates"]["m5_precapture"]["status"], "PASS")
        self.assertTrue(agg["pass"], agg["errors"])
        md_text = md_out.read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), md_text)


if __name__ == "__main__":
    unittest.main()
