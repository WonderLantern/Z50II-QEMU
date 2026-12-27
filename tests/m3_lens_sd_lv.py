#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify native Z50II C1.03 live view and 4 GiB SD formatting in WSL."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

from inputs_z502 import press
from live_view_z502 import (Monitor, WIDTH, board_log_counts, check_dx_source, crop,
                            dx_options, make_dx_fixture, ppm_pixels, preview_pixels,
                            reject_error_frame)
from smoke_z502 import QEMU, RELEASED_PINS, ROOT, SMP, command, verified_images
import make_dx_bayer
from sd_export import Fat32, u16, u32

CARD_BYTES = 4 * 1024**3
MOUNTED_PINS = RELEASED_PINS.replace("G0=1", "G0=0")
SETUP_FIRMWARE_ROW = "a166abb5dad72830a6eec8379b6c572a5958652c4a62e5474afb671e91941cb3"
FORMAT_ROW = "e41d3aaacda972870fa4d8b18ebf7f6504519103d19fe31a34ba7755bff6d169"
CONFIRM_NO = "868cf7fe1fad43e50de351fa183f63c6f2145d815a37d5591ca0cd9ec765b175"
CONFIRM_YES = "8cd30decefa48b9ad1f8724dc507e98ca51339617bfc89baefe6dd2f54fd5139"
STARTUP_ERR = "f77152963593d258f8a9d10bae4102b5030debf4206733acca33f09a0f913e70"
LENS_FRAME = re.compile(r"Z63_LENS: #\d+ cmd [^\n]+")
DISP_MODES = {
    "7c707757f86e513d020c0878ea57cd9b78aec36d3953885bdb30ad2956e6bfee": "basic HUD",
    "a579facd2efa63b83fbad664f64978990f9f878c6fcd415514d69c79d15a28c4": "minimal display",
    "90f86da49403eb897d7695a2be939256cd0db66602e931a498e8cc509be0a5b4": "information display",
    "cf86ecc0a2dc00e603fb92fdf881b14af3592f5bce36c05c139e93bf85f5d95a": "detailed HUD",
}
HUD_RIGHT = "f987ccd1c9659b46e510109bca6dfe3e8022ff357f8290fa72e4ed71b3e4f39f"
DX_BARS = "5b0681dbbaacb2a9286315daefc73b4a871822e485f394184389d8a9c5762364"

DX_CHECKERBOARD = "d20acb74e0f189d5a986775038f5d15d35e5a565d3513963458c37df297a71a6"
CHECKERBOARD_HUD_RIGHT = "aca1fa6f47a16ae3b297f209822ede85cd5e823baca820bce33ed0030eafa7a5"
# Remaining-shot display ("[231]") for the freshly formatted card and stock NAND fixture.
CHECKERBOARD_CARD_COUNTER = "cd719d3620b1f7c3f7c4f166e4d57b1b62ad92333e30d83f45eac13d92b0e23b"


class FrameTimeout(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def kv(path):
    return str(path).replace(",", ",,")


def make_blank_card(card):
    card.touch(exist_ok=False)
    if shutil.which("wslpath") and shutil.which("fsutil.exe"):
        windows = subprocess.check_output(["wslpath", "-w", card], text=True).strip()
        if re.match(r"^[A-Za-z]:\\", windows):
            subprocess.run(["fsutil.exe", "sparse", "setflag", windows], check=True)
    with card.open("r+b") as stream:
        stream.truncate(CARD_BYTES)
    require(card.stat().st_blocks * 512 < CARD_BYTES, "SD image is not sparse")


@contextmanager
def camera(machine, bios, nand, bayer, card, session):
    session.mkdir()
    machine = ",".join((machine, "lens=on", f"mcu-pins={kv(MOUNTED_PINS)}",
                        *dx_options(bayer), "zf-sd-drive=sd0", f"nand={kv(nand)}"))
    with tempfile.TemporaryDirectory(prefix="m3-qmp-") as temporary:
        address = str(Path(temporary) / "qmp")
        args = command(machine, SMP, "-bios", bios, "-no-reboot",
                       "-drive", f"if=none,id=sd0,format=raw,file={kv(card)}")
        args[args.index("-qmp") + 1] = f"unix:{address},server=on,wait=off"
        for event in ("sdhci_send_command", "sdcard_*_block"):
            args.extend(("-trace", f"enable={event}"))
        with (session / "qemu.log").open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            env={**os.environ, "Z502_LENS_TRACE": "1"},
        ) as proc, socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            try:
                deadline = time.monotonic() + 20
                while not Path(address).exists():
                    require(proc.poll() is None, f"QEMU startup exit={proc.returncode}")
                    require(time.monotonic() < deadline, "QMP socket startup timeout")
                    time.sleep(0.1)
                sock.connect(address)
                monitor = Monitor(sock)
                with monitor.replies:
                    monitor.request("qmp_capabilities")
                    try:
                        yield monitor
                    finally:
                        if proc.poll() is None:
                            monitor.request("quit")
                            proc.wait(timeout=15)
                        require(proc.returncode == 0, f"QEMU exit={proc.returncode}")
                        print(f"{session.name}: QEMU exit=0", flush=True)
            finally:
                if proc.poll() is None:
                    proc.kill()


