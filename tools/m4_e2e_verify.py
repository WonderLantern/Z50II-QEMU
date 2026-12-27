#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unified M4 End-to-End Still-Capture Acceptance Pipeline for Nikon Z50II C1.03.

Chains all M4 verification components in a 5-stage pipeline:
  Stage 1 (preflight): QMP socket / SD image readiness & independent decoder probe
  Stage 2 (combo3x3 or capture_jpg3 + capture_nef3): 3xJPG + 3xHE NEF capture with
          pre-shot HUD check, finally-safe shutter sequence, and post-shot Live View
          recovery (rejecting black screens & known Err screen hashes)
  Stage 3 (sd_export): FAT32/qcow2 DCIM export via tools/sd_export.py + SHA-256
          manifest & zero-duplicate frame gate
  Stage 4 (container_and_pixel_audit): tools/audit_media_c103.py (--min-jpg 3 --min-nef 3)
          + tools/nef_decode_bridge.py independent pixel decode + sequence contiguity
  Stage 5 (report): structured JSON + evidence-grade Markdown report with M4_DOD_PASS
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
for _path in (str(REPO_ROOT), str(TOOLS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import audit_media_c103 as audit_media
import m4_capture_runner as capture_runner
import nef_decode_bridge as decode_bridge
import sd_export

from z502_webui.qmp_client import QmpClient, QmpError

DEFAULT_OUT_DIR = REPO_ROOT / ".local" / "runs" / "m4-e2e"
DEFAULT_GEOMETRY = capture_runner.DEFAULT_GEOMETRY
DEFAULT_ERR_HASHES = capture_runner.DEFAULT_ERR_HASHES
MIN_JPG_REQUIRED = 3
MIN_NEF_REQUIRED = 3
SHOTS_PER_SEQUENCE = 3

_DSC_SEQ_RE = re.compile(r"DSC_(\d+)\.(JPG|JPEG|NEF)$", re.IGNORECASE)


def _check_sequence_contiguity(file_paths: Sequence[str]) -> dict[str, Any]:
    """Verify DSC_NNNN sequence numbers are contiguous per media type (JPG / NEF)."""
    groups: dict[str, list[int]] = {"jpg": [], "nef": []}
    unmatched: list[str] = []

    for raw_path in file_paths:
        name = Path(raw_path).name
        match = _DSC_SEQ_RE.match(name)
        if not match:
            unmatched.append(name)
            continue
        seq_num = int(match.group(1))
        ext = match.group(2).lower()
        kind = "nef" if ext == "nef" else "jpg"
        groups[kind].append(seq_num)

    errors: list[str] = []
    details: dict[str, Any] = {}
    for kind in ("jpg", "nef"):
        nums = sorted(groups[kind])
        contiguous = True
        if len(nums) != len(set(nums)):
            contiguous = False
            errors.append(f"duplicate {kind.upper()} sequence numbers: {nums}")
        elif len(nums) >= 2:
            expected = list(range(nums[0], nums[0] + len(nums)))
            if nums != expected:
                contiguous = False
                errors.append(
                    f"non-contiguous {kind.upper()} sequence numbers: got {nums}, expected {expected}"
                )
        details[kind] = {
            "numbers": nums,
            "count": len(nums),
            "contiguous": contiguous,
        }

    return {
        "ok": len(errors) == 0,
        "groups": details,
        "unmatched": unmatched,
        "errors": errors,
    }


def _check_duplicate_hashes(exported_files: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Verify zero duplicate SHA-256 digests across exported capture frames."""
    by_hash: dict[str, list[str]] = defaultdict(list)
    for row in exported_files:
        sha = row.get("sha256")
        path = row.get("path", "")
        if sha:
            by_hash[str(sha)].append(str(path))

    duplicates = [
        {"sha256": sha, "paths": paths}
        for sha, paths in sorted(by_hash.items())
        if len(paths) > 1
    ]
    return {
        "ok": len(duplicates) == 0,
        "unique_count": len(by_hash),
        "total_files": len(exported_files),
        "duplicates": duplicates,
    }


def _run_capture_sequence(
    *,
    stage_name: str,
    qmp: Any,
    frames_dir: Path,
    shots: int,
    half_hold: float,
    full_hold: float,
    shot_interval: float,
    recovery_timeout: float,
    poll_interval: float,
    err_hashes: Sequence[str],
    require_exact_hud: bool,
) -> tuple[dict[str, Any], list[str]]:
    """Run one pre-HUD + N-shot shutter + post-shot Live View recovery stage."""
    stage_started = time.monotonic()
    stage_errors: list[str] = []
    prefix = re.sub(r"[^A-Za-z0-9_]+", "_", stage_name)

    pre_hud_sha256: str | None = None
    pre_hud_ok = False
    pre_frame_path = capture_runner._unique_child_path(frames_dir, f"{prefix}_pre_hud", ".ppm")
    pre_hud_info: dict[str, Any] = {}
    try:
        pre_info = capture_runner._qmp_screendump(qmp, pre_frame_path, err_hashes)
        pre_hud_sha256 = pre_info["sha256"]
        if pre_info["is_black"]:
            stage_errors.append(f"{stage_name}: pre-shot HUD frame is black ({pre_hud_sha256[:12]})")
        elif pre_info["is_err"]:
            stage_errors.append(
                f"{stage_name}: pre-shot HUD frame matched known Err screen ({pre_hud_sha256[:12]})"
            )
        else:
            pre_hud_ok = True
        pre_hud_info = {
            "ok": pre_hud_ok,
            "sha256": pre_hud_sha256,
            "is_black": pre_info["is_black"],
            "is_err": pre_info["is_err"],
            "frame_path": pre_info["path"],
        }
    except (QmpError, OSError, ValueError) as exc:
        stage_errors.append(f"{stage_name}: pre-shot HUD capture failed: {exc}")
        pre_hud_info = {"ok": False, "error": str(exc)}

    shots_report: list[dict[str, Any]] = []
    capture_ok = True
    all_shots_recovered = True
    last_post_hud_sha256: str | None = None

    for shot_idx in range(1, shots + 1):
        shot_started = time.monotonic()
        shot_entry: dict[str, Any] = {"stage": stage_name, "shot_index": shot_idx}
        try:
            try:
                capture_runner._set_mcu_keys(qmp, "half")
                if half_hold > 0:
                    time.sleep(half_hold)
                capture_runner._set_mcu_keys(qmp, "half+full")
                if full_hold > 0:
                    time.sleep(full_hold)
            finally:
                capture_runner._set_mcu_keys(qmp, "")

            if shot_interval > 0:
                time.sleep(shot_interval)

            post_frame_path = capture_runner._unique_child_path(
                frames_dir, f"{prefix}_shot_{shot_idx:02d}_post", ".ppm"
            )
            deadline = time.monotonic() + max(0.0, recovery_timeout)
            recovered = False
            last_info: dict[str, Any] | None = None
            while True:
                last_info = capture_runner._qmp_screendump(qmp, post_frame_path, err_hashes)
                sha = last_info["sha256"]
                valid_hud = (
                    not last_info["is_black"]
                    and not last_info["is_err"]
                    and (not require_exact_hud or sha == pre_hud_sha256)
                )
                if valid_hud:
                    recovered = True
                    break
                if time.monotonic() >= deadline:
                    break
                if poll_interval > 0:
                    time.sleep(min(poll_interval, max(0.0, deadline - time.monotonic())))

            assert last_info is not None
            last_post_hud_sha256 = last_info["sha256"]
            shot_entry.update(
                post_hud_sha256=last_info["sha256"],
                matches_pre_hud=(last_info["sha256"] == pre_hud_sha256),
                is_black=last_info["is_black"],
                is_err=last_info["is_err"],
                recovered=recovered,
                frame_path=last_info["path"],
                ok=recovered,
            )
            if not recovered:
                all_shots_recovered = False
                if last_info["is_err"]:
                    reason = (
                        f"{stage_name} shot {shot_idx}: post-shot HUD matched Err screen "
                        f"({last_info['sha256'][:12]})"
                    )
                elif last_info["is_black"]:
                    reason = (
                        f"{stage_name} shot {shot_idx}: post-shot HUD stayed black "
                        f"({last_info['sha256'][:12]})"
                    )
                else:
                    reason = (
                        f"{stage_name} shot {shot_idx}: post-shot HUD hash {last_info['sha256'][:12]} "
                        f"did not match pre-HUD {str(pre_hud_sha256)[:12]}"
                    )
                shot_entry["error"] = reason
                stage_errors.append(reason)
        except (QmpError, OSError, ValueError) as exc:
            capture_ok = False
            all_shots_recovered = False
            reason = f"{stage_name} shot {shot_idx}: shutter/screendump error: {exc}"
            shot_entry.update(ok=False, recovered=False, error=reason)
            stage_errors.append(reason)

        shot_entry["duration_s"] = round(time.monotonic() - shot_started, 4)
        shots_report.append(shot_entry)

    liveview_recovered = bool(pre_hud_ok and all_shots_recovered and len(shots_report) == shots)
    stage_ok = bool(capture_ok and liveview_recovered)
    stage_record: dict[str, Any] = {
        "name": stage_name,
        "ok": stage_ok,
        "status": "pass" if stage_ok else "fail",
        "shots_requested": shots,
        "shots_completed": len(shots_report),
        "capture_ok": capture_ok,
        "liveview_recovered": liveview_recovered,
        "pre_hud": pre_hud_info,
        "pre_hud_sha256": pre_hud_sha256,
        "post_hud_sha256": last_post_hud_sha256,
        "shots": shots_report,
        "errors": stage_errors,
        "duration_s": round(time.monotonic() - stage_started, 4),
    }
    return stage_record, stage_errors


def _run_audit_media_c103(
    export_dir: Path,
    *,
    expected_geometry: tuple[int, int],
    min_jpg: int,
    min_nef: int,
    audit_json_path: Path,
) -> tuple[int, dict[str, Any] | None, str | None]:
    """Invoke tools/audit_media_c103.py in-process and return (rc, json_data, err)."""
    argv = [
        str(export_dir),
        "--expected-geometry",
        f"{expected_geometry[0]}x{expected_geometry[1]}",
        "--min-jpg",
        str(min_jpg),
        "--min-nef",
        str(min_nef),
        "--nef-decoder",
        "none",
        "--json-out",
        str(audit_json_path),
    ]
    try:
        rc = audit_media.main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        return code, None, f"audit_media_c103 exited with code {code}"

    if audit_json_path.is_file():
        data = json.loads(audit_json_path.read_text(encoding="utf-8"))
        return rc, data, None
    return rc, None, f"audit_media_c103 did not write report (exit {rc})"


def _build_merged_file_table(
    exported_files: Sequence[dict[str, Any]],
    bridge_files: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Combine SD export manifest rows with container & pixel audit results."""
    bridge_by_name: dict[str, dict[str, Any]] = {}
    for row in bridge_files:
        fname = str(row.get("filename") or Path(str(row.get("path", ""))).name)
        bridge_by_name[fname.upper()] = row

    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for exp_row in exported_files:
        rel_path = str(exp_row.get("path", ""))
        fname = Path(rel_path).name
        key = fname.upper()
        seen.add(key)
        b_row = bridge_by_name.get(key)
        kind = (b_row.get("kind") if b_row else ("nef" if key.endswith(".NEF") else "jpg"))
        merged.append(
            {
                "name": fname,
                "path": rel_path,
                "kind": kind,
                "size_bytes": int(exp_row.get("size", b_row.get("size_bytes", 0) if b_row else 0)),
                "sha256": exp_row.get("sha256") or (b_row.get("sha256") if b_row else None),
                "container_status": b_row.get("container_status") if b_row else "skipped",
                "pixel_decode_status": b_row.get("pixel_decode_status") if b_row else "skipped",
                "pixel_decoder": b_row.get("pixel_decoder") if b_row else None,
                "geometry": b_row.get("geometry") if b_row else None,
                "container_details": b_row.get("container_details") if b_row else {},
                "pixel_stats": b_row.get("pixel_stats") if b_row else None,
                "pass": bool(b_row.get("pass")) if b_row else False,
                "errors": list(b_row.get("errors", [])) if b_row else [],
            }
        )

    for key, b_row in bridge_by_name.items():
        if key in seen:
            continue
        merged.append(
            {
                "name": b_row.get("filename", key),
                "path": b_row.get("path", ""),
                "kind": b_row.get("kind", "unknown"),
                "size_bytes": int(b_row.get("size_bytes", 0)),
                "sha256": b_row.get("sha256"),
                "container_status": b_row.get("container_status", "failed"),
                "pixel_decode_status": b_row.get("pixel_decode_status", "skipped"),
                "pixel_decoder": b_row.get("pixel_decoder"),
                "geometry": b_row.get("geometry"),
                "container_details": b_row.get("container_details", {}),
                "pixel_stats": b_row.get("pixel_stats"),
                "pass": bool(b_row.get("pass", False)),
                "errors": list(b_row.get("errors", [])),
            }
        )
    return merged


def run_e2e_verify(
    *,
    mode: str = "combo",
    qmp_socket: str | None = None,
    sd_image: Path | None = None,
    out_dir: Path = DEFAULT_OUT_DIR,
    decoder_cmd: str | None = None,
    require_pixel_decode: bool = False,
    dry_run: bool = False,
    expected_geometry: str = DEFAULT_GEOMETRY,
    allow_half_size: bool = False,
    qemu_img: str = "qemu-img",
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
    require_exact_hud: bool = False,
    qmp_timeout: float = 5.0,
    half_hold: float | None = None,
    full_hold: float | None = None,
    shot_interval: float | None = None,
    recovery_timeout: float | None = None,
    poll_interval: float | None = None,
    qmp_client: Any | None = None,
) -> dict[str, Any]:
    """Execute the 5-stage M4 DoD end-to-end verification pipeline."""
    if mode not in ("combo", "split"):
        raise ValueError(f"unsupported mode: {mode!r} (expected 'combo' or 'split')")

    width, height = capture_runner._parse_geometry(expected_geometry)
    eff_half_hold = (0.0 if dry_run else 0.35) if half_hold is None else half_hold
    eff_full_hold = (0.0 if dry_run else 0.25) if full_hold is None else full_hold
    eff_shot_interval = (0.0 if dry_run else 1.5) if shot_interval is None else shot_interval
    eff_recovery_timeout = (0.0 if dry_run else 15.0) if recovery_timeout is None else recovery_timeout
    eff_poll_interval = (0.0 if dry_run else 0.4) if poll_interval is None else poll_interval

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    run_started = time.monotonic()
    stages: list[dict[str, Any]] = []
    errors: list[str] = []

    # ------------------------------------------------------------------
    # Stage 1: preflight
    # ------------------------------------------------------------------
    s1_start = time.monotonic()
    s1_errors: list[str] = []
    qmp: Any = None
    qmp_reachable = False
    sd_image_ready = False
    resolved_sd_image: Path | None = Path(sd_image).resolve() if sd_image is not None else None

    decoder_probe = decode_bridge.probe_decoders(decoder_cmd)

    if qmp_client is not None:
        qmp = qmp_client
        try:
            st = qmp.execute("query-status")
            qmp_reachable = bool(st.get("running", False))
            if not qmp_reachable:
                s1_errors.append(f"QMP guest is not running (status={st.get('status')!r})")
        except (QmpError, OSError, ValueError) as exc:
            s1_errors.append(f"QMP preflight failed: {exc}")
    elif dry_run:
        qmp = capture_runner.MockQmp()
        qmp_reachable = True
    else:
        if not qmp_socket:
            s1_errors.append("--qmp-socket is required unless --dry-run is set")
        else:
            try:
                qmp = QmpClient(qmp_socket, timeout=qmp_timeout)
                st = qmp.execute("query-status")
                qmp_reachable = bool(st.get("running", False))
                if not qmp_reachable:
                    s1_errors.append(f"QMP guest is not running (status={st.get('status')!r})")
            except (QmpError, OSError, ValueError) as exc:
                s1_errors.append(f"QMP preflight failed: {exc}")

    if resolved_sd_image is not None:
        if resolved_sd_image.is_file():
            sd_image_ready = True
        else:
            s1_errors.append(f"SD image file does not exist: {resolved_sd_image}")
    elif dry_run:
        sd_image_ready = True
    else:
        s1_errors.append("--sd-image is required unless --dry-run is set")

    preflight_ok = bool(qmp_reachable and sd_image_ready and not s1_errors)
    errors.extend(s1_errors)
    stages.append(
        {
            "name": "preflight",
            "ok": preflight_ok,
            "status": "pass" if preflight_ok else "fail",
            "dry_run": dry_run,
            "qmp_reachable": qmp_reachable,
            "sd_image_ready": sd_image_ready,
            "sd_image": str(resolved_sd_image) if resolved_sd_image is not None else None,
            "available_nef_decoders": decoder_probe["available_nef_decoders"],
            "has_nef_pixel_decoder": decoder_probe["has_nef_pixel_decoder"],
            "preferred_nef_decoder": decoder_probe["preferred_nef_decoder"],
            "decoders": decoder_probe["decoders"],
            "errors": s1_errors,
            "duration_s": round(time.monotonic() - s1_start, 4),
        }
    )

    # ------------------------------------------------------------------
    # Stage 2: combo3x3 OR (capture_jpg3 + capture_nef3)
    # ------------------------------------------------------------------
    capture_stage_names = ("combo3x3",) if mode == "combo" else ("capture_jpg3", "capture_nef3")
    all_shots: list[dict[str, Any]] = []
    capture_ok = preflight_ok
    liveview_recovered = preflight_ok

    for cap_stage_name in capture_stage_names:
        if not preflight_ok or qmp is None:
            stages.append(
                {
                    "name": cap_stage_name,
                    "ok": False,
                    "status": "skipped",
                    "shots_requested": SHOTS_PER_SEQUENCE,
                    "shots_completed": 0,
                    "capture_ok": False,
                    "liveview_recovered": False,
                    "shots": [],
                    "errors": ["skipped because preflight failed"],
                    "duration_s": 0.0,
                }
            )
            capture_ok = False
            liveview_recovered = False
            continue

        cap_record, cap_errors = _run_capture_sequence(
            stage_name=cap_stage_name,
            qmp=qmp,
            frames_dir=frames_dir,
            shots=SHOTS_PER_SEQUENCE,
            half_hold=eff_half_hold,
            full_hold=eff_full_hold,
            shot_interval=eff_shot_interval,
            recovery_timeout=eff_recovery_timeout,
            poll_interval=eff_poll_interval,
            err_hashes=err_hashes,
            require_exact_hud=require_exact_hud,
        )
        stages.append(cap_record)
        all_shots.extend(cap_record["shots"])
        errors.extend(cap_errors)
        capture_ok = capture_ok and cap_record["capture_ok"]
        liveview_recovered = liveview_recovered and cap_record["liveview_recovered"]

    # ------------------------------------------------------------------
    # Stage 3: sd_export + SHA-256 deduplication gate
    # ------------------------------------------------------------------
    s3_start = time.monotonic()
    s3_errors: list[str] = []
    export_dir = capture_runner._unique_child_path(out_dir, "sd_export")
    exported_files: list[dict[str, Any]] = []
    export_jpg_count = 0
    export_nef_count = 0
    dedup_info: dict[str, Any] = {
        "ok": False,
        "unique_count": 0,
        "total_files": 0,
        "duplicates": [],
    }
    export_ok = False
    effective_sd_image: Path | None = resolved_sd_image

    if not preflight_ok:
        s3_status = "skipped"
        s3_errors.append("skipped because preflight failed")
    else:
        try:
            if effective_sd_image is None and dry_run:
                synthetic_img = capture_runner._unique_child_path(out_dir, "synthetic_sd", ".img")
                effective_sd_image = capture_runner.build_scenario_sd_image(
                    synthetic_img,
                    jpg_count=MIN_JPG_REQUIRED,
                    nef_count=MIN_NEF_REQUIRED,
                    width=width,
                    height=height,
                )
            assert effective_sd_image is not None
            manifest = sd_export.export(effective_sd_image, export_dir, qemu_img=qemu_img)
            exported_files = list(manifest.get("files", []))
            export_jpg_count = int(manifest.get("jpg_count", 0))
            export_nef_count = int(manifest.get("nef_count", 0))
            dedup_info = _check_duplicate_hashes(exported_files)
            if not dedup_info["ok"]:
                for dup in dedup_info["duplicates"]:
                    s3_errors.append(
                        f"duplicate SHA-256 {dup['sha256'][:12]} across frames: {', '.join(dup['paths'])}"
                    )
            export_ok = dedup_info["ok"]
            s3_status = "pass" if export_ok else "fail"
        except (OSError, ValueError) as exc:
            s3_errors.append(f"sd_export failed: {exc}")
            s3_status = "fail"

    errors.extend(s3_errors)
    stages.append(
        {
            "name": "sd_export",
            "ok": export_ok,
            "status": s3_status,
            "sd_image": str(effective_sd_image) if effective_sd_image is not None else None,
            "export_dir": str(export_dir),
            "jpg_count": export_jpg_count,
            "nef_count": export_nef_count,
            "total_files": len(exported_files),
            "dedup_ok": dedup_info["ok"],
            "duplicate_hashes": dedup_info["duplicates"],
            "files": exported_files,
            "errors": s3_errors,
            "duration_s": round(time.monotonic() - s3_start, 4),
        }
    )

    # ------------------------------------------------------------------
    # Stage 4: container_and_pixel_audit
    # ------------------------------------------------------------------
    s4_start = time.monotonic()
    s4_errors: list[str] = []
    audit_ok = False
    audit_json_path = capture_runner._unique_child_path(out_dir, "audit_media_report", ".json")
    audit_media_data: dict[str, Any] | None = None
    bridge_report: dict[str, Any] | None = None
    contiguity_info: dict[str, Any] = {"ok": False, "groups": {}, "unmatched": [], "errors": []}

    if not export_dir.is_dir():
        s4_status = "skipped"
        s4_errors.append("skipped because sd_export did not produce an export directory")
    else:
        rc, audit_media_data, am_err = _run_audit_media_c103(
            export_dir,
            expected_geometry=(width, height),
            min_jpg=MIN_JPG_REQUIRED,
            min_nef=MIN_NEF_REQUIRED,
            audit_json_path=audit_json_path,
        )
        am_pass = False
        if am_err:
            s4_errors.append(am_err)
        elif audit_media_data is not None:
            am_pass = (rc == 0) and bool(audit_media_data.get("pass"))
            if not am_pass:
                for err in audit_media_data.get("errors", []):
                    s4_errors.append(f"audit_media_c103: {err}")
                if not audit_media_data.get("errors"):
                    s4_errors.append(f"audit_media_c103 exited {rc}")

        bridge_report = decode_bridge.run_bridge(
            directory=export_dir,
            expected_geometry=(width, height),
            decoder_mode="auto",
            decoder_cmd=decoder_cmd,
            allow_half_size=allow_half_size,
            require_pixel_decode=require_pixel_decode,
        )
        bridge_pass = bool(bridge_report.get("pass"))
        if not bridge_pass:
            for err in bridge_report.get("errors", []):
                s4_errors.append(f"nef_decode_bridge: {err}")

        contiguity_info = _check_sequence_contiguity([f["path"] for f in exported_files])
        if not contiguity_info["ok"]:
            for err in contiguity_info["errors"]:
                s4_errors.append(f"sequence_contiguity: {err}")

        audit_ok = bool(am_pass and bridge_pass and contiguity_info["ok"] and not s4_errors)
        s4_status = "pass" if audit_ok else "fail"

    errors.extend(s4_errors)
    merged_files = _build_merged_file_table(
        exported_files,
        bridge_report.get("files", []) if bridge_report else [],
    )
    stages.append(
        {
            "name": "container_and_pixel_audit",
            "ok": audit_ok,
            "status": s4_status,
            "min_jpg": MIN_JPG_REQUIRED,
            "min_nef": MIN_NEF_REQUIRED,
            "expected_geometry": [width, height],
            "require_pixel_decode": require_pixel_decode,
            "audit_media_report_path": str(audit_json_path),
            "audit_media_pass": bool(audit_media_data.get("pass")) if audit_media_data else False,
            "jpg_count": (
                audit_media_data.get("jpg_count", export_jpg_count)
                if audit_media_data
                else export_jpg_count
            ),
            "nef_count": (
                audit_media_data.get("nef_count", export_nef_count)
                if audit_media_data
                else export_nef_count
            ),
            "bridge_pass": bool(bridge_report.get("pass")) if bridge_report else False,
            "bridge_summary": bridge_report.get("summary") if bridge_report else None,
            "sequence_contiguity": contiguity_info,
            "errors": s4_errors,
            "duration_s": round(time.monotonic() - s4_start, 4),
        }
    )

    # ------------------------------------------------------------------
    # Stage 5: report assembly
    # ------------------------------------------------------------------
    s5_start = time.monotonic()
    m4_dod_pass = all(stage["ok"] for stage in stages)
    stages.append(
        {
            "name": "report",
            "ok": True,
            "status": "pass",
            "verdict": "M4_DOD_PASS" if m4_dod_pass else "M4_DOD_FAIL",
            "duration_s": round(time.monotonic() - s5_start, 4),
        }
    )

    return {
        "schema": "z502-c103-m4-e2e-verify/1",
        "mode": mode,
        "dry_run": dry_run,
        "expected_geometry": [width, height],
        "require_pixel_decode": require_pixel_decode,
        "M4_DOD_PASS": m4_dod_pass,
        "pass": m4_dod_pass,
        "verdict": "M4_DOD_PASS" if m4_dod_pass else "M4_DOD_FAIL",
        "preflight_ok": preflight_ok,
        "capture_ok": capture_ok,
        "liveview_recovered": liveview_recovered,
        "export_ok": export_ok,
        "dedup_ok": dedup_info["ok"],
        "audit_ok": audit_ok,
        "jpg_count": export_jpg_count,
        "nef_count": export_nef_count,
        "available_nef_decoders": decoder_probe["available_nef_decoders"],
        "stages": stages,
        "shots": all_shots,
        "files": merged_files,
        "errors": errors,
        "total_duration_s": round(time.monotonic() - run_started, 4),
    }


def _collect_e2e_private_paths(report: dict[str, Any]) -> list[tuple[str, str]]:
    labeled: list[tuple[str, str]] = []

    def add(label: str, raw: Any) -> None:
        if not isinstance(raw, str) or not raw:
            return
        labeled.append((label, raw))
        try:
            resolved = str(Path(raw).resolve())
            if resolved != raw:
                labeled.append((label, resolved))
        except OSError:
            pass

    for stage in report.get("stages") or []:
        if isinstance(stage, dict):
            add("<sd-image>", stage.get("sd_image"))
            add("<export-dir>", stage.get("export_dir"))
            add("<audit-report>", stage.get("audit_media_report_path"))
            pre = stage.get("pre_hud")
            if isinstance(pre, dict):
                add("<frame>", pre.get("frame_path"))
    for shot in report.get("shots") or []:
        if isinstance(shot, dict):
            add("<frame>", shot.get("frame_path"))

    labeled.sort(key=lambda pair: len(pair[1]), reverse=True)
    return labeled


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render an evidence-grade Markdown acceptance report suitable for docs/evidence/."""
    verdict = str(report.get("verdict") or ("M4_DOD_PASS" if report.get("M4_DOD_PASS") else "M4_DOD_FAIL"))
    passed = bool(report.get("M4_DOD_PASS", False))
    mode = str(report.get("mode", "combo"))
    run_kind = "dry-run (synthetic)" if report.get("dry_run") else "live (QEMU)"
    geom = report.get("expected_geometry", [5600, 3728])
    geom_str = f"{geom[0]}x{geom[1]}" if isinstance(geom, (list, tuple)) and len(geom) == 2 else "-"
    total_dur = float(report.get("total_duration_s", 0.0))
    decoders = report.get("available_nef_decoders") or []
    decoders_str = ", ".join(f"`{d}`" for d in decoders) if decoders else "_none_"

    md_cell = capture_runner._md_cell
    labeled_paths = _collect_e2e_private_paths(report)

    lines = [
        "# M4 End-to-End Still-Capture Acceptance Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **M4_DOD_PASS**: `{str(passed).lower()}`",
        f"- **Pipeline Mode**: `{md_cell(mode)}` ({run_kind})",
        f"- **Expected Geometry**: `{geom_str}` (14-bit HE NEF + DX JPG)",
        f"- **Require Pixel Decode**: `{str(bool(report.get('require_pixel_decode'))).lower()}`",
        f"- **Media Counts**: `JPG={report.get('jpg_count', 0)}` (min {MIN_JPG_REQUIRED}), "
        f"`NEF={report.get('nef_count', 0)}` (min {MIN_NEF_REQUIRED})",
        f"- **Live View Recovered**: `{str(bool(report.get('liveview_recovered'))).lower()}`",
        f"- **Deduplication Gate**: `{str(bool(report.get('dedup_ok'))).lower()}`",
        f"- **Available NEF Decoders**: {decoders_str}",
        f"- **Total Duration**: `{total_dur:.4f}s`",
        "",
        "## Pipeline Stages",
        "",
        "| Stage | Status | Duration (s) | Summary |",
        "| --- | --- | ---: | --- |",
    ]

    for stage in report.get("stages") or []:
        name = md_cell(stage.get("name", "unknown"))
        status = md_cell(str(stage.get("status", "fail")).upper())
        dur = float(stage.get("duration_s", 0.0))
        if name == "preflight":
            detail = (
                f"qmp=`{str(stage.get('qmp_reachable')).lower()}`, "
                f"sd=`{str(stage.get('sd_image_ready')).lower()}`, "
                f"decoders=`{len(stage.get('available_nef_decoders') or [])}`"
            )
        elif name in ("combo3x3", "capture_jpg3", "capture_nef3"):
            detail = (
                f"shots=`{stage.get('shots_completed', 0)}/{stage.get('shots_requested', 0)}`, "
                f"liveview_recovered=`{str(stage.get('liveview_recovered')).lower()}`"
            )
        elif name == "sd_export":
            detail = (
                f"jpg=`{stage.get('jpg_count', 0)}`, nef=`{stage.get('nef_count', 0)}`, "
                f"dedup_ok=`{str(stage.get('dedup_ok')).lower()}`"
            )
        elif name == "container_and_pixel_audit":
            cont = stage.get("sequence_contiguity") or {}
            detail = (
                f"audit_media=`{str(stage.get('audit_media_pass')).lower()}`, "
                f"bridge=`{str(stage.get('bridge_pass')).lower()}`, "
                f"contiguous=`{str(cont.get('ok', False)).lower()}`"
            )
        else:
            detail = f"verdict=`{md_cell(stage.get('verdict', verdict))}`"
        lines.append(f"| `{name}` | **{status}** | {dur:.4f} | {detail} |")

    files = report.get("files") or []
    lines.extend(["", "## Captured Media Files", ""])
    if files:
        lines.extend(
            [
                "| Name | Type | Size (B) | SHA-256 | Container | Pixel Decode | Result |",
                "| --- | --- | ---: | --- | --- | --- | --- |",
            ]
        )
        for frow in files:
            fname = md_cell(frow.get("name", "-"))
            kind = md_cell(str(frow.get("kind", "-")).upper())
            size_b = int(frow.get("size_bytes", 0))
            sha = str(frow.get("sha256") or "-")
            sha_short = f"`{sha[:16]}`" if sha != "-" else "-"
            c_status = md_cell(frow.get("container_status", "-"))
            p_status = md_cell(frow.get("pixel_decode_status", "-"))
            res = "PASS" if frow.get("pass") else "FAIL"
            lines.append(
                f"| `{fname}` | `{kind}` | {size_b} | {sha_short} | `{c_status}` | `{p_status}` | **{res}** |"
            )
    else:
        lines.append("_No media files exported._")

    shots = report.get("shots") or []
    if shots:
        lines.extend(
            [
                "",
                "## Shutter & Live View Recovery",
                "",
                "| Stage | Shot | Recovered | Err | Black | Post-HUD SHA-256 | Duration (s) |",
                "| --- | ---: | --- | --- | --- | --- | ---: |",
            ]
        )
        for shot in shots:
            st_name = md_cell(shot.get("stage", "-"))
            s_idx = shot.get("shot_index", "-")
            rec = str(bool(shot.get("recovered"))).lower()
            is_err = str(bool(shot.get("is_err"))).lower()
            is_black = str(bool(shot.get("is_black"))).lower()
            sha = shot.get("post_hud_sha256")
            sha_cell = f"`{sha[:16]}`" if isinstance(sha, str) and sha else "-"
            dur = float(shot.get("duration_s", 0.0))
            lines.append(
                f"| `{st_name}` | {s_idx} | `{rec}` | `{is_err}` | `{is_black}` | {sha_cell} | {dur:.4f} |"
            )

    errors = report.get("errors") or []
    lines.extend(["", "## Diagnostics & Errors", ""])
    if passed and not errors:
        lines.append("All M4 DoD acceptance gates passed with zero errors.")
    else:
        lines.append(f"Verification **FAILED** with `{len(errors)}` error(s):")
        lines.append("")
        for err in errors:
            safe_err = capture_runner._sanitize_private_paths(str(err), labeled_paths)
            safe_err = safe_err.replace("\r", " ").replace("\n", " ")
            lines.append(f"- {safe_err}")

    return "\n".join(lines).rstrip() + "\n"


def _nonnegative_float(value: str) -> float:
    parsed = float(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("expected a non-negative number")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified M4 DoD 5-stage end-to-end still-capture acceptance pipeline."
    )
    parser.add_argument(
        "--mode",
        choices=("combo", "split"),
        default="combo",
        help="Capture orchestration mode: combo (single combo3x3) or split (capture_jpg3 + capture_nef3).",
    )
    parser.add_argument(
        "--qmp-socket",
        default=None,
        help="QMP Unix socket path or tcp:127.0.0.1:PORT (required unless --dry-run).",
    )
    parser.add_argument(
        "--sd-image",
        type=Path,
        default=None,
        help="Virtual FAT32/qcow2 SD card image path (required unless --dry-run).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Working/output directory for artifacts (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--decoder-cmd",
        type=str,
        default=None,
        help="External NEF decoder command template containing {input} and {output}.",
    )
    parser.add_argument(
        "--require-pixel-decode",
        action="store_true",
        help="Strict mode: fail if independent NEF pixel decoding is unavailable or fails.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run full 5-stage pipeline with built-in mock QMP and synthetic FAT32 SD image.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write structured JSON acceptance report to this path.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Write evidence-grade Markdown acceptance report to this path.",
    )
    parser.add_argument(
        "--expected-geometry",
        default=DEFAULT_GEOMETRY,
        metavar="WIDTHxHEIGHT",
        help=f"Expected DX capture geometry (default: {DEFAULT_GEOMETRY}).",
    )
    parser.add_argument(
        "--allow-half-size",
        action="store_true",
        help="Allow exact half-size decoded NEF geometry in nef_decode_bridge.",
    )
    parser.add_argument(
        "--qemu-img",
        default="qemu-img",
        help="qemu-img executable path for qcow2 SD images.",
    )
    parser.add_argument(
        "--err-hashes",
        default=",".join(DEFAULT_ERR_HASHES),
        help="Comma-separated known Err screen PPM SHA-256 prefixes.",
    )
    parser.add_argument(
        "--require-exact-hud",
        action="store_true",
        help="Require post-shot HUD SHA-256 to match pre-shot HUD SHA-256 exactly.",
    )
    parser.add_argument("--qmp-timeout", type=_nonnegative_float, default=5.0)
    parser.add_argument("--half-hold", type=_nonnegative_float, default=None)
    parser.add_argument("--full-hold", type=_nonnegative_float, default=None)
    parser.add_argument("--shot-interval", type=_nonnegative_float, default=None)
    parser.add_argument("--recovery-timeout", type=_nonnegative_float, default=None)
    parser.add_argument("--poll-interval", type=_nonnegative_float, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.dry_run and not args.qmp_socket:
        parser.error("--qmp-socket is required unless --dry-run is specified")
    if not args.dry_run and args.sd_image is None:
        parser.error("--sd-image is required unless --dry-run is specified")
    if (
        args.json_out is not None
        and args.md_out is not None
        and args.json_out.resolve() == args.md_out.resolve()
    ):
        parser.error("--json-out and --md-out must point to different files")

    err_hashes = tuple(part.strip().lower() for part in args.err_hashes.split(",") if part.strip())
    report = run_e2e_verify(
        mode=args.mode,
        qmp_socket=args.qmp_socket,
        sd_image=args.sd_image,
        out_dir=args.out_dir,
        decoder_cmd=args.decoder_cmd,
        require_pixel_decode=args.require_pixel_decode,
        dry_run=args.dry_run,
        expected_geometry=args.expected_geometry,
        allow_half_size=args.allow_half_size,
        qemu_img=args.qemu_img,
        err_hashes=err_hashes,
        require_exact_hud=args.require_exact_hud,
        qmp_timeout=args.qmp_timeout,
        half_hold=args.half_hold,
        full_hold=args.full_hold,
        shot_interval=args.shot_interval,
        recovery_timeout=args.recovery_timeout,
        poll_interval=args.poll_interval,
    )

    rendered_json = json.dumps(report, indent=2) + "\n"
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered_json, encoding="utf-8")
    else:
        print(rendered_json, end="")

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown_report(report), encoding="utf-8")

    return 0 if report["M4_DOD_PASS"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
