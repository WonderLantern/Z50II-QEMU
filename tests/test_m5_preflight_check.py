#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/m5_preflight_check.py (zero binaries)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import m5_preflight_check as preflight


def _make_stub_tool(flags: tuple[str, ...], *, include_main: bool = True, include_guard: bool = True) -> str:
    lines = [
        "#!/usr/bin/env python3",
        "import argparse",
        "",
        "def build_arg_parser():",
        "    parser = argparse.ArgumentParser()",
    ]
    for flag in flags:
        lines.append(f"    parser.add_argument({flag!r})")
    lines.append("    return parser")
    lines.append("")
    if include_main:
        lines.extend(
            [
                "def main(argv=None):",
                "    build_arg_parser().parse_args(argv)",
                "    return 0",
                "",
            ]
        )
    if include_guard:
        lines.extend(
            [
                'if __name__ == "__main__":',
                "    raise SystemExit(main())",
            ]
        )
    return "\n".join(lines) + "\n"


def _populate_valid_repo(
    root: Path,
    *,
    eg_size: int = 256,
    omit_tool: str | None = None,
    override_flags: dict[str, tuple[str, ...]] | None = None,
    omit_main_for: str | None = None,
) -> None:
    (root / "tools").mkdir(parents=True, exist_ok=True)
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "firmware-c103.json").write_text(
        json.dumps({"fixed_modules": {"eg": {"size": eg_size}}}),
        encoding="utf-8",
    )
    overrides = override_flags or {}
    for contract in preflight.TOOL_CONTRACTS:
        if contract.rel_path == omit_tool:
            continue
        flags = overrides.get(contract.rel_path, contract.required_flags)
        include_main = contract.rel_path != omit_main_for
        target = root / contract.rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_make_stub_tool(flags, include_main=include_main), encoding="utf-8")


