#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5-3a live probe on V1.1 combo EG: M4 passthrough single-shot + C15 1+1 probe.

Zero guest memory writes: never spoofs HSFC_MODE (0x0a03ce7a48) or bypasses gates.
Uses only native MCU keys, touch events, and read-only QMP/HMC inspection.
"""

from __future__ import annotations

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

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import m3_lens_sd_lv as lv
from m4_he_still import configure, live, release, state, tap, touch
from eg_patch_check import check_eg_patch
from sd_export import export

HSFC_MODE_ADDR = 0x0A03CE7A48
HSFC_MODE_LABELS = {
    0: "S/other(0)",
    1: "CL/other(1)",
    2: "non-HSFC(2)",
    3: "C30(3)",
    4: "C120(4)",
    5: "C60(5)",
    6: "C15(6)",
}
PRIVATE_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]+(?:Users|qwen3\.8)[\\/]+[^\s\"']+|/(?:home|mnt/[a-z])/[^\s\"']+)",
    re.IGNORECASE,
)


def sanitize_text(text: str) -> str:
    return PRIVATE_PATH_RE.sub("<private-path>", text)


def hmc_read(monitor, cmd: str) -> str:
    return monitor.request("human-monitor-command", **{"command-line": cmd}).strip()


def read_hsfc_mode(monitor) -> dict:
    raw = hmc_read(monitor, f"xp /4xb {HSFC_MODE_ADDR:#x}")
    m = re.search(r":\s*0x([0-9a-fA-F]{2})", raw)
    val = int(m.group(1), 16) if m else None
    return {
        "addr": f"{HSFC_MODE_ADDR:#012x}",
        "raw": raw,
        "value": val,
        "label": HSFC_MODE_LABELS.get(val, f"unknown({val})"),
        "v11_active_gate": val in (3, 6),
    }


def read_cpu_pcs(monitor) -> dict:
    pcs = {}
    for idx in range(5):
        try:
            out = hmc_read(monitor, f"info registers") if idx == 0 else ""
            if idx == 0:
                m = re.search(r"PC=([0-9a-fA-F]+)", out)
                if m:
                    pcs["cpu0"] = "0x" + m.group(1).lower()
            else:
                out = monitor.request(
                    "human-monitor-command",
                    **{"command-line": "info registers", "cpu-index": idx},
                )
                m = re.search(r"(?:PC|R15)=([0-9a-fA-F]+)", out)
                if m:
                    pcs[f"cpu{idx}"] = "0x" + m.group(1).lower()
        except Exception as exc:  # pragma: no cover - diagnostic only
            pcs[f"cpu{idx}"] = f"err:{exc}"
    return pcs


def wait_sd_flush(card: Path, expected_min: int, timeout: float = 25.0) -> list[tuple[str, int]]:
    deadline = time.monotonic() + timeout
    stable = None
    last: list[tuple[str, int]] = []
    while time.monotonic() < deadline:
        try:
            rows = [(Path(r["path"]).name, r["size"]) for r in export(card)["files"]]
        except Exception:
            rows = []
        last = rows
        if len(rows) >= expected_min and all(sz > 0 for _, sz in rows):
            if rows == stable:
                return rows
            stable = rows
        time.sleep(0.75)
    return last


def configure_pre_03s_via_imenu(monitor, run: Path) -> dict:
    """Open native i-menu -> PRE options -> select PRE 0.3s -> confirm."""
    tap(monitor, "i")
    time.sleep(0.6)
    monitor.screendump(run / "c15-01-imenu.ppm")
    touch(monitor, 420, 315)  # slot 4: Pre-release capture options
    time.sleep(0.6)
    before = monitor.screendump(run / "c15-02-pre-before.ppm")
    tap(monitor, "right")  # PRE OFF -> PRE 0.3s
    time.sleep(0.4)
    after = monitor.screendump(run / "c15-03-pre-03s.ppm")
    tap(monitor, "ok")
    time.sleep(0.5)
    tap(monitor, "i")
    time.sleep(0.6)
    monitor.screendump(run / "c15-04-hud-after-pre.ppm")
    return {
        "pre_menu_changed": hashlib.sha256(before).digest() != hashlib.sha256(after).digest(),
        "before_sha256": hashlib.sha256(before).hexdigest()[:16],
        "after_sha256": hashlib.sha256(after).hexdigest()[:16],
    }


def probe_precapture_1plus1(monitor, run: Path, card: Path, before_files: set[str]) -> dict:
    """Run one 1+1 shutter sequence (half hold -> half+full -> release) and capture diagnostics."""
    before_state = {
        "raw": state(monitor, "primary-d980-single-frame-state"),
        "he": state(monitor, "engine152c-he-still-state"),
        "jpeg": state(monitor, "engine15e2-jpeg-state"),
        "reset": state(monitor, "primary-reset-state"),
        "chan": state(monitor, "event1508-channel-state"),
    }
    try:
        monitor.keys("half")
        time.sleep(0.8)
        mid_pcs = read_cpu_pcs(monitor)
        monitor.keys("half+full")
        time.sleep(0.5)
    finally:
        monitor.keys("")

    deadline = time.monotonic() + 30.0
    err_seen = False
    while time.monotonic() < deadline:
        time.sleep(0.75)
        frame = run / "c15-05-after-release.ppm"
        ppm = monitor.screendump(frame)
        try:
            lv.reject_error_frame(ppm, hashlib.sha256(ppm).hexdigest(), frame.stem)
        except RuntimeError:
            err_seen = True
            break
        raw = state(monitor, "primary-d980-single-frame-state")
        he = state(monitor, "engine152c-he-still-state")
        if (raw["frames"] > before_state["raw"]["frames"]
                and he["stop_acks"] > before_state["he"]["stop_acks"]
                and not he["pending"] and not he["stop_pending"]):
            time.sleep(1.5)
            break

    after_state = {
        "raw": state(monitor, "primary-d980-single-frame-state"),
        "he": state(monitor, "engine152c-he-still-state"),
        "jpeg": state(monitor, "engine15e2-jpeg-state"),
        "reset": state(monitor, "primary-reset-state"),
        "chan": state(monitor, "event1508-channel-state"),
    }
    end_pcs = read_cpu_pcs(monitor)
    rows = wait_sd_flush(card, len(before_files) + 1, timeout=15.0)
    new_files = [(name, sz) for name, sz in rows if name not in before_files]
    return {
        "err_seen": err_seen,
        "mid_half_pcs": mid_pcs,
        "end_pcs": end_pcs,
        "deltas": {
            "d980_frames": after_state["raw"]["frames"] - before_state["raw"]["frames"],
            "d980_requests": after_state["raw"]["requests"] - before_state["raw"]["requests"],
            "he_jobs": after_state["he"]["jobs"] - before_state["he"]["jobs"],
            "he_acks": after_state["he"]["acks"] - before_state["he"]["acks"],
            "he_stop_acks": after_state["he"]["stop_acks"] - before_state["he"]["stop_acks"],
            "jpeg_jobs": after_state["jpeg"]["jobs"] - before_state["jpeg"]["jobs"],
            "resets": after_state["reset"]["completed"] - before_state["reset"]["completed"],
            "chan_timing_active": after_state["chan"]["timing_active"],
        },
        "new_files": [{"name": n, "bytes": s} for n, s in new_files],
        "new_nef_count": sum(1 for n, _ in new_files if n.lower().endswith(".nef")),
        "new_jpg_count": sum(1 for n, _ in new_files if n.lower().endswith(".jpg")),
    }


def scan_log(log_path: Path) -> dict:
    text = log_path.read_text(errors="replace")
    return {
        "unmodelled": text.count("UNMODELLED"),
        "z63_stop": text.count("Z63_STOP"),
        "z63_power": text.count("Z63_POWER"),
        "stop_ack_700f": text.count("addr=150c0014 value=700f requested=0 stopped=0 pending=0"),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eg-patch", type=Path, default=ROOT / ".local/inputs/eg_v11.bi")
    parser.add_argument("--nand-seed", type=Path, default=ROOT / ".local/m0-6/nand_prov.img")
    parser.add_argument("--sd-seed", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=90.0)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    summary = check_eg_patch(args.eg_patch)
    if not summary.startswith("EG: patched"):
        parser.exit(1, f"FAIL expected patched EG image, got: {summary}\n")
    print(summary, flush=True)

    parent = ROOT / ".local/runs/m5-v11-boot-probe"
    parent.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="probe-", dir=parent))
    print(f"Evidence dir: {run.relative_to(ROOT)}", flush=True)

    card, nand = run / "card.img", run / "nand.img"
    subprocess.run(
        [lv.QEMU.with_name("qemu-img"), "convert", "-f", "raw", "-O", "raw", "-S", "4k",
         args.sd_seed, card],
        check=True,
    )
    lv.inspect_card(card)
    lv.require(not export(card)["files"], "expected empty DCIM on SD seed")
    shutil.copyfile(args.nand_seed, nand)

    machine, _ = lv.verified_images()
    machine += ",mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7"
    bayer = lv.make_dx_fixture(run)
    bios = str(args.eg_patch.resolve())

    report: dict = {
        "schema": "z502-c103-m5-v11-boot-probe/1",
        "eg_check": summary,
        "boot_ok": False,
        "single_shot_passthrough": {"pass": False},
        "c15_1plus1_probe": {"status": "not_run"},
    }

    with lv.camera(machine, bios, nand, bayer, card, run / "cam") as monitor:
        lv.boot(monitor, run, bayer, args.timeout)
        report["boot_ok"] = True
        cold_hsfc = read_hsfc_mode(monitor)
        report["cold_hsfc_mode"] = cold_hsfc
        print(f"Cold HSFC_MODE: {cold_hsfc['label']} ({cold_hsfc['raw']})", flush=True)

        # Stage 1: Single-shot passthrough (M4 parity: Silent ON + RAW + JPEG Normal)
        configure(monitor, run)
        live(monitor, run, 0)
        release(monitor, run, 1)
        shot1_rows = wait_sd_flush(card, 2, timeout=25.0)
        shot1_snap = json.loads((run / "shot-1.json").read_text(encoding="utf-8"))
        report["single_shot_passthrough"] = {
            "hsfc_mode": cold_hsfc["label"],
            "files": [{"name": n, "bytes": s} for n, s in shot1_rows],
            "nef_count": sum(1 for n, _ in shot1_rows if n.lower().endswith(".nef")),
            "jpg_count": sum(1 for n, _ in shot1_rows if n.lower().endswith(".jpg")),
            "d980_frames": shot1_snap["primary-d980-single-frame-state"]["frames"],
            "he_jobs": shot1_snap["engine152c-he-still-state"]["jobs"],
            "he_acks": shot1_snap["engine152c-he-still-state"]["acks"],
            "he_stop_acks": shot1_snap["engine152c-he-still-state"]["stop_acks"],
            "jpeg_jobs": shot1_snap["engine15e2-jpeg-state"]["jobs"],
            "post_shot_timing_active": shot1_snap["event1508-channel-state"]["timing_active"],
            "post_shot_resets": shot1_snap["primary-reset-state"]["completed"],
            "pass": (
                sum(1 for n, _ in shot1_rows if n.lower().endswith(".nef")) == 1
                and sum(1 for n, _ in shot1_rows if n.lower().endswith(".jpg")) == 1
                and shot1_snap["primary-d980-single-frame-state"]["frames"] == 1
                and shot1_snap["engine152c-he-still-state"]["acks"] == 1
                and shot1_snap["engine152c-he-still-state"]["stop_acks"] == 1
                and shot1_snap["event1508-channel-state"]["timing_active"]
            ),
        }
        print(f"Single-shot passthrough: {report['single_shot_passthrough']}", flush=True)

        # Stage 2: Native PRE 0.3s + 1+1 probe (zero guest_writes)
        before_names = {n for n, _ in shot1_rows}
        pre_ui = configure_pre_03s_via_imenu(monitor, run)
        pre_hsfc = read_hsfc_mode(monitor)
        burst = probe_precapture_1plus1(monitor, run, card, before_names)
        if pre_hsfc["v11_active_gate"]:
            status = "c15_gate_active" if (burst["new_nef_count"] >= 2 and burst["new_jpg_count"] == 0) else "c15_blocked"
        else:
            status = "blocked_release_mode_button_unmapped"
        report["c15_1plus1_probe"] = {
            "status": status,
            "reason": (
                "V1.1 gate active" if pre_hsfc["v11_active_gate"]
                else (
                    "Physical Release Mode button is not mapped in nikon-z502-matrix.h; "
                    f"HSFC_MODE remained {pre_hsfc['label']} after native i-menu PRE 0.3s selection"
                )
            ),
            "pre_ui": pre_ui,
            "hsfc_mode_after_pre": pre_hsfc,
            "probe_1plus1": burst,
        }
        print(f"C15 1+1 probe: {report['c15_1plus1_probe']}", flush=True)

    logs = scan_log(run / "cam/qemu.log")
    report["qemu_log"] = logs
    print(f"QEMU log checks: {logs}", flush=True)

    out_dir = run / "export"
    manifest = export(card, out_dir)
    audit_json = run / "audit.json"
    audit_res = subprocess.run(
        [sys.executable, str(ROOT / "tools/audit_media_c103.py"), str(out_dir),
         "--min-jpg", "1", "--min-nef", "1", "--json-out", str(audit_json)],
        capture_output=True, text=True, check=False,
    )
    report["media_audit"] = {
        "exit_code": audit_res.returncode,
        "exported_count": len(manifest["files"]),
        "files": [{"name": Path(f["path"]).name, "bytes": f["size"]} for f in manifest["files"]],
    }
    report["overall_passthrough_pass"] = bool(
        report["boot_ok"]
        and report["single_shot_passthrough"]["pass"]
        and logs["unmodelled"] == 0
        and logs["z63_stop"] == 0
        and logs["z63_power"] == 0
        and logs["stop_ack_700f"] >= 1
        and audit_res.returncode == 0
    )

    rendered = sanitize_text(json.dumps(report, indent=2) + "\n")
    (run / "report.json").write_text(rendered, encoding="utf-8")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    print(f"overall_passthrough_pass={report['overall_passthrough_pass']} "
          f"c15_status={report['c15_1plus1_probe']['status']}", flush=True)
    return 0 if report["overall_passthrough_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
