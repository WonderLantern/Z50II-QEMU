#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M4/M5 DoD Regression Matrix & Gate Aggregator for Nikon Z50II C1.03 QEMU.

Pure Python standard-library tool that ingests real JSON outputs from:
  - tools/m4_e2e_verify.py        (--m4-json)
  - tools/m5_hud_audit.py         (--hud-json)
  - tools/m5_v11_full_verify.py   (--v11-json; also compatible with m5_plugin_audit.py)
  - tools/compare_hud_diff.py     (--hud-diff-json, optional)

Evaluates automated M4, M5-v18 HUD, M5-C15/C30 Pre-Capture, optional HUD Diff,
and recursive Privacy Leak gates, emitting structured JSON and Markdown reports.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Sequence

SCHEMA_VERSION = "z502-c103-m5-regression-matrix/1"

M4_MIN_JPG = 3
M4_MIN_NEF = 3
M4_EXPECTED_GEOMETRY = (5600, 3728)

HUD_EXPECTED_GEOMETRY = (720, 480)
HUD_REQUIRED_MODES: tuple[str, ...] = ("view15", "view16", "view17", "view18")
DEFAULT_ERR_HASHES: tuple[str, ...] = ("84adbe84e6da", "1a5a1a84d29c")

# scenario -> (exact_nef, min_nef, max_jpg)
PRECAPTURE_SCENARIOS: dict[str, tuple[int | None, int, int]] = {
    "1+1": (2, 2, 0),
    "3+1": (4, 4, 0),
    "15+3": (18, 18, 0),
    "cancel": (0, 0, 0),
    "early-full": (None, 1, 0),
    "wrap": (None, 2, 0),
}
REQUIRED_PRECAPTURE_SCENARIOS: tuple[str, ...] = tuple(PRECAPTURE_SCENARIOS.keys())

PRIVATE_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("C:\\Users\\", re.compile(r"c:[\\/]+users[\\/]+", re.IGNORECASE)),  # audit:ignore-sample-path
    ("F:\\qwen3.8\\", re.compile(r"f:[\\/]+qwen3\.8[\\/]+", re.IGNORECASE)),  # audit:ignore-sample-path
    ("/home/", re.compile(r"/home/", re.IGNORECASE)),
    ("/mnt/f/", re.compile(r"/mnt/f/", re.IGNORECASE)),
)

GENERIC_PRIVATE_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("WIN_DRIVE:", re.compile(r"(?<![A-Za-z0-9_:/\\])[C-Zc-z]:[\\/]")),
    ("/mnt/<drive>/", re.compile(r"(?<![A-Za-z0-9_])/mnt/[a-z]/", re.IGNORECASE)),
    ("/Users/", re.compile(r"(?<![A-Za-z0-9_])/Users/", re.IGNORECASE)),
)

_GEOM_RE = re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")


def _parse_geometry(raw: Any) -> tuple[int, int] | None:
    """Parse geometry from [w, h], (w, h), 'WxH', or {'width': w, 'height': h}."""
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        w, h = raw[0], raw[1]
        if isinstance(w, int) and not isinstance(w, bool) and isinstance(h, int) and not isinstance(h, bool):
            return (w, h)
        return None
    if isinstance(raw, str):
        match = _GEOM_RE.match(raw)
        if match:
            return (int(match.group(1)), int(match.group(2)))
        return None
    if isinstance(raw, dict):
        w = raw.get("width")
        h = raw.get("height")
        if isinstance(w, int) and not isinstance(w, bool) and isinstance(h, int) and not isinstance(h, bool):
            return (w, h)
    return None


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _match_err_hash(digest: Any, err_hashes: Sequence[str]) -> str | None:
    if not isinstance(digest, str) or not digest.strip():
        return None
    lower = digest.strip().lower()
    for prefix in err_hashes:
        p = str(prefix).strip().lower()
        if p and lower.startswith(p):
            return p
    return None


