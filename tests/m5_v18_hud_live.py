#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Cold-boot stock and v18 EG images and compare their four DISP scanouts."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from battery_z502 import LOW_BATTERY
from m3_lens_sd_lv import make_blank_card, scanout, startup_error
from m4_still_live_probe import DX_PREVIEW, REMAINING_SHOTS, SHOOTING_CONTROLS, camera, crop, lab_state
from smoke_z502 import QEMU, ROOT, verified_images

import m5_hud_audit as audit
import make_dx_bayer
from eg_patch_check import check_eg_patch


DISP_ERR = ("e1d3914e5da9", "55c89db328d7")
LOCAL = ROOT / ".local/m5-3h"
FORBIDDEN = (*audit.DEFAULT_ERR_HASHES, *DISP_ERR, LOW_BATTERY)
# Measured battery icon area in the shooting HUD, above the remaining-shot count.
BATTERY_ROI = audit.Roi(650, 392, 70, 38)
FAULTS = {name: re.compile(rf"\b{name}\b") for name in ("UNMODELLED", "Z63_STOP")}
DIAGNOSTIC = re.compile(r"\bZ9_1508_GROUP\b.*\(unmodeled output\)")
RUN_ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError)


def synthesize_overlay(stock, plugin, run):
    overlay = run / "eg-overlay.bi"
    with tempfile.TemporaryDirectory(dir=run) as temporary:
        patch_map = Path(temporary) / "patch-map.json"
        with (run / "overlay-build.log").open("wb") as log:
            for tool, arguments in (
                ("zplugin_to_patchmap.py", ["--input", plugin, "--base", stock, "--output", patch_map]),
                ("apply_patch_map.py", ["--base", stock, "--patch-map", patch_map, "--output", overlay]),
            ):
                result = subprocess.run(
                    [sys.executable, ROOT / "tools" / tool, *arguments],
                    stdout=log, stderr=subprocess.STDOUT, timeout=60,
                )
                if result.returncode:
                    raise RuntimeError(f"{tool} exit={result.returncode}; see overlay-build.log")
    return overlay


def shooting_hud(pixels):
    preview = hashlib.sha256(crop(pixels, (180, 120, 360, 200))).hexdigest()
    controls = hashlib.sha256(crop(pixels, (653, 342, 62, 45))).hexdigest()
    remaining = hashlib.sha256(crop(pixels, (608, 435, 54, 36))).hexdigest()
    return (preview == DX_PREVIEW and controls == SHOOTING_CONTROLS
            and remaining in REMAINING_SHOTS)


def capture_frame(monitor, path, timeout, captured):
    """Save only a valid, stable scanout from a new DISP view."""
    probe = path.with_suffix(".probe.ppm")
    deadline = time.monotonic() + timeout
    seen = set()
    last = None
    stable = 0
    samples = 2 if captured else 4
    while time.monotonic() < deadline:
        digest, pixels = scanout(monitor, probe)
        seen.add(digest[:12])
        if digest.startswith(FORBIDDEN) or (pixels and startup_error(pixels)):
            raise RuntimeError(f"{path.stem}: Err or recharge screen ({digest})")
        if pixels and digest not in captured and (any(pixels) if captured else shooting_hud(pixels)):
            stable = stable + 1 if digest == last else 1
            last = digest
            if stable >= samples:
                probe.replace(path)
                print(f"{path.stem} SHA-256: {digest}", flush=True)
                return digest
        else:
            last, stable = None, 0
        time.sleep(min(0.25, max(0, deadline - time.monotonic())))
    raise RuntimeError(f"{path.stem}: no new stable scanout in {timeout:g}s; observed {sorted(seen)}")


def press_disp(monitor):
    monitor.keys("disp")
    try:
        time.sleep(0.19)
    finally:
        monitor.keys("")


def capture_round(label, machine, bios, seed, bayer, run, timeout, frames):
    with tempfile.TemporaryDirectory(dir=run) as temporary:
        nand = Path(temporary) / "nand.img"
        card = Path(temporary) / "card.img"
        shutil.copyfile(seed, nand)
        make_blank_card(card)
        subprocess.run(["mkfs.fat", "-F", "32", card], check=True, timeout=30)
        with camera(machine, bios, nand, bayer, card, run, lens=True) as monitor:
            state = lab_state(monitor, "statistics-state")
            with bayer.open("rb") as source:
                fixture_sha = hashlib.file_digest(source, "sha256").hexdigest()
            geometry = (state["source_width"], state["source_height"], state["source_bits"])
            if (not state["enabled"] or not state["dx_sensor"] or geometry != (5600, 3728, 14)
                    or state["source_sha256"] != fixture_sha):
                raise RuntimeError("QMP did not confirm the DX 5600x3728 RGGB14 fixture")
            if not monitor.get("battery-standin") or monitor.get("mcu-keys") != "":
                raise RuntimeError("unexpected battery stand-in or power-on key state")

            monitor.request("cont")
            capture_frame(monitor, Path(temporary) / f"{label}-startup.ppm", timeout, set())
            # The cold-start DISP position and its first successor render the
            # same HUD. Advance to the latter before recording the four views.
            press_disp(monitor)
            time.sleep(1.0)
            captured = set()
            for mode in audit.DEFAULT_REQUIRED_MODES:
                if captured:
                    press_disp(monitor)
                path = run / f"{label}-{mode}.ppm"
                captured.add(capture_frame(monitor, path, 6 if captured else timeout, captured))
                frames[mode] = path


