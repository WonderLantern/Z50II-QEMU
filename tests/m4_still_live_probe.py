#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Probe native still capture in WSL with a fresh FAT32 card on every boot."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from inputs_z502 import ERR, Monitor
from m2_menu_regression import press
from m3_lens_sd_lv import (
    FrameTimeout, MOUNTED_PINS, RELEASED_PINS, inspect_card, kv, make_blank_card, require,
    scanout, startup_error, watch,
)
from live_view_z502 import crop as crop_pixels
from smoke_z502 import QEMU, ROOT, SMP, command, verified_images
import make_dx_bayer
from sd_export import Fat32

BAD_LOG = re.compile(r"UNMODELLED|Z63_STOP")

# Crops from the M3-3s cold boot with the same host FAT32 geometry and NAND seed.
DX_PREVIEW = "5b0681dbbaacb2a9286315daefc73b4a871822e485f394184389d8a9c5762364"
SHOOTING_CONTROLS = "f987ccd1c9659b46e510109bca6dfe3e8022ff357f8290fa72e4ed71b3e4f39f"
REMAINING_SHOTS = {
    "68e1b92637caa60056e2d349768d316a60dcf365381052db4d96e90012f050b6": 231,  # U3
    "103d36f684412b77eb0d193ee396f3a4881f325d2ff5ff0ed98a64f429b71488": 323,  # M
}
MODE_CROP = (0, 0, 92, 53)
HUD_MODES = {
    "5182447664e2b63c358b7ced3dd3c80c6c53df2cd8b36a2bb6b469ce123bc08a": "M/U3",
    "2129f7b507a51aaa71334f2dcd86d8c5c591f71d834d6240735aac1a94249cd6": "M",
}
# C1.03's mode code 3 covers 0x4fd..0x6fa (M1-3 evidence).
MODE_ADC_STEPS = (0x4FD, 0x5FB, 0x6FA)
SETUP_TITLE_CROP = (285, 4, 156, 49)
SETUP_TITLE = "c8898d9192826f2599edabca1c370289f024d9a69728276ed9f3d87754fe8a7d"
SILENT_ON = "797e51ba5104cd2e1110d32b4dd3dd3628fce48a5e2fef5723c6f01899322a2b"
SILENT_OFF = "a3a371950d0f3bbe936302b7a28bf9a4aa38ada6b52c0e8257bdde5382e4a9bd"
# Nikon's monitor diagram, photo mode indicator 10. On the DX bars fixture
# this slot is on the white bar above the touch icon, separate from metering.
SHUTTER_ICON_CROP = (3, 244, 44, 53)
CONTACT_TRACES = ("gicv3_dist_set_irq", "gicv3_icc_iar0_read", "gicv3_icc_iar1_read")
CONTACT_INTIDS = {59, 60}
GPIO_G_IDR = "0x40021810"
CAPTURE_GPIO = "0xd15100c"
CAPTURE_STATES = ("primary-d980-state", "primary-d980-single-frame-state",
                  "engine15e2-jpeg-state")
SD_TRACES = (
    "sdhci_send_command", "sdhci_response*", "sdhci_error", "sdcard_*command",
    "sdcard_read_block", "sdcard_write_block",
)


class LoggedMonitor(Monitor):
    def __init__(self, sock, timeline):
        super().__init__(sock)
        self.timeline = timeline
        self.started = time.monotonic()

    def request(self, action, **arguments):
        timestamp = time.monotonic() - self.started
        try:
            result = super().request(action, **arguments)
        except (OSError, RuntimeError, ValueError) as exc:
            self.record(timestamp, action, arguments, error=str(exc))
            raise
        self.record(timestamp, action, arguments, result=result)
        return result

    def record(self, timestamp, action, arguments, **outcome):
        print(json.dumps({"elapsed_s": round(timestamp, 6), "command": action,
                          "arguments": arguments, **outcome}), file=self.timeline, flush=True)


def crop(pixels, box):
    return crop_pixels(pixels, *box)