def _load_json_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Load a JSON object file cleanly without raising unhandled exceptions."""
    try:
        if not path.is_file():
            return None, f"file does not exist: {path.name}"
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, f"failed to load {path.name}: {exc}"
    if not isinstance(raw, dict):
        return None, f"{path.name}: JSON root must be an object"
    return raw, None


def scan_privacy_leaks(payloads: dict[str, Any]) -> list[dict[str, str]]:
    """Recursively scan all loaded JSON payloads for private host path leaks."""
    leaks: list[dict[str, str]] = []

    def _check_string(source: str, json_path: str, text: str) -> None:
        matched_specific = False
        for label, pattern in PRIVATE_PATH_PATTERNS:
            if pattern.search(text):
                matched_specific = True
                leaks.append(
                    {
                        "source": source,
                        "json_path": json_path,
                        "pattern": label,
                    }
                )
        if not matched_specific:
            for label, pattern in GENERIC_PRIVATE_PATH_PATTERNS:
                if pattern.search(text):
                    leaks.append(
                        {
                            "source": source,
                            "json_path": json_path,
                            "pattern": label,
                        }
                    )

    def _walk(source: str, node: Any, path: str) -> None:
        if isinstance(node, str):
            _check_string(source, path, node)
        elif isinstance(node, dict):
            for key, value in node.items():
                key_str = str(key)
                child_path = f"{path}.{key_str}" if path else key_str
                if isinstance(key, str):
                    _check_string(source, f"{child_path}[key]", key)
                _walk(source, value, child_path)
        elif isinstance(node, (list, tuple)):
            for idx, item in enumerate(node):
                _walk(source, item, f"{path}[{idx}]")

    for source_name, payload in payloads.items():
        if payload is not None:
            _walk(source_name, payload, "$")

    return leaks


def evaluate_m4_gate(data: dict[str, Any]) -> dict[str, Any]:
    """Evaluate M4 Still-Capture E2E DoD gate against m4_e2e_verify.py JSON."""
    errors: list[str] = []

    stages = data.get("stages")
    stage_map: dict[str, dict[str, Any]] = {}
    if isinstance(stages, list):
        for st in stages:
            if isinstance(st, dict) and isinstance(st.get("name"), str):
                stage_map[st["name"]] = st

    audit_stage = stage_map.get("container_and_pixel_audit")
    export_stage = stage_map.get("sd_export")

    # 1. Counts: jpg_count >= 3, nef_count >= 3
    jpg_count = data.get("jpg_count")
    if not _is_int(jpg_count) and isinstance(audit_stage, dict):
        jpg_count = audit_stage.get("jpg_count")
    if not _is_int(jpg_count) and isinstance(export_stage, dict):
        jpg_count = export_stage.get("jpg_count")

    nef_count = data.get("nef_count")
    if not _is_int(nef_count) and isinstance(audit_stage, dict):
        nef_count = audit_stage.get("nef_count")
    if not _is_int(nef_count) and isinstance(export_stage, dict):
        nef_count = export_stage.get("nef_count")

    if not _is_int(jpg_count):
        errors.append("M4: missing integer jpg_count")
        jpg_val = 0
    else:
        jpg_val = int(jpg_count)
        if jpg_val < M4_MIN_JPG:
            errors.append(f"M4: jpg_count={jpg_val} < required {M4_MIN_JPG}")

    if not _is_int(nef_count):
        errors.append("M4: missing integer nef_count")
        nef_val = 0
    else:
        nef_val = int(nef_count)
        if nef_val < M4_MIN_NEF:
            errors.append(f"M4: nef_count={nef_val} < required {M4_MIN_NEF}")

    # 2. Geometry: 5600x3728
    geom_raw = data.get("expected_geometry")
    if geom_raw is None:
        geom_raw = data.get("geometry")
    if geom_raw is None and isinstance(audit_stage, dict):
        geom_raw = audit_stage.get("expected_geometry")
    geom = _parse_geometry(geom_raw)
    if geom != M4_EXPECTED_GEOMETRY:
        errors.append(
            f"M4: expected geometry {M4_EXPECTED_GEOMETRY[0]}x{M4_EXPECTED_GEOMETRY[1]}, "
            f"got {geom_raw!r}"
        )

    # 3. Live View recovered
    lv_recovered = data.get("liveview_recovered")
    if lv_recovered is not True:
        errors.append(f"M4: liveview_recovered must be true (got {lv_recovered!r})")

    # 4. Independent decode pass
    independent_decode_pass = False
    if isinstance(audit_stage, dict):
        bridge_pass = audit_stage.get("bridge_pass")
        audit_media_pass = audit_stage.get("audit_media_pass")
        stage_ok = audit_stage.get("ok")
        if bridge_pass is True and audit_media_pass is not False and stage_ok is True:
            independent_decode_pass = True
        else:
            errors.append(
                f"M4: container_and_pixel_audit failed "
                f"(ok={stage_ok!r}, bridge_pass={bridge_pass!r}, audit_media_pass={audit_media_pass!r})"
            )
    else:
        bridge_pass = data.get("bridge_pass")
        audit_ok = data.get("audit_ok")
        if bridge_pass is True or (bridge_pass is None and audit_ok is True):
            independent_decode_pass = True
        else:
            errors.append(
                f"M4: independent decode pass not confirmed "
                f"(audit_ok={audit_ok!r}, bridge_pass={bridge_pass!r})"
            )

    # 5. Deduplication / top-level pass & zero errors
    if data.get("dedup_ok") is False:
        errors.append("M4: dedup_ok is false (duplicate frame SHA-256 detected)")
    if data.get("M4_DOD_PASS") is False:
        errors.append("M4: M4_DOD_PASS is false")
    if data.get("pass") is False:
        errors.append("M4: top-level pass is false")
    verdict = data.get("verdict")
    if isinstance(verdict, str) and verdict.strip().upper() not in ("M4_DOD_PASS", "PASS"):
        errors.append(f"M4: unexpected verdict {verdict!r}")

    top_errors = data.get("errors")
    if not isinstance(top_errors, list):
        top_errors = []
    if top_errors:
        errors.append(f"M4: report contains {len(top_errors)} error(s)")

    passed = len(errors) == 0
    geom_str = f"{geom[0]}x{geom[1]}" if geom else "unknown"
    detail = (
        f"JPG={jpg_val}/{M4_MIN_JPG}, NEF={nef_val}/{M4_MIN_NEF}, "
        f"geom={geom_str}, lv_recovered={str(bool(lv_recovered)).lower()}, "
        f"decode_pass={str(independent_decode_pass).lower()}, errors={len(top_errors)}"
    )
    return {
        "name": "M4 Still-Capture E2E",
        "status": "PASS" if passed else "FAIL",
        "pass": passed,
        "detail": detail,
        "metrics": {
            "jpg_count": jpg_val,
            "nef_count": nef_val,
            "geometry": geom_str,
            "liveview_recovered": bool(lv_recovered is True),
            "independent_decode_pass": independent_decode_pass,
            "report_error_count": len(top_errors),
        },
        "errors": errors,
    }


def evaluate_hud_gate(
    data: dict[str, Any],
    hud_diff_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate M5-v18 HUD gate against m5_hud_audit.py JSON (and optional hud_diff)."""
    errors: list[str] = []

    err_hashes: list[str] = list(DEFAULT_ERR_HASHES)
    raw_forbid = data.get("forbid_hashes")
    if isinstance(raw_forbid, list):
        for h in raw_forbid:
            if isinstance(h, str) and h.strip() and h.strip().lower() not in err_hashes:
                err_hashes.append(h.strip().lower())

    err_screens_detected = 0

    def _inspect_frame_dict(label: str, frame_obj: Any) -> None:
        nonlocal err_screens_detected
        if not isinstance(frame_obj, dict):
            return
        if frame_obj.get("forbidden_hash_match"):
            err_screens_detected += 1
            errors.append(
                f"HUD: {label} matched forbidden Err screen hash "
                f"{frame_obj.get('forbidden_hash_match')!r}"
            )
        if frame_obj.get("is_err") is True:
            err_screens_detected += 1
            errors.append(f"HUD: {label} flagged is_err=true")
        for hkey in ("sha256", "pixel_sha256"):
            matched = _match_err_hash(frame_obj.get(hkey), err_hashes)
            if matched is not None:
                err_screens_detected += 1
                errors.append(f"HUD: {label} {hkey} matched Err screen hash prefix {matched!r}")
        if frame_obj.get("all_black") is True:
            errors.append(f"HUD: {label} is all-black")

    # 1. Top-level pass & geometry & errors
    if data.get("pass") is False:
        errors.append("HUD: top-level pass is false")

    geom_raw = data.get("expected_geometry")
    if geom_raw is not None:
        geom = _parse_geometry(geom_raw)
        if geom != HUD_EXPECTED_GEOMETRY:
            errors.append(
                f"HUD: expected geometry {HUD_EXPECTED_GEOMETRY[0]}x{HUD_EXPECTED_GEOMETRY[1]}, "
                f"got {geom_raw!r}"
            )

    top_errors = data.get("errors")
    if isinstance(top_errors, list) and top_errors:
        errors.append(f"HUD: report contains {len(top_errors)} error(s)")

    # 2. Four-mode check (view15..view18)
    modes_block = data.get("modes")
    modes_passed = 0
    if not isinstance(modes_block, dict):
        errors.append("HUD: missing 'modes' audit block for view15..view18")
    else:
        if modes_block.get("pass") is False:
            errors.append("HUD: modes.pass is false")
        missing_modes = modes_block.get("missing_modes")
        if isinstance(missing_modes, list) and missing_modes:
            errors.append(f"HUD: missing modes: {', '.join(str(m) for m in missing_modes)}")
        dup_hashes = modes_block.get("duplicate_hashes")
        if isinstance(dup_hashes, dict) and dup_hashes:
            errors.append(f"HUD: duplicate full-frame hashes across modes ({len(dup_hashes)} group(s))")
        uniq_cnt = modes_block.get("unique_sha256_count")
        if _is_int(uniq_cnt) and int(uniq_cnt) < len(HUD_REQUIRED_MODES):
            errors.append(
                f"HUD: unique_sha256_count={uniq_cnt} < required {len(HUD_REQUIRED_MODES)}"
            )

        inner_modes = modes_block.get("modes")
        if not isinstance(inner_modes, dict):
            errors.append("HUD: modes.modes mapping is missing")
        else:
            for req_mode in HUD_REQUIRED_MODES:
                entry = inner_modes.get(req_mode)
                if not isinstance(entry, dict):
                    errors.append(f"HUD: missing required mode {req_mode!r}")
                    continue
                _inspect_frame_dict(f"mode[{req_mode}]", entry)
                if entry.get("pass") is True:
                    modes_passed += 1
                else:
                    errors.append(f"HUD: mode {req_mode!r} failed (pass={entry.get('pass')!r})")

    # 3. Stock vs Patched ROI diff > 0
    roi_diff_verified = False
    max_roi_diff_pixels = 0

    per_mode_roi = data.get("per_mode_roi_diff")
    comparison = data.get("comparison")

    if isinstance(per_mode_roi, dict) and per_mode_roi:
        per_mode_ok = True
        positive_count = 0
        for req_mode in HUD_REQUIRED_MODES:
            entry = per_mode_roi.get(req_mode)
            if not isinstance(entry, dict):
                per_mode_ok = False
                errors.append(f"HUD: per_mode_roi_diff missing mode {req_mode!r}")
                continue
            _inspect_frame_dict(f"per_mode_roi_diff[{req_mode}].stock", entry.get("stock"))
            _inspect_frame_dict(f"per_mode_roi_diff[{req_mode}].patched", entry.get("patched"))
            diff_px = entry.get("diff_pixels")
            if not _is_int(diff_px) and isinstance(entry.get("roi_diff"), dict):
                diff_px = entry["roi_diff"].get("diff_pixels")
            if entry.get("pass") is not True:
                per_mode_ok = False
                errors.append(f"HUD: per_mode_roi_diff[{req_mode}] failed")
            if not _is_int(diff_px) or int(diff_px) <= 0:
                per_mode_ok = False
                errors.append(
                    f"HUD: per_mode_roi_diff[{req_mode}] diff_pixels={diff_px!r} (expected > 0)"
                )
            else:
                positive_count += 1
                max_roi_diff_pixels = max(max_roi_diff_pixels, int(diff_px))
        if per_mode_ok and positive_count == len(HUD_REQUIRED_MODES):
            roi_diff_verified = True

    if isinstance(comparison, dict):
        _inspect_frame_dict("comparison.stock", comparison.get("stock"))
        _inspect_frame_dict("comparison.patched", comparison.get("patched"))
        roi_diff_obj = comparison.get("roi_diff")
        diff_px = roi_diff_obj.get("diff_pixels") if isinstance(roi_diff_obj, dict) else None
        if comparison.get("pass") is not True:
            errors.append("HUD: stock vs patched comparison failed")
        if not _is_int(diff_px) or int(diff_px) <= 0:
            errors.append(f"HUD: stock vs patched comparison roi_diff.diff_pixels={diff_px!r} (expected > 0)")
        else:
            max_roi_diff_pixels = max(max_roi_diff_pixels, int(diff_px))
            roi_diff_verified = True

    if not roi_diff_verified and isinstance(hud_diff_data, dict):
        if hud_diff_data.get("mode") == "compare" and hud_diff_data.get("pass") is True:
            rois = hud_diff_data.get("rois")
            if isinstance(rois, dict):
                best = max(
                    (
                        int(info["diff_pixels"])
                        for info in rois.values()
                        if isinstance(info, dict) and _is_int(info.get("diff_pixels"))
                    ),
                    default=0,
                )
                if best > 0 and hud_diff_data.get("frame_identical") is not True:
                    max_roi_diff_pixels = max(max_roi_diff_pixels, best)
                    roi_diff_verified = True

    if not roi_diff_verified and not any("ROI diff" in e or "roi_diff" in e for e in errors):
        errors.append("HUD: stock vs patched ROI diff > 0 not present or not verified")

    passed = len(errors) == 0
    detail = (
        f"modes={modes_passed}/{len(HUD_REQUIRED_MODES)}, "
        f"roi_diff_px={max_roi_diff_pixels}, "
        f"err_screens={err_screens_detected}"
    )
    return {
        "name": "M5-v18 Battery HUD",
        "status": "PASS" if passed else "FAIL",
        "pass": passed,
        "detail": detail,
        "metrics": {
            "modes_passed": modes_passed,
            "modes_total": len(HUD_REQUIRED_MODES),
            "roi_diff_verified": roi_diff_verified,
            "max_roi_diff_pixels": max_roi_diff_pixels,
            "err_screens_detected": err_screens_detected,
        },
        "errors": errors,
    }