def count_log_markers(log):
    counts = dict.fromkeys((*FAULTS, "diagnostic_lines"), 0)
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            for key, pattern in FAULTS.items():
                counts[key] += bool(pattern.search(line))
            counts["diagnostic_lines"] += bool(DIAGNOSTIC.search(line))
    return counts


def run_acceptance(machine, stock, overlay, seed, timeout, roi, run):
    bayer = run / "dx-bars.nz9raw1"
    make_dx_bayer.write_frame(bayer, pattern="bars", framed=True)
    errors = []
    rounds = {}
    round_frames = {}
    for label, bios in (("stock", stock), ("patched", overlay)):
        print(f"Cold boot: {label}", flush=True)
        session = run / label
        session.mkdir()
        frames = round_frames[label] = {}
        try:
            capture_round(label, machine, bios, seed, bayer, session, timeout, frames)
        except RUN_ERRORS as error:
            errors.append(f"{label}: {error}")

        log = session / "qemu.log"
        if log.is_file():
            counts = count_log_markers(log)
            if any(counts[key] for key in FAULTS):
                errors.append(f"{label}: QEMU log faults {counts}")
        else:
            counts = None
            errors.append(f"{label}: QEMU log missing")
        print(f"{label} QEMU log: {counts}", flush=True)

        modes = audit.audit_four_modes(
            frames, battery_roi=roi, forbid_hashes=FORBIDDEN,
        )
        errors.extend(f"{label}: {error}" for error in modes["errors"])
        status = "PASS" if modes["pass"] else "FAIL"
        print(f"{label} m5_hud_audit DISP: {status}, {len(frames)}/4 captured, "
              f"{modes['unique_sha256_count']} unique valid frames", flush=True)
        rounds[label] = {"faults": counts, "disp": modes}

    stock_dir, patched_dir = run / "stock", run / "patched"
    compare = audit.audit_stock_vs_patched(
        stock_dir / "stock-view15.ppm", patched_dir / "patched-view15.ppm",
        roi=roi, forbid_hashes=FORBIDDEN,
    )
    errors.extend(f"view15: {error}" for error in compare["errors"])
    status = "PASS" if compare["pass"] else "FAIL"
    print(f"view15 m5_hud_audit stock vs patched: {status}", flush=True)

    roi_diffs = {}
    for mode in audit.DEFAULT_REQUIRED_MODES:
        roi_diff = None
        if all(rounds[label]["disp"]["modes"].get(mode, {}).get("pass") for label in rounds):
            stock_frame = audit.load_frame(round_frames["stock"][mode])
            patched_frame = audit.load_frame(round_frames["patched"][mode])
            roi_diff = audit.diff_rgb_buffers(audit.extract_roi_bytes(stock_frame, roi),
                                             audit.extract_roi_bytes(patched_frame, roi))
        roi_diffs[mode] = roi_diff
        print(f"{mode} battery ROI {roi.to_dict()}: {roi_diff}", flush=True)

    report = {"pass": not errors, "rounds": rounds, "view15_comparison": compare,
              "roi_diffs": roi_diffs, "errors": errors}
    (run / "hud-audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for error in errors:
        print(f"FAIL {error}", flush=True)
    return not errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    overlay = parser.add_mutually_exclusive_group()
    overlay.add_argument("--overlay-eg", type=Path, help="prebuilt local EG overlay")
    overlay.add_argument("--zplugin", type=Path, help="local plugin package or descriptor")
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img")
    parser.add_argument("--timeout", type=float, default=60, help="HUD startup timeout in seconds")
    parser.add_argument("--roi", type=audit.parse_roi, default=BATTERY_ROI,
                        help="battery ROI x,y,w,h (default: %(default)s)")
    args = parser.parse_args()
    if args.overlay_eg is None and args.zplugin is None:
        print("SKIP M5-3h: supply --overlay-eg or --zplugin")
        return 0
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be finite and positive")
    if not QEMU.is_file() or not args.nand_seed.is_file():
        parser.error("build QEMU and supply the local NAND seed")
    try:
        args.roi.validate(*audit.EXPECTED_GEOMETRY)
        machine, stock = verified_images()
        LOCAL.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="hud-", dir=LOCAL))
        print(f"Local evidence: {run.relative_to(ROOT)}", flush=True)
        patched = args.overlay_eg
        if args.zplugin is not None:
            patched = synthesize_overlay(stock, args.zplugin, run)
        summary = check_eg_patch(patched)
        if not summary.startswith("EG: patched"):
            raise ValueError("EG overlay must differ from verified stock")
        print(summary, flush=True)
        passed = run_acceptance(machine, stock, patched.resolve(), args.nand_seed,
                                args.timeout, args.roi, run)
    except RUN_ERRORS as error:
        parser.exit(1, f"FAIL {error}\n")
    if not passed:
        return 1
    print("PASS M5-3h live HUD acceptance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())