#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""WSL integration checks. Stay paused unless --count requests a short TCG run."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import verify_inputs  # noqa: E402

QEMU = ROOT / ".local/build/qemu-system-aarch64"
MACHINE = "nikon-z502-c103"
SMP = "4,maxcpus=5"
WIRES = "B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7"
COUNT = "--count" in sys.argv
RELEASED_PINS = ("G0=1,G1=1,G2=1,G3=0,G4=0,C5=0,F6=1,A7=1,C8=1,"
                 "E9=1,C12=1,F13=1,B15=1,G10=1,G13=1,F5=1,F0=1,B1=1,D13=1,D5=1")


def command(machine, smp, *args):
    return [QEMU, "-machine", machine, "-accel", "tcg", "-smp", smp, "-S",
            "-display", "none", "-nodefaults", "-qmp", "stdio", *args]


def launch(machine, *args, smp=SMP, requests=()):
    return subprocess.run(
        command(machine, smp, *args),
        input="".join(json.dumps(req) + "\n" for req in requests),
        text=True, capture_output=True, timeout=45,
    )


def verified_images(*, test_mcu=None):
    config = ROOT / ".local/config.json"
    report = verify_inputs.verify_and_prepare(ROOT / "config/firmware-c103.json", config)
    if not report["ok"]:
        raise ValueError(report["errors"])
    nor = report["nor"]
    actual = verify_inputs.sha256_file(Path(report["modules"]["snor_user"]["path"]))
    expected = verify_inputs.sha256_slice(Path(nor["path"]), int(nor["snor_user_offset"], 16),
                                          nor["snor_user_length"])
    if actual != expected:
        raise ValueError("SNOR_USER slice mismatch")
    paths = {key: item["path"].replace(",", ",,") for key, item in report["modules"].items()
             if key in ("ex", "loader", "snor_user")}
    machine = (f"{MACHINE},mcu-image={test_mcu or paths['ex']},loader={paths['loader']},"
               f"snor-user={paths['snor_user']}")
    return machine, report["modules"]["eg"]["path"]


