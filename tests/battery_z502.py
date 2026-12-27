#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify the Z50II C1.03 stock HUD and synthetic battery report consumption."""

import argparse
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import tempfile

from live_view_z502 import (LOG_CHECKS, LOW_BATTERY, board_log_counts,  # noqa: F401
                            boot_to_hud, run_test)
from sd_z502 import qtest_reads
from smoke_z502 import QEMU, RELEASED_PINS, ROOT, verified_images

TARGET = ("Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 "
          "family=4 route=2 kind=3 len=112 count=1 index=1 sum=ok")
REPORT = re.compile(r"ZF_BATTERY_STANDIN: report \d+ replaced112B family4/route2/kind3;")
SENSORIF_SNAPSHOTS = (0x1508004C, 0x15080058)
BATTERY_FIELDS = (
    (0x0A03CAEE1C, 100),   # Battery service percentage
    (0x0A03CAEE94, 8200),  # Decoded report voltage in mV
)


def check_boot(monitor, run, timeout, *, enabled):
    boot_to_hud(monitor, run, timeout)
    if enabled:
        for address, expected in BATTERY_FIELDS:
            reply = monitor.request("human-monitor-command", **{
                "command-line": f"xp /1wx {address:#x}",
            })
            if not re.fullmatch(rf"0*{address:x}:\s+0x0*{expected:x}\s*", reply):
                raise RuntimeError(f"battery field at {address:#x}: expected {expected}, got {reply.strip()}")
        print("PASS EG battery service 100%, decoded SPI4 voltage field 8200 mV", flush=True)

    if monitor.get("battery-standin") is not enabled:
        raise RuntimeError("battery-standin did not retain the requested value")
    if monitor.get("mcu-pins") != RELEASED_PINS or monitor.get("mcu-keys") != "":
        raise RuntimeError("unexpected released pin levels or held keys")
    print(f"PASS battery-standin={'on' if enabled else 'off'}, default D13=1", flush=True)


def check_log(path, *, enabled):
    fault_counts, idle_strobes = board_log_counts(path)
    counts = Counter()
    previous = ""
    with path.open(encoding="utf-8", errors="replace") as log:
        for line in log:
            if TARGET in line:
                counts["target"] += 1
            if REPORT.search(line):
                counts["reports"] += 1
                counts["matched"] += TARGET in previous
            previous = line

    faults = f"{fault_counts}, zero-bitmap strobes={idle_strobes}"
    required_zero = ("UNMODELLED", "Z63_STOP") if enabled else LOG_CHECKS
    if any(fault_counts[name] for name in required_zero):
        raise RuntimeError(f"QEMU log faults: {faults}")

    if enabled:
        if not counts["matched"]:
            raise RuntimeError(f"expected a valid SPI4 stand-in report, got {dict(counts)}")
        print(f"PASS SPI4/serial1 EX->EG family=4 route=2 kind=3 len=112 sum=ok; "
              f"stand-in reports={counts['reports']}, matched={counts['matched']}; {faults}",
              flush=True)
        return

    if counts["reports"]:
        raise RuntimeError(f"stand-in rewrote {counts['reports']} frames while off")
    print(f"PASS {faults}; valid battery frames={counts['target']}, "
          f"stand-in reports={counts['reports']}", flush=True)


def check_sensorif():
    machine, bios = verified_images()
    reads, log = qtest_reads(machine, bios, cmds=[
        f"readl {address:#x}" for address in SENSORIF_SNAPSHOTS
    ])
    if (len(reads) != len(SENSORIF_SNAPSHOTS)
            or any(not reply.startswith("OK ") or int(reply.split()[1], 16) != 0
                   for reply in reads)
            or any(re.search(LOG_CHECKS[name], log, re.I) for name in ("UNMODELLED", "Z63_STOP"))):
        raise RuntimeError(f"unexpected QTest Sensor-IF snapshot reads {reads!r}\n{log}")
    print("PASS QTest Sensor-IF readl 0x1508004c=0, 0x15080058=0", flush=True)

    for op, address in (("write", SENSORIF_SNAPSHOTS[0]),
                        ("write", SENSORIF_SNAPSHOTS[1]),
                        ("read", 0x150801F0)):
        cmd = f"writel {address:#x} 0x1" if op == "write" else f"readl {address:#x}"
        _, log = qtest_reads(machine, bios, cmds=[cmd])
        if not re.search(rf"SENSOR-IF unmodeled {op}\s+addr={address:#011x}\b", log):
            raise RuntimeError(f"QTest {cmd}: expected a SENSOR-IF stop\n{log}")
    print("PASS QTest Sensor-IF writes and unknown read still stop", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img",
                        help="local M0-6 stock LI NAND fixture to copy")
    parser.add_argument("--timeout", type=float, default=45, help="seconds per frame checkpoint")
    args = parser.parse_args()
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error(f"build QEMU and supply the local NAND seed ({args.nand_seed})")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    runs = ROOT / ".local/runs"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="battery-", dir=runs))
    for enabled in (False, True):
        mode = "on" if enabled else "off"
        session = run / mode
        session.mkdir()
        try:
            run_test(args.nand_seed, args.timeout, session,
                     machine_options=(f"battery-standin={mode}",),
                     env={**os.environ, "Z502_TRACE_FRAMES": "1"},
                     check=lambda monitor, dest, timeout: check_boot(
                         monitor, dest, timeout, enabled=enabled))
            check_log(session / "qemu.log", enabled=enabled)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            parser.exit(1, f"FAIL battery-standin={mode}: {error}\nLocal evidence: {session}\n")
    try:
        check_sensorif()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"FAIL {error}\nLocal evidence: {run}\n")
    print(f"Local evidence: {run}")


if __name__ == "__main__":
    main()
