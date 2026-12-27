#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Cold-boot stock C1.03 HSFC on WSL with the M4 NAND and empty formatted SD seeds."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import m3_lens_sd_lv as lv
from m4_he_still import SILENT_OFF, SILENT_ON, setup_menu, state, tap, touch
from sd_export import export

# Stock Chinese UI, DX color bars. Match the actual page after every action.
PAGES = {
    "custom": "8d8ee65bc7cd0f2a32321454d65b40692e560c28d6ea6cbae096b5203a7f2a66",
    "controls": "795a57968740128a1ed1aa5e49bddc31ce59c3c33e0301e942615a65fa679254",
    "f1": "819e52f723ab6df13e446163c82307cf76b9660f49ead684befdc08fdad1bf5f",
    "options": "2477f988854fdabdee977408c3955f982ef6d15abb2a57319bf7692775cc4b2e",
    "assigned": "2cd7af88f16d74f23f7113132143866743ae6b2b8ec01d23a5e8dd887fbeebe0",
    "done": "43ff15014adeeae60c33357f50def79e78f17ee5880de1a1b6cce149e64199df",
    "i-menu": "d9e0c046d4a56e45fd1119a4975964774c1076563a788656e92db73a5a46a355",
    "h-plus": "1c36b5358ee135f421d1300f5768c8f8d049ba620020af1b78380737de9462f9",
    "C15": "cbc59d398c7a7e61bcaa88434c8399d14532343be57cd5514cd71fd14210b5e6",
    "C30": "b49111f07ac7b42d4f2501b6e4c220b50d3243533bfa29b4056424226ab00690",
    "C15-norm": "094a0fe3c9e835f287706c2d1ec2c5b9b05638e4f05f99a14be2458c1c000467",
    "C30-norm": "ddeaf890a35c91d22f38133e9e2692c1e4eee19dac436c7ea19f3d16a411c11f",
    "pre-off": "5ed585619341199a6251a158bec04ad9a8f575d2b4ca65775e6c0f48bbb6fa1e",
    "pre-half": "87ce8e266763c4fa80a4cdd52b033cc7ac95f0b247d65477e6c1ba869403d192",
    "post-one": "267ee3986fc9746894e3b01962f7ecb7cf05b0dd87fb60e4d116bf292e41d614",
    "readback": "561fffd09477a231375ca3c93278e1a602e93183bb8ac81853e4231cd7271078",
    "C15-pre": "555369445161da0f5a6db071a4701bbd2cf11ee3339189599b80c81c3c28c848",
    "C30-pre": "b441927556cf7126f54e90bfa9bc72d5f8da73fd729ff56f3d2fb2498ef61206",
}
PRE = "809f4bb495fa38c7f3272d808705c804c3554ff03ba722652906060a1df0e40d"
GREEN = "f69a4e84e622a0a701a5f38318832659f8fe5d202c6210808c9e57a3be9ba62a"
CHANNEL = "event1508-channel-state"
D980 = "primary-d980-state"
JPEG = "engine15e2-jpeg-state"


def indicator(pixels):
    return hashlib.sha256(lv.crop(pixels, 667, 102, 49, 39)).hexdigest()


def live(pixels):
    return (lv.shooting_hud(pixels) and
            hashlib.sha256(lv.preview_pixels(pixels)).hexdigest() == lv.DX_BARS)


