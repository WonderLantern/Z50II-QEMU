#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_precapture_runner.py."""

from __future__ import annotations

import contextlib
import io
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

import m5_precapture_runner as runner


class TestM5PreCaptureRunner(unittest.TestCase):
    def test_dry_run_all_six_scenarios_pass_with_json_and_markdown(self) -> None:
        expected_cases = (
            ("1+1", 2, 0.4, 0.35, ["half", "half+full", ""]),
            ("3+1", 4, 0.8, 0.35, ["half", "half+full", ""]),
            ("15+3", 18, 1.5, 0.35, ["half", "half+full", ""]),
            ("cancel", 0, 0.8, 0.0, ["half", ""]),
            ("early-full", 2, 0.1, 0.35, ["half", "half+full", ""]),
            ("wrap", 16, 3.0, 0.35, ["half", "half+full", ""]),
        )
        for scenario, expected_nef, half_s, full_s, expected_keys in expected_cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                out_dir = root / f"run-{scenario}"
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
                self.assertEqual(code, 0, f"scenario {scenario} failed")
                self.assertTrue(json_path.is_file())
                self.assertTrue(md_path.is_file())

                report = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertEqual(report["schema"], "z502-c103-m5-precapture-report/1")
                self.assertEqual(report["scenario"], scenario)
                self.assertTrue(report["dry_run"])
                self.assertTrue(report["pass"], report)
                self.assertTrue(report["pre_hud_ok"])
                self.assertTrue(report["shutter_ok"])
                self.assertTrue(report["post_hud_ok"])
                self.assertTrue(report["export_ok"])
                self.assertTrue(report["audit_ok"])
                self.assertEqual(report["errors"], [])

                self.assertAlmostEqual(report["timings"]["half_hold_s"], half_s)
                self.assertAlmostEqual(report["timings"]["full_hold_s"], full_s)
                self.assertAlmostEqual(report["timings"]["post_wait_s"], 2.0)

                self.assertEqual(report["shutter"]["key_sequence"], expected_keys)
                self.assertTrue(report["shutter"]["shutter_released"])

                self.assertEqual(report["export"]["nef_count"], expected_nef)
                self.assertEqual(report["export"]["jpg_count"], 0)
                self.assertEqual(report["audit"]["nef_count"], expected_nef)
                self.assertEqual(report["audit"]["jpg_count"], 0)
                self.assertTrue(report["audit"]["sequence_contiguous"])
                self.assertEqual(report["audit"]["unique_sha256_count"], expected_nef)

                self.assertEqual(
                    [step["name"] for step in report["steps"]],
                    ["pre_hud", "shutter_sequence", "post_hud", "sd_export", "plugin_audit"],
                )
                self.assertTrue(all(step["ok"] for step in report["steps"]))

                md_text = md_path.read_text(encoding="utf-8")
                self.assertIn("**VERDICT: PASS**", md_text)
                self.assertIn(f"- **Scenario**: `{scenario}`", md_text)
                self.assertIn("| `pre_hud_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `shutter_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `post_hud_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `export_ok` | **PASS** | `true` |", md_text)
                self.assertIn("| `audit_ok` | **PASS** | `true` |", md_text)
                self.assertIn(f"`nef_count={expected_nef}`", md_text)
                self.assertIn("`jpg_count=0`", md_text)
                self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", md_text))

    def test_negative_cancel_leaked_nef_or_jpg_fails(self) -> None:
        leak_cases = (
            ("leaked-nef", 1, 0),
            ("leaked-jpg", 0, 1),
        )
        for label, nef_count, jpg_count in leak_cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                sd_img = runner.build_scenario_sd_image(
                    root / f"{label}.img",
                    nef_count=nef_count,
                    jpg_count=jpg_count,
                )
                json_path = root / f"{label}.json"
                code = runner.main(
                    [
                        "--scenario",
                        "cancel",
                        "--dry-run",
                        "--sd-image",
                        str(sd_img),
                        "--out-dir",
                        str(root / "run"),
                        "--json-out",
                        str(json_path),
                    ]
                )
                self.assertEqual(code, 1)
                report = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertFalse(report["pass"])
                self.assertTrue(report["pre_hud_ok"])
                self.assertTrue(report["shutter_ok"])
                self.assertTrue(report["post_hud_ok"])
                self.assertTrue(report["export_ok"])
                self.assertFalse(report["audit_ok"])
                self.assertEqual(report["shutter"]["key_sequence"], ["half", ""])

    def test_negative_15_plus_3_fails_on_mixed_jpg_or_short_nef_count(self) -> None:
        cases = (
            ("mixed-jpg", 18, 1, "RAW-only violation"),
            ("short-nef", 17, 0, "expected exactly 18 NEF, found 17"),
        )
        for label, nef_count, jpg_count, expected_error in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                sd_img = runner.build_scenario_sd_image(
                    root / f"{label}.img",
                    nef_count=nef_count,
                    jpg_count=jpg_count,
                )
                json_path = root / f"{label}.json"
                md_path = root / f"{label}.md"
                code = runner.main(
                    [
                        "--scenario",
                        "15+3",
                        "--dry-run",
                        "--sd-image",
                        str(sd_img),
                        "--out-dir",
                        str(root / "run"),
                        "--json-out",
                        str(json_path),
                        "--md-out",
                        str(md_path),
                    ]
                )
                self.assertEqual(code, 1)
                report = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertFalse(report["pass"])
                self.assertTrue(report["export_ok"])
                self.assertFalse(report["audit_ok"])
                self.assertTrue(
                    any(expected_error in err for err in report["errors"]),
                    report["errors"],
                )
                md_text = md_path.read_text(encoding="utf-8")
                self.assertIn("**VERDICT: FAIL**", md_text)
                self.assertIn("| `audit_ok` | **FAIL** | `false` |", md_text)

    def test_negative_post_hud_err_hash_fails_and_releases_shutter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_frame = runner.make_ppm_frame(stripe_row=8)
            err_frame = runner.make_ppm_frame(
                color=(180, 20, 20), accent=(255, 255, 255), stripe_row=24
            )
            mock_qmp = runner.MockQmp(pre_frame=good_frame, post_frame=err_frame)
            json_path = root / "err-report.json"

            real_sha256 = runner._sha256_bytes

            def fake_sha256(data: bytes) -> str:
                if data == err_frame:
                    return "84adbe84e6da" + ("0" * 52)
                return real_sha256(data)

            with (
                patch.object(runner, "MockQmp", return_value=mock_qmp),
                patch.object(runner, "_sha256_bytes", side_effect=fake_sha256),
            ):
                code = runner.main(
                    [
                        "--scenario",
                        "1+1",
                        "--dry-run",
                        "--out-dir",
                        str(root / "run-err"),
                        "--json-out",
                        str(json_path),
                    ]
                )

            self.assertEqual(code, 1)
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertFalse(report["pass"])
            self.assertTrue(report["pre_hud_ok"])
            self.assertTrue(report["shutter_ok"])
            self.assertFalse(report["post_hud_ok"])
            self.assertTrue(report["post_hud"]["is_err"])
            self.assertTrue(report["post_hud"]["sha256"].startswith("84adbe84e6da"))
            self.assertEqual(mock_qmp.key_history, ["half", "half+full", ""])
            self.assertEqual(mock_qmp.properties["mcu-keys"], "")
            self.assertTrue(report["shutter"]["shutter_released"])

    def test_negative_post_hud_black_screen_fails_and_releases_shutter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_frame = runner.make_ppm_frame(stripe_row=10)
            black_frame = runner.make_black_ppm_frame()
            mock_qmp = runner.MockQmp(pre_frame=good_frame, post_frame=black_frame)
            json_path = root / "black-report.json"

            with patch.object(runner, "MockQmp", return_value=mock_qmp):
                code = runner.main(
                    [
                        "--scenario",
                        "3+1",
                        "--dry-run",
                        "--out-dir",
                        str(root / "run-black"),
                        "--json-out",
                        str(json_path),
                    ]
                )

            self.assertEqual(code, 1)
            report = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertFalse(report["pass"])
            self.assertTrue(report["pre_hud_ok"])
            self.assertTrue(report["shutter_ok"])
            self.assertFalse(report["post_hud_ok"])
            self.assertTrue(report["post_hud"]["is_black"])
            self.assertEqual(mock_qmp.key_history, ["half", "half+full", ""])
            self.assertEqual(mock_qmp.properties["mcu-keys"], "")
            self.assertTrue(report["shutter"]["shutter_released"])

    def test_shutter_release_still_sent_in_finally_when_full_press_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mock_qmp = runner.MockQmp(fail_on_key="half+full")
            report = runner.run_precapture(
                scenario="1+1",
                out_dir=root / "run-finally",
                dry_run=True,
                qmp_client=mock_qmp,
            )
            self.assertFalse(report["pass"])
            self.assertFalse(report["shutter_ok"])
            self.assertTrue(report["shutter"]["shutter_released"])
            self.assertEqual(mock_qmp.key_history, ["half", "half+full", ""])
            self.assertEqual(mock_qmp.properties["mcu-keys"], "")

    def test_negative_missing_required_args_without_dry_run_exits_nonzero(self) -> None:
        arg_sets = (
            ["--scenario", "1+1"],
            ["--scenario", "1+1", "--qmp-socket", "tcp:127.0.0.1:4444"],
            ["--scenario", "1+1", "--sd-image", "card.img"],
        )
        for argv in arg_sets:
            with self.subTest(argv=argv):
                stderr = io.StringIO()
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as ctx:
                        runner.main(argv)
                self.assertNotEqual(ctx.exception.code, 0)
                self.assertIn("--dry-run", stderr.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
