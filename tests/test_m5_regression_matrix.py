#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_regression_matrix.py."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
for _p in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import m5_regression_matrix as matrix


def _make_clean_m4_payload() -> dict[str, Any]:
    """Synthetic m4_e2e_verify.py JSON payload matching its real schema."""
    return {
        "schema": "z502-c103-m4-e2e-verify/1",
        "mode": "combo",
        "dry_run": True,
        "expected_geometry": [5600, 3728],
        "require_pixel_decode": True,
        "M4_DOD_PASS": True,
        "pass": True,
        "verdict": "M4_DOD_PASS",
        "preflight_ok": True,
        "capture_ok": True,
        "liveview_recovered": True,
        "export_ok": True,
        "dedup_ok": True,
        "audit_ok": True,
        "jpg_count": 3,
        "nef_count": 3,
        "available_nef_decoders": ["rawpy"],
        "stages": [
            {
                "name": "preflight",
                "ok": True,
                "status": "pass",
                "sd_image": "artifacts/sd.img",
                "errors": [],
            },
            {
                "name": "combo3x3",
                "ok": True,
                "status": "pass",
                "capture_ok": True,
                "liveview_recovered": True,
                "errors": [],
            },
            {
                "name": "sd_export",
                "ok": True,
                "status": "pass",
                "jpg_count": 3,
                "nef_count": 3,
                "dedup_ok": True,
                "duplicate_hashes": [],
                "errors": [],
            },
            {
                "name": "container_and_pixel_audit",
                "ok": True,
                "status": "pass",
                "expected_geometry": [5600, 3728],
                "audit_media_pass": True,
                "jpg_count": 3,
                "nef_count": 3,
                "bridge_pass": True,
                "sequence_contiguity": {"ok": True, "errors": []},
                "errors": [],
            },
            {
                "name": "report",
                "ok": True,
                "status": "pass",
                "verdict": "M4_DOD_PASS",
            },
        ],
        "errors": [],
    }


def _make_clean_hud_payload() -> dict[str, Any]:
    """Synthetic m5_hud_audit.py JSON payload matching its real schema."""
    modes_map: dict[str, Any] = {}
    per_mode_roi: dict[str, Any] = {}
    for idx, mode_name in enumerate(("view15", "view16", "view17", "view18"), start=1):
        sha = f"{idx:02x}" * 32
        modes_map[mode_name] = {
            "path": f"hud/patched_{mode_name}.ppm",
            "format": "ppm_p6",
            "geometry": [720, 480],
            "sha256": sha,
            "pixel_sha256": f"a{idx:01x}" * 32,
            "all_black": False,
            "uniform": False,
            "forbidden_hash_match": None,
            "roi_foreground_pixels": 420 + idx * 10,
            "roi_sha256": f"b{idx:01x}" * 32,
            "pass": True,
            "errors": [],
        }
        per_mode_roi[mode_name] = {
            "pass": True,
            "total_pixels": 2660,
            "diff_pixels": 310 + idx * 5,
            "diff_ratio": 0.118,
            "mean_abs_channel_diff": 24.5,
            "stock_roi_foreground_pixels": 120,
            "patched_roi_foreground_pixels": 420 + idx * 10,
            "roi_foreground_pixels": 420 + idx * 10,
            "stock": {
                "path": f"hud/stock_{mode_name}.ppm",
                "sha256": f"c{idx:01x}" * 32,
                "pixel_sha256": f"d{idx:01x}" * 32,
                "all_black": False,
                "forbidden_hash_match": None,
                "pass": True,
                "errors": [],
            },
            "patched": dict(modes_map[mode_name]),
            "roi_diff": {
                "total_pixels": 2660,
                "diff_pixels": 310 + idx * 5,
                "diff_ratio": 0.118,
                "mean_abs_channel_diff": 24.5,
            },
            "errors": [],
        }

    return {
        "pass": True,
        "expected_geometry": [720, 480],
        "roi": {"x": 650, "y": 392, "w": 70, "h": 38},
        "forbid_hashes": ["84adbe84e6da", "1a5a1a84d29c"],
        "comparison": None,
        "modes": {
            "pass": True,
            "required_modes": ["view15", "view16", "view17", "view18"],
            "missing_modes": [],
            "hud_roi": {"x": 0, "y": 0, "w": 720, "h": 480},
            "unique_sha256_count": 4,
            "duplicate_hashes": {},
            "modes": modes_map,
            "pairwise_diffs": [],
            "errors": [],
        },
        "per_mode_roi_diff": per_mode_roi,
        "errors": [],
    }