def configure(m, run, mode):
    def select(action, page):
        if isinstance(action, str):
            tap(m, action)
        else:
            touch(m, *action)
        lv.watch(m, run / f"{page}.ppm", lambda d, _: d == PAGES[page], 12)

    # Same silent-mode entry as M4, leaving the quality selection to HSFC.
    tap(m, "menu")
    frame = run / "silent.ppm"
    lv.watch(m, frame, lambda _, p: setup_menu(p), 15)
    for _ in range(16):
        previous = hashlib.sha256(frame.read_bytes()).hexdigest()
        if previous == SILENT_ON:
            break
        # A busy host can miss a short matrix press. Retry only if unchanged.
        try:
            tap(m, "right" if previous == SILENT_OFF else "up")
            lv.watch(m, frame, lambda d, p: d != previous and setup_menu(p), 5)
        except lv.FrameTimeout:
            if hashlib.sha256(frame.read_bytes()).hexdigest() != previous:
                raise
    else:
        raise RuntimeError("Silent Mode ON not confirmed")

    # f1: replace Custom controls (shooting) at row 2 column 3 with Release mode.
    select((35, 170), "custom")
    select((233, 430), "controls")
    select((313, 268), "f1")
    select((300, 300), "options")
    select((225, 153), "assigned")
    select("menu", "done")
    tap(m, "menu")
    lv.watch(m, run / "hud.ppm", lambda _, p: live(p), 20, samples=4)
    lv.check_live_channel(m, 5)
    select("i", "i-menu")
    select((300, 390), "h-plus")
    select("right", "C15")
    if mode == "C30":
        select("right", "C30")
    ok = (630, 450)
    select(ok, mode + "-norm")
    select((420, 315), "pre-off")
    select((420, 243), "pre-half")
    select((183, 385), "post-one")
    select(ok, mode + "-pre")
    select((420, 315), "readback")
    select(ok, mode + "-pre")
    tap(m, "i")
    lv.watch(m, run / "ready.ppm", lambda _, p: live(p) and indicator(p) == PRE, 20)
    lv.check_live_channel(m, 5)

def snapshot(m, run, phase):
    data = {key: state(m, key) for key in (
        CHANNEL, "primary-reset-state", D980, "primary-d980-single-frame-state",
        "engine150c-state", "engine152c-request-state", "engine152c-stream-receiver-state",
        "engine152c-he-still-state", JPEG, "raw-pipeline-state", "video-raw-transport-state")}
    # Read-only cross-check against HSFC_MODE in M5-2a-v11-regression-spec.
    reply = m.request("human-monitor-command", **{"command-line": "xp /1wx 0xa03ce7a48"})
    match = re.fullmatch(r"0*a03ce7a48:\s+(0x[0-9a-f]+)\s*", reply)
    lv.require(match, f"unexpected HSFC_MODE reply {reply!r}")
    data["hsfc_mode"] = int(match[1], 16)
    (run / f"{phase}.json").write_text(json.dumps(data, indent=2))
    primary = data["engine150c-state"]
    print(f"{phase}: mode={data['hsfc_mode']} ticks={data[CHANNEL]['ticks']} acks={data[CHANNEL]['acks']} "
          f"150c={primary['active']:#x} D980={data[D980]['frames']} "
          f"152c={data['engine152c-stream-receiver-state']['requests']} JPEG={data[JPEG]['jobs']}", flush=True)
    return data


def sample(m, file):
    ppm = m.screendump(file)
    lv.reject_error_frame(ppm, hashlib.sha256(ppm).hexdigest(), file.stem)
    return lv.ppm_pixels(ppm)


def shoot(m, run, card):
    snapshot(m, run, "ready")
    try:
        m.keys("half")
        lv.watch(m, run / "green.ppm", lambda _, p: indicator(p) == GREEN, 12)
        # Hold through at least a full second of *guest* sensor ticks after PRE turns green.
        start = state(m, CHANNEL)
        deadline = time.monotonic() + 15
        while True:
            now = state(m, CHANNEL)
            if (now["ticks"] - start["ticks"]) * start["period_ns"] >= 1_000_000_000:
                break
            lv.require(time.monotonic() < deadline, "sensor clock stalled during half-press")
            sample(m, run / "holding.ppm")
            time.sleep(0.12)
        lv.require(now["acks"] > start["acks"] and now["timing_active"], "no live ACKs")
        lv.require(not export(card)["files"], "media appeared before full press")
        half = snapshot(m, run, "half")
        m.keys("half+full")
        full_start = state(m, CHANNEL)
        full_deadline = time.monotonic() + 15
        while True:
            now = state(m, CHANNEL)
            if (now["ticks"] - full_start["ticks"]) * full_start["period_ns"] >= 1_500_000_000:
                break
            lv.require(time.monotonic() < full_deadline, "sensor clock stalled during full-press")
            sample(m, run / "full.ppm")
            time.sleep(0.14)
    finally:
        m.keys("")
    snapshot(m, run, "released")
    return half


