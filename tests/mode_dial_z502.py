#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL acceptance of the Z50II ADC mode dial and sibling machine contracts."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from m3_lens_sd_lv import make_blank_card
from smoke_z502 import ROOT, SMP, launch, verified_images
from m4_still_live_probe import boot_to_hud, camera, make_dx_bayer
from still_z502 import paused_boot_images

BAD_LOG = re.compile(r"UNMODELLED|Z63_STOP")


MODE = "mcu-mode-adc"
KEYS = "mcu-keys"
MODE_SAMPLES = {
    "P": 118, "S": 490, "A": 1010, "M": 1531, "U3": 2034,
    "U2": 2535, "U1": 3048, "SCN": 3571, "AUTO": 3964,
}


def qom_get(prop):
    return {"execute": "qom-get", "arguments": {"path": "/machine", "property": prop}}


def qom_set(prop, value):
    return {"execute": "qom-set",
            "arguments": {"path": "/machine", "property": prop, "value": value}}


class TestModeDial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine, cls.bios = verified_images()

    def paused_qmp(self, machine, bios, *commands, smp=SMP):
        requests = [{"execute": "qmp_capabilities"}]
        requests.extend({**command, "id": i} for i, command in enumerate(commands))
        requests.append({"execute": "quit"})
        result = launch(machine, "-bios", bios, smp=smp, requests=requests)
        self.assertEqual(result.returncode, 0, result.stderr)
        messages = [json.loads(line) for line in result.stdout.splitlines()]
        replies = {msg["id"]: msg for msg in messages if "id" in msg}
        self.assertEqual(list(replies), list(range(len(commands))), messages)
        return list(replies.values())

    def assert_replies(self, replies, *values):
        self.assertEqual([reply.get("return") for reply in replies], list(values), replies)

    def test_cli_mode_key(self):
        replies = self.paused_qmp(f"{self.machine},mcu-keys=mode=M+half", self.bios,
                                  qom_get(KEYS), qom_get(MODE))
        self.assert_replies(replies, "mode=M+half", "1531")

    def test_qmp_adc_samples(self):
        replies = self.paused_qmp(
            self.machine, self.bios, qom_get(MODE),
            qom_set(MODE, "1531"), qom_get(MODE),
            qom_set(MODE, "0"), qom_get(MODE),
            qom_set(MODE, "4095"), qom_get(MODE),
            qom_set(MODE, "4096"), qom_get(MODE),
        )
        self.assert_replies(replies[:7], "2048", {}, "1531", {}, "0", {}, "4095")
        self.assertIn("0..4095", replies[7]["error"]["desc"])
        self.assert_replies(replies[8:], "4095")

    def test_qmp_named_modes_and_key_release(self):
        commands, expected = [], []
        for name, sample in MODE_SAMPLES.items():
            keys = f"half+mode={name}"
            commands.extend((qom_set(KEYS, keys), qom_get(MODE), qom_get(KEYS)))
            expected.extend(({}, str(sample), keys))
        commands.extend((qom_set(KEYS, "mode=0x5fb+half"), qom_get(MODE),
                         qom_set(KEYS, ""), qom_get(MODE), qom_get(KEYS)))
        expected.extend(({}, "1531", {}, "1531", ""))
        self.assert_replies(self.paused_qmp(self.machine, self.bios, *commands), *expected)

    def test_invalid_mode_key_leaves_adc_and_contacts_as_they_were(self):
        invalid = ("mode=V", "mode=4096", "mode=-1", "mode=1531x",
                   "mode=M+unknown", "mode=M+mode=U3")
        replies = self.paused_qmp(
            f"{self.machine},mcu-keys=half", self.bios,
            *(qom_set(KEYS, keys) for keys in invalid), qom_get(MODE), qom_get(KEYS),
        )
        for keys, reply in zip(invalid, replies[:-2], strict=True):
            with self.subTest(keys=keys):
                self.assertIn("invalid Z50II key list", reply["error"]["desc"])
        self.assert_replies(replies[-2:], "2048", "half")

    def test_zf_and_z63_keep_existing_adc_contracts(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as directory:
            directory = Path(directory)
            bios, loader = paused_boot_images(directory)
            # Paused MCU fixture with no instructions. Only QOM runs here.
            mcu = directory / "paused-mcu.bin"
            mcu.write_bytes(bytes(512 * 1024))
            for board in ("nikon-zf", "nikon-z63"):
                with self.subTest(board=board):
                    machine = f"{board},loader={loader},mcu-image={mcu},mcu-peer=off"
                    early = launch(f"{machine},mcu-mode-adc=1531", "-bios", bios)
                    self.assertNotEqual(early.returncode, 0, early.stderr)
                    self.assertIn("mcu-mode-adc requires a running native Zf MCU",
                                  early.stderr)
                    replies = self.paused_qmp(machine, bios, qom_get(MODE),
                                              qom_set(MODE, "1531"), qom_get(MODE))
                    self.assert_replies(replies[:1], "2048")
                    if board == "nikon-zf":
                        self.assert_replies(replies[1:], {}, "1531")
                    else:
                        self.assertIn("mcu-mode-adc requires a running native Zf MCU",
                                      replies[1]["error"]["desc"])
                        self.assert_replies(replies[2:], "2048")

    def test_cold_boot_directly_to_m_hud(self):
        parent = ROOT / ".local/runs/m4-1e"
        parent.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="mode-", dir=parent))
        print(f"Mode dial evidence: {run}", flush=True)
        with tempfile.TemporaryDirectory(dir=parent) as directory:
            directory = Path(directory)
            nand = directory / "nand.img"
            bayer = directory / "dx-bars.nz9raw1"
            card = directory / "card.img"
            shutil.copyfile(ROOT / ".local/m0-6/nand_prov.img", nand)
            make_dx_bayer.write_frame(bayer, pattern="bars", framed=True)
            make_blank_card(card)
            subprocess.run(["mkfs.fat", "-F", "32", card], check=True)
            with camera(f"{self.machine},mcu-mode-adc=1531", self.bios, nand, bayer,
                        card, run, lens=True) as monitor:
                self.assertEqual(monitor.get(MODE), "1531")
                boot_to_hud(monitor, bayer, run, 60, "M", lens=True)
                self.assertEqual(monitor.get(MODE), "1531")

        with (run / "qemu.log").open(errors="replace") as log:
            failures = [line.rstrip() for line in log if BAD_LOG.search(line)]
        self.assertFalse(failures, failures[:5])
        print("UNMODELLED/Z63_STOP/0x38 NACK hits=0", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
