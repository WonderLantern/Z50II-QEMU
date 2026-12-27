# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for tools/nef_decode_bridge.py (pure stdlib, zero committed binaries)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import nef_decode_bridge as bridge

DX_SIZE = (5600, 3728)


def make_synthetic_jpeg(width: int, height: int, *, uniform: bool = False) -> bytes:
    """Build a valid 8-bit grayscale baseline JPEG with Exif APP1."""

    def segment(marker: int, payload: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))  # 00 -> 0, 01 -> 11
    ac = bytes((16, 1)) + bytes(15) + bytes(1)  # 0 -> EOB
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    top = 0 if uniform else blocks // 2
    bits = "000" * top + "01011111111110" + "000" * (blocks - top - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    exif = struct.pack("<2sHIH", b"II", 42, 8, 0) + bytes(4)
    app1 = segment(0xE1, b"Exif\0\0" + exif)
    return b"\xff\xd8" + app1 + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def _tiff_ifd(endian: str, items: list[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    out = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        out += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            out += struct.pack(endian + "H", value) + b"\0\0"
        else:
            out += struct.pack(endian + "I", value)
    out += struct.pack(endian + "I", next_ifd)
    return bytes(out)


def make_synthetic_he_nef(width: int, height: int, *, mode: int = 13) -> bytes:
    """Build a valid 14-bit Nikon HE NEF container with SubIFD, MakerNote, and JPEG preview."""
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = make_synthetic_jpeg(16, 8)
    sensor = b"\xff\x10\xff\x50synthetic_he_payload\xff\x11"
    pixels = preview + len(thumbnail)
    model = pixels + len(sensor)
    model_string = b"NIKON Z50II\0"
    payload = bytearray(model + len(model_string))
    payload[:8] = header

    def place(offset: int, blob: bytes) -> None:
        payload[offset : offset + len(blob)] = blob

    place(
        root,
        _tiff_ifd(
            endian,
            [
                (272, 2, len(model_string), model),
                (330, 4, 1, raw),
                (513, 4, 1, preview),
                (514, 4, 1, len(thumbnail)),
                (34665, 4, 1, exif),
            ],
        ),
    )
    place(
        raw,
        _tiff_ifd(
            endian,
            [
                (254, 4, 1, 0),
                (256, 4, 1, width),
                (257, 4, 1, height),
                (258, 3, 1, 14),
                (259, 3, 1, 0x8799),
                (262, 3, 1, 32803),
                (273, 4, 1, pixels),
                (279, 4, 1, len(sensor)),
            ],
        ),
    )
    makernote = (
        b"Nikon\0\x02\x10\0\0"
        + header
        + _tiff_ifd(endian, [(0x51, 7, 12, 26)])
        + bytes(10)
        + struct.pack(endian + "H", mode)
    )
    place(exif, _tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail)
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


MOCK_DECODER_SOURCE = """\
import argparse
from pathlib import Path
import struct

parser = argparse.ArgumentParser()
parser.add_argument("--mode", choices=("gradient14", "gradient8", "black", "flat"), default="gradient14")
parser.add_argument("--width", type=int, default=5600)
parser.add_argument("--height", type=int, default=3728)
parser.add_argument("input_path")
parser.add_argument("output_path")
args = parser.parse_args()

w, h = args.width, args.height
out = Path(args.output_path)

if args.mode == "gradient14":
    header = f"P6\\n{w} {h}\\n16383\\n".encode("ascii")
    row_a = struct.pack(">HHH", 1200, 4800, 9600) * w
    row_b = struct.pack(">HHH", 14200, 7200, 2400) * w
    half = h // 2
    with out.open("wb") as fh:
        fh.write(header)
        fh.write(row_a * half)
        fh.write(row_b * (h - half))
elif args.mode == "gradient8":
    header = f"P6\\n{w} {h}\\n255\\n".encode("ascii")
    row_a = bytes((40, 120, 200)) * w
    row_b = bytes((210, 90, 30)) * w
    half = h // 2
    with out.open("wb") as fh:
        fh.write(header)
        fh.write(row_a * half)
        fh.write(row_b * (h - half))
elif args.mode == "black":
    header = f"P6\\n{w} {h}\\n255\\n".encode("ascii")
    row = bytes(w * 3)
    with out.open("wb") as fh:
        fh.write(header)
        fh.write(row * h)
elif args.mode == "flat":
    header = f"P6\\n{w} {h}\\n255\\n".encode("ascii")
    row = bytes((64, 64, 64)) * w
    with out.open("wb") as fh:
        fh.write(header)
        fh.write(row * h)
"""


class TestNefDecodeBridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.valid_jpg = make_synthetic_jpeg(*DX_SIZE)
        cls.valid_nef = make_synthetic_he_nef(*DX_SIZE)

    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)
        self.mock_script = self.root / "mock_decoder.py"
        self.mock_script.write_text(MOCK_DECODER_SOURCE, encoding="utf-8")

    def _mock_cmd(self, *, mode: str = "gradient14", width: int = 5600, height: int = 3728) -> str:
        return (
            f'"{sys.executable}" "{self.mock_script}" '
            f"--mode {mode} --width {width} --height {height} {{input}} {{output}}"
        )

    def test_probe_decoders_returns_valid_json_schema(self) -> None:
        stdout = io.StringIO()
        cmd_tpl = self._mock_cmd()
        with contextlib.redirect_stdout(stdout):
            code = bridge.main(["--probe-decoders", "--decoder-cmd", cmd_tpl])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["tool"], "nef_decode_bridge")
        self.assertIn("decoders", payload)
        for key in ("rawpy", "dcraw_emu", "darktable-cli", "exiftool", "pillow", "decoder_cmd"):
            self.assertIn(key, payload["decoders"])
            self.assertIn("available", payload["decoders"][key])
        self.assertTrue(payload["decoders"]["decoder_cmd"]["configured"])
        self.assertTrue(payload["decoders"]["decoder_cmd"]["valid_template"])
        self.assertTrue(payload["decoders"]["decoder_cmd"]["available"])
        self.assertTrue(payload["has_nef_pixel_decoder"])
        self.assertEqual(payload["preferred_nef_decoder"], "decoder_cmd")

    def test_positive_batch_jpg_and_he_nef_with_mock_decoder_and_reports(self) -> None:
        export_dir = self.root / "export" / "DCIM" / "100NZ502"
        export_dir.mkdir(parents=True)
        (export_dir / "DSC_0001.JPG").write_bytes(self.valid_jpg)
        (export_dir / "DSC_0001.NEF").write_bytes(self.valid_nef)

        json_out = self.root / "reports" / "bridge.json"
        md_out = self.root / "reports" / "bridge.md"

        code = bridge.main(
            [
                "--dir",
                str(self.root / "export"),
                "--decoder-cmd",
                self._mock_cmd(mode="gradient14", width=5600, height=3728),
                "--require-pixel-decode",
                "--json-out",
                str(json_out),
                "--md-out",
                str(md_out),
            ]
        )
        self.assertEqual(code, 0)
        self.assertTrue(json_out.is_file())
        self.assertTrue(md_out.is_file())

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["pass"])
        self.assertEqual(report["summary"]["total_files"], 2)
        self.assertEqual(report["summary"]["jpg_count"], 1)
        self.assertEqual(report["summary"]["nef_count"], 1)
        self.assertEqual(report["summary"]["pixel_passed"], 2)

        by_kind = {item["kind"]: item for item in report["files"]}
        self.assertEqual(by_kind["jpg"]["container_status"], "passed")
        self.assertEqual(by_kind["jpg"]["pixel_decode_status"], "passed")
        self.assertEqual(by_kind["jpg"]["geometry"]["container"], [5600, 3728])

        nef_row = by_kind["nef"]
        self.assertEqual(nef_row["container_status"], "passed")
        self.assertEqual(nef_row["container_details"]["bits_per_sample"], 14)
        self.assertEqual(nef_row["container_details"]["compression"], "he")
        self.assertEqual(nef_row["pixel_decode_status"], "passed")
        self.assertEqual(nef_row["pixel_decoder"], "decoder_cmd")
        self.assertEqual(nef_row["geometry"]["decoded"], [5600, 3728])
        self.assertFalse(nef_row["pixel_stats"]["is_all_black"])
        self.assertFalse(nef_row["pixel_stats"]["is_flat"])
        self.assertTrue(nef_row["pixel_stats"]["dynamic_range_14bit"]["in_range"])

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("PASS", md_text)
        self.assertIn("DSC_0001.JPG", md_text)
        self.assertIn("DSC_0001.NEF", md_text)

    def test_negative_all_black_decoded_image_rejected(self) -> None:
        nef_path = self.root / "DSC_BLACK.NEF"
        nef_path.write_bytes(self.valid_nef)
        json_out = self.root / "black.json"

        code = bridge.main(
            [
                "--file",
                str(nef_path),
                "--decoder-cmd",
                self._mock_cmd(mode="black", width=5600, height=3728),
                "--json-out",
                str(json_out),
            ]
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertEqual(row["container_status"], "passed")
        self.assertEqual(row["pixel_decode_status"], "failed")
        self.assertIn("all-black", row["pixel_decode_error"])

    def test_negative_single_color_flat_decoded_image_rejected(self) -> None:
        nef_path = self.root / "DSC_FLAT.NEF"
        nef_path.write_bytes(self.valid_nef)
        json_out = self.root / "flat.json"

        code = bridge.main(
            [
                "--file",
                str(nef_path),
                "--decoder-cmd",
                self._mock_cmd(mode="flat", width=5600, height=3728),
                "--json-out",
                str(json_out),
            ]
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["pass"])
        self.assertEqual(report["files"][0]["pixel_decode_status"], "failed")
        self.assertIn("flat", report["files"][0]["pixel_decode_error"])

    def test_negative_wrong_decoded_dimensions_6048x4032_rejected(self) -> None:
        nef_path = self.root / "DSC_WRONG_DIM.NEF"
        nef_path.write_bytes(self.valid_nef)
        json_out = self.root / "wrong_dim.json"

        code = bridge.main(
            [
                "--file",
                str(nef_path),
                "--decoder-cmd",
                self._mock_cmd(mode="gradient8", width=6048, height=4032),
                "--json-out",
                str(json_out),
            ]
        )
        self.assertEqual(code, 1)
        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertEqual(row["pixel_decode_status"], "failed")
        self.assertEqual(row["geometry"]["decoded"], [6048, 4032])
        self.assertIn("6048x4032", row["pixel_decode_error"])
        self.assertIn("5600x3728", row["pixel_decode_error"])

    def test_negative_require_pixel_decode_without_decoder_fails_cleanly(self) -> None:
        nef_path = self.root / "DSC_NO_DECODER.NEF"
        nef_path.write_bytes(self.valid_nef)
        strict_json = self.root / "strict.json"
        non_strict_json = self.root / "nonstrict.json"

        empty_probe = {
            "tool": "nef_decode_bridge",
            "decoders": {
                "rawpy": {"available": False, "he_capable": False, "version": None, "libraw_version": None, "detail": "not installed"},
                "dcraw_emu": {"available": False, "path": None, "role": "nef_pixel_decoder"},
                "darktable-cli": {"available": False, "path": None, "role": "nef_pixel_decoder"},
                "exiftool": {"available": False, "path": None, "role": "metadata"},
                "pillow": {"available": False, "version": None},
                "decoder_cmd": {"configured": False, "available": False, "valid_template": False, "template": None, "executable": None, "resolved_executable": None, "detail": "not configured"},
            },
            "available_nef_decoders": [],
            "has_nef_pixel_decoder": False,
            "preferred_nef_decoder": None,
        }

        with patch.object(bridge, "probe_decoders", return_value=empty_probe):
            strict_code = bridge.main(
                ["--file", str(nef_path), "--require-pixel-decode", "--json-out", str(strict_json)]
            )
            non_strict_code = bridge.main(
                ["--file", str(nef_path), "--json-out", str(non_strict_json)]
            )

        self.assertEqual(strict_code, 1)
        strict_report = json.loads(strict_json.read_text(encoding="utf-8"))
        self.assertFalse(strict_report["pass"])
        strict_row = strict_report["files"][0]
        self.assertEqual(strict_row["container_status"], "passed")
        self.assertEqual(strict_row["pixel_decode_status"], "unavailable")
        self.assertIn("--decoder-cmd", strict_row["pixel_decode_error"])

        self.assertEqual(non_strict_code, 0)
        non_strict_report = json.loads(non_strict_json.read_text(encoding="utf-8"))
        self.assertTrue(non_strict_report["pass"])
        self.assertEqual(non_strict_report["files"][0]["pixel_decode_status"], "unavailable")

    def test_negative_truncated_corrupt_jpg_and_nef_rejected(self) -> None:
        bad_jpg = self.root / "CORRUPT.JPG"
        bad_jpg.write_bytes(self.valid_jpg[:64])  # truncated before EOI
        bad_nef = self.root / "CORRUPT.NEF"
        bad_nef.write_bytes(b"II\x2a\x00\x08\x00\x00\x00\x05\x00")  # truncated IFD

        jpg_json = self.root / "bad_jpg.json"
        nef_json = self.root / "bad_nef.json"

        self.assertEqual(bridge.main(["--file", str(bad_jpg), "--json-out", str(jpg_json)]), 1)
        self.assertEqual(bridge.main(["--file", str(bad_nef), "--json-out", str(nef_json)]), 1)

        jpg_report = json.loads(jpg_json.read_text(encoding="utf-8"))
        nef_report = json.loads(nef_json.read_text(encoding="utf-8"))
        self.assertFalse(jpg_report["pass"])
        self.assertEqual(jpg_report["files"][0]["container_status"], "failed")
        self.assertFalse(nef_report["pass"])
        self.assertEqual(nef_report["files"][0]["container_status"], "failed")


if __name__ == "__main__":
    unittest.main()