@contextmanager
def camera(machine, bios, nand, bayer, card, run, *, lens, error_log_plugin=None):
    pins = MOUNTED_PINS if lens else RELEASED_PINS
    machine += (f",lens={'on' if lens else 'off'},mcu-pins={kv(pins)},"
                f"battery-standin=on,z9-capture=on,"
                f"z9-capture-raw={kv(bayer)},zf-sd-drive=sd0,nand={kv(nand)}")
    with tempfile.TemporaryDirectory(prefix="m4-qmp-") as temp:
        address = Path(temp) / "qmp"
        args = command(machine, SMP, "-bios", bios, "-no-reboot",
                       "-drive", f"if=none,id=sd0,format=raw,file={kv(card)}")
        args[args.index("-qmp") + 1] = f"unix:{address},server=on,wait=off"
        if error_log_plugin is not None:
            args.extend(("-plugin", f"{kv(error_log_plugin)},out={kv(run / 'eg.log')},"
                         "call=0x40e9c9f8"))
        for event in SD_TRACES:
            args.extend(("-trace", f"enable={event}"))
        env = {**os.environ, "Z502_TRACE_FRAMES": "1", "Z502_SHUTTER_TRACE": "1",
               "Z502_LENS_TRACE": "1"}
        print(f"QEMU SHA-256: {sha256(QEMU)}", flush=True)
        with ((run / "qemu.log").open("wb") as log,
              (run / "qmp.jsonl").open("w", encoding="utf-8") as timeline,
              subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                               env=env) as proc,
              socket.socket(socket.AF_UNIX) as sock):
            sock.settimeout(10)
            try:
                deadline = time.monotonic() + 20
                while not address.exists():
                    require(proc.poll() is None, f"QEMU startup exit={proc.returncode}")
                    require(time.monotonic() < deadline, "QMP socket startup timeout")
                    time.sleep(0.1)
                sock.connect(str(address))
                monitor = LoggedMonitor(sock, timeline)
                with monitor.replies:
                    monitor.request("qmp_capabilities")
                    try:
                        yield monitor
                    finally:
                        require(proc.poll() is None, f"QEMU exited before quit: {proc.returncode}")
                        monitor.request("quit")
                        require(proc.wait(timeout=15) == 0, f"QEMU exit={proc.returncode}")
                        print("QEMU quit: exit=0", flush=True)
            finally:
                if proc.poll() is None:
                    proc.kill()


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sd_blocks(log, operation, offset=0):
    prefix = f"sdcard_{operation}_block ".encode()
    with log.open("rb") as stream:
        stream.seek(offset)
        return sum(line.startswith(prefix) for line in stream)


def lab_state(monitor, prop):
    return json.loads(monitor.request("qom-get", path="/machine/z9lab", property=prop))


def remaining_shots(pixels):
    digest = hashlib.sha256(crop(pixels, (608, 435, 54, 36))).hexdigest()
    return REMAINING_SHOTS.get(digest)


def boot_to_hud(monitor, bayer, run, timeout, expected_mode, *, lens, remaining=None):
    state = lab_state(monitor, "statistics-state")
    require(state["enabled"] and state["dx_sensor"] and
            (state["source_width"], state["source_height"], state["source_bits"],
             state["source_samples"], state["source_sha256"]) ==
            (5600, 3728, 14, 5600 * 3728, sha256(bayer)), "DX fixture not loaded")
    pins = MOUNTED_PINS if lens else RELEASED_PINS
    require(monitor.get("lens") == lens and monitor.get("battery-standin") and
            monitor.get("mcu-pins") == pins and monitor.get("mcu-keys") == "",
            "unexpected lens, battery, card-detect or key settings")
    for prop in ("mcu-peer", "image-in-dram", "gfx-skip-unmodelled"):
        require(not monitor.get(prop), f"unexpected {prop} override")
    print(f"DX 5600x3728 RGGB14, SHA-256 {state['source_sha256']}", flush=True)

    def ready(_, pixels):
        require(not startup_error(pixels), "Err dialog before shooting HUD")
        preview = hashlib.sha256(crop(pixels, (180, 120, 360, 200))).hexdigest()
        controls = hashlib.sha256(crop(pixels, (653, 342, 62, 45))).hexdigest()
        shots = remaining_shots(pixels)
        return (preview == DX_PREVIEW and controls == SHOOTING_CONTROLS and
                shots is not None and (remaining is None or shots == remaining))

    monitor.request("cont")
    pixels = watch(monitor, run / "boot-hud.ppm", ready, timeout, samples=4)
    # Keep mode-glyph evidence separate from the card and DX readiness crops.
    mode_pixels = crop(pixels, MODE_CROP)
    width, height = MODE_CROP[2:]
    (run / "boot-mode.ppm").write_bytes(f"P6\n{width} {height}\n255\n".encode() + mode_pixels)
    digest = hashlib.sha256(mode_pixels).hexdigest()
    mode = HUD_MODES.get(digest, "unknown")
    print(f"HUD exposure mode: {mode} [{remaining_shots(pixels)}]; "
          f"crop SHA-256: {digest}", flush=True)
    if expected_mode is not None:
        require(mode == expected_mode, f"expected HUD mode {expected_mode}, observed {mode}")
    log = run / "qemu.log"
    reads = sd_blocks(log, "read")
    require(reads > 1, "no FAT32 scan on the SD bus")
    print(f"Cold boot HUD: SD reads={reads}, writes={sd_blocks(log, 'write')}", flush=True)


