#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained host unit tests for tools/launch_z502.py (zero binary commits)."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.parse import urlunsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import launch_z502  # noqa: E402
import make_dx_bayer  # noqa: E402


class TestLaunchZ502(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.inputs = self.root / ".local" / "inputs"
        self.inputs.mkdir(parents=True)

        # Create small synthetic firmware placeholders in tempfile only.
        self.eg_bytes = b"\x11\x22\x33\x44" * 256  # 1024 B test EG image
        self.eg_path = self.inputs / "eg.bi"
        self.eg_path.write_bytes(self.eg_bytes)

        self.ex_path = self.inputs / "ex.bi"
        self.ex_path.write_bytes(b"\x55" * 128)

        self.loader_path = self.inputs / "loader.bin"
        self.loader_path.write_bytes(b"\x66" * 128)

        self.snor_user_path = self.inputs / "snor_user.bin"
        self.snor_user_path.write_bytes(b"\x77" * 128)

        self.nand_seed_path = self.inputs / "nand.img"
        self.nand_seed_path.write_bytes(b"SEED-NAND-DATA" * 16)

        self.identity_path = self.root / "firmware-c103.json"
        self.identity_path.write_text(
            json.dumps(
                {
                    "schema": "z502-c103-firmware-identity/1",
                    "fixed_modules": {
                        "eg": {
                            "filename": "eg.bi",
                            "size": len(self.eg_bytes),
                            "sha256": hashlib.sha256(self.eg_bytes).hexdigest(),
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

        self.config_path = self.root / ".local" / "config.json"
        self.config_path.write_text(
            json.dumps(
                {
                    "schema": "z502-c103-local-config/1",
                    "inputs": {
                        "eg": ".local/inputs/eg.bi",
                        "ex": ".local/inputs/ex.bi",
                        "loader": ".local/inputs/loader.bin",
                        "snor_user": ".local/inputs/snor_user.bin",
                        "nand": ".local/inputs/nand.img",
                    },
                    "state": {
                        "build_dir": ".local/build",
                        "runs_dir": ".local/runs",
                        "cards_dir": ".local/cards",
                    },
                }
            ),
            encoding="utf-8",
        )
        self.run_dir = self.root / ".local" / "runs" / "test-run"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *extra_args: str) -> tuple[int, str, str]:
        argv = [
            "--config",
            str(self.config_path),
            "--identity",
            str(self.identity_path),
            "--run-dir",
            str(self.run_dir),
            *extra_args,
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            rc = launch_z502.main(argv)
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_dry_run_command_and_optional_flags(self) -> None:
        rc, out, err = self._run_cli(
            "--lens",
            "--battery-standin",
            "--dx-pattern",
            "colorbars",
            "--dry-run",
        )
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        cmd = plan["qemu_command"]

        # Verify mandatory SMP and machine options
        smp_idx = cmd.index("-smp")
        self.assertEqual(cmd[smp_idx + 1], "4,maxcpus=5")

        machine_arg = cmd[cmd.index("-machine") + 1]
        self.assertTrue(machine_arg.startswith("nikon-z502-c103,"))
        self.assertIn("lens=on", machine_arg)
        self.assertIn("battery-standin=on", machine_arg)
        self.assertIn("zf-sd-drive=sd0", machine_arg)
        self.assertIn("z9-capture=on", machine_arg)
        self.assertIn("z9-capture-raw=", machine_arg)
        self.assertIn(f"nand={self.run_dir.resolve() / 'nand.img'}", machine_arg)

        # Verify SD drive is attached with 4 GiB default
        drive_arg = cmd[cmd.index("-drive") + 1]
        self.assertIn("if=none,id=sd0,format=raw,file=", drive_arg)
        self.assertEqual(plan["options"]["sd_size_bytes"], 4 * 1024 * 1024 * 1024)

        # Verify disposable NAND does not point to the seed NAND
        self.assertNotEqual(
            Path(plan["paths"]["nand_seed"]).resolve(),
            Path(plan["paths"]["nand_copy"]).resolve(),
        )

        # Verify no forbidden options appear anywhere in the command
        joined = " ".join(cmd).lower()
        for forbidden in launch_z502.FORBIDDEN_OPTIONS:
            self.assertNotIn(forbidden, joined)
        self.assertTrue(plan["safety_checks"]["ok"])
        self.assertEqual(plan["safety_checks"]["smp_enforced"], "4,maxcpus=5")
        self.assertIsNone(plan["webui_url"])

    def test_eg_override_rejects_truncated_and_corrupted_images(self) -> None:
        truncated = self.root / "eg_truncated.bi"
        truncated.write_bytes(self.eg_bytes[:512])
        rc, _, err = self._run_cli("--eg-override", str(truncated), "--dry-run")
        self.assertNotEqual(rc, 0)
        self.assertIn("EG override size", err)

        all_zero = self.root / "eg_zero.bi"
        all_zero.write_bytes(bytes(len(self.eg_bytes)))
        rc, _, err = self._run_cli("--eg-override", str(all_zero), "--dry-run")
        self.assertNotEqual(rc, 0)
        self.assertIn("all zero", err)

        missing = self.root / "eg_missing.bi"
        rc, _, err = self._run_cli("--eg-override", str(missing), "--dry-run")
        self.assertNotEqual(rc, 0)
        self.assertIn("does not exist", err)

        # Valid patched EG image of exact expected size succeeds
        patched = self.root / "eg_patched.bi"
        patched.write_bytes(b"\xaa" + self.eg_bytes[1:])
        rc, out, err = self._run_cli("--eg-override", str(patched), "--dry-run")
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["paths"]["bios"], str(patched.resolve()))
        self.assertIn("patched", plan["safety_checks"]["eg_check"])
        self.assertEqual(plan["safety_checks"]["eg_mode"], "override")

    def test_webui_dry_run_url_and_qmp_socket(self) -> None:
        rc, out, err = self._run_cli("--webui", "--webui-port", "8799", "--dry-run")
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)

        expected_url = urlunsplit(("http", "127.0.0.1:8799", "/", "", ""))
        self.assertEqual(plan["webui_url"], expected_url)
        expected_qmp = str((self.run_dir / "qmp.sock").resolve())
        self.assertEqual(plan["qmp_socket"], expected_qmp)

        qmp_arg = plan["qemu_command"][plan["qemu_command"].index("-qmp") + 1]
        self.assertEqual(qmp_arg, f"unix:{expected_qmp},server=on,wait=off")

        webui_cmd = plan["webui_command"]
        self.assertIsNotNone(webui_cmd)
        self.assertIn("--port", webui_cmd)
        self.assertEqual(webui_cmd[webui_cmd.index("--port") + 1], "8799")
        self.assertEqual(webui_cmd[webui_cmd.index("--qmp-socket") + 1], expected_qmp)
        self.assertIn("--sd-image", webui_cmd)

    def test_forbidden_switches_rejected(self) -> None:
        for opt in (
            "mcu-peer=on",
            "image-in-dram=on",
            "gfx-skip-unmodelled=on",
            "guest_writes=on",
        ):
            with self.subTest(opt=opt):
                rc, _, err = self._run_cli("--extra-machine-opt", opt, "--dry-run")
                self.assertNotEqual(rc, 0)
                self.assertIn("Forbidden QEMU option", err)

    def test_existing_sd_image_and_qcow2_format(self) -> None:
        existing_sd = self.root / "card.qcow2"
        existing_sd.write_bytes(b"QFI\xfb" + b"\x00" * 64)
        rc, out, err = self._run_cli("--sd-image", str(existing_sd), "--dry-run")
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["options"]["sd_action"], "existing")
        self.assertEqual(plan["options"]["sd_format"], "qcow2")
        drive_arg = plan["qemu_command"][plan["qemu_command"].index("-drive") + 1]
        self.assertIn(f"format=qcow2,file={existing_sd.resolve()}", drive_arg)

    def test_prepare_run_artifacts_copies_nand_and_creates_sparse_sd(self) -> None:
        rc, out, err = self._run_cli("--sd-size-gb", "4", "--dry-run")
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)

        launch_z502.prepare_run_artifacts(plan)

        nand_copy = Path(plan["paths"]["nand_copy"])
        self.assertTrue(nand_copy.is_file())
        self.assertEqual(nand_copy.read_bytes(), self.nand_seed_path.read_bytes())

        # Mutating the disposable copy must not affect the seed NAND
        nand_copy.write_bytes(b"MUTATED")
        self.assertEqual(self.nand_seed_path.read_bytes(), b"SEED-NAND-DATA" * 16)

        sd_file = Path(plan["paths"]["sd_image"])
        self.assertTrue(sd_file.is_file())
        self.assertEqual(sd_file.stat().st_size, 4 * 1024 * 1024 * 1024)

    def test_dx_pattern_checkerboard_generation_and_verification(self) -> None:
        rc, out, err = self._run_cli(
            "--dx-pattern", "checkerboard", "--no-sd", "--dry-run"
        )
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        self.assertIsNone(plan["paths"]["sd_image"])
        self.assertNotIn("-drive", plan["qemu_command"])

        launch_z502.prepare_run_artifacts(plan)
        bayer = Path(plan["paths"]["dx_bayer"])
        self.assertTrue(bayer.is_file())
        self.assertTrue(make_dx_bayer.verify_frame(bayer))

    def test_mode_presets_and_raw_adc_values(self) -> None:
        rc, out, err = self._run_cli("--mode", "M", "--dry-run")
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        machine_arg = plan["qemu_command"][plan["qemu_command"].index("-machine") + 1]
        self.assertIn("mcu-mode-adc=1531", machine_arg)
        self.assertEqual(plan["options"]["mode"], "M")
        self.assertEqual(plan["options"]["mcu_mode_adc"], 1531)

        # Case-insensitive preset and raw integer ADC values
        for raw, expected_name, expected_adc in (
            ("p", "P", 118),
            ("s", "S", 490),
            ("a", "A", 1010),
            ("u3", "U3", 2034),
            ("u2", "U2", 2535),
            ("u1", "U1", 3048),
            ("scn", "SCN", 3571),
            ("auto", "AUTO", 3964),
            ("0", None, 0),
            ("2048", None, 2048),
            ("4095", None, 4095),
        ):
            with self.subTest(raw=raw):
                rc, out, err = self._run_cli("--mode", raw, "--dry-run")
                self.assertEqual(rc, 0, err)
                p = json.loads(out)
                m = p["qemu_command"][p["qemu_command"].index("-machine") + 1]
                self.assertIn(f"mcu-mode-adc={expected_adc}", m)
                self.assertEqual(p["options"]["mode"], expected_name)
                self.assertEqual(p["options"]["mcu_mode_adc"], expected_adc)

    def test_mode_rejects_invalid_values(self) -> None:
        for bad in ("INVALID", "-1", "4096", "12.5", ""):
            with self.subTest(bad=bad):
                rc, _, err = self._run_cli("--mode", bad, "--dry-run")
                self.assertNotEqual(rc, 0)
                self.assertIn("Invalid --mode", err)

    def test_zplugin_conflicts_with_eg_override(self) -> None:
        zplugin_path = self.root / "patch.zplugin.json"
        zplugin_path.write_text(
            json.dumps({"base_size": len(self.eg_bytes), "hunks": []}),
            encoding="utf-8",
        )
        override_path = self.root / "eg_override.bi"
        override_path.write_bytes(b"\xaa" + self.eg_bytes[1:])

        rc, _, err = self._run_cli(
            "--zplugin",
            str(zplugin_path),
            "--eg-override",
            str(override_path),
            "--dry-run",
        )
        self.assertNotEqual(rc, 0)
        self.assertIn("cannot be used together", err)

    def test_zplugin_rejects_missing_file(self) -> None:
        missing = self.root / "nonexistent.zplugin.json"
        rc, _, err = self._run_cli("--zplugin", str(missing), "--dry-run")
        self.assertNotEqual(rc, 0)
        self.assertIn("does not exist", err)

    def test_zplugin_dry_run_and_offline_prepare_artifacts(self) -> None:
        expected_patched = bytearray(self.eg_bytes)
        expected_patched[0x10:0x14] = b"\xde\xad\xbe\xef"
        zplugin_path = self.root / "demo.zplugin.json"
        zplugin_path.write_text(
            json.dumps(
                {
                    "base_size": len(self.eg_bytes),
                    "base_sha256": hashlib.sha256(self.eg_bytes).hexdigest(),
                    "expected_out_sha256": hashlib.sha256(expected_patched).hexdigest(),
                    "hunks": [
                        {
                            "name": "demo_hunk",
                            "offset": "0x10",
                            "expect_hex": self.eg_bytes[0x10:0x14].hex(),
                            "write_hex": "deadbeef",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        # Dry-run validates paths and reports derived EG path without writing files
        rc, out, err = self._run_cli(
            "--zplugin", str(zplugin_path), "--no-sd", "--no-nand", "--dry-run"
        )
        self.assertEqual(rc, 0, err)
        plan = json.loads(out)
        derived_eg = Path(plan["paths"]["bios"])
        patch_map_path = Path(plan["paths"]["zplugin_patch_map"])

        self.assertEqual(plan["safety_checks"]["eg_mode"], "zplugin")
        self.assertEqual(derived_eg, (self.run_dir / "eg-zplugin-patched.bi").resolve())
        self.assertEqual(patch_map_path, (self.run_dir / "zplugin.patch-map.json").resolve())
        self.assertEqual(plan["qemu_command"][plan["qemu_command"].index("-bios") + 1], str(derived_eg))
        self.assertFalse(derived_eg.exists())
        self.assertFalse(patch_map_path.exists())

        # Offline preparation generates patch map + patched EG without touching stock EG
        launch_z502.prepare_run_artifacts(plan)
        self.assertTrue(patch_map_path.is_file())
        self.assertTrue(derived_eg.is_file())
        self.assertEqual(derived_eg.read_bytes(), bytes(expected_patched))
        self.assertEqual(self.eg_path.read_bytes(), self.eg_bytes)
        self.assertIn("patched", plan["safety_checks"]["eg_check"])


    def _build_plan(self, *extra_args: str, use_default_run_dir: bool = False) -> dict:
        argv = [
            "--config",
            str(self.config_path),
            "--identity",
            str(self.identity_path),
        ]
        if not use_default_run_dir:
            argv.extend(["--run-dir", str(self.run_dir)])
        argv.extend([*extra_args, "--dry-run"])
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            rc = launch_z502.main(argv)
        self.assertEqual(rc, 0, stderr.getvalue())
        return json.loads(stdout.getvalue())

    def _dummy_sleep_plan(self, *extra_args: str, use_default_run_dir: bool = True) -> dict:
        plan = self._build_plan(
            "--no-sd",
            "--qemu",
            sys.executable,
            *extra_args,
            use_default_run_dir=use_default_run_dir,
        )
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        return plan

    def test_default_run_dir_is_unique_per_launch(self) -> None:
        plan_a = self._build_plan("--no-sd", use_default_run_dir=True)
        plan_b = self._build_plan("--no-sd", use_default_run_dir=True)
        self.assertTrue(plan_a["options"]["auto_run_dir"])
        self.assertTrue(plan_b["options"]["auto_run_dir"])
        self.assertFalse(plan_a["options"]["keep_session"])
        self.assertNotEqual(plan_a["paths"]["run_dir"], plan_b["paths"]["run_dir"])

    def test_managed_session_cleanup_removes_temp_card_and_dir_on_exit(self) -> None:
        plan = self._build_plan("--sd-size-gb", "1", "--qemu", sys.executable, use_default_run_dir=True)
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        run_dir = Path(plan["paths"]["run_dir"])
        sd_card = Path(plan["paths"]["sd_image"])
        nand_copy = Path(plan["paths"]["nand_copy"])
        session = launch_z502.ManagedQemuSession(plan)
        proc = session.start()
        try:
            self.assertIsNone(proc.poll())
            self.assertTrue(run_dir.is_dir())
            self.assertTrue(sd_card.is_file())
            self.assertTrue(nand_copy.is_file())
        finally:
            session.cleanup(failed=False)
        self.assertIsNotNone(proc.poll())
        self.assertFalse(sd_card.exists())
        self.assertFalse(run_dir.exists())
        self.assertEqual(self.nand_seed_path.read_bytes(), b"SEED-NAND-DATA" * 16)

    def test_managed_session_cleanup_on_failure_removes_temp_card_preserves_log(self) -> None:
        plan = self._build_plan("--sd-size-gb", "1", "--qemu", sys.executable, use_default_run_dir=True)
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        run_dir = Path(plan["paths"]["run_dir"])
        sd_card = Path(plan["paths"]["sd_image"])
        nand_copy = Path(plan["paths"]["nand_copy"])
        log_path = Path(plan["paths"]["qemu_log"])
        session = launch_z502.ManagedQemuSession(plan)
        proc = session.start()
        session.cleanup(failed=True)
        self.assertIsNotNone(proc.poll())
        self.assertFalse(sd_card.exists())
        self.assertFalse(nand_copy.exists())
        self.assertTrue(run_dir.is_dir())
        self.assertTrue(log_path.is_file())

    def test_managed_session_cleanup_preserves_existing_user_sd_image(self) -> None:
        user_sd = self.root / "user_card.img"
        user_sd.write_bytes(b"USER-DATA" * 16)
        plan = self._build_plan("--sd-image", str(user_sd), "--qemu", sys.executable, use_default_run_dir=True)
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        run_dir = Path(plan["paths"]["run_dir"])
        session = launch_z502.ManagedQemuSession(plan)
        proc = session.start()
        session.cleanup(failed=False)
        self.assertIsNotNone(proc.poll())
        self.assertFalse(run_dir.exists())
        self.assertTrue(user_sd.is_file())
        self.assertEqual(user_sd.read_bytes(), b"USER-DATA" * 16)

    def test_managed_session_keep_session_retains_temp_artifacts(self) -> None:
        plan = self._build_plan("--sd-size-gb", "1", "--keep-session", "--qemu", sys.executable, use_default_run_dir=True)
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        run_dir = Path(plan["paths"]["run_dir"])
        sd_card = Path(plan["paths"]["sd_image"])
        session = launch_z502.ManagedQemuSession(plan)
        proc = session.start()
        session.cleanup(failed=False)
        self.assertIsNotNone(proc.poll())
        self.assertTrue(run_dir.is_dir())
        self.assertTrue(sd_card.is_file())

    def test_managed_session_restart_terminates_old_and_spawns_new(self) -> None:
        plan = self._dummy_sleep_plan()
        session = launch_z502.ManagedQemuSession(plan)
        proc1 = session.start()
        try:
            self.assertIsNone(proc1.poll())
            with mock.patch.object(launch_z502, "_wait_qmp_ready", return_value=True):
                result = session.restart()
            proc2 = session.qemu_proc
            self.assertEqual(result, {"restarts": 1})
            self.assertIsNotNone(proc1.poll())
            self.assertIsNotNone(proc2)
            self.assertNotEqual(proc1.pid, proc2.pid)
            self.assertIsNone(proc2.poll())
        finally:
            session.cleanup(failed=False)
        self.assertIsNotNone(proc2.poll())

    def test_run_live_cleans_up_on_keyboard_interrupt(self) -> None:
        plan = self._build_plan("--sd-size-gb", "1", "--qemu", sys.executable, use_default_run_dir=True)
        plan["qemu_command"] = [sys.executable, "-c", "import time; time.sleep(60)"]
        run_dir = Path(plan["paths"]["run_dir"])
        sd_card = Path(plan["paths"]["sd_image"])
        with mock.patch.object(launch_z502.time, "sleep", side_effect=KeyboardInterrupt):
            rc = launch_z502.run_live(plan)
        self.assertEqual(rc, 0)
        self.assertFalse(sd_card.exists())
        self.assertFalse(run_dir.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
