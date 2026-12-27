#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check Z50II touch and eye input after an Err-free DX Live View boot."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time

from live_view_z502 import QOM, boot_to_hud, check_board_log, run_test
from smoke_z502 import QEMU, ROOT


def state(monitor, name):
    return json.loads(monitor.get(name))


def wait_touch(monitor, description, predicate, timeout):
    deadline = time.monotonic() + timeout
    while True:
        current = state(monitor, "z502-touch-state")
        if predicate(current):
            return current
        status = monitor.request("query-status")
        if not status["running"]:
            raise RuntimeError(f"{description}: guest stopped ({status['status']})")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{description}: touch state {current}")
        time.sleep(0.1)


def set_input(monitor, name, value):
    monitor.request("qom-set", **QOM, property=name, value=value)
    if monitor.get(name) != value:
        raise RuntimeError(f"{name} did not retain {value!r}")


def check_eye(monitor):
    before = state(monitor, "zf-eye-state")
    if (not before["enabled"] or not before["i2c_starts"] or not before["i2c_writes"]
            or before["unsupported_reads"] or before["unsupported_writes"]):
        raise RuntimeError(f"eye sensor I2C did not initialize cleanly: {before}")

    set_input(monitor, "eye-near", True)
    near = state(monitor, "zf-eye-state")
    set_input(monitor, "eye-near", False)
    far = state(monitor, "zf-eye-state")
    if (not near["near"] or far["near"] or far["changes"] != before["changes"] + 2
            or not near["measurement_enabled"] or near["level"] != 0 or far["level"] != 1
            or far["line"] != 13):
        raise RuntimeError(f"unexpected eye sensor input: near {near}, far {far}")

    print(f"PASS eye-near/far, GPIO3.13={near['level']}/{far['level']}, "
          f"measurement_enabled={near['measurement_enabled']}, "
          f"bank 3 0x38 starts={before['i2c_starts']} writes={before['i2c_writes']}",
          flush=True)


def mt_event(slot, kind, axis="x", value=0):
    return {"type": "mtt", "data": {"type": kind, "slot": slot,
                                   "tracking-id": slot, "axis": axis, "value": value}}


def check_multitouch(monitor, before, timeout):
    events = []
    for slot, x in ((0, 13000), (8, 20000)):
        events.extend((mt_event(slot, "begin"), mt_event(slot, "data", "x", x),
                       mt_event(slot, "data", "y", 16000)))
    monitor.request("input-send-event", events=events)
    pressed = wait_touch(
        monitor, "two QEMU contacts read over I2C",
        lambda s: s["records_read"] == before["records_read"] + 2 and not s["pending"],
        timeout,
    )
    monitor.request("input-send-event", events=[mt_event(slot, "end") for slot in (0, 8)])
    wait_touch(
        monitor, "QEMU multi-touch release read over I2C",
        lambda s: s["count_reads"] > pressed["count_reads"]
        and s["records_read"] == pressed["records_read"] and not s["pending"], timeout,
    )
    print("PASS QEMU multi-touch slots 0 and 8, two I2C records and release", flush=True)


def check_touch_eye(monitor, run, timeout):
    boot_to_hud(monitor, run, timeout)

    ready = wait_touch(
        monitor, "touch version handshake",
        lambda s: s["ready"] and s["version_reads"], timeout,
    )
    print(f"PASS 0xA6 version reads={ready['version_reads']}, "
          f"0x8A health reads={ready['health_reads']}", flush=True)

    set_input(monitor, "touch", "360:240")
    pressed = wait_touch(
        monitor, "touch press delivered over I2C",
        lambda s: s["count_reads"] > ready["count_reads"]
        and s["records_read"] > ready["records_read"] and not s["pending"], timeout,
    )
    set_input(monitor, "touch", "up")
    released = wait_touch(
        monitor, "touch release delivered over I2C",
        lambda s: s["count_reads"] > pressed["count_reads"]
        and s["records_read"] == pressed["records_read"] and not s["pending"], timeout,
    )
    print(f"PASS touch 360:240/up via EXT_INT_14, "
          f"0x02 reads +{released['count_reads'] - ready['count_reads']}, "
          f"0x03 records +{released['records_read'] - ready['records_read']}", flush=True)

    check_multitouch(monitor, released, timeout)

    # Proximity can switch the display and power down the rear touch panel.
    check_eye(monitor)
    time.sleep(1)
    after = state(monitor, "zf-eye-state")
    if (after["unsupported_reads"] or after["unsupported_writes"]
            or not monitor.request("query-status")["running"]):
        raise RuntimeError(f"guest or eye sensor fault after touch: {after}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img")
    parser.add_argument("--timeout", type=float, default=45, help="seconds per checkpoint")
    args = parser.parse_args()
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error(f"build QEMU and supply the local NAND seed ({args.nand_seed})")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    runs = ROOT / ".local/runs"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="touch-eye-", dir=runs))
    try:
        run_test(args.nand_seed, args.timeout, run, check=check_touch_eye)
        check_board_log(run / "qemu.log")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"FAIL {error}\nLocal evidence: {run}\n")

    print(f"Local evidence: {run}")


if __name__ == "__main__":
    main()
