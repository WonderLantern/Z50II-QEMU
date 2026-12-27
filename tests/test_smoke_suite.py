# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained tests for the smoke suite command line and reporting."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_smoke_suite  # noqa: E402

QUICK = [
    "smoke_z502.py", "sd_z502.py", "sensor_z502.py", "tenc_z502.py",
    "reset_z502.py", "still_z502.py",
]
FULL = [
    "inputs_z502.py", "touch_eye_z502.py", "battery_z502.py",
    "mode_dial_z502.py", "m5_hud_z502.py", "m2_menu_regression.py",
    "m3_lens_sd_lv.py", "webui_z502_e2e.py", "shutdown_z502.py",
]
FULL_EXTRA_TAGS = {
    "m5_hud_z502.py": "m5",
    "shutdown_z502.py": "m4",
}
OPTIONAL_V18 = "tests/m5_v18_hud_live.py"


class SmokeSuiteTests(unittest.TestCase):
    def invoke(self, *args):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = run_smoke_suite.main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    @patch("run_smoke_suite.subprocess.run")
    def test_list_names_tags_and_files(self, run):
        code, stdout, _ = self.invoke("--list")
        self.assertEqual(code, 0)
        expected = {"tools/check_project.py": "host-only,host"}
        expected.update({
            path.relative_to(ROOT).as_posix(): "host-only,host"
            for path in (ROOT / "tests").glob("test_*.py")
        })
        expected.update({f"tests/{file}": "wsl-quick,wsl-full,wsl" for file in QUICK})
        expected.update({
            f"tests/{file}": (
                f"wsl-full,wsl,{FULL_EXTRA_TAGS[file]}"
                if file in FULL_EXTRA_TAGS
                else "wsl-full,wsl"
            )
            for file in FULL
        })
        expected[OPTIONAL_V18] = "wsl,m5,optional"
        entries = [line.split("\t") for line in stdout.splitlines()]
        listed = dict(entries)
        self.assertEqual(len(entries), len(expected))
        self.assertEqual(listed, expected)
        for host_test in ("tests/test_zplugin_to_patchmap.py", "tests/test_docs_links.py"):
            self.assertEqual(listed.get(host_test), "host-only,host")
        self.assertEqual(listed.get("tests/mode_dial_z502.py"), "wsl-full,wsl")
        self.assertEqual(listed.get("tests/shutdown_z502.py"), "wsl-full,wsl,m4")
        self.assertEqual(listed.get("tests/m5_hud_z502.py"), "wsl-full,wsl,m5")
        self.assertEqual(listed.get(OPTIONAL_V18), "wsl,m5,optional")
        for filename, _ in entries:
            self.assertTrue((ROOT / filename).is_file(), filename)
        run.assert_not_called()

    @patch("run_smoke_suite.subprocess.run")
    def test_list_with_tag_filter_and_unknown_tag(self, run):
        code, stdout, _ = self.invoke("--list", "--tag", "m4")
        self.assertEqual(code, 0)
        m4_names = [line.split("\t")[0] for line in stdout.splitlines()]
        self.assertEqual(m4_names, ["tests/shutdown_z502.py"])

        code, stdout, _ = self.invoke("--list", "--tag", "m5")
        self.assertEqual(code, 0)
        names = [line.split("\t")[0] for line in stdout.splitlines()]
        self.assertEqual(names, ["tests/m5_hud_z502.py", OPTIONAL_V18])

        code, stdout, _ = self.invoke("--list", "--tag", "wsl")
        self.assertEqual(code, 0)
        wsl_names = [line.split("\t")[0] for line in stdout.splitlines()]
        self.assertEqual(wsl_names, [f"tests/{file}" for file in QUICK + FULL])
        self.assertNotIn(OPTIONAL_V18, wsl_names)

        code, stdout, _ = self.invoke("--list", "--tag", "wsl", "--include-optional")
        self.assertEqual(code, 0)
        wsl_opt_names = [line.split("\t")[0] for line in stdout.splitlines()]
        self.assertIn(OPTIONAL_V18, wsl_opt_names)

        code, stdout, _ = self.invoke("--list", "--tag", "host", "--tag", "m5")
        self.assertEqual(code, 0)
        combined = [line.split("\t")[0] for line in stdout.splitlines()]
        self.assertIn("tools/check_project.py", combined)
        self.assertIn("tests/m5_hud_z502.py", combined)
        self.assertIn(OPTIONAL_V18, combined)

        for argv in (("--tag", "does-not-exist"), ("--list", "--tag", "does-not-exist")):
            with self.subTest(argv=argv):
                code, _, stderr = self.invoke(*argv)
                self.assertNotEqual(code, 0)
                self.assertIn("does-not-exist", stderr)
                self.assertIn("Available tags:", stderr)
        run.assert_not_called()

    @patch("run_smoke_suite.subprocess.run")
    def test_dry_run_wsl_plans_and_reports(self, run):
        prefix = ["wsl.exe", "--exec", "python3"] if os.name == "nt" else ["python3"]
        with tempfile.TemporaryDirectory() as directory:
            for mode, files in (("wsl-quick", QUICK), ("wsl-full", QUICK + FULL)):
                with self.subTest(mode=mode):
                    json_path = Path(directory) / mode / "results.json"
                    md_path = json_path.with_suffix(".md")
                    code, stdout, _ = self.invoke(
                        f"--{mode}", "--dry-run", "--json-out", str(json_path),
                        "--md-out", str(md_path),
                    )
                    self.assertEqual(code, 0)
                    self.assertIn("[DRY-RUN]", stdout)
                    self.assertIn("--count", stdout)
                    report = json.loads(json_path.read_text(encoding="utf-8"))
                    self.assertEqual(report["mode"], mode)
                    self.assertEqual(report["status"], "dry-run")
                    timestamp = datetime.fromisoformat(report["started_at"])
                    self.assertIsNotNone(timestamp.tzinfo)
                    suite_names = [row["name"] for row in report["suites"]]
                    self.assertEqual(
                        suite_names,
                        [f"tests/{filename}" for filename in files],
                    )
                    self.assertNotIn(OPTIONAL_V18, suite_names)
                    if mode == "wsl-full":
                        self.assertIn("tests/mode_dial_z502.py", suite_names)
                        self.assertIn("tests/shutdown_z502.py", suite_names)
                        self.assertIn("tests/m5_hud_z502.py", suite_names)
                    for index, row in enumerate(report["suites"]):
                        args = ["--count"] if index == 0 else []
                        self.assertEqual(row["command"], [*prefix, row["name"], *args])
                        self.assertEqual(row["status"], "dry-run")
                        self.assertIsNone(row["exit_code"])
                        self.assertEqual(row["duration_s"], 0)
                    markdown = md_path.read_text(encoding="utf-8")
                    self.assertIn("| Suite | Exit code | Duration (s) | Status |", markdown)
                    self.assertIn("| tests/smoke_z502.py | — | 0.000 | dry-run |", markdown)
                    if mode == "wsl-full":
                        self.assertIn("| tests/mode_dial_z502.py | — | 0.000 | dry-run |", markdown)
                        self.assertIn("| tests/shutdown_z502.py | — | 0.000 | dry-run |", markdown)
                        self.assertIn("| tests/m5_hud_z502.py | — | 0.000 | dry-run |", markdown)

            m4_json = Path(directory) / "m4-tag" / "results.json"
            m4_md = m4_json.with_suffix(".md")
            code, _, _ = self.invoke(
                "--tag", "m4", "--dry-run",
                "--json-out", str(m4_json), "--md-out", str(m4_md),
            )
            self.assertEqual(code, 0)
            m4_report = json.loads(m4_json.read_text(encoding="utf-8"))
            self.assertEqual(m4_report["tags"], ["m4"])
            self.assertEqual(
                [(row["name"], row["status"]) for row in m4_report["suites"]],
                [("tests/shutdown_z502.py", "dry-run")],
            )
            self.assertEqual(
                m4_report["suites"][0]["command"],
                [*prefix, "tests/shutdown_z502.py"],
            )
        run.assert_not_called()

    @patch("run_smoke_suite.subprocess.run")
    def test_tag_m5_and_optional_v18_env_handling(self, run):
        prefix = ["wsl.exe", "--exec", "python3"] if os.name == "nt" else ["python3"]
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in (run_smoke_suite.V18_ZPLUGIN_ENV, run_smoke_suite.V18_OVERLAY_EG_ENV)
        }
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, clean_env, clear=True):
                json_path = Path(directory) / "m5-no-env.json"
                md_path = json_path.with_suffix(".md")
                code, stdout, _ = self.invoke(
                    "--tag", "m5", "--dry-run",
                    "--json-out", str(json_path), "--md-out", str(md_path),
                )
                self.assertEqual(code, 0)
                self.assertIn("[DRY-RUN][SKIPPED]", stdout)
                report = json.loads(json_path.read_text(encoding="utf-8"))
                self.assertEqual(report["tags"], ["m5"])
                self.assertEqual(
                    [(row["name"], row["status"]) for row in report["suites"]],
                    [("tests/m5_hud_z502.py", "dry-run"), (OPTIONAL_V18, "skipped")],
                )
                self.assertIn(run_smoke_suite.V18_ZPLUGIN_ENV, report["suites"][1]["error"])

                run.return_value = subprocess.CompletedProcess([], 0)
                json_run = Path(directory) / "m5-run-no-env.json"
                md_run = json_run.with_suffix(".md")
                code, stdout, _ = self.invoke(
                    "--tag", "m5",
                    "--json-out", str(json_run), "--md-out", str(md_run),
                )
                self.assertEqual(code, 0)
                self.assertIn("[SKIPPED]", stdout)
                self.assertIn("1 skipped", stdout)
                run.assert_called_once()
                self.assertEqual(
                    run.call_args.args[0],
                    (*prefix, "tests/m5_hud_z502.py"),
                )
                run.reset_mock()

            with patch.dict(
                os.environ,
                {**clean_env, run_smoke_suite.V18_ZPLUGIN_ENV: "/tmp/demo.zplugin"},
                clear=True,
            ):
                json_path = Path(directory) / "m5-zplugin.json"
                md_path = json_path.with_suffix(".md")
                code, _, _ = self.invoke(
                    "--tag", "m5", "--dry-run",
                    "--json-out", str(json_path), "--md-out", str(md_path),
                )
                self.assertEqual(code, 0)
                report = json.loads(json_path.read_text(encoding="utf-8"))
                v18_row = report["suites"][1]
                self.assertEqual(v18_row["name"], OPTIONAL_V18)
                self.assertEqual(v18_row["status"], "dry-run")
                self.assertEqual(
                    v18_row["command"],
                    [*prefix, OPTIONAL_V18, "--zplugin", "/tmp/demo.zplugin"],
                )

            with patch.dict(
                os.environ,
                {**clean_env, run_smoke_suite.V18_OVERLAY_EG_ENV: "/tmp/eg.bi"},
                clear=True,
            ):
                json_path = Path(directory) / "wsl-full-opt.json"
                md_path = json_path.with_suffix(".md")
                code, _, _ = self.invoke(
                    "--wsl-full", "--include-optional", "--dry-run",
                    "--json-out", str(json_path), "--md-out", str(md_path),
                )
                self.assertEqual(code, 0)
                report = json.loads(json_path.read_text(encoding="utf-8"))
                v18_row = report["suites"][-1]
                self.assertEqual(v18_row["name"], OPTIONAL_V18)
                self.assertEqual(v18_row["status"], "dry-run")
                self.assertEqual(
                    v18_row["command"],
                    [*prefix, OPTIONAL_V18, "--overlay-eg", "/tmp/eg.bi"],
                )
        run.assert_not_called()

    @patch("run_smoke_suite.subprocess.run")
    def test_host_aggregation_and_default_report_paths(self, run):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tests = root / "tests"
            tests.mkdir()
            for filename in ("test_a.py", "test_b.py", "test_c.py"):
                (tests / filename).touch()

            for returncode in (0, 7):
                with self.subTest(returncode=returncode), patch.object(run_smoke_suite, "ROOT", root):
                    exits = [0, returncode, 0, 0]
                    run.reset_mock()
                    run.side_effect = [
                        subprocess.CompletedProcess([], exit_code) for exit_code in exits
                    ]
                    json_path = root / "custom" / f"report-{returncode}.json"
                    code, _, _ = self.invoke("--host-only", "--json-out", str(json_path))
                    self.assertEqual(code, int(bool(returncode)))
                    report = json.loads(json_path.read_text(encoding="utf-8"))
                    status = "fail" if returncode else "pass"
                    self.assertEqual(report["status"], status)
                    self.assertEqual([row["exit_code"] for row in report["suites"]], exits)
                    self.assertEqual(
                        [row["status"] for row in report["suites"]], ["pass", status, "pass", "pass"]
                    )
                    self.assertTrue(all(row["duration_s"] >= 0 for row in report["suites"]))
                    self.assertEqual(run.call_count, len(exits))
                    self.assertEqual(
                        run.call_args_list[0].args[0],
                        (sys.executable, "tools/check_project.py", "--skip-tests"),
                    )
                    self.assertEqual(
                        run.call_args_list[-1].args[0],
                        (sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_c.py"),
                    )
                    self.assertTrue(all(call.kwargs["cwd"] == root for call in run.call_args_list))
            default_reports = list((root / ".local" / "reports").glob("smoke-host-only-*.md"))
            self.assertEqual(len(default_reports), 2)
            self.assertTrue(any(
                "| tests/test_a.py | 7 |" in path.read_text(encoding="utf-8")
                for path in default_reports
            ))

    @patch("run_smoke_suite.subprocess.run", side_effect=FileNotFoundError("missing launcher"))
    def test_launch_error_reports_failure(self, run):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(run_smoke_suite, "ROOT", root):
                code, _, _ = self.invoke()
            self.assertEqual(code, 1)
            json_path, = (root / ".local" / "reports").glob("smoke-host-only-*.json")
            row, = json.loads(json_path.read_text(encoding="utf-8"))["suites"]
            self.assertEqual(row["status"], "fail")
            self.assertIsNone(row["exit_code"])
            self.assertEqual(row["error"], "missing launcher")
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