def evaluate_precapture_gate(data: dict[str, Any]) -> dict[str, Any]:
    """Evaluate M5-C15/C30 Pre-Capture gate against m5_v11_full_verify.py / m5_plugin_audit.py JSON."""
    errors: list[str] = []

    if data.get("M5_DOD_PASS") is False:
        errors.append("Pre-Capture: M5_DOD_PASS is false")
    if data.get("pass") is False:
        errors.append("Pre-Capture: top-level pass is false")

    top_errors = data.get("errors")
    if isinstance(top_errors, list) and top_errors:
        errors.append(f"Pre-Capture: report contains {len(top_errors)} top-level error(s)")

    stages = data.get("stages")
    ladder: dict[str, Any] | None = None
    if isinstance(stages, dict) and isinstance(stages.get("precapture_ladder"), dict):
        ladder = stages["precapture_ladder"]
    elif data.get("stage") == "precapture_ladder":
        ladder = data

    if ladder is not None:
        if ladder.get("pass") is False:
            errors.append("Pre-Capture: stages.precapture_ladder.pass is false")
        ladder_errors = ladder.get("errors")
        if isinstance(ladder_errors, list) and ladder_errors:
            errors.append(
                f"Pre-Capture: precapture_ladder contains {len(ladder_errors)} error(s)"
            )

    # Index scenario summaries and detailed scenario dicts (supports both v11_full_verify and direct plugin_audit maps)
    summary_by_name: dict[str, dict[str, Any]] = {}
    raw_summary = (
        ladder.get("scenario_summary")
        if ladder is not None
        else data.get("scenario_summary")
    )
    if isinstance(raw_summary, list):
        for item in raw_summary:
            if isinstance(item, dict) and isinstance(item.get("scenario"), str):
                summary_by_name[item["scenario"]] = item

    detail_by_name: dict[str, dict[str, Any]] = {}
    raw_scenarios = (
        ladder.get("scenarios")
        if ladder is not None
        else data.get("scenarios")
    )
    if isinstance(raw_scenarios, dict):
        for sc_name, sc_obj in raw_scenarios.items():
            if isinstance(sc_obj, dict):
                detail_by_name[str(sc_name)] = sc_obj

    scenario_metrics: dict[str, dict[str, Any]] = {}
    scenarios_passed = 0
    total_nef = 0
    total_jpg = 0
    total_dup_groups = 0
    nef_15_plus_3: int | None = None

    for sc_name in REQUIRED_PRECAPTURE_SCENARIOS:
        exact_nef, min_nef, max_jpg = PRECAPTURE_SCENARIOS[sc_name]
        sum_entry = summary_by_name.get(sc_name)
        det_entry = detail_by_name.get(sc_name)

        if sum_entry is None and det_entry is None:
            errors.append(f"Pre-Capture: missing required scenario {sc_name!r}")
            scenario_metrics[sc_name] = {
                "pass": False,
                "nef_count": None,
                "jpg_count": None,
                "duplicate_hash_groups": None,
                "sequence_contiguous": None,
            }
            continue

        audit_entry: dict[str, Any] = {}
        if isinstance(det_entry, dict):
            if isinstance(det_entry.get("audit"), dict):
                audit_entry = det_entry["audit"]
            else:
                # Direct m5_plugin_audit.py output dict
                audit_entry = det_entry

        sc_errors: list[str] = []

        # Pass flag
        sum_pass = sum_entry.get("pass") if isinstance(sum_entry, dict) else None
        det_pass = det_entry.get("pass") if isinstance(det_entry, dict) else None
        aud_pass = audit_entry.get("pass") if audit_entry else None
        if sum_pass is False or det_pass is False or aud_pass is False:
            sc_errors.append(f"scenario {sc_name} recorded pass=false")
        if sum_pass is None and det_pass is None and aud_pass is None:
            sc_errors.append(f"scenario {sc_name} missing boolean pass field")

        # Counts
        nef_raw = (
            sum_entry.get("nef_count")
            if isinstance(sum_entry, dict) and _is_int(sum_entry.get("nef_count"))
            else audit_entry.get("nef_count")
        )
        jpg_raw = (
            sum_entry.get("jpg_count")
            if isinstance(sum_entry, dict) and _is_int(sum_entry.get("jpg_count"))
            else audit_entry.get("jpg_count")
        )

        if not _is_int(nef_raw):
            sc_errors.append(f"scenario {sc_name} missing integer nef_count")
            nef_val = 0
        else:
            nef_val = int(nef_raw)
            if exact_nef is not None and nef_val != exact_nef:
                sc_errors.append(
                    f"scenario {sc_name}: expected exactly {exact_nef} NEF, got {nef_val}"
                )
            elif exact_nef is None and nef_val < min_nef:
                sc_errors.append(
                    f"scenario {sc_name}: expected >= {min_nef} NEF, got {nef_val}"
                )

        if not _is_int(jpg_raw):
            sc_errors.append(f"scenario {sc_name} missing integer jpg_count")
            jpg_val = 0
        else:
            jpg_val = int(jpg_raw)
            if jpg_val > max_jpg:
                sc_errors.append(
                    f"scenario {sc_name}: standalone JPG leak detected (jpg_count={jpg_val}, max {max_jpg})"
                )

        # Duplicate SHA-256 check
        dup_groups = 0
        if isinstance(sum_entry, dict) and _is_int(sum_entry.get("duplicate_hash_groups")):
            dup_groups = max(dup_groups, int(sum_entry["duplicate_hash_groups"]))
        dup_dict = audit_entry.get("duplicate_hashes")
        if isinstance(dup_dict, dict):
            dup_groups = max(dup_groups, len(dup_dict))
        elif isinstance(dup_dict, list):
            dup_groups = max(dup_groups, len(dup_dict))
        if dup_groups > 0:
            sc_errors.append(
                f"scenario {sc_name}: {dup_groups} duplicate SHA-256 frame group(s) detected"
            )

        uniq_raw = (
            sum_entry.get("unique_sha256_count")
            if isinstance(sum_entry, dict) and _is_int(sum_entry.get("unique_sha256_count"))
            else audit_entry.get("unique_sha256_count")
        )
        if _is_int(uniq_raw) and nef_val > 0 and int(uniq_raw) < nef_val:
            sc_errors.append(
                f"scenario {sc_name}: unique_sha256_count={uniq_raw} < nef_count={nef_val}"
            )

        # Sequence contiguity
        seq_ok = (
            sum_entry.get("sequence_contiguous")
            if isinstance(sum_entry, dict) and "sequence_contiguous" in sum_entry
            else audit_entry.get("sequence_contiguous")
        )
        if nef_val > 0 and seq_ok is False:
            sc_errors.append(f"scenario {sc_name}: NEF sequence numbers not contiguous")

        # Embedded scenario errors
        for src_err in (
            (sum_entry.get("errors") if isinstance(sum_entry, dict) else None),
            (det_entry.get("errors") if isinstance(det_entry, dict) else None),
            audit_entry.get("errors"),
        ):
            if isinstance(src_err, list) and src_err:
                sc_errors.append(f"scenario {sc_name} reported {len(src_err)} error(s)")
                break

        sc_passed = len(sc_errors) == 0
        if sc_passed:
            scenarios_passed += 1
        else:
            errors.extend(f"Pre-Capture: {e}" for e in sc_errors)

        total_nef += nef_val
        total_jpg += jpg_val
        total_dup_groups += dup_groups
        if sc_name == "15+3":
            nef_15_plus_3 = nef_val

        scenario_metrics[sc_name] = {
            "pass": sc_passed,
            "nef_count": nef_val,
            "jpg_count": jpg_val,
            "duplicate_hash_groups": dup_groups,
            "sequence_contiguous": bool(seq_ok) if seq_ok is not None else True,
        }

    if ladder is not None and _is_int(ladder.get("total_jpg")) and int(ladder["total_jpg"]) > 0:
        if total_jpg == 0:
            total_jpg = int(ladder["total_jpg"])
            errors.append(f"Pre-Capture: ladder total_jpg={total_jpg} (expected 0)")

    passed = len(errors) == 0
    detail = (
        f"scenarios={scenarios_passed}/{len(REQUIRED_PRECAPTURE_SCENARIOS)}, "
        f"15+3_NEF={nef_15_plus_3 if nef_15_plus_3 is not None else '-'}/18, "
        f"total_JPG={total_jpg}, dup_sha256={total_dup_groups}"
    )
    return {
        "name": "M5-C15/C30 Pre-Capture",
        "status": "PASS" if passed else "FAIL",
        "pass": passed,
        "detail": detail,
        "metrics": {
            "scenarios_passed": scenarios_passed,
            "scenarios_total": len(REQUIRED_PRECAPTURE_SCENARIOS),
            "total_nef": total_nef,
            "total_jpg": total_jpg,
            "nef_15_plus_3": nef_15_plus_3,
            "duplicate_hash_groups": total_dup_groups,
            "scenarios": scenario_metrics,
        },
        "errors": errors,
    }


