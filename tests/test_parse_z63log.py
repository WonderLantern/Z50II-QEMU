#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Comprehensive unit tests for tools/parse_z63log.py."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import parse_z63log as parser_mod


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        code = parser_mod.main(argv)
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


class TestParseZ63Log(unittest.TestCase):
    def test_01_mixed_log_parsing_and_family_histogram(self) -> None:
        """Mixed EG/syslog/MCU/Z502_FRAME/Z63_LENS/Z502_SHUTTER/SD log parsing with exact counts."""
        sample_log = "\n".join(
            [
                "# hook log at 0x40c06cfc (A53)",
                "0 100000 cpu0 log mod=0x42 lvl=1 a=0x1 code=0x1ea7 b=0x0 from=0x40f3b2ec",
                '1 200000 cpu1 syslog prio=3 type=0x1 fmt="boot ok" args=0x0 0x0 0x0 0x0 from=0x4017eb74',
                "2 300000 cpu4 mcu code=10002 value=0x0 from=0x8041f8d",
                "[0.400s] qemu-system-aarch64: Z502_FRAME dir=EG->EX bytes=256 spi=1 sio=0 family=1 route=1 kind=2 len=16 count=1 index=1 sum=ok",
                "[0.450s] qemu-system-aarch64: Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 count=1 index=1 sum=ok",
                "[0.500s] qemu-system-aarch64: Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=3 len=112 count=1 index=1 sum=ok",
                "[0.600s] qemu-system-aarch64: Z63_LENS: #1 cmd 0x01 len=8",
                "[0.650s] qemu-system-aarch64: Z63_LENS: #2 cmd 0x02 len=12",
                "[0.700s] qemu-system-aarch64: Z63_LENS: request on (lens unpowered)",
                "qemu-system-aarch64: Z502_LENS_TRACE: virtual_ns=750000000 event=power state=1",
                "[0.800s] qemu-system-aarch64: Z502_SHUTTER: motor forward at position 1 (TIM2 CCR2 500)",
                "[0.900s] sdhci_send_command CMD24 arg=0x100",
                "[0.910s] sdcard_write_block addr=0x20000",
                "[0.920s] sdcard_write_block addr=0x20200",
                "[0.930s] sdcard_read_block addr=0x0",
            ]
        ) + "\n"

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "mixed.log"
            json_path = Path(tmp) / "out.json"
            log_path.write_text(sample_log, encoding="utf-8")

            code, stdout, stderr = _run_cli(["--input", str(log_path), "--json-out", str(json_path)])
            self.assertEqual(code, 0, stderr)
            self.assertIn("Frame family histogram", stdout)

            data = json.loads(json_path.read_text(encoding="utf-8"))
            summary = data["summary"]
            self.assertEqual(summary["total_lines"], 16)
            self.assertEqual(summary["parsed_events"], 16)
            self.assertEqual(summary["UNMODELLED"], 0)
            self.assertEqual(summary["Z63_STOP"], 0)
            self.assertEqual(summary["i2c_0x38_nack"], 0)
            self.assertEqual(summary["lens_valid_frames"], 2)
            self.assertEqual(summary["lens_unpowered_req"], 1)
            self.assertEqual(summary["sd_writes"], 2)
            self.assertEqual(summary["sd_reads"], 1)
            self.assertEqual(summary["sd_write_cmds"], 1)
            self.assertEqual(summary["frame_family_histogram"], {"1": 1, "4": 2})
            self.assertEqual(summary["stream_counts"]["eg_log"], 1)
            self.assertEqual(summary["stream_counts"]["eg_syslog"], 1)
            self.assertEqual(summary["stream_counts"]["mcu_log"], 1)
            self.assertEqual(summary["stream_counts"]["z502_frame"], 3)
            self.assertEqual(summary["stream_counts"]["lens"], 4)
            self.assertEqual(summary["stream_counts"]["shutter"], 1)

    def test_02_heartbeat_folding_500_lines(self) -> None:
        """500 repetitive heartbeat lines fold into 1 entry preserving count, first_ts, last_ts."""
        lines = ["[0.050s] qemu-system-aarch64: Z502_SHUTTER: motor stopped at position 0"]
        for i in range(500):
            ts_us = 100_000 + i * 10_000  # 0.100s .. 5.090s
            lines.append(
                f"{i} {ts_us} cpu4 mcu code=10002 value=0x0 from=0x8041f8d"
            )
        lines.append("[5.500s] qemu-system-aarch64: Z502_SHUTTER: motor forward at position 1")

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "heartbeats.log"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            report_folded = parser_mod.analyze_logs([log_path], fold_heartbeats=True)
            timeline = report_folded["timeline"]
            self.assertEqual(len(timeline), 3)
            hb = timeline[1]
            self.assertTrue(hb["folded"])
            self.assertEqual(hb["count"], 500)
            self.assertAlmostEqual(hb["first_ts"], 0.100, places=6)
            self.assertAlmostEqual(hb["last_ts"], 5.090, places=6)
            self.assertEqual(hb["stream"], "mcu_log")

            report_raw = parser_mod.analyze_logs([log_path], fold_heartbeats=False)
            self.assertEqual(len(report_raw["timeline"]), 502)

    def test_03_time_window_slicing_shutter_window(self) -> None:
        """--t-start / --t-end accurately isolates a shutter capture window."""
        lines = [
            "[1.000s] qemu-system-aarch64: Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=1 route=1 kind=1 len=8 sum=ok",
            "[2.800s] qemu-system-aarch64: Z502_SHUTTER: half-press AF lock",
            "[3.000s] qemu-system-aarch64: Z502_SHUTTER: motor forward at position 1",
            "[3.500s] sdcard_write_block addr=0x40000",
            "[5.000s] qemu-system-aarch64: Z502_SHUTTER: release complete",
            "[5.250s] qemu-system-aarch64: Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 sum=ok",
            "qemu-system-aarch64: line without timestamp should be excluded",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "shutter.log"
            json_path = Path(tmp) / "window.json"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            code, _, stderr = _run_cli(
                [
                    "--input",
                    str(log_path),
                    "--t-start",
                    "2.8",
                    "--t-end",
                    "5.0",
                    "--json-out",
                    str(json_path),
                ]
            )
            self.assertEqual(code, 0, stderr)
            data = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["filtered_events"], 4)
            ts_list = [e["first_ts"] for e in data["timeline"]]
            self.assertEqual(ts_list, [2.8, 3.0, 3.5, 5.0])
            self.assertEqual(data["summary"]["sd_writes"], 1)
            self.assertEqual(data["summary"]["frame_family_histogram"], {})

    def test_04_grep_and_family_filtering(self) -> None:
        """--grep and --family work independently and combined."""
        lines = [
            "[1.0s] Z502_FRAME dir=EG->EX bytes=256 spi=1 sio=0 family=1 route=1 kind=5 len=16 sum=ok",
            "[1.1s] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 sum=ok",
            "[1.2s] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=3 len=112 sum=ok",
            "[1.3s] Z502_SHUTTER: motor forward kind=19",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "filter.log"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            # --family alone
            rep_fam = parser_mod.analyze_logs([log_path], families=[4])
            self.assertEqual(rep_fam["summary"]["filtered_events"], 2)
            self.assertEqual(rep_fam["summary"]["frame_family_histogram"], {"4": 2})

            # --grep alone
            rep_grep = parser_mod.analyze_logs([log_path], grep_pattern=r"kind=19")
            self.assertEqual(rep_grep["summary"]["filtered_events"], 2)

            # Combined --family + --grep
            rep_both = parser_mod.analyze_logs(
                [log_path], families=[4], grep_pattern=r"kind=19"
            )
            self.assertEqual(rep_both["summary"]["filtered_events"], 1)
            self.assertEqual(rep_both["timeline"][0]["family"], 4)
            self.assertIn("kind=19", rep_both["timeline"][0]["template"])

    def test_05_errors_only_extracts_anomalies_and_err_codes(self) -> None:
        """--errors-only extracts UNMODELLED, Z63_STOP, 0x38 NACK, and Err 0x34/0x35/0x39."""
        lines = [
            "0 100000 cpu0 log mod=0x42 lvl=1 a=0x1 code=0x1ea7 b=0x0 from=0x40f3b2ec",
            "1 200000 cpu0 error code=0x0 a=0x0 b=0x0 from=0x40f35c04",
            "[0.300s] qemu-system-aarch64: UNMODELLED read at 0x0e001234",
            "[0.400s] qemu-system-aarch64: Z63_STOP TOP write 0x0e000100",
            "[0.500s] qemu-system-aarch64: I2C bank 3 addr 0x38 NACK",
            "2 600000 cpu0 error code=0x34 a=0x1 b=0x0 from=0x40f35c04",
            "[0.700s] camera Err 0x35 shutter timeout",
            "[0.800s] camera error code=0x39 lens comm failure",
            "[0.900s] Z63_LENS: #1 cmd 0x01",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "errors.log"
            json_path = Path(tmp) / "errors.json"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            code, _, stderr = _run_cli(
                ["--input", str(log_path), "--errors-only", "--json-out", str(json_path)]
            )
            self.assertEqual(code, 0, stderr)
            data = json.loads(json_path.read_text(encoding="utf-8"))
            summary = data["summary"]
            self.assertEqual(summary["filtered_events"], 6)
            self.assertEqual(summary["UNMODELLED"], 1)
            self.assertEqual(summary["Z63_STOP"], 1)
            self.assertEqual(summary["i2c_0x38_nack"], 1)
            self.assertEqual(summary["err_codes"], {"0x34": 1, "0x35": 1, "0x39": 1})

    def test_06_fail_on_anomaly_exit_codes(self) -> None:
        """--fail-on-anomaly exits 0 on clean logs and 1 on UNMODELLED, Z63_STOP, or 0x38 NACK."""
        cases = [
            ("clean", "[0.1s] Z63_LENS: #1 cmd 0x01\n0 200000 cpu0 error code=0x0 a=0x0 b=0x0 from=0x40f35c04\n", 0),
            ("unmodelled", "[0.1s] qemu-system-aarch64: UNMODELLED write 0x100\n", 1),
            ("z63_stop", "[0.1s] qemu-system-aarch64: Z63_STOP I2C write 0x20\n", 1),
            ("i2c_nack", "[0.1s] qemu-system-aarch64: bank 0 0x38 NACK\n", 1),
        ]

        for name, content, expected_exit in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                log_path = Path(tmp) / f"{name}.log"
                log_path.write_text(content, encoding="utf-8")
                code, _, _ = _run_cli(["--input", str(log_path), "--fail-on-anomaly"])
                self.assertEqual(code, expected_exit)

    def test_07_json_out_and_md_out_schema_and_tables(self) -> None:
        """--json-out and --md-out produce valid JSON schema and Markdown timeline tables."""
        lines = [
            "[1.000s] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 sum=ok",
            "[1.100s] camera Err 0x34",
            "[1.200s] Z63_LENS: #1 cmd 0x05",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "export.log"
            json_path = Path(tmp) / "nested" / "report.json"
            md_path = Path(tmp) / "nested" / "report.md"
            log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            code, _, stderr = _run_cli(
                [
                    "--input",
                    str(log_path),
                    "--json-out",
                    str(json_path),
                    "--md-out",
                    str(md_path),
                ]
            )
            self.assertEqual(code, 0, stderr)
            self.assertTrue(json_path.is_file())
            self.assertTrue(md_path.is_file())

            payload = json.loads(json_path.read_text(encoding="utf-8"))
            for key in ("schema_version", "inputs", "filters", "summary", "timeline"):
                self.assertIn(key, payload)
            for metric in (
                "UNMODELLED",
                "Z63_STOP",
                "i2c_0x38_nack",
                "lens_valid_frames",
                "lens_unpowered_req",
                "sd_writes",
                "frame_family_histogram",
                "err_codes",
            ):
                self.assertIn(metric, payload["summary"])

            md_text = md_path.read_text(encoding="utf-8")
            self.assertIn("# z63log & QEMU Trace Timeline Report", md_text)
            self.assertIn("## Milestone & Anomaly Summary", md_text)
            self.assertIn("## Frame Family Histogram", md_text)
            self.assertIn("## Detected Err Codes", md_text)
            self.assertIn("## Timeline", md_text)
            self.assertIn("| First TS | Last TS | Stream | Count | Source | Template |", md_text)
            self.assertIn("`0x34`", md_text)

    def test_08_empty_log_malformed_utf8_and_missing_timestamps(self) -> None:
        """Handles empty log, invalid UTF-8 bytes, and lines without timestamps cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            empty_path = Path(tmp) / "empty.log"
            empty_path.write_text("", encoding="utf-8")

            code_empty, _, stderr_empty = _run_cli(["--input", str(empty_path)])
            self.assertEqual(code_empty, 0, stderr_empty)
            rep_empty = parser_mod.analyze_logs([empty_path])
            self.assertEqual(rep_empty["summary"]["total_lines"], 0)
            self.assertEqual(rep_empty["timeline"], [])

            bad_utf8_path = Path(tmp) / "malformed.log"
            bad_utf8_path.write_bytes(
                b"plain line without timestamp \xff\xfe\x80\n"
                b"Z63_LENS: #1 cmd 0x01 \xc3\x28\n"
                b"UNMODELLED access \xed\xa0\x80\n"
            )
            code_bad, stdout_bad, stderr_bad = _run_cli(["--input", str(bad_utf8_path)])
            self.assertEqual(code_bad, 0, stderr_bad)
            self.assertIn("UNMODELLED=1", stdout_bad)

            rep_bad = parser_mod.analyze_logs([bad_utf8_path])
            self.assertEqual(rep_bad["summary"]["parsed_events"], 3)
            self.assertIsNone(rep_bad["summary"]["time_range"]["first_ts"])
            self.assertTrue(all(e["first_ts"] is None for e in rep_bad["timeline"]))

    def test_09_missing_input_file_exits_nonzero(self) -> None:
        """Missing input file exits non-zero with a clear stderr message."""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.log"
            code, _, stderr = _run_cli(["--input", str(missing)])
            self.assertNotEqual(code, 0)
            self.assertIn("not found", stderr.lower())

    def test_10_multi_file_input_merges_and_sorts_timeline(self) -> None:
        """Multi-file input (--input a.log --input b.log) merges and sorts chronologically."""
        a_lines = [
            "0 100000 cpu0 log mod=0x10 lvl=1 a=0x0 code=0x1 b=0x0 from=0x40f00000",
            "1 500000 cpu0 log mod=0x10 lvl=1 a=0x0 code=0x3 b=0x0 from=0x40f00000",
            "2 900000 cpu0 log mod=0x10 lvl=1 a=0x0 code=0x5 b=0x0 from=0x40f00000",
        ]
        b_lines = [
            "[0.250s] qemu-system-aarch64: Z502_SHUTTER: motor forward at position 1",
            "qemu-system-aarch64: Z502_LENS_TRACE: virtual_ns=700000000 event=power state=1",
        ]

        with tempfile.TemporaryDirectory() as tmp:
            a_path = Path(tmp) / "a.log"
            b_path = Path(tmp) / "b.log"
            json_path = Path(tmp) / "merged.json"
            a_path.write_text("\n".join(a_lines) + "\n", encoding="utf-8")
            b_path.write_text("\n".join(b_lines) + "\n", encoding="utf-8")

            code, _, stderr = _run_cli(
                [
                    "--input",
                    str(a_path),
                    "--input",
                    str(b_path),
                    "--json-out",
                    str(json_path),
                ]
            )
            self.assertEqual(code, 0, stderr)
            data = json.loads(json_path.read_text(encoding="utf-8"))
            ts_values = [entry["first_ts"] for entry in data["timeline"]]
            self.assertEqual(ts_values, [0.1, 0.25, 0.5, 0.7, 0.9])
            sources = [entry["source_file"] for entry in data["timeline"]]
            self.assertEqual(sources, ["a.log", "b.log", "a.log", "b.log", "a.log"])

    def test_11_invalid_grep_regex_exits_nonzero(self) -> None:
        """Invalid --grep regex fails cleanly with non-zero exit code."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "sample.log"
            log_path.write_text("[0.1s] Z63_LENS: #1 cmd 0x01\n", encoding="utf-8")
            code, _, stderr = _run_cli(["--input", str(log_path), "--grep", "[unclosed"])
            self.assertNotEqual(code, 0)
            self.assertIn("invalid --grep regex", stderr.lower())


if __name__ == "__main__":
    unittest.main()
