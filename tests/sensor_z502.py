#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL integration tests for the Z50II C1.03 synthetic DX Bayer source."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import unittest

from smoke_z502 import QEMU, ROOT, SMP, command, launch, verified_images
import make_dx_bayer


class TestZ502DxSensor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.machine, cls.bios = verified_images()
        directory = cls.enterClassContext(tempfile.TemporaryDirectory(dir=ROOT / ".local"))
        cls.directory = Path(directory)

    def capture_machine(self, fixture):
        raw_path = str(fixture).replace(",", ",,")
        return f"{self.machine},z9-capture=on,z9-capture-raw={raw_path}"

    def test_rejects_full_frame_and_truncated_dx(self):
        width, height = 6048, 4032
        wrong = self.directory / "fx.nz9raw1"
        with wrong.open("wb") as stream:
            header = make_dx_bayer.NZ9RAW1.pack(
                b"NZ9RAW1\0", width, height, 14, 0, 0, 16383)
            stream.write(header)
            stream.truncate(len(header) + width * height * 2)

        truncated = self.directory / "truncated.nz9raw1"
        truncated.write_bytes(make_dx_bayer.nz9raw1_header() + bytes(1024))
        for fixture, message in (
            (wrong, "requires a 5600x3728 14-bit RGGB NZ9RAW1 input (41753632 bytes)"),
            (truncated, "invalid dimensions, CFA, range or length"),
        ):
            with self.subTest(fixture=fixture.name):
                result = launch(self.capture_machine(fixture), "-bios", self.bios,
                                requests=[{"execute": "qmp_capabilities"}])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(message, result.stderr)
                print(f"Rejected {fixture.name}: {message}", flush=True)

    def test_dx_bayer_geometry_and_brief_boot(self):
        fixture = self.directory / "dx-bars.nz9raw1"
        make_dx_bayer.write_frame(fixture, pattern="bars", framed=True, frame_id=0x12345678)
        self.assertTrue(make_dx_bayer.verify_frame(fixture))
        with fixture.open("rb") as stream:
            source_hash = hashlib.file_digest(stream, "sha256").hexdigest()

        args = command(self.capture_machine(fixture), SMP, "-bios", self.bios,
                       "-plugin", QEMU.with_name("libinsn.so"), "-d", "plugin")
        with tempfile.TemporaryFile(mode="w+t", dir=self.directory) as log:
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=log, text=True) as proc:
                watchdog = threading.Timer(45, proc.kill)
                watchdog.start()
                try:
                    self.qmp(proc, "qmp_capabilities")
                    state = json.loads(self.qmp(proc, "qom-get", {
                        "path": "/machine/z9lab", "property": "statistics-state",
                    }))
                    self.assertTrue(state["enabled"])
                    self.assertTrue(state["dx_sensor"])
                    self.assertEqual(
                        (state["source_width"], state["source_height"], state["source_bits"]),
                        (5600, 3728, 14),
                    )
                    self.assertEqual(state["source_samples"], 5600 * 3728)
                    self.assertEqual(state["source_sha256"], source_hash)

                    self.qmp(proc, "cont")
                    time.sleep(0.05)
                    self.assertTrue(self.qmp(proc, "query-status")["running"])
                    proc.communicate('{"execute":"quit"}\n', timeout=10)
                finally:
                    watchdog.cancel()
                    if proc.poll() is None:
                        proc.kill()
            log.seek(0)
            output = log.read()

        self.assertEqual(proc.returncode, 0, output[-2000:])
        self.assertNotIn("UNMODELLED", output.upper())
        self.assertNotIn("Z63_STOP", output.upper())
        counts = {int(cpu): int(count) for cpu, count in
                  re.findall(r"cpu (\d+) insns: (\d+)", output)}
        self.assertGreater(counts.get(0, 0), 0, output[-2000:])
        self.assertGreater(counts.get(4, 0), 0, output[-2000:])
        print(f"Loaded DX 5600x3728 14-bit RGGB, {state['source_samples']} samples",
              flush=True)
        print(f"DX brief boot: TCG instructions per CPU: {counts}; UNMODELLED=0 Z63_STOP=0",
              flush=True)

    def qmp(self, proc, action, arguments=None):
        request = {"execute": action, "id": action}
        if arguments is not None:
            request["arguments"] = arguments
        print(json.dumps(request), file=proc.stdin, flush=True)
        for line in proc.stdout:
            message = json.loads(line)
            if message.get("id") == action:
                self.assertIn("return", message)
                return message["return"]
        self.fail(f"QMP closed before {action} completed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