def evaluate_hud_diff_gate(data: dict[str, Any]) -> dict[str, Any]:
    """Evaluate optional compare_hud_diff.py JSON report."""
    errors: list[str] = []
    mode = str(data.get("mode") or "compare")
    geom = _parse_geometry(data.get("geometry"))
    if geom is not None and geom != HUD_EXPECTED_GEOMETRY:
        errors.append(
            f"HUD-Diff: expected geometry {HUD_EXPECTED_GEOMETRY[0]}x{HUD_EXPECTED_GEOMETRY[1]}, "
            f"got {data.get('geometry')!r}"
        )

    rois = data.get("rois")
    changed_rois = 0
    max_diff_pixels = 0
    if not isinstance(rois, dict) or not rois:
        errors.append("HUD-Diff: missing or empty 'rois' block")
    elif mode == "compare":
        if data.get("pass") is not True:
            errors.append(f"HUD-Diff: compare report pass={data.get('pass')!r}")
        failed_req = data.get("failed_required_rois")
        if isinstance(failed_req, list) and failed_req:
            errors.append(f"HUD-Diff: failed_required_rois={failed_req}")
        if data.get("frame_identical") is True:
            errors.append("HUD-Diff: baseline and candidate frames are identical")
        for info in rois.values():
            if isinstance(info, dict) and _is_int(info.get("diff_pixels")):
                px = int(info["diff_pixels"])
                if px > 0:
                    changed_rois += 1
                    max_diff_pixels = max(max_diff_pixels, px)
        if changed_rois == 0:
            errors.append("HUD-Diff: no ROI reported diff_pixels > 0")
    else:
        non_blank = sum(
            1
            for info in rois.values()
            if isinstance(info, dict) and info.get("is_blank") is False
        )
        if non_blank == 0:
            errors.append("HUD-Diff: single-frame inspection found all ROIs blank")

    passed = len(errors) == 0
    detail = f"mode={mode}, changed_rois={changed_rois}, max_diff_px={max_diff_pixels}"
    return {
        "name": "HUD Diff (compare_hud_diff)",
        "status": "PASS" if passed else "FAIL",
        "pass": passed,
        "detail": detail,
        "metrics": {
            "mode": mode,
            "changed_rois": changed_rois,
            "max_diff_pixels": max_diff_pixels,
        },
        "errors": errors,
    }


