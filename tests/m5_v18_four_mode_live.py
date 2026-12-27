#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5-3c: live four-mode (Still/Video x LCD/EVF) v18 battery HUD acceptance.

Boots stock and --eg-patch (default .local/inputs/eg_v11.bi) images, drives the
eye sensor (QMP eye-near) to leave the Still LCD view, and records the battery
ROI of every reachable mode.  The photo/video lever has no QEMU input binding;
the missing pin/output state is reported and the offline contract lives in
tests/test_m5_v18_four_mode.py.  Also compares battery-standin on (8200 mV
full report) with off (empty channel).  Zero guest memory writes."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from battery_z502 import LOW_BATTERY  # noqa: E402
from live_view_z502 import Monitor, board_log_counts  # noqa: E402
from m3_lens_sd_lv import MOUNTED_PINS, kv, make_blank_card, scanout, startup_error  # noqa: E402
from m4_still_live_probe import SD_TRACES, crop  # noqa: E402
from m5_v18_hud_live import count_log_markers, shooting_hud  # noqa: E402
from smoke_z502 import QEMU, SMP, command, verified_images  # noqa: E402
import m5_hud_audit as audit  # noqa: E402
import make_dx_bayer  # noqa: E402

LOCAL = ROOT / ".local/m5-3c"
DEFAULT_EG = ROOT / ".local/inputs/eg_v11.bi"
VIEW_IDS = ("view15", "view16", "view17", "view18")
MODE_ORDER = ("still-lcd", "still-evf", "video-lcd", "video-evf")
# Measured in 720x480 LCD / 1024x768 EVF scanout space (same frame as M5-3g).
BATTERY_ROI = {
    "still-lcd": audit.Roi(650, 392, 69, 38),
    "still-evf": audit.Roi(658, 397, 56, 27),
}
FRAME_GEOMETRY = {"still-lcd": (720, 480), "still-evf": (1024, 768)}
EXPECTED_VIEW_ID = {"still-lcd": "0x15", "still-evf": "0x16",
                    "video-lcd": "0x17", "video-evf": "0x18"}
FORBIDDEN = (*audit.DEFAULT_ERR_HASHES, "e1d3914e5da9", "55c89db328d7", LOW_BATTERY)
RUN_ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError)


def panel_state(monitor):
    return json.loads(monitor.request("qom-get", path="/machine", property="zf-panel-state"))


def wait_panel(monitor, predicate, timeout, description):
    deadline = time.monotonic() + timeout
    state = panel_state(monitor)
    while not predicate(state):
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{description}: {state}")
        time.sleep(0.25)
        state = panel_state(monitor)
    return state


