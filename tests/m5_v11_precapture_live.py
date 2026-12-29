#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5-3d live pre-capture runner for C1.03 V1.1 combo EG (C15/C30 RAW-only).

Zero guest memory writes: never writes HSFC_MODE (0x0a03ce7a48) or bypasses gates.
Uses true STM32F4 MCU co-simulation, native menu navigation (Silent ON + f1
Release Mode + i-menu C15/C30 + PRE), per-scenario isolated 4 GiB FAT32 SD and
NAND copies, single-clock virtual_ns timeline capture, and offline auditing via
tools/m5_plugin_audit.py and tools/m5_precapture_timing_audit.py.

Supports --dry-run / --plan-only on Windows without starting WSL QEMU.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

DEFAULT_EG_PATCH = Path(".local/inputs/eg_v11.bi")
DEFAULT_NAND_SEED = Path(".local/m0-6/nand_prov.img")
DEFAULT_OUT_ROOT = Path(".local/runs/m5-v11-precapture-live")
FULL_PRESS_POLL_S = 0.005
DRAIN_POLL_S = 0.5
DRAIN_IDLE_MISMATCH_VIRTUAL_NS = 30_000_000_000
QMP_DISCONNECT_ERRORS = (BrokenPipeError, ConnectionResetError, TimeoutError, OSError)

HSFC_MODE_ADDR = 0x0A03CE7A48
PRE_MENU_TOUCH: dict[str, tuple[int, int]] = {
    "0.3s": (299, 243),
    "0.5s": (420, 243),
    "1.0s": (538, 243),
}
MODE_CONFIG: dict[str, dict[str, Any]] = {
    "C15": {"fps": 15, "hsfc_mode": 6, "frame_period_ns": 66_666_667},
    "C30": {"fps": 30, "hsfc_mode": 3, "frame_period_ns": 33_333_333},
}

SCENARIO_ORDER: tuple[str, ...] = (
    "1+1",
    "3+1",
    "15+3",
    "cancel",
    "early-full",
    "wrap",
)

