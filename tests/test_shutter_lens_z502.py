# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the production shutter and lens predicates without QEMU."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class TestZ502ShutterLens(unittest.TestCase):
    def test_c_shutter_lens_contract(self):
        cc = os.environ.get("CC") or next(
            (path for name in ("cc", "gcc", "clang") if (path := shutil.which(name))), None
        )
        if cc is None:
            self.skipTest("native cc, gcc or clang is required for the shutter/lens contract")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("shutter_lens.exe" if os.name == "nt" else "shutter_lens")
            source = Path(__file__).with_name("shutter_lens_z502_contract.c")
            compiled = subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", source, "-o", exe],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run([exe], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)