def wait_hud(monitor, probe, timeout):
    """Wait for a non-Err shooting HUD scanout and return (digest, pixels)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        digest, pixels = scanout(monitor, probe)
        if pixels and (digest.startswith(FORBIDDEN) or startup_error(pixels)):
            raise RuntimeError(f"Err screen before shooting HUD ({digest})")
        if pixels and shooting_hud(pixels):
            return digest, pixels
        time.sleep(0.25)
    raise RuntimeError(f"no shooting HUD in {timeout:g}s")


@contextmanager
def camera_session(machine, bios, nand, bayer, card, run, *, battery_standin):
    """m4_still_live_probe.camera copy that can omit battery-standin=on."""
    machine += (f",lens=on,mcu-pins={kv(MOUNTED_PINS)},"
                + ("battery-standin=on," if battery_standin else "")
                + f"z9-capture=on,z9-capture-raw={kv(bayer)},zf-sd-drive=sd0,nand={kv(nand)}")
    with tempfile.TemporaryDirectory(prefix="m5c-qmp-") as temp:
        address = Path(temp) / "qmp"
        args = command(machine, SMP, "-bios", bios, "-no-reboot",
                       "-drive", f"if=none,id=sd0,format=raw,file={kv(card)}")
        args[args.index("-qmp") + 1] = f"unix:{address},server=on,wait=off"
        for event in SD_TRACES:
            args.extend(("-trace", f"enable={event}"))
        env = {**os.environ, "Z502_TRACE_FRAMES": "1", "Z502_SHUTTER_TRACE": "1",
               "Z502_LENS_TRACE": "1"}
        with (run / "qemu.log").open("wb") as log, subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env,
        ) as proc, socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            try:
                deadline = time.monotonic() + 20
                while not address.exists():
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("QEMU did not open the QMP socket")
                    time.sleep(0.1)
                sock.connect(str(address))
                monitor = Monitor(sock)
                with monitor.replies:
                    monitor.request("qmp_capabilities")
                    try:
                        yield monitor
                    finally:
                        if proc.poll() is None:
                            monitor.request("quit")
                            proc.wait(timeout=15)
                        if proc.returncode != 0:
                            raise RuntimeError(f"QEMU exit={proc.returncode}")
            finally:
                if proc.poll() is None:
                    proc.kill()


def snapshot(monitor, prefix):
    """zf-panel-snapshot writes prefix.lcd.ppm, prefix.evf.ppm and prefix.json."""
    monitor.request("qom-set", path="/machine", property="zf-panel-snapshot",
                    value=str(prefix))
    return json.loads(Path(str(prefix) + ".json").read_text(encoding="utf-8"))


def eye_near(monitor, near, timeout):
    monitor.request("qom-set", path="/machine", property="eye-near", value=near)
    if near:
        return wait_panel(monitor, lambda s: s["mode"] == 1 and not s["evf"]["blank"]
                          and s["evf"]["frames"] > 0, timeout, "eye-near EVF did not come up")
    return wait_panel(monitor, lambda s: s["mode"] == 0 and not s["lcd"]["blank"]
                      and s["lcd"]["frames"] > 0, timeout, "eye-far LCD did not return")


def capture_round(label, bios, machine, bayer, seed, timeout, run, report, errors):
    session = run / label
    session.mkdir(parents=True, exist_ok=True)
    nand = session / "nand.img"
    card = session / "card.img"
    shutil.copyfile(seed, nand)
    make_blank_card(card)
    subprocess.run(["mkfs.fat", "-F", "32", card], check=True, timeout=30)
    frames = {}
    states = {}
    try:
        with camera_session(machine, bios, nand, bayer, card, session, battery_standin=True) as m:
            m.request("cont")
            wait_hud(m, session / "boot-probe.ppm", timeout)
            states["still-lcd"] = panel_state(m)
            snapshot(m, session / "still-lcd")
            frames["still-lcd"] = session / "still-lcd.lcd.ppm"
            states["still-evf"] = eye_near(m, True, timeout)
            snapshot(m, session / "still-evf")
            frames["still-evf"] = session / "still-evf.evf.ppm"
            eye_near(m, False, timeout)
            report["reachable_modes"] = ["still-lcd", "still-evf"]
            report["eye_state"] = json.loads(m.request("qom-get", path="/machine", property="zf-eye-state"))
    except RUN_ERRORS as error:
        errors.append(f"{label}: {error}")
    log = session / "qemu.log"
    if log.is_file():
        faults, idle = board_log_counts(log)
        markers = count_log_markers(log)
        report["faults"] = {"board_log": faults, "diagnostic_lines": markers["diagnostic_lines"]}
        if any(faults.get(name, 0) for name in ("UNMODELLED", "Z63_STOP")):
            errors.append(f"{label}: QEMU log faults {faults}")
    else:
        errors.append(f"{label}: QEMU log missing")
    for mode, path in frames.items():
        _, info = audit.inspect_frame(path, expected_geometry=FRAME_GEOMETRY[mode],
                                      roi=BATTERY_ROI[mode], forbid_hashes=FORBIDDEN)
        report.setdefault("frames", {})[mode] = info
        if not info["pass"]:
            errors.extend(f"{label}/{mode}: {err}" for err in info["errors"])
    report["states"] = states
    report["frames_kind"] = {k: str(v) for k, v in frames.items()}
    report["paths"] = {k: str(v) for k, v in frames.items()}
    return frames


def battery_standin_round(label, bios, machine, bayer, seed, timeout, run, errors):
    session = run / f"battery-{label}"
    session.mkdir(parents=True, exist_ok=True)
    nand = session / "nand.img"
    card = session / "card.img"
    shutil.copyfile(seed, nand)
    make_blank_card(card)
    subprocess.run(["mkfs.fat", "-F", "32", card], check=True, timeout=30)
    enabled = label == "on"
    try:
        with camera_session(machine, bios, nand, bayer, card,
                            session, battery_standin=enabled) as m:
            m.request("cont")
            wait_hud(m, session / "boot-probe.ppm", timeout)
            snapshot(m, session / "hud")
            fields = {}
            for addr in (0x0A03CAF3EC, 0x0A03CAEE1C, 0x0A03CAEE94):
                out = m.request("human-monitor-command", **{"command-line": f"xp /1wx {addr:#x}"})
                fields[f"{addr:#x}"] = out.strip()
            return session / "hud.lcd.ppm", fields
    except RUN_ERRORS as error:
        errors.append(f"battery-standin-{label}: {error}")
        return None, {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eg-patch", type=Path, default=DEFAULT_EG,
                        help="patched EG image (default: %(default)s)")
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img")
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    if not QEMU.is_file() or not args.nand_seed.is_file() or not args.eg_patch.is_file():
        parser.error("need .local/build QEMU, NAND seed and --eg-patch image")
    machine, stock = verified_images()
    LOCAL.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="four-mode-", dir=LOCAL))
    print(f"Local evidence: {run.relative_to(ROOT)}", flush=True)
    bayer = run / "dx-bars.nz9raw1"
    make_dx_bayer.write_frame(bayer, pattern="bars", framed=True)
    errors = []
    report = {"pass": False, "eg_patch": str(args.eg_patch), "rounds": {},
              "roi_diffs": {}, "battery_standin": {}, "errors": errors}
    for label, bios in (("stock", stock), ("patched", args.eg_patch.resolve())):
        print(f"Cold boot: {label}", flush=True)
        report["rounds"][label] = {}
        capture_round(label, bios, machine, bayer, args.nand_seed, args.timeout, run,
                      report["rounds"][label], errors)
    for mode in ("still-lcd", "still-evf"):
        try:
            a = audit.load_frame(run / "stock" / f"{mode}.lcd.ppm") if mode == "still-lcd" else audit.load_frame(run / "stock" / "still-evf.evf.ppm")
            b = audit.load_frame(run / "patched" / f"{mode}.lcd.ppm") if mode == "still-lcd" else audit.load_frame(run / "patched" / "still-evf.evf.ppm")
            diff = audit.diff_rgb_buffers(audit.extract_roi_bytes(a, BATTERY_ROI[mode]),
                                           audit.extract_roi_bytes(b, BATTERY_ROI[mode]))
            report["roi_diffs"][mode] = diff
            print(f"{mode} battery ROI {BATTERY_ROI[mode].to_dict()}: {diff}", flush=True)
            if diff["diff_pixels"] == 0:
                errors.append(f"{mode}: stock and patched battery ROI identical")
        except (OSError, ValueError) as error:
            errors.append(f"{mode} roi diff: {error}")
    # Video modes cannot be entered: photo/video lever is not bound (see contract test).
    report["video_switch"] = {
        "bound": False,
        "blocked": "photo/video lever has no QEMU input binding",
        "unbound_matrix_cell": {"row": "PF2", "col": "PF9", "state_index": 4, "bit": "0x80"},
        "observed_stop": "Z63 BLK-FAM unmodeled write addr=0x015432004 size=4 value=0x101 pc=0x040c26e08",
        "note": "candidate from temporary naming probe; view17/view18 pixels not measured",
    }
    on_frame, on_fields = battery_standin_round("on", args.eg_patch.resolve(), machine, bayer, args.nand_seed, args.timeout, run, errors)
    off_frame, off_fields = battery_standin_round("off", args.eg_patch.resolve(), machine, bayer, args.nand_seed, args.timeout, run, errors)
    report["battery_standin"] = {"on": on_fields, "off": off_fields}
    if on_frame is not None and off_frame is not None:
        da = audit.load_frame(on_frame)
        db = audit.load_frame(off_frame)
        report["battery_standin"]["roi_diff"] = audit.diff_rgb_buffers(
            audit.extract_roi_bytes(da, BATTERY_ROI["still-lcd"]),
            audit.extract_roi_bytes(db, BATTERY_ROI["still-lcd"]))
        report["battery_standin"]["sha_on"] = da.file_sha256
        report["battery_standin"]["sha_off"] = db.file_sha256
    report["pass"] = not errors
    out = run / "four-mode-audit.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for error in errors:
        print(f"FAIL {error}", flush=True)
    if errors:
        return 1
    print("PASS M5-3c live four-mode HUD acceptance (still LCD/EVF measured; video gap reported)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())