class TestM5PreflightCheck(unittest.TestCase):
    def test_01_dry_run_all_green(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=256)
            out_json = Path(tmp) / "preflight.json"

            rc = preflight.main(
                ["--repo", str(repo), "--dry-run", "--scenario-plan", "--json-out", str(out_json)]
            )
            self.assertEqual(rc, 0)
            report = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(report["pass"])
            self.assertEqual(report["verdict"], "PREFLIGHT_PASS")
            self.assertTrue(report["dry_run"])
            self.assertEqual(report["tool_audit"]["checked_count"], 6)
            self.assertEqual(report["tool_audit"]["passed_count"], 6)
            self.assertTrue(report["eg_patch_diff"]["skipped"])

    def test_02_missing_tool_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, omit_tool="tools/m5_plugin_audit.py")
            report = preflight.run_preflight(repo=repo, dry_run=True)
            self.assertFalse(report["pass"])
            self.assertEqual(report["verdict"], "PREFLIGHT_FAIL")
            self.assertEqual(report["tool_audit"]["passed_count"], 5)
            self.assertTrue(any("m5_plugin_audit.py" in e for e in report["errors"]))

    def test_03_missing_cli_flag_contract_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(
                repo,
                override_flags={"tools/eg_patch_check.py": ("--other-flag",)},
            )
            report = preflight.run_preflight(repo=repo, dry_run=True)
            self.assertFalse(report["pass"])
            self.assertTrue(any("--eg-patch" in e for e in report["errors"]))

    def test_04_missing_main_entry_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, omit_main_for="tools/m5_precapture_runner.py")
            report = preflight.run_preflight(repo=repo, dry_run=True)
            self.assertFalse(report["pass"])
            self.assertTrue(any("missing main()" in e for e in report["errors"]))

    def test_05_valid_eg_patch_diff_ranges_and_no_raw_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            eg_size = 512
            _populate_valid_repo(repo, eg_size=eg_size)

            stock_bytes = bytearray(b"\x11" * eg_size)
            patched_bytes = bytearray(stock_bytes)
            # Two disjoint modified ranges: [0x20, 0x24) (len 4) and [0x100, 0x10a) (len 10)
            patched_bytes[0x20:0x24] = b"ABCD"
            patched_bytes[0x100:0x10A] = b"ZYXWVUTSRQ"

            stock_path = Path(tmp) / "stock.bi"
            patched_path = Path(tmp) / "patched.bi"
            stock_path.write_bytes(stock_bytes)
            patched_path.write_bytes(patched_bytes)

            json_out = Path(tmp) / "out.json"
            md_out = Path(tmp) / "out.md"
            rc = preflight.main(
                [
                    "--repo",
                    str(repo),
                    "--stock-eg",
                    str(stock_path),
                    "--patched-eg",
                    str(patched_path),
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(rc, 0)
            json_text = json_out.read_text(encoding="utf-8")
            md_text = md_out.read_text(encoding="utf-8")
            report = json.loads(json_text)

            diff = report["eg_patch_diff"]
            self.assertTrue(diff["pass"])
            self.assertEqual(diff["diff_byte_count"], 14)
            self.assertEqual(diff["diff_range_count"], 2)
            self.assertEqual(
                [(r["start_offset"], r["end_offset"], r["length"]) for r in diff["diff_ranges"]],
                [(0x20, 0x24, 4), (0x100, 0x10A, 10)],
            )
            # Ensure no raw firmware payload bytes are leaked into outputs
            self.assertNotIn("ZYXWVUTSRQ", json_text)
            self.assertNotIn("ZYXWVUTSRQ", md_text)

    def test_06_eg_length_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=256)
            stock_path = Path(tmp) / "stock.bi"
            patched_path = Path(tmp) / "patched.bi"
            stock_path.write_bytes(b"\x22" * 256)
            patched_path.write_bytes(b"\x33" * 255)

            report = preflight.run_preflight(repo=repo, stock_eg=stock_path, patched_eg=patched_path)
            self.assertFalse(report["pass"])
            self.assertTrue(any("size mismatch" in e for e in report["errors"]))

    def test_07_eg_all_zero_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=128)
            stock_path = Path(tmp) / "stock.bi"
            patched_path = Path(tmp) / "patched.bi"
            stock_path.write_bytes(b"\x55" * 128)
            patched_path.write_bytes(b"\x00" * 128)

            report = preflight.run_preflight(repo=repo, stock_eg=stock_path, patched_eg=patched_path)
            self.assertFalse(report["pass"])
            self.assertTrue(any("all zero" in e for e in report["errors"]))

    def test_08_eg_identical_no_diff_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=128)
            stock_path = Path(tmp) / "stock.bi"
            patched_path = Path(tmp) / "patched.bi"
            payload = bytes(range(128))
            stock_path.write_bytes(payload)
            patched_path.write_bytes(payload)

            report = preflight.run_preflight(repo=repo, stock_eg=stock_path, patched_eg=patched_path)
            self.assertFalse(report["pass"])
            self.assertTrue(any("0 differing bytes" in e for e in report["errors"]))

    def test_09_single_eg_argument_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=128)
            stock_path = Path(tmp) / "stock.bi"
            stock_path.write_bytes(b"\xaa" * 128)

            report = preflight.run_preflight(repo=repo, stock_eg=stock_path)
            self.assertFalse(report["pass"])
            self.assertTrue(any("both --stock-eg and --patched-eg" in e for e in report["errors"]))

    def test_10_execution_plan_json_and_md_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _populate_valid_repo(repo, eg_size=256)
            json_out = Path(tmp) / "plan.json"
            md_out = Path(tmp) / "plan.md"

            rc = preflight.main(
                [
                    "--repo",
                    str(repo),
                    "--dry-run",
                    "--scenario-plan",
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(rc, 0)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            md_text = md_out.read_text(encoding="utf-8")

            scenarios = [s["scenario"] for s in report["execution_plan"]["precapture_scenarios"]]
            self.assertEqual(scenarios, ["1+1", "3+1", "15+3", "cancel", "early-full", "wrap"])
            hud_modes = [m["mode"] for m in report["execution_plan"]["v18_hud_modes"]]
            self.assertEqual(hud_modes, ["view15", "view16", "view17", "view18"])

            self.assertIn("**VERDICT: PREFLIGHT_PASS**", md_text)
            for sc in scenarios:
                self.assertIn(f"`{sc}`", md_text)
            for mode in hud_modes:
                self.assertIn(f"`{mode}`", md_text)


if __name__ == "__main__":
    unittest.main()
