# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/compare_hud_diff.py.

All synthetic PPM P6 fixtures are generated dynamically inside
tempfile.TemporaryDirectory(); zero binary fixtures are stored on disk.
"""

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
import compare_hud_diff as hud_diff

WIDTH = 720
HEIGHT = 480


def make_ppm_bytes(
    width: int = WIDTH,
    height: int = HEIGHT,
    *,
    bg: tuple[int, int, int] = (0, 0, 0),
    rects: list[tuple[int, int, int, int, tuple[int, int, int]]] | None = None,
    comments: list[str] | None = None,
    first_pixel: tuple[int, int, int] | None = None,
) -> bytes:
    """Build a synthetic binary PPM (P6) image in memory."""
    buf = bytearray(bytes(bg) * (width * height))
    if first_pixel is not None and width > 0 and height > 0:
        buf[0:3] = bytes(first_pixel)
    stride = width * 3
    for x, y, w, h, color in rects or []:
        row_fill = bytes(color) * w
        for dy in range(h):
            start = (y + dy) * stride + x * 3
            buf[start : start + w * 3] = row_fill

    header_lines = ["P6"]
    for comment in comments or []:
        header_lines.append(f"# {comment}")
    header_lines.append(f"{width} {height}")
    header_lines.append("255")
    header = ("\n".join(header_lines) + "\n").encode("ascii")
    return header + bytes(buf)


class TestCompareHudDiff(unittest.TestCase):
    def setUp(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.root = Path(tempdir.name)

    def write_bytes(self, name: str, data: bytes) -> Path:
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_cli(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = hud_diff.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_valid_ppm_with_comments_and_leading_whitespace_pixel(self) -> None:
        # First pixel R channel is 0x0a ('\n'); parser must consume only the
        # single whitespace separator after maxval.
        ppm = make_ppm_bytes(
            bg=(4, 8, 12),
            rects=[(200, 100, 10, 5, (240, 240, 240))],
            comments=[
                "synthetic Z50II 720x480 HUD frame",
                "second comment line before dimensions",
            ],
            first_pixel=(10, 32, 9),
        )
        width, height, rgb = hud_diff.parse_ppm_p6(ppm)
        self.assertEqual((width, height), (720, 480))
        self.assertEqual(len(rgb), 720 * 480 * 3)
        self.assertEqual(rgb[:3], b"\x0a\x20\x09")

        path = self.write_bytes("commented.ppm", ppm)
        frame = hud_diff.load_image(path)
        self.assertEqual(frame.format_name, "PPM")
        self.assertEqual(frame.frame_sha256, hashlib.sha256(rgb).hexdigest())

    def test_wrong_geometry_rejected(self) -> None:
        wrong_dim = self.write_bytes("640x480.ppm", make_ppm_bytes(width=640, height=480))
        code, stdout, stderr = self.run_cli("--image", str(wrong_dim))
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("640x480", stderr)
        self.assertIn("720x480", stderr)

    def test_truncated_ppm_and_invalid_header_rejected(self) -> None:
        full_ppm = make_ppm_bytes()
        truncated = self.write_bytes("truncated.ppm", full_ppm[:-100])
        code, _, stderr = self.run_cli("--image", str(truncated))
        self.assertEqual(code, 1)
        self.assertIn("truncated", stderr.lower())

        bad_magic = self.write_bytes("p3.ppm", b"P3\n720 480\n255\n0 0 0\n")
        code, _, stderr = self.run_cli("--image", str(bad_magic))
        self.assertEqual(code, 1)
        self.assertIn("P6", stderr)

        bad_maxval = self.write_bytes("maxval.ppm", b"P6\n720 480\n65535\n" + b"\x00" * 16)
        code, _, stderr = self.run_cli("--image", str(bad_maxval))
        self.assertEqual(code, 1)
        self.assertIn("maxval", stderr.lower())

    def test_single_frame_blank_vs_lit_bottom_shutter_aperture(self) -> None:
        blank_path = self.write_bytes("blank.ppm", make_ppm_bytes(bg=(8, 8, 8)))
        code, stdout, stderr = self.run_cli("--image", str(blank_path))
        self.assertEqual(code, 0, msg=stderr)
        blank_report = json.loads(stdout)
        self.assertEqual(blank_report["mode"], "single")
        self.assertEqual(len(blank_report["frame_sha256"]), 64)

        blank_sa = blank_report["rois"]["bottom_shutter_aperture"]
        self.assertTrue(blank_sa["is_blank"])
        self.assertEqual(blank_sa["non_black_pixels"], 0)
        self.assertEqual(blank_sa["non_black_ratio"], 0.0)
        self.assertEqual(blank_sa["unique_rgb_sample_count"], 1)
        self.assertAlmostEqual(blank_sa["mean_luma"], 8.0, places=3)

        # Light up a 40x10 white digit block inside bottom_shutter_aperture (120,420,320,52).
        lit_path = self.write_bytes(
            "lit.ppm",
            make_ppm_bytes(
                bg=(0, 0, 0),
                rects=[(150, 430, 40, 10, (255, 255, 255))],
            ),
        )
        code, stdout, stderr = self.run_cli("--image", str(lit_path))
        self.assertEqual(code, 0, msg=stderr)
        lit_report = json.loads(stdout)

        lit_sa = lit_report["rois"]["bottom_shutter_aperture"]
        self.assertFalse(lit_sa["is_blank"])
        self.assertEqual(lit_sa["non_black_pixels"], 400)
        self.assertAlmostEqual(lit_sa["non_black_ratio"], 400 / (320 * 52), places=6)
        self.assertEqual(lit_sa["unique_rgb_sample_count"], 2)
        self.assertGreater(lit_sa["mean_luma"], 0.0)
        self.assertNotEqual(lit_sa["roi_sha256"], blank_sa["roi_sha256"])

        # Top bar and right battery remain blank.
        self.assertTrue(lit_report["rois"]["top_bar"]["is_blank"])
        self.assertTrue(lit_report["rois"]["right_battery"]["is_blank"])
        # Enclosing bottom_exposure also sees the 400 lit pixels.
        self.assertEqual(lit_report["rois"]["bottom_exposure"]["non_black_pixels"], 400)

    def test_two_frame_identical_vs_changed_roi_diff(self) -> None:
        base_path = self.write_bytes("base.ppm", make_ppm_bytes(bg=(0, 0, 0)))
        same_path = self.write_bytes("same.ppm", make_ppm_bytes(bg=(0, 0, 0)))

        code, stdout, stderr = self.run_cli(
            "--baseline", str(base_path), "--candidate", str(same_path)
        )
        self.assertEqual(code, 0, msg=stderr)
        same_report = json.loads(stdout)
        self.assertTrue(same_report["pass"])
        self.assertTrue(same_report["frame_identical"])
        for roi_stats in same_report["rois"].values():
            self.assertEqual(roi_stats["diff_pixels"], 0)
            self.assertEqual(roi_stats["diff_ratio"], 0.0)
            self.assertEqual(roi_stats["mean_abs_diff"], 0.0)

        # Draw 50x10 bright yellow block (255, 255, 0) in bottom_shutter_aperture.
        changed_path = self.write_bytes(
            "changed.ppm",
            make_ppm_bytes(
                bg=(0, 0, 0),
                rects=[(140, 425, 50, 10, (255, 255, 0))],
            ),
        )
        code, stdout, stderr = self.run_cli(
            "--baseline", str(base_path), "--candidate", str(changed_path)
        )
        self.assertEqual(code, 0, msg=stderr)
        diff_report = json.loads(stdout)
        self.assertTrue(diff_report["pass"])
        self.assertFalse(diff_report["frame_identical"])

        sa_diff = diff_report["rois"]["bottom_shutter_aperture"]
        self.assertEqual(sa_diff["diff_pixels"], 500)
        self.assertAlmostEqual(sa_diff["diff_ratio"], 500 / (320 * 52), places=6)
        # Per-channel mean abs diff: 500 * (255 + 255 + 0) / (320 * 52 * 3)
        expected_mad = (500 * 510) / (320 * 52 * 3)
        self.assertAlmostEqual(sa_diff["mean_abs_diff"], expected_mad, places=4)
        self.assertEqual(sa_diff["baseline_non_black"], 0)
        self.assertEqual(sa_diff["candidate_non_black"], 500)
        self.assertEqual(diff_report["rois"]["top_bar"]["diff_pixels"], 0)
        self.assertEqual(diff_report["rois"]["center_liveview"]["diff_pixels"], 0)

    def test_require_roi_changed_pass_and_fail_exit_codes(self) -> None:
        base_path = self.write_bytes("base.ppm", make_ppm_bytes(bg=(0, 0, 0)))
        top_only_path = self.write_bytes(
            "top_only.ppm",
            make_ppm_bytes(bg=(0, 0, 0), rects=[(10, 10, 20, 10, (200, 200, 200))]),
        )

        # Require top_bar changed -> PASS (exit 0).
        code, stdout, stderr = self.run_cli(
            "--baseline",
            str(base_path),
            "--candidate",
            str(top_only_path),
            "--require-roi-changed",
            "top_bar",
        )
        self.assertEqual(code, 0, msg=stderr)
        pass_report = json.loads(stdout)
        self.assertTrue(pass_report["pass"])
        self.assertEqual(pass_report["failed_required_rois"], [])

        # Require bottom_shutter_aperture changed -> FAIL (exit 1).
        code, stdout, stderr = self.run_cli(
            "--baseline",
            str(base_path),
            "--candidate",
            str(top_only_path),
            "--require-roi-changed",
            "bottom_shutter_aperture",
        )
        self.assertEqual(code, 1, msg=stderr)
        fail_report = json.loads(stdout)
        self.assertFalse(fail_report["pass"])
        self.assertEqual(fail_report["failed_required_rois"], ["bottom_shutter_aperture"])

    def test_custom_roi_override_and_new_roi(self) -> None:
        img_path = self.write_bytes(
            "custom.ppm",
            make_ppm_bytes(
                bg=(0, 0, 0),
                rects=[(10, 10, 5, 5, (100, 150, 200))],
            ),
        )
        code, stdout, stderr = self.run_cli(
            "--image",
            str(img_path),
            "--roi",
            "custom_patch=10,10,5,5",
            "--roi",
            "top_bar=0,0,50,50",
        )
        self.assertEqual(code, 0, msg=stderr)
        report = json.loads(stdout)
        self.assertIn("custom_patch", report["rois"])
        self.assertEqual(report["rois"]["custom_patch"]["non_black_pixels"], 25)
        self.assertEqual(report["rois"]["custom_patch"]["non_black_ratio"], 1.0)
        self.assertEqual(
            report["rois"]["top_bar"]["rect"], {"x": 0, "y": 0, "w": 50, "h": 50}
        )
        self.assertEqual(report["rois"]["top_bar"]["non_black_pixels"], 25)

        # Out-of-bounds custom ROI must fail with exit code 1.
        code, _, stderr = self.run_cli(
            "--image", str(img_path), "--roi", "oob=700,460,40,40"
        )
        self.assertEqual(code, 1)
        self.assertIn("exceeds frame bounds", stderr)

    def test_json_and_markdown_output_generation(self) -> None:
        base_path = self.write_bytes("base.ppm", make_ppm_bytes(bg=(0, 0, 0)))
        cand_path = self.write_bytes(
            "cand.ppm",
            make_ppm_bytes(
                bg=(0, 0, 0),
                rects=[(580, 420, 20, 10, (0, 220, 0))],
            ),
        )

        # Single-frame exports.
        single_json = self.root / "out" / "single.json"
        single_md = self.root / "out" / "single.md"
        code, stdout, stderr = self.run_cli(
            "--image",
            str(cand_path),
            "--json-out",
            str(single_json),
            "--md-out",
            str(single_md),
        )
        self.assertEqual(code, 0, msg=stderr)
        self.assertTrue(single_json.is_file())
        self.assertTrue(single_md.is_file())
        self.assertEqual(json.loads(single_json.read_text(encoding="utf-8")), json.loads(stdout))
        single_md_text = single_md.read_text(encoding="utf-8")
        self.assertIn("# HUD Single-Frame Inspection Report", single_md_text)
        self.assertIn("`right_battery`", single_md_text)
        self.assertIn("`bottom_shutter_aperture`", single_md_text)

        # Two-frame exports.
        cmp_json = self.root / "out" / "compare.json"
        cmp_md = self.root / "out" / "compare.md"
        code, stdout, stderr = self.run_cli(
            "--baseline",
            str(base_path),
            "--candidate",
            str(cand_path),
            "--require-roi-changed",
            "right_battery",
            "--json-out",
            str(cmp_json),
            "--md-out",
            str(cmp_md),
        )
        self.assertEqual(code, 0, msg=stderr)
        self.assertTrue(cmp_json.is_file())
        self.assertTrue(cmp_md.is_file())
        self.assertEqual(json.loads(cmp_json.read_text(encoding="utf-8")), json.loads(stdout))
        cmp_md_text = cmp_md.read_text(encoding="utf-8")
        self.assertIn("# HUD Two-Frame Comparison Report", cmp_md_text)
        self.assertIn("`PASS`", cmp_md_text)
        self.assertIn("`right_battery`", cmp_md_text)

    def test_invalid_cli_arguments_return_exit_code_1(self) -> None:
        img_path = self.write_bytes("ok.ppm", make_ppm_bytes())

        # No arguments at all.
        code, _, stderr = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn("error:", stderr)

        # Missing --candidate.
        code, _, stderr = self.run_cli("--baseline", str(img_path))
        self.assertEqual(code, 1)
        self.assertIn("--candidate", stderr)

        # Unknown ROI in --require-roi-changed.
        code, _, stderr = self.run_cli(
            "--baseline",
            str(img_path),
            "--candidate",
            str(img_path),
            "--require-roi-changed",
            "nonexistent_roi",
        )
        self.assertEqual(code, 1)
        self.assertIn("unknown ROI", stderr)

        # Missing file.
        code, _, stderr = self.run_cli("--image", str(self.root / "missing.ppm"))
        self.assertEqual(code, 1)
        self.assertIn("not found", stderr.lower())

    def test_threshold_boundary_and_unique_rgb_count(self) -> None:
        # (16, 16, 16) is NOT > 16; (17, 0, 0) IS > 16.
        img_path = self.write_bytes(
            "threshold.ppm",
            make_ppm_bytes(
                bg=(16, 16, 16),
                rects=[
                    (120, 420, 10, 10, (17, 0, 0)),
                    (130, 420, 10, 10, (0, 20, 0)),
                ],
            ),
        )
        code, stdout, stderr = self.run_cli("--image", str(img_path))
        self.assertEqual(code, 0, msg=stderr)
        report = json.loads(stdout)
        sa = report["rois"]["bottom_shutter_aperture"]
        self.assertEqual(sa["non_black_pixels"], 200)
        self.assertEqual(sa["unique_rgb_sample_count"], 3)
        self.assertFalse(sa["is_blank"])


if __name__ == "__main__":
    unittest.main()
