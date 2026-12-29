#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline unit tests for tests/m5_v11_precapture_live.py."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = REPO_ROOT / "tests"
TOOLS_DIR = REPO_ROOT / "tools"
for entry in (REPO_ROOT, TESTS_DIR, TOOLS_DIR):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import m5_precapture_timing_audit as timing_audit
import m5_v11_precapture_live as live_runner


class TestM5V11PreCaptureLive(unittest.TestCase):
    def test_all_six_scenario_plans_for_c15_and_c30(self) -> None:
        expected_meta = {
            "1+1": (2, 2, True, ["half", "half+full", ""]),
            "3+1": (4, 4, True, ["half", "half+full", ""]),
            "15+3": (18, 18, True, ["half", "half+full", ""]),
            "cancel": (0, 0, False, ["half", ""]),
            "early-full": (None, 1, True, ["half", "half+full", ""]),
            "wrap": (None, 2, True, ["half", "half+full", ""]),
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_decoder = root / "he_decode.exe"
            for mode, expected_hsfc in (("C15", 6), ("C30", 3)):
                for scenario, (exact_nef, min_nef, _, keys) in expected_meta.items():
                    with self.subTest(mode=mode, scenario=scenario):
                        plan = live_runner.build_scenario_plan(
                            mode,
                            scenario,
                            run_root=root / mode.lower(),
                            eg_patch=root / "eg_v11.bi",
                            sd_seed=root / "sd_seed.img",
                            nand_seed=root / "nand_seed.img",
                            nef_decoder_exe=fake_decoder,
                            require_nef_pixels=True,
                        )
                        self.assertEqual(plan["mode"], mode)
                        self.assertEqual(plan["expected_hsfc_mode"], expected_hsfc)
                        self.assertFalse(plan["guest_writes"])
                        self.assertEqual(plan["mcu_mode"], "stm32f4-native")
                        self.assertEqual(plan["expected_nef"], exact_nef)
                        self.assertEqual(plan["min_nef"], min_nef)
                        self.assertEqual(plan["max_jpg"], 0)
                        self.assertEqual(plan["key_sequence"], keys)
                        self.assertIn(f"i-menu-{mode}", plan["menu_path"])

                        plugin_cmd = plan["plugin_audit_cmd"]
                        self.assertIn("--scenario", plugin_cmd)
                        self.assertIn(scenario, plugin_cmd)
                        self.assertIn("--nef-decoder-exe", plugin_cmd)
                        self.assertIn(str(fake_decoder), plugin_cmd)
                        self.assertIn("--require-nef-pixels", plugin_cmd)

                        timing_cmd = plan["timing_audit_cmd"]
                        self.assertIn("--trace", timing_cmd)
                        self.assertIn("--scenario", timing_cmd)
                        self.assertIn(scenario, timing_cmd)

    def test_isolated_sd_and_nand_copies_prevent_cross_scenario_pollution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sd_seed = root / "sd_seed.img"
            nand_seed = root / "nand_seed.img"
            sd_seed.write_bytes(b"SEED_FAT32_4G_HEADER" * 16)
            nand_seed.write_bytes(b"SEED_NAND_PROV_DATA" * 16)

            sd_copies: list[Path] = []
            nand_copies: list[Path] = []
            for scenario in live_runner.SCENARIO_ORDER:
                card_copy, nand_copy = live_runner.prepare_scenario_copies(
                    sd_seed,
                    nand_seed,
                    root / "runs" / f"c15-{scenario}",
                )
                sd_copies.append(card_copy)
                nand_copies.append(nand_copy)

            self.assertEqual(len(set(sd_copies)), 6)
            self.assertEqual(len(set(nand_copies)), 6)

            # Mutate the first scenario's SD copy and verify seed + other scenarios stay untouched.
            sd_copies[0].write_bytes(b"DIRTY_SCENARIO_0_WRITE")
            self.assertEqual(sd_seed.read_bytes(), b"SEED_FAT32_4G_HEADER" * 16)
            for other in sd_copies[1:]:
                self.assertEqual(other.read_bytes(), b"SEED_FAT32_4G_HEADER" * 16)

    def test_timeline_json_schema_and_direct_timing_audit_compatibility(self) -> None:
        required_phase_keys = (
            "half_press_ns",
            "pre_ready_ns",
            "full_press_ns",
            "release_ns",
            "finish_ns",
        )
        for mode in ("C15", "C30"):
            for scenario in live_runner.SCENARIO_ORDER:
                with self.subTest(mode=mode, scenario=scenario):
                    timeline = live_runner.synthesize_timeline_for_dry_run(mode, scenario)
                    for key in required_phase_keys:
                        self.assertIn(key, timeline)
                    self.assertEqual(timeline["clock_domain"], "virtual_ns")
                    self.assertEqual(timeline["schema_version"], "m4-5y-v2")
                    self.assertFalse(timeline["guest_writes"])
                    self.assertLess(timeline["half_press_ns"], timeline["pre_ready_ns"])
                    if scenario == "cancel":
                        self.assertIsNone(timeline["full_press_ns"])
                        self.assertEqual(timeline["full_triggers"], [])
                        self.assertLess(timeline["pre_ready_ns"], timeline["release_ns"])
                    else:
                        self.assertIsInstance(timeline["full_press_ns"], int)
                        self.assertLess(timeline["pre_ready_ns"], timeline["full_press_ns"])
                        self.assertLess(timeline["full_press_ns"], timeline["release_ns"])
                    self.assertLess(timeline["release_ns"], timeline["finish_ns"])

                    # Feed directly into tools/m5_precapture_timing_audit.py
                    audit_report = timing_audit.audit_trace(timeline, scenario=scenario)
                    self.assertTrue(audit_report["passed"], audit_report)
                    self.assertEqual(audit_report["violations"], [])

    def test_dry_run_and_plan_only_all_scenarios_cli(self) -> None:
        for flag in ("--dry-run", "--plan-only"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                out_dir = root / "out"
                json_out = root / "summary.json"
                decoder = root / "he_decode.exe"
                code = live_runner.main(
                    [
                        "--mode",
                        "C30",
                        "--scenario",
                        "all",
                        "--nef-decoder-exe",
                        str(decoder),
                        "--require-nef-pixels",
                        "--out-dir",
                        str(out_dir),
                        "--json-out",
                        str(json_out),
                        flag,
                    ]
                )
                self.assertEqual(code, 0)
                self.assertTrue(json_out.is_file())
                raw_text = json_out.read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"[C-Zc-z]:[\\/]", raw_text))
                summary = json.loads(raw_text)
                self.assertTrue(summary["pass"])
                self.assertTrue(summary["dry_run"])
                self.assertFalse(summary["guest_writes"])
                self.assertEqual(summary["mode"], "C30")
                self.assertEqual(summary["scenarios_run"], list(live_runner.SCENARIO_ORDER))
                self.assertEqual(len(summary["results"]), 6)

                for item in summary["results"]:
                    self.assertTrue(item["pass"])
                    self.assertEqual(item["timing_audit_status"], "PASS")
                    self.assertEqual(item["timing_audit_violations"], 0)
                    self.assertIn("--require-nef-pixels", item["plugin_audit_cmd_preview"])
                    self.assertIn("--nef-decoder-exe", item["plugin_audit_cmd_preview"])

                # Verify each scenario wrote its own timeline.json and timing_audit.json
                for scenario in live_runner.SCENARIO_ORDER:
                    scen_dir = out_dir / f"c30-{scenario}"
                    self.assertTrue((scen_dir / "timeline.json").is_file())
                    self.assertTrue((scen_dir / "timing_audit.json").is_file())

    def test_safe_qmp_cleanup_handles_broken_pipe(self) -> None:
        class _DeadMonitor:
            def __init__(self) -> None:
                self.keys_calls: list[str] = []

            def request(self, action: str, **arguments):
                raise BrokenPipeError("[Errno 32] Broken pipe")

            def keys(self, value: str) -> None:
                self.keys_calls.append(value)
                raise BrokenPipeError("[Errno 32] Broken pipe")

        monitor = _DeadMonitor()
        release_ns = live_runner._safe_qmp_cleanup(monitor, 0)
        self.assertEqual(release_ns, 0)
        self.assertEqual(monitor.keys_calls, [""])

        release_ns = live_runner._safe_qmp_cleanup(monitor, 123456)
        self.assertEqual(release_ns, 123456)
        self.assertEqual(monitor.keys_calls, ["", ""])

    def test_full_press_poll_interval_avoids_qmp_storm(self) -> None:
        self.assertGreaterEqual(live_runner.FULL_PRESS_POLL_S, 0.005)
        self.assertLessEqual(live_runner.FULL_PRESS_POLL_S, 0.02)

    def test_drain_idle_mismatch_bailout_prevents_auto_off(self) -> None:
        current = {"nef_count": 17, "jpg_count": 0}
        limit = 30_000_000_000
        since, abort = live_runner._should_abort_idle_mismatch(
            hud_ready=True, current=current, count_ok=False,
            mismatch_since_ns=None, now_ns=10_000_000_000, limit_ns=limit,
        )
        self.assertEqual(since, 10_000_000_000)
        self.assertFalse(abort)

        # Active SD flush advances virtual time slowly; must not abort early.
        since, abort = live_runner._should_abort_idle_mismatch(
            hud_ready=True, current=current, count_ok=False,
            mismatch_since_ns=since, now_ns=10_500_000_000, limit_ns=limit,
        )
        self.assertFalse(abort)

        since, abort = live_runner._should_abort_idle_mismatch(
            hud_ready=True, current=current, count_ok=False,
            mismatch_since_ns=since, now_ns=39_999_999_999, limit_ns=limit,
        )
        self.assertFalse(abort)

        since, abort = live_runner._should_abort_idle_mismatch(
            hud_ready=True, current=current, count_ok=False,
            mismatch_since_ns=since, now_ns=40_000_000_000, limit_ns=limit,
        )
        self.assertTrue(abort)

        since, abort = live_runner._should_abort_idle_mismatch(
            hud_ready=False, current=current, count_ok=False,
            mismatch_since_ns=since, now_ns=41_000_000_000, limit_ns=limit,
        )
        self.assertIsNone(since)
        self.assertFalse(abort)


if __name__ == "__main__":
    unittest.main()
