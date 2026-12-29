# SPDX-License-Identifier: GPL-2.0-or-later
"""Host-only tests, without WSL, reference trees or camera data."""

import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build  # noqa: E402


class TestBuild(unittest.TestCase):
    def test_he_still_patch_is_part_of_build(self):
        patch_path = build.OVERLAY / "z502-he-still.patch"
        self.assertEqual(build.PATCHES[-2], patch_path)
        self.assertTrue(patch_path.is_file())

    def test_scanout_outputs_patch_is_last(self):
        patch_path = build.OVERLAY / "z502-scanout-outputs.patch"
        self.assertEqual(build.PATCHES[-1], patch_path)
        self.assertTrue(patch_path.is_file())

    def test_mode_dial_patch_is_part_of_build(self):
        patch_path = build.OVERLAY / "z502-mode-dial.patch"
        self.assertIn(patch_path, build.PATCHES)
        self.assertTrue(patch_path.is_file())

    def test_sensorif_patch_is_part_of_build(self):
        patch_path = build.OVERLAY / "z502-sensorif-dump.patch"
        self.assertIn(patch_path, build.PATCHES)
        self.assertTrue(patch_path.is_file())

    def test_stm32_rng_patch_is_part_of_build(self):
        patch_path = build.OVERLAY / "z502-stm32-rng.patch"
        self.assertIn(patch_path, build.PATCHES)
        self.assertTrue(patch_path.is_file())

    def test_job_bounds(self):
        for value in ("0", "-1", "65"):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as raised:
                    build.main(["--jobs", value])
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("--jobs must be", err.getvalue())

    def test_export_excludes_local_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "input repo"
            subprocess.run(["git", "init", "-q", repo], check=True)
            git = ["git", "-C", repo]
            model = repo / "board.c"
            model.write_bytes(b"original")
            subprocess.run([*git, "add", "board.c"], check=True)
            subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"], check=True)
            rev = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
            model.write_bytes(b"edited")
            (repo / "other").write_bytes(b"untracked")
            with contextlib.redirect_stdout(io.StringIO()):
                build.export(repo, rev, root / "dest")
            self.assertEqual((root / "dest/board.c").read_bytes(), b"original")
            self.assertFalse((root / "dest/other").exists())
            self.assertEqual(model.read_bytes(), b"edited")
            with self.assertRaisesRegex(ValueError, "Missing local Git"):
                build.export(root / "missing", rev, root / "dest")

    def test_board_sync(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(build, "OVERLAY", Path(directory)):
            src = Path(directory) / "stage"
            (src / "hw/arm").mkdir(parents=True)
            arm = build.OVERLAY / "hw/arm"
            arm.mkdir(parents=True)
            board = arm / "nikon-z502-c103.c"
            board.write_bytes(b"v1")
            with self.assertRaises(FileNotFoundError):
                build.sync_board(src)
            (arm / "nikon-z502-inputs.h").write_bytes(b"header")
            (arm / "nikon-z502-mcu.h").write_bytes(b"mcu")
            (arm / "nikon-z502-sd.h").write_bytes(b"sd")
            (arm / "nikon-z502-matrix.h").write_bytes(b"matrix")
            sensor = "nikon-z502-sensor-geometry.h"
            (arm / sensor).write_bytes(b"sensor")
            device_files = ("nikon-z502-touch.h", "nikon-z502-touch-input.h",
                            "nikon-z502-shutter-lens.h", "nikon-z502-battery.h",
                            "nikon-z502-movie.h", "nikon-z502-movie-lut.h",
                            "nikon-z502-audio.h",
                            "nikon-he-runtime.cpp", "nikon-he-forward.inc")
            for name in device_files:
                (arm / name).write_bytes(name.encode())
            build.sync_board(src)
            self.assertEqual((src / "hw/arm" / sensor).read_bytes(), b"sensor")
            for name in device_files:
                self.assertEqual((src / "hw/arm" / name).read_bytes(), name.encode())
            copy = src / "hw/arm" / board.name
            first = copy.stat().st_mtime_ns
            build.sync_board(src)
            self.assertEqual(copy.stat().st_mtime_ns, first)
            board.write_bytes(b"v2")
            build.sync_board(src)
            self.assertEqual(copy.read_bytes(), b"v2")

    def test_version_and_machine_identity(self):
        system = "QEMU emulator version 10.2.4\n"
        img = "qemu-img version 10.2.4\n"
        machine = "nikon-z502-c103  Nikon Z50II\n"
        with patch.object(subprocess, "check_output") as run, contextlib.redirect_stdout(io.StringIO()):
            run.side_effect = [system, img, machine]
            build.verify_build(Path("obj"))
            run.side_effect = [system, img, "nikon-z502-c103-other  variant\n"]
            with self.assertRaisesRegex(ValueError, "missing"):
                build.verify_build(Path("obj"))
            run.side_effect = [system, img.replace("10.2.4", "10.2.40")]
            with self.assertRaisesRegex(ValueError, "Unexpected qemu-img"):
                build.verify_build(Path("obj"))
