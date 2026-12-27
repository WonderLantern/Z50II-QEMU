# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained host unit tests for tools/zplugin_to_patchmap.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

REPO_ROOT = Path(__file__).resolve().parents[1]
CONVERTER = REPO_ROOT / "tools" / "zplugin_to_patchmap.py"
APPLY_TOOL = REPO_ROOT / "tools" / "apply_patch_map.py"
EG_CONFIG = REPO_ROOT / "config" / "firmware-c103.json"

SYNTHETIC_BASE = bytes(range(64))


def build_synthetic_v6_zplugin(
    base: bytes,
    edits: list[tuple[int, bytes]],
    *,
    region_id: int = 1,
    fw_version: int = 0x00010003,
) -> tuple[bytes, bytes]:
    """Build a purely synthetic v6 ZPLUGIN binary and its expected patched image."""
    patched = bytearray(base)
    records = bytearray()
    literals = bytearray()
    header_size = 256
    record_size = 32
    rec_off = header_size
    data_off = rec_off + len(edits) * record_size

    for offset, write_bytes in edits:
        orig_bytes = base[offset : offset + len(write_bytes)]
        pre_crc = zlib.crc32(orig_bytes) & 0xFFFFFFFF
        post_crc = zlib.crc32(write_bytes) & 0xFFFFFFFF
        data_at = data_off + len(literals)
        records.extend(
            struct.pack(
                "<IIQQII",
                region_id,
                len(write_bytes),
                offset,
                data_at,
                pre_crc,
                post_crc,
            )
        )
        literals.extend(write_bytes)
        patched[offset : offset + len(write_bytes)] = write_bytes

    body = bytes(records) + bytes(literals)
    file_len = header_size + len(body)
    old_hash = hashlib.sha256(base).digest()
    exp_hash = hashlib.sha256(patched).digest()
    body_hash = hashlib.sha256(body).digest()

    header = struct.pack(
        "<8s4H4I32s32s4Q32s32s32s32s",
        b"ZPLUGIN\x00",
        6,
        header_size,
        record_size,
        0,
        len(edits),
        region_id,
        fw_version,
        0,
        b"SyntheticVendor".ljust(32, b"\x00"),
        b"SyntheticCam".ljust(32, b"\x00"),
        len(base),
        rec_off,
        data_off,
        file_len,
        bytes(32),
        old_hash,
        exp_hash,
        body_hash,
    )
    return header + body, bytes(patched)


