# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained zero-binary unit tests for tools/he_nef_decode_cli.cpp and
its tools/audit_media_c103.py --nef-decoder-exe integration contract."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import audit_media_c103 as audit

DX_SIZE = (5600, 3728)
CLI_SOURCE = TOOLS_DIR / "he_nef_decode_cli.cpp"
AUDIT_DOC = REPO_ROOT / "docs" / "evidence" / "M4-8f-he-decode-audit.md"

STANDARD_CPP_HEADERS = {
    "algorithm", "array", "cassert", "cctype", "cerrno", "cinttypes", "climits",
    "cmath", "cstddef", "cstdint", "cstdio", "cstdlib", "cstring", "fstream",
    "iomanip", "iostream", "limits", "map", "memory", "set", "sstream",
    "stdexcept", "string", "string_view", "utility", "vector",
}


def _jpeg(width: int, height: int) -> bytes:
    """Build a minimal valid 8-bit grayscale baseline JPEG for NEF previews."""
    def seg(marker: int, payload: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload

    dqt = seg(0xDB, bytes(1) + bytes([1]) * 64)
    frame = seg(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))
    ac = bytes((16, 1)) + bytes(15) + bytes(1)
    dht = seg(0xC4, dc + ac)
    scan = seg(0xDA, bytes((1, 1, 0, 0, 63, 0)))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    bits = "000" * (blocks // 2) + "01011111111110" + "000" * (blocks - blocks // 2 - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    return b"\xff\xd8" + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def _tiff_ifd(endian: str, items: list[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    buf = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        buf += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            buf += struct.pack(endian + "H", value) + b"\0\0"
        else:
            buf += struct.pack(endian + "I", value)
    buf += struct.pack(endian + "I", next_ifd)
    return bytes(buf)


def make_synthetic_he_nef(
    width: int,
    height: int,
    *,
    active_area: tuple[int, int, int, int] | None = None,
    mode: int = 13,
) -> bytes:
    """Build a valid 14-bit Nikon HE NEF container with optional ActiveArea."""
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, active_off, preview = (8, 96, 280, 336, 420, 440)
    thumbnail = _jpeg(16, 8)
    sensor = b"\xff\x10\xff\x50CONTACT_INTOPIX_synthetic_he\xff\x11"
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
    raw_tags = [
        (254, 4, 1, 0),
        (256, 4, 1, width),
        (257, 4, 1, height),
        (258, 3, 1, 14),
        (259, 3, 1, 0x8799),
        (262, 3, 1, 32803),
        (273, 4, 1, pixels),
        (279, 4, 1, len(sensor)),
    ]
    if active_area is not None:
        raw_tags.append((50829, 4, 4, active_off))
        place(active_off, struct.pack(endian + "4I", *active_area))
    place(raw, _tiff_ifd(endian, raw_tags))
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


def compute_z502_5level_sig_stats(image_width: int) -> tuple[list[int], int, int, int]:
    """Compute 5-level lift ng[], total sig bits, required sig_bytes, and legacy f20."""
    half_w = image_width // 2
    ng_max = (half_w + 7) // 8
    n4 = (ng_max + 1) // 2
    n5 = (n4 + 1) // 2
    n_h5 = n4 - n5
    ng_5level = [
        (n5 + 3) // 4,
        (n_h5 + 3) // 4,
        (ng_max + 7) // 8,
        (ng_max + 3) // 4,
        (ng_max + 1) // 2,
        ng_max,
    ]
    sig_bits = sum((ng + 7) // 8 for ng in ng_5level)
    sig_bytes = (sig_bits + 7) // 8
    legacy_f20 = (half_w + 255) // 256
    return ng_5level, sig_bits, sig_bytes, legacy_f20


MOCK_DECODER_SCRIPT = """\
import struct
import sys
from pathlib import Path

mode = sys.argv[1]
width = int(sys.argv[2])
height = int(sys.argv[3])
in_nef = Path(sys.argv[4])
out_u16 = Path(sys.argv[5])

if not in_nef.is_file():
    sys.stderr.write("missing input NEF\\n")
    sys.exit(2)

if mode == "fail_exit":
    sys.stderr.write("mock decode error: simulated corrupted HE strip\\n")
    sys.exit(1)

if mode == "pass_gradient":
    row_a = struct.pack("<HH", 1024, 4096) * (width // 2)
    row_b = struct.pack("<HH", 8192, 12288) * (width // 2)
    half = height // 2
    with out_u16.open("wb") as fh:
        fh.write(row_a * half)
        fh.write(row_b * (height - half))
elif mode == "all_zero":
    row = bytes(width * 2)
    with out_u16.open("wb") as fh:
        fh.write(row * height)
elif mode == "truncated":
    row = struct.pack("<HH", 1024, 4096) * (width // 2)
    with out_u16.open("wb") as fh:
        fh.write(row * max(1, height - 10))
elif mode == "wrong_dims":
    bad_w, bad_h = 5568, 3712
    row = struct.pack("<HH", 1024, 4096) * (bad_w // 2)
    with out_u16.open("wb") as fh:
        fh.write(row * bad_h)
elif mode == "overflow_14bit":
    row = struct.pack("<HH", 16384, 4096) * (width // 2)
    with out_u16.open("wb") as fh:
        fh.write(row * height)
else:
    sys.stderr.write(f"unknown mode: {mode}\\n")
    sys.exit(3)
"""


def build_mock_decoder_exe(root: Path, mode: str, width: int, height: int) -> Path:
    """Create a cross-platform executable wrapper accepting INPUT.NEF OUTPUT.u16le."""
    py_script = root / "mock_he_decoder.py"
    if not py_script.exists():
        py_script.write_text(MOCK_DECODER_SCRIPT, encoding="utf-8")

    if os.name == "nt":
        wrapper = root / f"mock_{mode}_{width}x{height}.cmd"
        wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" "{py_script}" {mode} {width} {height} "%~1" "%~2"\r\n',
            encoding="ascii",
        )
        return wrapper

    wrapper = root / f"mock_{mode}_{width}x{height}.sh"
    wrapper.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" {mode} {width} {height} "$1" "$2"\n',
        encoding="utf-8",
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return wrapper


class TestHeNefDecodeCliContract(unittest.TestCase):
    def test_cpp_source_exists_and_zero_third_party_deps(self) -> None:
        self.assertTrue(CLI_SOURCE.is_file(), f"missing {CLI_SOURCE}")
        src = CLI_SOURCE.read_text(encoding="utf-8")

        angle_includes = re.findall(r'^\s*#include\s*<([^>]+)>', src, flags=re.MULTILINE)
        quote_includes = re.findall(r'^\s*#include\s*"([^"]+)"', src, flags=re.MULTILINE)
        self.assertTrue(angle_includes, "expected standard C++ headers")
        for hdr in angle_includes:
            self.assertIn(hdr, STANDARD_CPP_HEADERS, f"unexpected non-stdlib header <{hdr}>")
        self.assertEqual(
            set(quote_includes),
            {"nikon_he_decode.h", "nikon_he_iqx_iqp_lut_data.h", "nikon_he_picture_header.h"},
        )

    def test_cpp_source_implements_tiff_he_and_u16le_contract(self) -> None:
        src = CLI_SOURCE.read_text(encoding="utf-8")
        for token in (
            "34713",
            "50829",
            "nikon_he::parse_picture_header",
            "nikon_he::is_supported_picture_header",
            "nikon_he::iqx_iqp_lut",
            "nikon_he::decode_nikon_he_image",
            "kMaxSampleValue",
            "argc != 3",
        ):
            self.assertIn(token, src, f"missing expected contract symbol {token!r}")

    def test_z502_5600_sig_bytes_off_by_one_and_evidence_doc(self) -> None:
        ng_5level, sig_bits, sig_bytes, legacy_f20 = compute_z502_5level_sig_stats(5600)
        self.assertEqual(ng_5level, [22, 22, 44, 88, 175, 350])
        self.assertEqual(sig_bits, 89)
        self.assertEqual(sig_bytes, 12)
        self.assertEqual(legacy_f20, 11)
        self.assertEqual(sig_bytes - legacy_f20, 1)

        self.assertTrue(AUDIT_DOC.is_file(), f"missing {AUDIT_DOC}")
        lines = AUDIT_DOC.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 45, f"evidence doc has {len(lines)} lines (> 45)")
        doc_text = "\n".join(lines)
        for required in (
            "5600",
            "89",
            "12",
            "compute_f20",
            "g++ -std=c++17",
            "he_nef_decode_cli.cpp",
            "--nef-decoder-exe",
            "u16le",
        ):
            self.assertIn(required, doc_text, f"evidence doc missing {required!r}")
        self.assertNotIn("F:\\", doc_text, "evidence doc must not embed local private drive paths")


class TestAuditMediaExternalDecoderContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.valid_nef = make_synthetic_he_nef(*DX_SIZE)

    def setUp(self) -> None:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.root = Path(tmpdir.name)

    def _run_audit(self, nef_bytes: bytes, exe: Path, *extra_args: str) -> tuple[int, dict]:
        nef_path = self.root / "DSC_7826.NEF"
        nef_path.write_bytes(nef_bytes)
        json_out = self.root / "report.json"
        if json_out.exists():
            json_out.unlink()
        code = audit.main(
            [
                str(nef_path),
                "--nef-decoder-exe",
                str(exe),
                "--require-nef-pixels",
                "--json-out",
                str(json_out),
                *extra_args,
            ]
        )
        return code, json.loads(json_out.read_text(encoding="utf-8"))

    def test_positive_5600x3728_nonuniform_14bit_bayer_passes(self) -> None:
        exe = build_mock_decoder_exe(self.root, "pass_gradient", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 0)
        self.assertTrue(report["pass"])
        row = report["files"][0]
        self.assertTrue(row["structural_pass"])
        self.assertEqual(row["compression"], "he")
        self.assertEqual(row["codec"], "TicoRAW")
        self.assertEqual(row["dimensions"], list(DX_SIZE))
        self.assertEqual(row["pixel_decoder"], "external")
        self.assertEqual(row["pixel_decode_status"], "passed")
        self.assertTrue(row["pixel_decode_pass"])

    def test_positive_active_area_crop_geometry_passes(self) -> None:
        cropped_nef = make_synthetic_he_nef(
            5632, 3744, active_area=(8, 16, 3736, 5616)
        )
        exe = build_mock_decoder_exe(self.root, "pass_gradient", *DX_SIZE)
        code, report = self._run_audit(cropped_nef, exe)
        self.assertEqual(code, 0)
        self.assertTrue(report["pass"])
        row = report["files"][0]
        self.assertEqual(row["raw_dimensions"], [5632, 3744])
        self.assertEqual(row["dimensions"], list(DX_SIZE))
        self.assertEqual(row["pixel_decode_status"], "passed")
        self.assertTrue(row["pixel_decode_pass"])

    def test_negative_all_zero_bayer_fails_degenerate(self) -> None:
        exe = build_mock_decoder_exe(self.root, "all_zero", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertTrue(row["structural_pass"])
        self.assertFalse(row["pixel_decode_pass"])
        self.assertEqual(row["pixel_decode_status"], "degenerate")
        self.assertIn("uniform", row["pixel_decode_error"])

    def test_negative_truncated_u16le_fails_error(self) -> None:
        exe = build_mock_decoder_exe(self.root, "truncated", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertFalse(row["pixel_decode_pass"])
        self.assertEqual(row["pixel_decode_status"], "error")
        self.assertIn("output size differs", row["pixel_decode_error"])

    def test_negative_wrong_dimensions_fails_error(self) -> None:
        exe = build_mock_decoder_exe(self.root, "wrong_dims", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertFalse(row["pixel_decode_pass"])
        self.assertEqual(row["pixel_decode_status"], "error")
        self.assertIn("output size differs", row["pixel_decode_error"])

    def test_negative_out_of_14bit_range_fails_error(self) -> None:
        exe = build_mock_decoder_exe(self.root, "overflow_14bit", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertFalse(row["pixel_decode_pass"])
        self.assertEqual(row["pixel_decode_status"], "error")
        self.assertIn("14-bit range", row["pixel_decode_error"])

    def test_negative_decoder_nonzero_exit_fails_error(self) -> None:
        exe = build_mock_decoder_exe(self.root, "fail_exit", *DX_SIZE)
        code, report = self._run_audit(self.valid_nef, exe)
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        row = report["files"][0]
        self.assertFalse(row["pixel_decode_pass"])
        self.assertEqual(row["pixel_decode_status"], "error")
        self.assertIn("decoder exited 1", row["pixel_decode_error"])
        self.assertIn("simulated corrupted HE strip", row["pixel_decode_error"])


if __name__ == "__main__":
    unittest.main()