def scanout(monitor, file):
    ppm = monitor.screendump(file)
    return hashlib.sha256(ppm).hexdigest(), ppm_pixels(ppm)


def startup_error(pixels):
    return hashlib.sha256(crop(pixels, 120, 133, 480, 215)).hexdigest() == STARTUP_ERR


def watch(monitor, file, matches, timeout, samples=2):
    end = time.monotonic() + timeout
    seen = set()
    consecutive = 0
    while time.monotonic() < end:
        ppm = monitor.screendump(file)
        digest = hashlib.sha256(ppm).hexdigest()
        reject_error_frame(ppm, digest, file.stem)
        pixels = ppm_pixels(ppm)
        seen.add(digest[:12])
        consecutive = consecutive + 1 if pixels and matches(digest, pixels) else 0
        if consecutive >= samples:
            print(f"{file.stem}: {digest}", flush=True)
            return pixels
        time.sleep(0.22)
    raise FrameTimeout(f"{file.stem} timed out; frame hashes {sorted(seen)}")


def shooting_hud(pixels, *, mounted=False):
    controls = crop(pixels, 653, 342, 62, 45)
    expected = CHECKERBOARD_HUD_RIGHT if mounted else HUD_RIGHT
    return hashlib.sha256(controls).hexdigest() == expected


def card_ready(pixels):
    counter = crop(pixels, 586, 432, 93, 41)
    return hashlib.sha256(counter).hexdigest() == CHECKERBOARD_CARD_COUNTER


def boot(monitor, session, bayer, timeout, *, mounted=False):
    check_dx_source(monitor, bayer)
    require(monitor.get("lens") and monitor.get("mcu-pins") == MOUNTED_PINS and
            monitor.get("mcu-keys") == "", "unexpected power-on input configuration")
    for property_name in ("mcu-peer", "image-in-dram", "gfx-skip-unmodelled"):
        require(not monitor.get(property_name), f"unexpected {property_name} override")

    def ready(_, pixels):
        expected = DX_CHECKERBOARD if mounted else DX_BARS
        return (shooting_hud(pixels, mounted=mounted)
                and hashlib.sha256(preview_pixels(pixels)).hexdigest() == expected
                and (not mounted or card_ready(pixels)))

    monitor.request("cont")
    name = "mounted-hud" if mounted else "direct-dx-hud"
    return watch(monitor, session / f"{name}.ppm", ready, timeout, samples=4)


def check_live_channel(monitor, timeout):
    """A prepared D980 must not suppress periodic DX frame interrupts."""
    def channel():
        return json.loads(monitor.request("qom-get", path="/machine/z9lab",
                                          property="event1508-channel-state"))

    start = channel()
    deadline = time.monotonic() + min(timeout, 5)
    while True:
        time.sleep(0.1)
        end = channel()
        ticks, inputs, acks = (end[key] - start[key] for key in ("ticks", "inputs", "acks"))
        if end["timing_active"] and end["mask"] & 1 and min(ticks, inputs, acks) >= 3:
            print(f"DX live channel: ticks=+{ticks} inputs=+{inputs} acks=+{acks}", flush=True)
            return
        if time.monotonic() >= deadline:
            raise FrameTimeout(f"DX channel did not advance: {start} -> {end}")


