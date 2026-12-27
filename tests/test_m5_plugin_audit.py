# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_plugin_audit.py using synthetic fixtures."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import m5_plugin_audit as m5_audit


DX_SIZE = (5600, 3728)


def build_jpeg(width: int, height: int) -> bytes:
    """Build a minimal valid 8-bit grayscale baseline JPEG with non-uniform DC blocks."""
    def segment(marker: int, data: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))
    ac = bytes((16, 1)) + bytes(15) + bytes(1)
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    top = blocks // 2
    bits = "000" * top + "01011111111110" + "000" * (blocks - top - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    return b"\xff\xd8" + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def build_tiff_ifd(endian: str, items: list[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    out = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        out += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            out += struct.pack(endian + "H", value) + b"\0\0"
        else:
            out += struct.pack(endian + "I", value)
    out += struct.pack(endian + "I", next_ifd)
    return bytes(out)


def build_nef(
    width: int = DX_SIZE[0],
    height: int = DX_SIZE[1],
    *,
    frame_id: int = 0,
    mode: int = 13,
    bits_per_sample: int = 14,
) -> bytes:
    """Build a synthetic 14-bit TicoRAW HE NEF with unique frame payload."""
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = build_jpeg(16, 8)
    sensor = b"\xff\x10\xff\x50" + struct.pack("<I", frame_id) + b"synthetic\xff\x11"
    pixels = preview + len(thumbnail)
    model = pixels + len(sensor)
    model_string = b"NIKON Z50II\0"
    payload = bytearray(model + len(model_string))
    payload[:8] = header

    def place(offset: int, blob: bytes) -> None:
        payload[offset:offset + len(blob)] = blob

    place(root, build_tiff_ifd(endian, [
        (272, 2, len(model_string), model),
        (330, 4, 1, raw),
        (513, 4, 1, preview),
        (514, 4, 1, len(thumbnail)),
        (34665, 4, 1, exif),
    ]))
    place(raw, build_tiff_ifd(endian, [
        (254, 4, 1, 0),
        (256, 4, 1, width),
        (257, 4, 1, height),
        (258, 3, 1, bits_per_sample),
        (259, 3, 1, 0x8799),
        (262, 3, 1, 32803),
        (273, 4, 1, pixels),
        (279, 4, 1, len(sensor)),
    ]))
    makernote = (
        b"Nikon\0\x02\x10\0\0"
        + header
        + build_tiff_ifd(endian, [(0x51, 7, 12, 26)])
        + bytes(10)
        + struct.pack(endian + "H", mode)
    )
    place(exif, build_tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail)
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


def _fat_entry(name83: bytes, cluster: int, size: int = 0, directory: bool = False) -> bytes:
    entry = bytearray(32)
    entry[:11] = name83
    entry[11] = 0x10 if directory else 0x20
    struct.pack_into("<H", entry, 20, cluster >> 16)
    struct.pack_into("<HI", entry, 26, cluster & 0xFFFF, size)
    return bytes(entry)


def build_fat32_image(named_files: list[tuple[bytes, bytes]]) -> bytes:
    """Build a minimal superfloppy FAT32 image with DCIM/100NZ502/<files>."""
    sector = 512
    next_cluster = 5
    chains: list[list[int]] = []
    for _, data in named_files:
        count = max(1, (len(data) + sector - 1) // sector)
        chains.append(list(range(next_cluster, next_cluster + count)))
        next_cluster += count

    last = max((chain[-1] for chain in chains), default=4)
    fat_size = (4 * (last + 1) + sector - 1) // sector
    metadata = 1 + fat_size
    sectors = metadata + last - 1
    image = bytearray(sector * sectors)
    image[:3] = b"\xeb\x58\x90"
    image[3:11] = b"MSWIN4.1"
    struct.pack_into("<HBHB", image, 11, sector, 1, 1, 1)
    image[21] = 0xF8
    struct.pack_into("<IIHHI", image, 32, sectors, fat_size, 0, 0, 2)
    image[82:90] = b"FAT32   "
    image[510:512] = b"\x55\xaa"

    def offset(cluster: int) -> int:
        return sector * (metadata + cluster - 2)

    def set_fat(cluster: int, value: int) -> None:
        struct.pack_into("<I", image, sector + cluster * 4, value)

    eoc = 0x0FFFFFFF
    for cluster in range(5):
        set_fat(cluster, eoc)

    for chain, (_, data) in zip(chains, named_files):
        for idx, cluster in enumerate(chain):
            chunk = data[idx * sector:(idx + 1) * sector]
            image[offset(cluster):offset(cluster) + len(chunk)] = chunk
            set_fat(cluster, chain[idx + 1] if idx + 1 < len(chain) else eoc)

    image[offset(2):offset(2) + 32] = _fat_entry(b"DCIM       ", 3, directory=True)
    image[offset(3):offset(3) + 32] = _fat_entry(b"100NZ502   ", 4, directory=True)
    pos = offset(4)
    for (name83, data), chain in zip(named_files, chains):
        image[pos:pos + 32] = _fat_entry(name83, chain[0], len(data))
        pos += 32
    return bytes(image)


class TestM5PluginAudit(unittest.TestCase):
    def setUp(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.root = Path(tempdir.name)

    def make_dcim_dir(self, name: str) -> Path:
        folder = self.root / name / "DCIM" / "100NZ502"
        folder.mkdir(parents=True, exist_ok=True)
        return self.root / name

    def write_nef_series(
        self,
        case_dir: Path,
        count: int,
        *,
        start_seq: int = 1,
        width: int = DX_SIZE[0],
        height: int = DX_SIZE[1],
    ) -> Path:
        dcim = case_dir / "DCIM" / "100NZ502"
        dcim.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            seq = start_seq + i
            (dcim / f"DSC_{seq:04d}.NEF").write_bytes(build_nef(width, height, frame_id=seq))
        return dcim

    def run_cli(self, input_path: Path, scenario: str, *extra: str) -> tuple[int, dict]:
        report_path = self.root / f"report-{scenario}-{input_path.name}.json"
        report_path.unlink(missing_ok=True)
        code = m5_audit.main([
            "--input", str(input_path),
            "--scenario", scenario,
            "--json-out", str(report_path),
            *extra,
        ])
        return code, json.loads(report_path.read_text(encoding="utf-8"))

    def test_positive_ladder_and_cancel(self) -> None:
        cases = [
            ("1+1", 2),
            ("3+1", 4),
            ("15+3", 18),
            ("cancel", 0),
        ]
        for scenario, count in cases:
            with self.subTest(scenario=scenario):
                case_dir = self.make_dcim_dir(f"ok-{scenario}")
                if count:
                    self.write_nef_series(case_dir, count)
                code, report = self.run_cli(case_dir, scenario)
                self.assertEqual(code, 0, report)
                self.assertTrue(report["pass"], report)
                self.assertEqual(report["nef_count"], count)
                self.assertEqual(report["jpg_count"], 0)
                self.assertTrue(report["sequence_contiguous"])
                self.assertEqual(report["unique_sha256_count"], count)
                self.assertEqual(report["errors"], [])

    def test_early_full_and_wrap_scenarios(self) -> None:
        early_dir = self.make_dcim_dir("ok-early")
        self.write_nef_series(early_dir, 3, start_seq=10)
        code, report = self.run_cli(early_dir, "early-full")
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"])
        self.assertEqual(report["nef_count"], 3)

        wrap_dir = self.make_dcim_dir("ok-wrap")
        self.write_nef_series(wrap_dir, 16, start_seq=25)
        code, report = self.run_cli(wrap_dir, "wrap", "--expected-nef", "16")
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"])
        self.assertEqual(report["sequence_numbers"], list(range(25, 41)))

    def test_15_plus_3_fails_when_standalone_jpg_present(self) -> None:
        case_dir = self.make_dcim_dir("fail-jpg")
        dcim = self.write_nef_series(case_dir, 18)
        (dcim / "DSC_0001.JPG").write_bytes(build_jpeg(16, 8))

        code, report = self.run_cli(case_dir, "15+3")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["pass"])
        self.assertEqual(report["jpg_count"], 1)
        self.assertEqual(report["nef_count"], 18)
        self.assertTrue(any("RAW-only violation" in err for err in report["errors"]))

    def test_fails_on_duplicate_sha256_frame(self) -> None:
        case_dir = self.make_dcim_dir("fail-dup-hash")
        dcim = self.write_nef_series(case_dir, 4)
        # Overwrite frame 4 with exact bytes of frame 1 (fake burst).
        (dcim / "DSC_0004.NEF").write_bytes((dcim / "DSC_0001.NEF").read_bytes())

        code, report = self.run_cli(case_dir, "3+1")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["pass"])
        self.assertEqual(report["unique_sha256_count"], 3)
        self.assertEqual(len(report["duplicate_hashes"]), 1)
        self.assertTrue(any("duplicate SHA-256" in err for err in report["errors"]))

    def test_fails_when_missing_one_nef(self) -> None:
        case_dir = self.make_dcim_dir("fail-short")
        self.write_nef_series(case_dir, 17)

        code, report = self.run_cli(case_dir, "15+3")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["pass"])
        self.assertEqual(report["nef_count"], 17)
        self.assertTrue(any("expected exactly 18 NEF, found 17" in err for err in report["errors"]))

    def test_fails_on_wrong_resolution_nef(self) -> None:
        case_dir = self.make_dcim_dir("fail-res")
        dcim = self.write_nef_series(case_dir, 2)
        (dcim / "DSC_0002.NEF").write_bytes(build_nef(6048, 4032, frame_id=99))

        code, report = self.run_cli(case_dir, "1+1")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["pass"])
        self.assertTrue(any("expected 5600x3728, got 6048x4032" in err for err in report["errors"]))

    def test_fails_on_non_contiguous_sequence_and_zero_byte_file(self) -> None:
        gap_dir = self.make_dcim_dir("fail-gap")
        dcim = gap_dir / "DCIM" / "100NZ502"
        (dcim / "DSC_0001.NEF").write_bytes(build_nef(frame_id=1))
        (dcim / "DSC_0003.NEF").write_bytes(build_nef(frame_id=3))

        code, report = self.run_cli(gap_dir, "1+1")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["sequence_contiguous"])
        self.assertTrue(any("non-contiguous" in err for err in report["errors"]))

        zero_dir = self.make_dcim_dir("fail-zero")
        zdcim = zero_dir / "DCIM" / "100NZ502"
        (zdcim / "DSC_0001.NEF").write_bytes(build_nef(frame_id=1))
        (zdcim / "DSC_0002.NEF").write_bytes(b"")

        code, report = self.run_cli(zero_dir, "1+1")
        self.assertNotEqual(code, 0)
        self.assertTrue(any("zero-byte" in err for err in report["errors"]))

    def test_cancel_fails_if_any_file_written(self) -> None:
        case_dir = self.make_dcim_dir("fail-cancel")
        self.write_nef_series(case_dir, 1)

        code, report = self.run_cli(case_dir, "cancel")
        self.assertNotEqual(code, 0)
        self.assertFalse(report["pass"])

    def test_fat32_sd_image_input_roundtrip(self) -> None:
        card = self.root / "sd-1plus1.img"
        card.write_bytes(build_fat32_image([
            (b"DSC_0001NEF", build_nef(frame_id=101)),
            (b"DSC_0002NEF", build_nef(frame_id=102)),
        ]))

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = m5_audit.main(["--input", str(card), "--scenario", "1+1"])
        report = json.loads(stdout.getvalue())
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["input_kind"], "sd_image")
        self.assertEqual(report["nef_count"], 2)
        self.assertEqual(report["jpg_count"], 0)

    def test_md_out_positive_15_plus_3_pass(self) -> None:
        case_dir = self.make_dcim_dir("ok-md-15plus3")
        self.write_nef_series(case_dir, 18)
        md_path = self.root / "reports" / "audit-15plus3-pass.md"

        code, report = self.run_cli(case_dir, "15+3", "--md-out", str(md_path))
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        self.assertTrue(md_path.is_file())

        md_text = md_path.read_text(encoding="utf-8")
        self.assertIn("**VERDICT: PASS**", md_text)
        self.assertIn("- **Scenario**: `15+3`", md_text)
        self.assertIn("- **Geometry**: `5600x3728`", md_text)
        self.assertIn("- **NEF Count**: `18` (`expected == 18`)", md_text)
        self.assertIn("- **JPG Count**: `0` (`max 0`)", md_text)
        self.assertIn("- **Sequence Continuity**: `PASS` (`contiguous=true`, range `1..18`)", md_text)
        self.assertIn(
            "- **SHA-256 Deduplication**: `PASS` (`18/18` unique NEF hashes, `0` duplicate group(s))",
            md_text,
        )
        self.assertIn("`DCIM/100NZ502/DSC_0001.NEF`", md_text)
        self.assertIn("No violations detected.", md_text)
        # Privacy check: never leak local absolute paths into Markdown reports.
        self.assertNotIn(str(case_dir), md_text)
        self.assertNotIn(str(case_dir.resolve()), md_text)

    def test_md_out_negative_15_plus_3_with_mixed_jpg_fail(self) -> None:
        case_dir = self.make_dcim_dir("fail-md-15plus3-jpg")
        dcim = self.write_nef_series(case_dir, 18)
        (dcim / "DSC_0001.JPG").write_bytes(build_jpeg(16, 8))
        md_path = self.root / "reports" / "audit-15plus3-fail.md"

        code, report = self.run_cli(case_dir, "15+3", "--md-out", str(md_path))
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertTrue(md_path.is_file())

        md_text = md_path.read_text(encoding="utf-8")
        self.assertIn("**VERDICT: FAIL**", md_text)
        self.assertIn("- **Scenario**: `15+3`", md_text)
        self.assertIn("- **Geometry**: `5600x3728`", md_text)
        self.assertIn("- **NEF Count**: `18` (`expected == 18`)", md_text)
        self.assertIn("- **JPG Count**: `1` (`max 0`)", md_text)
        self.assertIn("- **Sequence Continuity**: `PASS` (`contiguous=true`, range `1..18`)", md_text)
        self.assertIn(
            "- **SHA-256 Deduplication**: `PASS` (`18/18` unique NEF hashes, `0` duplicate group(s))",
            md_text,
        )
        self.assertIn("## Violations & Diagnostics", md_text)
        self.assertIn("RAW-only violation for scenario 15+3: found 1 JPG (max 0)", md_text)
        self.assertNotIn(str(case_dir), md_text)
        self.assertNotIn(str(case_dir.resolve()), md_text)

    def _make_mock_u16le_decoder(
        self,
        name: str,
        *,
        width: int = 16,
        height: int = 8,
        mode: str = "valid",
    ) -> Path:
        """Create a cross-platform mock external decoder implementing INPUT.NEF OUTPUT.u16le."""
        py_script = self.root / f"{name}.py"
        if mode == "valid":
            body = (
                "from pathlib import Path\n"
                "import struct, sys\n"
                "out = Path(sys.argv[2])\n"
                f"w, h = {width}, {height}\n"
                "rows = bytearray()\n"
                "for y in range(h):\n"
                "    for x in range(w):\n"
                "        rows += struct.pack('<H', (100 + x * 17 + y * 31) % 16384)\n"
                "out.write_bytes(bytes(rows))\n"
            )
        elif mode == "uniform":
            body = (
                "from pathlib import Path\n"
                "import struct, sys\n"
                "out = Path(sys.argv[2])\n"
                f"out.write_bytes(struct.pack('<H', 512) * ({width} * {height}))\n"
            )
        else:
            body = "import sys\nsys.stderr.write('mock decoder failure\\n')\nsys.exit(2)\n"
        py_script.write_text(body, encoding="utf-8")

        if sys.platform.startswith("win"):
            wrapper = self.root / f"{name}.cmd"
            wrapper.write_text(
                f'@echo off\r\n"{sys.executable}" "{py_script}" "%~1" "%~2"\r\n',
                encoding="utf-8",
            )
            return wrapper

        wrapper = self.root / f"{name}.sh"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" "$1" "$2"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        return wrapper

    def test_external_nef_decoder_exe_require_pixels_all_scenarios(self) -> None:
        decoder_exe = self._make_mock_u16le_decoder("ok_dec", width=16, height=8, mode="valid")
        cases = [
            ("1+1", 2),
            ("3+1", 4),
            ("15+3", 18),
            ("early-full", 2),
            ("wrap", 3),
            ("cancel", 0),
        ]
        for scenario, count in cases:
            with self.subTest(scenario=scenario):
                case_dir = self.make_dcim_dir(f"pix-ok-{scenario}")
                if count:
                    self.write_nef_series(case_dir, count, width=16, height=8)
                code, report = self.run_cli(
                    case_dir,
                    scenario,
                    "--expected-geometry", "16x8",
                    "--nef-decoder-exe", str(decoder_exe),
                    "--require-nef-pixels",
                )
                self.assertEqual(code, 0, report)
                self.assertTrue(report["pass"], report)
                self.assertTrue(report["require_nef_pixels"])
                self.assertEqual(report["nef_decoder"], "external")
                self.assertEqual(report["pixel_decode_passed_count"], count)
                for row in report["files"]:
                    self.assertTrue(row["pixel_decode_pass"], row)
                    self.assertEqual(row["pixel_decoder"], "external")

    def test_require_nef_pixels_fails_without_decoder_and_on_degenerate_or_error(self) -> None:
        # 1. No decoder configured -> non-empty scenario fails, cancel (0 files) still passes
        case_dir = self.make_dcim_dir("pix-no-dec")
        self.write_nef_series(case_dir, 2, width=16, height=8)
        code, report = self.run_cli(
            case_dir, "1+1", "--expected-geometry", "16x8", "--require-nef-pixels"
        )
        self.assertEqual(code, 1)
        self.assertFalse(report["pass"])
        self.assertTrue(any("pixel decode" in e for e in report["errors"]))

        cancel_dir = self.make_dcim_dir("pix-cancel-no-dec")
        c_code, c_report = self.run_cli(
            cancel_dir, "cancel", "--expected-geometry", "16x8", "--require-nef-pixels"
        )
        self.assertEqual(c_code, 0, c_report)
        self.assertTrue(c_report["pass"])

        # 2. Uniform (degenerate) pixels -> fails
        uni_dec = self._make_mock_u16le_decoder("uni_dec", width=16, height=8, mode="uniform")
        u_code, u_report = self.run_cli(
            case_dir,
            "1+1",
            "--expected-geometry", "16x8",
            "--nef-decoder-exe", str(uni_dec),
            "--require-nef-pixels",
        )
        self.assertEqual(u_code, 1)
        self.assertFalse(u_report["pass"])
        self.assertTrue(any("uniform" in e for e in u_report["errors"]))

        # 3. Non-zero exit code from external decoder -> fails
        err_dec = self._make_mock_u16le_decoder("err_dec", width=16, height=8, mode="error")
        e_code, e_report = self.run_cli(
            case_dir,
            "1+1",
            "--expected-geometry", "16x8",
            "--nef-decoder-exe", str(err_dec),
            "--require-nef-pixels",
        )
        self.assertEqual(e_code, 1)
        self.assertFalse(e_report["pass"])
        self.assertTrue(any("decoder exited 2" in e for e in e_report["errors"]))


if __name__ == "__main__":
    unittest.main()