def _make_clean_v11_payload() -> dict[str, Any]:
    """Synthetic m5_v11_full_verify.py JSON payload matching its real schema."""
    scenario_counts = [
        ("1+1", 2, 2, 2),
        ("3+1", 4, 4, 4),
        ("15+3", 18, 18, 18),
        ("cancel", 0, 0, 0),
        ("early-full", 2, None, 1),
        ("wrap", 4, None, 2),
    ]
    scenario_summary: list[dict[str, Any]] = []
    scenarios_detail: dict[str, Any] = {}
    total_nef = 0

    for sc_name, nef_cnt, exact_nef, min_nef in scenario_counts:
        total_nef += nef_cnt
        scenario_summary.append(
            {
                "scenario": sc_name,
                "pass": True,
                "status": "pass",
                "nef_count": nef_cnt,
                "expected_nef": exact_nef,
                "min_nef": min_nef,
                "jpg_count": 0,
                "max_jpg": 0,
                "sequence_contiguous": True,
                "unique_sha256_count": nef_cnt,
                "duplicate_hash_groups": 0,
                "errors": [],
            }
        )
        scenarios_detail[sc_name] = {
            "scenario": sc_name,
            "pass": True,
            "audit_ok": True,
            "audit": {
                "pass": True,
                "scenario": sc_name,
                "expected_geometry": [5600, 3728],
                "expected_nef": exact_nef,
                "min_nef": min_nef,
                "max_jpg": 0,
                "jpg_count": 0,
                "nef_count": nef_cnt,
                "sequence_contiguous": True,
                "unique_sha256_count": nef_cnt,
                "duplicate_hashes": {},
                "errors": [],
            },
            "errors": [],
        }

    return {
        "schema": "z502-c103-m5-v11-full-verify/1",
        "verdict": "M5_DOD_PASS",
        "M5_DOD_PASS": True,
        "pass": True,
        "dry_run": True,
        "scenarios": [s[0] for s in scenario_counts],
        "expected_geometry": [5600, 3728],
        "hud_roi": {"x": 650, "y": 392, "w": 70, "h": 38},
        "out_dir": "runs/m5-v11-full",
        "stages": {
            "precapture_ladder": {
                "stage": "precapture_ladder",
                "pass": True,
                "status": "pass",
                "scenarios_requested": [s[0] for s in scenario_counts],
                "scenarios_passed": 6,
                "scenarios_total": 6,
                "total_nef": total_nef,
                "total_jpg": 0,
                "scenario_summary": scenario_summary,
                "scenarios": scenarios_detail,
                "errors": [],
            }
        },
        "errors": [],
    }


def _make_clean_hud_diff_payload() -> dict[str, Any]:
    """Synthetic compare_hud_diff.py JSON payload matching its real schema."""
    return {
        "mode": "compare",
        "baseline": "hud/stock_view15.ppm",
        "candidate": "hud/patched_view15.ppm",
        "geometry": "720x480",
        "threshold": 16,
        "baseline_frame_sha256": "11" * 32,
        "candidate_frame_sha256": "22" * 32,
        "frame_identical": False,
        "require_roi_changed": ["right_battery"],
        "failed_required_rois": [],
        "pass": True,
        "rois": {
            "right_battery": {
                "rect": {"x": 560, "y": 412, "w": 160, "h": 68},
                "total_pixels": 10880,
                "diff_pixels": 412,
                "diff_ratio": 0.037868,
                "mean_abs_diff": 8.4,
                "baseline_non_black": 120,
                "candidate_non_black": 532,
                "changed": True,
            }
        },
    }


