#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL integration tests for Z50II C1.03 single-slot SD and EXS card-detect."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN_ROOT = ROOT.parent / "z502-c103-qemu"
sys.path.insert(0, str(ROOT / "tools"))
import verify_inputs  # noqa: E402

QEMU = ROOT / ".local/build/qemu-system-aarch64"
MACHINE = "nikon-z502-c103"
SMP = "4,maxcpus=5"

EXS_SD_DETECT = 0x17A0000C
SD_PRESENT_STATE = 0x17820024
SD_HOST_VER = 0x178200FE


def _config_path() -> Path:
    local_cfg = ROOT / ".local/config.json"
    if local_cfg.exists():
        return local_cfg
    return MAIN_ROOT / ".local/config.json"


def verified_images() -> tuple[str, str]:
    cfg = _config_path()
    base_root = cfg.parent.parent
    saved_root = verify_inputs.REPO_ROOT
    try:
        verify_inputs.REPO_ROOT = base_root
        report = verify_inputs.verify_and_prepare(ROOT / "config/firmware-c103.json", cfg)
    finally:
        verify_inputs.REPO_ROOT = saved_root
    if not report["ok"]:
        raise ValueError(report["errors"])
    paths = {key: str(Path(report["modules"][key]["path"])).replace(",", ",,")
             for key in ("ex", "loader", "snor_user")}
    bios = report["modules"]["eg"]["path"]
    machine = (f"{MACHINE},mcu-image={paths['ex']},loader={paths['loader']},"
               f"snor-user={paths['snor_user']}")
    return machine, bios


def run_qmp(machine: str, *extra: str, requests: list[dict]) -> subprocess.CompletedProcess:
    cmd = [str(QEMU), "-machine", machine, "-accel", "tcg", "-smp", SMP, "-S",
           "-display", "none", "-nodefaults", "-qmp", "stdio", *extra]
    return subprocess.run(
        cmd, input="".join(json.dumps(r) + "\n" for r in requests),
        text=True, capture_output=True, timeout=45,
    )


def qtest_reads(machine: str, bios: str, *extra: str, cmds: list[str]) -> tuple[list[str], str]:
    cmd = [str(QEMU), "-machine", machine, "-accel", "tcg", "-smp", SMP, "-S",
           "-display", "none", "-nodefaults", "-bios", bios, *extra,
           "-qtest", "stdio", "-qtest-log", "/dev/null"]
    with tempfile.TemporaryFile(mode="w+t") as log:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=log, text=True) as proc:
            watchdog = threading.Timer(45, proc.kill)
            watchdog.start()
            try:
                proc.stdin.write("\n".join(cmds) + "\n")
                proc.stdin.flush()
                replies = [proc.stdout.readline().strip() for _ in cmds]
            finally:
                watchdog.cancel()
                proc.kill()
        log.seek(0)
        return replies, log.read()


