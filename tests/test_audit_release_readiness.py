#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for tools/audit_release_readiness.py using synthetic tempfile fixtures."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import audit_release_readiness as audit  # noqa: E402


def _make_clean_repo(root: Path) -> None:
    """Populate a minimal, fully compliant synthetic repository."""
    (root / "docs" / "evidence").mkdir(parents=True, exist_ok=True)
    (root / "tools").mkdir(parents=True, exist_ok=True)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "qemu").mkdir(parents=True, exist_ok=True)
    (root / "project").mkdir(parents=True, exist_ok=True)
    (root / "dashboard").mkdir(parents=True, exist_ok=True)
    (root / ".local").mkdir(parents=True, exist_ok=True)

    (root / "README.md").write_text(
        "# Demo Repo\n\n"
        "See [Guide](docs/GUIDE.md#intro) and [External](https://example.com).\n"
        "```markdown\n[ignored](does/not/exist.md)\n```\n",
        encoding="utf-8",
    )
    (root / "docs" / "GUIDE.md").write_text(
        "# Guide\n\nBack to [README](../README.md) or [Evidence](evidence/note.md).\n",
        encoding="utf-8",
    )
    (root / "docs" / "evidence" / "note.md").write_text(
        "# Note\n\nAll clean.\n",
        encoding="utf-8",
    )
    (root / "qemu" / "board.c").write_text(
        "/* synthetic board */\nint board_init(void) { return 0; }\n",
        encoding="utf-8",
    )

    # Release bundle tool with all required exclusion tokens
    (root / "tools" / "release_bundle.py").write_text(
        'DEFAULT_OUT = ".local"\n'
        'FORBIDDEN_EXTENSIONS = frozenset({".bi", ".bin", ".img", ".raw"})\n',
        encoding="utf-8",
    )
    (root / "tools" / "helper_tool.py").write_text(
        "def run():\n    return 42\n",
        encoding="utf-8",
    )

    # Matching tests covering both tools
    (root / "tests" / "test_release_bundle.py").write_text(
        "import release_bundle\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_helper_tool.py").write_text(
        "import helper_tool\n",
        encoding="utf-8",
    )

    # Valid roadmap.json with M0..M6
    milestones = []
    for idx in range(7):
        mid = f"M{idx}"
        milestones.append(
            {
                "id": mid,
                "name": f"Milestone {mid}",
                "tasks": [
                    {"id": f"{mid}-1", "title": f"Task {mid}-1", "status": "done"}
                ],
            }
        )
    roadmap_data = {
        "schema": "z502-c103-roadmap/1",
        "project": {"name": "Demo", "updated_at": "2026-12-25"},
        "milestones": milestones,
    }
    (root / "project" / "roadmap.json").write_text(
        json.dumps(roadmap_data, indent=2),
        encoding="utf-8",
    )

    # Synced dashboard/index.html containing M0..M6 and embedded STATE
    state_obj = {
        "stats": {
            "project": {"updated_at": "2026-12-25"},
            "overall": {"total": 7},
            "milestones": [{"id": f"M{i}"} for i in range(7)],
        }
    }
    (root / "dashboard" / "index.html").write_text(
        "<!DOCTYPE html><html><body>"
        "<p>Milestones: M0 M1 M2 M3 M4 M5 M6</p>"
        f"<script>let STATE = {json.dumps(state_obj)};</script>"
        "</body></html>\n",
        encoding="utf-8",
    )


def _check_by_name(report: dict, name: str) -> dict:
    for item in report["checks"]:
        if item["name"] == name:
            return item
    raise KeyError(f"Check not found: {name}")


