#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Three paired RAW + Normal releases using the native C1.03 menu in WSL."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import m3_lens_sd_lv as lv
from m4_still_live_probe import SILENT_OFF, SILENT_ON, setup_menu
from sd_export import export

PHOTO_TAB = "a8de61988b9bd32a60c0bfa8cdd0dd4075a60dac55534ea3c8bb5ca4d9361837"
QUALITY = "9ad38fd3ee4ee31b2b3b3150f65219d29001d81caa7f9e3c55540c7709ac2808"

PAIRED = "75a3d838442afa30fe47bd2888d63f234e1c2c632bc7e9b2a8fbdf710938d13e"


def state(monitor, name):
    return json.loads(monitor.request("qom-get", path="/machine/z9lab", property=name))


def touch(monitor, x, y):
    monitor.request("qom-set", path="/machine", property="touch", value=f"{x}:{y}")
    try:
        time.sleep(0.25)
    finally:
        monitor.request("qom-set", path="/machine", property="touch", value="up")
    time.sleep(0.75)


def tap(monitor, key):
    monitor.keys(key)
    try:
        time.sleep(0.15)
    finally:
        monitor.keys("")
    time.sleep(0.25)


def configure(monitor, run):
    tap(monitor, "menu")
    frame = run / "setup.ppm"
    lv.watch(monitor, frame, lambda _, p: setup_menu(p), 15)
    for _ in range(16):
        digest = hashlib.sha256(frame.read_bytes()).hexdigest()
        if digest == SILENT_ON:
            break
        tap(monitor, "right" if digest == SILENT_OFF else "up")
        lv.watch(monitor, frame, lambda d, p: d != digest and setup_menu(p), 10)
    else:
        raise RuntimeError("Silent Mode ON not confirmed")
    touch(monitor, 35, 40)
    lv.watch(monitor, run / "photo.ppm", lambda d, _: d == PHOTO_TAB, 10)
    touch(monitor, 527, 374)
    lv.watch(monitor, run / "quality.ppm", lambda d, _: d == QUALITY, 10)
    touch(monitor, 252, 143)  # RAW + JPEG/HEIF Normal (SDR)
    lv.watch(monitor, run / "selected.ppm", lambda d, _: d == PAIRED, 10)
    tap(monitor, "menu")
    time.sleep(0.5)
    tap(monitor, "menu")


def live(monitor, run, index):
    def ready(_, pixels):
        return (lv.shooting_hud(pixels) and
                hashlib.sha256(lv.preview_pixels(pixels)).hexdigest() == lv.DX_BARS)

    # A stale HUD can survive a stalled reset. Check the clock and W1C activity too.
    lv.watch(monitor, run / f"live-{index}.ppm", ready, 20, samples=2)
    lv.check_live_channel(monitor, 3)