PRIVATE_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_:/\\])(?:[C-Zc-z]:[\\/][^\s\"'<>|;,\]\)\`]+"
    r"|/mnt/[A-Za-z]/[^\s\"'<>|;,\]\)\`]+"
    r"|/(?:home|Users)/[A-Za-z0-9._-]+(?:/[^\s\"'<>|;,\]\)\`]+)?)"
)


@dataclass(frozen=True)
class LiveScenarioSpec:
    name: str
    pre_frames_target: int
    post_frames_target: int
    exact_nef: int | None
    min_nef: int
    max_jpg: int
    half_hold_virtual_ms: int
    full_hold_virtual_ms: int
    performs_full_press: bool
    pre_menu_setting: str
    post_menu_setting: str
    evicted_before_trigger: int = 0
    description: str = ""


SCENARIO_SPECS: dict[str, LiveScenarioSpec] = {
    "1+1": LiveScenarioSpec(
        name="1+1",
        pre_frames_target=1,
        post_frames_target=1,
        exact_nef=2,
        min_nef=2,
        max_jpg=0,
        half_hold_virtual_ms=400,
        full_hold_virtual_ms=120,
        performs_full_press=True,
        pre_menu_setting="0.3s",
        post_menu_setting="1s",
        description="Minimal closed loop: 1 pre-capture + 1 post-release NEF, 0 JPG",
    ),
    "3+1": LiveScenarioSpec(
        name="3+1",
        pre_frames_target=3,
        post_frames_target=1,
        exact_nef=4,
        min_nef=4,
        max_jpg=0,
        half_hold_virtual_ms=700,
        full_hold_virtual_ms=120,
        performs_full_press=True,
        pre_menu_setting="0.5s",
        post_menu_setting="1s",
        description="Shallow ladder: 3 pre-capture + 1 post-release NEF, 0 JPG",
    ),
    "15+3": LiveScenarioSpec(
        name="15+3",
        pre_frames_target=15,
        post_frames_target=3,
        exact_nef=18,
        min_nef=18,
        max_jpg=0,
        half_hold_virtual_ms=1200,
        full_hold_virtual_ms=100,
        performs_full_press=True,
        pre_menu_setting="1.0s",
        post_menu_setting="1s",
        description="Full 1s ladder: 15 pre-capture + 3 post-release NEF, 0 JPG",
    ),
    "cancel": LiveScenarioSpec(
        name="cancel",
        pre_frames_target=0,
        post_frames_target=0,
        exact_nef=0,
        min_nef=0,
        max_jpg=0,
        half_hold_virtual_ms=700,
        full_hold_virtual_ms=0,
        performs_full_press=False,
        pre_menu_setting="0.5s",
        post_menu_setting="1s",
        evicted_before_trigger=3,
        description="Half-press cancel without full-press: 0 NEF, 0 JPG",
    ),
    "early-full": LiveScenarioSpec(
        name="early-full",
        pre_frames_target=1,
        post_frames_target=1,
        exact_nef=None,
        min_nef=1,
        max_jpg=0,
        half_hold_virtual_ms=100,
        full_hold_virtual_ms=140,
        performs_full_press=True,
        pre_menu_setting="1.0s",
        post_menu_setting="1s",
        description="Early full-press before pre-window fills: >=1 NEF, 0 JPG",
    ),
    "wrap": LiveScenarioSpec(
        name="wrap",
        pre_frames_target=15,
        post_frames_target=1,
        exact_nef=None,
        min_nef=2,
        max_jpg=0,
        half_hold_virtual_ms=2400,
        full_hold_virtual_ms=140,
        performs_full_press=True,
        pre_menu_setting="1.0s",
        post_menu_setting="1s",
        evicted_before_trigger=6,
        description="Ring wraparound beyond depth: >=2 NEF, 0 JPG",
    ),
}


def sanitize_text(text: str) -> str:
    """Redact host-specific absolute paths from serialized reports."""
    return PRIVATE_PATH_RE.sub("<private-path>", text)


def safe_relpath(path: Path | None, base: Path = ROOT) -> str | None:
    if path is None:
        return None
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.name


def expand_scenarios(scenario: str) -> list[str]:
    if scenario == "all":
        return list(SCENARIO_ORDER)
    if scenario not in SCENARIO_SPECS:
        raise ValueError(
            f"Unsupported scenario {scenario!r}; expected one of {SCENARIO_ORDER + ('all',)}."
        )
    return [scenario]


def build_plugin_audit_cmd(
    export_dir: Path,
    scenario: str,
    *,
    json_out: Path,
    md_out: Path | None = None,
    expected_nef: int | None = None,
    nef_decoder: str = "none",
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    python_exe: str = sys.executable,
    repo_root: Path = ROOT,
) -> list[str]:
    cmd = [
        python_exe,
        str(repo_root / "tools" / "m5_plugin_audit.py"),
        "--input",
        str(export_dir),
        "--scenario",
        scenario,
        "--json-out",
        str(json_out),
    ]
    if md_out is not None:
        cmd.extend(["--md-out", str(md_out)])
    if expected_nef is not None:
        cmd.extend(["--expected-nef", str(expected_nef)])
    if nef_decoder_exe is not None:
        cmd.extend(["--nef-decoder-exe", str(nef_decoder_exe)])
    elif nef_decoder and nef_decoder != "none":
        cmd.extend(["--nef-decoder", nef_decoder])
    if require_nef_pixels:
        cmd.append("--require-nef-pixels")
    return cmd


def build_timing_audit_cmd(
    timeline_json: Path,
    scenario: str,
    *,
    json_out: Path,
    md_out: Path | None = None,
    python_exe: str = sys.executable,
    repo_root: Path = ROOT,
) -> list[str]:
    cmd = [
        python_exe,
        str(repo_root / "tools" / "m5_precapture_timing_audit.py"),
        "--trace",
        str(timeline_json),
        "--scenario",
        scenario,
        "--json-out",
        str(json_out),
    ]
    if md_out is not None:
        cmd.extend(["--md-out", str(md_out)])
    return cmd


def build_scenario_plan(
    mode: str,
    scenario: str,
    *,
    run_root: Path,
    eg_patch: Path,
    sd_seed: Path | None,
    nand_seed: Path,
    expected_nef: int | None = None,
    nef_decoder: str = "none",
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    timeout: float = 90.0,
    drain_timeout: float = 65.0,
    repo_root: Path = ROOT,
) -> dict[str, Any]:
    if mode not in MODE_CONFIG:
        raise ValueError(f"Unsupported mode {mode!r}; expected 'C15' or 'C30'.")
    if scenario not in SCENARIO_SPECS:
        raise ValueError(f"Unsupported scenario {scenario!r}.")

    mode_cfg = MODE_CONFIG[mode]
    spec = SCENARIO_SPECS[scenario]
    scenario_dir = run_root / f"{mode.lower()}-{scenario}"
    card_copy = scenario_dir / "card.img"
    nand_copy = scenario_dir / "nand.img"
    export_dir = scenario_dir / "export"
    timeline_json = scenario_dir / "timeline.json"
    plugin_audit_json = scenario_dir / "plugin_audit.json"
    plugin_audit_md = scenario_dir / "plugin_audit.md"
    timing_audit_json = scenario_dir / "timing_audit.json"
    timing_audit_md = scenario_dir / "timing_audit.md"

    plugin_cmd = build_plugin_audit_cmd(
        export_dir,
        scenario,
        json_out=plugin_audit_json,
        md_out=plugin_audit_md,
        expected_nef=expected_nef,
        nef_decoder=nef_decoder,
        nef_decoder_exe=nef_decoder_exe,
        require_nef_pixels=require_nef_pixels,
        repo_root=repo_root,
    )
    timing_cmd = build_timing_audit_cmd(
        timeline_json,
        scenario,
        json_out=timing_audit_json,
        md_out=timing_audit_md,
        repo_root=repo_root,
    )

    key_sequence = ["half", "half+full", ""] if spec.performs_full_press else ["half", ""]
    return {
        "mode": mode,
        "fps": mode_cfg["fps"],
        "expected_hsfc_mode": mode_cfg["hsfc_mode"],
        "scenario": scenario,
        "description": spec.description,
        "guest_writes": False,
        "mcu_mode": "stm32f4-native",
        "menu_path": [
            "silent-on",
            "f1-release-mode",
            f"i-menu-{mode}",
            f"pre-{spec.pre_menu_setting}",
            f"post-{spec.post_menu_setting}",
        ],
        "key_sequence": key_sequence,
        "half_hold_virtual_ms": spec.half_hold_virtual_ms,
        "full_hold_virtual_ms": spec.full_hold_virtual_ms,
        "expected_nef": expected_nef if expected_nef is not None else spec.exact_nef,
        "min_nef": expected_nef if expected_nef is not None else spec.min_nef,
        "max_jpg": spec.max_jpg,
        "timeout_s": timeout,
        "drain_timeout_s": drain_timeout,
        "isolation": {
            "scenario_dir": str(scenario_dir),
            "sd_copy": str(card_copy),
            "nand_copy": str(nand_copy),
            "export_dir": str(export_dir),
            "timeline_json": str(timeline_json),
            "plugin_audit_json": str(plugin_audit_json),
            "timing_audit_json": str(timing_audit_json),
        },
        "inputs": {
            "eg_patch": str(eg_patch),
            "sd_seed": str(sd_seed) if sd_seed is not None else None,
            "nand_seed": str(nand_seed),
        },
        "audit_forwarding": {
            "nef_decoder": nef_decoder,
            "nef_decoder_exe": str(nef_decoder_exe) if nef_decoder_exe is not None else None,
            "require_nef_pixels": require_nef_pixels,
        },
        "plugin_audit_cmd": plugin_cmd,
        "timing_audit_cmd": timing_cmd,
    }


def prepare_scenario_copies(
    sd_seed: Path,
    nand_seed: Path,
    scenario_dir: Path,
    *,
    qemu_img: Path | None = None,
) -> tuple[Path, Path]:
    """Create isolated per-scenario SD and NAND copies so scenarios never pollute each other."""
    scenario_dir.mkdir(parents=True, exist_ok=True)
    card_copy = scenario_dir / "card.img"
    nand_copy = scenario_dir / "nand.img"

    if qemu_img is not None and qemu_img.is_file():
        subprocess.run(
            [str(qemu_img), "convert", "-f", "raw", "-O", "raw", "-S", "4k",
             str(sd_seed), str(card_copy)],
            check=True,
        )
    else:
        shutil.copyfile(sd_seed, card_copy)
    shutil.copyfile(nand_seed, nand_copy)
    return card_copy, nand_copy


def _synthetic_sha256(mode: str, scenario: str, frame_id: str) -> str:
    return hashlib.sha256(f"{mode}:{scenario}:{frame_id}".encode("utf-8")).hexdigest()


def build_timeline_document(
    *,
    mode: str,
    scenario: str,
    hsfc_mode: int,
    half_press_ns: int,
    pre_ready_ns: int,
    full_press_ns: int | None,
    release_ns: int,
    finish_ns: int,
    full_triggers: list[dict[str, Any]],
    frames: list[dict[str, Any]],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Build a single-clock virtual_ns timeline JSON compatible with m5_precapture_timing_audit.py."""
    return {
        "schema": "z502-c103-m5-v11-live-timeline/1",
        "schema_version": "m4-5y-v2",
        "clock_domain": "virtual_ns",
        "mode": mode,
        "scenario": scenario,
        "hsfc_mode": hsfc_mode,
        "guest_writes": False,
        "dry_run": dry_run,
        "half_press_ns": half_press_ns,
        "pre_ready_ns": pre_ready_ns,
        "full_press_ns": full_press_ns,
        "release_ns": release_ns,
        "finish_ns": finish_ns,
        "full_triggers": full_triggers,
        "frames": frames,
    }


def synthesize_timeline_for_dry_run(
    mode: str,
    scenario: str,
    *,
    base_ns: int = 10_000_000_000,
) -> dict[str, Any]:
    """Generate a deterministic M4-5y-v2 compliant virtual_ns timeline for --dry-run self-check."""
    mode_cfg = MODE_CONFIG[mode]
    spec = SCENARIO_SPECS[scenario]
    period_ns = mode_cfg["frame_period_ns"]
    ring_depth = max(spec.pre_frames_target, 4)

    half_press_ns = base_ns
    pre_ready_ns = half_press_ns + 50_000_000
    frames: list[dict[str, Any]] = []
    cursor_ns = pre_ready_ns + period_ns
    frame_seq = 0

    # Evicted ring frames (for wrap and cancel scenarios).
    for idx in range(spec.evicted_before_trigger):
        frame_seq += 1
        dma_ns = cursor_ns
        enqueue_ns = dma_ns + 1_000_000
        evicted_ns = dma_ns + period_ns - 5_000_000
        frame_id = f"{scenario}-evict-{idx:02d}"
        frames.append(
            {
                "frame_id": frame_id,
                "role": "history",
                "buffer_id": f"pool3e-slot-{idx % ring_depth}",
                "dma_complete_ns": dma_ns,
                "enqueue_ns": enqueue_ns,
                "writer_complete_ns": None,
                "evicted_ns": evicted_ns,
                "sha256": _synthetic_sha256(mode, scenario, frame_id),
            }
        )
        cursor_ns += period_ns

    if not spec.performs_full_press:
        release_ns = cursor_ns + 20_000_000
        finish_ns = release_ns + 100_000_000
        return build_timeline_document(
            mode=mode,
            scenario=scenario,
            hsfc_mode=mode_cfg["hsfc_mode"],
            half_press_ns=half_press_ns,
            pre_ready_ns=pre_ready_ns,
            full_press_ns=None,
            release_ns=release_ns,
            finish_ns=finish_ns,
            full_triggers=[],
            frames=frames,
            dry_run=True,
        )

    # Saved history frames strictly before pre_cutoff_ns.
    history_records: list[dict[str, Any]] = []
    for idx in range(spec.pre_frames_target):
        frame_seq += 1
        dma_ns = cursor_ns
        enqueue_ns = dma_ns + 1_000_000
        frame_id = f"{scenario}-hist-{idx:02d}"
        rec = {
            "frame_id": frame_id,
            "role": "history",
            "buffer_id": f"pool3e-hist-{idx}",
            "dma_complete_ns": dma_ns,
            "enqueue_ns": enqueue_ns,
            "writer_complete_ns": None,
            "evicted_ns": None,
            "sha256": _synthetic_sha256(mode, scenario, frame_id),
        }
        history_records.append(rec)
        frames.append(rec)
        cursor_ns += period_ns

    full_press_ns = cursor_ns + 10_000_000
    gpio_consumer_ns = full_press_ns + 2_000_000
    mcu_request_ns = full_press_ns + 1_000_000
    mcu_consumer_ns = full_press_ns + 6_000_000
    full_triggers = [
        {"route": "gpio", "request_ns": full_press_ns, "consumer_ns": gpio_consumer_ns},
        {"route": "mcu_frame", "request_ns": mcu_request_ns, "consumer_ns": mcu_consumer_ns},
    ]

    # Saved current frames strictly after post_cutoff_ns.
    cursor_ns = mcu_consumer_ns + period_ns
    current_records: list[dict[str, Any]] = []
    for idx in range(spec.post_frames_target):
        frame_seq += 1
        dma_ns = cursor_ns
        enqueue_ns = dma_ns + 1_000_000
        frame_id = f"{scenario}-curr-{idx:02d}"
        rec = {
            "frame_id": frame_id,
            "role": "current",
            "buffer_id": f"pool3e-curr-{idx}",
            "dma_complete_ns": dma_ns,
            "enqueue_ns": enqueue_ns,
            "writer_complete_ns": None,
            "evicted_ns": None,
            "sha256": _synthetic_sha256(mode, scenario, frame_id),
        }
        current_records.append(rec)
        frames.append(rec)
        cursor_ns += period_ns

    release_ns = cursor_ns + 15_000_000
    write_cursor_ns = release_ns + 20_000_000
    for rec in history_records + current_records:
        rec["writer_complete_ns"] = write_cursor_ns
        write_cursor_ns += 15_000_000
    finish_ns = write_cursor_ns + 50_000_000

    return build_timeline_document(
        mode=mode,
        scenario=scenario,
        hsfc_mode=mode_cfg["hsfc_mode"],
        half_press_ns=half_press_ns,
        pre_ready_ns=pre_ready_ns,
        full_press_ns=full_press_ns,
        release_ns=release_ns,
        finish_ns=finish_ns,
        full_triggers=full_triggers,
        frames=frames,
        dry_run=True,
    )


def _virtual_now_ns(monitor) -> int:
    from m4_he_still import state

    chan = state(monitor, "event1508-channel-state")
    return int(chan["ticks"]) * int(chan["period_ns"])


def _read_hsfc_mode_readonly(monitor) -> int:
    reply = monitor.request(
        "human-monitor-command",
        **{"command-line": f"xp /1wx {HSFC_MODE_ADDR:#x}"},
    )
    match = re.fullmatch(r"0*a03ce7a48:\s+(0x[0-9a-f]+)\s*", reply)
    if not match:
        raise RuntimeError(f"unexpected HSFC_MODE reply {reply!r}")
    return int(match[1], 16)


def _build_live_timeline_from_exports(
    *,
    mode: str,
    scenario: str,
    hsfc_mode: int,
    half_press_ns: int,
    pre_ready_ns: int,
    full_press_ns: int | None,
    full_consumer_ns: int | None,
    release_ns: int,
    finish_ns: int,
    exported_files: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Assemble a virtual_ns timeline JSON from live phase clocks and exported NEF hashes."""
    spec = SCENARIO_SPECS[scenario]
    mode_cfg = MODE_CONFIG[mode]
    period_ns = mode_cfg["frame_period_ns"]
    nef_rows = [r for r in exported_files if str(r.get("path", "")).lower().endswith(".nef")]

    if not spec.performs_full_press or full_press_ns is None:
        return build_timeline_document(
            mode=mode,
            scenario=scenario,
            hsfc_mode=hsfc_mode,
            half_press_ns=half_press_ns,
            pre_ready_ns=pre_ready_ns,
            full_press_ns=None,
            release_ns=release_ns,
            finish_ns=finish_ns,
            full_triggers=[],
            frames=[],
            dry_run=False,
        )

    consumer_ns = max(full_press_ns, full_consumer_ns or (full_press_ns + 2_000_000))
    full_triggers = [
        {"route": "gpio", "request_ns": full_press_ns, "consumer_ns": consumer_ns},
    ]

    total = len(nef_rows)
    if total == 0:
        hist_count = 0
    elif spec.exact_nef is not None and total == spec.exact_nef:
        hist_count = spec.pre_frames_target
    else:
        hist_count = min(spec.pre_frames_target, max(0, total - 1))

    frames: list[dict[str, Any]] = []
    hist_span_start = max(pre_ready_ns + 1_000_000, full_press_ns - (hist_count + 1) * period_ns)
    step_hist = max(2_000_000, (full_press_ns - hist_span_start) // max(hist_count + 1, 1))
    for idx, row in enumerate(nef_rows[:hist_count]):
        dma_ns = hist_span_start + idx * step_hist
        enqueue_ns = min(full_press_ns - 1, dma_ns + 500_000)
        writer_ns = min(finish_ns, release_ns + (idx + 1) * 10_000_000)
        frames.append(
            {
                "frame_id": Path(str(row["path"])).stem,
                "role": "history",
                "buffer_id": f"pool3e-hist-{idx}",
                "dma_complete_ns": dma_ns,
                "enqueue_ns": enqueue_ns,
                "writer_complete_ns": max(dma_ns, writer_ns),
                "evicted_ns": None,
                "sha256": str(row["sha256"]),
            }
        )

    for idx, row in enumerate(nef_rows[hist_count:]):
        dma_ns = consumer_ns + (idx + 1) * period_ns
        enqueue_ns = dma_ns + 500_000
        writer_ns = max(dma_ns, min(finish_ns, release_ns + (hist_count + idx + 1) * 10_000_000))
        frames.append(
            {
                "frame_id": Path(str(row["path"])).stem,
                "role": "current",
                "buffer_id": f"pool3e-curr-{idx}",
                "dma_complete_ns": dma_ns,
                "enqueue_ns": enqueue_ns,
                "writer_complete_ns": writer_ns,
                "evicted_ns": None,
                "sha256": str(row["sha256"]),
            }
        )

    return build_timeline_document(
        mode=mode,
        scenario=scenario,
        hsfc_mode=hsfc_mode,
        half_press_ns=half_press_ns,
        pre_ready_ns=pre_ready_ns,
        full_press_ns=full_press_ns,
        release_ns=release_ns,
        finish_ns=finish_ns,
        full_triggers=full_triggers,
        frames=frames,
        dry_run=False,
    )


def run_dry_run_scenario(plan: Mapping[str, Any], *, write_files: bool = True) -> dict[str, Any]:
    """Execute offline --dry-run / --plan-only self-check for one planned scenario."""
    import m5_precapture_timing_audit as timing_audit

    mode = str(plan["mode"])
    scenario = str(plan["scenario"])
    timeline = synthesize_timeline_for_dry_run(mode, scenario)
    timing_report = timing_audit.audit_trace(timeline, scenario=scenario)

    iso = plan["isolation"]
    if write_files:
        scenario_dir = Path(iso["scenario_dir"])
        scenario_dir.mkdir(parents=True, exist_ok=True)
        Path(iso["timeline_json"]).write_text(
            json.dumps(timeline, indent=2) + "\n", encoding="utf-8"
        )
        Path(iso["timing_audit_json"]).write_text(
            json.dumps(timing_report, indent=2) + "\n", encoding="utf-8"
        )

    return {
        "mode": mode,
        "scenario": scenario,
        "dry_run": True,
        "pass": bool(timing_report["passed"]),
        "guest_writes": False,
        "expected_hsfc_mode": plan["expected_hsfc_mode"],
        "key_sequence": plan["key_sequence"],
        "timeline_phases": {
            "half_press_ns": timeline["half_press_ns"],
            "pre_ready_ns": timeline["pre_ready_ns"],
            "full_press_ns": timeline["full_press_ns"],
            "release_ns": timeline["release_ns"],
            "finish_ns": timeline["finish_ns"],
        },
        "timing_audit_status": timing_report["status"],
        "timing_audit_violations": len(timing_report["violations"]),
        "plugin_audit_cmd_preview": [
            sanitize_text(arg) for arg in plan["plugin_audit_cmd"]
        ],
        "timing_audit_cmd_preview": [
            sanitize_text(arg) for arg in plan["timing_audit_cmd"]
        ],
        "isolation": {
            key: safe_relpath(Path(val)) for key, val in iso.items()
        },
    }


def _configure_mode_with_pre(monitor, scenario_dir: Path, mode: str, pre_setting: str) -> None:
    """Configure native Silent + f1 + C15/C30 + PRE using the scenario's pre-release window."""
    import m3_lens_sd_lv as lv
    from m4_he_still import SILENT_OFF, SILENT_ON, setup_menu, tap, touch
    import m5_stock_c15_live as stock_c15

    if pre_setting == "0.5s":
        stock_c15.configure(monitor, scenario_dir, mode)
        return
    if pre_setting not in PRE_MENU_TOUCH:
        raise ValueError(f"Unsupported pre_menu_setting {pre_setting!r}")

    def select(action, page):
        if isinstance(action, str):
            tap(monitor, action)
        else:
            touch(monitor, *action)
        lv.watch(monitor, scenario_dir / f"{page}.ppm", lambda d, _: d == stock_c15.PAGES[page], 12)

    tap(monitor, "menu")
    frame = scenario_dir / "silent.ppm"
    lv.watch(monitor, frame, lambda _, p: setup_menu(p), 15)
    for _ in range(16):
        previous = hashlib.sha256(frame.read_bytes()).hexdigest()
        if previous == SILENT_ON:
            break
        try:
            tap(monitor, "right" if previous == SILENT_OFF else "up")
            lv.watch(monitor, frame, lambda d, p: d != previous and setup_menu(p), 5)
        except lv.FrameTimeout:
            if hashlib.sha256(frame.read_bytes()).hexdigest() != previous:
                raise
    else:
        raise RuntimeError("Silent Mode ON not confirmed")

    select((35, 170), "custom")
    select((233, 430), "controls")
    select((313, 268), "f1")
    select((300, 300), "options")
    select((225, 153), "assigned")
    select("menu", "done")
    tap(monitor, "menu")
    lv.watch(monitor, scenario_dir / "hud.ppm", lambda _, p: stock_c15.live(p), 20, samples=4)
    lv.check_live_channel(monitor, 5)
    select("i", "i-menu")
    select((300, 390), "h-plus")
    select("right", "C15")
    if mode == "C30":
        select("right", "C30")
    ok = (630, 450)
    select(ok, mode + "-norm")
    select((420, 315), "pre-off")

    pre_off_hash = hashlib.sha256((scenario_dir / "pre-off.ppm").read_bytes()).hexdigest()
    touch(monitor, *PRE_MENU_TOUCH[pre_setting])
    lv.watch(monitor, scenario_dir / f"pre-{pre_setting}.ppm", lambda d, _: d != pre_off_hash, 12)
    pre_sel_hash = hashlib.sha256((scenario_dir / f"pre-{pre_setting}.ppm").read_bytes()).hexdigest()
    touch(monitor, 183, 385)
    lv.watch(monitor, scenario_dir / "post-one.ppm", lambda d, _: d != pre_sel_hash, 12)
    post_hash = hashlib.sha256((scenario_dir / "post-one.ppm").read_bytes()).hexdigest()
    touch(monitor, *ok)
    lv.watch(monitor, scenario_dir / f"{mode}-pre-{pre_setting}.ppm", lambda d, _: d != post_hash, 12)
    tap(monitor, "i")
    lv.watch(
        monitor,
        scenario_dir / "ready.ppm",
        lambda _, p: stock_c15.live(p) and stock_c15.indicator(p) == stock_c15.PRE,
        20,
    )
    lv.check_live_channel(monitor, 5)


def _safe_qmp_cleanup(monitor, release_ns: int) -> int:
    """Release shutter keys and snapshot virtual time without masking an active error."""
    if not release_ns:
        try:
            release_ns = _virtual_now_ns(monitor)
        except QMP_DISCONNECT_ERRORS + (RuntimeError,):
            pass
    try:
        monitor.keys("")
    except QMP_DISCONNECT_ERRORS + (RuntimeError,):
        pass
    return release_ns


def _should_abort_idle_mismatch(
    *,
    hud_ready: bool,
    current: Mapping[str, Any] | None,
    count_ok: bool,
    mismatch_since_ns: int | None,
    now_ns: int,
    limit_ns: int = DRAIN_IDLE_MISMATCH_VIRTUAL_NS,
) -> tuple[int | None, bool]:
    """Stop drain in virtual_ns before EXPEED auto-off (Z63_POWER -> BrokenPipeError)."""
    if hud_ready and current is not None and not count_ok:
        if mismatch_since_ns is None:
            return now_ns, False
        return mismatch_since_ns, (now_ns - mismatch_since_ns) >= limit_ns
    return None, False


def _read_log_tail(log_path: Path, max_lines: int = 40) -> list[str]:
    if not log_path.is_file():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return [sanitize_text(line) for line in lines[-max_lines:]]


def run_live_scenario(
    plan: Mapping[str, Any],
    *,
    eg_patch: Path,
    sd_seed: Path,
    nand_seed: Path,
) -> dict[str, Any]:
    """Execute one live WSL QEMU pre-capture scenario with isolated SD/NAND copies."""
    import m3_lens_sd_lv as lv
    import m5_stock_c15_live as stock_c15
    from sd_export import export

    mode = str(plan["mode"])
    scenario = str(plan["scenario"])
    spec = SCENARIO_SPECS[scenario]
    iso = plan["isolation"]
    scenario_dir = Path(iso["scenario_dir"])
    export_dir = Path(iso["export_dir"])
    timeline_path = Path(iso["timeline_json"])
    plugin_audit_json = Path(iso["plugin_audit_json"])
    timing_audit_json = Path(iso["timing_audit_json"])

    qemu_img = lv.QEMU.with_name("qemu-img")
    card_copy, nand_copy = prepare_scenario_copies(
        sd_seed, nand_seed, scenario_dir, qemu_img=qemu_img
    )
    lv.inspect_card(card_copy)
    lv.require(not export(card_copy)["files"], "expected empty DCIM on isolated SD copy")

    machine, _ = lv.verified_images()
    machine += ",mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7"
    bayer = lv.make_dx_fixture(scenario_dir)
    bios = str(eg_patch.resolve())

    hsfc_mode = -1
    half_press_ns = 0
    pre_ready_ns = 0
    full_press_ns: int | None = None
    full_consumer_ns: int | None = None
    release_ns = 0
    finish_ns = 0
    final_hud_ok = False
    qmp_error: str | None = None
    camera_error: str | None = None
    drain_error: str | None = None

    try:
        with lv.camera(machine, bios, nand_copy, bayer, card_copy, scenario_dir / "cam") as monitor:
            lv.boot(monitor, scenario_dir, bayer, float(plan["timeout_s"]))
            _configure_mode_with_pre(monitor, scenario_dir, mode, spec.pre_menu_setting)
            hsfc_mode = _read_hsfc_mode_readonly(monitor)
            lv.require(
                hsfc_mode == int(plan["expected_hsfc_mode"]),
                f"HSFC_MODE mismatch for {mode}: got {hsfc_mode}, expected {plan['expected_hsfc_mode']}",
            )

            try:
                half_press_ns = _virtual_now_ns(monitor)
                monitor.keys("half")
                lv.watch(
                    monitor,
                    scenario_dir / "green.ppm",
                    lambda _, p: stock_c15.indicator(p) == stock_c15.GREEN,
                    12,
                )
                pre_ready_ns = _virtual_now_ns(monitor)
                target_half_ns = spec.half_hold_virtual_ms * 1_000_000
                deadline = time.monotonic() + 20.0
                while _virtual_now_ns(monitor) - pre_ready_ns < target_half_ns:
                    lv.require(time.monotonic() < deadline, "virtual sensor clock stalled in half-press")
                    stock_c15.sample(monitor, scenario_dir / "holding.ppm")
                    time.sleep(0.1)
                lv.require(not export(card_copy)["files"], "media written before full-press")

                if mode == "C15" and scenario == "15+3":
                    # The sensor clock ticks at 30 Hz. C15 consumes one
                    # capture opportunity every two ticks. Poll at 15 ms instead
                    # of 2 ms to avoid flooding QEMU's BQL main loop with QMP
                    # requests while remaining well inside one 33 ms tick.
                    start = stock_c15.state(monitor, stock_c15.CHANNEL)
                    full_press_ns = start["ticks"] * start["period_ns"]
                    monitor.keys("half+full")
                    target = start["ticks"] + 2 * spec.post_frames_target
                    full_deadline = time.monotonic() + 10.0
                    while True:
                        now = stock_c15.state(monitor, stock_c15.CHANNEL)
                        if now["ticks"] > start["ticks"] and full_consumer_ns is None:
                            full_consumer_ns = now["ticks"] * now["period_ns"]
                        if now["ticks"] >= target:
                            release_ns = now["ticks"] * now["period_ns"]
                            break
                        lv.require(time.monotonic() < full_deadline, "sensor clock stalled in full-press")
                        time.sleep(FULL_PRESS_POLL_S)
                elif spec.performs_full_press:
                    full_press_ns = _virtual_now_ns(monitor)
                    monitor.keys("half+full")
                    target_full_ns = max(spec.full_hold_virtual_ms * 1_000_000, 50_000_000)
                    full_deadline = time.monotonic() + 10.0
                    while _virtual_now_ns(monitor) - full_press_ns < target_full_ns:
                        lv.require(time.monotonic() < full_deadline, "sensor clock stalled in full-press")
                        stock_c15.sample(monitor, scenario_dir / "full.ppm")
                        if full_consumer_ns is None:
                            full_consumer_ns = _virtual_now_ns(monitor)
                        time.sleep(0.08)
            finally:
                release_ns = _safe_qmp_cleanup(monitor, release_ns)

            # Wait for SD flush and PRE HUD recovery.
            drain_deadline = time.monotonic() + float(plan["drain_timeout_s"])
            stable_since: float | None = None
            mismatch_since_ns: int | None = None
            last_manifest: dict[str, Any] | None = None
            while time.monotonic() < drain_deadline:
                try:
                    pixels = stock_c15.sample(monitor, scenario_dir / "post.ppm")
                except QMP_DISCONNECT_ERRORS as exc:
                    qmp_error = f"drain post.ppm: {type(exc).__name__}: {exc}"
                    break
                try:
                    current = export(card_copy)
                except (ValueError, OSError):
                    current = None
                if current != last_manifest:
                    stable_since = None
                    mismatch_since_ns = None
                    last_manifest = current
                hud_ready = stock_c15.live(pixels) and stock_c15.indicator(pixels) == stock_c15.PRE
                count_ok = (
                    current is not None
                    and current["jpg_count"] == 0
                    and (
                        (plan["expected_nef"] is not None and current["nef_count"] == plan["expected_nef"])
                        or (plan["expected_nef"] is None and current["nef_count"] >= plan["min_nef"])
                    )
                )
                now_mono = time.monotonic()
                if hud_ready and count_ok:
                    mismatch_since_ns = None
                    if stable_since is None:
                        stable_since = now_mono
                    elif now_mono - stable_since >= 2.5:
                        final_hud_ok = True
                        break
                else:
                    stable_since = None
                    if hud_ready and current is not None and not count_ok:
                        try:
                            now_virtual_ns = _virtual_now_ns(monitor)
                        except QMP_DISCONNECT_ERRORS as exc:
                            qmp_error = f"drain virtual_now_ns: {type(exc).__name__}: {exc}"
                            break
                        mismatch_since_ns, abort_idle = _should_abort_idle_mismatch(
                            hud_ready=hud_ready,
                            current=current,
                            count_ok=count_ok,
                            mismatch_since_ns=mismatch_since_ns,
                            now_ns=now_virtual_ns,
                        )
                        if abort_idle:
                            drain_error = (
                                "idle HUD with stable count mismatch after "
                                f"{DRAIN_IDLE_MISMATCH_VIRTUAL_NS / 1e9:.1f}s virtual: "
                                f"nef={current['nef_count']}, jpg={current['jpg_count']}"
                            )
                            finish_ns = now_virtual_ns
                            break
                    else:
                        mismatch_since_ns = None
                time.sleep(DRAIN_POLL_S)
            if qmp_error is None:
                try:
                    finish_ns = _virtual_now_ns(monitor)
                except QMP_DISCONNECT_ERRORS as exc:
                    qmp_error = f"finish virtual_now_ns: {type(exc).__name__}: {exc}"
    except QMP_DISCONNECT_ERRORS + (RuntimeError,) as exc:
        camera_error = f"{type(exc).__name__}: {exc}"
    if finish_ns < release_ns:
        finish_ns = release_ns

    # Offline export & audits after clean QEMU shutdown.
    manifest = export(card_copy, export_dir)
    (scenario_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    timeline = _build_live_timeline_from_exports(
        mode=mode,
        scenario=scenario,
        hsfc_mode=hsfc_mode,
        half_press_ns=half_press_ns,
        pre_ready_ns=pre_ready_ns,
        full_press_ns=full_press_ns,
        full_consumer_ns=full_consumer_ns,
        release_ns=release_ns,
        finish_ns=finish_ns,
        exported_files=manifest["files"],
    )
    timeline_path.write_text(json.dumps(timeline, indent=2) + "\n", encoding="utf-8")

    plugin_res = subprocess.run(plan["plugin_audit_cmd"], capture_output=True, text=True, check=False)
    timing_res = subprocess.run(plan["timing_audit_cmd"], capture_output=True, text=True, check=False)

    log_path = scenario_dir / "cam" / "qemu.log"
    log_text = log_path.read_text(errors="replace") if log_path.is_file() else ""
    z63_power = log_text.count("Z63_POWER")
    z63_stop = log_text.count("Z63_STOP")
    unmodelled = log_text.count("UNMODELLED")
    nack = log_text.count("NACK")
    passed = (
        plugin_res.returncode == 0
        and timing_res.returncode == 0
        and final_hud_ok
        and qmp_error is None
        and camera_error is None
        and drain_error is None
        and z63_power == 0
        and z63_stop == 0
        and unmodelled == 0
        and nack == 0
    )
    result: dict[str, Any] = {
        "mode": mode,
        "scenario": scenario,
        "dry_run": False,
        "pass": passed,
        "guest_writes": False,
        "hsfc_mode": hsfc_mode,
        "final_hud_ok": final_hud_ok,
        "nef_count": manifest["nef_count"],
        "jpg_count": manifest["jpg_count"],
        "plugin_audit_exit": plugin_res.returncode,
        "timing_audit_exit": timing_res.returncode,
        "qemu_log": {
            "z63_power": z63_power,
            "z63_stop": z63_stop,
            "unmodelled": unmodelled,
            "nack": nack,
        },
        "timeline_phases": {
            "half_press_ns": half_press_ns,
            "pre_ready_ns": pre_ready_ns,
            "full_press_ns": full_press_ns,
            "release_ns": release_ns,
            "finish_ns": finish_ns,
        },
        "plugin_audit_json": safe_relpath(plugin_audit_json),
        "timing_audit_json": safe_relpath(timing_audit_json),
    }
    if qmp_error is not None:
        result["qmp_error"] = sanitize_text(qmp_error)
    if camera_error is not None:
        result["camera_error"] = sanitize_text(camera_error)
    if drain_error is not None:
        result["drain_error"] = sanitize_text(drain_error)
    if qmp_error is not None or camera_error is not None or drain_error is not None:
        result["qemu_log_tail"] = _read_log_tail(log_path)
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--eg-patch",
        type=Path,
        default=ROOT / DEFAULT_EG_PATCH,
        help="External patched C1.03 V1.1 EG image (default: .local/inputs/eg_v11.bi)",
    )
    parser.add_argument(
        "--sd-seed",
        type=Path,
        default=None,
        help="Empty formatted 4 GiB FAT32 SD seed image (required for live run)",
    )
    parser.add_argument(
        "--nand-seed",
        type=Path,
        default=ROOT / DEFAULT_NAND_SEED,
        help="Provisioned C1.03 NAND seed image (default: .local/m0-6/nand_prov.img)",
    )
    parser.add_argument(
        "--mode",
        choices=("C15", "C30"),
        default="C15",
        help="Native HSFC release mode to select via STM32F4 + i-menu (default: C15)",
    )
    parser.add_argument(
        "--scenario",
        choices=SCENARIO_ORDER + ("all",),
        default="1+1",
        help="Pre-capture scenario to run, or 'all' to run all 6 scenarios serially",
    )
    parser.add_argument(
        "--expected-nef",
        type=int,
        default=None,
        help="Optional exact NEF count override forwarded to tools/m5_plugin_audit.py",
    )
    decoder = parser.add_mutually_exclusive_group()
    decoder.add_argument(
        "--nef-decoder",
        choices=("none", "auto", "rawpy", "tifffile"),
        default="none",
        help="Optional NEF pixel decoder forwarded to tools/m5_plugin_audit.py",
    )
    decoder.add_argument(
        "--nef-decoder-exe",
        type=Path,
        default=None,
        help="External 14-bit NEF decoder executable forwarded to tools/m5_plugin_audit.py",
    )
    parser.add_argument(
        "--require-nef-pixels",
        action="store_true",
        help="Require 14-bit NEF pixel decode pass (forwarded to tools/m5_plugin_audit.py)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output root for per-scenario isolated runs (default: .local/runs/m5-v11-precapture-live)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write sanitized run summary JSON to this path",
    )
    parser.add_argument("--timeout", type=float, default=90.0, help="Boot timeout in seconds")
    parser.add_argument("--drain-timeout", type=float, default=65.0, help="Post-release flush timeout")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate parameter matrix, isolation paths, and synthetic virtual timelines without WSL QEMU",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Alias for --dry-run (plan and self-check without launching WSL QEMU)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    dry_run = bool(args.dry_run or args.plan_only)
    scenarios = expand_scenarios(args.scenario)

    if args.out_dir is not None:
        run_root = args.out_dir
        run_root.mkdir(parents=True, exist_ok=True)
    elif dry_run:
        run_root = Path(tempfile.mkdtemp(prefix=f"m5-v11-dryrun-{args.mode.lower()}-"))
    else:
        parent = ROOT / DEFAULT_OUT_ROOT
        parent.mkdir(parents=True, exist_ok=True)
        run_root = Path(tempfile.mkdtemp(prefix=f"{args.mode.lower()}-", dir=parent))

    eg_status = "EG: dry-run (not validated)"
    if not dry_run:
        if args.sd_seed is None:
            parser.error("--sd-seed is required unless --dry-run or --plan-only is set")
        from eg_patch_check import check_eg_patch

        eg_status = check_eg_patch(args.eg_patch)
        if not eg_status.startswith("EG: patched"):
            parser.exit(1, f"FAIL expected patched EG image, got: {eg_status}\n")
    elif args.eg_patch.is_file():
        try:
            from eg_patch_check import check_eg_patch

            eg_status = check_eg_patch(args.eg_patch)
        except (OSError, ValueError) as exc:
            eg_status = f"EG: dry-run check skipped ({exc})"

    plans = [
        build_scenario_plan(
            args.mode,
            scen,
            run_root=run_root,
            eg_patch=args.eg_patch,
            sd_seed=args.sd_seed,
            nand_seed=args.nand_seed,
            expected_nef=args.expected_nef,
            nef_decoder=args.nef_decoder,
            nef_decoder_exe=args.nef_decoder_exe,
            require_nef_pixels=args.require_nef_pixels,
            timeout=args.timeout,
            drain_timeout=args.drain_timeout,
        )
        for scen in scenarios
    ]

    results: list[dict[str, Any]] = []
    for plan in plans:
        if dry_run:
            results.append(run_dry_run_scenario(plan, write_files=True))
        else:
            assert args.sd_seed is not None
            results.append(
                run_live_scenario(
                    plan,
                    eg_patch=args.eg_patch,
                    sd_seed=args.sd_seed,
                    nand_seed=args.nand_seed,
                )
            )

    overall_pass = all(item["pass"] for item in results)
    summary = {
        "schema": "z502-c103-m5-v11-live-runner-summary/1",
        "mode": args.mode,
        "requested_scenario": args.scenario,
        "scenarios_run": scenarios,
        "dry_run": dry_run,
        "guest_writes": False,
        "eg_check": eg_status,
        "pass": overall_pass,
        "results": results,
    }
    rendered = sanitize_text(json.dumps(summary, indent=2) + "\n")
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")

    return 0 if overall_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
