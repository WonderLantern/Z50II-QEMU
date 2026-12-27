# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_hud_audit.py using synthetic PPM P6 fixtures."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import m5_hud_audit as hud_audit


WIDTH = 720
HEIGHT = 480


def make_ppm_bytes(
    width: int = WIDTH,
    height: int = HEIGHT,
    *,
    bg: tuple[int, int, int] = (12, 16, 20),
    rects: list[tuple[int, int, int, int, tuple[int, int, int]]] | None = None,
    comment: str | None = None,
    first_pixel: tuple[int, int, int] | None = None,
) -> bytes:
    """Build a synthetic binary PPM P6 image in memory."""
    buf = bytearray(bytes(bg) * (width * height))
    if first_pixel is not None and width > 0 and height > 0:
        buf[0:3] = bytes(first_pixel)
    stride = width * 3
    for x, y, w, h, color in rects or []:
        row_fill = bytes(color) * w
        for dy in range(h):
            start = (y + dy) * stride + x * 3
            buf[start:start + w * 3] = row_fill
    header = "P6\n"
    if comment is not None:
        header += f"# {comment}\n"
    header += f"{width} {height}\n255\n"
    return header.encode("ascii") + bytes(buf)


class TestM5HudAudit(unittest.TestCase):
    def setUp(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.root = Path(tempdir.name)

    def write_ppm(self, name: str, data: bytes) -> Path:
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_cli(self, *args: str) -> tuple[int, dict]:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = hud_audit.main(list(args))
        return code, json.loads(stdout.getvalue())

    def test_ppm_p6_parse_with_comment_and_leading_newline_pixel(self) -> None:
        # First pixel R byte is 0x0a ('\n'); parser must not swallow it as header whitespace.
        ppm = make_ppm_bytes(
            bg=(10, 20, 30),
            rects=[(100, 100, 20, 10, (200, 210, 220))],
            comment="synthetic z502 frame",
            first_pixel=(10, 20, 30),
        )
        width, height, rgb = hud_audit.parse_ppm_p6(ppm)
        self.assertEqual((width, height), (720, 480))
        self.assertEqual(len(rgb), 720 * 480 * 3)
        self.assertEqual(rgb[:3], b"\x0a\x14\x1e")

        with self.assertRaises(ValueError):
            hud_audit.parse_ppm_p6(b"P3\n2 2\n255\n0 0 0")
        with self.assertRaises(ValueError):
            hud_audit.parse_ppm_p6(b"P6\n2 2\n255\n" + b"\x00" * 5)

    def test_rejects_wrong_geometry(self) -> None:
        bad = self.write_ppm(
            "small.ppm",
            make_ppm_bytes(640, 480, rects=[(10, 10, 20, 20, (255, 255, 255))]),
        )
        good = self.write_ppm(
            "good.ppm",
            make_ppm_bytes(rects=[(570, 452, 30, 16, (255, 255, 255))]),
        )
        code, report = self.run_cli("--stock", str(bad), "--patched", str(good))
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertTrue(any("expected geometry 720x480, got 640x480" in e for e in report["errors"]))

    def test_rejects_all_black_and_uniform_frames(self) -> None:
        black = self.write_ppm("black.ppm", make_ppm_bytes(bg=(0, 0, 0)))
        solid = self.write_ppm("solid.ppm", make_ppm_bytes(bg=(64, 64, 64)))
        code, report = self.run_cli("--stock", str(black), "--patched", str(solid))
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertTrue(any("all-black degenerate frame" in e for e in report["errors"]))
        self.assertTrue(any("uniform solid-color degenerate frame" in e for e in report["errors"]))

    def test_stock_vs_patched_roi_diff_pass_and_unpatched_fail(self) -> None:
        # Stock draws a small battery outline; patched draws percentage text pixels inside ROI.
        base_rects = [(20, 20, 60, 20, (180, 180, 180))]
        stock = self.write_ppm(
            "stock.ppm",
            make_ppm_bytes(rects=base_rects + [(570, 456, 20, 10, (100, 220, 100))]),
        )
        patched = self.write_ppm(
            "patched.ppm",
            make_ppm_bytes(rects=base_rects + [(570, 456, 48, 16, (255, 255, 255))]),
        )

        code, report = self.run_cli(
            "--stock", str(stock),
            "--patched", str(patched),
            "--roi", "560,448,150,32",
        )
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        comp = report["comparison"]
        self.assertGreater(comp["roi_diff"]["diff_pixels"], 0)
        self.assertGreater(comp["roi_diff"]["diff_ratio"], 0.0)
        self.assertEqual(comp["stock"]["sha256"], hashlib.sha256(stock.read_bytes()).hexdigest())
        self.assertEqual(comp["patched"]["sha256"], hashlib.sha256(patched.read_bytes()).hexdigest())
        self.assertGreater(comp["patched"]["roi_foreground_pixels"], 0)

        # Unpatched: differs outside ROI, identical inside ROI -> must fail.
        unpatched = self.write_ppm(
            "unpatched.ppm",
            make_ppm_bytes(
                rects=[(30, 30, 60, 20, (240, 200, 100)), (570, 456, 20, 10, (100, 220, 100))]
            ),
        )
        code_fail, report_fail = self.run_cli(
            "--stock", str(stock),
            "--patched", str(unpatched),
            "--roi", "560,448,150,32",
        )
        self.assertEqual(code_fail, 1)
        self.assertFalse(report_fail["pass"])
        self.assertEqual(report_fail["comparison"]["roi_diff"]["diff_pixels"], 0)
        self.assertTrue(any("ROI diff too small" in e for e in report_fail["errors"]))

    def test_four_modes_pass_via_cli_and_manifest(self) -> None:
        frames = {
            "view15": self.write_ppm(
                "v15.ppm",
                make_ppm_bytes(rects=[(570, 454, 40, 16, (240, 240, 240))]),
            ),
            "view16": self.write_ppm(
                "v16.ppm",
                make_ppm_bytes(rects=[(400, 420, 40, 16, (240, 240, 240))]),
            ),
            "view17": self.write_ppm(
                "v17.ppm",
                make_ppm_bytes(rects=[(570, 454, 40, 16, (255, 60, 60)), (40, 40, 80, 20, (200, 0, 0))]),
            ),
            "view18": self.write_ppm(
                "v18.ppm",
                make_ppm_bytes(rects=[(400, 440, 44, 16, (255, 220, 80)), (40, 40, 80, 20, (200, 0, 0))]),
            ),
        }

        cli_args: list[str] = []
        for mode, path in frames.items():
            cli_args.extend(["--mode-frame", f"{mode}={path}"])
        code, report = self.run_cli(*cli_args)
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["modes"]["unique_sha256_count"], 4)
        self.assertEqual(len(report["modes"]["pairwise_diffs"]), 6)
        self.assertTrue(all(pair["distinct"] for pair in report["modes"]["pairwise_diffs"]))

        manifest_path = self.root / "modes.json"
        manifest_path.write_text(
            json.dumps({"modes": {k: v.name for k, v in frames.items()}}),
            encoding="utf-8",
        )
        out_path = self.root / "hud-report.json"
        code_m = hud_audit.main(["--modes-json", str(manifest_path), "--json-out", str(out_path)])
        report_m = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(code_m, 0, report_m)
        self.assertTrue(report_m["pass"], report_m)

    def test_four_modes_rejects_forbidden_err_hash(self) -> None:
        err_bytes = make_ppm_bytes(rects=[(300, 200, 120, 60, (255, 0, 0))])
        err_hash = hashlib.sha256(err_bytes).hexdigest()
        v15 = self.write_ppm("v15.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (240, 240, 240))]))
        v16 = self.write_ppm("v16.ppm", err_bytes)
        v17 = self.write_ppm("v17.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (80, 240, 80))]))
        v18 = self.write_ppm("v18.ppm", make_ppm_bytes(rects=[(400, 440, 40, 16, (80, 160, 255))]))

        code, report = self.run_cli(
            "--mode-frame", f"view15={v15}",
            "--mode-frame", f"view16={v16}",
            "--mode-frame", f"view17={v17}",
            "--mode-frame", f"view18={v18}",
            "--forbid-hash", err_hash[:12],
        )
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertEqual(report["modes"]["modes"]["view16"]["forbidden_hash_match"], err_hash[:12])
        self.assertTrue(any("forbidden Err-screen hash" in e for e in report["errors"]))

    def test_four_modes_rejects_duplicate_and_missing_frames(self) -> None:
        v15 = self.write_ppm("v15.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (240, 240, 240))]))
        v16 = self.write_ppm("v16-dup.ppm", v15.read_bytes())
        v17 = self.write_ppm("v17.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (80, 240, 80))]))
        v18 = self.write_ppm("v18.ppm", make_ppm_bytes(rects=[(400, 440, 40, 16, (80, 160, 255))]))

        code_dup, report_dup = self.run_cli(
            "--mode-frame", f"view15={v15}",
            "--mode-frame", f"view16={v16}",
            "--mode-frame", f"view17={v17}",
            "--mode-frame", f"view18={v18}",
        )
        self.assertEqual(code_dup, 1)
        self.assertFalse(report_dup["pass"])
        self.assertTrue(any("duplicate full-frame SHA-256" in e for e in report_dup["errors"]))
        self.assertTrue(any("indistinguishable in HUD ROI" in e for e in report_dup["errors"]))

        code_miss, report_miss = self.run_cli(
            "--mode-frame", f"view15={v15}",
            "--mode-frame", f"view17={v17}",
            "--mode-frame", f"view18={v18}",
        )
        self.assertEqual(code_miss, 1)
        self.assertFalse(report_miss["pass"])
        self.assertEqual(report_miss["modes"]["missing_modes"], ["view16"])

    def test_four_modes_rejects_identical_hud_roi_even_with_different_full_hashes(self) -> None:
        # view15 and view16 differ at top-left (outside hud-roi) but are identical inside hud-roi.
        hud_rect = (570, 454, 40, 16, (240, 240, 240))
        v15 = self.write_ppm("v15.ppm", make_ppm_bytes(rects=[hud_rect, (10, 10, 10, 10, (100, 0, 0))]))
        v16 = self.write_ppm("v16.ppm", make_ppm_bytes(rects=[hud_rect, (10, 10, 10, 10, (0, 100, 0))]))
        v17 = self.write_ppm("v17.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (80, 240, 80))]))
        v18 = self.write_ppm("v18.ppm", make_ppm_bytes(rects=[(570, 454, 40, 16, (80, 160, 255))]))

        code, report = self.run_cli(
            "--mode-frame", f"view15={v15}",
            "--mode-frame", f"view16={v16}",
            "--mode-frame", f"view17={v17}",
            "--mode-frame", f"view18={v18}",
            "--hud-roi", "560,448,150,32",
        )
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertEqual(report["modes"]["unique_sha256_count"], 4)
        self.assertTrue(any("view15 and view16 are indistinguishable" in e for e in report["errors"]))

    def test_default_battery_roi_is_measured_650_392_70_38(self) -> None:
        self.assertEqual(hud_audit.DEFAULT_BATTERY_ROI, hud_audit.Roi(650, 392, 70, 38))

        base_rects = [(20, 20, 60, 20, (180, 180, 180))]
        stock = self.write_ppm(
            "stock_new_roi.ppm",
            make_ppm_bytes(rects=base_rects + [(658, 400, 24, 14, (100, 220, 100))]),
        )
        patched = self.write_ppm(
            "patched_new_roi.ppm",
            make_ppm_bytes(rects=base_rects + [(658, 400, 50, 20, (255, 255, 255))]),
        )
        code, report = self.run_cli("--stock", str(stock), "--patched", str(patched))
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["roi"], {"x": 650, "y": 392, "w": 70, "h": 38})
        self.assertEqual(report["comparison"]["roi_diff"]["total_pixels"], 70 * 38)
        self.assertGreater(report["comparison"]["roi_diff"]["diff_pixels"], 0)
        self.assertGreater(report["comparison"]["patched"]["roi_foreground_pixels"], 0)

        # Changes only inside the legacy 560,448,150,32 strip must fail under the new default ROI,
        # while still passing when the caller explicitly overrides --roi.
        legacy_only = self.write_ppm(
            "patched_legacy_only.ppm",
            make_ppm_bytes(
                rects=base_rects
                + [(658, 400, 24, 14, (100, 220, 100)), (570, 456, 48, 16, (255, 255, 255))]
            ),
        )
        code_default_fail, report_default_fail = self.run_cli(
            "--stock", str(stock), "--patched", str(legacy_only)
        )
        self.assertEqual(code_default_fail, 1)
        self.assertFalse(report_default_fail["pass"])
        self.assertEqual(report_default_fail["comparison"]["roi_diff"]["diff_pixels"], 0)

        code_override_ok, report_override_ok = self.run_cli(
            "--stock", str(stock),
            "--patched", str(legacy_only),
            "--roi", "560,448,150,32",
        )
        self.assertEqual(code_override_ok, 0, report_override_ok)
        self.assertTrue(report_override_ok["pass"], report_override_ok)
        self.assertEqual(report_override_ok["roi"], {"x": 560, "y": 448, "w": 150, "h": 32})

    def test_stock_modes_json_per_mode_roi_diff_pass(self) -> None:
        mode_markers = {
            "view15": (40, 40, 60, 20, (220, 220, 220)),
            "view16": (140, 40, 60, 20, (80, 220, 120)),
            "view17": (240, 40, 60, 20, (240, 120, 80)),
            "view18": (340, 40, 60, 20, (120, 160, 255)),
        }
        stock_frames: dict[str, str] = {}
        patched_frames: dict[str, str] = {}
        for idx, (mode, marker) in enumerate(mode_markers.items()):
            stock_path = self.write_ppm(
                f"stock_{mode}.ppm",
                make_ppm_bytes(
                    bg=(0, 0, 0),
                    rects=[marker, (658, 400, 20, 12, (80, 180, 80))],
                ),
            )
            patched_path = self.write_ppm(
                f"patched_{mode}.ppm",
                make_ppm_bytes(
                    bg=(0, 0, 0),
                    rects=[marker, (658, 400, 36 + idx * 4, 18, (255, 255, 255))],
                ),
            )
            stock_frames[mode] = stock_path.name
            patched_frames[mode] = patched_path.name

        stock_manifest = self.root / "stock_modes.json"
        patched_manifest = self.root / "patched_modes.json"
        stock_manifest.write_text(json.dumps({"modes": stock_frames}), encoding="utf-8")
        patched_manifest.write_text(json.dumps({"modes": patched_frames}), encoding="utf-8")

        code, report = self.run_cli(
            "--stock-modes-json", str(stock_manifest),
            "--modes-json", str(patched_manifest),
        )
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["roi"], {"x": 650, "y": 392, "w": 70, "h": 38})
        self.assertIsNone(report["comparison"])
        self.assertTrue(report["modes"]["pass"])

        per_mode = report["per_mode_roi_diff"]
        self.assertIsNotNone(per_mode)
        self.assertEqual(list(per_mode.keys()), ["view15", "view16", "view17", "view18"])
        for idx, mode in enumerate(("view15", "view16", "view17", "view18")):
            entry = per_mode[mode]
            expected_patched_fg = (36 + idx * 4) * 18
            self.assertTrue(entry["pass"], entry)
            self.assertEqual(entry["total_pixels"], 70 * 38)
            self.assertEqual(entry["diff_pixels"], expected_patched_fg)
            self.assertGreater(entry["diff_ratio"], 0.0)
            self.assertEqual(entry["stock_roi_foreground_pixels"], 20 * 12)
            self.assertEqual(entry["patched_roi_foreground_pixels"], expected_patched_fg)
            self.assertEqual(entry["roi_foreground_pixels"], expected_patched_fg)

    def test_stock_modes_json_per_mode_roi_diff_negative_cases(self) -> None:
        mode_markers = {
            "view15": (40, 40, 60, 20, (220, 220, 220)),
            "view16": (140, 40, 60, 20, (80, 220, 120)),
            "view17": (240, 40, 60, 20, (240, 120, 80)),
            "view18": (340, 40, 60, 20, (120, 160, 255)),
        }
        stock_frames: dict[str, str] = {}
        patched_frames: dict[str, str] = {}
        for mode, marker in mode_markers.items():
            stock_path = self.write_ppm(
                f"neg_stock_{mode}.ppm",
                make_ppm_bytes(bg=(0, 0, 0), rects=[marker, (658, 400, 20, 12, (80, 180, 80))]),
            )
            if mode == "view17":
                # Identical inside battery ROI (differs only outside ROI).
                patched_rects = [
                    marker,
                    (10, 440, 40, 20, (255, 255, 0)),
                    (658, 400, 20, 12, (80, 180, 80)),
                ]
            elif mode == "view18":
                # All-black inside battery ROI (0 foreground pixels) despite differing from stock.
                patched_rects = [marker]
            else:
                patched_rects = [marker, (658, 400, 44, 18, (255, 255, 255))]
            patched_path = self.write_ppm(
                f"neg_patched_{mode}.ppm",
                make_ppm_bytes(bg=(0, 0, 0), rects=patched_rects),
            )
            stock_frames[mode] = stock_path.name
            patched_frames[mode] = patched_path.name

        stock_manifest = self.root / "neg_stock_modes.json"
        patched_manifest = self.root / "neg_patched_modes.json"
        stock_manifest.write_text(json.dumps({"modes": stock_frames}), encoding="utf-8")
        patched_manifest.write_text(json.dumps({"modes": patched_frames}), encoding="utf-8")

        code, report = self.run_cli(
            "--stock-modes-json", str(stock_manifest),
            "--modes-json", str(patched_manifest),
        )
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        per_mode = report["per_mode_roi_diff"]
        self.assertTrue(per_mode["view15"]["pass"])
        self.assertTrue(per_mode["view16"]["pass"])
        self.assertFalse(per_mode["view17"]["pass"])
        self.assertEqual(per_mode["view17"]["diff_pixels"], 0)
        self.assertFalse(per_mode["view18"]["pass"])
        self.assertEqual(per_mode["view18"]["patched_roi_foreground_pixels"], 0)
        self.assertTrue(any("per_mode_roi_diff[view17]" in e and "ROI diff too small" in e for e in report["errors"]))
        self.assertTrue(
            any("per_mode_roi_diff[view18]" in e and "0 non-black foreground pixels" in e for e in report["errors"])
        )

        # Missing a stock mode in --stock-modes-json must fail cleanly.
        incomplete_stock = self.root / "incomplete_stock_modes.json"
        incomplete_stock.write_text(
            json.dumps({"modes": {k: v for k, v in stock_frames.items() if k != "view18"}}),
            encoding="utf-8",
        )
        code_miss, report_miss = self.run_cli(
            "--stock-modes-json", str(incomplete_stock),
            "--modes-json", str(patched_manifest),
        )
        self.assertEqual(code_miss, 1)
        self.assertFalse(report_miss["pass"])
        self.assertFalse(report_miss["per_mode_roi_diff"]["view18"]["pass"])
        self.assertTrue(any("missing stock frame for mode view18" in e for e in report_miss["errors"]))

        # --stock-modes-json without --modes-json or --mode-frame must be rejected by CLI parser.
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                hud_audit.main(["--stock-modes-json", str(stock_manifest)])
        self.assertEqual(ctx.exception.code, 2)

    def test_combined_stock_patched_and_four_modes_runs_both_sections(self) -> None:
        stock = self.write_ppm("stock.ppm", make_ppm_bytes(rects=[(658, 400, 20, 10, (100, 220, 100))]))
        patched = self.write_ppm("patched.ppm", make_ppm_bytes(rects=[(658, 400, 48, 16, (255, 255, 255))]))
        v15 = self.write_ppm("v15.ppm", make_ppm_bytes(rects=[(658, 400, 40, 16, (240, 240, 240))]))
        v16 = self.write_ppm("v16.ppm", make_ppm_bytes(rects=[(400, 420, 40, 16, (240, 240, 240))]))
        v17 = self.write_ppm("v17.ppm", make_ppm_bytes(rects=[(658, 400, 40, 16, (255, 60, 60))]))
        v18 = self.write_ppm("v18.ppm", make_ppm_bytes(rects=[(400, 440, 44, 16, (255, 220, 80))]))

        code, report = self.run_cli(
            "--stock", str(stock),
            "--patched", str(patched),
            "--mode-frame", f"view15={v15}",
            "--mode-frame", f"view16={v16}",
            "--mode-frame", f"view17={v17}",
            "--mode-frame", f"view18={v18}",
        )
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"])
        self.assertIsNotNone(report["comparison"])
        self.assertIsNotNone(report["modes"])
        self.assertIsNone(report["per_mode_roi_diff"])
        self.assertTrue(report["comparison"]["pass"])
        self.assertTrue(report["modes"]["pass"])


if __name__ == "__main__":
    unittest.main()
