#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Comprehensive unittest suite for tools/release_bundle.py."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "tools"))

import release_bundle as rb  # noqa: E402


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
        code = rb.main(argv)
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


def _make_roadmap(milestones: list[dict]) -> dict:
    return {
        "schema": "z502-c103-roadmap/1",
        "project": {
            "name": "Nikon Z50II C1.03 QEMU",
            "code": "z502-c103-qemu",
            "target_camera": "Nikon Z50II",
            "target_firmware": "C1.03 (Ver.01.03.d0)",
            "qemu_base": "QEMU 10.2.4",
            "updated_at": "2026-12-25",
        },
        "milestones": milestones,
    }


class TestReleaseBundle(unittest.TestCase):
    def test_01_end_to_end_real_repo_bundle(self) -> None:
        """E2E against real project/roadmap.json and qemu/ patch stack."""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "bundle"
            code, out, err = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code, 0, msg=f"stderr={err}")
            self.assertIn("release_bundle: PASS", out)

            summary_json = out_dir / "summary.json"
            summary_md = out_dir / "summary.md"
            index_html = out_dir / "index.html"
            for p in (summary_json, summary_md, index_html):
                self.assertTrue(p.is_file(), msg=f"Missing {p.name}")
                self.assertGreater(p.stat().st_size, 0)

            data = json.loads(summary_json.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], rb.SCHEMA_VERSION)
            self.assertTrue(data["privacy"]["passed"])
            self.assertEqual(data["privacy"]["residual_path_leaks"], 0)
            self.assertGreater(data["patch_stack"]["patch_count"], 0)
            self.assertGreater(data["patch_stack"]["header_count"], 0)
            self.assertEqual(len(data["patch_stack"]["stack_sha256"]), 64)

            html_text = index_html.read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", html_text)
            self.assertIn("</html>", html_text)
            self.assertIn("Patch-Stack SHA-256 Inventory", html_text)

            md_text = summary_md.read_text(encoding="utf-8")
            self.assertIn("## Milestone Progress", md_text)
            self.assertIn("## Patch-Stack Integrity (SHA-256)", md_text)

    def test_02_zip_archive_contents_and_no_forbidden_extensions(self) -> None:
        """--zip emits a valid zip containing only sanitized files and zero forbidden extensions."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"
            smoke_json = tmp_path / "smoke.json"
            smoke_json.write_text(
                json.dumps({"verdict": "PASS", "exit_code": 0}),
                encoding="utf-8",
            )

            code, _out, err = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"smoke={smoke_json}",
                    "--out-dir",
                    str(out_dir),
                    "--zip",
                ]
            )
            self.assertEqual(code, 0, msg=f"stderr={err}")

            zip_path = out_dir / rb.ZIP_FILENAME
            self.assertTrue(zip_path.is_file())
            self.assertTrue(zipfile.is_zipfile(zip_path))

            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertEqual(
                    names,
                    {"summary.json", "summary.md", "index.html", "reports/smoke.json"},
                )
                for name in names:
                    self.assertFalse(
                        rb.is_forbidden_path(Path(name)),
                        msg=f"Forbidden extension in zip: {name}",
                    )
                archived_summary = json.loads(zf.read("summary.json").decode("utf-8"))
                self.assertEqual(archived_summary["reports"]["total"], 1)
                self.assertEqual(archived_summary["reports"]["overall_verdict"], "PASS")

    def test_03_multi_report_ingestion_and_verdicts(self) -> None:
        """Ingesting smoke, m4, m5, hud reports accurately reflects pass/fail in JSON/MD/HTML."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"

            smoke_p = tmp_path / "smoke.json"
            smoke_p.write_text(
                json.dumps(
                    {
                        "results": [
                            {"name": "tests/smoke_z502.py", "status": "PASS"},
                            {"name": "tests/sd_z502.py", "status": "PASS"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            m4_p = tmp_path / "m4.json"
            m4_p.write_text(
                json.dumps({"verdict": "M4_DOD_PASS", "M4_DOD_PASS": True}),
                encoding="utf-8",
            )
            m5_p = tmp_path / "m5.json"
            m5_p.write_text(
                json.dumps(
                    {
                        "verdict": "M5_DOD_FAIL",
                        "M5_DOD_PASS": False,
                        "passed_gates": 4,
                        "total_gates": 5,
                    }
                ),
                encoding="utf-8",
            )
            hud_p = tmp_path / "hud.json"
            hud_p.write_text(
                json.dumps({"pass": True, "summary": {"passed": 4, "total": 4}}),
                encoding="utf-8",
            )

            code, _out, err = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"smoke={smoke_p}",
                    "--report",
                    f"m4={m4_p}",
                    "--report",
                    f"m5={m5_p}",
                    "--report",
                    f"hud={hud_p}",
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code, 0, msg=f"stderr={err}")

            data = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
            reps = data["reports"]
            self.assertEqual(reps["total"], 4)
            self.assertEqual(reps["passed"], 3)
            self.assertEqual(reps["failed"], 1)
            self.assertEqual(reps["overall_verdict"], "FAIL")

            by_kind = {item["kind"]: item for item in reps["items"]}
            self.assertEqual(by_kind["smoke"]["verdict"], "PASS")
            self.assertEqual(by_kind["m4"]["verdict"], "PASS")
            self.assertEqual(by_kind["m5"]["verdict"], "FAIL")
            self.assertEqual(by_kind["hud"]["verdict"], "PASS")

            md_text = (out_dir / "summary.md").read_text(encoding="utf-8")
            self.assertIn("**[PASS]**", md_text)
            self.assertIn("**[FAIL]**", md_text)
            self.assertIn("`M4_DOD_PASS`", md_text)
            self.assertIn("`M5_DOD_FAIL`", md_text)

            html_text = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("badge-pass", html_text)
            self.assertIn("badge-fail", html_text)
            self.assertIn("M5_DOD_FAIL", html_text)

    def test_04_privacy_redaction_strips_windows_and_wsl_paths(self) -> None:
        """Strict privacy strips C:\\Users\\..., F:\\qwen3.8\\..., and /mnt/f/... before writing/zipping."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"
            leaky_report = tmp_path / "leaky.json"
            repo_subpath_win = str(REPO_ROOT / "tools" / "build.py")

            payload = {
                "verdict": "PASS",
                "host_user_path": r"C:\Users\secret\Desktop\firmware_notes.txt",
                "host_drive_path": r"F:\qwen3.8\private\dump.log",
                "wsl_path": "/mnt/f/qwen3.8/secret/run_output.json",
                "unix_home_path": "/home/alice/secrets/token.txt",
                "repo_path": repo_subpath_win,
                "message": r"Checked C:\Users\secret\a.txt and /mnt/f/qwen3.8/b.txt",
            }
            leaky_report.write_text(json.dumps(payload), encoding="utf-8")

            code, _out, err = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"smoke={leaky_report}",
                    "--out-dir",
                    str(out_dir),
                    "--zip",
                ]
            )
            self.assertEqual(code, 0, msg=f"stderr={err}")

            forbidden_substrings = [
                r"C:\Users\secret",
                r"F:\qwen3.8",
                "/mnt/f/qwen3.8",
                "/home/alice",
            ]
            for rel in ("summary.json", "summary.md", "index.html", "reports/smoke.json"):
                text = (out_dir / rel).read_text(encoding="utf-8")
                for secret in forbidden_substrings:
                    self.assertNotIn(secret, text, msg=f"Leak {secret!r} found in {rel}")

            redacted_rep = json.loads(
                (out_dir / "reports" / "smoke.json").read_text(encoding="utf-8")
            )
            self.assertEqual(redacted_rep["repo_path"], "<REPO_ROOT>/tools/build.py")
            self.assertEqual(redacted_rep["host_user_path"], "<REDACTED_PATH>")
            self.assertEqual(redacted_rep["host_drive_path"], "<REDACTED_PATH>")
            self.assertEqual(redacted_rep["wsl_path"], "<REDACTED_PATH>")

            summary_data = json.loads(
                (out_dir / "summary.json").read_text(encoding="utf-8")
            )
            self.assertGreaterEqual(summary_data["privacy"]["redactions_applied"], 5)
            self.assertEqual(summary_data["privacy"]["residual_path_leaks"], 0)

            with zipfile.ZipFile(out_dir / rb.ZIP_FILENAME, "r") as zf:
                for name in zf.namelist():
                    content = zf.read(name).decode("utf-8")
                    for secret in forbidden_substrings:
                        self.assertNotIn(
                            secret, content, msg=f"Leak {secret!r} found in zip:{name}"
                        )

    def test_05_strict_privacy_rejects_forbidden_binary_extensions(self) -> None:
        """Default --strict-privacy rejects .bi/.bin/.rom/.raw/.img/.qcow2/.zplugin with exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for ext in (".bi", ".bin", ".rom", ".raw", ".img", ".qcow2", ".zplugin"):
                fake_bin = tmp_path / f"firmware_dump{ext}"
                fake_bin.write_text('{"verdict": "PASS"}', encoding="utf-8")
                out_dir = tmp_path / f"out_{ext.lstrip('.')}"

                code, _out, err = _run_cli(
                    [
                        "--repo-root",
                        str(REPO_ROOT),
                        "--report",
                        f"bad={fake_bin}",
                        "--out-dir",
                        str(out_dir),
                    ]
                )
                self.assertEqual(
                    code,
                    1,
                    msg=f"Expected exit 1 for forbidden extension {ext}, got {code}",
                )
                self.assertIn("Strict privacy blocked", err)

    def test_06_milestone_progress_math_and_edge_cases(self) -> None:
        """Core vs optional progress calculation matches roadmap.json including 0/N and N/N edges."""
        # Verify real roadmap math directly
        real_roadmap = json.loads(
            (REPO_ROOT / "project" / "roadmap.json").read_text(encoding="utf-8")
        )
        expected_core_total = sum(
            len(m["tasks"])
            for m in real_roadmap["milestones"]
            if m.get("category", "core") == "core"
        )
        expected_core_done = sum(
            1
            for m in real_roadmap["milestones"]
            if m.get("category", "core") == "core"
            for t in m["tasks"]
            if t["status"] == "done"
        )
        expected_all_total = sum(len(m["tasks"]) for m in real_roadmap["milestones"])
        expected_all_done = sum(
            1
            for m in real_roadmap["milestones"]
            for t in m["tasks"]
            if t["status"] == "done"
        )

        computed = rb.load_and_compute_roadmap(
            REPO_ROOT / "project" / "roadmap.json", REPO_ROOT
        )
        self.assertEqual(computed["core"]["total"], expected_core_total)
        self.assertEqual(computed["core"]["done"], expected_core_done)
        self.assertEqual(
            computed["core"]["percent"],
            round(expected_core_done / expected_core_total * 100.0, 1),
        )
        self.assertEqual(computed["all"]["total"], expected_all_total)
        self.assertEqual(computed["all"]["done"], expected_all_done)
        self.assertEqual(
            computed["all"]["percent"],
            round(expected_all_done / expected_all_total * 100.0, 1),
        )

        # Edge cases: 0/N, N/N, and 0/0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zero_rm = tmp_path / "zero.json"
            zero_rm.write_text(
                json.dumps(
                    _make_roadmap(
                        [
                            {
                                "id": "M0",
                                "name": "Zero Core",
                                "category": "core",
                                "tasks": [
                                    {"id": "M0-1", "title": "t1", "status": "todo"},
                                    {"id": "M0-2", "title": "t2", "status": "blocked"},
                                ],
                            },
                            {
                                "id": "M6",
                                "name": "Empty Opt",
                                "category": "optional",
                                "tasks": [],
                            },
                        ]
                    )
                ),
                encoding="utf-8",
            )
            res_zero = rb.load_and_compute_roadmap(zero_rm, tmp_path)
            self.assertEqual(res_zero["core"]["percent"], 0.0)
            self.assertEqual(res_zero["optional"]["percent"], 0.0)
            self.assertEqual(res_zero["all"]["percent"], 0.0)
            self.assertEqual(res_zero["current_milestone"], "M0")

            full_rm = tmp_path / "full.json"
            full_rm.write_text(
                json.dumps(
                    _make_roadmap(
                        [
                            {
                                "id": "M0",
                                "name": "Done Core",
                                "category": "core",
                                "tasks": [
                                    {"id": "M0-1", "title": "t1", "status": "done"},
                                    {"id": "M0-2", "title": "t2", "status": "done"},
                                ],
                            },
                            {
                                "id": "M6",
                                "name": "Done Opt",
                                "category": "optional",
                                "tasks": [
                                    {"id": "M6-1", "title": "t3", "status": "done"},
                                ],
                            },
                        ]
                    )
                ),
                encoding="utf-8",
            )
            res_full = rb.load_and_compute_roadmap(full_rm, tmp_path)
            self.assertEqual(res_full["core"]["percent"], 100.0)
            self.assertEqual(res_full["optional"]["percent"], 100.0)
            self.assertEqual(res_full["all"]["percent"], 100.0)
            self.assertEqual(res_full["current_milestone"], "ALL_DONE")

    def test_07_patch_stack_sha256_inventory_and_change_detection(self) -> None:
        """SHA-256 inventory hashes .patch and nikon-z502-*.h accurately and detects edits."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "qemu" / "hw" / "arm").mkdir(parents=True)
            patch_file = repo / "qemu" / "z502-demo.patch"
            header_file = repo / "qemu" / "hw" / "arm" / "nikon-z502-demo.h"
            unrelated = repo / "qemu" / "hw" / "arm" / "other-board.h"

            patch_file.write_bytes(b"diff --git a/x b/x\n+hello\n")
            header_file.write_bytes(b"#pragma once\n#define DEMO 1\n")
            unrelated.write_bytes(b"// ignored\n")

            inv1 = rb.collect_patch_stack(repo)
            self.assertEqual(inv1["patch_count"], 1)
            self.assertEqual(inv1["header_count"], 1)
            self.assertEqual(inv1["total_files"], 2)

            by_path1 = {f["path"]: f for f in inv1["files"]}
            self.assertEqual(
                by_path1["qemu/z502-demo.patch"]["sha256"],
                hashlib.sha256(patch_file.read_bytes()).hexdigest(),
            )
            self.assertEqual(
                by_path1["qemu/hw/arm/nikon-z502-demo.h"]["sha256"],
                hashlib.sha256(header_file.read_bytes()).hexdigest(),
            )

            # Mutate patch file by 1 byte -> sha256 and stack_sha256 must change
            patch_file.write_bytes(b"diff --git a/x b/x\n+hellO\n")
            inv2 = rb.collect_patch_stack(repo)
            by_path2 = {f["path"]: f for f in inv2["files"]}
            self.assertNotEqual(
                by_path1["qemu/z502-demo.patch"]["sha256"],
                by_path2["qemu/z502-demo.patch"]["sha256"],
            )
            self.assertNotEqual(inv1["stack_sha256"], inv2["stack_sha256"])

            # Mutate header file -> sha256 and stack_sha256 must change again
            header_file.write_bytes(b"#pragma once\n#define DEMO 2\n")
            inv3 = rb.collect_patch_stack(repo)
            self.assertNotEqual(inv2["stack_sha256"], inv3["stack_sha256"])

    def test_08_missing_or_corrupt_roadmap_exits_1(self) -> None:
        """Missing, unreadable, or corrupt --roadmap exits 1 cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"

            # Missing roadmap
            code_missing, _out, err_missing = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--roadmap",
                    str(tmp_path / "does_not_exist.json"),
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code_missing, 1)
            self.assertIn("ERROR", err_missing)

            # Invalid JSON syntax
            bad_json = tmp_path / "corrupt.json"
            bad_json.write_text("{not valid json", encoding="utf-8")
            code_bad, _out, err_bad = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--roadmap",
                    str(bad_json),
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code_bad, 1)
            self.assertIn("ERROR", err_bad)

            # Missing milestones list
            no_ms = tmp_path / "no_ms.json"
            no_ms.write_text(json.dumps({"project": {"name": "X"}}), encoding="utf-8")
            code_no_ms, _out, err_no_ms = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--roadmap",
                    str(no_ms),
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code_no_ms, 1)
            self.assertIn("milestones", err_no_ms)

    def test_09_malformed_report_syntax_and_invalid_json_exits_1(self) -> None:
        """Malformed --report syntax (missing '=') or invalid JSON exits 1 cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"

            for bad_spec in ("smoke_no_equals", "=only_path.json", "smoke="):
                code, _out, err = _run_cli(
                    [
                        "--repo-root",
                        str(REPO_ROOT),
                        "--report",
                        bad_spec,
                        "--out-dir",
                        str(out_dir),
                    ]
                )
                self.assertEqual(code, 1, msg=f"Expected exit 1 for {bad_spec!r}")
                self.assertIn("Malformed --report", err)

            # Invalid JSON inside report
            bad_rep = tmp_path / "broken.json"
            bad_rep.write_text("[broken json", encoding="utf-8")
            code_json, _out, err_json = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"smoke={bad_rep}",
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code_json, 1)
            self.assertIn("Invalid JSON", err_json)

            # Missing report file
            code_miss, _out, err_miss = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"smoke={tmp_path / 'missing.json'}",
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code_miss, 1)
            self.assertIn("not found", err_miss)

    def test_10_idempotent_rerun_overwrites_cleanly(self) -> None:
        """Rerunning into the same --out-dir overwrites cleanly and removes stale report files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"
            rep1 = tmp_path / "r1.json"
            rep2 = tmp_path / "r2.json"
            rep1.write_text(json.dumps({"verdict": "PASS"}), encoding="utf-8")
            rep2.write_text(json.dumps({"verdict": "FAIL"}), encoding="utf-8")

            code1, _out1, err1 = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"first={rep1}",
                    "--out-dir",
                    str(out_dir),
                    "--zip",
                ]
            )
            self.assertEqual(code1, 0, msg=f"stderr={err1}")
            self.assertTrue((out_dir / "reports" / "first.json").is_file())

            # Second run with different report into the exact same --out-dir
            code2, _out2, err2 = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"second={rep2}",
                    "--out-dir",
                    str(out_dir),
                    "--zip",
                ]
            )
            self.assertEqual(code2, 0, msg=f"stderr={err2}")
            self.assertFalse((out_dir / "reports" / "first.json").exists())
            self.assertTrue((out_dir / "reports" / "second.json").is_file())

            summary2 = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary2["reports"]["total"], 1)
            self.assertEqual(summary2["reports"]["items"][0]["kind"], "second")
            self.assertEqual(summary2["reports"]["overall_verdict"], "FAIL")

            with zipfile.ZipFile(out_dir / rb.ZIP_FILENAME, "r") as zf:
                self.assertEqual(
                    set(zf.namelist()),
                    {"summary.json", "summary.md", "index.html", "reports/second.json"},
                )

    def test_11_html_escaping_and_zero_external_deps(self) -> None:
        """Generated HTML escapes untrusted markup and has zero external script/link dependencies."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "bundle"
            xss_rep = tmp_path / "xss.json"
            xss_rep.write_text(
                json.dumps(
                    {
                        "verdict": "PASS",
                        "message": "<script>alert('xss')</script>",
                    }
                ),
                encoding="utf-8",
            )
            code, _out, err = _run_cli(
                [
                    "--repo-root",
                    str(REPO_ROOT),
                    "--report",
                    f"xss={xss_rep}",
                    "--out-dir",
                    str(out_dir),
                ]
            )
            self.assertEqual(code, 0, msg=f"stderr={err}")
            html_text = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>alert('xss')</script>", html_text)
            self.assertIn("&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;", html_text)
            self.assertNotIn("http://", html_text)
            self.assertNotIn("https://", html_text)


if __name__ == "__main__":
    unittest.main()
