#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for tools/camera_macro.py (M6-3j declarative QMP macro engine)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import camera_macro
from z502_webui.qmp_client import QmpError


class _FaultInjectingQmp(camera_macro.MockQmpClient):
    """Mock QMP client that raises QmpError on a chosen command after a trigger."""

    def __init__(self, fail_on_command: str, fail_after_calls: int = 1) -> None:
        super().__init__()
        self.fail_on_command = fail_on_command
        self.fail_after_calls = fail_after_calls
        self._matching_calls = 0

    def execute(self, command: str, arguments=None):
        if command == self.fail_on_command:
            self._matching_calls += 1
            if self._matching_calls >= self.fail_after_calls:
                self.history.append((command, arguments))
                raise QmpError(f"Injected QMP failure on {command}")
        return super().execute(command, arguments)


class TestCameraMacroEngine(unittest.TestCase):
    """Comprehensive pure-Python unit tests for tools/camera_macro.py."""

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            rc = camera_macro.main(argv)
        return rc, stdout_buf.getvalue(), stderr_buf.getvalue()

    def test_01_all_five_presets_validate_and_dry_run(self) -> None:
        expected_presets = (
            "enter-hud-m",
            "menu-roundtrip",
            "i-menu-roundtrip",
            "shutter-single",
            "precapture-15-3",
            "disp-cycle-4",
        )
        self.assertEqual(set(camera_macro.PRESETS.keys()), set(expected_presets))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for preset in expected_presets:
                rc_val, out_val, err_val = self._run_cli(
                    ["--preset", preset, "--validate-only"]
                )
                self.assertEqual(rc_val, 0, f"{preset} validate failed: {err_val}")
                self.assertIn("VALID:", out_val)

                out_dir = root / preset / "frames"
                json_out = root / preset / "report.json"
                md_out = root / preset / "report.md"
                rc_run, out_run, err_run = self._run_cli(
                    [
                        "--preset",
                        preset,
                        "--dry-run",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(json_out),
                        "--md-out",
                        str(md_out),
                    ]
                )
                self.assertEqual(rc_run, 0, f"{preset} dry-run failed: {err_run}")
                self.assertIn("PASS:", out_run)
                self.assertTrue(json_out.is_file())
                self.assertTrue(md_out.is_file())

                report = json.loads(json_out.read_text(encoding="utf-8"))
                self.assertEqual(report["status"], "pass")
                self.assertEqual(report["macro_name"], preset)
                self.assertTrue(report["dry_run"])
                self.assertTrue(report["cleanup_keys_released"])
                self.assertEqual(report["steps_failed"], 0)
                self.assertEqual(report["steps_passed"], report["steps_total"])
                self.assertGreater(len(list(out_dir.glob("*.ppm"))), 0)

    def test_02_custom_macro_all_actions_and_reports(self) -> None:
        custom_macro = {
            "name": "full-ui-flow",
            "description": "Exercise mode, key, touch, eye, wait_frame_change, assert_not_err, screendump",
            "steps": [
                {"action": "mode", "mode": "A"},
                {"action": "eye", "position": "near"},
                {"action": "key", "key": "menu", "hold_s": 0.1},
                {"action": "touch", "x": 360, "y": 240, "hold_s": 0.1},
                {"action": "sleep", "seconds": 0.05},
                {"action": "wait_frame_change", "timeout_s": 2.0, "poll_s": 0.05, "label": "after-touch"},
                {"action": "assert_not_err", "label": "hud-check"},
                {"action": "eye", "position": "far"},
                {"action": "screendump", "label": "final-shot"},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "custom.json"
            macro_path.write_text(json.dumps(custom_macro, indent=2), encoding="utf-8")
            out_dir = root / "frames"
            json_out = root / "trace.json"
            md_out = root / "trace.md"

            rc, out, err = self._run_cli(
                [
                    "--macro",
                    str(macro_path),
                    "--dry-run",
                    "--out-dir",
                    str(out_dir),
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(rc, 0, f"Custom macro failed: {err}")
            self.assertIn("PASS: full-ui-flow", out)

            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["steps_total"], 9)
            self.assertEqual(report["steps_passed"], 9)
            self.assertTrue(report["cleanup_keys_released"])

            actions_seen = [step["action"] for step in report["steps"]]
            self.assertEqual(
                actions_seen,
                [
                    "mode",
                    "eye",
                    "key",
                    "touch",
                    "sleep",
                    "wait_frame_change",
                    "assert_not_err",
                    "eye",
                    "screendump",
                ],
            )
            final_step = report["steps"][-1]
            self.assertIsNotNone(final_step["frame_sha256"])
            self.assertEqual(len(final_step["frame_sha256"]), 64)
            self.assertTrue(Path(final_step["frame_path"]).is_file())

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# Camera Macro Report: full-ui-flow", md_text)
            self.assertIn("`PASS`", md_text)
            self.assertIn("`screendump`", md_text)

    def test_03_assert_not_err_fails_on_known_err_hash_and_releases_keys(self) -> None:
        macro = {
            "name": "err-hash-guard",
            "steps": [
                {"action": "keys_set", "keys": "half"},
                {"action": "assert_not_err", "label": "err-frame"},
            ],
        }
        err_hash = "84adbe84e6da" + ("0" * 52)
        qmp = camera_macro.MockQmpClient()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "err.json"
            macro_path.write_text(json.dumps(macro), encoding="utf-8")
            json_out = root / "err_report.json"

            with (
                mock.patch.object(camera_macro, "MockQmpClient", return_value=qmp),
                mock.patch.object(camera_macro, "sha256_bytes", return_value=err_hash),
            ):
                rc, _, err = self._run_cli(
                    [
                        "--macro",
                        str(macro_path),
                        "--dry-run",
                        "--out-dir",
                        str(root / "frames"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            self.assertIn("84adbe84e6da", err)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertTrue(report["cleanup_keys_released"])
            self.assertEqual(qmp.properties["mcu-keys"], "")
            # Confirm final qom-set in history explicitly cleared mcu-keys
            key_sets = [
                args["value"]
                for cmd, args in qmp.history
                if cmd == "qom-set" and args and args.get("property") == "mcu-keys"
            ]
            self.assertEqual(key_sets, ["half", ""])

    def test_04_assert_not_err_fails_on_all_black_frame(self) -> None:
        macro = {
            "name": "black-frame-guard",
            "steps": [
                {"action": "assert_not_err", "label": "black-screen"},
            ],
        }
        qmp = camera_macro.MockQmpClient(black_frame=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "black.json"
            macro_path.write_text(json.dumps(macro), encoding="utf-8")
            json_out = root / "black_report.json"

            with mock.patch.object(camera_macro, "MockQmpClient", return_value=qmp):
                rc, _, err = self._run_cli(
                    [
                        "--macro",
                        str(macro_path),
                        "--dry-run",
                        "--out-dir",
                        str(root / "frames"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            self.assertIn("All-black frame detected", err)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertTrue(report["cleanup_keys_released"])

    def test_05_wait_frame_change_times_out_on_static_frame(self) -> None:
        macro = {
            "name": "static-timeout",
            "steps": [
                {"action": "screendump", "label": "baseline"},
                {"action": "wait_frame_change", "timeout_s": 0.05, "poll_s": 0.01, "label": "stuck"},
            ],
        }
        qmp = camera_macro.MockQmpClient(static_frame=True)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "static.json"
            macro_path.write_text(json.dumps(macro), encoding="utf-8")
            json_out = root / "timeout_report.json"

            with mock.patch.object(camera_macro, "MockQmpClient", return_value=qmp):
                rc, _, err = self._run_cli(
                    [
                        "--macro",
                        str(macro_path),
                        "--dry-run",
                        "--out-dir",
                        str(root / "frames"),
                        "--json-out",
                        str(json_out),
                    ]
                )

            self.assertEqual(rc, 1)
            self.assertIn("timed out", err)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertEqual(report["steps_passed"], 1)
            self.assertEqual(report["steps_failed"], 1)
            self.assertTrue(report["cleanup_keys_released"])

    def test_06_assert_hash_prefix_mismatch_fails(self) -> None:
        macro = {
            "name": "hash-mismatch",
            "steps": [
                {"action": "assert_hash_prefix", "prefix": "deadbeef1234", "label": "check-prefix"},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "mismatch.json"
            macro_path.write_text(json.dumps(macro), encoding="utf-8")
            json_out = root / "mismatch_report.json"

            rc, _, err = self._run_cli(
                [
                    "--macro",
                    str(macro_path),
                    "--dry-run",
                    "--out-dir",
                    str(root / "frames"),
                    "--json-out",
                    str(json_out),
                ]
            )

            self.assertEqual(rc, 1)
            self.assertIn("Hash prefix mismatch", err)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "fail")
            self.assertEqual(report["steps"][0]["action"], "assert_hash_prefix")

    def test_07_unknown_action_and_invalid_mode_fail_validate_only(self) -> None:
        bad_action = {
            "name": "bad-action",
            "steps": [{"action": "teleport", "target": "mars"}],
        }
        bad_mode = {
            "name": "bad-mode",
            "steps": [{"action": "mode", "mode": "HYPER_TURBO"}],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p1 = root / "bad_action.json"
            p2 = root / "bad_mode.json"
            p1.write_text(json.dumps(bad_action), encoding="utf-8")
            p2.write_text(json.dumps(bad_mode), encoding="utf-8")

            rc1, _, err1 = self._run_cli(["--macro", str(p1), "--validate-only"])
            self.assertEqual(rc1, 1)
            self.assertIn("unsupported action", err1)

            rc2, _, err2 = self._run_cli(["--macro", str(p2), "--validate-only"])
            self.assertEqual(rc2, 1)
            self.assertIn("invalid mode", err2)

    def test_08_missing_qmp_socket_without_dry_run_or_validate_only_exits_1(self) -> None:
        rc, _, err = self._run_cli(["--preset", "enter-hud-m"])
        self.assertEqual(rc, 1)
        self.assertIn("--qmp-socket", err)

    def test_09_keys_set_followed_by_exception_still_releases_shutter_in_finally(self) -> None:
        macro = {
            "name": "shutter-exception-cleanup",
            "steps": [
                {"action": "keys_set", "keys": "half+full"},
                {"action": "screendump", "label": "boom"},
            ],
        }
        faulty_qmp = _FaultInjectingQmp(fail_on_command="screendump", fail_after_calls=1)

        with tempfile.TemporaryDirectory() as tmp:
            report = camera_macro.run_macro(
                macro,
                faulty_qmp,
                Path(tmp) / "frames",
                dry_run=True,
            )

        self.assertEqual(report["status"], "fail")
        self.assertTrue(report["cleanup_keys_released"])
        self.assertIsNone(report["cleanup_error"])
        self.assertEqual(faulty_qmp.properties["mcu-keys"], "")
        key_sets = [
            args["value"]
            for cmd, args in faulty_qmp.history
            if cmd == "qom-set" and args and args.get("property") == "mcu-keys"
        ]
        self.assertEqual(key_sets, ["half+full", ""])

    def test_10_invalid_json_macro_file_exits_1_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.json"
            broken.write_text("{not valid json: [1, 2", encoding="utf-8")

            rc, _, err = self._run_cli(["--macro", str(broken), "--validate-only"])
            self.assertEqual(rc, 1)
            self.assertIn("Invalid JSON", err)

    def test_11_assert_hash_prefix_match_and_png_export(self) -> None:
        expected_ppm = camera_macro.make_synthetic_ppm(1)
        expected_prefix = camera_macro.sha256_bytes(expected_ppm)[:12]
        macro = {
            "name": "hash-match-png",
            "steps": [
                {"action": "assert_hash_prefix", "prefix": expected_prefix, "label": "frame-1"},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            macro_path = root / "match.json"
            macro_path.write_text(json.dumps(macro), encoding="utf-8")
            out_dir = root / "frames"
            json_out = root / "match.json.out"

            rc, _, err = self._run_cli(
                [
                    "--macro",
                    str(macro_path),
                    "--dry-run",
                    "--png",
                    "--out-dir",
                    str(out_dir),
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(rc, 0, f"Expected hash prefix match to pass: {err}")
            report = json.loads(json_out.read_text(encoding="utf-8"))
            png_path = Path(report["steps"][0]["frame_path"])
            self.assertEqual(png_path.suffix, ".png")
            self.assertTrue(png_path.is_file())
            self.assertTrue(png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_12_list_presets_and_missing_source_flag(self) -> None:
        rc_list, out_list, _ = self._run_cli(["--list-presets"])
        self.assertEqual(rc_list, 0)
        for preset in camera_macro.PRESETS:
            self.assertIn(preset, out_list)

        rc_none, _, err_none = self._run_cli(["--dry-run"])
        self.assertEqual(rc_none, 1)
        self.assertIn("--macro", err_none)


if __name__ == "__main__":
    unittest.main()
