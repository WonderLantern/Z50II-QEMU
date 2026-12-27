#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_precapture_timing_audit.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import m5_precapture_timing_audit as audit


def _digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _make_valid_trace(
    history_count: int,
    current_count: int,
    *,
    pre_request_ns: int = 1_000_000_000,
    gpio_consumer_ns: int = 1_000_500_000,
    mcu_request_ns: int = 1_000_200_000,
    post_consumer_ns: int = 1_001_000_000,
    step_ns: int = 33_000_000,
    evicted_history_count: int = 0,
    reuse_evicted_buffers: bool = False,
) -> dict:
    """Build a valid single-clock virtual_ns trace for testing."""
    triggers = [
        {
            "route": "gpio",
            "request_ns": pre_request_ns,
            "consumer_ns": gpio_consumer_ns,
        },
        {
            "route": "mcu_frame",
            "request_ns": mcu_request_ns,
            "consumer_ns": post_consumer_ns,
        },
    ]

    frames: list[dict] = []
    total_history = evicted_history_count + history_count
    first_history_dma = pre_request_ns - (total_history + 1) * step_ns
    assert first_history_dma > 0

    for idx in range(total_history):
        dma_ns = first_history_dma + idx * step_ns
        enqueue_ns = dma_ns + 500_000
        is_evicted = idx < evicted_history_count
        if reuse_evicted_buffers and evicted_history_count > 0:
            buf_id = f"ring_buf_{idx % max(history_count, 1)}"
        else:
            buf_id = f"hist_buf_{idx}"

        if is_evicted:
            # Evicted well before any subsequent reuse of the same ring slot.
            evicted_ns = dma_ns + 2_000_000
            writer_complete_ns = None
        else:
            evicted_ns = None
            writer_complete_ns = post_consumer_ns + (idx + 1) * 5_000_000

        frames.append(
            {
                "frame_id": f"hist_{idx:02d}",
                "role": "history",
                "buffer_id": buf_id,
                "dma_complete_ns": dma_ns,
                "enqueue_ns": enqueue_ns,
                "writer_complete_ns": writer_complete_ns,
                "evicted_ns": evicted_ns,
                "sha256": _digest(f"history-{idx}"),
            }
        )

    for idx in range(current_count):
        dma_ns = post_consumer_ns + (idx + 1) * step_ns
        enqueue_ns = dma_ns + 500_000
        writer_complete_ns = enqueue_ns + 10_000_000
        frames.append(
            {
                "frame_id": f"curr_{idx:02d}",
                "role": "current",
                "buffer_id": f"curr_buf_{idx}",
                "dma_complete_ns": dma_ns,
                "enqueue_ns": enqueue_ns,
                "writer_complete_ns": writer_complete_ns,
                "evicted_ns": None,
                "sha256": _digest(f"current-{idx}"),
            }
        )

    return {
        "full_triggers": triggers,
        "frames": frames,
    }


def _violation_codes(report: dict) -> set[str]:
    return {item["code"] for item in report["violations"]}