class TestZ502SingleSD(unittest.TestCase):
    def test_rejects_second_slot_and_missing_drive(self):
        machine, bios = verified_images()
        res = run_qmp(f"{machine},zf-microsd-drive=sd1", "-bios", bios,
                      requests=[{"execute": "qmp_capabilities"}])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("zf-microsd-drive requires Zf", res.stderr)

        res = run_qmp(f"{machine},zf-sd-drive=nonexistent", "-bios", bios,
                      requests=[{"execute": "qmp_capabilities"}])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("no block backend named 'nonexistent'", res.stderr)

    def test_empty_slot_capability_and_exs_absent(self):
        machine, bios = verified_images()
        reqs = [
            {"execute": "qmp_capabilities", "id": "cap"},
            {"execute": "qom-get", "id": "sdcap",
             "arguments": {"path": "/machine", "property": "zf-sd-capability"}},
            {"execute": "quit", "id": "quit"},
        ]
        res = run_qmp(machine, "-bios", bios, requests=reqs)
        self.assertEqual(res.returncode, 0, res.stderr)
        replies = {m["id"]: m["return"] for m in map(json.loads, res.stdout.splitlines()) if "id" in m}
        cap = json.loads(replies["sdcap"])
        self.assertEqual(cap["base"], "0x17820000")
        self.assertEqual(cap["intid"], 132)
        self.assertEqual(cap["slots"], 1)
        self.assertFalse(cap["second_slot"])

        reads, stderr = qtest_reads(machine, bios, cmds=[f"readl {EXS_SD_DETECT:#x}"])
        self.assertEqual(len(reads), 1, stderr)
        self.assertTrue(reads[0].startswith("OK "), reads[0])
        val = int(reads[0].split()[1], 16)
        self.assertEqual(val & 1, 1, f"expected active-low absent (bit0=1), got {val:#x}")

    def test_attached_4gib_sparse_sd_card_and_brief_boot(self):
        machine, bios = verified_images()
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / "sd4g.img"
            with img.open("wb") as f:
                f.truncate(4 * 1024 * 1024 * 1024)  # 4 GiB sparse image
            drive_arg = f"if=none,id=sd0,format=raw,file={img}"
            sd_machine = f"{machine},zf-sd-drive=sd0"

            # 1. Verify card-detect (EXS +0x000c bit 0 == 0), SDHCI Present State, Host Version, DMA group 12
            reads, stderr = qtest_reads(
                sd_machine, bios, "-drive", drive_arg,
                cmds=[
                    f"readl {EXS_SD_DETECT:#x}",
                    f"readl {SD_PRESENT_STATE:#x}",
                    f"readw {SD_HOST_VER:#x}",
                ],
            )
            self.assertEqual(len(reads), 3, stderr)
            exs_val = int(reads[0].split()[1], 16)
            ps_val = int(reads[1].split()[1], 16)
            ver_val = int(reads[2].split()[1], 16)
            self.assertEqual(exs_val & 1, 0, f"expected active-low present (bit0=0), got {exs_val:#x}")
            self.assertNotEqual(ps_val & (1 << 16), 0, f"expected Card Inserted bit16, got {ps_val:#x}")
            self.assertEqual(ver_val, 0x0101, f"expected SDHCI version 0x0101, got {ver_val:#x}")
            self.assertIn("INTID132", stderr)

            reqs = [
                {"execute": "qmp_capabilities", "id": "cap"},
                {"execute": "qom-get", "id": "dma",
                 "arguments": {"path": "/machine/zf-sd-host", "property": "zf-dma-state"}},
                {"execute": "quit", "id": "quit"},
            ]
            res = run_qmp(sd_machine, "-bios", bios, "-drive", drive_arg, requests=reqs)
            self.assertEqual(res.returncode, 0, res.stderr)
            replies = {m["id"]: m["return"] for m in map(json.loads, res.stdout.splitlines()) if "id" in m}
            dma = json.loads(replies["dma"])
            self.assertEqual(dma["group"], 12)
            self.assertEqual(dma["rejected"], 0)

            # 2. Brief TCG boot with attached 4 GiB card: 0 unmodeled MMIO / Z63_STOP
            cmd = [str(QEMU), "-machine", sd_machine, "-accel", "tcg", "-smp", SMP, "-S",
                   "-display", "none", "-nodefaults", "-bios", bios, "-drive", drive_arg,
                   "-qmp", "stdio"]
            with tempfile.TemporaryFile(mode="w+t") as log:
                with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=log, text=True) as proc:
                    watchdog = threading.Timer(45, proc.kill)
                    watchdog.start()
                    try:
                        for action in ("qmp_capabilities", "cont"):
                            print(json.dumps({"execute": action}), file=proc.stdin, flush=True)
                            for line in proc.stdout:
                                msg = json.loads(line)
                                if "return" in msg:
                                    break
                        time.sleep(0.05)
                        proc.communicate('{"execute":"quit"}\n', timeout=10)
                    finally:
                        watchdog.cancel()
                        if proc.poll() is None:
                            proc.kill()
                log.seek(0)
                output = log.read()
            self.assertEqual(proc.returncode, 0, output[-1200:])
            self.assertNotIn("UNMODELLED", output.upper())
            self.assertNotIn("Z63_STOP", output)


if __name__ == "__main__":
    unittest.main(verbosity=2)
