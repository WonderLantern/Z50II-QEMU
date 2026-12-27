#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/z502_log_diagnostics.py."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import z502_log_diagnostics as diag  # noqa: E402


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            rc = diag.main(argv)
        except SystemExit as exc:
            rc = int(exc.code) if isinstance(exc.code, int) else 1
    return rc, stdout.getvalue(), stderr.getvalue()


class TestZ502LogDiagnostics(unittest.TestCase):
    def test_clean_log_extraction_and_strict_pass(self) -> None:
        log_text = "\n".join(
            [
                "[0.100s] Z9_STATISTICS_DMA frame=1 addr=0x82000000",
                "[0.120s] Z9_D980 lv_pipe=1 width=720 height=480",
                "[0.130s] MIPU_LV frame=1 scanout=ok",
                "[0.140s] Z63_LENS: #1 cmd=0x01 len=8",
                "[0.150s] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=9 route=2 kind=19 len=96 count=1 index=1 sum=ok",
                "[0.160s] Z9_STATISTICS_DMA frame=2 addr=0x82004000",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "clean.log"
            log_path.write_text(log_text + "\n", encoding="utf-8")

            result = diag.analyze_log_file(log_path)
            self.assertTrue(result.strict_passed)
            self.assertEqual(result.total_lines, 6)
            self.assertEqual(result.metric_count("unmodelled"), 0)
            self.assertEqual(result.metric_count("z63_stop"), 0)
            self.assertEqual(result.metric_count("i2c_0x38_nack"), 0)
            self.assertEqual(result.metric_count("statistics_dma_frames"), 2)
            self.assertEqual(result.metrics["statistics_dma_frames"].first_sample["line_no"], 1)
            self.assertEqual(result.metrics["statistics_dma_frames"].last_sample["line_no"], 6)

            rc, out, err = _run_cli(["--log", str(log_path), "--strict"])
            self.assertEqual(rc, 0, msg=err)
            self.assertIn("Strict gate: PASS", out)

    def test_unmodelled_address_pc_deduplication_and_strict_fail(self) -> None:
        log_text = "\n".join(
            [
                "[0.100s] qemu-system-aarch64: UNMODELLED read addr=0x00102030 pc=0x40001234",
                "[0.110s] qemu-system-aarch64: UNMODELLED read addr=0x102030 pc=0x40001234",
                "[0.120s] qemu-system-aarch64: UNMODELLED write 0x102030 size=4 pc=0x40005678",
                "[0.130s] qemu-system-aarch64: unmodeled access @ 0x20004000 PC=0x40009990",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "unmodelled.log"
            log_path.write_text(log_text + "\n", encoding="utf-8")

            result = diag.analyze_log_file(log_path)
            self.assertFalse(result.strict_passed)
            self.assertEqual(result.metric_count("unmodelled"), 4)
            self.assertEqual(len(result.unmodelled_sites), 3)

            site_counts = {(s.address, s.pc): s.count for s in result.unmodelled_sites}
            self.assertEqual(
                site_counts,
                {
                    ("0x102030", "0x40001234"): 2,
                    ("0x102030", "0x40005678"): 1,
                    ("0x20004000", "0x40009990"): 1,
                },
            )
            first_site = next(s for s in result.unmodelled_sites if s.pc == "0x40001234")
            self.assertEqual(first_site.first_line, 1)
            self.assertEqual(first_site.last_line, 2)

            rc, out, _ = _run_cli(["--log", str(log_path), "--strict"])
            self.assertEqual(rc, 1)
            self.assertIn("UNMODELLED=4 (unique_sites=3)", out)
            self.assertIn("Strict gate: FAIL", out)

    def test_z63_stop_and_i2c_0x38_nack_bank0_bank3_strict_fail(self) -> None:
        log_text = "\n".join(
            [
                "[0.200s] qemu-system-aarch64: I2C bank 0 addr 0x38 NACK",
                "[0.250s] qemu-system-aarch64: I2C bank 3 addr 0x38 NACK",
                "[0.300s] qemu-system-aarch64: I2C bank 3 addr 0x38 NACK",
                "[0.400s] qemu-system-aarch64: Z63_STOP cpu=0 pc=0x40088000",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "faults.log"
            log_path.write_text(log_text + "\n", encoding="utf-8")

            result = diag.analyze_log_file(log_path)
            self.assertEqual(result.metric_count("z63_stop"), 1)
            self.assertEqual(result.metric_count("i2c_0x38_nack"), 3)
            self.assertEqual(result.metric_count("i2c_bank0_0x38_nack"), 1)
            self.assertEqual(result.metric_count("i2c_bank3_0x38_nack"), 2)
            self.assertFalse(result.strict_passed)

            rc, _, _ = _run_cli(["--log", str(log_path), "--strict"])
            self.assertEqual(rc, 1)

            # Verify each fault triggers --strict independently
            for name, line in (
                ("only_stop.log", "[0.1s] Z63_STOP reason=halt\n"),
                ("only_nack.log", "[0.1s] bank 0 0x38 NACK\n"),
            ):
                p = Path(tmp) / name
                p.write_text(line, encoding="utf-8")
                rc_single, _, _ = _run_cli(["--log", str(p), "--strict"])
                self.assertEqual(rc_single, 1, msg=f"Expected strict fail for {name}")
                rc_non_strict, _, _ = _run_cli(["--log", str(p)])
                self.assertEqual(rc_non_strict, 0, msg=f"Expected non-strict pass for {name}")

    def test_sio_no_peer_extraction(self) -> None:
        log_text = "\n".join(
            [
                "[0.100s] Z63_SIO: instance 2 has TX words and no peer",
                "[0.200s] Z63_SIO: instance 4 has TX words and no peer",
                "[0.300s] Z63_SIO: instance 2 has TX words and no peer",
            ]
        )
        result = diag.analyze_lines(log_text.splitlines(), source="sio.log")
        self.assertEqual(result.metric_count("sio_no_peer"), 3)
        self.assertEqual(result.sio_no_peer_instances, {"2": 2, "4": 1})
        self.assertEqual(result.metrics["sio_no_peer"].first_sample["line_no"], 1)
        self.assertEqual(result.metrics["sio_no_peer"].last_sample["line_no"], 3)
        # SIO no-peer alone does not trip strict hard-fault gate
        self.assertTrue(result.strict_passed)

    def test_capture_and_display_pipeline_metrics(self) -> None:
        log_text = "\n".join(
            [
                "[1.000s] Z9_STATISTICS_DMA frame=10 bytes=65536",
                "[1.010s] Z9_D980 configure pipe=0",
                "[1.020s] RAW 1514 strobe group=0",
                "[1.030s] MIPU_LV scanout frame=10",
                "[1.040s] Z9_TENC write reg=0x38 val=0x1",
                "[1.050s] Z9_TENC read reg=0x38 val=0x1",
                "[1.060s] Z9_TENC wr reg=0x40 val=0x2",
                "[1.070s] Z9_JPEG job=1 size=412000 status=ok",
                "[1.080s] Z9_JPEG job=2 size=415000 status=ok",
            ]
        )
        result = diag.analyze_lines(log_text.splitlines(), source="capture.log")
        self.assertEqual(result.metric_count("statistics_dma_frames"), 1)
        self.assertEqual(result.metric_count("d980_lines"), 1)
        self.assertEqual(result.metric_count("raw_1514_lines"), 1)
        self.assertEqual(result.metric_count("mipu_lv_lines"), 1)
        self.assertEqual(result.metric_count("tenc_writes"), 2)
        self.assertEqual(result.metric_count("jpeg_jobs"), 2)

    def test_dsp_lens_mcu_statistics_and_sd_counting(self) -> None:
        log_text = "\n".join(
            [
                "[0.100s] Z63_LENS: #1 cmd=0x01 len=8",
                "[0.110s] Z63_LENS: #2 cmd=0x05 len=12",
                "[0.120s] Z63_LENS: request on (unpowered)",
                "[0.130s] Z502_LENS_TRACE: event=req powered=0",
                "[0.140s] Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 count=1 index=1 sum=ok",
                "[0.150s] Z502_FRAME dir=EG->EX bytes=256 spi=4 sio=1 family=9 route=1 kind=3 len=64 count=1 index=1 sum=ok",
                "[0.160s] Z502_FRAME dir=EG->EX bytes=256 spi=4 sio=1 family=9 route=1 kind=4 len=64 count=1 index=2 sum=ok",
                "[0.170s] Z9_STATISTICS_DMA frame=1",
                "[0.180s] Z9_DSP mailbox tx=0x1a",
                "[0.190s] Z9_DSP mailbox tx=0x1b",
                "[0.200s] Z9_DSP mailbox tx=0x1a",
                "[0.210s] DSP mailbox rx=0x19",
                "[0.220s] DSP mailbox ack=0xffffffff",
                "[0.230s] sdcard_read_block addr=0x2000",
                "[0.240s] sdhci_send_command CMD18 blocks=8",
                "[0.250s] sdcard_write_block addr=0x4000",
                "[0.260s] Z63_SD write blocks=4 lba=0x100",
            ]
        )
        result = diag.analyze_lines(log_text.splitlines(), source="subsystem.log")
        self.assertEqual(result.metric_count("lens_valid_frames"), 2)
        self.assertEqual(result.metric_count("lens_unpowered_req"), 2)
        self.assertEqual(result.metric_count("z502_frame_total"), 3)
        self.assertEqual(result.metric_count("z502_frame_family9"), 2)
        self.assertEqual(result.z502_frame_families, {"4": 1, "9": 2})
        self.assertEqual(result.metric_count("statistics_dma_frames"), 1)
        self.assertEqual(result.metric_count("dsp_mailbox_0x1a"), 2)
        self.assertEqual(result.metric_count("dsp_mailbox_0x1b"), 1)
        self.assertEqual(result.metric_count("dsp_mailbox_0x19"), 1)
        self.assertEqual(result.metric_count("dsp_mailbox_0xffffffff"), 1)
        self.assertEqual(result.metric_count("sd_read_blocks"), 9)
        self.assertEqual(result.metric_count("sd_write_blocks"), 5)

    def test_two_log_diff_deltas_and_fail_on_regression_pass(self) -> None:
        baseline_log = "\n".join(
            [
                "[0.1s] UNMODELLED read addr=0x1000 pc=0x40001000",
                "[0.2s] Z9_STATISTICS_DMA frame=1",
                "[0.3s] sdcard_read_block addr=0x0",
                "[0.4s] Z63_LENS: #1 cmd=0x01 len=8",
            ]
        )
        candidate_log = "\n".join(
            [
                "[0.1s] Z9_STATISTICS_DMA frame=1",
                "[0.2s] Z9_STATISTICS_DMA frame=2",
                "[0.3s] Z9_STATISTICS_DMA frame=3",
                "[0.4s] sdcard_read_block addr=0x0 blocks=4",
                "[0.5s] Z9_JPEG job=1",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "base.log"
            cand_path = Path(tmp) / "cand.log"
            base_path.write_text(baseline_log + "\n", encoding="utf-8")
            cand_path.write_text(candidate_log + "\n", encoding="utf-8")

            diff = diag.compare_diagnostics(
                diag.analyze_log_file(base_path),
                diag.analyze_log_file(cand_path),
            )
            self.assertFalse(diff["has_regression"])
            self.assertEqual(diff["deltas"]["unmodelled"]["delta_str"], "-1")
            self.assertEqual(diff["deltas"]["statistics_dma_frames"]["delta_str"], "+2")
            self.assertEqual(diff["deltas"]["sd_read_blocks"]["delta_str"], "+3")
            self.assertEqual(diff["deltas"]["lens_valid_frames"]["delta_str"], "-1")
            self.assertEqual(diff["deltas"]["jpeg_jobs"]["delta_str"], "+1")
            self.assertEqual(len(diff["resolved_unmodelled_sites"]), 1)
            self.assertEqual(diff["new_unmodelled_sites"], [])

            rc, out, err = _run_cli(
                [
                    "--baseline",
                    str(base_path),
                    "--candidate",
                    str(cand_path),
                    "--fail-on-regression",
                ]
            )
            self.assertEqual(rc, 0, msg=err)
            self.assertIn("Regression gate: PASS", out)

    def test_two_log_diff_new_unmodelled_site_regression_fail(self) -> None:
        baseline_log = "[0.1s] UNMODELLED read addr=0x1000 pc=0x40001000\n"
        # Same total count (1), but at a brand-new address+PC site -> must still flag regression!
        candidate_log = "[0.1s] UNMODELLED read addr=0x2000 pc=0x40002000\n"
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "base.log"
            cand_path = Path(tmp) / "cand.log"
            base_path.write_text(baseline_log, encoding="utf-8")
            cand_path.write_text(candidate_log, encoding="utf-8")

            diff = diag.compare_diagnostics(
                diag.analyze_log_file(base_path),
                diag.analyze_log_file(cand_path),
            )
            self.assertTrue(diff["has_regression"])
            self.assertEqual(len(diff["new_unmodelled_sites"]), 1)
            self.assertEqual(diff["new_unmodelled_sites"][0]["address"], "0x2000")
            self.assertEqual(diff["new_unmodelled_sites"][0]["pc"], "0x40002000")

            rc, out, _ = _run_cli(
                [
                    "--baseline",
                    str(base_path),
                    "--candidate",
                    str(cand_path),
                    "--fail-on-regression",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertIn("Regression gate: REGRESSION", out)

    def test_two_log_diff_z63_stop_and_i2c_nack_regression_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "base.log"
            base_path.write_text("[0.1s] Z9_STATISTICS_DMA frame=1\n", encoding="utf-8")

            stop_cand = Path(tmp) / "stop_cand.log"
            stop_cand.write_text(
                "[0.1s] Z9_STATISTICS_DMA frame=1\n[0.2s] Z63_STOP cpu=0\n",
                encoding="utf-8",
            )
            rc_stop, out_stop, _ = _run_cli(
                ["--baseline", str(base_path), "--candidate", str(stop_cand), "--fail-on-regression"]
            )
            self.assertEqual(rc_stop, 1)
            self.assertIn("z63_stop_increased", out_stop)

            nack_cand = Path(tmp) / "nack_cand.log"
            nack_cand.write_text(
                "[0.1s] Z9_STATISTICS_DMA frame=1\n[0.2s] I2C bank 3 addr 0x38 NACK\n",
                encoding="utf-8",
            )
            rc_nack, out_nack, _ = _run_cli(
                ["--baseline", str(base_path), "--candidate", str(nack_cand), "--fail-on-regression"]
            )
            self.assertEqual(rc_nack, 1)
            self.assertIn("i2c_0x38_nack_increased", out_nack)

    def test_missing_file_and_invalid_cli_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.log"
            existing = Path(tmp) / "exists.log"
            existing.write_text("[0.1s] MIPU_LV ok\n", encoding="utf-8")

            rc1, _, err1 = _run_cli(["--log", str(missing)])
            self.assertEqual(rc1, 2)
            self.assertIn("not found", err1.lower())

            rc2, _, err2 = _run_cli(["--baseline", str(existing), "--candidate", str(missing)])
            self.assertEqual(rc2, 2)
            self.assertIn("not found", err2.lower())

            # Directory instead of file
            rc3, _, err3 = _run_cli(["--log", tmp])
            self.assertEqual(rc3, 2)
            self.assertIn("not a regular file", err3.lower())

            # Missing --candidate when --baseline is given
            rc4, _, err4 = _run_cli(["--baseline", str(existing)])
            self.assertEqual(rc4, 2)
            self.assertIn("--candidate", err4)

    def test_json_and_markdown_export_single_and_diff(self) -> None:
        base_text = "\n".join(
            [
                "[0.1s] Z9_STATISTICS_DMA frame=1",
                "[0.2s] Z9_DSP mailbox tx=0x1a",
                "[0.3s] Z63_SIO: instance 1 has TX words and no peer",
            ]
        )
        cand_text = "\n".join(
            [
                "[0.1s] Z9_STATISTICS_DMA frame=1",
                "[0.2s] Z9_STATISTICS_DMA frame=2",
                "[0.3s] Z9_DSP mailbox tx=0x1a",
                "[0.4s] Z9_DSP mailbox tx=0x1b",
                "[0.5s] UNMODELLED write addr=0x3000 pc=0x40003000",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            base_path = tmp_path / "base.log"
            cand_path = tmp_path / "cand.log"
            base_path.write_text(base_text + "\n", encoding="utf-8")
            cand_path.write_text(cand_text + "\n", encoding="utf-8")

            # Single-log export
            single_json = tmp_path / "out" / "single.json"
            single_md = tmp_path / "out" / "single.md"
            rc_s, _, err_s = _run_cli(
                [
                    "--log",
                    str(base_path),
                    "--json-out",
                    str(single_json),
                    "--md-out",
                    str(single_md),
                ]
            )
            self.assertEqual(rc_s, 0, msg=err_s)
            single_data = json.loads(single_json.read_text(encoding="utf-8"))
            self.assertEqual(single_data["mode"], "single")
            self.assertEqual(single_data["counts"]["statistics_dma_frames"], 1)
            self.assertEqual(single_data["counts"]["sio_no_peer"], 1)
            single_md_text = single_md.read_text(encoding="utf-8")
            self.assertIn("# Z50II QEMU Log Diagnostics", single_md_text)
            self.assertIn("Z9_STATISTICS_DMA frames", single_md_text)
            self.assertIn("`instance 1`: 1", single_md_text)

            # Two-log diff export
            diff_json = tmp_path / "out" / "diff.json"
            diff_md = tmp_path / "out" / "diff.md"
            rc_d, _, err_d = _run_cli(
                [
                    "--baseline",
                    str(base_path),
                    "--candidate",
                    str(cand_path),
                    "--json-out",
                    str(diff_json),
                    "--md-out",
                    str(diff_md),
                ]
            )
            self.assertEqual(rc_d, 0, msg=err_d)
            diff_data = json.loads(diff_json.read_text(encoding="utf-8"))
            self.assertEqual(diff_data["mode"], "diff")
            self.assertTrue(diff_data["has_regression"])
            self.assertEqual(diff_data["deltas"]["statistics_dma_frames"]["delta_str"], "+1")
            self.assertEqual(diff_data["deltas"]["sio_no_peer"]["delta_str"], "-1")
            self.assertEqual(diff_data["deltas"]["dsp_mailbox_0x1b"]["delta_str"], "+1")
            diff_md_text = diff_md.read_text(encoding="utf-8")
            self.assertIn("# Z50II QEMU Log Regression Diff", diff_md_text)
            self.assertIn("| Z9_STATISTICS_DMA frames | 1 | 2 | +1 |", diff_md_text)
            self.assertIn("`0x3000`", diff_md_text)
            self.assertIn("`0x40003000`", diff_md_text)


if __name__ == "__main__":
    unittest.main()
