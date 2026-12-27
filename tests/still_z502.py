# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL contracts for the still patch stack and opt-in capture profiles."""

import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from sd_z502 import qtest_reads
from smoke_z502 import ROOT, launch, verified_images
import build
import make_dx_bayer

PROPERTIES = ("engine153-alternate-bank-model", "engine153-deferred-input-model",
              "zf-native-still-source")


def paused_boot_images(directory):
    # The paused boards check z63_boot_header and Z63_CPU_TABLE_ADDR.
    # Neither fixture contains code.
    bios = directory / "synthetic-bios"
    redistributors = [0x0D080014 + cpu * 0x20000 for cpu in range(4)]
    bios.write_bytes(bytes(0x4000) + struct.pack("<4Q", *redistributors))
    loader = directory / "empty-loader"
    header = bytes.fromhex(
        "51a1000400002008 0000200800000000 904a000000100000 0000164000000000 "
        "0000164000000000 0000164000000000 55aa55aa5555aaaa 0000000000000000")
    loader.write_bytes(header.ljust(0x160000, b"\0"))
    return bios, str(loader).replace(",", ",,")


class TestStillPort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = cls.enterClassContext(tempfile.TemporaryDirectory(dir=ROOT / ".local"))
        fx = Path(directory) / "fx.nz9raw1"
        width, height = 6048, 4032
        with fx.open("wb") as stream:
            header = struct.pack("<8s6I", b"NZ9RAW1\0", width, height, 14, 0, 0, 16383)
            stream.write(header)
            stream.truncate(len(header) + width * height * 2)
        cls.raw = str(fx).replace(",", ",,")

        dx = Path(directory) / "dx.nz9raw1"
        make_dx_bayer.write_frame(dx, framed=True)
        cls.dx_raw = str(dx).replace(",", ",,")

        cls.bios, cls.loader = paused_boot_images(Path(directory))

    def test_pinned_patch_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "qemu"
            build.prepare_sources(ROOT.parent / "qemu-10.2.4", ROOT.parent / "zf-qemu", src)
            patch = build.OVERLAY / "still-0059-0060.patch"
            subprocess.run(["git", "apply", "--reverse", "--check", patch],
                           cwd=src, check=True)

    def check_properties(self, machine, expected, *args, **kwargs):
        requests = [{"execute": "qmp_capabilities"}]
        requests.extend({"execute": "qom-get", "id": prop,
                         "arguments": {"path": "/machine/z9lab", "property": prop}}
                        for prop in PROPERTIES)
        requests.append({"execute": "quit"})
        result = launch(machine, *args, requests=requests, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        messages = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertFalse([msg for msg in messages if "error" in msg], messages)
        self.assertEqual({msg["id"]: msg["return"] for msg in messages if "id" in msg},
                         dict(zip(PROPERTIES, expected, strict=True)))

    def test_z63_capture_profile(self):
        machine = f"nikon-z63,mcu-peer=off,z9-capture=on,z9-capture-raw={self.raw}"
        self.check_properties(machine, (True, True, False), "-bios", self.bios, smp="4")

    def test_zf_native_still_profile(self):
        machine = ("nikon-zf,zf-multi-io-counter=on,zf-isp1a3-config=on,"
                   f"zf-statistics=on,zf-still=on,z9-capture-raw={self.raw},loader={self.loader}")
        self.check_properties(machine, (False, False, True), "-bios", self.bios, smp="4")

    def test_z502_opt_in_profile(self):
        machine, bios = verified_images()
        machine += f",z9-capture=on,z9-capture-raw={self.dx_raw}"
        self.check_properties(machine, (True, True, False), "-bios", bios)

    def test_z502_recovery_event_edge(self):
        # Paused synthetic register sequence. No DMA, shutter or file I/O in the guest.
        machine, bios = verified_images()
        machine += f",z9-capture=on,z9-capture-raw={self.dx_raw}"
        group0, group3 = 0x15080010, 0x15080028
        steps = (
            (f"writel {group0:#x} 1", None),
            (f"writel {group3:#x} 0x201", None),
            (f"readl {group0:#x}", 0),  # The still source edge retires group 0.
            (f"writel {group0:#x} 1", None),
            (f"writel {group3:#x} 0x200", None),
            (f"readl {group0:#x}", 1),  # A repeated set adds no edge.
            (f"writel {group3 + 4:#x} 0x200", None),
            (f"writel {group3:#x} 0x200", None),
            (f"readl {group0:#x}", 0),  # The next edge can retire it again.
            (f"readl {group3:#x}", 0x201),
        )
        replies, log = qtest_reads(machine, bios, cmds=[command for command, _ in steps])
        for (command, expected), reply in zip(steps, replies, strict=True):
            with self.subTest(command=command, expected=expected):
                if expected is None:
                    self.assertEqual(reply, "OK", log)
                else:
                    self.assertTrue(reply.startswith("OK 0x"), log)
                    self.assertEqual(int(reply.split()[1], 16), expected, log)


if __name__ == "__main__":
    unittest.main(verbosity=2)
