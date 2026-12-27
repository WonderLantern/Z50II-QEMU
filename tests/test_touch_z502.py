# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the production FT5x06-style endpoint with a native compiler."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class TestZ502Touch(unittest.TestCase):
    def test_c_touch_contract(self):
        cc = os.environ.get("CC") or next(
            (path for name in ("cc", "gcc", "clang") if (path := shutil.which(name))), None
        )
        if cc is None:
            self.skipTest("native cc, gcc or clang is required for the touch contract")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("touch.exe" if os.name == "nt" else "touch")
            source = Path(__file__).with_name("touch_z502_contract.c")
            compiled = subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", source, "-o", exe],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([exe], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.count("PASS:"), 3)
