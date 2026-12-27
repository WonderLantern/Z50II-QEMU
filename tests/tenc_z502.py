# SPDX-License-Identifier: GPL-2.0-or-later
"""Paused QTest contracts for the Z50II TENC register-window extensions."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from sd_z502 import qtest_reads
from smoke_z502 import QEMU, ROOT, SMP, verified_images
from still_z502 import paused_boot_images

TENC = (0x152C0000, 0x15AC0000)
TDEC = (0x15300000, 0x15B00000)
W1_OFFSETS = (0x400, 0x414, 0x554, 0x558)
W2_OFFSETS = (0x58, 0x84, 0x100, 0x11C, 0x120)


class TestZ502Tenc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine, cls.bios = verified_images()

    def check_steps(self, steps):
        replies, log = qtest_reads(self.machine, self.bios,
                                   cmds=[command for command, _ in steps])
        self.assertNotRegex(log, r"(?i)unmodell?ed|z63_stop")
        for (command, expected), reply in zip(steps, replies, strict=True):
            with self.subTest(command=command, expected=expected):
                if expected is None:
                    self.assertEqual(reply, "OK", log)
                else:
                    self.assertTrue(reply.startswith("OK 0x"), log)
                    self.assertEqual(int(reply.split()[1], 16), expected, log)

    def test_nine_extra_words(self):
        addresses = [TENC[0] + offset for offset in W1_OFFSETS]
        addresses += [TENC[1] + offset for offset in W2_OFFSETS]

        steps = [(f"readl {address:#x}", 0) for address in addresses]
        for pattern in (0xA5312700, 0x5ACED800):
            values = [(address, pattern | index)
                      for index, address in enumerate(addresses, start=1)]
            steps.extend((f"writel {address:#x} {value:#x}", None)
                         for address, value in values)
            steps.extend((f"readl {address:#x}", value)
                         for address, value in values)
        self.check_steps(steps)

    def test_shared_completion_status(self):
        steps = []
        for w1, w2 in (TENC, TDEC):
            status = w1 + 0x1C
            steps.extend((
                (f"readl {status:#x}", 0),
                (f"writel {w2 + 0x38:#x} 1", None),
                (f"writel {w1 + 0x404:#x} 1", None),
                (f"writel {w1 + 0x14:#x} 1", None),
                (f"writel {w1 + 0x404:#x} 0", None),
                (f"writel {w1 + 0x08:#x} 0", None),
                (f"writel {w1 + 0x08:#x} 1", None),
                (f"readl {status:#x}", 0),
                # The default shared window retains writes in its shadow.
                (f"writel {status:#x} 0x7ff", None),
                (f"readl {status:#x}", 0x7FF),
            ))
        self.check_steps(steps)

    def check_unmodelled(self, machine, bios, smp, block, command, address):
        access = f"readl {address:#x}" if command == "read" else f"writel {address:#x} 1"
        result = subprocess.run(
            [QEMU, "-machine", machine, "-accel", "tcg", "-smp", smp, "-S",
             "-display", "none", "-nodefaults", "-bios", bios,
             "-qtest", "stdio", "-qtest-log", "/dev/null"],
            input=f"{access}\n", text=True, capture_output=True, timeout=45,
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertRegex(result.stderr,
                         rf"Z63 {block} unmodeled {command} +addr=0x0*{address:x} ")

    def test_other_machines_still_stop(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as directory:
            bios, loader = paused_boot_images(Path(directory))
            for machine in ("nikon-z63,mcu-peer=off", f"nikon-zf,loader={loader}"):
                for block, command, address in (
                    ("TENC", "read", TENC[0] + W1_OFFSETS[0]),
                    ("TENC-2", "write", TENC[1] + W2_OFFSETS[-1]),
                ):
                    with self.subTest(machine=machine, address=hex(address)):
                        self.check_unmodelled(machine, bios, "4", block, command, address)

    def test_z502_unknown_neighbors_still_stop(self):
        for block, address in (("TENC", TENC[0] + 0x55C),
                               ("TENC-2", TENC[1] + 0x124)):
            with self.subTest(address=hex(address)):
                self.check_unmodelled(self.machine, self.bios, SMP, block, "read", address)


if __name__ == "__main__":
    unittest.main(verbosity=2)