class TestM5PreCaptureTimingAudit(unittest.TestCase):
    def test_valid_1_plus_1_pass(self) -> None:
        trace = _make_valid_trace(1, 1)
        report = audit.audit_trace(trace, scenario="1+1")
        self.assertTrue(report["passed"], report["violations"])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cutoffs"]["pre_cutoff_ns"], 1_000_000_000)
        self.assertEqual(report["cutoffs"]["post_cutoff_ns"], 1_001_000_000)
        self.assertEqual(report["cutoffs"]["trigger_routes"], ["gpio", "mcu_frame"])
        self.assertEqual(report["counts"]["saved_history_frames"], 1)
        self.assertEqual(report["counts"]["saved_current_frames"], 1)

    def test_valid_3_plus_1_pass(self) -> None:
        trace = _make_valid_trace(3, 1)
        report = audit.audit_trace(trace, scenario="3+1")
        self.assertTrue(report["passed"], report["violations"])
        self.assertEqual(report["counts"]["saved_history_frames"], 3)
        self.assertEqual(report["counts"]["saved_current_frames"], 1)

    def test_valid_15_plus_3_pass(self) -> None:
        trace = _make_valid_trace(15, 3)
        report = audit.audit_trace(trace, scenario="15+3")
        self.assertTrue(report["passed"], report["violations"])
        self.assertEqual(report["counts"]["saved_history_frames"], 15)
        self.assertEqual(report["counts"]["saved_current_frames"], 3)
        self.assertEqual(report["counts"]["unique_saved_sha256"], 18)

    def test_early_full_and_wrap_scenarios_and_count_gate_fail(self) -> None:
        early_zero_hist = _make_valid_trace(0, 1)
        report_early = audit.audit_trace(early_zero_hist, scenario="early-full")
        self.assertTrue(report_early["passed"], report_early["violations"])

        wrap_trace = _make_valid_trace(
            3,
            1,
            evicted_history_count=3,
            reuse_evicted_buffers=True,
        )
        report_wrap = audit.audit_trace(wrap_trace, scenario="wrap")
        self.assertTrue(report_wrap["passed"], report_wrap["violations"])
        self.assertEqual(report_wrap["counts"]["evicted_frames"], 3)
        self.assertEqual(report_wrap["counts"]["saved_history_frames"], 3)
        self.assertEqual(report_wrap["counts"]["saved_current_frames"], 1)

        # Scenario mismatch: 1+1 trace checked against 3+1 gate must fail.
        wrong_gate = audit.audit_trace(_make_valid_trace(1, 1), scenario="3+1")
        self.assertFalse(wrong_gate["passed"])
        self.assertIn("scenario_count_mismatch", _violation_codes(wrong_gate))
        self.assertEqual(wrong_gate["checks"]["scenario_count_gate"], "FAIL")

        # Wrap requires >=1 history and >=1 current (>=2 saved).
        wrap_missing_hist = audit.audit_trace(_make_valid_trace(0, 1), scenario="wrap")
        self.assertFalse(wrap_missing_hist["passed"])
        self.assertIn("scenario_count_mismatch", _violation_codes(wrap_missing_hist))

    def test_ambiguous_trigger_interval_rejected(self) -> None:
        # Test exact pre_cutoff_ns boundary, interior point, and exact post_cutoff_ns boundary.
        for boundary_ns in (1_000_000_000, 1_000_500_000, 1_001_000_000):
            with self.subTest(dma_complete_ns=boundary_ns):
                trace = _make_valid_trace(1, 1)
                trace["frames"][1]["dma_complete_ns"] = boundary_ns
                trace["frames"][1]["enqueue_ns"] = boundary_ns + 100_000
                trace["frames"][1]["writer_complete_ns"] = boundary_ns + 5_000_000
                report = audit.audit_trace(trace, scenario="1+1")
                self.assertFalse(report["passed"])
                self.assertIn("ambiguous_trigger_interval", _violation_codes(report))
                self.assertEqual(report["checks"]["temporal_bracketing"], "FAIL")

    def test_late_history_frame_and_early_current_frame_rejected(self) -> None:
        # Case A: history frame DMA is strictly < pre_cutoff_ns, but enqueue_ns == pre_cutoff_ns.
        trace_late_enqueue = _make_valid_trace(1, 1)
        trace_late_enqueue["frames"][0]["enqueue_ns"] = 1_000_000_000
        report_enqueue = audit.audit_trace(trace_late_enqueue, scenario="1+1")
        self.assertFalse(report_enqueue["passed"])
        self.assertIn("late_history_enqueue", _violation_codes(report_enqueue))

        # Case B: history frame DMA is after post_cutoff_ns.
        trace_late_dma = _make_valid_trace(1, 1)
        trace_late_dma["frames"][0]["dma_complete_ns"] = 1_002_000_000
        trace_late_dma["frames"][0]["enqueue_ns"] = 1_002_500_000
        trace_late_dma["frames"][0]["writer_complete_ns"] = 1_005_000_000
        report_dma = audit.audit_trace(trace_late_dma, scenario="1+1")
        self.assertFalse(report_dma["passed"])
        self.assertIn("late_history_dma", _violation_codes(report_dma))

        # Case C: current frame DMA is before pre_cutoff_ns.
        trace_early_curr = _make_valid_trace(1, 1)
        trace_early_curr["frames"][1]["dma_complete_ns"] = 999_000_000
        trace_early_curr["frames"][1]["enqueue_ns"] = 999_500_000
        trace_early_curr["frames"][1]["writer_complete_ns"] = 1_010_000_000
        report_curr = audit.audit_trace(trace_early_curr, scenario="1+1")
        self.assertFalse(report_curr["passed"])
        self.assertIn("early_current_dma", _violation_codes(report_curr))

    def test_out_of_order_fifo_rejected(self) -> None:
        # Case A: hist_01 (later DMA) is enqueued before hist_00 (earlier DMA).
        trace_swapped = _make_valid_trace(3, 1)
        hist0 = trace_swapped["frames"][0]
        hist1 = trace_swapped["frames"][1]
        hist0["enqueue_ns"] = hist1["dma_complete_ns"] + 2_000_000
        hist1["enqueue_ns"] = hist1["dma_complete_ns"] + 500_000
        report_swapped = audit.audit_trace(trace_swapped, scenario="3+1")
        self.assertFalse(report_swapped["passed"])
        self.assertIn("history_fifo_order", _violation_codes(report_swapped))
        self.assertEqual(report_swapped["checks"]["fifo_ordering"], "FAIL")

        # Case B: history frame enqueued after current frame.
        trace_after_curr = _make_valid_trace(1, 1)
        curr_enq = trace_after_curr["frames"][1]["enqueue_ns"]
        trace_after_curr["frames"][0]["enqueue_ns"] = curr_enq + 1_000
        report_after_curr = audit.audit_trace(trace_after_curr, scenario="1+1")
        self.assertFalse(report_after_curr["passed"])
        self.assertIn("history_enqueued_after_current", _violation_codes(report_after_curr))

    def test_overlapping_buffer_reuse_rejected_and_sequential_reuse_allowed(self) -> None:
        # Case A: finite overlap on shared buffer_id.
        trace_overlap = _make_valid_trace(2, 1)
        trace_overlap["frames"][1]["buffer_id"] = trace_overlap["frames"][0]["buffer_id"]
        # frames[0] writer_complete_ns is after post_cutoff_ns, so frames[1] overlaps it.
        report_overlap = audit.audit_trace(trace_overlap)
        self.assertFalse(report_overlap["passed"])
        self.assertIn("overlapping_buffer_reuse", _violation_codes(report_overlap))
        self.assertEqual(report_overlap["checks"]["buffer_lifetime"], "FAIL")

        # Case B: unreleased buffer (both writer_complete_ns and evicted_ns are None -> inf).
        trace_inf = _make_valid_trace(1, 1)
        trace_inf["frames"][0]["writer_complete_ns"] = None
        trace_inf["frames"][0]["evicted_ns"] = None
        trace_inf["frames"][1]["buffer_id"] = trace_inf["frames"][0]["buffer_id"]
        report_inf = audit.audit_trace(trace_inf)
        self.assertFalse(report_inf["passed"])
        self.assertIn("overlapping_buffer_reuse", _violation_codes(report_inf))

        # Case C: sequential non-overlapping reuse at exact release boundary passes.
        trace_seq = _make_valid_trace(1, 1)
        curr_dma = trace_seq["frames"][1]["dma_complete_ns"]
        trace_seq["frames"][0]["writer_complete_ns"] = curr_dma
        trace_seq["frames"][1]["buffer_id"] = trace_seq["frames"][0]["buffer_id"]
        report_seq = audit.audit_trace(trace_seq, scenario="1+1")
        self.assertTrue(report_seq["passed"], report_seq["violations"])

    def test_duplicate_sha256_rejected(self) -> None:
        trace = _make_valid_trace(3, 1)
        trace["frames"][2]["sha256"] = trace["frames"][0]["sha256"]
        report = audit.audit_trace(trace, scenario="3+1")
        self.assertFalse(report["passed"])
        self.assertIn("duplicate_sha256", _violation_codes(report))
        self.assertEqual(report["checks"]["distinct_sha256"], "FAIL")

    def test_cancel_scenario_pass_and_leaked_frame_fail(self) -> None:
        # Clean cancel: no full triggers and 0 frames.
        clean_cancel = {"full_triggers": [], "frames": []}
        report_clean = audit.audit_trace(clean_cancel, scenario="cancel")
        self.assertTrue(report_clean["passed"], report_clean["violations"])
        self.assertEqual(report_clean["counts"]["saved_frames"], 0)
        self.assertEqual(report_clean["checks"]["scenario_count_gate"], "PASS")

        # Leaked saved frame during cancel must fail.
        leaked_cancel = {
            "full_triggers": [],
            "frames": [
                {
                    "frame_id": "leaked_00",
                    "role": "history",
                    "buffer_id": "buf_0",
                    "dma_complete_ns": 500_000_000,
                    "enqueue_ns": 500_500_000,
                    "writer_complete_ns": 510_000_000,
                    "evicted_ns": None,
                    "sha256": _digest("leaked"),
                }
            ],
        }
        report_leaked = audit.audit_trace(leaked_cancel, scenario="cancel")
        self.assertFalse(report_leaked["passed"])
        self.assertIn("scenario_count_mismatch", _violation_codes(report_leaked))

    def test_invalid_and_empty_triggers_rejected(self) -> None:
        # Empty full_triggers on non-cancel trace must fail.
        empty_triggers = {"full_triggers": [], "frames": []}
        report_empty = audit.audit_trace(empty_triggers)
        self.assertFalse(report_empty["passed"])
        self.assertIn("empty_full_triggers", _violation_codes(report_empty))

        # Inverted consumer_ns < request_ns must fail.
        inverted = _make_valid_trace(1, 1)
        inverted["full_triggers"][0]["consumer_ns"] = inverted["full_triggers"][0]["request_ns"] - 1
        report_inverted = audit.audit_trace(inverted)
        self.assertFalse(report_inverted["passed"])
        self.assertIn("inverted_trigger_window", _violation_codes(report_inverted))

        # Unknown trigger route must fail.
        bad_route = _make_valid_trace(1, 1)
        bad_route["full_triggers"][0]["route"] = "host_wall_clock"
        report_route = audit.audit_trace(bad_route)
        self.assertFalse(report_route["passed"])
        self.assertIn("invalid_trigger_route", _violation_codes(report_route))

    def test_cli_json_and_markdown_report_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pass_trace = tmp / "pass_3plus1.json"
            pass_json = tmp / "out" / "pass_report.json"
            pass_md = tmp / "out" / "pass_report.md"
            pass_trace.write_text(
                json.dumps(_make_valid_trace(3, 1), indent=2),
                encoding="utf-8",
            )

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                rc_pass = audit.main(
                    [
                        "--trace",
                        str(pass_trace),
                        "--scenario",
                        "3+1",
                        "--json-out",
                        str(pass_json),
                        "--md-out",
                        str(pass_md),
                    ]
                )

            self.assertEqual(rc_pass, 0, stderr.getvalue())
            self.assertIn("[PASS]", stdout.getvalue())
            self.assertTrue(pass_json.is_file())
            self.assertTrue(pass_md.is_file())

            exported = json.loads(pass_json.read_text(encoding="utf-8"))
            self.assertTrue(exported["passed"])
            self.assertEqual(exported["scenario"], "3+1")
            md_text = pass_md.read_text(encoding="utf-8")
            self.assertIn("# M5 Pre-Capture Virtual-Clock Timing Audit", md_text)
            self.assertIn("`PASS`", md_text)
            self.assertIn("pre_cutoff_ns=1000000000", md_text)

            # Failing CLI run returns exit code 1 and records violations in reports.
            fail_data = _make_valid_trace(1, 1)
            fail_data["frames"][1]["dma_complete_ns"] = 1_000_500_000
            fail_trace = tmp / "fail_ambiguous.json"
            fail_json = tmp / "out" / "fail_report.json"
            fail_md = tmp / "out" / "fail_report.md"
            fail_trace.write_text(json.dumps(fail_data, indent=2), encoding="utf-8")

            stdout_fail = io.StringIO()
            stderr_fail = io.StringIO()
            with contextlib.redirect_stdout(stdout_fail), contextlib.redirect_stderr(stderr_fail):
                rc_fail = audit.main(
                    [
                        "--trace",
                        str(fail_trace),
                        "--scenario",
                        "1+1",
                        "--json-out",
                        str(fail_json),
                        "--md-out",
                        str(fail_md),
                    ]
                )

            self.assertEqual(rc_fail, 1)
            self.assertIn("[FAIL]", stdout_fail.getvalue())
            self.assertIn("ambiguous_trigger_interval", stderr_fail.getvalue())
            fail_exported = json.loads(fail_json.read_text(encoding="utf-8"))
            self.assertFalse(fail_exported["passed"])
            self.assertIn("ambiguous_trigger_interval", fail_md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