class TestM5RegressionMatrix(unittest.TestCase):
    def _write_json(self, directory: Path, filename: str, payload: dict[str, Any]) -> Path:
        path = directory / filename
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path

    def test_full_green_matrix_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_p = self._write_json(tmp_dir, "m4.json", _make_clean_m4_payload())
            hud_p = self._write_json(tmp_dir, "hud.json", _make_clean_hud_payload())
            v11_p = self._write_json(tmp_dir, "v11.json", _make_clean_v11_payload())
            diff_p = self._write_json(tmp_dir, "hud_diff.json", _make_clean_hud_diff_payload())

            report = matrix.aggregate_matrix(
                m4_json=m4_p,
                hud_json=hud_p,
                v11_json=v11_p,
                hud_diff_json=diff_p,
            )
            self.assertTrue(report["pass"])
            self.assertEqual(report["verdict"], "DOD_PASS")
            self.assertTrue(report["privacy_clean"])
            self.assertEqual(report["privacy_leaks"], [])
            for gate_key in ("m4", "m5_v18_hud", "m5_precapture", "hud_diff", "privacy"):
                self.assertEqual(report["gates"][gate_key]["status"], "PASS")
                self.assertTrue(report["gates"][gate_key]["pass"])

    def test_m4_insufficient_jpg_count_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_data = _make_clean_m4_payload()
            m4_data["jpg_count"] = 2
            m4_p = self._write_json(tmp_dir, "m4_bad.json", m4_data)
            hud_p = self._write_json(tmp_dir, "hud.json", _make_clean_hud_payload())
            v11_p = self._write_json(tmp_dir, "v11.json", _make_clean_v11_payload())

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = matrix.main(
                    ["--m4-json", str(m4_p), "--hud-json", str(hud_p), "--v11-json", str(v11_p)]
                )
            self.assertEqual(rc, 1)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["pass"])
            self.assertFalse(out["gates"]["m4"]["pass"])
            self.assertTrue(any("jpg_count" in e for e in out["gates"]["m4"]["errors"]))

    def test_m4_wrong_geometry_and_decode_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_data = _make_clean_m4_payload()
            m4_data["expected_geometry"] = [4000, 3000]
            m4_data["liveview_recovered"] = False
            m4_data["stages"][3]["bridge_pass"] = False
            m4_p = self._write_json(tmp_dir, "m4_geom.json", m4_data)

            report = matrix.aggregate_matrix(m4_json=m4_p, allow_partial=True)
            self.assertFalse(report["pass"])
            m4_errors = report["gates"]["m4"]["errors"]
            self.assertTrue(any("5600x3728" in e for e in m4_errors))
            self.assertTrue(any("liveview_recovered" in e for e in m4_errors))
            self.assertTrue(any("container_and_pixel_audit" in e for e in m4_errors))

    def test_hud_failed_view_mode_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            hud_data = _make_clean_hud_payload()
            hud_data["modes"]["modes"]["view17"]["pass"] = False
            hud_data["modes"]["pass"] = False
            hud_data["pass"] = False
            m4_p = self._write_json(tmp_dir, "m4.json", _make_clean_m4_payload())
            hud_p = self._write_json(tmp_dir, "hud_bad.json", hud_data)
            v11_p = self._write_json(tmp_dir, "v11.json", _make_clean_v11_payload())

            report = matrix.aggregate_matrix(m4_json=m4_p, hud_json=hud_p, v11_json=v11_p)
            self.assertFalse(report["pass"])
            self.assertFalse(report["gates"]["m5_v18_hud"]["pass"])
            self.assertEqual(report["gates"]["m5_v18_hud"]["metrics"]["modes_passed"], 3)

    def test_hud_err_screen_and_zero_roi_diff_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            hud_data = _make_clean_hud_payload()
            hud_data["modes"]["modes"]["view18"]["sha256"] = "84adbe84e6da" + "0" * 52
            hud_data["per_mode_roi_diff"]["view15"]["diff_pixels"] = 0
            hud_data["per_mode_roi_diff"]["view15"]["roi_diff"]["diff_pixels"] = 0
            hud_p = self._write_json(tmp_dir, "hud_err.json", hud_data)

            report = matrix.aggregate_matrix(hud_json=hud_p, allow_partial=True)
            self.assertFalse(report["pass"])
            hud_gate = report["gates"]["m5_v18_hud"]
            self.assertFalse(hud_gate["pass"])
            self.assertGreaterEqual(hud_gate["metrics"]["err_screens_detected"], 1)
            self.assertFalse(hud_gate["metrics"]["roi_diff_verified"])

    def test_precapture_standalone_jpg_leak_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            v11_data = _make_clean_v11_payload()
            ladder = v11_data["stages"]["precapture_ladder"]
            ladder["scenario_summary"][1]["jpg_count"] = 1
            ladder["scenarios"]["3+1"]["audit"]["jpg_count"] = 1
            ladder["total_jpg"] = 1
            m4_p = self._write_json(tmp_dir, "m4.json", _make_clean_m4_payload())
            hud_p = self._write_json(tmp_dir, "hud.json", _make_clean_hud_payload())
            v11_p = self._write_json(tmp_dir, "v11_jpg.json", v11_data)

            report = matrix.aggregate_matrix(m4_json=m4_p, hud_json=hud_p, v11_json=v11_p)
            self.assertFalse(report["pass"])
            pre_gate = report["gates"]["m5_precapture"]
            self.assertFalse(pre_gate["pass"])
            self.assertEqual(pre_gate["metrics"]["total_jpg"], 1)
            self.assertTrue(any("JPG leak" in e for e in pre_gate["errors"]))

    def test_precapture_duplicate_sha256_and_wrong_15_plus_3_count_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            v11_data = _make_clean_v11_payload()
            ladder = v11_data["stages"]["precapture_ladder"]
            # Corrupt 15+3 NEF count (17 instead of 18) and add duplicate SHA-256
            ladder["scenario_summary"][2]["nef_count"] = 17
            ladder["scenario_summary"][2]["unique_sha256_count"] = 16
            ladder["scenario_summary"][2]["duplicate_hash_groups"] = 1
            ladder["scenarios"]["15+3"]["audit"]["nef_count"] = 17
            ladder["scenarios"]["15+3"]["audit"]["duplicate_hashes"] = {
                "deadbeef" * 8: ["DSC_0001.NEF", "DSC_0002.NEF"]
            }
            v11_p = self._write_json(tmp_dir, "v11_dup.json", v11_data)

            report = matrix.aggregate_matrix(v11_json=v11_p, allow_partial=True)
            self.assertFalse(report["pass"])
            pre_gate = report["gates"]["m5_precapture"]
            self.assertFalse(pre_gate["pass"])
            self.assertEqual(pre_gate["metrics"]["nef_15_plus_3"], 17)
            self.assertEqual(pre_gate["metrics"]["duplicate_hash_groups"], 1)
            self.assertTrue(any("expected exactly 18 NEF" in e for e in pre_gate["errors"]))
            self.assertTrue(any("duplicate SHA-256" in e for e in pre_gate["errors"]))

    def test_privacy_leak_detection_all_four_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_data = _make_clean_m4_payload()
            m4_data["stages"][0]["sd_image"] = r"C:\Users\tester\secret\sd.img"

            hud_data = _make_clean_hud_payload()
            hud_data["modes"]["modes"]["view15"]["path"] = r"F:\qwen3.8\nikonea\hud.ppm"

            v11_data = _make_clean_v11_payload()
            v11_data["out_dir"] = "/home/developer/private/runs"

            diff_data = _make_clean_hud_diff_payload()
            diff_data["baseline"] = "/mnt/f/private/stock.ppm"

            m4_p = self._write_json(tmp_dir, "m4_leak.json", m4_data)
            hud_p = self._write_json(tmp_dir, "hud_leak.json", hud_data)
            v11_p = self._write_json(tmp_dir, "v11_leak.json", v11_data)
            diff_p = self._write_json(tmp_dir, "diff_leak.json", diff_data)

            report = matrix.aggregate_matrix(
                m4_json=m4_p,
                hud_json=hud_p,
                v11_json=v11_p,
                hud_diff_json=diff_p,
            )
            self.assertFalse(report["pass"])
            self.assertFalse(report["privacy_clean"])
            self.assertEqual(len(report["privacy_leaks"]), 4)
            patterns_hit = {item["pattern"] for item in report["privacy_leaks"]}
            self.assertEqual(
                patterns_hit,
                {"C:\\Users\\", "F:\\qwen3.8\\", "/home/", "/mnt/f/"},
            )
            # Ensure the aggregated output itself does not echo raw private paths
            serialized = json.dumps(report)
            self.assertNotIn("tester", serialized)
            self.assertNotIn("developer", serialized)

    def test_allow_partial_pass_and_strict_mode_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_p = self._write_json(tmp_dir, "m4.json", _make_clean_m4_payload())

            # Strict mode (default) must fail when HUD and V11 JSONs are omitted
            buf_strict = io.StringIO()
            with contextlib.redirect_stdout(buf_strict):
                rc_strict = matrix.main(["--m4-json", str(m4_p)])
            self.assertEqual(rc_strict, 1)
            strict_report = json.loads(buf_strict.getvalue())
            self.assertFalse(strict_report["pass"])
            self.assertEqual(strict_report["gates"]["m5_v18_hud"]["status"], "FAIL")
            self.assertEqual(strict_report["gates"]["m5_precapture"]["status"], "FAIL")

            # Partial mode must pass when all supplied gates are green
            buf_partial = io.StringIO()
            with contextlib.redirect_stdout(buf_partial):
                rc_partial = matrix.main(["--m4-json", str(m4_p), "--allow-partial"])
            self.assertEqual(rc_partial, 0)
            partial_report = json.loads(buf_partial.getvalue())
            self.assertTrue(partial_report["pass"])
            self.assertTrue(partial_report["allow_partial"])
            self.assertEqual(partial_report["gates"]["m4"]["status"], "PASS")
            self.assertEqual(partial_report["gates"]["m5_v18_hud"]["status"], "SKIPPED")
            self.assertEqual(partial_report["gates"]["m5_precapture"]["status"], "SKIPPED")

    def test_allow_partial_fails_with_zero_inputs(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = matrix.main(["--allow-partial"])
        self.assertEqual(rc, 1)
        out = json.loads(buf.getvalue())
        self.assertFalse(out["pass"])
        self.assertTrue(any("no input JSON" in e for e in out["errors"]))

    def test_cli_json_and_markdown_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m4_p = self._write_json(tmp_dir, "m4.json", _make_clean_m4_payload())
            hud_p = self._write_json(tmp_dir, "hud.json", _make_clean_hud_payload())
            v11_p = self._write_json(tmp_dir, "v11.json", _make_clean_v11_payload())
            json_out = tmp_dir / "out" / "matrix.json"
            md_out = tmp_dir / "out" / "matrix.md"

            rc = matrix.main(
                [
                    "--m4-json",
                    str(m4_p),
                    "--hud-json",
                    str(hud_p),
                    "--v11-json",
                    str(v11_p),
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(json_out.is_file())
            self.assertTrue(md_out.is_file())

            saved_json = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertTrue(saved_json["pass"])
            self.assertEqual(saved_json["verdict"], "DOD_PASS")
            self.assertEqual(saved_json["schema"], matrix.SCHEMA_VERSION)

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# M4/M5 DoD Regression Matrix & Gate Summary", md_text)
            self.assertIn("**VERDICT: DOD_PASS**", md_text)
            self.assertIn("| Gate | Status | Details |", md_text)
            self.assertIn("M5-C15/C30 Pre-Capture 6-Scenario Breakdown", md_text)
            for sc in ("1+1", "3+1", "15+3", "cancel", "early-full", "wrap"):
                self.assertIn(f"| `{sc}` |", md_text)

    def test_hud_diff_optional_gate_and_corroboration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # HUD report with 4-mode check only (no per_mode_roi_diff or comparison)
            hud_data = _make_clean_hud_payload()
            hud_data["per_mode_roi_diff"] = None
            hud_data["comparison"] = None
            hud_p = self._write_json(tmp_dir, "hud_modes_only.json", hud_data)
            diff_p = self._write_json(tmp_dir, "hud_diff.json", _make_clean_hud_diff_payload())

            # With --hud-diff-json, ROI diff > 0 is corroborated and passes
            report_ok = matrix.aggregate_matrix(
                hud_json=hud_p,
                hud_diff_json=diff_p,
                allow_partial=True,
            )
            self.assertTrue(report_ok["pass"])
            self.assertTrue(report_ok["gates"]["m5_v18_hud"]["metrics"]["roi_diff_verified"])
            self.assertEqual(report_ok["gates"]["hud_diff"]["status"], "PASS")

            # Identical frames in hud_diff must fail
            bad_diff = _make_clean_hud_diff_payload()
            bad_diff["frame_identical"] = True
            bad_diff["pass"] = False
            bad_diff["rois"]["right_battery"]["diff_pixels"] = 0
            bad_diff_p = self._write_json(tmp_dir, "hud_diff_bad.json", bad_diff)

            report_bad = matrix.aggregate_matrix(
                hud_json=hud_p,
                hud_diff_json=bad_diff_p,
                allow_partial=True,
            )
            self.assertFalse(report_bad["pass"])
            self.assertEqual(report_bad["gates"]["hud_diff"]["status"], "FAIL")

    def test_privacy_leak_detection_generic_drive_and_mount_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            v11_data = _make_clean_v11_payload()
            v11_data["out_dir"] = r"D:\private_runs\m5"
            v11_data["stages"]["precapture_ladder"]["extra_mount"] = "/mnt/c/work/sd.img"
            v11_data["stages"]["precapture_ladder"]["extra_mac"] = "/Users/alice/run"
            v11_p = self._write_json(tmp_dir, "v11_generic_leak.json", v11_data)

            report = matrix.aggregate_matrix(v11_json=v11_p, allow_partial=True)
            self.assertFalse(report["pass"])
            self.assertFalse(report["privacy_clean"])
            patterns = {item["pattern"] for item in report["privacy_leaks"]}
            self.assertEqual(patterns, {"WIN_DRIVE:", "/mnt/<drive>/", "/Users/"})

    def test_e2e_v11_full_verify_dry_run_into_regression_matrix_passes(self) -> None:
        import m5_v11_full_verify as full_verify

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            v11_json = tmp_dir / "v11_dry_run.json"
            v11_rc = full_verify.main(
                [
                    "--dry-run",
                    "--out-dir", str(tmp_dir / "run_out"),
                    "--json-out", str(v11_json),
                ]
            )
            self.assertEqual(v11_rc, 0)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = matrix.main(["--v11-json", str(v11_json), "--allow-partial"])
            self.assertEqual(rc, 0, buf.getvalue())
            out = json.loads(buf.getvalue())
            self.assertTrue(out["pass"])
            self.assertTrue(out["privacy_clean"])
            self.assertEqual(out["privacy_leaks"], [])
            self.assertEqual(out["gates"]["privacy"]["status"], "PASS")
            self.assertEqual(out["gates"]["m5_precapture"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