def capture_names(card):
    with card.open("rb") as stream:
        return {path for path, entry in Fat32(stream).captures() if entry.size > 0}


def probe_mode(monitor):
    properties = {entry["name"] for entry in monitor.request("qom-list", path="/machine")}
    print(f"Mode properties: {sorted(properties & {'mode-dial', 'mcu-adc', 'mcu-mode-adc'})}",
          flush=True)
    initial = monitor.get("mcu-mode-adc") if "mcu-mode-adc" in properties else None
    print(f"ADC1 channel 1 before QMP attempts: {initial}", flush=True)
    for prop, values in (("mcu-keys", ("mode=M", *(f"mode={v:#x}" for v in MODE_ADC_STEPS))),
                         ("mcu-mode-adc", tuple(map(str, MODE_ADC_STEPS)))):
        if prop not in properties:
            continue
        for value in values:
            try:
                monitor.request("qom-set", path="/machine", property=prop, value=value)
            except ValueError as exc:
                print(f"{prop}={value} rejected: {exc}", flush=True)
            else:
                actual = monitor.get("mcu-mode-adc") if initial is not None else None
                print(f"{prop}={value} accepted; ADC1 channel 1 readback: {actual}", flush=True)
                if prop == "mcu-keys":
                    monitor.keys("")


def contact_window(log, start, end):
    irq_edges = []
    iar = []
    mcu_reads = set()
    adc_samples = set()
    expeed_contacts = set()
    capture_sync_levels = []
    with log.open("rb") as stream:
        stream.seek(start)
        while stream.tell() < end:
            line = stream.readline().decode("utf-8", errors="replace")
            match = re.search(r"distributor interrupt (\d+) level changed to ([01])", line)
            if match and int(match[1]) in CONTACT_INTIDS:
                irq_edges.append((int(match[1]), int(match[2])))
            match = re.search(r"ICC_IAR[01] read cpu 0x([\da-f]+) value 0x([\da-f]+)", line)
            if match and int(match[2], 16) in CONTACT_INTIDS:
                iar.append((int(match[1], 16), int(match[2], 16)))
            match = re.search(r"addr (0x[\da-f]+) value (0x[\da-f]+)", line)
            if match:
                address, value = match[1], int(match[2], 16)
                if "memory_region_ops_read" in line:
                    if address == GPIO_G_IDR:
                        mcu_reads.add(value & 0x2002)
                    elif address == CAPTURE_GPIO:
                        expeed_contacts.add(value & 0x30)
                    elif address == "0x4001204c":
                        adc_samples.add(value)
                elif "memory_region_ops_write" in line and address == CAPTURE_GPIO:
                    capture_sync_levels.append((value >> 12) & 1)
    return {"irq_edges": irq_edges, "iar": iar, "mcu_pg1_pg13": sorted(mcu_reads),
            "expeed_port3_contacts": sorted(expeed_contacts), "adc1_dr": sorted(adc_samples),
            "capture_sync_bit12_writes": capture_sync_levels}


def capture_window(log, offset):
    counters = dict.fromkeys(("capture_sync_port_writes", "capture_sync_pd7",
                              "d980_input", "tenc_writes", "sd_write_commands"), 0)
    with log.open("rb") as stream:
        stream.seek(offset)
        for line in stream:
            if line.startswith((b"sdhci_send_command CMD24 ", b"sdhci_send_command CMD25 ")):
                counters["sd_write_commands"] += 1
            if b"Z9_D980_INPUT" in line:
                counters["d980_input"] += 1
            if b"Z63_MCU_WIRE:" in line and b"PD7" in line:
                counters["capture_sync_pd7"] += 1
            if b"memory_region_ops_write" in line:
                if b"addr 0xd15100c " in line:
                    counters["capture_sync_port_writes"] += 1
                if b"name 'TENC'" in line or b"name 'TENC-2'" in line:
                    counters["tenc_writes"] += 1
    return counters