def _skipped_gate(name: str, reason: str) -> dict[str, Any]:
    return {
        "name": name,
        "status": "SKIPPED",
        "pass": True,
        "detail": reason,
        "metrics": {},
        "errors": [],
    }


def _missing_gate(name: str, flag: str) -> dict[str, Any]:
    err = f"{name}: required input {flag} was not supplied (use --allow-partial to skip)"
    return {
        "name": name,
        "status": "FAIL",
        "pass": False,
        "detail": f"missing required {flag}",
        "metrics": {},
        "errors": [err],
    }


def _load_error_gate(name: str, load_err: str) -> dict[str, Any]:
    return {
        "name": name,
        "status": "FAIL",
        "pass": False,
        "detail": load_err,
        "metrics": {},
        "errors": [f"{name}: {load_err}"],
    }


def aggregate_matrix(
    *,
    m4_json: Path | None = None,
    hud_json: Path | None = None,
    v11_json: Path | None = None,
    hud_diff_json: Path | None = None,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Load supplied JSON reports, run all DoD gates + privacy scan, and return summary."""
    loaded_payloads: dict[str, dict[str, Any] | None] = {}
    load_errors: dict[str, str] = {}

    for key, path in (
        ("m4_json", m4_json),
        ("hud_json", hud_json),
        ("v11_json", v11_json),
        ("hud_diff_json", hud_diff_json),
    ):
        if path is None:
            loaded_payloads[key] = None
            continue
        data, err = _load_json_file(path)
        loaded_payloads[key] = data
        if err is not None:
            load_errors[key] = err

    gates: dict[str, dict[str, Any]] = {}
    evaluated_gate_count = 0

    # Gate 1: M4
    if m4_json is None:
        gates["m4"] = (
            _skipped_gate("M4 Still-Capture E2E", "omitted under --allow-partial")
            if allow_partial
            else _missing_gate("M4 Still-Capture E2E", "--m4-json")
        )
    elif "m4_json" in load_errors:
        evaluated_gate_count += 1
        gates["m4"] = _load_error_gate("M4 Still-Capture E2E", load_errors["m4_json"])
    else:
        evaluated_gate_count += 1
        assert loaded_payloads["m4_json"] is not None
        gates["m4"] = evaluate_m4_gate(loaded_payloads["m4_json"])

    # Gate 2: M5-v18 HUD
    if hud_json is None:
        gates["m5_v18_hud"] = (
            _skipped_gate("M5-v18 Battery HUD", "omitted under --allow-partial")
            if allow_partial
            else _missing_gate("M5-v18 Battery HUD", "--hud-json")
        )
    elif "hud_json" in load_errors:
        evaluated_gate_count += 1
        gates["m5_v18_hud"] = _load_error_gate("M5-v18 Battery HUD", load_errors["hud_json"])
    else:
        evaluated_gate_count += 1
        assert loaded_payloads["hud_json"] is not None
        gates["m5_v18_hud"] = evaluate_hud_gate(
            loaded_payloads["hud_json"],
            hud_diff_data=loaded_payloads["hud_diff_json"],
        )

    # Gate 3: M5-C15/C30 Pre-Capture
    if v11_json is None:
        gates["m5_precapture"] = (
            _skipped_gate("M5-C15/C30 Pre-Capture", "omitted under --allow-partial")
            if allow_partial
            else _missing_gate("M5-C15/C30 Pre-Capture", "--v11-json")
        )
    elif "v11_json" in load_errors:
        evaluated_gate_count += 1
        gates["m5_precapture"] = _load_error_gate(
            "M5-C15/C30 Pre-Capture", load_errors["v11_json"]
        )
    else:
        evaluated_gate_count += 1
        assert loaded_payloads["v11_json"] is not None
        gates["m5_precapture"] = evaluate_precapture_gate(loaded_payloads["v11_json"])

    # Optional Gate 4: HUD Diff
    if hud_diff_json is None:
        gates["hud_diff"] = _skipped_gate("HUD Diff (compare_hud_diff)", "optional input omitted")
    elif "hud_diff_json" in load_errors:
        evaluated_gate_count += 1
        gates["hud_diff"] = _load_error_gate(
            "HUD Diff (compare_hud_diff)", load_errors["hud_diff_json"]
        )
    else:
        evaluated_gate_count += 1
        assert loaded_payloads["hud_diff_json"] is not None
        gates["hud_diff"] = evaluate_hud_diff_gate(loaded_payloads["hud_diff_json"])

    # Gate 5: Privacy Leak Gate (always runs on all loaded JSON payloads)
    privacy_leaks = scan_privacy_leaks(loaded_payloads)
    privacy_clean = len(privacy_leaks) == 0
    privacy_errors = [
        f"Privacy leak in {leak['source']} at {leak['json_path']} (matched pattern {leak['pattern']!r})"
        for leak in privacy_leaks
    ]
    gates["privacy"] = {
        "name": "Privacy Leak Gate",
        "status": "PASS" if privacy_clean else "FAIL",
        "pass": privacy_clean,
        "detail": (
            "0 private host paths detected"
            if privacy_clean
            else f"{len(privacy_leaks)} private host path leak(s) detected"
        ),
        "metrics": {
            "privacy_clean": privacy_clean,
            "leak_count": len(privacy_leaks),
        },
        "errors": privacy_errors,
    }

    all_errors: list[str] = []
    if evaluated_gate_count == 0:
        all_errors.append("no input JSON reports were supplied")
    for gate_obj in gates.values():
        all_errors.extend(gate_obj["errors"])

    overall_pass = (
        evaluated_gate_count > 0
        and privacy_clean
        and all(gate_obj["pass"] for gate_obj in gates.values())
        and len(all_errors) == 0
    )

    matrix_rows = [
        {
            "gate": gate_key,
            "label": gate_obj["name"],
            "status": gate_obj["status"],
            "pass": gate_obj["pass"],
            "detail": gate_obj["detail"],
        }
        for gate_key, gate_obj in gates.items()
    ]

    return {
        "schema": SCHEMA_VERSION,
        "verdict": "DOD_PASS" if overall_pass else "DOD_FAIL",
        "pass": overall_pass,
        "allow_partial": allow_partial,
        "privacy_clean": privacy_clean,
        "privacy_leaks": privacy_leaks,
        "inputs": {
            "m4_json": "supplied" if m4_json is not None else "omitted",
            "hud_json": "supplied" if hud_json is not None else "omitted",
            "v11_json": "supplied" if v11_json is not None else "omitted",
            "hud_diff_json": "supplied" if hud_diff_json is not None else "omitted",
        },
        "gates": gates,
        "matrix_rows": matrix_rows,
        "errors": all_errors,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render the aggregated M4/M5 DoD regression matrix as a Markdown report."""
    verdict = str(report.get("verdict") or ("DOD_PASS" if report.get("pass") else "DOD_FAIL"))
    privacy_clean = bool(report.get("privacy_clean", False))
    allow_partial = bool(report.get("allow_partial", False))
    gates = report.get("gates") or {}

    lines = [
        "# M4/M5 DoD Regression Matrix & Gate Summary",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Schema**: `{report.get('schema', SCHEMA_VERSION)}`",
        f"- **Partial Mode (`--allow-partial`)**: `{str(allow_partial).lower()}`",
        f"- **Privacy Clean**: `{str(privacy_clean).lower()}`",
        "",
        "## Gate Summary Matrix",
        "",
        "| Gate | Status | Details |",
        "| --- | --- | --- |",
    ]

    for row in report.get("matrix_rows") or []:
        detail = str(row.get("detail", "")).replace("|", "\\|")
        lines.append(f"| `{row.get('label')}` | **{row.get('status')}** | {detail} |")

    precapture_gate = gates.get("m5_precapture") or {}
    scenarios = (precapture_gate.get("metrics") or {}).get("scenarios")
    if isinstance(scenarios, dict) and scenarios:
        lines.extend(
            [
                "",
                "## M5-C15/C30 Pre-Capture 6-Scenario Breakdown",
                "",
                "| Scenario | NEF Count | JPG Count | Duplicate SHA-256 | Sequence Contiguous | Status |",
                "| --- | ---: | ---: | ---: | --- | --- |",
            ]
        )
        for sc_name in REQUIRED_PRECAPTURE_SCENARIOS:
            sc = scenarios.get(sc_name) or {}
            status = "PASS" if sc.get("pass") else "FAIL"
            nef_str = "-" if sc.get("nef_count") is None else str(sc["nef_count"])
            jpg_str = "-" if sc.get("jpg_count") is None else str(sc["jpg_count"])
            dup_str = (
                "-"
                if sc.get("duplicate_hash_groups") is None
                else str(sc["duplicate_hash_groups"])
            )
            seq_str = (
                "-"
                if sc.get("sequence_contiguous") is None
                else str(bool(sc["sequence_contiguous"])).lower()
            )
            lines.append(
                f"| `{sc_name}` | {nef_str} | {jpg_str} | {dup_str} | `{seq_str}` | **{status}** |"
            )

    errors = report.get("errors") or []
    lines.extend(["", "## Diagnostics", ""])
    if not errors:
        lines.append("All evaluated DoD gates passed with zero errors and zero privacy leaks.")
    else:
        lines.append(f"Gate aggregation **FAILED** with `{len(errors)}` error(s):")
        lines.append("")
        for err in errors:
            lines.append(f"- {str(err).replace(chr(10), ' ')}")

    return "\n".join(lines).rstrip() + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="m5_regression_matrix.py",
        description="Aggregate M4/M5 DoD regression JSON reports and enforce automated release gates.",
    )
    parser.add_argument(
        "--m4-json",
        type=Path,
        default=None,
        help="Path to JSON output from tools/m4_e2e_verify.py",
    )
    parser.add_argument(
        "--hud-json",
        type=Path,
        default=None,
        help="Path to JSON output from tools/m5_hud_audit.py",
    )
    parser.add_argument(
        "--v11-json",
        type=Path,
        default=None,
        help="Path to JSON output from tools/m5_v11_full_verify.py (or scenario audit map)",
    )
    parser.add_argument(
        "--hud-diff-json",
        type=Path,
        default=None,
        help="Optional path to JSON output from tools/compare_hud_diff.py",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output path for structured JSON summary (prints to stdout when omitted)",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional output path for Markdown regression matrix table",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Allow omitting one or more required JSON inputs; exit 0 iff all supplied gates pass",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    report = aggregate_matrix(
        m4_json=args.m4_json,
        hud_json=args.hud_json,
        v11_json=args.v11_json,
        hud_diff_json=args.hud_diff_json,
        allow_partial=args.allow_partial,
    )

    rendered_json = json.dumps(report, indent=2) + "\n"
    try:
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered_json, encoding="utf-8")
        else:
            sys.stdout.write(rendered_json)

        if args.md_out is not None:
            args.md_out.parent.mkdir(parents=True, exist_ok=True)
            args.md_out.write_text(render_markdown(report), encoding="utf-8")
    except OSError as exc:
        sys.stderr.write(f"m5_regression_matrix.py: {exc}\n")
        return 1

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