def disp_mode(pixels):
    # Keep the mode and control icons. Exclude the flashing meter scale
    # (rows 148..330) and the two positions of the [For] indicator.
    controls = crop(pixels, 0, 0, WIDTH, 140) + crop(pixels, 0, 334, WIDTH, 54)
    return DISP_MODES.get(hashlib.sha256(controls).hexdigest())


def live_view(monitor, session, pixels, timeout):
    initial = disp_mode(pixels)
    require(initial, "initial Live View did not match a known DISP mode")
    states = {initial}
    expected = set(DISP_MODES.values())
    # The first press may refresh the current mode before the cycle advances.
    for index in range(1, 7):
        remaining = expected - states
        press(monitor, "disp")
        try:
            frame = watch(monitor, session / f"disp-{index}.ppm",
                          lambda _, p: disp_mode(p) in remaining, min(timeout, 4), samples=3)
        except FrameTimeout as exc:
            print(f"DISP press {index}: {exc}", flush=True)
            continue
        mode = disp_mode(frame)
        states.add(mode)
        print(f"DISP press {index}: {mode}", flush=True)
        if states == expected:
            break
    require(states == expected, f"DISP modes sampled: {sorted(states)}")
    print(f"DISP modes={len(states)} ({', '.join(sorted(states))}); "
          f"central DX colorbar SHA-256={DX_BARS}", flush=True)


def format_card(monitor, session, timeout):
    def firmware_row(pixels):
        return hashlib.sha256(crop(pixels, 76, 365, 632, 56)).hexdigest() == SETUP_FIRMWARE_ROW

    press(monitor, "menu")
    pixels = watch(monitor, session / "setup.ppm",
                   lambda digest, p: digest == FORMAT_ROW or firmware_row(p), timeout)
    if firmware_row(pixels):
        press(monitor, "down")  # Wrap from Firmware version to Format memory card.
    watch(monitor, session / "format-row.ppm", lambda d, _: d == FORMAT_ROW, timeout)
    press(monitor, "right")
    watch(monitor, session / "confirm-no.ppm", lambda d, _: d == CONFIRM_NO, timeout)
    press(monitor, "up")
    # The affirmative action is highlighted red in the native confirmation.
    watch(monitor, session / "confirm-yes.ppm", lambda d, _: d == CONFIRM_YES, timeout)
    log = session / "qemu.log"
    with log.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        try:
            # Select the verified Yes target through the native touch device.
            monitor.request("qom-set", path="/machine", property="touch", value="360:310")
            try:
                time.sleep(0.25)
            finally:
                monitor.request("qom-set", path="/machine", property="touch", value="up")
            watch(monitor, session / "format-complete.ppm", lambda d, _: d == FORMAT_ROW, timeout)
        finally:
            commands = writes = 0
            for line in stream:
                commands += line.startswith((b"sdhci_send_command CMD24 ", b"sdhci_send_command CMD25 "))
                writes += line.startswith(b"sdcard_write_block ")
            print(f"Format Yes via touch: CMD24/25={commands}, SD block writes={writes}", flush=True)
    require(commands > 0 and writes > 0, "native format issued no SD writes")


def inspect_card(card):
    require(card.stat().st_size == CARD_BYTES, "formatted SD image size changed")
    with card.open("rb") as stream:
        sector0 = stream.read(512)
        print(f"Offline SD bytes={CARD_BYTES}; allocated_bytes={card.stat().st_blocks * 512}; "
              f"LBA0 signature={sector0[510:512].hex()}", flush=True)
        require(sector0[510:512] == b"\x55\xaa", "missing LBA0 boot signature")
        vol = Fat32(stream)
        vbr = vol.read(vol.start, 512)
        # Validate the reserved FAT entries and walk the root's allocation chain.
        first = u32(vol.read(vol.fat, 4), 0) & 0x0FFFFFFF
        second = u32(vol.read(vol.fat + 4, 4), 0) & 0x0FFFFFFF
        require(first == (0x0FFFFF00 | vbr[21]) and second >= 0x0FFFFFF8,
                "invalid reserved FAT entries")
        list(vol.chain(vol.root))
        entries = list(vol.entries(vol.root))
        label = vbr[71:82].decode("ascii").strip()
        for entry in entries:
            if entry.directory:
                list(vol.entries(entry.cluster))
        print(f"FAT32 VBR LBA={vol.start // 512} sectors={u32(vbr, 32)} "
              f"sector_bytes={u16(vbr, 11)} cluster_bytes={vol.cluster_bytes} "
              f"FATs={vbr[16]} FAT_sectors={u32(vbr, 36)} root_cluster={vol.root} "
              f"label={label!r} root_entries={[e.name for e in entries]}", flush=True)
        return vol.start


