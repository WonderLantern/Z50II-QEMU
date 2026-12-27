# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained unit tests for tools/compare_z502_configs.py.

All temporary repositories, synthetic C headers, and JSON/Markdown exports are
created dynamically inside tempfile.TemporaryDirectory(); zero binary fixtures
are stored on disk.
"""

from __future__ import annotations

from collections import OrderedDict
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import compare_z502_configs as cfg


class TestCompareZ502Configs(unittest.TestCase):
    def setUp(self) -> None:
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        self.root = Path(tempdir.name)

    def run_cli(self, *args: str) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cfg.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_parse_props_preserves_order_and_handles_prefix(self) -> None:
        raw = (
            cfg.PROP_PREFIX
            + " alpha=1 ; ; beta=on;gamma=0:0:0;delta=33333333; "
        )
        parsed = cfg.parse_props(raw)
        self.assertIsInstance(parsed, OrderedDict)
        self.assertEqual(
            list(parsed.items()),
            [
                ("alpha", "1"),
                ("beta", "on"),
                ("gamma", "0:0:0"),
                ("delta", "33333333"),
            ],
        )

    def test_builtin_default_snapshot_parses_cleanly_without_duplicates(self) -> None:
        defaults = cfg.parse_props(cfg.DEFAULT_Z63_Z9LAB_PROPS)
        self.assertGreaterEqual(len(defaults), 90)
        self.assertEqual(defaults["engine150c-control-model"], "on")
        self.assertEqual(defaults["statistics-model"], "on")
        self.assertEqual(defaults["z63-still-capture"], "on")
        self.assertEqual(defaults["z63-sensor-vd"], "on")
        self.assertEqual(defaults["engine153-alternate-bank-model"], "on")
        self.assertEqual(defaults["engine153-deferred-input-model"], "on")
        self.assertEqual(cfg.find_duplicate_keys(cfg.DEFAULT_Z63_Z9LAB_PROPS), [])

    def test_duplicate_key_detection_last_value_wins(self) -> None:
        raw = "engine150c-control-model=on;statistics-model=off;statistics-model=on"
        dups = cfg.find_duplicate_keys(raw)
        self.assertEqual(dups, ["statistics-model"])
        parsed = cfg.parse_props(raw)
        self.assertEqual(parsed["statistics-model"], "on")

        merged_with_dup = (
            cfg.DEFAULT_Z63_Z9LAB_PROPS + ";statistics-model=off"
        )
        report = cfg.validate_props(merged_with_dup)
        self.assertTrue(report.valid)
        self.assertEqual(report.duplicate_keys, ["statistics-model"])
        self.assertTrue(any("duplicate keys" in w for w in report.warnings))

    def test_safe_merge_preserves_order_and_defaults(self) -> None:
        merged_str = cfg.merge_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS,
            "z63-vd-statistics=off;z63-boundary-ms=50",
        )
        merged = cfg.parse_props(merged_str)
        base = cfg.parse_props(cfg.DEFAULT_Z63_Z9LAB_PROPS)

        # Existing key order is preserved and new override is appended at end.
        self.assertEqual(list(merged.keys())[:-1], list(base.keys()))
        self.assertEqual(list(merged.keys())[-1], "z63-vd-statistics")
        self.assertEqual(merged["z63-vd-statistics"], "off")
        self.assertEqual(merged["z63-boundary-ms"], "50")
        self.assertEqual(merged["engine150c-control-model"], "on")
        self.assertEqual(
            cfg.detect_dropped_critical_props(base, merged), []
        )

        # CLI --merge outputs complete z9-capture-props=... string.
        code, out, err = self.run_cli(
            "--merge", "--override", "z63-vd-statistics=off"
        )
        self.assertEqual(code, 0, err)
        line = out.strip()
        self.assertTrue(line.startswith(cfg.PROP_PREFIX))
        cli_parsed = cfg.parse_props(line)
        self.assertEqual(cli_parsed["z63-vd-statistics"], "off")
        self.assertEqual(cli_parsed["engine150c-control-model"], "on")
        self.assertEqual(len(cli_parsed), len(base) + 1)

    def test_m4_5s_run_b_partial_override_detects_dropped_engine150c(self) -> None:
        # Reproduce the exact M4-5s Run B partial override that caused a black screen.
        run_b_props = "z63-vd-statistics=off;statistics-model=on"
        dropped = cfg.detect_dropped_critical_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS, run_b_props
        )
        self.assertIn("engine150c-control-model", dropped)
        self.assertIn("engine150c-stop-model", dropped)
        self.assertIn("engine150c-bit2-model", dropped)
        self.assertIn("z63-still-capture", dropped)
        self.assertIn("z63-sensor-vd", dropped)
        self.assertIn("engine153-alternate-bank-model", dropped)
        self.assertNotIn("statistics-model", dropped)

        # CLI --validate must exit 1 on critical default loss.
        code, _out, err = self.run_cli("--validate", run_b_props)
        self.assertEqual(code, 1)
        self.assertIn("engine150c-control-model", err)

    def test_malformed_token_rejection(self) -> None:
        bad_inputs = [
            "engine150c-control-model",
            "=on",
            "engine150c-control-model=",
            "engine150c-control-model =on",
            "engine150c-control-model= on",
            "bad key=on",
            "engine150c-control-model=on;bad$val=1",
        ]
        for bad in bad_inputs:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    cfg.parse_props(bad)
                code, _out, err = self.run_cli("--validate", bad)
                self.assertEqual(code, 1)
                self.assertIn("malformed token", err)

    def test_load_default_props_from_header_file(self) -> None:
        header = self.root / "nikon-z63-z9lab.h"
        header.write_text(
            "/* synthetic header */\n"
            "static const char z63_z9lab_default_props[] =\n"
            '    "bootstrap-fixtures=on;"\n'
            '    "engine150c-control-model=on;"\n'
            '    "statistics-model=on;"\n'
            '    "z63-sensor-vd=on;"\n'
            '    "z63-still-capture=on";\n',
            encoding="utf-8",
        )
        loaded = cfg.load_default_props_from_header(header)
        parsed = cfg.parse_props(loaded)
        self.assertEqual(
            list(parsed.keys()),
            [
                "bootstrap-fixtures",
                "engine150c-control-model",
                "statistics-model",
                "z63-sensor-vd",
                "z63-still-capture",
            ],
        )

        code, out, err = self.run_cli(
            "--header",
            str(header),
            "--merge",
            "--override",
            "z63-vd-statistics=off",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.strip(),
            cfg.PROP_PREFIX
            + "bootstrap-fixtures=on;"
            + "engine150c-control-model=on;"
            + "statistics-model=on;"
            + "z63-sensor-vd=on;"
            + "z63-still-capture=on;"
            + "z63-vd-statistics=off",
        )

    def test_validate_cli_pass_and_conflict_warning(self) -> None:
        safe_str = cfg.merge_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS, "z63-vd-statistics=off"
        )
        code, out, err = self.run_cli("--validate", safe_str)
        self.assertEqual(code, 0)
        self.assertIn("OK:", out)
        self.assertEqual(err, "")

        # z63-boundary-ms=0 with z63-still-capture=on should emit a conflict warning.
        conflict_str = cfg.merge_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS, "z63-boundary-ms=0"
        )
        report = cfg.validate_props(conflict_str)
        self.assertTrue(report.valid)
        self.assertTrue(
            any("z63-boundary-ms=0 conflicts" in w for w in report.warnings)
        )

    def test_audit_repo_flags_partial_overrides_and_exports_json_md(self) -> None:
        tools_dir = self.root / "tools"
        tests_dir = self.root / "tests"
        tools_dir.mkdir()
        tests_dir.mkdir()

        full_safe = cfg.merge_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS, "z63-vd-statistics=off"
        )
        prefix = cfg.PROP_PREFIX

        # 1. Safe launcher script using full merged props.
        (tools_dir / "safe_launcher.py").write_text(
            f'MACHINE_OPT = "{prefix}{full_safe}"\n',
            encoding="utf-8",
        )
        # 2. Risky launcher script reproducing M4-5s Run B inside -machine opt.
        (tools_dir / "risky_run_b.py").write_text(
            "CMD = [\n"
            '    "-machine",\n'
            f'    "nikon-z502-c103,z9-capture=on,{prefix}z63-vd-statistics=off;statistics-model=on",\n'
            "]\n",
            encoding="utf-8",
        )
        # 3. Dynamic / prefix-only helper (must NOT be flagged as risky).
        (tools_dir / "dynamic_helper.py").write_text(
            f'PREFIX = "{prefix}"\n'
            f'TEMPLATE = f"{prefix}{{props}}"\n',
            encoding="utf-8",
        )
        # 4. Malformed literal in tests/.
        (tests_dir / "bad_test.py").write_text(
            f'BAD = "{prefix}not_a_key_value_pair"\n',
            encoding="utf-8",
        )

        json_path = self.root / "out" / "audit.json"
        md_path = self.root / "out" / "audit.md"

        code, out, err = self.run_cli(
            "--audit-repo",
            str(self.root),
            "--json-out",
            str(json_path),
            "--md-out",
            str(md_path),
        )
        self.assertEqual(code, 1)
        self.assertIn("2 risk(s)", out)
        self.assertIn("1 ok", out)
        self.assertIn("tools/risky_run_b.py", err)
        self.assertIn("tests/bad_test.py", err)

        # Verify JSON export structure and content.
        self.assertTrue(json_path.is_file())
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        self.assertEqual(payload["mode"], "audit_repo")
        self.assertEqual(payload["scanned_files"], 4)
        self.assertEqual(payload["total_matches"], 3)
        self.assertEqual(payload["risk_count"], 2)
        self.assertEqual(payload["ok_count"], 1)

        by_file = {item["file"]: item for item in payload["findings"]}
        self.assertEqual(by_file["tools/safe_launcher.py"]["status"], "ok")
        self.assertEqual(
            by_file["tools/risky_run_b.py"]["status"], "partial_override_risk"
        )
        self.assertIn(
            "engine150c-control-model",
            by_file["tools/risky_run_b.py"]["dropped_critical"],
        )
        self.assertEqual(by_file["tests/bad_test.py"]["status"], "malformed")

        # Verify Markdown export.
        self.assertTrue(md_path.is_file())
        md_text = md_path.read_text(encoding="utf-8")
        self.assertIn("# Z50II `z9-capture-props` Config Drift Audit", md_text)
        self.assertIn("tools/risky_run_b.py", md_text)
        self.assertIn("partial_override_risk", md_text)
        self.assertIn("engine150c-control-model", md_text)
        self.assertIn("tests/bad_test.py", md_text)

    def test_audit_repo_clean_repo_exits_zero(self) -> None:
        tools_dir = self.root / "tools"
        tools_dir.mkdir()
        full_safe = cfg.merge_props(
            cfg.DEFAULT_Z63_Z9LAB_PROPS, "z63-miss-log=on"
        )
        (tools_dir / "clean.py").write_text(
            f'ARG = "{cfg.PROP_PREFIX}{full_safe}"\n',
            encoding="utf-8",
        )
        code, out, err = self.run_cli("--audit-repo", str(self.root))
        self.assertEqual(code, 0, err)
        self.assertIn("0 risk(s)", out)
        self.assertIn("1 ok", out)

    def test_custom_base_props_merge_and_validate_export(self) -> None:
        base = "engine150c-control-model=on;statistics-model=on;z63-sensor-vd=on"
        json_out = self.root / "validate.json"
        md_out = self.root / "validate.md"

        code, out, err = self.run_cli(
            "--base-props",
            base,
            "--merge",
            "--override",
            "z63-vd-statistics=off",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(
            out.strip(),
            cfg.PROP_PREFIX
            + "engine150c-control-model=on;statistics-model=on;z63-sensor-vd=on;z63-vd-statistics=off",
        )

        # Validating a partial string against custom base should flag dropped engine150c.
        code, _out, _err = self.run_cli(
            "--base-props",
            base,
            "--validate",
            "statistics-model=on",
            "--json-out",
            str(json_out),
            "--md-out",
            str(md_out),
        )
        self.assertEqual(code, 1)
        data = json.loads(json_out.read_text(encoding="utf-8"))
        self.assertFalse(data["valid"])
        self.assertEqual(
            data["dropped_critical"],
            ["engine150c-control-model", "z63-sensor-vd"],
        )
        self.assertIn("FAIL", md_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
