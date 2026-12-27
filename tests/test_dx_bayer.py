# SPDX-License-Identifier: GPL-2.0-or-later
"""Host-only tests for the DX fixture and its QEMU geometry constants."""

import contextlib
import importlib.util
import io
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_dx_bayer as dx  # noqa: E402

COMPILER = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")


class TestDxGeometry(unittest.TestCase):
    def test_header(self):
        self.assertEqual(dx.NZ9RAW1.unpack(dx.nz9raw1_header()),
                         (b"NZ9RAW1\0", 5600, 3728, 14, 0, 0, 16383))
        self.assertEqual(dx.NZ9RAW1.size, 32)
        self.assertEqual(dx.DX_WIDTH * dx.DX_HEIGHT * 2, 41_753_600)

    @unittest.skipUnless(COMPILER, "a C11 compiler is required for the geometry check")
    def test_c_geometry_matches_python(self):
        _, width, height, bits, cfa, black, white = dx.NZ9RAW1.unpack(dx.nz9raw1_header())
        source = f"""
#include "nikon-z502-sensor-geometry.h"
_Static_assert(Z502_DX_WIDTH == {width}, "width");
_Static_assert(Z502_DX_HEIGHT == {height}, "height");
_Static_assert(((Z502_DX_WIDTH | Z502_DX_HEIGHT) & 1) == 0, "2x2 CFA cells");
_Static_assert(Z502_DX_SAMPLE_BITS == {bits}, "bit depth");
_Static_assert(Z502_DX_CFA_RGGB == {cfa}, "RGGB");
_Static_assert(Z502_DX_BLACK_LEVEL == {black}, "black level");
_Static_assert(Z502_DX_WHITE_LEVEL == {white}, "white level");
_Static_assert(Z502_DX_RAW_ROW_BYTES == {2 * width}, "row stride");
_Static_assert(Z502_DX_RAW_FRAME_BYTES == {2 * width * height}, "payload length");
"""
        result = subprocess.run(
            [COMPILER, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsyntax-only",
             "-I", ROOT / "qemu/hw/arm", "-x", "c", "-"],
            input=source, text=True, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class TestDxBayer(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.output = self.root / "frame.raw"
        self.enterContext(patch.multiple(dx, DX_WIDTH=288, DX_HEIGHT=66))

    def test_bars_preserve_both_cfa_phases(self):
        even, odd, *_ = dx.pattern_rows("bars")
        yellow_x, red_x, blue_x = (dx.DX_WIDTH * idx // 8 for idx in (1, 5, 6))
        for x, top, bottom in ((yellow_x, (16383, 16383), (16383, 0)),
                               (red_x, (16383, 0), (0, 0)),
                               (blue_x, (0, 0), (0, 16383))):
            with self.subTest(x=x):
                self.assertEqual(struct.unpack_from("<2H", even, x * 2), top)
                self.assertEqual(struct.unpack_from("<2H", odd, x * 2), bottom)

    def test_checkerboard_switches_at_tile_boundaries(self):
        rows = list(dx.pattern_rows("checkerboard"))
        self.assertEqual(len(rows), 66)
        self.assertEqual(len(rows[0]), 576)
        self.assertEqual(rows[0][126:130], b"\xff\x3f\x00\x00")
        self.assertEqual(rows[63], rows[0])
        self.assertEqual(rows[64][126:130], b"\x00\x00\xff\x3f")
        self.assertEqual(rows[64][-2:], b"\x00\x00")

    def test_watermark_decodes_frame_id_and_preserves_raster(self):
        plain = list(dx.pattern_rows("bars"))
        code = 0x8000_0081
        rows = list(dx.watermark_rows(plain, code))
        self.assertEqual(len(rows), len(plain))
        self.assertEqual([len(row) for row in rows], [len(row) for row in plain])
        for y, expected in ((0, code), (7, code), (8, code ^ 0xffff_ffff),
                            (15, code ^ 0xffff_ffff)):
            with self.subTest(y=y):
                bits = [int(rows[y][x:x + 2] == b"\xff\x3f") for x in range(0, 512, 16)]
                decoded = sum(bit << (31 - i) for i, bit in enumerate(bits))
                self.assertEqual(decoded, expected)
                self.assertEqual(rows[y][512:], plain[y][512:])
        self.assertEqual(rows[16:], plain[16:])

    def test_raw_and_framed_payloads_match(self):
        framed = self.root / "frame.nz9raw"
        dx.write_frame(self.output, pattern="checkerboard", frame_id=0)
        dx.write_frame(framed, pattern="checkerboard", frame_id=0, framed=True)
        raw = self.output.read_bytes()
        self.assertEqual(len(raw), 288 * 66 * 2)
        self.assertEqual(framed.read_bytes(), dx.nz9raw1_header() + raw)
        self.assertFalse(dx.verify_frame(self.output))
        self.assertTrue(dx.verify_frame(framed))

    def test_verifier_rejects_corrupt_files(self):
        dx.write_frame(self.output, framed=True)
        frame = self.output.read_bytes()
        for contents, error in (
            (frame[:-1], "expected .* bytes"),
            (frame + b"\0", "expected .* bytes"),
            (b"NOTRAW!\0" + frame[8:], "invalid NZ9RAW1 header"),
            (frame[:8] + struct.pack("<I", 6048) + frame[12:], "invalid NZ9RAW1 header"),
            (frame[:20] + struct.pack("<I", 1) + frame[24:], "invalid NZ9RAW1 header"),
            (frame[:-2] + b"\x00\x40", "sample out of range"),
            (frame[32:-2] + b"\xff\xff", "sample out of range"),
        ):
            with self.subTest(error=error):
                self.output.write_bytes(contents)
                with self.assertRaisesRegex(ValueError, error):
                    dx.verify_frame(self.output)

    def test_failed_write_can_be_retried_and_keeps_existing_output(self):
        self.output.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            dx.write_frame(self.output)
        self.assertEqual(self.output.read_bytes(), b"existing")
        self.output.unlink()

        def failed_rows():
            yield bytes(dx.DX_WIDTH * 2)
            raise OSError("synthetic write failure")

        with patch.object(dx, "pattern_rows", return_value=failed_rows()):
            with self.assertRaisesRegex(OSError, "synthetic write failure"):
                dx.write_frame(self.output)
        self.assertFalse(self.output.exists())
        dx.write_frame(self.output)
        self.assertFalse(dx.verify_frame(self.output))

    def test_cli(self):
        out = str(self.output)
        with contextlib.redirect_stdout(io.StringIO()) as report:
            self.assertEqual(dx.main(["--output", out, "--nz9raw1", "--frame-id", "0x2a"]), 0)
            self.assertEqual(dx.main(["--verify", out]), 0)
        self.assertIn("Verified", report.getvalue())
        for args in (["--verify", out, "--frame-id", "0"],
                     ["--output", out, "--frame-id", "4294967296"]):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stopped:
                    dx.main(args)
                self.assertEqual(stopped.exception.code, 2)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow is optional")
    def test_image_import_cfa_phase_and_padding(self):
        from PIL import Image

        for extension in ("png", "jpg"):
            with self.subTest(extension=extension), patch.multiple(dx, DX_WIDTH=8, DX_HEIGHT=4):
                source = self.root / f"source.{extension}"
                Image.new("RGB", (1, 1), (255, 0, 0)).save(source)
                even, odd, *_ = dx.image_rows(source)
                top = struct.unpack("<8H", even)
                self.assertGreater(top[2], 16000)
                self.assertEqual(top[2], top[4])
                self.assertEqual(top[:2] + top[6:], (0,) * 4)
                self.assertEqual(top[3:6:2], (0, 0))
                self.assertEqual(odd, bytes(16))


if __name__ == "__main__":
    unittest.main()