def capture_state(monitor):
    return {prop: lab_state(monitor, prop) for prop in CAPTURE_STATES}


def capture_deltas(before, after):
    single = "primary-d980-single-frame-state"
    jpeg = "engine15e2-jpeg-state"
    return {label: after[prop][key] - before[prop][key]
            for label, prop, key in (("d980_requests", single, "requests"),
                                     ("d980_frames", single, "frames"),
                                     ("jpeg_jobs", jpeg, "jobs"),
                                     ("jpeg_bytes", jpeg, "bytes"))}


def err_frame(digest, pixels):
    return bool(pixels and (startup_error(pixels) or digest.startswith(ERR)))


def shot(monitor, run, card, index, known, timing, *, silent=False):
    log = run / "qemu.log"
    offset = log.stat().st_size
    before = capture_state(monitor)
    half_s, full_s, observe_s = timing
    print(f"Shot {index}: qemu.log offset={offset}; holds={half_s}/{full_s} s, "
          f"observe={observe_s} s", flush=True)

    phases = []

    def keys(value):
        phases.append((value, log.stat().st_size))
        print(f"Shot {index}: keys={value!r} qemu.log offset={phases[-1][1]}", flush=True)
        monitor.keys(value)

    # Sample MCU input reads around the key edges. Keep the broad read trace
    # off during the rest of the post-release observation window.
    for event in (*CONTACT_TRACES, "memory_region_ops_read"):
        monitor.request("trace-event-set-state", name=event, enable=True)
    try:
        try:
            keys("half")
            time.sleep(half_s)
            keys("half+full")
            time.sleep(full_s)
        finally:
            keys("")
        deadline = time.monotonic() + observe_s
        time.sleep(min(0.5, observe_s))
    finally:
        for event in (*CONTACT_TRACES, "memory_region_ops_read"):
            monitor.request("trace-event-set-state", name=event, enable=False)
    ends = [start for _, start in phases[1:]] + [log.stat().st_size]

    writes = 0
    frame = run / f"shot-{index}.ppm"
    added = set()
    frames = set()
    saw_err = False
    while time.monotonic() < deadline:
        digest, pixels = scanout(monitor, frame)
        frames.add(digest)
        if not saw_err and err_frame(digest, pixels):
            saw_err = True
            shutil.copyfile(frame, run / f"shot-{index}-err.ppm")
            print(f"Shot {index}: Err dialog, frame SHA-256 {digest}", flush=True)
            if not silent:
                break
        current = sd_blocks(log, "write", offset)
        if current > writes:
            # Drain pending I/O for a read-only FAT directory check. The
            # authoritative export and audit run after QEMU closes the drive.
            monitor.request("stop")
            try:
                added = capture_names(card) - known
            finally:
                monitor.request("cont")
            writes = current
            if added and not silent:
                break
        time.sleep(0.5)
    for (value, start), end in zip(phases, ends):
        observations = contact_window(log, start, end)
        print(f"Shot {index}: contacts {value!r} {json.dumps(observations)}", flush=True)

    counters = capture_window(log, offset)
    counters.update(capture_deltas(before, capture_state(monitor)))
    print(f"Shot {index}: pipeline {json.dumps(counters)}", flush=True)
    print(f"Shot {index}: frames={sorted(frames)}, SD writes={sd_blocks(log, 'write', offset)}, "
          f"new DCIM media={[str(path) for path in sorted(added)]}", flush=True)
    return added


def setup_menu(pixels):
    return hashlib.sha256(crop(pixels, SETUP_TITLE_CROP)).hexdigest() == SETUP_TITLE


def shooting_hud(pixels):
    return (hashlib.sha256(crop(pixels, MODE_CROP)).hexdigest() in HUD_MODES
            and hashlib.sha256(crop(pixels, (180, 120, 360, 200))).hexdigest() == DX_PREVIEW
            and hashlib.sha256(crop(pixels, (653, 342, 62, 45))).hexdigest() == SHOOTING_CONTROLS)


def shutter_icon_present(pixels):
    area = crop(pixels, SHUTTER_ICON_CROP)
    # The render of the blank slot in the white DX bar is uniformly white.
    # Check the slot only with a verified shooting HUD and menu ON.
    return area.count(b"\x00") >= 20