def release(monitor, run, index):
    resets = state(monitor, "primary-reset-state")["completed"]
    try:
        monitor.keys("half")
        time.sleep(1)
        monitor.keys("half+full")
        time.sleep(0.5)
    finally:
        monitor.keys("")
    deadline = time.monotonic() + 65
    previous = None
    while time.monotonic() < deadline:
        time.sleep(0.65)
        photo = run / f"release-{index}.ppm"
        ppm = monitor.screendump(photo)
        lv.reject_error_frame(ppm, hashlib.sha256(ppm).hexdigest(), photo.stem)
        channel = state(monitor, "event1508-channel-state")
        raw = state(monitor, "primary-d980-single-frame-state")
        he = state(monitor, "engine152c-he-still-state")
        jpeg = state(monitor, "engine15e2-jpeg-state")
        reset = state(monitor, "primary-reset-state")
        current = (raw["frames"], he["jobs"], he["acks"], he["stop_acks"],
                   jpeg["jobs"], channel["timing_active"], reset["completed"])
        if current != previous:
            print(f"release {index}: D980, HE, ACK, STOP ACK, JPEG, clock, resets = {current}", flush=True)
            previous = current
        if (current[:4] == (index,) * 4 and raw["epoch"] == raw["completed_epoch"] == index
                and raw["requests"] == index and not raw["cancelled"]
                and not he["pending"] and not he["stop_pending"]
                and jpeg["jobs"] >= index * 22 and not jpeg["requested"]
                and channel["timing_active"] and not raw["armed"] and not reset["stage"]
                and reset["completed"] >= resets + 2):
            # Do not accept the live frame from immediately before the still reset.
            time.sleep(1.5)
            live(monitor, run, index)
            snapshot = {key: state(monitor, key) for key in (
                "primary-reset-state", "event1508-channel-state", "primary-d980-single-frame-state",
                "engine152c-request-state", "engine152c-he-still-state", "engine15e2-jpeg-state",
                "engine150c-state", "raw-pipeline-state")}
            (run / f"shot-{index}.json").write_text(json.dumps(snapshot, indent=2))
            return
    raise RuntimeError(f"release {index} did not complete: {previous}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sd-seed", type=Path, required=True)
    parser.add_argument("--nand-seed", type=Path, required=True)
    args = parser.parse_args()
    parent = lv.ROOT / ".local/runs/m4-final"
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(dir=parent))
    print(run, flush=True)
    card, nand = run / "card.img", run / "nand.img"
    subprocess.run([lv.QEMU.with_name("qemu-img"), "convert", "-f", "raw", "-O", "raw",
                    "-S", "4k", args.sd_seed, card], check=True)
    lv.inspect_card(card)
    lv.require(not export(card)["files"], "expected an empty DCIM")
    shutil.copyfile(args.nand_seed, nand)
    machine, bios = lv.verified_images()
    machine += ",mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7"
    bayer = lv.make_dx_fixture(run)
    with lv.camera(machine, bios, nand, bayer, card, run / "cam") as monitor:
        lv.boot(monitor, run, bayer, 90)
        configure(monitor, run)
        live(monitor, run, 0)
        for index in range(1, 4):
            release(monitor, run, index)
        # Wait for the background FAT32 writer to flush all 6 files before quit.
        flush_deadline = time.monotonic() + 30
        stable = None
        while time.monotonic() < flush_deadline:
            try:
                rows = [(r["path"], r["size"]) for r in export(card)["files"]]
            except Exception:
                rows = []
            if len(rows) == 6 and all(sz > 0 for _, sz in rows):
                if rows == stable:
                    break
                stable = rows
            time.sleep(0.75)
    lv.check_logs(run / "cam")
    log = (run / "cam/qemu.log").read_text(errors="replace")
    lv.require("Z63_POWER" not in log, "unexpected power-off")
    lv.require(log.count("addr=150c0014 value=700f requested=0 stopped=0 pending=0") == 3,
               "missing post-shot primary STOP acknowledgement")
    output = run / "export"
    manifest = export(card, output)
    lv.require(manifest == export(card), "export differs from SD")
    names = [Path(row["path"]).name for row in manifest["files"]]
    expected = [f"DSC_{n:04}.{suffix}" for n in range(7826, 7829) for suffix in ("JPG", "NEF")]
    lv.require(names == expected, f"unexpected sequence: {names}")
    report = run / "audit.json"
    subprocess.run([sys.executable, lv.ROOT / "tools/audit_media_c103.py", output,
                    "--min-jpg", "3", "--min-nef", "3", "--json-out", report], check=True)
    for item in json.loads(report.read_text())["files"]:
        if item["kind"] == "jpg":
            lv.require(item.get("mpf_member_count") == 3, str(item))
        else:
            lv.require(item["compression"] == "he" and item["codec"] == "TicoRAW"
                       and len(item["previews"]) == 3, str(item))
    print(f"PASS consecutive paired captures: {names}")


if __name__ == "__main__":
    main()