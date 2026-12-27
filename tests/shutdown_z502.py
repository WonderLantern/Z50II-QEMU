#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL acceptance for the Z50II C1.03 PC5 power-off Sensor-IF snapshot reads.

M4-1i added the first twelve 4-byte read offsets at PC 0x40c07cb4; M4-1k
extends them to all 29 snapshots (0x004c/0x0058 plus 0x0130..0x01c8) and
adds the Z50II STM32F4 RNG model.  QTest pins the read-only range and its
guards; the live case cold-boots to the M HUD, raises PC5 through QMP and
records what the guest does next.
"""

import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from sd_z502 import qtest_reads
from smoke_z502 import RELEASED_PINS, ROOT, verified_images

SENSORIF_BASE = 0x15080000
EARLIER = (0x004c, 0x0058)
SNAPSHOT_OFFSETS = (
    0x0130,
    0x0140, 0x0144, 0x0148, 0x014c, 0x0150, 0x0154,
    0x0158, 0x015c, 0x0160, 0x0164, 0x0168,
    0x0190, 0x0194, 0x0198, 0x019c, 0x01a0,
    0x01a4, 0x01a8, 0x01ac, 0x01b0, 0x01b4, 0x01b8,
    0x01bc, 0x01c0, 0x01c4, 0x01c8,
)
ALL_SNAPSHOT_OFFSETS = EARLIER + SNAPSHOT_OFFSETS   # 29 in all
WORKPACK_NEIGHBOUR = 0x01cc   # already in z63_sensorif_offsets
NEXT_UNDECLARED = (0x01f0,)   # first genuinely undeclared word after 0x01c8
SENSORIF_STOP_PC = re.compile(
    r"SENSOR-IF unmodeled (read|write)\s+addr=0x([0-9a-f]+)\b.*?pc=0x([0-9a-f]+)")
IDLE_GROUP_STROBE = re.compile(
    r"^Z9_1508_GROUP group=[01] bitmap=0 \(unmodeled output\)$", re.M)
UNMODELLED = re.compile(r"\bunmodell?ed\b", re.I)


def sensorif(offset):
    return SENSORIF_BASE + offset


class TestSensorIfSnapshots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine, cls.bios = verified_images()

    def test_snapshot_reads_return_zero(self):
        cmds = [f"readl {sensorif(off):#x}" for off in ALL_SNAPSHOT_OFFSETS]
        reads, log = qtest_reads(self.machine, self.bios, cmds=cmds)
        self.assertEqual(len(reads), len(cmds))
        for offset, reply in zip(ALL_SNAPSHOT_OFFSETS, reads, strict=True):
            self.assertTrue(reply.startswith("OK "), (hex(offset), reply))
            self.assertEqual(int(reply.split()[1], 16), 0, hex(offset))
        self.assertNotIn("SENSOR-IF unmodeled", log)
        print("PASS QTest all 29 snapshot readl return 0; no SENSOR-IF stop", flush=True)

    def test_snapshot_writes_still_stop(self):
        for offset in ALL_SNAPSHOT_OFFSETS:
            _, log = qtest_reads(self.machine, self.bios,
                                 cmds=[f"writel {sensorif(offset):#x} 0x1"])
            self.assertRegex(log,
                rf"SENSOR-IF unmodeled write\s+addr={sensorif(offset):#011x}\b")
        print("PASS QTest all 29 snapshot writes still stop", flush=True)

    def test_neighbour_guards(self):
        # The workpack's 0x01cc is in z63_sensorif_offsets already: it reads
        # 0 and does not stop, so it is not an undeclared guard.  0x01f0 is
        # the first genuinely undeclared word after 0x01c8.
        reads, log = qtest_reads(self.machine, self.bios,
                                 cmds=[f"readl {sensorif(WORKPACK_NEIGHBOUR):#x}"])
        self.assertTrue(all(reply.startswith("OK ") for reply in reads), reads)
        self.assertNotIn("SENSOR-IF unmodeled", log)
        for offset in NEXT_UNDECLARED:
            _, log = qtest_reads(self.machine, self.bios,
                                 cmds=[f"readl {sensorif(offset):#x}"])
            self.assertRegex(log,
                rf"SENSOR-IF unmodeled read\s+addr={sensorif(offset):#011x}\b")
        print("PASS QTest 0x01cc is already whitelisted; 0x01f0 read still stops", flush=True)


class TestPc5Shutdown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine, cls.bios = verified_images()

    def test_live_pc5_shutdown_after_29_offsets(self):
        import m4_still_live_probe as probe

        parent = ROOT / ".local/runs/m4-1k"
        parent.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="shutdown-", dir=parent))
        print(f"Shutdown evidence: {run}", flush=True)

        with tempfile.TemporaryDirectory(dir=run) as directory:
            directory = Path(directory)
            nand = directory / "nand.img"
            bayer = directory / "bars.nz9raw1"
            card = directory / "card.img"
            shutil.copyfile(ROOT / ".local/m0-6/nand_prov.img", nand)
            probe.make_dx_bayer.write_frame(bayer, pattern="bars", framed=True)
            probe.make_blank_card(card)
            subprocess.run(["mkfs.fat", "-F", "32", card], check=True)
            started = None
            try:
                with probe.camera(f"{self.machine},mcu-mode-adc=1531", self.bios, nand,
                                  bayer, card, run, lens=False) as monitor:
                    probe.boot_to_hud(monitor, bayer, run, 60, "M", lens=False)
                    self.assertEqual(monitor.get("mcu-pins"), RELEASED_PINS)
                    started = time.monotonic()
                    monitor.request("qom-set", path="/machine", property="mcu-pins",
                                    value=RELEASED_PINS.replace("C5=0", "C5=1"))
                    deadline = time.monotonic() + 60
                    while time.monotonic() < deadline:
                        try:
                            status = monitor.request("query-status")
                        except (BrokenPipeError, OSError, RuntimeError):
                            break
                        if not status.get("running"):
                            break
                        time.sleep(0.25)
            except RuntimeError as error:
                self.assertIn("QEMU exited before quit: 3", str(error))
            elapsed = time.monotonic() - started

        log = (run / "qemu.log").read_text(encoding="utf-8", errors="replace")
        stops = [(kind, int(addr, 16), int(pc, 16))
                 for kind, addr, pc in SENSORIF_STOP_PC.findall(log)]
        self.assertEqual(
            sorted(addr for kind, addr, _ in stops),
            [sensorif(0x01f0 + 4 * i) for i in range(4)]
            + [sensorif(0x0204 + 4 * i) for i in range(6)])
        self.assertTrue(all(pc == 0x40c07cb4 for _, _, pc in stops))
        self.assertTrue(all(kind == "read" for kind, _, _ in stops))
        self.assertFalse(any(addr in {sensorif(off) for off in ALL_SNAPSHOT_OFFSETS}
                             for _, addr, _ in stops))
        self.assertEqual(log.count("Z63_STOP"), 0)
        cleaned, _ = IDLE_GROUP_STROBE.subn("", log)
        unmodelled = len(UNMODELLED.findall(cleaned))
        self.assertEqual(unmodelled, 10)
        print(f"OBSERVED after all 29 snapshot offsets: SENSOR-IF unmodeled reads={len(stops)} "
              f"(0x01f0..0x01fc,0x0204..0x0218), UNMODELLED={unmodelled}, "
              f"Z63_STOP=0, QEMU exit=3, {elapsed:.2f}s after PC5", flush=True)
        print("BLOCKED: the same PC0x40c07cb4 loop continues to the next 10 undeclared "
              "offsets; the STM32 RNG read is not reached", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