def wait_silent_hud(monitor, file, expected_icon=None):
    visible_icon = None

    def matches(_, pixels):
        nonlocal visible_icon
        if not shooting_hud(pixels):
            return False
        visible_icon = hashlib.sha256(crop(pixels, SHUTTER_ICON_CROP)).hexdigest()
        return shutter_icon_present(pixels) and expected_icon in (None, visible_icon)

    try:
        watch(monitor, file, matches, 15)
    except FrameTimeout as exc:
        if visible_icon is not None:
            raise RuntimeError(
                f"{file.stem}: shooting HUD visible, shutter/silent icon unconfirmed; "
                f"slot SHA-256 {visible_icon}"
            ) from exc
        raise
    print(f"{file.stem}: shutter indicator crop SHA-256 {visible_icon}", flush=True)
    return visible_icon


def enable_silent_mode(monitor, run):
    press(monitor, "menu")
    frame = run / "setup-menu.ppm"
    watch(monitor, frame, lambda _, p: setup_menu(p), 15)
    current = sha256(frame)
    for index in range(1, 16):
        if current in (SILENT_ON, SILENT_OFF):
            break
        press(monitor, "up")
        frame = run / f"setup-up-{index:02d}.ppm"
        watch(monitor, frame, lambda digest, p: digest != current and setup_menu(p), 12)
        current = sha256(frame)
    require(current in (SILENT_ON, SILENT_OFF), "Silent mode row not verified")
    if current == SILENT_ON:
        # Exercise both states even when the provisioned NAND starts with ON.
        press(monitor, "right")
        watch(monitor, run / "silent-off.ppm", lambda digest, _: digest == SILENT_OFF, 12)
    press(monitor, "right")
    watch(monitor, run / "silent-on.ppm", lambda digest, _: digest == SILENT_ON, 12)

    press(monitor, "menu")
    frame = run / "menu-tab.ppm"
    pixels = watch(monitor, frame, lambda d, _: d != SILENT_ON, 12)
    if setup_menu(pixels):
        press(monitor, "menu")
    try:
        pixels = watch(monitor, run / "menu-exit.ppm",
                       lambda d, p: shooting_hud(p) or err_frame(d, p), 12)
    except FrameTimeout as exc:
        print(f"Menu exit did not reach the shooting HUD: {exc}", flush=True)
        return False
    if not shooting_hud(pixels):
        print("Menu exit reached Err", flush=True)
        return False
    return True


def run_live(machine, bios, nand, bayer, card, run, boot_timeout, expected_mode, timing,
             *, lens, silent, error_log_plugin):
    known = capture_names(card)
    require(not known, "fresh card already contains captures")
    if silent:
        machine += ",mcu-mode-adc=1531"
        expected_mode = "M"
    if run_session(machine, bios, nand, bayer, card, run, boot_timeout, expected_mode,
                   timing, known, lens=lens, silent=silent, error_log_plugin=error_log_plugin):
        return True
    if not silent:
        return False
    print("Restarting QEMU with the same NAND and card to check the setting", flush=True)
    reboot = run / "reboot"
    reboot.mkdir()
    return run_session(machine, bios, nand, bayer, card, reboot, boot_timeout, expected_mode,
                       timing, known, lens=lens, silent=True, error_log_plugin=error_log_plugin,
                       reboot=True)


def run_session(machine, bios, nand, bayer, card, run, boot_timeout, expected_mode,
                timing, known, *, lens, silent, error_log_plugin, reboot=False):
    with camera(machine, bios, nand, bayer, card, run, lens=lens,
                error_log_plugin=error_log_plugin) as monitor:
        before = capture_state(monitor)
        try:
            if silent:
                require(monitor.get("mcu-mode-adc") == "1531", "M-mode ADC readback differs")
                print("M-mode ADC readback: 1531", flush=True)
            else:
                probe_mode(monitor)
            boot_to_hud(monitor, bayer, run, boot_timeout, expected_mode, lens=lens,
                        remaining=323 if silent else None)
            icon = None
            if silent:
                if not reboot and not enable_silent_mode(monitor, run):
                    return False
                icon = wait_silent_hud(monitor, run / "silent-hud.ppm")
            return shoot_series(monitor, run, card, known, timing, icon=icon)
        finally:
            print(f"Session pipeline: {json.dumps(capture_deltas(before, capture_state(monitor)))}",
                  flush=True)


