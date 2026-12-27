#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Consistency and hygiene checks for docs/USER-GUIDE.md."""

from __future__ import annotations

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
USER_GUIDE_PATH = REPO_ROOT / "docs" / "USER-GUIDE.md"
MAX_GUIDE_LINES = 220

REPO_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])("
    r"tools/[A-Za-z0-9_.-]+\.py"
    r"|config/[A-Za-z0-9_.-]+\.json"
    r"|project/[A-Za-z0-9_.-]+\.json"
    r"|tests/[A-Za-z0-9_.-]+\.py"
    r"|docs/[A-Za-z0-9_./-]+\.md"
    r")(?![A-Za-z0-9_./-])"
)

SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("windows_abs_path", re.compile(r"(?<![A-Za-z])[A-Za-z]:\\")),
    ("windows_abs_posix_path", re.compile(r"(?<![A-Za-z:/])[A-Za-z]:/")),
    ("unix_home_path", re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+")),
    ("wsl_mount_abs_path", re.compile(r"/mnt/[a-z]/")),
    ("private_key_block", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
    ("secret_token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,})\b")),
    ("raw_sha256_hex", re.compile(r"\b[0-9a-fA-F]{64}\b")),
    ("private_firmware_filename", re.compile(r"(?i)\b(?:ex2295|eg\d+|li\d+|snor_user)[A-Za-z0-9_.-]*\.(?:bi|bin|img|raw|key)\b")),
)


def extract_repo_paths(text: str) -> list[str]:
    """Return sorted unique repo-relative script/config paths referenced in text."""
    return sorted(set(REPO_PATH_RE.findall(text)))


def find_sensitive_leaks(text: str) -> list[str]:
    """Return a list of sensitive path or secret matches found in text."""
    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label, pattern in SENSITIVE_PATTERNS:
            match = pattern.search(line)
            if match:
                findings.append(f"line {lineno} [{label}]: {match.group(0)!r}")
    return findings


class TestUserGuideDocsLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guide_text = USER_GUIDE_PATH.read_text(encoding="utf-8")

    def test_user_guide_exists_and_within_line_limit(self) -> None:
        self.assertTrue(USER_GUIDE_PATH.is_file(), f"Missing {USER_GUIDE_PATH}")
        lines = self.guide_text.splitlines()
        self.assertGreater(len(lines), 20, "USER-GUIDE.md looks unexpectedly short")
        self.assertLessEqual(
            len(lines),
            MAX_GUIDE_LINES,
            f"USER-GUIDE.md has {len(lines)} lines, exceeding limit {MAX_GUIDE_LINES}",
        )

    def test_all_referenced_repo_paths_exist(self) -> None:
        referenced = extract_repo_paths(self.guide_text)
        self.assertTrue(referenced, "Expected USER-GUIDE.md to reference tools/*.py and config/*.json")

        tool_refs = [p for p in referenced if p.startswith("tools/")]
        config_refs = [p for p in referenced if p.startswith("config/")]
        test_refs = [p for p in referenced if p.startswith("tests/")]
        self.assertGreaterEqual(len(tool_refs), 10, f"Too few tool references found: {tool_refs}")
        self.assertGreaterEqual(len(config_refs), 2, f"Too few config references found: {config_refs}")
        self.assertGreaterEqual(len(test_refs), 4, f"Too few test references found: {test_refs}")

        missing = [rel for rel in referenced if not (REPO_ROOT / rel).is_file()]
        self.assertEqual(missing, [], f"Broken paths in docs/USER-GUIDE.md: {missing}")

    def test_required_workflow_tools_documented(self) -> None:
        referenced = set(extract_repo_paths(self.guide_text))
        required = {
            "tools/verify_inputs.py",
            "tools/build.py",
            "tools/launch_z502.py",
            "tools/webui.py",
            "tools/dashboard.py",
            "tools/check_project.py",
            "tools/run_smoke_suite.py",
            "tools/worktree_audit.py",
            "tools/make_dx_bayer.py",
            "tools/m4_capture_runner.py",
            "tools/sd_export.py",
            "tools/audit_media_c103.py",
            "tools/zplugin_to_patchmap.py",
            "tools/apply_patch_map.py",
            "tools/eg_patch_check.py",
            "tools/m5_hud_audit.py",
            "tools/m5_plugin_audit.py",
            "tools/m5_regression_runner.py",
            "tests/mode_dial_z502.py",
            "tests/shutdown_z502.py",
            "tests/m5_hud_z502.py",
            "tests/m5_v18_hud_live.py",
            "docs/evidence/M2-3d-wsl-regression-baseline.md",
            "config/firmware-c103.json",
            "config/local.example.json",
        }
        missing_required = sorted(required - referenced)
        self.assertEqual(
            missing_required,
            [],
            f"USER-GUIDE.md is missing required workflow references: {missing_required}",
        )

    def test_latest_cli_and_webui_contracts_documented(self) -> None:
        required_tokens = (
            "--mode",
            "--zplugin",
            "--emit-ps1",
            "--md-out",
            "--wsl-full",
            "--tag",
            "z502_webui",
            "POST /api/mode",
            "GET /api/status",
            "dial_mode",
            "mode_adc",
        )
        missing_tokens = [tok for tok in required_tokens if tok not in self.guide_text]
        self.assertEqual(
            missing_tokens,
            [],
            f"USER-GUIDE.md is missing required CLI/WebUI documentation tokens: {missing_tokens}",
        )

    def test_md_out_and_wsl_regression_baseline_documented(self) -> None:
        self.assertRegex(
            self.guide_text,
            r"tools/worktree_audit\.py\b[^\n]*--md-out\b",
            "USER-GUIDE.md must document tools/worktree_audit.py --md-out example",
        )
        self.assertRegex(
            self.guide_text,
            r"tools/m5_plugin_audit\.py\b[^\n]*--md-out\b",
            "USER-GUIDE.md must document tools/m5_plugin_audit.py --md-out example",
        )
        self.assertRegex(
            self.guide_text,
            r"run_smoke_suite\.py\s+--wsl-full[^\n]*15\s*个\s*WSL\s*套件",
            "USER-GUIDE.md must document 15 WSL suites for run_smoke_suite.py --wsl-full",
        )
        self.assertRegex(
            self.guide_text,
            r"--tag`?\s*过滤",
            "USER-GUIDE.md must document --tag filtering in automation regression section",
        )

    def test_no_sensitive_paths_or_secrets(self) -> None:
        leaks = find_sensitive_leaks(self.guide_text)
        self.assertEqual(leaks, [], f"Sensitive content detected in docs/USER-GUIDE.md: {leaks}")

    def test_leak_detector_catches_violations(self) -> None:
        samples = [
            r"python F:\secret\repo\tools\build.py",
            "cd /Users/alice/z502 && ls",
            "cd /mnt/c/Users/bob/z502",
            "hash: " + "a" * 64,
            "mount ex2295_010300.bi directly",
        ]
        for sample in samples:
            self.assertTrue(
                find_sensitive_leaks(sample),
                f"Detector should flag sensitive sample: {sample!r}",
            )


if __name__ == "__main__":
    unittest.main()
