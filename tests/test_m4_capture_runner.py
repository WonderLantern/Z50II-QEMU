#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained host unit tests for tools/m4_capture_runner.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import m4_capture_runner as runner


class TestM4CaptureRunner(unittest.TestCase):
    def test_dry_run_scenarios_pass_and_emit_json_report(self):
        cases = (
            ("jpg3", 3, 0),
            ("nef3", 0, 3),
            ("combo3x3", 3, 3),
        )
        for scenario, expected_jpg, expected_nef in cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                out_dir = root / f"run-{scenario}"
                report_path = root / f"report-{scenario}.json"

                code = runner.main(
                    [
                        "--scenario",
                        scenario,
                        "--dry-run",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(report_path),
                    ]
                )
                self.assertEqual(code, 0)
                self.assertTrue(report_path.is_file())

                report = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertEqual(report["schema"], "z502-c103-m4-capture-report/1")
                self.assertEqual(report["scenario"], scenario)
                self.assertTrue(report["dry_run"])
                self.assertTrue(report["pass"], report)
                self.assertTrue(report["capture_ok"])
                self.assertTrue(report["liveview_recovered"])
                self.assertTrue(report["export_ok"])
                self.assertTrue(report["audit_ok"])
                self.assertEqual(report["errors"], [])

                self.assertIsInstance(report["pre_hud_sha256"], str)
                self.assertEqual(len(report["pre_hud_sha256"]), 64)
                self.assertEqual(report["post_hud_sha256"], report["pre_hud_sha256"])

                self.assertEqual(len(report["shots"]), 3)
                for idx, shot in enumerate(report["shots"], 1):
                    self.assertEqual(shot["shot_index"], idx)
                    self.assertTrue(shot["recovered"])
                    self.assertFalse(shot["is_black"])
                    self.assertFalse(shot["is_err"])
                    self.assertEqual(len(shot["post_hud_sha256"]), 64)

                self.assertEqual(report["export"]["jpg_count"], expected_jpg)
                self.assertEqual(report["export"]["nef_count"], expected_nef)
                self.assertEqual(report["audit"]["jpg_count"], expected_jpg)
                self.assertEqual(report["audit"]["nef_count"], expected_nef)
                self.assertEqual(
                    [step["name"] for step in report["steps"]],
                    ["pre_capture_hud", "shutter_sequence", "sd_export", "media_audit"],
                )
                self.assertTrue(all(step["ok"] for step in report["steps"]))

    def test_post_capture_err_screen_fails_with_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "run-err"
            report_path = root / "report-err.json"
            good_hud = runner.make_ppm_frame(stripe_row=8)
            err_frame = runner.make_ppm_frame(
                color=(180, 20, 20), accent=(255, 255, 255), stripe_row=24
            )
            err_prefix = hashlib.sha256(err_frame).hexdigest()[:12]

            mock_qmp = runner.MockQmp(
                pre_frame=good_hud,
                post_frame_factory=lambda shot_idx: err_frame if shot_idx == 2 else good_hud,
            )

            with patch.object(runner, "MockQmp", return_value=mock_qmp):
                code = runner.main(
                    [
                        "--scenario",
                        "jpg3",
                        "--dry-run",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(report_path),
                        "--err-hashes",
                        f"{','.join(runner.DEFAULT_ERR_HASHES)},{err_prefix}",
                    ]
                )

            self.assertNotEqual(code, 0)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertFalse(report["pass"])
            self.assertTrue(report["capture_ok"])
            self.assertFalse(report["liveview_recovered"])
            self.assertTrue(report["shots"][0]["recovered"])
            self.assertFalse(report["shots"][1]["recovered"])
            self.assertTrue(report["shots"][1]["is_err"])
            self.assertTrue(any("Err screen" in err for err in report["errors"]))
            self.assertEqual(
                mock_qmp.key_history,
                ["half", "half+full", "", "half", "half+full", "", "half", "half+full", ""],
            )

    def test_post_capture_black_screen_fails_liveview_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_hud = runner.make_ppm_frame(stripe_row=10)
            black_frame = runner.make_black_ppm_frame()
            mock_qmp = runner.MockQmp(
                pre_frame=good_hud,
                post_frame_factory=lambda shot_idx: black_frame if shot_idx == 1 else good_hud,
            )
            report = runner.run_capture(
                scenario="nef3",
                out_dir=root / "run-black",
                dry_run=True,
                qmp_client=mock_qmp,
            )
            self.assertFalse(report["pass"])
            self.assertFalse(report["liveview_recovered"])
            self.assertTrue(report["shots"][0]["is_black"])
            self.assertFalse(report["shots"][0]["recovered"])

    def test_insufficient_exported_media_fails_audit_and_exits_nonzero(self):
        cases = (
            ("jpg3", 2, 0),
            ("nef3", 0, 2),
            ("combo3x3", 3, 2),
        )
        for scenario, actual_jpg, actual_nef in cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                sd_img = runner.build_scenario_sd_image(
                    root / "short_card.img",
                    jpg_count=actual_jpg,
                    nef_count=actual_nef,
                )
                report_path = root / "short_report.json"

                code = runner.main(
                    [
                        "--scenario",
                        scenario,
                        "--dry-run",
                        "--sd-image",
                        str(sd_img),
                        "--out-dir",
                        str(root / "run-short"),
                        "--json-out",
                        str(report_path),
                    ]
                )
                self.assertNotEqual(code, 0)
                report = json.loads(report_path.read_text(encoding="utf-8"))
                self.assertFalse(report["pass"])
                self.assertTrue(report["capture_ok"])
                self.assertTrue(report["liveview_recovered"])
                self.assertTrue(report["export_ok"])
                self.assertFalse(report["audit_ok"])
                self.assertEqual(report["export"]["jpg_count"], actual_jpg)
                self.assertEqual(report["export"]["nef_count"], actual_nef)
                self.assertTrue(any("minimum" in err for err in report["errors"]), report["errors"])

    def test_dry_run_emits_markdown_report_without_private_paths(self):
        cases = (
            ("jpg3", 3, 0),
            ("nef3", 0, 3),
            ("combo3x3", 3, 3),
        )
        for scenario, expected_jpg, expected_nef in cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                out_dir = root / f"run-md-{scenario}"
                json_path = root / f"report-{scenario}.json"
                md_path = root / f"report-{scenario}.md"

                code = runner.main(
                    [
                        "--scenario",
                        scenario,
                        "--dry-run",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(json_path),
                        "--md-out",
                        str(md_path),
                    ]
                )
                self.assertEqual(code, 0)
                self.assertTrue(md_path.is_file())

                report = json.loads(json_path.read_text(encoding="utf-8"))
                md_text = md_path.read_text(encoding="utf-8")

                self.assertIn("**VERDICT: PASS**", md_text)
                self.assertIn(f"- **Scenario**: `{scenario}`", md_text)
                self.assertIn("| `capture_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `liveview_recovered` | **PASS** | `true` |", md_text)
                self.assertIn("| `export_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `audit_ok` | **PASS** | `true` |", md_text)
                self.assertIn(f"- **`jpg_count`**: `{expected_jpg}`", md_text)
                self.assertIn(f"- **`nef_count`**: `{expected_nef}`", md_text)
                self.assertIn("## Per-Shot HUD SHA-256 & Timing", md_text)
                self.assertIn("| Shot | Status | Recovered | Matches Pre-HUD | Err | Black | Post-HUD SHA-256 | Duration (s) |", md_text)
                for shot in report["shots"]:
                    self.assertIn(f"`{shot['post_hud_sha256']}`", md_text)
                    self.assertIn(f"| {shot['duration_s']:.4f} |", md_text)

                for secret in (
                    str(root),
                    str(root.resolve()),
                    str(out_dir),
                    str(out_dir.resolve()),
                    str(runner.REPO_ROOT),
                ):
                    self.assertNotIn(secret, md_text)
                self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", md_text))

    def test_err_screen_failure_emits_markdown_report_and_exits_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "run-md-err"
            json_path = root / "report-err.json"
            md_path = root / "report-err.md"
            good_hud = runner.make_ppm_frame(stripe_row=8)
            err_frame = runner.make_ppm_frame(
                color=(180, 20, 20), accent=(255, 255, 255), stripe_row=24
            )
            err_sha = hashlib.sha256(err_frame).hexdigest()
            err_prefix = err_sha[:12]

            mock_qmp = runner.MockQmp(
                pre_frame=good_hud,
                post_frame_factory=lambda shot_idx: err_frame if shot_idx == 2 else good_hud,
            )

            with patch.object(runner, "MockQmp", return_value=mock_qmp):
                code = runner.main(
                    [
                        "--scenario",
                        "jpg3",
                        "--dry-run",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(json_path),
                        "--md-out",
                        str(md_path),
                        "--err-hashes",
                        f"{','.join(runner.DEFAULT_ERR_HASHES)},{err_prefix}",
                    ]
                )

            self.assertEqual(code, 1)
            self.assertTrue(md_path.is_file())
            report = json.loads(json_path.read_text(encoding="utf-8"))
            md_text = md_path.read_text(encoding="utf-8")

            self.assertIn("**VERDICT: FAIL**", md_text)
            self.assertIn("- **Scenario**: `jpg3`", md_text)
            self.assertIn("| `capture_ok` | **PASS** | `true` |", md_text)
            self.assertIn("| `liveview_recovered` | **FAIL** | `false` |", md_text)
            self.assertIn("| `export_ok` | **PASS** | `true` |", md_text)
            self.assertIn("| `audit_ok` | **PASS** | `true` |", md_text)
            self.assertIn("- **`jpg_count`**: `3`", md_text)
            self.assertIn("- **`nef_count`**: `0`", md_text)
            self.assertIn(f"`{err_sha}`", md_text)
            self.assertIn("| 2 | **FAIL** | `false` | `false` | `true` | `false` |", md_text)
            self.assertIn("Err screen", md_text)
            for shot in report["shots"]:
                self.assertIn(f"| {shot['duration_s']:.4f} |", md_text)

            for secret in (
                str(root),
                str(root.resolve()),
                str(out_dir),
                str(out_dir.resolve()),
                str(runner.REPO_ROOT),
            ):
                self.assertNotIn(secret, md_text)
            self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", md_text))


if __name__ == "__main__":
    unittest.main(verbosity=2)
