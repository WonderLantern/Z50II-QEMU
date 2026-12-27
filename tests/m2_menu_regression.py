#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M2 cold-boot and native menu acceptance under WSL using QMP and stock NAND."""

import argparse
import hashlib
import math
from pathlib import Path
import subprocess
import tempfile
import time

from inputs_z502 import SETUP_MENU, press
from live_view_z502 import (LOG_CHECKS, board_log_counts, boot_to_hud, hud_signature,
                            is_shooting_hud, ppm_pixels, preview_pixels, run_test, wait_frame)
from smoke_z502 import QEMU, ROOT
from touch_eye_z502 import check_eye, set_input, state, wait_touch


ERRORS = (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired)


def tap(monitor, point, timeout):
    ready = wait_touch(monitor, "touch version handshake",
                       lambda s: s["ready"] and s["version_reads"], timeout)
    set_input(monitor, "touch", point)
    try:
        pressed = wait_touch(
            monitor, "touch press consumed",
            lambda s: s["count_reads"] > ready["count_reads"]
            and s["records_read"] == ready["records_read"] + 1 and not s["pending"],
            timeout,
        )
        time.sleep(0.2)
    finally:
        set_input(monitor, "touch", "up")
    released = wait_touch(
        monitor, "touch release consumed",
        lambda s: s["count_reads"] > pressed["count_reads"]
        and s["records_read"] == pressed["records_read"] and not s["pending"],
        timeout,
    )
    print(f"PASS touch {point}/up: count reads +{released['count_reads'] - ready['count_reads']}, "
          f"contact records +{released['records_read'] - ready['records_read']}", flush=True)


class Walk:
    def __init__(self, monitor, run, timeout):
        self.monitor = monitor
        self.run = run
        self.timeout = timeout
        self.rows = []

    def frame(self, label, expected, action=None, *, frame_key=None):
        path = self.run / f"{label}.ppm"
        action_name = action or "observe"
        matches = expected if callable(expected) else lambda value: value.startswith(expected)

        try:
            if action:
                press(self.monitor, action)
            actual = wait_frame(self.monitor, path, label, matches, self.timeout,
                                samples=3, frame_key=frame_key)
        except ERRORS:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.exists() else "-"
            self.rows.append((action_name, label, digest, "FAIL"))
            raise
        self.rows.append((action_name, label, actual[:12], "PASS"))
        return frame_key(ppm_pixels(path.read_bytes())) if frame_key else actual

    def table(self):
        print("\nAction | UI checkpoint | PPM SHA-256 prefix | Result")
        for row in self.rows:
            print(" | ".join(row))


I_MENU = "e0e7ae4b8444d5538b2262d98273cfa1cf223da6f7fe3cb72d8462bbb6f9b923"
DEFAULT_HUD = "db35bf0e54b7dfb136cb743d527714bc8e4437a3236eeafc8b96e34a53c8191d"
DX_CENTER = "5b0681dbbaacb2a9286315daefc73b4a871822e485f394184389d8a9c5762364"
SIMPLIFIED_HUD = "c30b128cb15e2d115ea16b7c39a4d4bae1dfa7005bc784162b29d88c58295444"
INFO_DISPLAY = "5924d70732a8ef5a71a048d78d2fec94cb8ade37e631e2bdd5f95f70617847d0"
DETAILED_HUD = "e2bbbd916d9cdffe3a824e2243a0ed86afadc1d0de3f316b8ed88983cdae32bb"
USB_ON = "eaa2de8556148c2ea141feafe5cd71ace3977b790f279639f1fdbf3250b6f8bf"
USB_OFF = "d7cbee56fbd31ce232583f10518d2123127e49207eb05b258ac93487e3f7f5b5"


def controls(walk):
    walk.frame("i-menu", I_MENU, "i")
    walk.frame("i-close-hud", is_shooting_hud, "i")


def display_modes(walk):
    walk.frame("disp-standard", DEFAULT_HUD, frame_key=hud_signature)
    first = walk.frame("disp-first", (DEFAULT_HUD, SIMPLIFIED_HUD), "disp",
                       frame_key=hud_signature)
    # From the cold HUD, the first press can leave the standard scanout in place.
    if first == DEFAULT_HUD:
        walk.frame("disp-simplified", SIMPLIFIED_HUD, "disp", frame_key=hud_signature)
    for label, signature in (("disp-information", INFO_DISPLAY), ("disp-detailed", DETAILED_HUD)):
        walk.frame(label, signature, "disp", frame_key=hud_signature)
    print("PASS 4 distinct native DISP modes observed", flush=True)
    walk.frame("disp-wrap-standard", DEFAULT_HUD, "disp", frame_key=hud_signature)


def setting(walk):
    walk.frame("setup-open", SETUP_MENU, "menu")
    for label, digest in (
        ("reset-all-settings", "b1944e803b2a"),
        ("save-load-settings", "5ff6c2022b49"),
        ("empty-slot-release-lock", "a4bcf3d57118"),
        ("photo-power-saving", "877eea8be185"),
        ("usb-power-on", USB_ON),
    ):
        walk.frame(label, digest, "up")
    walk.frame("usb-power-off", USB_OFF, "right")
    tap(walk.monitor, "627:145", walk.timeout)
    walk.frame("usb-power-on-after-tap", USB_ON)
    walk.frame("usb-power-off-final", USB_OFF, "right")
    walk.frame("setup-tab-after-menu", "7201e50e1daf", "menu")
    walk.frame("settings-menu-exit", is_shooting_hud, "menu")


