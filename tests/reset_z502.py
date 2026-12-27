#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Synthetic Cortex-M4 AIRCR test only. Never used to assess boot frames."""

import json
from pathlib import Path
import struct
import tempfile
import unittest

from smoke_z502 import ROOT, verified_images
from handshake_z502 import observe


def reset_fixture(key):
    # Synthetic Thumb reset vector. After the first reset the SRAM marker
    # prevents a second request. No SPI, camera command or EX/EG emulation.
    code = struct.pack(
        "<2I10H3I", 0x20001000, 0x08000009,
        0x4804, 0x4905, 0x4A05,  # load address, keyed request, SRAM address
        0x6813, 0x2B00, 0xD101,  # if marker != 0, go to idle
        0x6011, 0x6001,          # remember request, store to AIRCR
        0xE7FE, 0xBF00,          # idle loop, alignment
        0xE000ED0C, (key << 16) | 4, 0x20000000,
    )
    return code.ljust(0x80000, b"\xff")


class TestLocalReset(unittest.TestCase):
    def test_aircr(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as tmp:
            image = Path(tmp) / "reset-test.bin"
            machine, bios = verified_images(test_mcu=image)
            for key, resets in ((0, 0), (0x05FA, 1)):
                with self.subTest(key=key):
                    image.write_bytes(reset_fixture(key))
                    rc, early, stdout, lines = observe(machine, bios, 0.05)
                    self.assertEqual(rc, 0, lines[-5:])
                    self.assertFalse(early)
                    events = [json.loads(line) for line in stdout.splitlines()]
                    self.assertIn("RESUME", [e.get("event") for e in events])
                    self.assertNotIn("RESET", [e.get("event") for e in events])
                    self.assertEqual(sum("SYSRESETREQ completed on CPU4 pc=0x08000008" in line
                                         for line in lines), resets)


if __name__ == "__main__":
    unittest.main(verbosity=2)
