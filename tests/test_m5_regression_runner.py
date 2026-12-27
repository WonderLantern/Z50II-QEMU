# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_regression_runner.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import m5_regression_runner as runner


def _fat_entry(name83: bytes, cluster: int, size: int = 0, directory: bool = False) -> bytes:
    entry = bytearray(32)
    entry[:11] = name83
    entry[11] = 0x10 if directory else 0x20
    struct.pack_into("<H", entry, 20, cluster >> 16)
    struct.pack_into("<HI", entry, 26, cluster & 0xFFFF, size)
    return bytes(entry)


def _build_fat32_image(named_files: list[tuple[bytes, bytes]]) -> bytes:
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


class TestM5RegressionRunner(unittest.TestCase):
    def setUp(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.root = Path(tempdir.name)

    def run_cli(self, *args: str) -> tuple[int, str]:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = runner.main(list(args))
        return code, stdout.getvalue()

    def test_dry_run_passes_all_gates_and_writes_json_and_markdown(self) -> None:
        json_out = self.root / "out" / "m5-report.json"
        md_out = self.root / "out" / "m5-report.md"

        code, stdout = self.run_cli(
            "--dry-run",
            "--run-label", "ci-dry-run",
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stdout)
        self.assertIn("VERDICT: PASS", stdout)
        self.assertTrue(json_out.is_file())
        self.assertTrue(md_out.is_file())

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], runner.REPORT_SCHEMA)
        self.assertEqual(report["mode"], "dry-run")
        self.assertEqual(report["run_label"], "ci-dry-run")
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(report["pass"])
        self.assertEqual(report["failed_gates"], 0)
        self.assertEqual(report["failed_gate_ids"], [])
        self.assertEqual(report["errors"], [])

        gate_ids = [g["id"] for g in report["gates"]]
        self.assertEqual(
            gate_ids,
            [
                "eg_patch",
                "hud_audit",
                "plugin_1+1",
                "plugin_3+1",
                "plugin_15+3",
                "plugin_cancel",
                "plugin_early-full",
                "plugin_wrap",
            ],
        )
        for gate in report["gates"]:
            self.assertTrue(gate["pass"], gate)
            self.assertEqual(gate["status"], "PASS")
            self.assertGreaterEqual(gate["duration_ms"], 0.0)

        self.assertEqual(runner.DEFAULT_BATTERY_ROI_STR, "650,392,70,38")
        hud_gate = next(g for g in report["gates"] if g["id"] == "hud_audit")
        self.assertEqual(hud_gate["details"]["roi"], {"x": 650, "y": 392, "w": 70, "h": 38})
        self.assertEqual(hud_gate["details"]["comparison"]["roi_diff"]["total_pixels"], 70 * 38)
        self.assertGreater(hud_gate["details"]["comparison"]["roi_diff"]["diff_pixels"], 0)
        self.assertIsNone(hud_gate["details"]["per_mode_roi_diff"])

        markdown = md_out.read_text(encoding="utf-8")
        self.assertIn("VERDICT: PASS", markdown)
        self.assertIn("`eg_patch`", markdown)
        self.assertIn("`hud_audit`", markdown)
        self.assertIn("`plugin_15+3`", markdown)
        self.assertIn("`plugin_cancel`", markdown)
        self.assertIn("`plugin_wrap`", markdown)

    def test_manifest_fails_when_15_plus_3_contains_standalone_jpg(self) -> None:
        fixture_dir = self.root / "case-jpg"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)

        # Inject 1 standalone JPG into 15+3 scenario (RAW-only violation).
        jpg_path = fixture_dir / "scenarios" / "15+3" / "DCIM" / "100NZ502" / "DSC_0001.JPG"
        jpg_path.write_bytes(runner._build_jpeg(16, 8))

        json_out = self.root / "fail-jpg.json"
        md_out = self.root / "fail-jpg.md"
        code, stdout = self.run_cli(
            "--manifest", str(manifest_path),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 1)
        self.assertIn("VERDICT: FAIL", stdout)
        self.assertIn("plugin_15+3", stdout)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual(report["verdict"], "FAIL")
        self.assertFalse(report["pass"])
        self.assertEqual(report["failed_gate_ids"], ["plugin_15+3"])
        self.assertTrue(any("RAW-only violation" in err for err in report["errors"]))

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("VERDICT: FAIL", md_text)
        self.assertIn("Failed Gate: `plugin_15+3`", md_text)
        self.assertIn("RAW-only violation", md_text)

    def test_manifest_fails_when_hud_hits_forbidden_err_screen_hash(self) -> None:
        fixture_dir = self.root / "case-err-hud"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)

        err_frame = runner._make_ppm_bytes(rects=[(300, 200, 120, 60, (255, 0, 0))])
        err_prefix = hashlib.sha256(err_frame).hexdigest()[:12]
        (fixture_dir / "hud" / "view16.ppm").write_bytes(err_frame)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["hud"]["forbid_hashes"] = [err_prefix]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        json_out = self.root / "fail-hud.json"
        md_out = self.root / "fail-hud.md"
        code, stdout = self.run_cli(
            "--manifest", str(manifest_path),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 1)
        self.assertIn("VERDICT: FAIL", stdout)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual(report["verdict"], "FAIL")
        self.assertFalse(report["pass"])
        self.assertEqual(report["failed_gate_ids"], ["hud_audit"])
        self.assertTrue(any("forbidden Err-screen hash" in err for err in report["errors"]))

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("VERDICT: FAIL", md_text)
        self.assertIn("Failed Gate: `hud_audit`", md_text)

    def test_manifest_fails_when_eg_patch_is_truncated(self) -> None:
        fixture_dir = self.root / "case-trunc-eg"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)

        # Truncate the patched EG image so eg_patch_check rejects its size.
        eg_file = fixture_dir / "eg_patched.bi"
        eg_file.write_bytes(eg_file.read_bytes()[:1024])

        json_out = self.root / "fail-eg.json"
        md_out = self.root / "fail-eg.md"
        code, stdout = self.run_cli(
            "--manifest", str(manifest_path),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 1)
        self.assertIn("VERDICT: FAIL", stdout)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertEqual(report["verdict"], "FAIL")
        self.assertFalse(report["pass"])
        self.assertEqual(report["failed_gate_ids"], ["eg_patch"])
        self.assertTrue(any("expected" in err for err in report["errors"]))
        # Verify privacy invariant: raw EG filename is not leaked in eg_patch summary.
        eg_gate = next(g for g in report["gates"] if g["id"] == "eg_patch")
        self.assertNotIn("eg_patched.bi", eg_gate["summary"])

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("VERDICT: FAIL", md_text)
        self.assertIn("Failed Gate: `eg_patch`", md_text)

    def test_manifest_accepts_fat32_sd_image_scenario_and_flags_missing_required(self) -> None:
        fixture_dir = self.root / "case-sd-img"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)

        sd_card = fixture_dir / "sd-1plus1.img"
        sd_card.write_bytes(_build_fat32_image([
            (b"DSC_0001NEF", runner._build_nef(frame_id=901)),
            (b"DSC_0002NEF", runner._build_nef(frame_id=902)),
        ]))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["scenarios"]["1+1"] = "sd-1plus1.img"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        report = runner.run_manifest(manifest_path)
        self.assertTrue(report["pass"], report)
        gate_1p1 = next(g for g in report["gates"] if g["id"] == "plugin_1+1")
        self.assertEqual(gate_1p1["details"]["input_kind"], "sd_image")

        # Removing a required scenario must fail the gate rather than silently passing.
        del manifest["scenarios"]["cancel"]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        report_miss = runner.run_manifest(manifest_path)
        self.assertFalse(report_miss["pass"])
        self.assertEqual(report_miss["verdict"], "FAIL")
        self.assertEqual(report_miss["failed_gate_ids"], ["plugin_cancel"])

    def _make_synthetic_eg_and_zplugin(self) -> tuple[Path, bytes, Path, bytes, bytes]:
        """Create synthetic read-only base EG + matching 2-hunk .zplugin.json in self.root."""
        base_bytes = bytes((i * 37 + 11) & 0xFF for i in range(4096))
        expected_patched = bytearray(base_bytes)
        hunk0_off, hunk0_write = 0x100, b"\xde\xad\xbe\xef"
        hunk1_off, hunk1_write = 0x840, b"\x5a\x35\x30\x32\x56\x31\x31\x21"
        hunk0_expect = base_bytes[hunk0_off:hunk0_off + len(hunk0_write)]
        hunk1_expect = base_bytes[hunk1_off:hunk1_off + len(hunk1_write)]
        expected_patched[hunk0_off:hunk0_off + len(hunk0_write)] = hunk0_write
        expected_patched[hunk1_off:hunk1_off + len(hunk1_write)] = hunk1_write

        base_path = self.root / "secret_base_eg.bi"
        base_path.write_bytes(base_bytes)

        zplugin_obj = {
            "schema": "z502-zplugin-descriptor/1",
            "base_size": len(base_bytes),
            "base_sha256": hashlib.sha256(base_bytes).hexdigest(),
            "expected_out_sha256": hashlib.sha256(expected_patched).hexdigest(),
            "hunks": [
                {
                    "name": "hud_battery_hook",
                    "offset": f"0x{hunk0_off:x}",
                    "expect_hex": hunk0_expect.hex(),
                    "write_hex": hunk0_write.hex(),
                },
                {
                    "name": "precapture_ring_hook",
                    "offset": f"0x{hunk1_off:x}",
                    "expect_hex": hunk1_expect.hex(),
                    "write_hex": hunk1_write.hex(),
                },
            ],
        }
        zplugin_text = json.dumps(zplugin_obj, indent=2) + "\n"
        zplugin_bytes = zplugin_text.encode("utf-8")
        zplugin_path = self.root / "secret_plugin.zplugin.json"
        zplugin_path.write_bytes(zplugin_bytes)
        return base_path, base_bytes, zplugin_path, zplugin_bytes, bytes(expected_patched)

    def test_zplugin_dry_run_end_to_end_passes_and_preserves_inputs(self) -> None:
        base_path, base_bytes, zplugin_path, zplugin_bytes, expected_patched = (
            self._make_synthetic_eg_and_zplugin()
        )
        out_dir = self.root / "zplugin-out"
        json_out = self.root / "zplugin-report.json"
        md_out = self.root / "zplugin-report.md"

        code, stdout = self.run_cli(
            "--dry-run",
            "--zplugin", str(zplugin_path),
            "--base-eg", str(base_path),
            "--out-dir", str(out_dir),
            "--run-label", "zplugin-dry-run",
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stdout)
        self.assertIn("VERDICT: PASS", stdout)

        derived_map = out_dir / "derived-patch-map.json"
        derived_eg = out_dir / "derived-eg-patched.bi"
        self.assertTrue(derived_map.is_file())
        self.assertTrue(derived_eg.is_file())
        self.assertEqual(derived_eg.read_bytes(), expected_patched)

        parsed_map = json.loads(derived_map.read_text(encoding="utf-8"))
        self.assertEqual(parsed_map["base_size"], len(base_bytes))
        self.assertEqual(len(parsed_map["hunks"]), 2)

        # Read-only input invariant: original base EG and .zplugin.json are untouched.
        self.assertEqual(base_path.read_bytes(), base_bytes)
        self.assertEqual(zplugin_path.read_bytes(), zplugin_bytes)

        raw_report = json_out.read_text(encoding="utf-8")
        report = json.loads(raw_report)
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(report["pass"])
        self.assertTrue(report["zplugin_converted"])
        self.assertEqual(report["zplugin_hunk_count"], 2)

        eg_gate = next(g for g in report["gates"] if g["id"] == "eg_patch")
        self.assertTrue(eg_gate["pass"])
        self.assertTrue(eg_gate["details"]["zplugin_converted"])
        self.assertEqual(eg_gate["details"]["zplugin_hunk_count"], 2)
        self.assertTrue(eg_gate["details"]["patch_map_applied"])
        self.assertEqual(eg_gate["details"]["patch_hunk_count"], 2)

        # Privacy invariant: no private paths, raw patch hex bytes, or raw digests in report.
        for forbidden in (
            "secret_plugin.zplugin.json",
            "secret_base_eg.bi",
            "deadbeef",
            "5a35303256313121",
            hashlib.sha256(base_bytes).hexdigest(),
            hashlib.sha256(expected_patched).hexdigest(),
        ):
            self.assertNotIn(forbidden, raw_report.lower())

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("VERDICT: PASS", md_text)
        self.assertIn("ZPlugin Converted", md_text)
        self.assertNotIn("secret_plugin.zplugin.json", md_text)
        self.assertNotIn("secret_base_eg.bi", md_text)

    def test_zplugin_and_patch_map_mutually_exclusive_exits_nonzero(self) -> None:
        zplugin_path = self.root / "a.zplugin.json"
        patch_map_path = self.root / "b.patch-map.json"
        zplugin_path.write_text("{}", encoding="utf-8")
        patch_map_path.write_text("{}", encoding="utf-8")

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                runner.main([
                    "--dry-run",
                    "--zplugin", str(zplugin_path),
                    "--patch-map", str(patch_map_path),
                ])
        self.assertNotEqual(ctx.exception.code, 0)
        err_text = stderr.getvalue()
        self.assertIn("--patch-map", err_text)
        self.assertIn("--zplugin", err_text)

    def test_corrupt_or_invalid_zplugin_exits_nonzero(self) -> None:
        base_path = self.root / "synth_base.bi"
        base_path.write_bytes(bytes(range(256)) * 16)

        cases = [
            ("corrupt_json.zplugin.json", "{not valid json"),
            (
                "missing_hunks.zplugin.json",
                json.dumps({"schema": "z502-zplugin-descriptor/1", "base_size": 4096}),
            ),
            (
                "bad_hex.zplugin.json",
                json.dumps({
                    "base_size": 4096,
                    "hunks": [{"name": "bad", "offset": "0x10", "expect_hex": "abc", "write_hex": "def"}],
                }),
            ),
        ]
        for filename, content in cases:
            with self.subTest(case=filename):
                bad_zplugin = self.root / filename
                bad_zplugin.write_text(content, encoding="utf-8")
                json_out = self.root / f"fail-{filename}.json"
                out_dir = self.root / f"out-{filename}"

                code, stdout = self.run_cli(
                    "--dry-run",
                    "--zplugin", str(bad_zplugin),
                    "--base-eg", str(base_path),
                    "--out-dir", str(out_dir),
                    "--json-out", str(json_out),
                )
                self.assertNotEqual(code, 0)
                self.assertIn("VERDICT: FAIL", stdout)

                raw_report = json_out.read_text(encoding="utf-8")
                report = json.loads(raw_report)
                self.assertEqual(report["verdict"], "FAIL")
                self.assertFalse(report["pass"])
                self.assertFalse(report["zplugin_converted"])
                self.assertEqual(report["zplugin_hunk_count"], 0)
                self.assertEqual(report["failed_gate_ids"], ["eg_patch"])
                self.assertNotIn(filename, raw_report)

    def test_patch_map_dry_run_passes_without_zplugin_conversion(self) -> None:
        base_path, base_bytes, zplugin_path, _, expected_patched = (
            self._make_synthetic_eg_and_zplugin()
        )
        # Convert to a plain patch-map JSON first (drop non-patch-map schema key).
        raw_spec = json.loads(zplugin_path.read_text(encoding="utf-8"))
        patch_map_path = self.root / "plain-patch-map.json"
        patch_map_path.write_text(
            json.dumps({
                "base_size": raw_spec["base_size"],
                "base_sha256": raw_spec["base_sha256"],
                "expected_out_sha256": raw_spec["expected_out_sha256"],
                "hunks": raw_spec["hunks"],
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        out_dir = self.root / "patchmap-out"
        json_out = self.root / "patchmap-report.json"

        code, stdout = self.run_cli(
            "--dry-run",
            "--patch-map", str(patch_map_path),
            "--base-eg", str(base_path),
            "--out-dir", str(out_dir),
            "--json-out", str(json_out),
        )
        self.assertEqual(code, 0, stdout)
        self.assertFalse((out_dir / "derived-patch-map.json").exists())
        self.assertEqual((out_dir / "derived-eg-patched.bi").read_bytes(), expected_patched)
        self.assertEqual(base_path.read_bytes(), base_bytes)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["pass"])
        self.assertFalse(report["zplugin_converted"])
        self.assertEqual(report["zplugin_hunk_count"], 0)

    def test_default_roi_and_manifest_or_cli_override(self) -> None:
        fixture_dir = self.root / "case-roi-override"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["hud"]["roi"], "650,392,70,38")

        # Removing hud.roi from manifest must still default to measured 650,392,70,38.
        del manifest["hud"]["roi"]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        report_default = runner.run_manifest(manifest_path)
        self.assertTrue(report_default["pass"], report_default)
        hud_gate = next(g for g in report_default["gates"] if g["id"] == "hud_audit")
        self.assertEqual(hud_gate["details"]["roi"], {"x": 650, "y": 392, "w": 70, "h": 38})

        # Patched frame changing only inside legacy 560,448,150,32 must fail under default ROI,
        # but pass when overridden via CLI --roi or manifest hud.roi.
        base_chrome = [(20, 20, 60, 20, (180, 180, 180))]
        (fixture_dir / "hud" / "stock.ppm").write_bytes(
            runner._make_ppm_bytes(
                rects=base_chrome + [(658, 400, 20, 12, (100, 220, 100)), (570, 456, 20, 10, (100, 220, 100))]
            )
        )
        (fixture_dir / "hud" / "patched.ppm").write_bytes(
            runner._make_ppm_bytes(
                rects=base_chrome + [(658, 400, 20, 12, (100, 220, 100)), (570, 456, 52, 16, (255, 255, 255))]
            )
        )

        report_fail = runner.run_manifest(manifest_path)
        self.assertFalse(report_fail["pass"])
        self.assertEqual(report_fail["failed_gate_ids"], ["hud_audit"])

        json_cli = self.root / "roi-cli-override.json"
        code_cli, stdout_cli = self.run_cli(
            "--manifest", str(manifest_path),
            "--roi", "560,448,150,32",
            "--json-out", str(json_cli),
        )
        self.assertEqual(code_cli, 0, stdout_cli)
        report_cli = json.loads(json_cli.read_text(encoding="utf-8"))
        self.assertTrue(report_cli["pass"])
        hud_cli = next(g for g in report_cli["gates"] if g["id"] == "hud_audit")
        self.assertEqual(hud_cli["details"]["roi"], {"x": 560, "y": 448, "w": 150, "h": 32})

        manifest["hud"]["roi"] = "560,448,150,32"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        report_manifest = runner.run_manifest(manifest_path)
        self.assertTrue(report_manifest["pass"], report_manifest)
        hud_manifest = next(g for g in report_manifest["gates"] if g["id"] == "hud_audit")
        self.assertEqual(hud_manifest["details"]["roi"], {"x": 560, "y": 448, "w": 150, "h": 32})

    def _build_stock_modes_fixture(self, fixture_dir: Path) -> tuple[Path, Path, dict[str, str]]:
        manifest_path = runner.build_dry_run_fixture(fixture_dir)
        hud_dir = fixture_dir / "hud"
        mode_markers = {
            "view15": (40, 40, 60, 20, (220, 220, 220)),
            "view16": (140, 40, 60, 20, (80, 220, 120)),
            "view17": (240, 40, 60, 20, (240, 120, 80)),
            "view18": (340, 40, 60, 20, (120, 160, 255)),
        }
        stock_modes_rel: dict[str, str] = {}
        for idx, (mode, marker) in enumerate(mode_markers.items()):
            stock_file = hud_dir / f"stock_{mode}.ppm"
            patched_file = hud_dir / f"{mode}.ppm"
            stock_file.write_bytes(
                runner._make_ppm_bytes(
                    bg=(0, 0, 0),
                    rects=[marker, (658, 400, 20, 12, (80, 180, 80))],
                )
            )
            patched_file.write_bytes(
                runner._make_ppm_bytes(
                    bg=(0, 0, 0),
                    rects=[marker, (658, 400, 36 + idx * 4, 18, (255, 255, 255))],
                )
            )
            stock_modes_rel[mode] = f"stock_{mode}.ppm"

        stock_manifest_path = hud_dir / "stock_modes.json"
        stock_manifest_path.write_text(
            json.dumps({"modes": stock_modes_rel}, indent=2) + "\n",
            encoding="utf-8",
        )
        return manifest_path, stock_manifest_path, {m: f"hud/{p}" for m, p in stock_modes_rel.items()}

    def test_stock_modes_per_mode_roi_diff_end_to_end(self) -> None:
        fixture_dir = self.root / "case-stock-modes"
        fixture_dir.mkdir()
        manifest_path, stock_manifest_path, inline_stock_modes = self._build_stock_modes_fixture(fixture_dir)

        # 1. Manifest hud.stock_modes_json path -> JSON + Markdown report
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["hud"]["stock_modes_json"] = "hud/stock_modes.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        json_out = self.root / "stock-modes-report.json"
        md_out = self.root / "stock-modes-report.md"
        code, stdout = self.run_cli(
            "--manifest", str(manifest_path),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stdout)
        self.assertIn("VERDICT: PASS", stdout)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertTrue(report["pass"], report)
        hud_gate = next(g for g in report["gates"] if g["id"] == "hud_audit")
        self.assertEqual(hud_gate["details"]["roi"], {"x": 650, "y": 392, "w": 70, "h": 38})
        self.assertIn("per_mode_roi_diff=4/4", hud_gate["summary"])

        per_mode = hud_gate["details"]["per_mode_roi_diff"]
        per_mode_summary = hud_gate["details"]["per_mode_roi_diff_summary"]
        self.assertIsNotNone(per_mode)
        self.assertIsNotNone(per_mode_summary)
        self.assertEqual(list(per_mode.keys()), ["view15", "view16", "view17", "view18"])
        for idx, mode in enumerate(("view15", "view16", "view17", "view18")):
            expected_fg = (36 + idx * 4) * 18
            self.assertTrue(per_mode[mode]["pass"], per_mode[mode])
            self.assertEqual(per_mode[mode]["total_pixels"], 70 * 38)
            self.assertEqual(per_mode[mode]["diff_pixels"], expected_fg)
            self.assertEqual(per_mode[mode]["stock_roi_foreground_pixels"], 20 * 12)
            self.assertEqual(per_mode[mode]["patched_roi_foreground_pixels"], expected_fg)
            self.assertEqual(per_mode_summary[mode]["diff_pixels"], expected_fg)

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("## Per-Mode Battery ROI Diff (`650,392,70,38`)", md_text)
        for mode in ("view15", "view16", "view17", "view18"):
            self.assertIn(f"| `{mode}` | **PASS** |", md_text)

        # 2. Manifest hud.stock_modes as path string
        del manifest["hud"]["stock_modes_json"]
        manifest["hud"]["stock_modes"] = "hud/stock_modes.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        report_str = runner.run_manifest(manifest_path)
        self.assertTrue(report_str["pass"], report_str)
        hud_str = next(g for g in report_str["gates"] if g["id"] == "hud_audit")
        self.assertEqual(len(hud_str["details"]["per_mode_roi_diff"]), 4)

        # 3. Manifest hud.stock_modes as inline mode->path object
        manifest["hud"]["stock_modes"] = inline_stock_modes
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        report_inline = runner.run_manifest(manifest_path)
        self.assertTrue(report_inline["pass"], report_inline)
        hud_inline = next(g for g in report_inline["gates"] if g["id"] == "hud_audit")
        self.assertEqual(len(hud_inline["details"]["per_mode_roi_diff"]), 4)

        # 4. CLI --stock-modes-json override
        del manifest["hud"]["stock_modes"]
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        json_cli = self.root / "stock-modes-cli.json"
        code_cli, stdout_cli = self.run_cli(
            "--manifest", str(manifest_path),
            "--stock-modes-json", str(stock_manifest_path),
            "--json-out", str(json_cli),
        )
        self.assertEqual(code_cli, 0, stdout_cli)
        report_cli = json.loads(json_cli.read_text(encoding="utf-8"))
        hud_cli = next(g for g in report_cli["gates"] if g["id"] == "hud_audit")
        self.assertEqual(len(hud_cli["details"]["per_mode_roi_diff"]), 4)

    def test_stock_modes_per_mode_roi_diff_negative_cases(self) -> None:
        fixture_dir = self.root / "case-stock-modes-neg"
        fixture_dir.mkdir()
        manifest_path, stock_manifest_path, _ = self._build_stock_modes_fixture(fixture_dir)

        # Make patched view17 identical to stock inside battery ROI (differs only outside ROI).
        (fixture_dir / "hud" / "view17.ppm").write_bytes(
            runner._make_ppm_bytes(
                bg=(0, 0, 0),
                rects=[
                    (240, 40, 60, 20, (240, 120, 80)),
                    (10, 440, 40, 20, (255, 255, 0)),
                    (658, 400, 20, 12, (80, 180, 80)),
                ],
            )
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["hud"]["stock_modes"] = "hud/stock_modes.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        json_out = self.root / "stock-modes-fail.json"
        md_out = self.root / "stock-modes-fail.md"
        code, stdout = self.run_cli(
            "--manifest", str(manifest_path),
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 1)
        self.assertIn("VERDICT: FAIL", stdout)

        report = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(report["pass"])
        self.assertEqual(report["failed_gate_ids"], ["hud_audit"])
        hud_gate = next(g for g in report["gates"] if g["id"] == "hud_audit")
        per_mode = hud_gate["details"]["per_mode_roi_diff"]
        self.assertTrue(per_mode["view15"]["pass"])
        self.assertFalse(per_mode["view17"]["pass"])
        self.assertEqual(per_mode["view17"]["diff_pixels"], 0)
        self.assertTrue(
            any("per_mode_roi_diff[view17]" in err and "ROI diff too small" in err for err in report["errors"])
        )

        md_text = md_out.read_text(encoding="utf-8")
        self.assertIn("## Per-Mode Battery ROI Diff (`650,392,70,38`)", md_text)
        self.assertIn("| `view17` | **FAIL** |", md_text)
        self.assertIn("Failed Gate: `hud_audit`", md_text)

        # Missing a stock mode entry must fail cleanly.
        incomplete = json.loads(stock_manifest_path.read_text(encoding="utf-8"))
        del incomplete["modes"]["view18"]
        stock_manifest_path.write_text(json.dumps(incomplete, indent=2) + "\n", encoding="utf-8")
        report_miss = runner.run_manifest(manifest_path)
        self.assertFalse(report_miss["pass"])
        self.assertEqual(report_miss["failed_gate_ids"], ["hud_audit"])
        self.assertTrue(any("missing stock frame for mode view18" in err for err in report_miss["errors"]))

    def _make_v18_live_audit_json(
        self,
        filename: str = "secret_live_hud_audit.json",
        *,
        passed: bool = True,
        verdict: str | None = None,
        stock_unmodelled: int = 0,
        patched_unmodelled: int = 0,
        stock_z63_stop: int = 0,
        patched_z63_stop: int = 0,
        view15_diff_pixels: int = 312,
        fail_patched_mode: str | None = None,
        extra_errors: list[str] | None = None,
    ) -> Path:
        def make_round(label: str, unmodelled: int, z63_stop: int, fail_mode: str | None) -> dict:
            modes = {}
            for idx, mode_name in enumerate(("view15", "view16", "view17", "view18")):
                ok = mode_name != fail_mode
                modes[mode_name] = {
                    "path": f"/private/local/{label}/secret_{label}_{mode_name}.ppm",
                    "pass": ok,
                    "sha256": f"{idx:064x}",
                    "errors": [] if ok else [f"{mode_name}: synthetic failure"],
                }
            disp_pass = fail_mode is None
            return {
                "faults": {
                    "UNMODELLED": unmodelled,
                    "Z63_STOP": z63_stop,
                    "diagnostic_lines": 0,
                },
                "disp": {
                    "pass": disp_pass,
                    "required_modes": ["view15", "view16", "view17", "view18"],
                    "unique_sha256_count": 4 if disp_pass else 3,
                    "modes": modes,
                    "errors": [] if disp_pass else [f"{fail_mode}: synthetic failure"],
                },
            }

        total_px = 70 * 38
        v15_diff = {
            "total_pixels": total_px,
            "diff_pixels": view15_diff_pixels,
            "diff_ratio": round(view15_diff_pixels / total_px, 6),
            "mean_abs_channel_diff": 12.5 if view15_diff_pixels > 0 else 0.0,
        }
        payload: dict = {
            "pass": passed,
            "rounds": {
                "stock": make_round("stock", stock_unmodelled, stock_z63_stop, None),
                "patched": make_round("patched", patched_unmodelled, patched_z63_stop, fail_patched_mode),
            },
            "view15_comparison": {
                "pass": view15_diff_pixels > 0,
                "roi": {"x": 650, "y": 392, "w": 70, "h": 38},
                "min_roi_diff_ratio": 0.0001,
                "stock": {"path": "/private/local/stock/secret_stock_view15.ppm", "pass": True},
                "patched": {"path": "/private/local/patched/secret_patched_view15.ppm", "pass": True},
                "roi_diff": dict(v15_diff),
                "errors": [],
            },
            "roi_diffs": {
                "view15": dict(v15_diff),
                "view16": {"total_pixels": total_px, "diff_pixels": 0, "diff_ratio": 0.0, "mean_abs_channel_diff": 0.0},
                "view17": {"total_pixels": total_px, "diff_pixels": 0, "diff_ratio": 0.0, "mean_abs_channel_diff": 0.0},
                "view18": {"total_pixels": total_px, "diff_pixels": 0, "diff_ratio": 0.0, "mean_abs_channel_diff": 0.0},
            },
            "errors": list(extra_errors or []),
        }
        if verdict is not None:
            payload["verdict"] = verdict
        path = self.root / filename
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return path

    def test_v18_live_json_cli_and_manifest_pass_and_propagate_summary(self) -> None:
        live_json = self._make_v18_live_audit_json(verdict="PASS")
        json_out = self.root / "live-pass-report.json"
        md_out = self.root / "live-pass-report.md"

        # 1. CLI --v18-live-json overrides HUD gate input without re-running m5_hud_audit.
        code, stdout = self.run_cli(
            "--dry-run",
            "--v18-live-json", str(live_json),
            "--run-label", "v18-live-pass",
            "--json-out", str(json_out),
            "--md-out", str(md_out),
        )
        self.assertEqual(code, 0, stdout)
        self.assertIn("VERDICT: PASS", stdout)

        raw_json = json_out.read_text(encoding="utf-8")
        report = json.loads(raw_json)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["hud_source"], "v18_live_json")
        self.assertTrue(report["hud_zero_halt_confirmed"])
        self.assertEqual(
            report["hud_fault_totals"],
            {"UNMODELLED": 0, "Z63_STOP": 0, "diagnostic_lines": 0},
        )
        self.assertEqual(report["hud_roi_diffs"]["view15"]["diff_pixels"], 312)

        hud_gate = next(g for g in report["gates"] if g["id"] == "hud_audit")
        self.assertTrue(hud_gate["pass"], hud_gate)
        self.assertEqual(hud_gate["tool"], "m5_v18_hud_live")
        self.assertEqual(hud_gate["details"]["hud_source"], "v18_live_json")
        self.assertTrue(hud_gate["details"]["zero_halt_confirmed"])
        self.assertEqual(hud_gate["details"]["view15_roi_diff"]["diff_pixels"], 312)
        self.assertIn("source=v18_live_json", hud_gate["summary"])
        self.assertIn("zero_halt=CONFIRMED", hud_gate["summary"])

        # Privacy invariant: neither live JSON filename nor private frame paths leak into reports.
        md_text = md_out.read_text(encoding="utf-8")
        for forbidden in ("secret_live_hud_audit.json", "secret_stock_view15.ppm", "secret_patched_view15.ppm"):
            self.assertNotIn(forbidden, raw_json)
            self.assertNotIn(forbidden, md_text)

        self.assertIn("**HUD Source**: `v18_live_json`", md_text)
        self.assertIn("**Zero-Halt Confirmation**: `CONFIRMED` (`UNMODELLED=0`, `Z63_STOP=0`)", md_text)
        self.assertIn("## Live v18 HUD Audit (`v18_live_json`, ROI `650,392,70,38`)", md_text)
        self.assertIn("| `view15` | 312 | 2660 |", md_text)

        # 2. Manifest hud.v18_live_json works standalone without frame files in hud section.
        fixture_dir = self.root / "case-manifest-v18-live"
        fixture_dir.mkdir()
        manifest_path = runner.build_dry_run_fixture(fixture_dir)
        manifest_live_json = fixture_dir / "hud-audit.json"
        manifest_live_json.write_text(live_json.read_text(encoding="utf-8"), encoding="utf-8")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["hud"] = {"v18_live_json": "hud-audit.json"}
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        report_manifest = runner.run_manifest(manifest_path)
        self.assertTrue(report_manifest["pass"], report_manifest)
        self.assertEqual(report_manifest["hud_source"], "v18_live_json")
        self.assertTrue(report_manifest["hud_zero_halt_confirmed"])
        self.assertEqual(report_manifest["hud_roi_diffs"]["view15"]["diff_pixels"], 312)

    def test_v18_live_json_negative_cases_fail_with_nonzero_exit(self) -> None:
        cases = [
            (
                "unmodelled_nonzero",
                {"patched_unmodelled": 2},
                "UNMODELLED=2",
                False,
            ),
            (
                "z63_stop_nonzero",
                {"stock_z63_stop": 1},
                "Z63_STOP=1",
                False,
            ),
            (
                "view15_roi_zero",
                {"view15_diff_pixels": 0},
                "view15 ROI diff_pixels=0",
                True,
            ),
            (
                "top_level_fail_verdict",
                {"passed": False, "verdict": "FAIL"},
                "top-level verdict='FAIL'",
                True,
            ),
            (
                "four_mode_audit_failed",
                {"fail_patched_mode": "view17"},
                "mode 'view17' audit failed",
                True,
            ),
        ]

        for case_name, kwargs, expected_err, expected_zero_halt in cases:
            with self.subTest(case=case_name):
                live_json = self._make_v18_live_audit_json(
                    filename=f"neg_{case_name}.json",
                    **kwargs,
                )
                json_out = self.root / f"report_{case_name}.json"
                md_out = self.root / f"report_{case_name}.md"

                code, stdout = self.run_cli(
                    "--dry-run",
                    "--v18-live-json", str(live_json),
                    "--json-out", str(json_out),
                    "--md-out", str(md_out),
                )
                self.assertNotEqual(code, 0, stdout)
                self.assertIn("VERDICT: FAIL", stdout)

                report = json.loads(json_out.read_text(encoding="utf-8"))
                self.assertEqual(report["verdict"], "FAIL")
                self.assertFalse(report["pass"])
                self.assertEqual(report["hud_source"], "v18_live_json")
                self.assertEqual(report["failed_gate_ids"], ["hud_audit"])
                self.assertEqual(report["hud_zero_halt_confirmed"], expected_zero_halt)
                self.assertTrue(
                    any(expected_err in err for err in report["errors"]),
                    f"expected {expected_err!r} in {report['errors']}",
                )

                md_text = md_out.read_text(encoding="utf-8")
                self.assertIn("VERDICT: FAIL", md_text)
                self.assertIn("Failed Gate: `hud_audit`", md_text)
                if not expected_zero_halt:
                    self.assertIn("**Zero-Halt Confirmation**: `FAILED`", md_text)

        # Corrupt / missing v18_live_json must also fail cleanly without leaking filename.
        missing_json = self.root / "secret_missing_live_audit.json"
        json_out = self.root / "report_missing_live.json"
        code, stdout = self.run_cli(
            "--dry-run",
            "--v18-live-json", str(missing_json),
            "--json-out", str(json_out),
        )
        self.assertNotEqual(code, 0, stdout)
        raw = json_out.read_text(encoding="utf-8")
        report = json.loads(raw)
        self.assertFalse(report["pass"])
        self.assertEqual(report["failed_gate_ids"], ["hud_audit"])
        self.assertFalse(report["hud_zero_halt_confirmed"])
        self.assertNotIn("secret_missing_live_audit.json", raw)


if __name__ == "__main__":
    unittest.main()
