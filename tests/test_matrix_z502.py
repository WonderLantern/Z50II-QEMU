# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile the production contact evaluator with a native host compiler."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class TestZ502Matrix(unittest.TestCase):
    def test_c_contact_contract(self):
        cc = os.environ.get("CC") or next(
            (path for name in ("cc", "gcc", "clang") if (path := shutil.which(name))), None
        )
        if cc is None:
            self.skipTest("native cc, gcc or clang is required for the contact contract")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / ("matrix.exe" if os.name == "nt" else "matrix")
            source = Path(__file__).with_name("matrix_z502_contract.c")
            compile_c = subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", source, "-o", exe],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(compile_c.returncode, 0, compile_c.stderr)
            result = subprocess.run([exe], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.count("PASS:"), 3)