def check_logs(session):
    log_path = session / "qemu.log"
    faults, strobes = board_log_counts(log_path)
    require(not any(faults.values()), f"{session.name}: QEMU log faults: {faults}")
    log = log_path.read_text(errors="replace")
    frames = sum("(bad block)" not in line for line in LENS_FRAME.findall(log))
    unpowered = log.count("request on (lens unpowered)")
    print(f"{session.name}: UNMODELLED=0 Z63_STOP=0 0x38 NACK=0 "
          f"lens valid frames={frames} lens unpowered requests={unpowered} idle strobes={strobes}", flush=True)
    return frames


def check(run, seed, timeout):
    machine, bios = verified_images()
    bayer, card = make_dx_fixture(run), run / "card.img"
    nand = run / "nand.img"
    shutil.copyfile(seed, nand)
    make_blank_card(card)
    cold, reboot = run / "cold", run / "reboot"
    cold_problems = []
    frames = 0
    try:
        with camera(machine, bios, nand, bayer, card, cold) as monitor:
            pixels = boot(monitor, cold, bayer, timeout)
            try:
                live_view(monitor, cold, pixels, timeout)
            except RuntimeError as exc:
                cold_problems.append(str(exc))
            format_card(monitor, cold, timeout)
    except RuntimeError as exc:
        cold_problems.append(str(exc))
    if (cold / "qemu.log").is_file():
        try:
            frames = check_logs(cold)
        except RuntimeError as exc:
            cold_problems.append(str(exc))
    try:
        vbr_offset = inspect_card(card)
    except (ValueError, RuntimeError) as exc:
        cold_problems.append(f"offline SD: {exc}")
    require(not cold_problems, "; ".join(cold_problems))

    checker = run / "dx-checkerboard.nz9raw1"
    make_dx_bayer.write_frame(checker, pattern="checkerboard", framed=True)
    try:
        with camera(machine, bios, nand, checker, card, reboot) as monitor:
            boot(monitor, reboot, checker, timeout, mounted=True)
            check_live_channel(monitor, timeout)
    finally:
        if (reboot / "qemu.log").is_file():
            check_logs(reboot)
    vbr_read = f"sdcard_read_block addr 0x{vbr_offset:x} "
    log = (reboot / "qemu.log").read_text(errors="replace")
    require(any(line.startswith(vbr_read) for line in log.splitlines()),
            "reboot did not read the formatted FAT32 boot sector")
    print(f"Reboot read FAT32 VBR at LBA {vbr_offset // 512}", flush=True)
    require(frames > 0, "no valid synthetic lens frames during cold boot")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = ROOT / ".local/m0-6/nand_prov.img"
    if not default.exists():
        default = ROOT.parent / "z502-c103-qemu/.local/m0-6/nand_prov.img"
    parser.add_argument("--nand-seed", type=Path, default=default)
    parser.add_argument("--timeout", type=float, default=45, help="seconds per checkpoint")
    args = parser.parse_args()
    if not QEMU.is_file() or not args.nand_seed.is_file() or args.timeout <= 0:
        parser.error("build QEMU, supply the M0-6 NAND seed, and use a positive timeout")
    runs = ROOT / ".local/runs/m3-3"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="verify-", dir=runs))
    print(f"Local evidence: {run}", flush=True)
    try:
        check(run, args.nand_seed, args.timeout)
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"FAIL {exc}\n")
    print("PASS M3-3 native lens, DX live view, SD format, and reboot")


if __name__ == "__main__":
    main()
