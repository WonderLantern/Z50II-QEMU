#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Static contract checks for the root-level z502.ps1 Windows wrapper."""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "z502.ps1"


class TestZ502Ps1(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = SCRIPT.read_text(encoding="utf-8")

    def test_script_exists_at_repo_root(self) -> None:
        self.assertTrue(SCRIPT.is_file(), f"Missing {SCRIPT}")
        self.assertGreater(len(self.text.splitlines()), 40)

    def test_declares_required_actions(self) -> None:
        match = re.search(r"ValidateSet\(([^)]*)\)", self.text)
        self.assertIsNotNone(match, "z502.ps1 must declare a ValidateSet for the action")
        actions = {token.strip().strip("'\"").lower() for token in match.group(1).split(",")}
        for required in ("build", "webui", "verify", "movie"):
            self.assertIn(required, actions, f"z502.ps1 is missing action {required!r}")

    def test_interactive_launch_auto_flags_and_wsl_qmp_socket(self) -> None:
        for token in ("--dx-pattern", "colorbars", "--battery-standin", "--qmp-socket"):
            self.assertIn(token, self.text, f"z502.ps1 must pass {token}")
        self.assertIn("/tmp/z502.sock", self.text)
        self.assertIn("launch_z502.py", self.text)

    def test_uses_psscriptroot_and_wslpath(self) -> None:
        self.assertIn("$PSScriptRoot", self.text)
        self.assertIn("wslpath", self.text)
        self.assertIn("wsl.exe", self.text)

    def test_no_private_host_paths(self) -> None:
        leak_patterns = (
            re.compile(r"(?<![A-Za-z])[A-Za-z]:\\"),
            re.compile(r"/mnt/[A-Za-z]/"),
            re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+"),
        )
        for pattern in leak_patterns:
            self.assertIsNone(pattern.search(self.text), f"private path leak: {pattern.pattern}")

    def test_help_exits_zero_when_pwsh_available(self) -> None:
        pwsh = shutil.which("pwsh")
        if pwsh is None:
            self.skipTest("pwsh is not available")
        result = subprocess.run(
            [pwsh, "-NoProfile", "-File", str(SCRIPT), "help"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for word in ("build", "webui", "verify", "movie"):
            self.assertIn(word, result.stdout)


if __name__ == "__main__":
    unittest.main()
