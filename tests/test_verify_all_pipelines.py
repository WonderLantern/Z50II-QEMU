#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end integration tests for tools/verify_all_pipelines.py (M5-4b).

Runs the real chained dry-run pipeline (m4_e2e_verify + m5_v11_full_verify +
parse_z63log -> release_bundle --zip --strict-privacy) inside isolated
tempfile.TemporaryDirectory() sandboxes with zero committed binaries.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
SCRIPT_PATH = TOOLS_DIR / "verify_all_pipelines.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import verify_all_pipelines as vap


_FORBIDDEN_PATH_PATTERNS = (
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"C:\\Users\\", re.IGNORECASE),
    re.compile(r"C:/Users/", re.IGNORECASE),
    re.compile(r"F:\\qwen3\.8\\", re.IGNORECASE),
    re.compile(r"F:/qwen3\.8/", re.IGNORECASE),
    re.compile(r"/mnt/f/", re.IGNORECASE),
)


class TestVerifyAllPipelines(unittest.TestCase):
    """Comprehensive E2E integration suite for the cross-pipeline contract verifier."""

    def _run_cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--repo-root", str(REPO_ROOT), *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )

    def test_01_full_chained_pipeline_passes_end_to_end(self) -> None:
        """Full chained execution passes (exit 0) with valid JSON + Markdown reports."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            json_out = tmp_dir / "contract.json"
            md_out = tmp_dir / "contract.md"

            proc = self._run_cli(
                [
                    "--json-out",
                    str(json_out),
                    "--md-out",
                    str(md_out),
                ]
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Expected exit 0, got {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            self.assertTrue(json_out.is_file(), "JSON contract report was not written")
            self.assertTrue(md_out.is_file(), "Markdown contract report was not written")

            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["schema"], vap.SCHEMA_VERSION)
            self.assertTrue(report["pass"])
            self.assertEqual(report["verdict"], "PIPELINE_CONTRACT_PASS")
            self.assertEqual(report["errors"], [])

            for stage_name in (
                "m4_e2e_verify",
                "m5_v11_full_verify",
                "parse_z63log",
                "release_bundle",
            ):
                stage = report["stages"][stage_name]
                self.assertEqual(stage["returncode"], 0, f"{stage_name} non-zero exit")
                self.assertTrue(stage["contract_ok"], f"{stage_name} contract failed: {stage['errors']}")

            for check_name, check in report["checks"].items():
                self.assertTrue(check["ok"], f"Check {check_name} failed: {check['errors']}")

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("PIPELINE_CONTRACT_PASS", md_text)
            self.assertIn("m4_e2e_verify", md_text)
            self.assertIn("m5_v11_full_verify", md_text)
            self.assertIn("parse_z63log", md_text)
            self.assertIn("release_bundle", md_text)

    def test_02_bundle_privacy_zero_host_paths(self) -> None:
        """Bundle summary.json, summary.md, index.html, and zip entries leak zero host paths."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_dir = tmp_dir / "artifacts"
            leaky_report = tmp_dir / "leaky_pass.json"
            leaky_report.write_text(
                json.dumps(
                    {
                        "verdict": "PASS",
                        "pass": True,
                        "message": (
                            r"host paths C:\Users\alice\doc.txt "
                            r"F:\qwen3.8\nikonea\z502-c103-qemu\README.md "
                            r"/mnt/f/qwen3.8/secret.txt"
                        ),
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

            report = vap.run_all_pipelines(
                repo_root=REPO_ROOT,
                out_dir=out_dir,
                keep_artifacts=True,
                extra_reports=[f"privacy_probe={leaky_report}"],
            )
            self.assertTrue(report["pass"], f"Unexpected failures: {report['errors']}")
            self.assertTrue(report["checks"]["privacy_zero_leaks"]["ok"])

            bundle_dir = out_dir / "bundle"
            summary_json = bundle_dir / "summary.json"
            summary_md = bundle_dir / "summary.md"
            index_html = bundle_dir / "index.html"
            zip_path = bundle_dir / vap.ZIP_FILENAME

            for artifact in (summary_json, summary_md, index_html):
                self.assertTrue(artifact.is_file(), f"Missing {artifact.name}")
                content = artifact.read_text(encoding="utf-8")
                self.assertEqual(vap.find_host_path_leaks(content), [], f"Leak in {artifact.name}")
                for pat in _FORBIDDEN_PATH_PATTERNS:
                    self.assertIsNone(
                        pat.search(content),
                        f"Forbidden host path pattern {pat.pattern!r} matched in {artifact.name}",
                    )

            self.assertTrue(zip_path.is_file(), "Missing bundle zip")
            with zipfile.ZipFile(zip_path, "r") as zf:
                self.assertIsNone(zf.testzip())
                for name in zf.namelist():
                    for pat in _FORBIDDEN_PATH_PATTERNS:
                        self.assertIsNone(pat.search(name), f"Host path in zip entry name: {name}")
                    body = zf.read(name).decode("utf-8", errors="replace")
                    self.assertEqual(vap.find_host_path_leaks(body), [], f"Leak in zip member {name}")
                    for pat in _FORBIDDEN_PATH_PATTERNS:
                        self.assertIsNone(
                            pat.search(body),
                            f"Forbidden host path pattern {pat.pattern!r} matched in zip member {name}",
                        )

    def test_03_verdict_propagation_across_bundle_outputs(self) -> None:
        """All ingested report names and PASS verdicts propagate into summary.json/md/html."""
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "artifacts"
            report = vap.run_all_pipelines(
                repo_root=REPO_ROOT,
                out_dir=out_dir,
                keep_artifacts=True,
            )
            self.assertTrue(report["pass"], f"Pipeline failed: {report['errors']}")
            self.assertTrue(report["checks"]["verdict_propagation"]["ok"])

            bundle_dir = out_dir / "bundle"
            summary_data = json.loads((bundle_dir / "summary.json").read_text(encoding="utf-8"))
            summary_md = (bundle_dir / "summary.md").read_text(encoding="utf-8")
            index_html = (bundle_dir / "index.html").read_text(encoding="utf-8")

            reps = summary_data["reports"]
            self.assertEqual(reps["total"], 3)
            self.assertEqual(reps["failed"], 0)
            by_kind = {item["kind"]: item for item in reps["items"]}
            self.assertEqual(set(by_kind.keys()), {"m4", "m5", "z63log"})
            self.assertEqual(by_kind["m4"]["verdict"], "PASS")
            self.assertEqual(by_kind["m4"]["raw_verdict"], "M4_DOD_PASS")
            self.assertEqual(by_kind["m5"]["verdict"], "PASS")
            self.assertEqual(by_kind["m5"]["raw_verdict"], "M5_DOD_PASS")
            self.assertIn(by_kind["z63log"]["verdict"], ("PASS", "UNKNOWN"))

            for kind in ("m4", "m5", "z63log"):
                self.assertIn(kind, summary_md)
                self.assertIn(kind, index_html)
            for token in ("PASS", "M4_DOD_PASS", "M5_DOD_PASS"):
                self.assertIn(token, summary_md)
                self.assertIn(token, index_html)

            bundled_z63 = json.loads(
                (bundle_dir / by_kind["z63log"]["bundle_file"]).read_text(encoding="utf-8")
            )
            self.assertEqual(bundled_z63["summary"]["anomaly_count"], 0)
            self.assertTrue(
                any(
                    e.get("folded") is True and e.get("count", 0) >= 100
                    for e in bundled_z63["timeline"]
                )
            )

    def test_04_negative_failing_synthetic_report_exits_1(self) -> None:
        """Injecting a failing synthetic report causes contract failure and exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            failing_report = tmp_dir / "failing_smoke.json"
            failing_report.write_text(
                json.dumps(
                    {
                        "schema": "synthetic-smoke/1",
                        "verdict": "FAIL",
                        "pass": False,
                        "message": "injected failure for negative contract test",
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            json_out = tmp_dir / "contract_fail.json"

            proc = self._run_cli(
                [
                    "--extra-report",
                    f"injected_fail={failing_report}",
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(
                proc.returncode,
                1,
                f"Expected exit 1 on injected FAIL report, got {proc.returncode}",
            )
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["pass"])
            self.assertEqual(report["verdict"], "PIPELINE_CONTRACT_FAIL")
            self.assertFalse(report["checks"]["verdict_propagation"]["ok"])
            self.assertTrue(
                any("FAIL" in err or "failed=" in err for err in report["checks"]["verdict_propagation"]["errors"]),
                f"Expected verdict failure diagnostic, got: {report['checks']['verdict_propagation']['errors']}",
            )

    def test_05_negative_unmodelled_z63log_exits_1(self) -> None:
        """Injecting an UNMODELLED line causes parse_z63log --fail-on-anomaly to fail (exit 1)."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            json_out = tmp_dir / "unmodelled_fail.json"

            proc = self._run_cli(
                [
                    "--z63log-extra-line",
                    "[0.950000] UNMODELLED mmio write addr=0x20004000 val=0x1",
                    "--json-out",
                    str(json_out),
                ]
            )
            self.assertEqual(
                proc.returncode,
                1,
                f"Expected exit 1 on UNMODELLED anomaly, got {proc.returncode}",
            )
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertFalse(report["pass"])
            self.assertEqual(report["verdict"], "PIPELINE_CONTRACT_FAIL")
            z63_stage = report["stages"]["parse_z63log"]
            self.assertEqual(z63_stage["returncode"], 1)
            self.assertFalse(z63_stage["ok"])
            self.assertGreaterEqual(int(z63_stage["anomaly_count"] or 0), 1)

    def test_06_keep_artifacts_vs_default_cleanup(self) -> None:
        """--keep-artifacts preserves generated bundle files while default cleans temp files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            default_out = tmp_dir / "default_out"
            kept_out = tmp_dir / "kept_out"

            # Default run: must NOT leave generated bundle artifacts in default_out
            default_report = vap.run_all_pipelines(
                repo_root=REPO_ROOT,
                out_dir=default_out,
                keep_artifacts=False,
            )
            self.assertTrue(default_report["pass"], f"Default run failed: {default_report['errors']}")
            self.assertFalse(default_report["keep_artifacts"])
            self.assertIsNone(default_report["artifacts_dir"])
            self.assertIsNone(default_report["bundle_dir"])
            self.assertFalse(default_out.exists(), "Default run should not leave working files in --out-dir")

            # --keep-artifacts run: must preserve bundle + reports + zip under kept_out
            kept_report = vap.run_all_pipelines(
                repo_root=REPO_ROOT,
                out_dir=kept_out,
                keep_artifacts=True,
            )
            self.assertTrue(kept_report["pass"], f"--keep-artifacts run failed: {kept_report['errors']}")
            self.assertTrue(kept_report["keep_artifacts"])
            self.assertEqual(Path(kept_report["artifacts_dir"]).resolve(), kept_out.resolve())

            expected_files = (
                kept_out / "reports" / "m4_e2e.json",
                kept_out / "reports" / "m5_v11.json",
                kept_out / "reports" / "z63log.json",
                kept_out / "synthetic_z63.log",
                kept_out / "bundle" / "summary.json",
                kept_out / "bundle" / "summary.md",
                kept_out / "bundle" / "index.html",
                kept_out / "bundle" / vap.ZIP_FILENAME,
            )
            for path in expected_files:
                self.assertTrue(path.is_file(), f"Expected preserved artifact missing: {path}")


if __name__ == "__main__":
    unittest.main()