class TestMachine(unittest.TestCase):
    def test_rejected_options(self):
        for option in ("mcu-peer", "gfx-skip-unmodelled", "image-in-dram"):
            with self.subTest(option=option):
                res = launch(f"{MACHINE},{option}=on")
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertIn("forbids", res.stderr)
        for smp, message in (("4", "requires -smp"), (SMP, "requires mcu-image")):
            res = launch(MACHINE, smp=smp)
            self.assertEqual(res.returncode, 1, res.stderr)
            self.assertIn(message, res.stderr)
        res = launch(f"{MACHINE},mcu-image={__file__}")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("requires mcu-image", res.stderr)

    def test_paused_real_inputs(self):
        machine, bios = verified_images()
        cpus = {f"/machine/a53-cluster/cpu[{i}]": "cortex-a53-arm-cpu" for i in range(4)}
        cpus["/machine/z63-mcu-cluster/z63-mcu-armv7m/cpu"] = "cortex-m4-arm-cpu"
        props = {"mcu-peer": False, "image-in-dram": False, "gfx-skip-unmodelled": False,
                 "mcu-wires": WIRES, "mcu-spi-peer": "1:0+4:1", "mcu-pins": RELEASED_PINS,
                 "mcu-keys": "", "battery-standin": False}
        reqs = [{"execute": name, "id": name}
                for name in ("qmp_capabilities", "query-status", "query-cpus-fast")]
        for path in cpus:
            reqs.append({"execute": "qom-get", "id": path,
                         "arguments": {"path": path, "property": "type"}})
        for name in props:
            reqs.append({"execute": "qom-get", "id": name,
                         "arguments": {"path": "/machine", "property": name}})
        for timer in range(1, 15):
            for prop in ("clock-frequency", "cc-min-ns"):
                reqs.append({"execute": "qom-get", "id": f"{timer}-{prop}",
                             "arguments": {"path": f"/machine/z63-mcu-tim{timer}",
                                           "property": prop}})
        for index in (0, 4):
            reqs.append({"execute": "human-monitor-command", "id": f"reset-{index}",
                         "arguments": {"command-line": "info registers", "cpu-index": index}})
        reqs.append({"execute": "quit", "id": "quit"})
        res = launch(machine, "-bios", bios, requests=reqs)
        self.assertEqual(res.returncode, 0, res.stderr)
        replies = {}
        for line in res.stdout.splitlines():
            msg = json.loads(line)
            self.assertNotIn("error", msg)
            if "id" in msg:
                replies[msg["id"]] = msg["return"]
        self.assertFalse(replies["query-status"]["running"])
        self.assertCountEqual([c["qom-path"] for c in replies["query-cpus-fast"]], cpus)
        for name, expected in (cpus | props).items():
            self.assertEqual(replies[name], expected, name)
        self.assertIn("(50000000 Hz,", res.stderr)
        for timer in range(1, 15):
            self.assertEqual(replies[f"{timer}-clock-frequency"], 50_000_000)
            self.assertEqual(replies[f"{timer}-cc-min-ns"], 1_000_000 if timer == 10 else 10_000)
        # C1.03 identity manifest: EG XIP base, EX stack and Thumb reset vector.
        self.assertIn("PC=0000000040160000", replies["reset-0"])
        self.assertIn("R13=20000c08", replies["reset-4"])
        self.assertIn("R15=080002b4", replies["reset-4"])
        self.assertIn("quit", replies)

    def test_cli_overrides(self):
        machine, bios = verified_images()
        # Paused property round-trip only.
        overrides = {"mcu-wires": "B14=a3:2", "mcu-spi-peer": "1:0",
                     "mcu-pins": "C5=0", "mcu-keys": "menu+ok"}
        reqs = [{"execute": "qmp_capabilities"}]
        for key, value in overrides.items():
            machine += f",{key}={value}"
            reqs.append({"execute": "qom-get", "id": key,
                         "arguments": {"path": "/machine", "property": key}})
        reqs.extend((
            {"execute": "qom-set", "id": "runtime-pins", "arguments": {
                "path": "/machine", "property": "mcu-pins", "value": "G0=1"}},
            {"execute": "qom-set", "id": "invalid-keys", "arguments": {
                "path": "/machine", "property": "mcu-keys", "value": "full+unknown"}},
        ))
        for key in ("mcu-pins", "mcu-keys"):
            reqs.append({"execute": "qom-get", "id": f"after-{key}",
                         "arguments": {"path": "/machine", "property": key}})
        reqs.append({"execute": "quit"})
        res = launch(machine, "-bios", bios, requests=reqs)
        self.assertEqual(res.returncode, 0, res.stderr)
        messages = [json.loads(line) for line in res.stdout.splitlines()]
        replies = {m["id"]: m for m in messages if "id" in m}
        for key, value in overrides.items():
            self.assertEqual(replies[key]["return"], value)
        self.assertEqual(replies["runtime-pins"]["return"], {})
        self.assertIn("invalid Z50II key list", replies["invalid-keys"]["error"]["desc"])
        self.assertEqual(replies["after-mcu-pins"]["return"], "G0=1")
        self.assertEqual(replies["after-mcu-keys"]["return"], "menu+ok")

    def test_gfx_op2_cross_window(self):
        # Synthetic device test. Keep the guest paused for all QTest accesses.
        machine, bios = verified_images()
        src = 0xa1ffffff8
        tgt, alpha = 0xa00002000, 0xa00003000
        fifo_a, fifo_b = 0x15540000, 0x15540060
        writes = [
            # Group 15 read windows at bus 0x40000000 and 0x60000000.
            "writel 0x140d0054 2", "writel 0x140d0090 0x20000000",
            "writel 0x140d0094 2",
            # Two RGBA rows with a third pixel of padding in each row.
            f"write {src:#x} 24 0x1000001120000022deadbeef3000003340000044deadbeef",
            f"memset {tgt:#x} 16 0xcc", f"memset {alpha:#x} 8 0xcc",
        ]
        registers = {
            0x20: [0x40002000, (4 << 16) | 0x72],
            0x2a: [0x40003000, 0xffffffff],
            0x4b2: [0x5ffffff8, (3 << 16) | 2, 3],
            0x901: [512, 0, 0, 0, 0, 0, 0, 0, 0],  # Y = R/2, U = V = 128
        }
        for reg, words in registers.items():
            header = 0x48000000 | (reg << 12) | len(words)
            writes.extend(f"writel {fifo_a:#x} {word:#x}" for word in (header, *words))
        # 2x2, unit scale. A payload word equaling the header is still data.
        packet = (0x2000, 0, 0x10001, 0x2000, 0x10001, 0xfffff800, 0, 0, 0, 0, 0x800)
        writes.extend(f"writel {fifo_b:#x} {word:#x}" for word in packet)
        reads = [f"read {tgt:#x} 16", f"read {alpha:#x} 8"]
        cmd = [QEMU, "-machine", machine, "-accel", "tcg", "-smp", SMP, "-S",
               "-display", "none", "-nodefaults", "-bios", bios,
               "-qtest", "stdio", "-qtest-log", "/dev/null"]
        with tempfile.TemporaryFile(mode="w+t", dir=ROOT / ".local") as log:
            with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=log, text=True) as proc:
                watchdog = threading.Timer(45, proc.kill)
                watchdog.start()
                try:
                    proc.stdin.write("\n".join(writes + reads) + "\n")
                    proc.stdin.flush()
                    replies = [proc.stdout.readline().strip() for _ in writes + reads]
                finally:
                    watchdog.cancel()
                    proc.kill()
            log.seek(0)
            output = log.read()
        self.assertEqual(replies, ["OK"] * len(writes) + [
            "OK 0x08108080cccccccc18208080cccccccc", "OK 0x1122cccc3344cccc",
        ], output)

    @unittest.skipUnless(COUNT, "pass --count to execute the guest briefly")
    def test_tcg_execution(self):
        machine, bios = verified_images()
        cmd = command(machine, SMP, "-bios", bios, "-plugin", QEMU.with_name("libinsn.so"),
                      "-d", "plugin")
        with tempfile.TemporaryFile(mode="w+t", dir=ROOT / ".local") as log:
            with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=log, text=True) as proc:
                watchdog = threading.Timer(45, proc.kill)
                watchdog.start()
                try:
                    for action in ("qmp_capabilities", "cont"):
                        print(json.dumps({"execute": action}), file=proc.stdin, flush=True)
                        for line in proc.stdout:
                            msg = json.loads(line)
                            self.assertNotIn("error", msg)
                            if "return" in msg:
                                break
                        else:
                            self.fail(f"QMP closed before {action} completed")
                    time.sleep(0.02)
                    proc.communicate('{"execute":"quit"}\n', timeout=10)
                finally:
                    watchdog.cancel()
                    if proc.poll() is None:
                        proc.kill()
            log.seek(0)
            output = log.read()
        self.assertEqual(proc.returncode, 0, output[-1200:])
        counts = {int(i): int(n) for i, n in re.findall(r"cpu (\d+) insns: (\d+)", output)}
        print(f"TCG instructions per CPU: {counts}", flush=True)
        self.assertGreater(counts[0], 0)
        self.assertGreater(counts[4], 0)


if __name__ == "__main__":
    if COUNT:
        sys.argv.remove("--count")
    unittest.main(verbosity=2)