def shoot_series(monitor, run, card, known, timing, *, icon):
    silent = icon is not None
    monitor.request("trace-event-set-state", name="memory_region_ops_write", enable=True)
    try:
        for index in range(1, 4):
            added = shot(monitor, run, card, index, known, timing, silent=silent)
            if silent:
                require(any(path.suffix.lower() == ".jpg" for path in added),
                        f"shot {index}: no new JPG")
                wait_silent_hud(monitor, run / f"after-shot-{index}-hud.ppm", expected_icon=icon)
            elif not added:
                return False
            known.update(added)
    finally:
        monitor.request("trace-event-set-state", name="memory_region_ops_write", enable=False)
    return True


def offline_checks(card, run, *, min_jpg=0):
    inspect_card(card)
    dest = run / "export"
    export = subprocess.run(
        [sys.executable, ROOT / "tools/sd_export.py", card, "--output", dest],
        text=True, stdout=subprocess.PIPE,
    )
    (run / "sd-export.json").write_text(export.stdout, encoding="utf-8")
    print(export.stdout, end="", flush=True)
    if export.returncode:
        return False
    audit = subprocess.run(
        [sys.executable, ROOT / "tools/audit_media_c103.py", dest,
         "--expected-geometry", "5600x3728", "--min-jpg", str(min_jpg),
         "--json-out", run / "audit.json"],
    )
    report = json.loads(export.stdout)
    print(f"SD export JPG={report['jpg_count']} NEF={report['nef_count']}; "
          f"media audit exit={audit.returncode}", flush=True)
    return audit.returncode == 0


def positive_seconds(raw):
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected finite seconds greater than zero")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img")
    parser.add_argument("--boot-timeout", type=int, default=60)
    parser.add_argument("--expect-mode", choices=sorted(HUD_MODES.values()),
                        help="require the observed HUD glyph before pressing the shutter")
    parser.add_argument("--no-lens", action="store_true",
                        help="disable the lens peer and open the D5 mount contact")
    parser.add_argument("--silent-mode", action="store_true",
                        help="enable all-electronic shutter from the setup menu in M mode")
    parser.add_argument("--half-seconds", type=positive_seconds)
    parser.add_argument("--full-seconds", type=positive_seconds)
    parser.add_argument("--observe-seconds", type=positive_seconds)
    parser.add_argument("--error-log-plugin", type=Path,
                        help="built z63log-c103 plugin for read-only camera-error diagnostics")
    args = parser.parse_args()
    if args.silent_mode and args.expect_mode not in (None, "M"):
        parser.error("--silent-mode requires the M exposure mode")
    timing = (args.half_seconds or (3 if args.silent_mode else 0.5),
              args.full_seconds or (1 if args.silent_mode else 0.5),
              args.observe_seconds or (30 if args.silent_mode else 15))
    parent = ROOT / ".local/runs" / ("m4-1g" if args.silent_mode else "m4-1d")
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="still-", dir=parent))
    print(f"Evidence directory: {run}", flush=True)
    machine, bios = verified_images()
    nand, bayer, card = (run / name for name in ("nand.img", "dx-bars.nz9raw1", "card.img"))
    shutil.copyfile(args.seed, nand)
    make_dx_bayer.write_frame(bayer, pattern="bars", framed=True)
    make_blank_card(card)
    subprocess.run(["mkfs.fat", "-F", "32", card], check=True)
    inspect_card(card)

    try:
        captured = run_live(machine, bios, nand, bayer, card, run, args.boot_timeout,
                            args.expect_mode, timing, lens=not args.no_lens,
                            silent=args.silent_mode, error_log_plugin=args.error_log_plugin)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Live probe failed: {exc}", flush=True)
        captured = False
    audited = offline_checks(card, run, min_jpg=3 if args.silent_mode else 0)
    failures = 0
    for log in sorted(run.rglob("qemu.log")):
        with log.open("r", errors="replace") as stream:
            bad = [line.rstrip() for line in stream if BAD_LOG.search(line)]
        failures += len(bad)
        unmodelled = sum("UNMODELLED" in line.upper() for line in bad)
        stops = sum("Z63_STOP" in line.upper() for line in bad)
        print(f"{log.relative_to(run)}: SD writes={sd_blocks(log, 'write')}; "
              f"UNMODELLED={unmodelled}, Z63_STOP={stops}, matching lines={len(bad)}",
              flush=True)
        for line in bad[-5:]:
            print(line)
    return int(not (captured and audited and not failures))


if __name__ == "__main__":
    sys.exit(main())