class TestAuditReleaseReadiness(unittest.TestCase):
    def test_clean_repo_passes_all_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            rc = audit.main(["--repo", str(repo)])
            self.assertEqual(rc, 0)
            rc_strict = audit.main(["--repo", str(repo), "--strict"])
            self.assertEqual(rc_strict, 0)

            report = audit.run_audit(repo, strict=True)
            self.assertTrue(report["passed"])
            self.assertEqual(report["overall_status"], "PASS")
            for chk in report["checks"]:
                self.assertEqual(chk["status"], "PASS", f"{chk['name']} failed: {chk}")

    def test_private_host_path_leak_fails_and_skips_local_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)

            # Construct synthetic host paths dynamically to keep this test file clean.
            win_leak = "".join(["C", ":", "\\", "Users", "\\", "alice", "\\", "dump.txt"])
            wsl_leak = "".join(["/", "mnt", "/", "f", "/", "secret", "/", "fw.txt"])
            unix_leak = "".join(["/", "home", "/", "a", "/", "work", "/", "cfg.txt"])

            # .local/ leaks must be ignored
            (repo / ".local" / "private.txt").write_text(win_leak + "\n", encoding="utf-8")
            self.assertEqual(audit.main(["--repo", str(repo)]), 0)

            # Leak in docs/ must fail
            (repo / "docs" / "LEAK.md").write_text(
                f"Win: {win_leak}\nWSL: {wsl_leak}\nUnix: {unix_leak}\n",
                encoding="utf-8",
            )
            report = audit.run_audit(repo)
            self.assertFalse(report["passed"])
            chk = _check_by_name(report, "privacy_and_binary_scan")
            self.assertEqual(chk["status"], "FAIL")
            kinds = {item["kind"] for item in chk["path_leaks"]}
            self.assertEqual(kinds, {"win_drive_path", "wsl_mount_path", "unix_home_path"})
            # Ensure report does not echo the raw username/subpath
            report_text = json.dumps(report)
            self.assertNotIn("alice", report_text)
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_large_binary_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)

            # Large binary inside .local/ is skipped
            (repo / ".local" / "firmware.bin").write_bytes(b"\x00\x01\x02\x03" * (80 * 1024))
            self.assertEqual(audit.main(["--repo", str(repo)]), 0)

            # Large binary (> 256 KiB) inside qemu/ must fail
            blob_path = repo / "qemu" / "blob.bin"
            blob_path.write_bytes(b"\x00\xff\xaa\x55" * (70 * 1024))  # 280 KiB
            report = audit.run_audit(repo)
            self.assertFalse(report["passed"])
            chk = _check_by_name(report, "privacy_and_binary_scan")
            self.assertEqual(chk["status"], "FAIL")
            self.assertEqual(len(chk["large_binaries"]), 1)
            self.assertEqual(chk["large_binaries"][0]["file"], "qemu/blob.bin")
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_broken_markdown_relative_link_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            (repo / "docs" / "GUIDE.md").write_text(
                "# Guide\n\nBroken [missing](missing_doc.md#sec) and `inline [skip](nope.md)`.\n",
                encoding="utf-8",
            )
            report = audit.run_audit(repo)
            self.assertFalse(report["passed"])
            chk = _check_by_name(report, "markdown_relative_links")
            self.assertEqual(chk["status"], "FAIL")
            self.assertEqual(len(chk["broken_links"]), 1)
            self.assertEqual(chk["broken_links"][0]["target"], "missing_doc.md")
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_roadmap_missing_or_corrupted_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)

            # Case A: corrupted JSON
            (repo / "project" / "roadmap.json").write_text("{not-json", encoding="utf-8")
            report_bad = audit.run_audit(repo)
            self.assertFalse(report_bad["passed"])
            chk_bad = _check_by_name(report_bad, "roadmap_dashboard_sync")
            self.assertEqual(chk_bad["status"], "FAIL")
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

            # Case B: missing file
            (repo / "project" / "roadmap.json").unlink()
            report_missing = audit.run_audit(repo)
            self.assertFalse(report_missing["passed"])
            chk_missing = _check_by_name(report_missing, "roadmap_dashboard_sync")
            self.assertTrue(any("Missing project/roadmap.json" in i for i in chk_missing["issues"]))

    def test_dashboard_missing_milestone_and_desync_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            # Remove M6 and mismatch updated_at/total
            bad_state = {
                "stats": {
                    "project": {"updated_at": "2026-01-01"},
                    "overall": {"total": 99},
                }
            }
            (repo / "dashboard" / "index.html").write_text(
                "<html><body>M0 M1 M2 M3 M4 M5"
                f"<script>let STATE = {json.dumps(bad_state)};</script>"
                "</body></html>",
                encoding="utf-8",
            )
            report = audit.run_audit(repo)
            self.assertFalse(report["passed"])
            chk = _check_by_name(report, "roadmap_dashboard_sync")
            self.assertEqual(chk["status"], "FAIL")
            self.assertIn("M6", chk["missing_dashboard_milestones"])
            self.assertGreaterEqual(len(chk["issues"]), 3)

    def test_tools_coverage_advisory_vs_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            # Add two uncovered tools -> coverage drops to 2/4 = 50%
            (repo / "tools" / "untested_a.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "tools" / "untested_b.py").write_text("y = 2\n", encoding="utf-8")

            # Non-strict mode: WARN but overall exit 0
            rc_std = audit.main(["--repo", str(repo)])
            self.assertEqual(rc_std, 0)
            rep_std = audit.run_audit(repo, strict=False)
            chk_std = _check_by_name(rep_std, "tools_test_coverage")
            self.assertEqual(chk_std["status"], "WARN")
            self.assertEqual(chk_std["coverage_percent"], 50.0)
            self.assertEqual(chk_std["uncovered_count"], 2)

            # Strict mode (default 80% threshold): FAIL and exit 1
            rc_strict = audit.main(["--repo", str(repo), "--strict"])
            self.assertEqual(rc_strict, 1)
            rep_strict = audit.run_audit(repo, strict=True)
            chk_strict = _check_by_name(rep_strict, "tools_test_coverage")
            self.assertEqual(chk_strict["status"], "FAIL")

    def test_release_bundle_missing_exclusion_rules_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            # Omit .img and .local
            (repo / "tools" / "release_bundle.py").write_text(
                'FORBIDDEN_EXTENSIONS = {".bi", ".bin"}\n',
                encoding="utf-8",
            )
            report = audit.run_audit(repo)
            self.assertFalse(report["passed"])
            chk = _check_by_name(report, "release_bundle_config")
            self.assertEqual(chk["status"], "FAIL")
            self.assertIn(".local", chk["missing_rules"])
            self.assertIn("*.img", chk["missing_rules"])
            self.assertEqual(audit.main(["--repo", str(repo)]), 1)

    def test_json_and_markdown_report_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)
            json_out = repo / "out" / "audit.json"
            md_out = repo / "out" / "audit.md"

            rc = audit.main(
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

            payload = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], audit.SCHEMA_VERSION)
            self.assertEqual(payload["overall_status"], "PASS")
            self.assertEqual(len(payload["checks"]), 5)

            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# Release Readiness Audit", md_text)
            for chk in payload["checks"]:
                self.assertIn(chk["name"], md_text)

    def test_audit_tool_and_test_files_are_privacy_clean(self) -> None:
        """Verify our own new files introduce zero private host path leaks."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "tools").mkdir()
            (repo / "tests").mkdir()
            src_tool = REPO_ROOT / "tools" / "audit_release_readiness.py"
            src_test = REPO_ROOT / "tests" / "test_audit_release_readiness.py"
            (repo / "tools" / "audit_release_readiness.py").write_text(
                src_tool.read_text(encoding="utf-8"), encoding="utf-8"
            )
            (repo / "tests" / "test_audit_release_readiness.py").write_text(
                src_test.read_text(encoding="utf-8"), encoding="utf-8"
            )
            chk = audit.check_privacy_and_binaries(repo)
            self.assertEqual(chk["path_leaks"], [])
            self.assertEqual(chk["large_binaries"], [])
            self.assertTrue(chk["passed"])

    def test_privacy_guard_fixtures_and_inline_marker_rules(self) -> None:
        """Guard/sanitizer test fixtures and inline markers skip false positives while blocking real leaks."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_clean_repo(repo)

            win_sample = "".join(["F", ":", "\\", "work", "\\", "secret.txt"])
            unix_sample = "".join(["/", "home", "/", "alice", "/", "dump.bin"])

            # 1. Camera firmware internal A:\ FAT string in docs/ is not a host leak.
            (repo / "docs" / "GUIDE.md").write_text(
                '# Guide\n\nFirmware ROM string: "A:\\\\RAMDMP_N.BIN"\n',
                encoding="utf-8",
            )
            # 2. Inline marker inside tools/ skips explicit guard-pattern literal.
            (repo / "tools" / "helper_tool.py").write_text(
                f'MARKER = r"{win_sample}"  # {audit.INLINE_SAMPLE_IGNORE_MARKER}\n',
                encoding="utf-8",
            )
            # 3. Allowlisted sanitizer fixture test file is skipped.
            (repo / "tests" / "test_m5_report_sanitizer.py").write_text(
                f'SAMPLE = r"{win_sample}"\nUNIX = "{unix_sample}"\n',
                encoding="utf-8",
            )
            self.assertEqual(audit.main(["--repo", str(repo), "--strict"]), 0)

            # 4. Inline marker inside docs/ MUST NOT bypass privacy detection.
            (repo / "docs" / "LEAK.md").write_text(
                f"Leak: {win_sample}  # {audit.INLINE_SAMPLE_IGNORE_MARKER}\n",
                encoding="utf-8",
            )
            rep_doc = audit.run_audit(repo)
            self.assertFalse(rep_doc["passed"])
            chk_doc = _check_by_name(rep_doc, "privacy_and_binary_scan")
            self.assertEqual(len(chk_doc["path_leaks"]), 1)
            (repo / "docs" / "LEAK.md").unlink()

            # 5. Unmarked leak in a non-fixture test file MUST still be caught.
            (repo / "tests" / "test_helper_tool.py").write_text(
                f'import helper_tool\nLEAK = "{unix_sample}"\n',
                encoding="utf-8",
            )
            rep_test = audit.run_audit(repo)
            self.assertFalse(rep_test["passed"])
            chk_test = _check_by_name(rep_test, "privacy_and_binary_scan")
            self.assertEqual(len(chk_test["path_leaks"]), 1)
            self.assertEqual(chk_test["path_leaks"][0]["file"], "tests/test_helper_tool.py")


if __name__ == "__main__":
    unittest.main()