class TestZpluginToPatchmap(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.base = self.root / "synthetic-eg.bin"
        self.base.write_bytes(SYNTHETIC_BASE)
        self.patch_map = self.root / "patch-map.json"
        self.patched_out = self.root / "patched-eg.bin"
        self.report = self.root / "apply-report.json"

    def run_converter(self, *args: object) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, str(CONVERTER), *(str(a) for a in args)]
        return subprocess.run(command, capture_output=True, text=True)

    def run_apply(self, patch_map: Path) -> subprocess.CompletedProcess[str]:
        command = [
            sys.executable,
            str(APPLY_TOOL),
            "--base",
            str(self.base),
            "--patch-map",
            str(patch_map),
            "--output",
            str(self.patched_out),
            "--json-out",
            str(self.report),
        ]
        return subprocess.run(command, capture_output=True, text=True)

    def assert_converter_failed(self, result: subprocess.CompletedProcess[str], needle: str) -> None:
        self.assertNotEqual(result.returncode, 0, result)
        self.assertIn(needle, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.patch_map.exists())
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_synthetic_zplugin_json_roundtrip_with_apply_patch_map(self) -> None:
        expected_image = bytearray(SYNTHETIC_BASE)
        expected_image[4:8] = bytes.fromhex("a1b2c3d4")
        expected_image[32:36] = bytes.fromhex("deadbeef")
        expected_bytes = bytes(expected_image)

        zplugin_json = self.root / "synthetic.zplugin.json"
        zplugin_json.write_text(
            json.dumps(
                {
                    "schema": "synthetic-zplugin/1",
                    "region": {
                        "bytes": len(SYNTHETIC_BASE),
                        "sha256": hashlib.sha256(SYNTHETIC_BASE).hexdigest().upper(),
                    },
                    "patched": {
                        "sha256": hashlib.sha256(expected_bytes).hexdigest(),
                    },
                    "patches": [
                        {
                            "label": "hook_high",
                            "addr": "0x20",
                            "orig_hex": SYNTHETIC_BASE[32:36].hex().upper(),
                            "patch_hex": "DEADBEEF",
                            "size": 4,
                        },
                        {
                            "name": "hook_low",
                            "offset": 4,
                            "expect_hex": SYNTHETIC_BASE[4:8].hex(),
                            "write_hex": "a1b2c3d4",
                        },
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        conv = self.run_converter("--input", zplugin_json, "--output", self.patch_map, "--summary")
        self.assertEqual(conv.returncode, 0, conv.stderr)
        self.assertIn("hunks: 2", conv.stdout)
        self.assertIn("patch_bytes: 8 B (changed: 8 B)", conv.stdout)

        generated = json.loads(self.patch_map.read_text(encoding="utf-8"))
        self.assertEqual(generated["base_size"], len(SYNTHETIC_BASE))
        self.assertEqual(generated["base_sha256"], hashlib.sha256(SYNTHETIC_BASE).hexdigest())
        self.assertEqual(generated["expected_out_sha256"], hashlib.sha256(expected_bytes).hexdigest())
        self.assertEqual([h["name"] for h in generated["hunks"]], ["hook_low", "hook_high"])

        applied = self.run_apply(self.patch_map)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.patched_out.read_bytes(), expected_bytes)
        self.assertEqual(self.base.read_bytes(), SYNTHETIC_BASE)

        report = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "applied")
        self.assertEqual(report["output_sha256"], hashlib.sha256(expected_bytes).hexdigest())
        self.assertEqual(report["hunk_count"], 2)
        self.assertEqual(report["bytes_changed"], 8)

    def test_adjacent_hunks_at_exact_image_end(self) -> None:
        expected_image = bytearray(SYNTHETIC_BASE)
        expected_image[60:62] = b"\xaa\xbb"
        expected_image[62:64] = b"\xcc\xdd"
        expected_bytes = bytes(expected_image)

        zplugin_json = self.root / "adjacent.zplugin.json"
        zplugin_json.write_text(
            json.dumps(
                {
                    "payload": {
                        "records": [
                            {
                                "id": "tail_b",
                                "eg_offset": "0x3e",
                                "old_hex": SYNTHETIC_BASE[62:64].hex(),
                                "new_hex": "ccdd",
                            },
                            {
                                "id": "tail_a",
                                "eg_offset": 60,
                                "old_hex": SYNTHETIC_BASE[60:62].hex(),
                                "new_hex": "aabb",
                            },
                        ]
                    }
                }
            ),
            encoding="utf-8",
        )

        conv = self.run_converter(
            "--input", zplugin_json, "--output", self.patch_map, "--base-size", "0x40"
        )
        self.assertEqual(conv.returncode, 0, conv.stderr)
        applied = self.run_apply(self.patch_map)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.patched_out.read_bytes(), expected_bytes)

    def test_default_base_size_reads_firmware_c103_eg_size(self) -> None:
        eg_size = json.loads(EG_CONFIG.read_text(encoding="utf-8"))["fixed_modules"]["eg"]["size"]
        zplugin_json = self.root / "default-size.zplugin.json"
        zplugin_json.write_text(
            json.dumps(
                {
                    "hunks": [
                        {
                            "offset": "0x100",
                            "expect_hex": "00112233",
                            "write_hex": "44556677",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )

        conv = self.run_converter("--input", zplugin_json, "--output", self.patch_map)
        self.assertEqual(conv.returncode, 0, conv.stderr)
        generated = json.loads(self.patch_map.read_text(encoding="utf-8"))
        self.assertEqual(generated["base_size"], eg_size)
        self.assertEqual(generated["base_size"], 80017781)
        self.assertEqual(generated["hunks"][0]["name"], "hunk_0000")

    def test_summary_only_mode_does_not_require_output(self) -> None:
        zplugin_json = self.root / "summary-only.zplugin.json"
        zplugin_json.write_text(
            json.dumps(
                {
                    "base_size": 64,
                    "hunks": [
                        {"name": "single", "offset": 0, "expect_hex": "0001", "write_hex": "00ff"}
                    ],
                }
            ),
            encoding="utf-8",
        )

        conv = self.run_converter("--input", zplugin_json, "--summary")
        self.assertEqual(conv.returncode, 0, conv.stderr)
        self.assertIn("hunks: 1", conv.stdout)
        self.assertIn("changed: 1 B", conv.stdout)
        self.assertFalse(self.patch_map.exists())

    def test_binary_v6_zplugin_and_manifest_sidecar_roundtrip(self) -> None:
        edits = [(2, bytes.fromhex("cafe")), (48, bytes.fromhex("12345678"))]
        pkg_bytes, expected_bytes = build_synthetic_v6_zplugin(SYNTHETIC_BASE, edits)

        pkg_path = self.root / "synthetic.zplugin"
        pkg_path.write_bytes(pkg_bytes)
        manifest_path = self.root / "synthetic.zplugin.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema": "z502-c103-package-manifest/1",
                    "package": pkg_path.name,
                    "package_sha256": hashlib.sha256(pkg_bytes).hexdigest(),
                    "region": {
                        "bytes": len(SYNTHETIC_BASE),
                        "sha256": hashlib.sha256(SYNTHETIC_BASE).hexdigest(),
                    },
                    "records": len(edits),
                    "expected_region_sha256": hashlib.sha256(expected_bytes).hexdigest(),
                }
            ),
            encoding="utf-8",
        )

        # Without --base, binary v6 conversion fails cleanly.
        no_base = self.run_converter("--input", manifest_path, "--output", self.patch_map)
        self.assert_converter_failed(no_base, "--base")

        # Direct binary .zplugin input with --base works end-to-end.
        direct_out = self.root / "direct-patch-map.json"
        direct = self.run_converter(
            "--input", pkg_path, "--base", self.base, "--output", direct_out
        )
        self.assertEqual(direct.returncode, 0, direct.stderr)
        applied_direct = self.run_apply(direct_out)
        self.assertEqual(applied_direct.returncode, 0, applied_direct.stderr)
        self.assertEqual(self.patched_out.read_bytes(), expected_bytes)

        # Manifest sidecar -> binary -> patch_map -> apply_patch_map matches byte-for-byte.
        conv = self.run_converter(
            "--input",
            manifest_path,
            "--base",
            self.base,
            "--output",
            self.patch_map,
            "--summary",
        )
        self.assertEqual(conv.returncode, 0, conv.stderr)
        self.assertIn("zplugin-manifest-v1+binary", conv.stdout)

        applied = self.run_apply(self.patch_map)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(self.patched_out.read_bytes(), expected_bytes)

        # Corrupted binary body digest fails cleanly.
        bad_pkg = self.root / "corrupt.zplugin"
        corrupted = bytearray(pkg_bytes)
        corrupted[-1] ^= 0xFF
        bad_pkg.write_bytes(bytes(corrupted))
        corrupt_res = self.run_converter(
            "--input", bad_pkg, "--base", self.base, "--output", self.root / "corrupt-map.json"
        )
        self.assertNotEqual(corrupt_res.returncode, 0)
        self.assertIn("body SHA-256 mismatch", corrupt_res.stderr)
        self.assertNotIn("Traceback", corrupt_res.stderr)

    def test_rejects_invalid_hex(self) -> None:
        cases = (
            ("odd_length", "abc", "0011", "even-length hex"),
            ("non_hex", "zz00", "0011", "even-length hex"),
            ("prefix_0x", "0x12", "0011", "even-length hex"),
            ("empty_hex", "", "00", "even-length hex"),
            ("length_mismatch", "0011", "22", "equal lengths"),
        )
        for label, expect_hex, write_hex, message in cases:
            with self.subTest(case=label):
                src = self.root / f"bad-{label}.zplugin.json"
                src.write_text(
                    json.dumps(
                        {
                            "base_size": 64,
                            "hunks": [
                                {
                                    "name": label,
                                    "offset": 0,
                                    "expect_hex": expect_hex,
                                    "write_hex": write_hex,
                                }
                            ],
                        }
                    ),
                    encoding="utf-8",
                )
                result = self.run_converter("--input", src, "--output", self.patch_map)
                self.assert_converter_failed(result, message)

    def test_rejects_out_of_bounds_and_invalid_offsets(self) -> None:
        cases = (
            ("past_end", 62, "out of bounds"),
            ("negative", -4, "nonnegative integer"),
            ("bool_offset", True, "nonnegative integer"),
            ("decimal_string", "16", "nonnegative integer"),
        )
        for label, offset, message in cases:
            with self.subTest(case=label):
                src = self.root / f"oob-{label}.zplugin.json"
                src.write_text(
                    json.dumps(
                        {
                            "hunks": [
                                {
                                    "name": label,
                                    "offset": offset,
                                    "expect_hex": "00112233",
                                    "write_hex": "44556677",
                                }
                            ]
                        }
                    ),
                    encoding="utf-8",
                )
                result = self.run_converter(
                    "--input", src, "--output", self.patch_map, "--base-size", 64
                )
                self.assert_converter_failed(result, message)

    def test_rejects_overlapping_hunks(self) -> None:
        src = self.root / "overlap.zplugin.json"
        src.write_text(
            json.dumps(
                {
                    "base_size": 64,
                    "hunks": [
                        {"name": "first", "offset": "0x10", "expect_hex": "10111213", "write_hex": "aaaaaaaa"},
                        {"name": "second", "offset": "0x12", "expect_hex": "1213", "write_hex": "bbbb"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        result = self.run_converter("--input", src, "--output", self.patch_map)
        self.assert_converter_failed(result, "overlapping hunks")

    def test_rejects_empty_hunks_and_duplicate_json_keys(self) -> None:
        empty_src = self.root / "empty.zplugin.json"
        empty_src.write_text(json.dumps({"base_size": 64, "hunks": []}), encoding="utf-8")
        self.assert_converter_failed(
            self.run_converter("--input", empty_src, "--output", self.patch_map),
            "at least one hunk",
        )

        dup_src = self.root / "dup.zplugin.json"
        dup_src.write_text('{"base_size": 64, "base_size": 64, "hunks": []}', encoding="utf-8")
        self.assert_converter_failed(
            self.run_converter("--input", dup_src, "--output", self.patch_map),
            "duplicate JSON field",
        )

    def test_refuses_output_aliasing_input(self) -> None:
        src = self.root / "alias.zplugin.json"
        original_text = json.dumps(
            {
                "base_size": 64,
                "hunks": [
                    {"name": "ok", "offset": 0, "expect_hex": "00", "write_hex": "ff"}
                ],
            }
        )
        src.write_text(original_text, encoding="utf-8")
        result = self.run_converter("--input", src, "--output", src)
        self.assert_converter_failed(result, "aliases protected path")
        self.assertEqual(src.read_text(encoding="utf-8"), original_text)

    def test_nor_unit_footprint_and_max_nor_units_gate(self) -> None:
        src = self.root / "nor-units.zplugin.json"
        # Two hunks in unit 0, one hunk crossing unit 0->1 boundary, one hunk in unit 3.
        # Touched 64 KiB units: 0, 1, 3 => 3 units total; 1 cross-unit hunk.
        src.write_text(
            json.dumps(
                {
                    "base_size": 0x40000,
                    "hunks": [
                        {"name": "u0_a", "offset": "0x100", "expect_hex": "0001", "write_hex": "aa01"},
                        {"name": "u0_u1_cross", "offset": "0xfffe", "expect_hex": "00010203", "write_hex": "10111213"},
                        {"name": "u3_a", "offset": "0x30010", "expect_hex": "00", "write_hex": "ff"},
                    ],
                }
            ),
            encoding="utf-8",
        )

        ok_res = self.run_converter("--input", src, "--summary", "--max-nor-units", "3")
        self.assertEqual(ok_res.returncode, 0, ok_res.stderr)
        self.assertIn("nor_units: 3 x 64 KiB [0x0, 0x10000, 0x30000]", ok_res.stdout)
        self.assertIn("cross_unit_hunks: 1 (u0_u1_cross)", ok_res.stdout)

        over_res = self.run_converter("--input", src, "--summary", "--max-nor-units", "2")
        self.assert_converter_failed(over_res, "NOR erase unit budget exceeded")


if __name__ == "__main__":
    unittest.main()
