#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Cold-boot input acceptance using the local M0-6 NAND seed and QMP scanout."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import time

from live_view_z502 import Monitor, boot_to_hud, check_board_log, run_test, wait_frame
from smoke_z502 import QEMU, ROOT

# Historical Err prefixes remain available to the still-capture probe.
ERR = ("84adbe84e6da", "1a5a1a84d29c")
SETUP_MENU = "b646f1ad1b44c6a5f4a1389738cd24c3451a71172296d082005e46488d8119d5"


def press(monitor, key):
    monitor.keys(key)
    try:
        time.sleep(0.8 if key == "menu" else 0.25)
    finally:
        monitor.keys("")
    # The MCU and redraw pipeline need time between released keys.
    time.sleep(1.6)


def check_input_sequence(monitor, run, timeout):
    boot_to_hud(monitor, run, timeout)
    press(monitor, "menu")
    wait_frame(monitor, run / "menu.ppm", "menu opened the setup screen after release",
               lambda signature: signature == SETUP_MENU, timeout, samples=3)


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
    run = Path(tempfile.mkdtemp(prefix="inputs-", dir=runs))
    try:
        run_test(args.nand_seed, args.timeout, run, check=check_input_sequence)
        check_board_log(run / "qemu.log")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"FAIL {error}\nLocal evidence: {run}\n")
    print(f"Local evidence: {run}")


if __name__ == "__main__":
    main()
