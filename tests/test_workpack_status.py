#!/usr/bin/env python3
"""Self-contained unit tests for tools/workpack_status.py."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import workpack_status as ws


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_synthetic_repo(
    root: Path,
    *,
    with_privacy_leak: bool = False,
    with_roadmap: bool = True,
) -> Path:
    """Create a self-contained synthetic repository tree under ``root``."""
    # Workpacks + deliverable receipts across M0, M4, M6
    _write_text(root / "workpacks" / "M0-6-deepseek.md", "# M0-6\nline 2\nline 3\n")
    _write_text(root / "workpacks" / "M0-6-deepseek-deliverable.md", "# M0-6 deliverable\nok\n")
    _write_text(root / "workpacks" / "M4-5q-deepseek.md", "# M4-5q\nline 2\n")
    _write_text(root / "workpacks" / "M4-5q-deepseek-deliverable.md", "# M4-5q deliverable\n")
    _write_text(root / "workpacks" / "M4-5r-chatgpt.md", "# M4-5r\nunmatched workpack\n")
    _write_text(root / "workpacks" / "M6-3b-gemini.md", "# M6-3b\nline 2\nline 3\nline 4\n")

    # Evidence docs
    _write_text(
        root / "docs" / "evidence" / "M0-6-coldboot.md",
        "# M0-6 Evidence\nCold boot passed.\nRef: https://example.com/home/docs\n",
    )
    ev_m4_lines = "# M4-5q Evidence\nEvent setters verified.\n"
    if with_privacy_leak:
        ev_m4_lines += "Leak 1: C:\\Users\\alice\\secret\\dump.bin\n"
        ev_m4_lines += "Leak 2: /home/alice/z502/build.log\n"
    _write_text(root / "docs" / "evidence" / "M4-5q-event-setters.md", ev_m4_lines)
    _write_text(
        root / "docs" / "evidence" / "M1-1b-runtime-wires.md",
        "# Orphan evidence\nNo matching workpack.\n",
    )

    if with_roadmap:
        roadmap = {
            "schema": "z502-c103-roadmap/1",
            "project": {"name": "Synthetic Z50II", "updated_at": "2026-12-25"},
            "milestones": [
                {
                    "id": "M0",
                    "name": "Prep",
                    "category": "core",
                    "tasks": [
                        {"id": "M0-1", "status": "done"},
                        {"id": "M0-2", "status": "done"},
                    ],
                },
                {
                    "id": "M4",
                    "name": "Capture",
                    "category": "core",
                    "tasks": [
                        {"id": "M4-1", "status": "done"},
                        {"id": "M4-2", "status": "in_progress"},
                    ],
                },
                {
                    "id": "M6",
                    "name": "WebUI",
                    "category": "optional",
                    "tasks": [
                        {"id": "M6-1", "status": "done"},
                        {"id": "M6-2", "status": "todo"},
                    ],
                },
            ],
        }
        _write_text(root / "project" / "roadmap.json", json.dumps(roadmap, indent=2))

    return root


class TestWorkpackStatus(unittest.TestCase):
    def test_01_extract_task_id_variants(self) -> None:
        self.assertEqual(ws.extract_task_id("M4-5q-deepseek.md"), ("M4-5q", "M4"))
        self.assertEqual(ws.extract_task_id("M3-3z2-deepseek-deliverable.md"), ("M3-3z2", "M3"))
        self.assertEqual(ws.extract_task_id("M6-3b-gemini.md"), ("M6-3b", "M6"))
        self.assertEqual(ws.extract_task_id("M0-6-coldboot.md"), ("M0-6", "M0"))
        self.assertEqual(ws.extract_task_id("m1-1b-runtime-wires.md"), ("M1-1b", "M1"))
        self.assertIsNone(ws.extract_task_id("README.md"))

    def test_02_synthetic_repo_scan_and_line_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp))
            report = ws.audit_repo(repo)
            summary = report["summary"]

            self.assertEqual(report["schema"], "z502-workpack-status/1")
            self.assertEqual(summary["total_workpacks"], 4)
            self.assertEqual(summary["total_deliverable_receipts"], 2)
            self.assertEqual(summary["total_evidence_docs"], 3)
            self.assertEqual(summary["orphan_evidence_docs"], 1)
            # Workpacks: 3 + 2 + 2 + 4 = 11 lines; Deliverables: 2 + 1 = 3; Evidence: 3 + 2 + 2 = 7
            self.assertEqual(summary["line_counts"]["workpacks"], 11)
            self.assertEqual(summary["line_counts"]["deliverable_receipts"], 3)
            self.assertEqual(summary["line_counts"]["evidence_docs"], 7)
            self.assertEqual(summary["line_counts"]["total"], 21)

    def test_03_workpack_to_evidence_and_deliverable_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp))
            report = ws.audit_repo(repo)
            by_tid = {wp["task_id"]: wp for wp in report["workpacks"]}

            self.assertTrue(by_tid["M0-6"]["matched"])
            self.assertEqual(by_tid["M0-6"]["evidence_files"], ["docs/evidence/M0-6-coldboot.md"])
            self.assertEqual(
                by_tid["M0-6"]["deliverable_receipts"],
                ["workpacks/M0-6-deepseek-deliverable.md"],
            )
            self.assertTrue(by_tid["M4-5q"]["matched"])
            self.assertTrue(by_tid["M4-5q"]["has_deliverable"])
            self.assertEqual(by_tid["M4-5q"]["worker"], "deepseek")

    def test_04_unmatched_workpack_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp))
            report = ws.audit_repo(repo)

            self.assertEqual(report["summary"]["matched_workpacks"], 2)
            self.assertEqual(report["summary"]["unmatched_workpacks"], 2)
            self.assertEqual(report["summary"]["coverage_percent"], 50.0)
            unmatched_ids = [wp["task_id"] for wp in report["unmatched_workpacks"]]
            self.assertEqual(unmatched_ids, ["M4-5r", "M6-3b"])

    def test_05_milestone_grouping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp))
            report = ws.audit_repo(repo)
            ms = report["milestones"]

            self.assertEqual(list(ms.keys()), ["M0", "M1", "M4", "M6"])
            self.assertEqual(ms["M0"]["workpacks"], 1)
            self.assertEqual(ms["M0"]["matched_workpacks"], 1)
            self.assertEqual(ms["M0"]["coverage_percent"], 100.0)
            self.assertEqual(ms["M0"]["deliverable_receipts"], 1)
            self.assertEqual(ms["M4"]["workpacks"], 2)
            self.assertEqual(ms["M4"]["matched_workpacks"], 1)
            self.assertEqual(ms["M4"]["unmatched_workpacks"], 1)
            self.assertEqual(ms["M4"]["coverage_percent"], 50.0)
            self.assertEqual(ms["M6"]["workpacks"], 1)
            self.assertEqual(ms["M6"]["matched_workpacks"], 0)

    def test_06_roadmap_progress_core_vs_all(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp))
            report = ws.audit_repo(repo)
            rm = report["roadmap"]

            self.assertTrue(rm["available"])
            # Core: M0 (2 done) + M4 (1 done, 1 in_progress) => 3/4 = 75.0%
            self.assertEqual(rm["core"]["total"], 4)
            self.assertEqual(rm["core"]["done"], 3)
            self.assertEqual(rm["core"]["percent"], 75.0)
            # All: Core (4) + M6 (1 done, 1 todo) => 4/6 = 66.7%
            self.assertEqual(rm["all"]["total"], 6)
            self.assertEqual(rm["all"]["done"], 4)
            self.assertEqual(rm["all"]["percent"], 66.7)

    def test_07_privacy_leak_detection_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clean_repo = _build_synthetic_repo(Path(tmp) / "clean", with_privacy_leak=False)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_clean = ws.main(["--repo", str(clean_repo), "--strict-privacy"])
            self.assertEqual(rc_clean, 0)
            self.assertIn("PASS (0 leaks)", buf.getvalue())

            leaky_repo = _build_synthetic_repo(Path(tmp) / "leaky", with_privacy_leak=True)
            buf_non_strict = io.StringIO()
            with redirect_stdout(buf_non_strict):
                rc_non_strict = ws.main(["--repo", str(leaky_repo)])
            self.assertEqual(rc_non_strict, 0)
            self.assertIn("FAIL (2 leaks", buf_non_strict.getvalue())

            buf_strict = io.StringIO()
            with redirect_stdout(buf_strict):
                rc_strict = ws.main(["--repo", str(leaky_repo), "--strict-privacy"])
            self.assertEqual(rc_strict, 1)

            report = ws.audit_repo(leaky_repo)
            kinds = {f["kind"] for f in report["privacy"]["findings"]}
            self.assertEqual(kinds, {"windows_user_path", "unix_home_path"})

    def test_08_missing_directory_error_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_repo = Path(tmp) / "does-not-exist"
            with self.assertRaises(FileNotFoundError):
                ws.audit_repo(missing_repo)

            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = ws.main(["--repo", str(missing_repo)])
            self.assertEqual(rc, 2)
            self.assertIn("Error:", err_buf.getvalue())

            # Repo exists but is missing docs/evidence
            partial_repo = Path(tmp) / "partial"
            (partial_repo / "workpacks").mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                ws.audit_repo(partial_repo)

    def test_09_json_and_markdown_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp) / "repo", with_privacy_leak=True)
            json_out = Path(tmp) / "out" / "audit.json"
            md_out = Path(tmp) / "out" / "audit.md"

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ws.main(
                    [
                        "--repo",
                        str(repo),
                        "--json-out",
                        str(json_out),
                        "--md-out",
                        str(md_out),
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertTrue(json_out.is_file())
            self.assertTrue(md_out.is_file())

            parsed_json = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(parsed_json["summary"]["total_workpacks"], 4)
            self.assertEqual(parsed_json["privacy"]["leak_count"], 2)

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# Workpack & Evidence Coverage Audit", md_text)
            self.assertIn("## Roadmap Progress Summary", md_text)
            self.assertIn("## Coverage by Milestone", md_text)
            self.assertIn("## Unmatched Workpacks", md_text)
            self.assertIn("`M4-5r`", md_text)
            self.assertIn("windows_user_path", md_text)

    def test_10_missing_roadmap_degrades_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _build_synthetic_repo(Path(tmp), with_roadmap=False)
            report = ws.audit_repo(repo)
            self.assertFalse(report["roadmap"]["available"])
            self.assertEqual(report["summary"]["total_workpacks"], 4)
            md = ws.render_markdown_report(report)
            self.assertNotIn("## Roadmap Progress Summary", md)


if __name__ == "__main__":
    unittest.main()