def tabs(walk):
    walk.frame("setup-open", SETUP_MENU, "menu")
    for key, label, digest in (
        ("left", "setup", "781242eccf98"),
        ("down", "network", "674232d0a7d7"),
        ("down", "my-menu", "5dd07b5904be"),
        ("up", "network-return", "674232d0a7d7"),
        ("up", "setup-return", "781242eccf98"),
        ("up", "playback", "c9f864b864f5"),
        ("up", "custom-settings", "8d8ee65bc7cd"),
        ("up", "video-shooting", "4e53740824c2"),
    ):
        walk.frame(label, digest, key)

    walk.frame("photo-shooting", "db5b1bc72b3c1270374e0fa894c76cc296bc531705427c57c45643f0ba25998d",
               "up")


def eye_sensor(walk):
    # GPIO transitions can succeed even if the display stops updating.
    check_eye(walk.monitor)
    time.sleep(1)
    status = state(walk.monitor, "zf-eye-state")
    if status["unsupported_reads"] or status["unsupported_writes"]:
        raise RuntimeError(f"eye sensor fault after near/far: {status}")
    walk.frame("eye-far-i-redraw", I_MENU, "i")
    walk.frame("eye-far-hud", is_shooting_hud, "i")


def interaction(seed, timeout, run, exercise):
    run.mkdir()
    problems = []

    def check(monitor, directory, limit):
        boot_to_hud(monitor, directory, limit)
        walk = Walk(monitor, directory, limit)
        try:
            exercise(walk)
        except ERRORS as error:
            problems.append(str(error))
        finally:
            walk.table()

    print(f"\n{run.name}", flush=True)
    try:
        run_test(seed, timeout, run, check=check)
    except ERRORS as error:
        problems.append(f"QEMU: {error}")
    try:
        counts, strobes = board_log_counts(run / "qemu.log")
        print(f"{run.name} log: {counts}, zero-bitmap strobes={strobes}", flush=True)
        if any(counts.values()):
            problems.append(f"QEMU log: {counts}")
    except OSError as error:
        problems.append(f"QEMU log: {error}")
    return [f"{run.name}: {problem}" for problem in problems]


def regression(seed, timeout, parent):
    boots = []
    problems = []
    for number in range(1, 4):
        run = parent / f"boot-{number}"
        run.mkdir()
        print(f"\nCold boot {number}/3", flush=True)

        def check(monitor, directory, limit):
            try:
                boot_to_hud(monitor, directory, limit)
                pixels = ppm_pixels((directory / "released.ppm").read_bytes())
                preview = preview_pixels(pixels)
                row["hud"] = hud_signature(pixels)
                row["center"] = hashlib.sha256(preview).hexdigest()
                if row["center"] != DX_CENTER:
                    raise RuntimeError("DX Live View did not show the expected non-black colorbars")

            except ERRORS as error:
                problems.append(f"boot {number} checkpoint: {error}")

        row = {"hud": None, "exit": None}
        try:
            run_test(seed, timeout, run, check=check)
            row["exit"] = 0
        except ERRORS as error:
            problems.append(f"boot {number} QEMU: {error}")

        try:
            counts, row["strobes"] = board_log_counts(run / "qemu.log")
            row.update(counts)
            if any(counts.values()):
                problems.append(f"boot {number} log: {counts}")
        except OSError as error:
            problems.append(f"boot {number} log: {error}")
        boots.append(row)

    print("\nBoot | HUD SHA-256 prefix | DX center prefix | Exit | NACK bank 0 | "
          "NACK bank 3 | UNMODELLED | Z63_STOP | Zero-bitmap strobes | Result")
    for number, row in enumerate(boots, 1):
        hud = (row["hud"] or "-")[:12]
        center = row.get("center", "-")[:12]
        counts = " | ".join(str(row.get(label, "-")) for label in LOG_CHECKS)
        exit_code = row["exit"] if row["exit"] is not None else "-"
        passed = (row["hud"] == DEFAULT_HUD and row.get("center") == DX_CENTER
                  and row["exit"] == 0 and all(row.get(label) == 0 for label in LOG_CHECKS))
        print(f"{number} | {hud} | {center} | {exit_code} | {counts} | "
              f"{row.get('strobes', '-')} | {'PASS' if passed else 'FAIL'}")
    if {row["hud"] for row in boots} != {DEFAULT_HUD}:
        problems.append("three identical native HUD frames required")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img",
                        help="provisioned NAND template copied afresh for each boot")
    parser.add_argument("--timeout", type=float, default=45, help="seconds per QMP checkpoint")
    args = parser.parse_args()
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error(f"build QEMU and supply the local NAND seed ({args.nand_seed})")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    runs = ROOT / ".local/runs/m2-3"
    runs.mkdir(parents=True, exist_ok=True)
    parent = Path(tempfile.mkdtemp(prefix="regression-", dir=runs))
    problems = regression(args.nand_seed, args.timeout, parent)
    # Start the DISP cycle from cold shooting HUD, as in the live HUD audit.
    for label, exercise in (("menu-tabs", tabs), ("settings-touch", setting),
                            ("hud-controls", controls), ("disp-modes", display_modes),
                            ("eye-sensor", eye_sensor)):
        problems.extend(interaction(args.nand_seed, args.timeout, parent / label, exercise))
    print(f"Local evidence: {parent}", flush=True)
    if problems:
        parser.exit(1, "\n".join(f"FAIL {problem}" for problem in problems) + "\n")
    print("PASS M2-3 menu regression")


if __name__ == "__main__":
    main()