def drain(m, run, card, fps):
    deadline = time.monotonic() + 65
    stable = last = None
    while time.monotonic() < deadline:
        pixels = sample(m, run / "post.ppm")
        try:
            current = export(card)
        except (ValueError, OSError) as exc:
            print("FAT32 in progress", exc, flush=True)
            current = None
        if current != last:
            stable = None
            last = current
            if current:
                print("DCIM JPEG count", current["jpg_count"], flush=True)
        # The one-second post limit bounds a post-only burst. Allow rounding
        # down by one frame for the 0.5 s window. Check content hashes too.
        if (current and current["jpg_count"] >= fps + fps // 2
                and all(row["size"] for row in current["files"])
                and live(pixels) and indicator(pixels) == PRE
                and not state(m, JPEG)["requested"]):
            if stable is None:
                stable = time.monotonic()
            elif time.monotonic() - stable >= 3:
                return current
        else:
            stable = None
        time.sleep(0.6)
    return None


def check(args, fps):
    mode = f"C{fps}"
    parent = lv.ROOT / ".local/runs/m5-stock"
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=f"{mode}-", dir=parent))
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
    stable = None
    try:
        with lv.camera(machine, bios, nand, bayer, card, run / "cam") as m:
            lv.boot(m, run, bayer, 90)
            configure(m, run, mode)
            half = shoot(m, run, card)
            stable = drain(m, run, card, fps)
            final = snapshot(m, run, "final")
            lv.check_live_channel(m, 5)
            pixels = sample(m, run / "last.ppm")
            print(f"final DX HUD={live(pixels)} PRE={indicator(pixels) == PRE}", flush=True)
    finally:
        # Always audit the closed card, even on a timeout or a failed menu checkpoint.
        output = run / "export"
        manifest = export(card, output)
        (run / "manifest.json").write_text(json.dumps(manifest, indent=2))
        audit = subprocess.run([sys.executable, lv.ROOT / "tools/audit_media_c103.py", output,
                                "--min-jpg", str(fps + fps // 2), "--max-jpg", str(fps + (fps + 1) // 2 + 1),
                                "--json-out", run / "audit.json"])
        print(f"{mode}: JPG={manifest['jpg_count']} NEF={manifest['nef_count']} "
              f"audit={audit.returncode}", flush=True)
    lv.check_logs(run / "cam")
    log = (run / "cam/qemu.log").read_text(errors="replace")
    print(f"Z63_POWER={log.count('Z63_POWER')} SD writes={log.count('sdcard_write_block')}")
    lv.require("Z63_POWER" not in log, "unexpected power-off")
    lv.require(live(pixels) and indicator(pixels) == PRE, "no final DX HUD with PRE")
    lv.require(half["hsfc_mode"] == {15: 6, 30: 3}[fps], "HSFC_MODE mismatch")
    lv.require(stable == manifest == export(card), "no stable burst with PRE and restored DX HUD")
    lv.require(not manifest["nef_count"] and audit.returncode == 0, "media audit failed")
    rows = manifest["files"]
    names = [Path(r["path"]).name for r in rows]
    lv.require(all(re.fullmatch(r"DSC_\d{4}\.JPG", n) for n in names), "unexpected file names")
    numbers = [int(n[4:8]) for n in names]
    lv.require(numbers == list(range(numbers[0], numbers[0] + len(rows))), "DCF sequence gap")
    lv.require(len({r["sha256"] for r in rows}) == len(rows), "duplicate file contents")
    lv.require(final[JPEG]["jobs"] >= len(rows), "insufficient JPEG jobs")
    print(f"PASS stock {mode}: {len(rows)} JPEGs and live PRE restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sd-seed", type=Path, required=True)
    parser.add_argument("--nand-seed", type=Path, required=True)
    parser.add_argument("--mode", choices=("C15", "C30", "both"), default="both")
    args = parser.parse_args()
    failures = []
    for fps in (15, 30) if args.mode == "both" else (int(args.mode[1:]),):
        try:
            check(args, fps)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            failures.append(f"C{fps}: {exc}")
            print("FAIL", failures[-1], flush=True)
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
