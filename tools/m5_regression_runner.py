#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end M5 V1.1 combo regression orchestrator and release gate report generator."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import time
from typing import Any

if __package__:
    from . import apply_patch_map
    from . import audit_media_c103 as media_audit
    from . import eg_patch_check
    from . import m5_hud_audit
    from . import m5_plugin_audit
    from . import zplugin_to_patchmap
    from .make_dx_bayer import DX_HEIGHT, DX_WIDTH
else:
    import apply_patch_map
    import audit_media_c103 as media_audit
    import eg_patch_check
    import m5_hud_audit
    import m5_plugin_audit
    import zplugin_to_patchmap
    from make_dx_bayer import DX_HEIGHT, DX_WIDTH


REPORT_SCHEMA = "z502-c103-m5-regression-report/1"
MANIFEST_SCHEMA = "z502-c103-m5-regression-manifest/1"
DEFAULT_BATTERY_ROI = m5_hud_audit.DEFAULT_BATTERY_ROI
DEFAULT_BATTERY_ROI_STR = (
    f"{DEFAULT_BATTERY_ROI.x},{DEFAULT_BATTERY_ROI.y},"
    f"{DEFAULT_BATTERY_ROI.w},{DEFAULT_BATTERY_ROI.h}"
)
DEFAULT_REQUIRED_SCENARIOS = ("1+1", "3+1", "15+3", "cancel", "wrap")
DRY_RUN_SCENARIOS = ("1+1", "3+1", "15+3", "cancel", "early-full", "wrap")
FORBIDDEN_REPORT_SUFFIXES = {".ppm", ".png", ".jpg", ".jpeg", ".nef", ".bi", ".bin", ".img", ".qcow2"}


def _resolve_path(raw: str | Path, base_dir: Path) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    return path


def _parse_hud_roi(value: Any, field_name: str) -> m5_hud_audit.Roi:
    if isinstance(value, str):
        try:
            return m5_hud_audit.parse_roi(value)
        except argparse.ArgumentTypeError as exc:
            raise ValueError(f"{field_name}: {exc}") from exc
    if isinstance(value, dict):
        try:
            roi = m5_hud_audit.Roi(
                int(value["x"]),
                int(value["y"]),
                int(value["w"]),
                int(value["h"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{field_name}: expected {{x, y, w, h}} integers") from exc
        if roi.x < 0 or roi.y < 0 or roi.w <= 0 or roi.h <= 0:
            raise ValueError(f"{field_name}: requires x>=0, y>=0, w>0, h>0")
        return roi
    raise ValueError(f"{field_name}: expected 'x,y,w,h' string or {{x,y,w,h}} object")


def _parse_hud_geometry(value: Any) -> tuple[int, int]:
    if isinstance(value, str):
        try:
            return m5_hud_audit.parse_geometry(value)
        except argparse.ArgumentTypeError as exc:
            raise ValueError(f"hud.expected_geometry: {exc}") from exc
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            w, h = int(value[0]), int(value[1])
        except (TypeError, ValueError) as exc:
            raise ValueError("hud.expected_geometry: dimensions must be integers") from exc
        if w <= 0 or h <= 0:
            raise ValueError("hud.expected_geometry: dimensions must be positive")
        return w, h
    raise ValueError("hud.expected_geometry: expected 'WIDTHxHEIGHT' or [width, height]")


def _parse_media_geometry(value: Any) -> tuple[int, int]:
    if isinstance(value, str):
        try:
            return media_audit.geometry(value)
        except argparse.ArgumentTypeError as exc:
            raise ValueError(f"expected_geometry: {exc}") from exc
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            w, h = int(value[0]), int(value[1])
        except (TypeError, ValueError) as exc:
            raise ValueError("expected_geometry: dimensions must be integers") from exc
        if not (0 < w <= 65535 and 0 < h <= 65535):
            raise ValueError("expected_geometry: dimensions must be in 1..65535")
        return w, h
    raise ValueError("expected_geometry: expected 'WIDTHxHEIGHT' or [width, height]")


def _gate_result(
    gate_id: str,
    tool: str,
    title: str,
    passed: bool,
    duration_ms: float,
    summary: str,
    errors: list[str],
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": gate_id,
        "tool": tool,
        "title": title,
        "pass": passed,
        "status": "PASS" if passed else "FAIL",
        "duration_ms": round(duration_ms, 2),
        "summary": summary,
        "errors": errors,
        "details": details or {},
    }


def _sanitize_private_paths(message: str, labeled_paths: list[tuple[str, Path | None]]) -> str:
    sanitized = message
    for label, path in labeled_paths:
        if path is None:
            continue
        candidates: list[str] = [str(path)]
        try:
            resolved = str(path.resolve())
            if resolved not in candidates:
                candidates.append(resolved)
        except OSError:
            pass
        if path.name and path.name not in candidates:
            candidates.append(path.name)
        for candidate in sorted(candidates, key=len, reverse=True):
            if candidate and candidate in sanitized:
                sanitized = sanitized.replace(candidate, label)
    return sanitized


def _resolve_eg_identity_path(manifest: dict[str, Any], base_dir: Path) -> Path:
    identity_path = eg_patch_check.IDENTITY
    if isinstance(manifest.get("eg_identity"), str):
        identity_path = _resolve_path(manifest["eg_identity"], base_dir)
    raw_eg = manifest.get("eg_patch")
    if isinstance(raw_eg, dict) and isinstance(raw_eg.get("identity"), str):
        identity_path = _resolve_path(raw_eg["identity"], base_dir)
    return identity_path


def _prepare_patched_eg(
    *,
    base_eg_path: Path,
    out_dir: Path,
    zplugin_path: Path | None = None,
    patch_map_path: Path | None = None,
    eg_identity_path: Path | None = None,
) -> dict[str, Any]:
    """Convert optional --zplugin to derived-patch-map.json and apply to a copy of base_eg_path."""
    if zplugin_path is not None and patch_map_path is not None:
        raise ValueError("--zplugin and --patch-map are mutually exclusive")
    if zplugin_path is None and patch_map_path is None:
        raise ValueError("either zplugin_path or patch_map_path is required")

    out_dir.mkdir(parents=True, exist_ok=True)
    effective_config = (
        eg_identity_path
        if eg_identity_path is not None and eg_identity_path.is_file()
        else zplugin_to_patchmap.DEFAULT_EG_CONFIG
    )

    zplugin_converted = False
    zplugin_hunk_count = 0
    protected_inputs: list[Path] = [base_eg_path]
    if eg_identity_path is not None and eg_identity_path.exists():
        protected_inputs.append(eg_identity_path)

    if zplugin_path is not None:
        protected_inputs.append(zplugin_path)
        derived_map_path = out_dir / "derived-patch-map.json"
        zplugin_to_patchmap.require_distinct(derived_map_path, tuple(protected_inputs))
        patch_map_obj, zsummary = zplugin_to_patchmap.convert_zplugin(
            zplugin_path,
            base_path=base_eg_path,
            eg_config=effective_config,
        )
        zplugin_to_patchmap.atomic_write_json(derived_map_path, patch_map_obj, tuple(protected_inputs))
        effective_patch_map = derived_map_path
        zplugin_converted = True
        zplugin_hunk_count = int(zsummary["hunk_count"])
    else:
        assert patch_map_path is not None
        protected_inputs.append(patch_map_path)
        effective_patch_map = patch_map_path

    patched_eg_path = out_dir / "derived-eg-patched.bi"
    apply_protected = tuple(protected_inputs) + (effective_patch_map,)
    apply_patch_map.require_distinct(patched_eg_path, apply_protected)
    patched_image, apply_report = apply_patch_map.prepare_image(base_eg_path, effective_patch_map)
    apply_patch_map.atomic_write(patched_eg_path, patched_image, apply_protected)

    return {
        "patched_eg_path": patched_eg_path,
        "zplugin_converted": zplugin_converted,
        "zplugin_hunk_count": zplugin_hunk_count,
        "patch_map_applied": True,
        "patch_hunk_count": int(apply_report["hunk_count"]),
        "patch_bytes_changed": int(apply_report["bytes_changed"]),
    }


def _run_eg_gate(manifest: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    started = time.perf_counter()
    errors: list[str] = []
    summary = ""
    details: dict[str, Any] = {}

    raw_eg = manifest.get("eg_patch")
    identity_path = eg_patch_check.IDENTITY
    if "eg_identity" in manifest and manifest["eg_identity"] is not None:
        if not isinstance(manifest["eg_identity"], str):
            errors.append("eg_identity must be a path string")
        else:
            identity_path = _resolve_path(manifest["eg_identity"], base_dir)

    override_path: Path | None = None
    require_patched = False

    if raw_eg is None:
        override_path = None
    elif isinstance(raw_eg, str):
        override_path = _resolve_path(raw_eg, base_dir)
    elif isinstance(raw_eg, dict):
        if raw_eg.get("path") is not None:
            if not isinstance(raw_eg["path"], str):
                errors.append("eg_patch.path must be a string")
            else:
                override_path = _resolve_path(raw_eg["path"], base_dir)
        if raw_eg.get("identity") is not None:
            if not isinstance(raw_eg["identity"], str):
                errors.append("eg_patch.identity must be a string")
            else:
                identity_path = _resolve_path(raw_eg["identity"], base_dir)
        require_patched = bool(raw_eg.get("require_patched", False))
    else:
        errors.append("eg_patch must be null, a path string, or an object")

    if not errors:
        try:
            # Keep eg_patch_check privacy invariant: never record raw override path or digest.
            summary = eg_patch_check.check_eg_patch(override_path, identity=identity_path)
            is_patched = summary.startswith("EG: patched")
            details = {
                "override_provided": override_path is not None,
                "patched": is_patched,
                "require_patched": require_patched,
            }
            if require_patched and not is_patched:
                errors.append("EG image matches stock C1.03; expected patched EG")
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            errors.append(str(exc))
            summary = f"EG check failed: {exc}"

    if not summary and errors:
        summary = errors[0]

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return _gate_result(
        gate_id="eg_patch",
        tool="eg_patch_check",
        title="EG Firmware Patch Integrity",
        passed=not errors,
        duration_ms=elapsed_ms,
        summary=summary,
        errors=errors,
        details=details,
    )


def _summarize_per_mode_roi_diff(per_mode: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    summary: dict[str, dict[str, Any]] = {}
    for mode_name, entry in per_mode.items():
        summary[mode_name] = {
            "pass": bool(entry.get("pass", False)),
            "total_pixels": entry.get("total_pixels"),
            "diff_pixels": entry.get("diff_pixels"),
            "diff_ratio": entry.get("diff_ratio"),
            "mean_abs_channel_diff": entry.get("mean_abs_channel_diff"),
            "stock_roi_foreground_pixels": entry.get("stock_roi_foreground_pixels"),
            "patched_roi_foreground_pixels": entry.get("patched_roi_foreground_pixels"),
            "roi_foreground_pixels": entry.get("roi_foreground_pixels"),
        }
    return summary


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _extract_roi_diff_metrics(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    metrics: dict[str, Any] = {}
    for key in ("total_pixels", "diff_pixels", "diff_ratio", "mean_abs_channel_diff"):
        if key in raw:
            metrics[key] = raw[key]
    return metrics if metrics else None


def _run_v18_live_hud_gate(
    v18_live_json_path: Path,
    raw_hud: dict[str, Any],
    *,
    roi_override: m5_hud_audit.Roi | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    errors: list[str] = []
    required_modes = m5_hud_audit.DEFAULT_REQUIRED_MODES
    fallback_roi = DEFAULT_BATTERY_ROI

    if "required_modes" in raw_hud and raw_hud["required_modes"] is not None:
        req = raw_hud["required_modes"]
        if not isinstance(req, list) or not req or not all(isinstance(x, str) and x.strip() for x in req):
            errors.append("hud.required_modes must be a non-empty list of mode names")
        else:
            required_modes = tuple(x.strip() for x in req)
    if "roi" in raw_hud and raw_hud["roi"] is not None:
        try:
            fallback_roi = _parse_hud_roi(raw_hud["roi"], "hud.roi")
        except ValueError as exc:
            errors.append(str(exc))
    if roi_override is not None:
        fallback_roi = roi_override

    payload: dict[str, Any] | None = None
    try:
        loaded = json.loads(v18_live_json_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("v18_live_json root must be a JSON object")
        payload = loaded
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        sanitized = _sanitize_private_paths(str(exc), [("<v18-live-json>", v18_live_json_path)])
        errors.append(f"v18_live_json: failed to load audit JSON: {sanitized}")

    fault_totals: dict[str, int] = {"UNMODELLED": 0, "Z63_STOP": 0, "diagnostic_lines": 0}
    per_round_faults: dict[str, dict[str, Any]] = {}
    rounds_summary: dict[str, dict[str, Any]] = {}
    roi_diffs_summary: dict[str, dict[str, Any] | None] = {}
    view15_roi_diff: dict[str, Any] | None = None
    roi_dict: dict[str, int] = fallback_roi.to_dict()
    faults_valid = False

    if payload is not None:
        # 1. Top-level pass / verdict validation
        has_pass = "pass" in payload
        has_verdict = "verdict" in payload
        if not has_pass and not has_verdict:
            errors.append("v18_live_json: missing top-level 'pass' or 'verdict' field")
        if has_pass and payload.get("pass") is not True:
            errors.append(f"v18_live_json: top-level pass={payload.get('pass')!r} (expected true)")
        if has_verdict:
            verdict_val = payload.get("verdict")
            if not isinstance(verdict_val, str) or verdict_val.strip().upper() != "PASS":
                errors.append(f"v18_live_json: top-level verdict={verdict_val!r} (expected 'PASS')")

        raw_errors = payload.get("errors")
        if isinstance(raw_errors, list) and raw_errors:
            for item in raw_errors:
                sanitized_err = _sanitize_private_paths(str(item), [("<v18-live-json>", v18_live_json_path)])
                errors.append(f"v18_live_json: {sanitized_err}")

        # 2. Rounds validation (four-mode DISP audit + UNMODELLED / Z63_STOP log faults)
        raw_rounds = payload.get("rounds")
        if not isinstance(raw_rounds, dict):
            errors.append("v18_live_json: missing 'rounds' object")
        else:
            faults_valid = True
            for round_label in ("stock", "patched"):
                round_obj = raw_rounds.get(round_label)
                if not isinstance(round_obj, dict):
                    errors.append(f"v18_live_json: missing round '{round_label}'")
                    faults_valid = False
                    continue

                disp = round_obj.get("disp")
                round_modes_status: dict[str, bool] = {}
                round_disp_pass = False
                round_unique = None
                if not isinstance(disp, dict):
                    errors.append(f"v18_live_json: round '{round_label}' missing 'disp' object")
                else:
                    round_disp_pass = disp.get("pass") is True
                    if not round_disp_pass:
                        errors.append(f"v18_live_json: round '{round_label}' four-mode DISP audit failed")
                    round_unique = disp.get("unique_sha256_count")
                    if round_unique is not None:
                        if not _is_strict_int(round_unique) or round_unique < len(required_modes):
                            errors.append(
                                f"v18_live_json: round '{round_label}' unique_sha256_count={round_unique!r} "
                                f"(expected >= {len(required_modes)})"
                            )
                    raw_modes = disp.get("modes")
                    if not isinstance(raw_modes, dict):
                        errors.append(f"v18_live_json: round '{round_label}' missing 'disp.modes' object")
                    else:
                        for mode_name in required_modes:
                            mode_entry = raw_modes.get(mode_name)
                            mode_ok = isinstance(mode_entry, dict) and mode_entry.get("pass") is True
                            round_modes_status[mode_name] = mode_ok
                            if not mode_ok:
                                errors.append(
                                    f"v18_live_json: round '{round_label}' mode '{mode_name}' audit failed"
                                )

                rounds_summary[round_label] = {
                    "pass": round_disp_pass and all(round_modes_status.get(m, False) for m in required_modes),
                    "unique_sha256_count": round_unique,
                    "modes": round_modes_status,
                }

                faults = round_obj.get("faults")
                if not isinstance(faults, dict):
                    errors.append(f"v18_live_json: round '{round_label}' missing QEMU log fault counts")
                    faults_valid = False
                else:
                    round_fault_rec: dict[str, Any] = {}
                    for fault_key in ("UNMODELLED", "Z63_STOP"):
                        count = faults.get(fault_key)
                        if not _is_strict_int(count) or count < 0:
                            errors.append(
                                f"v18_live_json: round '{round_label}' invalid {fault_key} count: {count!r}"
                            )
                            faults_valid = False
                        else:
                            round_fault_rec[fault_key] = count
                            fault_totals[fault_key] += count
                            if count > 0:
                                errors.append(
                                    f"v18_live_json: round '{round_label}' logged {fault_key}={count} (expected 0)"
                                )
                    diag = faults.get("diagnostic_lines")
                    if _is_strict_int(diag) and diag >= 0:
                        round_fault_rec["diagnostic_lines"] = diag
                        fault_totals["diagnostic_lines"] += diag
                    per_round_faults[round_label] = round_fault_rec

        # Optional top-level faults check (defensive)
        top_faults = payload.get("faults")
        if isinstance(top_faults, dict):
            for fault_key in ("UNMODELLED", "Z63_STOP"):
                if fault_key in top_faults:
                    count = top_faults[fault_key]
                    if not _is_strict_int(count) or count < 0:
                        errors.append(f"v18_live_json: invalid top-level {fault_key} count: {count!r}")
                        faults_valid = False
                    elif count > 0:
                        fault_totals[fault_key] = max(fault_totals[fault_key], count)
                        errors.append(f"v18_live_json: top-level {fault_key}={count} (expected 0)")

        # 3. view15 comparison & ROI diffs validation
        view15_comp = payload.get("view15_comparison")
        comp_roi_diff: dict[str, Any] | None = None
        if view15_comp is not None:
            if not isinstance(view15_comp, dict):
                errors.append("v18_live_json: 'view15_comparison' must be an object")
            else:
                if view15_comp.get("pass") is not True:
                    errors.append("v18_live_json: view15_comparison.pass is not true")
                if roi_override is None and isinstance(view15_comp.get("roi"), dict):
                    try:
                        roi_dict = _parse_hud_roi(view15_comp["roi"], "v18_live_json.view15_comparison.roi").to_dict()
                    except ValueError as exc:
                        errors.append(str(exc))
                comp_roi_diff = _extract_roi_diff_metrics(view15_comp.get("roi_diff"))

        raw_roi_diffs = payload.get("roi_diffs")
        if raw_roi_diffs is not None:
            if not isinstance(raw_roi_diffs, dict):
                errors.append("v18_live_json: 'roi_diffs' must be an object")
            else:
                for mode_name in required_modes:
                    roi_diffs_summary[mode_name] = _extract_roi_diff_metrics(raw_roi_diffs.get(mode_name))
                for mode_name, val in raw_roi_diffs.items():
                    if mode_name not in roi_diffs_summary:
                        roi_diffs_summary[mode_name] = _extract_roi_diff_metrics(val)

        table_v15_diff = roi_diffs_summary.get("view15")
        view15_roi_diff = comp_roi_diff or table_v15_diff
        if view15_roi_diff is None:
            errors.append("v18_live_json: missing view15 ROI diff metrics")
        else:
            checked_zero = False
            for source_label, candidate in (("view15_comparison", comp_roi_diff), ("roi_diffs.view15", table_v15_diff)):
                if candidate is None:
                    continue
                diff_px = candidate.get("diff_pixels")
                if not _is_strict_int(diff_px) or diff_px < 0:
                    errors.append(f"v18_live_json: {source_label} invalid diff_pixels={diff_px!r}")
                elif diff_px == 0 and not checked_zero:
                    errors.append("v18_live_json: view15 ROI diff_pixels=0 (expected > 0)")
                    checked_zero = True

    zero_halt_confirmed = (
        faults_valid
        and fault_totals["UNMODELLED"] == 0
        and fault_totals["Z63_STOP"] == 0
    )
    passed_rounds = sum(1 for entry in rounds_summary.values() if entry.get("pass"))
    total_rounds = len(rounds_summary)

    details = {
        "hud_source": "v18_live_json",
        "roi": roi_dict,
        "view15_roi_diff": view15_roi_diff,
        "roi_diffs": roi_diffs_summary,
        "rounds": rounds_summary,
        "fault_totals": fault_totals,
        "per_round_faults": per_round_faults,
        "zero_halt_confirmed": zero_halt_confirmed,
    }

    summary_parts = ["source=v18_live_json"]
    if view15_roi_diff is not None and view15_roi_diff.get("diff_pixels") is not None:
        ratio_val = view15_roi_diff.get("diff_ratio")
        ratio_str = f" ({ratio_val})" if ratio_val is not None else ""
        summary_parts.append(f"view15 ROI diff={view15_roi_diff['diff_pixels']} px{ratio_str}")
    if total_rounds:
        summary_parts.append(f"rounds={passed_rounds}/{total_rounds} PASS")
    halt_tag = "CONFIRMED" if zero_halt_confirmed else "FAIL"
    summary_parts.append(
        f"zero_halt={halt_tag} (UNMODELLED={fault_totals['UNMODELLED']}, Z63_STOP={fault_totals['Z63_STOP']})"
    )
    summary = "; ".join(summary_parts)

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return _gate_result(
        gate_id="hud_audit",
        tool="m5_v18_hud_live",
        title="v18 Four-Mode Battery HUD Audit",
        passed=not errors,
        duration_ms=elapsed_ms,
        summary=summary,
        errors=errors,
        details=details,
    )


def _run_hud_gate(
    manifest: dict[str, Any],
    base_dir: Path,
    *,
    roi_override: m5_hud_audit.Roi | None = None,
    stock_modes_json_override: Path | None = None,
    v18_live_json_override: Path | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    errors: list[str] = []
    details: dict[str, Any] = {}

    raw_hud = manifest.get("hud")
    if raw_hud is None and v18_live_json_override is not None:
        raw_hud = {}
    if not isinstance(raw_hud, dict):
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        msg = "manifest missing 'hud' object"
        return _gate_result(
            gate_id="hud_audit",
            tool="m5_hud_audit",
            title="v18 Four-Mode Battery HUD Audit",
            passed=False,
            duration_ms=elapsed_ms,
            summary=msg,
            errors=[msg],
        )

    effective_v18_live_json: Path | None = v18_live_json_override
    if effective_v18_live_json is None and raw_hud.get("v18_live_json") is not None:
        if not isinstance(raw_hud["v18_live_json"], str):
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            msg = "hud.v18_live_json must be a path string"
            return _gate_result(
                gate_id="hud_audit",
                tool="m5_v18_hud_live",
                title="v18 Four-Mode Battery HUD Audit",
                passed=False,
                duration_ms=elapsed_ms,
                summary=msg,
                errors=[msg],
                details={"hud_source": "v18_live_json", "zero_halt_confirmed": False},
            )
        effective_v18_live_json = _resolve_path(raw_hud["v18_live_json"], base_dir)

    if effective_v18_live_json is not None:
        return _run_v18_live_hud_gate(
            effective_v18_live_json,
            raw_hud,
            roi_override=roi_override,
        )

    expected_geometry = m5_hud_audit.EXPECTED_GEOMETRY
    battery_roi = DEFAULT_BATTERY_ROI
    hud_roi: m5_hud_audit.Roi | None = None
    min_roi_diff_ratio = 0.0001
    min_pair_diff_ratio = 0.0001
    fg_threshold = 0
    required_modes = m5_hud_audit.DEFAULT_REQUIRED_MODES
    forbid_list: list[str] = []

    if not raw_hud.get("no_default_forbid_hashes", False):
        forbid_list.extend(m5_hud_audit.DEFAULT_ERR_HASHES)

    try:
        if "expected_geometry" in raw_hud and raw_hud["expected_geometry"] is not None:
            expected_geometry = _parse_hud_geometry(raw_hud["expected_geometry"])
        if "roi" in raw_hud and raw_hud["roi"] is not None:
            battery_roi = _parse_hud_roi(raw_hud["roi"], "hud.roi")
        if "hud_roi" in raw_hud and raw_hud["hud_roi"] is not None:
            hud_roi = _parse_hud_roi(raw_hud["hud_roi"], "hud.hud_roi")
        if "min_roi_diff_ratio" in raw_hud and raw_hud["min_roi_diff_ratio"] is not None:
            min_roi_diff_ratio = float(raw_hud["min_roi_diff_ratio"])
            if min_roi_diff_ratio < 0.0:
                raise ValueError("hud.min_roi_diff_ratio must be >= 0")
        if "min_pair_diff_ratio" in raw_hud and raw_hud["min_pair_diff_ratio"] is not None:
            min_pair_diff_ratio = float(raw_hud["min_pair_diff_ratio"])
            if min_pair_diff_ratio < 0.0:
                raise ValueError("hud.min_pair_diff_ratio must be >= 0")
        if "fg_threshold" in raw_hud and raw_hud["fg_threshold"] is not None:
            fg_threshold = int(raw_hud["fg_threshold"])
            if fg_threshold < 0:
                raise ValueError("hud.fg_threshold must be >= 0")
        if "required_modes" in raw_hud and raw_hud["required_modes"] is not None:
            req = raw_hud["required_modes"]
            if not isinstance(req, list) or not all(isinstance(x, str) and x.strip() for x in req):
                raise ValueError("hud.required_modes must be a non-empty list of mode names")
            required_modes = tuple(x.strip() for x in req)
        if "forbid_hashes" in raw_hud and raw_hud["forbid_hashes"] is not None:
            fh = raw_hud["forbid_hashes"]
            if not isinstance(fh, list) or not all(isinstance(x, str) for x in fh):
                raise ValueError("hud.forbid_hashes must be a list of SHA-256 hex strings/prefixes")
            for item in fh:
                norm = m5_hud_audit.normalize_hash_pattern(item)
                if norm not in forbid_list:
                    forbid_list.append(norm)
    except (TypeError, ValueError) as exc:
        errors.append(str(exc))

    if roi_override is not None:
        battery_roi = roi_override

    stock_raw = raw_hud.get("stock")
    patched_raw = raw_hud.get("patched")
    has_pair = stock_raw is not None or patched_raw is not None
    if has_pair and (stock_raw is None or patched_raw is None):
        errors.append("hud.stock and hud.patched must be provided together")

    mode_paths: dict[str, Path] = {}
    manifest_roi: m5_hud_audit.Roi | None = None
    if raw_hud.get("modes_json") is not None:
        if not isinstance(raw_hud["modes_json"], str):
            errors.append("hud.modes_json must be a path string")
        else:
            try:
                loaded_modes, extra_forbid, manifest_roi = m5_hud_audit.load_modes_manifest(
                    _resolve_path(raw_hud["modes_json"], base_dir)
                )
                mode_paths.update(loaded_modes)
                for item in extra_forbid:
                    if item not in forbid_list:
                        forbid_list.append(item)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                errors.append(f"hud.modes_json: {exc}")

    if "modes" in raw_hud and raw_hud["modes"] is not None:
        if not isinstance(raw_hud["modes"], dict):
            errors.append("hud.modes must be an object mapping mode names to frame paths")
        else:
            for mode_name, val in raw_hud["modes"].items():
                if isinstance(val, str):
                    mode_paths[mode_name] = _resolve_path(val, base_dir)
                elif isinstance(val, dict) and isinstance(val.get("path"), str):
                    mode_paths[mode_name] = _resolve_path(val["path"], base_dir)
                else:
                    errors.append(f"hud.modes.{mode_name}: expected path string or {{'path': ...}}")

    has_modes = bool(mode_paths) or raw_hud.get("modes_json") is not None or "modes" in raw_hud

    stock_mode_paths: dict[str, Path] = {}
    if stock_modes_json_override is not None:
        try:
            loaded_stock_modes, stock_extra_forbid, _ = m5_hud_audit.load_modes_manifest(
                stock_modes_json_override
            )
            stock_mode_paths.update(loaded_stock_modes)
            for item in stock_extra_forbid:
                if item not in forbid_list:
                    forbid_list.append(item)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"--stock-modes-json: {exc}")
    else:
        if raw_hud.get("stock_modes_json") is not None:
            if not isinstance(raw_hud["stock_modes_json"], str):
                errors.append("hud.stock_modes_json must be a path string")
            else:
                try:
                    loaded_stock_modes, stock_extra_forbid, _ = m5_hud_audit.load_modes_manifest(
                        _resolve_path(raw_hud["stock_modes_json"], base_dir)
                    )
                    stock_mode_paths.update(loaded_stock_modes)
                    for item in stock_extra_forbid:
                        if item not in forbid_list:
                            forbid_list.append(item)
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    errors.append(f"hud.stock_modes_json: {exc}")

        if "stock_modes" in raw_hud and raw_hud["stock_modes"] is not None:
            raw_stock_modes = raw_hud["stock_modes"]
            if isinstance(raw_stock_modes, str):
                try:
                    loaded_stock_modes, stock_extra_forbid, _ = m5_hud_audit.load_modes_manifest(
                        _resolve_path(raw_stock_modes, base_dir)
                    )
                    stock_mode_paths.update(loaded_stock_modes)
                    for item in stock_extra_forbid:
                        if item not in forbid_list:
                            forbid_list.append(item)
                except (OSError, ValueError, json.JSONDecodeError) as exc:
                    errors.append(f"hud.stock_modes: {exc}")
            elif isinstance(raw_stock_modes, dict):
                for mode_name, val in raw_stock_modes.items():
                    if isinstance(val, str):
                        stock_mode_paths[mode_name] = _resolve_path(val, base_dir)
                    elif isinstance(val, dict) and isinstance(val.get("path"), str):
                        stock_mode_paths[mode_name] = _resolve_path(val["path"], base_dir)
                    else:
                        errors.append(
                            f"hud.stock_modes.{mode_name}: expected path string or {{'path': ...}}"
                        )
            else:
                errors.append(
                    "hud.stock_modes must be a path string or an object mapping mode names to frame paths"
                )

    has_stock_modes = (
        bool(stock_mode_paths)
        or stock_modes_json_override is not None
        or raw_hud.get("stock_modes_json") is not None
        or raw_hud.get("stock_modes") is not None
    )
    if has_stock_modes and not has_modes:
        errors.append("hud.stock_modes / hud.stock_modes_json requires hud.modes or hud.modes_json")
    if not has_pair and not has_modes:
        errors.append("hud section must configure stock/patched and/or four-mode frames")

    effective_hud_roi = hud_roi or manifest_roi
    forbid_tuple = tuple(forbid_list)

    comparison_report: dict[str, Any] | None = None
    modes_report: dict[str, Any] | None = None
    per_mode_roi_diff: dict[str, dict[str, Any]] | None = None
    per_mode_roi_diff_summary: dict[str, dict[str, Any]] | None = None
    if not errors:
        if has_pair:
            comparison_report = m5_hud_audit.audit_stock_vs_patched(
                _resolve_path(stock_raw, base_dir),
                _resolve_path(patched_raw, base_dir),
                expected_geometry=expected_geometry,
                roi=battery_roi,
                forbid_hashes=forbid_tuple,
                min_roi_diff_ratio=min_roi_diff_ratio,
                fg_threshold=fg_threshold,
            )
            errors.extend(comparison_report["errors"])

        if has_modes:
            modes_report = m5_hud_audit.audit_four_modes(
                mode_paths,
                required_modes=required_modes,
                expected_geometry=expected_geometry,
                battery_roi=battery_roi,
                hud_roi=effective_hud_roi,
                forbid_hashes=forbid_tuple,
                min_pair_diff_ratio=min_pair_diff_ratio,
                fg_threshold=fg_threshold,
            )
            errors.extend(modes_report["errors"])

        if has_stock_modes and has_modes:
            per_mode_roi_diff, per_mode_errors = m5_hud_audit.audit_per_mode_roi_diff(
                stock_mode_paths,
                mode_paths,
                required_modes=required_modes,
                expected_geometry=expected_geometry,
                roi=battery_roi,
                forbid_hashes=forbid_tuple,
                min_roi_diff_ratio=min_roi_diff_ratio,
                fg_threshold=fg_threshold,
            )
            per_mode_roi_diff_summary = _summarize_per_mode_roi_diff(per_mode_roi_diff)
            errors.extend(per_mode_errors)

    details = {
        "hud_source": "m5_hud_audit",
        "expected_geometry": list(expected_geometry),
        "roi": battery_roi.to_dict(),
        "forbid_hashes": list(forbid_tuple),
        "comparison": comparison_report,
        "modes": modes_report,
        "per_mode_roi_diff": per_mode_roi_diff,
        "per_mode_roi_diff_summary": per_mode_roi_diff_summary,
    }

    summary_parts: list[str] = []
    if comparison_report is not None:
        if comparison_report["pass"] and comparison_report.get("roi_diff"):
            rd = comparison_report["roi_diff"]
            summary_parts.append(
                f"stock-vs-patched ROI diff={rd['diff_pixels']} px ({rd['diff_ratio']})"
            )
        else:
            summary_parts.append("stock-vs-patched FAIL")
    if modes_report is not None:
        uniq = modes_report["unique_sha256_count"]
        req_n = len(modes_report["required_modes"])
        summary_parts.append(
            f"modes={uniq}/{req_n} unique ({'PASS' if modes_report['pass'] else 'FAIL'})"
        )
    if per_mode_roi_diff is not None:
        passed_pm = sum(1 for entry in per_mode_roi_diff.values() if entry.get("pass"))
        total_pm = len(per_mode_roi_diff)
        pm_compact = ", ".join(
            f"{mode_name}={entry['diff_pixels']}px"
            if entry.get("diff_pixels") is not None
            else f"{mode_name}=ERR"
            for mode_name, entry in per_mode_roi_diff.items()
        )
        summary_parts.append(
            f"per_mode_roi_diff={passed_pm}/{total_pm} ({pm_compact})"
        )
    summary = "; ".join(summary_parts) if summary_parts else (errors[0] if errors else "HUD audit complete")

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return _gate_result(
        gate_id="hud_audit",
        tool="m5_hud_audit",
        title="v18 Four-Mode Battery HUD Audit",
        passed=not errors,
        duration_ms=elapsed_ms,
        summary=summary,
        errors=errors,
        details=details,
    )


def _run_plugin_scenario_gate(
    scenario: str,
    config: Any,
    base_dir: Path,
) -> dict[str, Any]:
    started = time.perf_counter()
    gate_id = f"plugin_{scenario}"
    title = f"Pre-Capture Scenario '{scenario}'"

    if scenario not in m5_plugin_audit.SCENARIOS:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        msg = f"unknown pre-capture scenario: {scenario!r}"
        return _gate_result(gate_id, "m5_plugin_audit", title, False, elapsed_ms, msg, [msg])

    if config is None:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        msg = f"manifest missing required scenario '{scenario}'"
        return _gate_result(gate_id, "m5_plugin_audit", title, False, elapsed_ms, msg, [msg])

    expected_geometry = (DX_WIDTH, DX_HEIGHT)
    expected_nef: int | None = None
    nef_decoder = "none"
    nef_decoder_exe: Path | None = None
    require_nef_pixels = False
    qemu_img = "qemu-img"
    errors: list[str] = []

    if isinstance(config, str):
        input_path = _resolve_path(config, base_dir)
    elif isinstance(config, dict):
        raw_input = config.get("input") or config.get("path")
        if not isinstance(raw_input, str):
            errors.append(f"scenarios.{scenario}: missing 'input' path string")
            input_path = Path()
        else:
            input_path = _resolve_path(raw_input, base_dir)
        try:
            if config.get("expected_geometry") is not None:
                expected_geometry = _parse_media_geometry(config["expected_geometry"])
            if config.get("expected_nef") is not None:
                expected_nef = int(config["expected_nef"])
                if expected_nef < 0:
                    raise ValueError("expected_nef must be >= 0")
            if config.get("nef_decoder") is not None:
                nef_decoder = str(config["nef_decoder"])
            if config.get("nef_decoder_exe") is not None:
                nef_decoder_exe = _resolve_path(str(config["nef_decoder_exe"]), base_dir)
            require_nef_pixels = bool(config.get("require_nef_pixels", False))
            if config.get("qemu_img") is not None:
                qemu_img = str(config["qemu_img"])
        except (TypeError, ValueError) as exc:
            errors.append(f"scenarios.{scenario}: {exc}")
    else:
        errors.append(f"scenarios.{scenario}: expected path string or config object")
        input_path = Path()

    audit_report: dict[str, Any] = {}
    if not errors:
        try:
            audit_report = m5_plugin_audit.audit_input(
                input_path,
                scenario,
                expected_geometry=expected_geometry,
                expected_nef=expected_nef,
                nef_decoder=nef_decoder,
                nef_decoder_exe=nef_decoder_exe,
                require_nef_pixels=require_nef_pixels,
                qemu_img=qemu_img,
            )
            errors.extend(audit_report["errors"])
        except (OSError, ValueError) as exc:
            errors.append(str(exc))

    if audit_report:
        summary = (
            f"NEF={audit_report['nef_count']}, JPG={audit_report['jpg_count']}, "
            f"contiguous={audit_report['sequence_contiguous']}, "
            f"unique_sha256={audit_report['unique_sha256_count']}"
        )
    else:
        summary = errors[0] if errors else "audit failed"

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return _gate_result(
        gate_id=gate_id,
        tool="m5_plugin_audit",
        title=title,
        passed=not errors,
        duration_ms=elapsed_ms,
        summary=summary,
        errors=errors,
        details=audit_report,
    )


def run_manifest(
    manifest_path: Path,
    *,
    mode: str = "manifest",
    run_label: str | None = None,
    zplugin_path: Path | None = None,
    patch_map_path: Path | None = None,
    base_eg_path: Path | None = None,
    out_dir: Path | None = None,
    roi: m5_hud_audit.Roi | None = None,
    stock_modes_json: Path | None = None,
    v18_live_json: Path | None = None,
) -> dict[str, Any]:
    """Run all M5 regression gates described in manifest_path and return structured report."""
    started = time.perf_counter()
    timestamp_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    gates: list[dict[str, Any]] = []
    zplugin_converted = False
    zplugin_hunk_count = 0

    if zplugin_path is not None and patch_map_path is not None:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        err = "--zplugin and --patch-map are mutually exclusive"
        gate = _gate_result("eg_patch", "zplugin_to_patchmap", "EG Firmware Patch Integrity", False, elapsed_ms, err, [err])
        return {
            "schema": REPORT_SCHEMA,
            "mode": mode,
            "run_label": run_label or manifest_path.stem,
            "timestamp_utc": timestamp_utc,
            "verdict": "FAIL",
            "pass": False,
            "zplugin_converted": False,
            "zplugin_hunk_count": 0,
            "total_gates": 1,
            "passed_gates": 0,
            "failed_gates": 1,
            "failed_gate_ids": ["eg_patch"],
            "duration_ms": round(elapsed_ms, 2),
            "gates": [gate],
            "errors": [f"[eg_patch] {err}"],
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest root must be a JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        err = f"failed to load manifest: {exc}"
        gate = _gate_result("manifest", "m5_regression_runner", "Manifest Load", False, elapsed_ms, err, [err])
        return {
            "schema": REPORT_SCHEMA,
            "mode": mode,
            "run_label": run_label or manifest_path.stem,
            "timestamp_utc": timestamp_utc,
            "verdict": "FAIL",
            "pass": False,
            "zplugin_converted": False,
            "zplugin_hunk_count": 0,
            "total_gates": 1,
            "passed_gates": 0,
            "failed_gates": 1,
            "failed_gate_ids": ["manifest"],
            "duration_ms": round(elapsed_ms, 2),
            "gates": [gate],
            "errors": [f"[manifest] {err}"],
        }

    base_dir = manifest_path.parent
    effective_label = run_label or str(manifest.get("run_label") or manifest_path.stem)
    effective_manifest = dict(manifest)
    temp_patch_dir: tempfile.TemporaryDirectory[str] | None = None
    patch_meta: dict[str, Any] | None = None

    try:
        if zplugin_path is not None or patch_map_path is not None:
            eg_started = time.perf_counter()
            effective_base_eg = base_eg_path
            if effective_base_eg is None:
                raw_base = manifest.get("base_eg")
                if raw_base is None and isinstance(manifest.get("eg_patch"), dict):
                    raw_base = manifest["eg_patch"].get("base")
                if isinstance(raw_base, str):
                    effective_base_eg = _resolve_path(raw_base, base_dir)
            if effective_base_eg is None:
                err = "base EG image is required when using --zplugin or --patch-map (pass --base-eg)"
                elapsed_ms = (time.perf_counter() - eg_started) * 1000.0
                gate = _gate_result("eg_patch", "apply_patch_map", "EG Firmware Patch Integrity", False, elapsed_ms, err, [err])
                return {
                    "schema": REPORT_SCHEMA,
                    "mode": mode,
                    "run_label": effective_label,
                    "timestamp_utc": timestamp_utc,
                    "verdict": "FAIL",
                    "pass": False,
                    "zplugin_converted": False,
                    "zplugin_hunk_count": 0,
                    "total_gates": 1,
                    "passed_gates": 0,
                    "failed_gates": 1,
                    "failed_gate_ids": ["eg_patch"],
                    "duration_ms": round((time.perf_counter() - started) * 1000.0, 2),
                    "gates": [gate],
                    "errors": [f"[eg_patch] {err}"],
                }

            if out_dir is not None:
                patch_work_dir = out_dir
            else:
                temp_patch_dir = tempfile.TemporaryDirectory(prefix="m5-regression-patch-")
                patch_work_dir = Path(temp_patch_dir.name)

            eg_identity_path = _resolve_eg_identity_path(manifest, base_dir)
            try:
                patch_meta = _prepare_patched_eg(
                    base_eg_path=effective_base_eg,
                    out_dir=patch_work_dir,
                    zplugin_path=zplugin_path,
                    patch_map_path=patch_map_path,
                    eg_identity_path=eg_identity_path,
                )
            except (OSError, ValueError, RuntimeError, struct.error, json.JSONDecodeError) as exc:
                elapsed_ms = (time.perf_counter() - eg_started) * 1000.0
                err = _sanitize_private_paths(
                    str(exc),
                    [
                        ("<zplugin>", zplugin_path),
                        ("<patch-map>", patch_map_path),
                        ("<base-eg>", effective_base_eg),
                        ("<out-dir>", patch_work_dir),
                    ],
                )
                tool_name = "zplugin_to_patchmap" if zplugin_path is not None else "apply_patch_map"
                gate = _gate_result(
                    "eg_patch",
                    tool_name,
                    "EG Firmware Patch Integrity",
                    False,
                    elapsed_ms,
                    f"EG patch preparation failed: {err}",
                    [err],
                    details={"zplugin_converted": False, "zplugin_hunk_count": 0},
                )
                return {
                    "schema": REPORT_SCHEMA,
                    "mode": mode,
                    "run_label": effective_label,
                    "timestamp_utc": timestamp_utc,
                    "verdict": "FAIL",
                    "pass": False,
                    "zplugin_converted": False,
                    "zplugin_hunk_count": 0,
                    "total_gates": 1,
                    "passed_gates": 0,
                    "failed_gates": 1,
                    "failed_gate_ids": ["eg_patch"],
                    "duration_ms": round((time.perf_counter() - started) * 1000.0, 2),
                    "gates": [gate],
                    "errors": [f"[eg_patch] {err}"],
                }

            zplugin_converted = bool(patch_meta["zplugin_converted"])
            zplugin_hunk_count = int(patch_meta["zplugin_hunk_count"])
            raw_eg = effective_manifest.get("eg_patch")
            if isinstance(raw_eg, dict):
                eg_cfg = dict(raw_eg)
            else:
                eg_cfg = {}
            eg_cfg["path"] = str(patch_meta["patched_eg_path"])
            eg_cfg.setdefault("require_patched", True)
            effective_manifest["eg_patch"] = eg_cfg

        # Gate 1: EG firmware patch validation
        eg_gate = _run_eg_gate(effective_manifest, base_dir)
        if patch_meta is not None:
            eg_gate["details"]["zplugin_converted"] = zplugin_converted
            eg_gate["details"]["zplugin_hunk_count"] = zplugin_hunk_count
            eg_gate["details"]["patch_map_applied"] = True
            eg_gate["details"]["patch_hunk_count"] = patch_meta["patch_hunk_count"]
            eg_gate["details"]["patch_bytes_changed"] = patch_meta["patch_bytes_changed"]
        gates.append(eg_gate)

        # Gate 2: v18 four-mode HUD audit
        hud_gate = _run_hud_gate(
            effective_manifest,
            base_dir,
            roi_override=roi,
            stock_modes_json_override=stock_modes_json,
            v18_live_json_override=v18_live_json,
        )
        gates.append(hud_gate)

        # Gate 3..N: C15/C30 RAW-only pre-capture ladder
        raw_scenarios = effective_manifest.get("scenarios")
        if raw_scenarios is None:
            scenarios_map: dict[str, Any] = {}
        elif isinstance(raw_scenarios, dict):
            scenarios_map = raw_scenarios
        else:
            scenarios_map = {}
            gates.append(
                _gate_result(
                    "plugin_scenarios",
                    "m5_plugin_audit",
                    "Pre-Capture Scenarios Config",
                    False,
                    0.0,
                    "manifest 'scenarios' must be a JSON object",
                    ["manifest 'scenarios' must be a JSON object"],
                )
            )

        req_raw = effective_manifest.get("required_scenarios")
        if req_raw is None:
            required_scenarios = DEFAULT_REQUIRED_SCENARIOS
        elif isinstance(req_raw, list) and all(isinstance(s, str) for s in req_raw):
            required_scenarios = tuple(req_raw)
        else:
            required_scenarios = DEFAULT_REQUIRED_SCENARIOS
            gates.append(
                _gate_result(
                    "plugin_required_scenarios",
                    "m5_plugin_audit",
                    "Required Scenarios Config",
                    False,
                    0.0,
                    "manifest 'required_scenarios' must be a list of strings",
                    ["manifest 'required_scenarios' must be a list of strings"],
                )
            )

        ordered_scenarios = list(required_scenarios) + [
            name for name in scenarios_map if name not in required_scenarios
        ]
        for scenario_name in ordered_scenarios:
            gates.append(_run_plugin_scenario_gate(scenario_name, scenarios_map.get(scenario_name), base_dir))
    finally:
        if temp_patch_dir is not None:
            temp_patch_dir.cleanup()

    all_errors: list[str] = []
    failed_gate_ids: list[str] = []
    for gate in gates:
        if not gate["pass"]:
            failed_gate_ids.append(gate["id"])
            for err in gate["errors"]:
                all_errors.append(f"[{gate['id']}] {err}")

    passed_gates = sum(1 for g in gates if g["pass"])
    failed_gates = len(gates) - passed_gates
    overall_pass = failed_gates == 0
    total_ms = (time.perf_counter() - started) * 1000.0

    hud_details = hud_gate.get("details", {}) if isinstance(hud_gate, dict) else {}
    hud_source = hud_details.get("hud_source", "m5_hud_audit")
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "mode": mode,
        "run_label": effective_label,
        "timestamp_utc": timestamp_utc,
        "verdict": "PASS" if overall_pass else "FAIL",
        "pass": overall_pass,
        "hud_source": hud_source,
        "zplugin_converted": zplugin_converted,
        "zplugin_hunk_count": zplugin_hunk_count,
        "total_gates": len(gates),
        "passed_gates": passed_gates,
        "failed_gates": failed_gates,
        "failed_gate_ids": failed_gate_ids,
        "duration_ms": round(total_ms, 2),
        "gates": gates,
        "errors": all_errors,
    }
    if hud_source == "v18_live_json":
        report["hud_roi_diffs"] = hud_details.get("roi_diffs")
        report["hud_zero_halt_confirmed"] = bool(hud_details.get("zero_halt_confirmed", False))
        report["hud_fault_totals"] = hud_details.get("fault_totals")
    return report


# ---------------------------------------------------------------------------
# Synthetic positive fixture synthesis for --dry-run
# ---------------------------------------------------------------------------


def _make_ppm_bytes(
    width: int = 720,
    height: int = 480,
    *,
    bg: tuple[int, int, int] = (12, 16, 20),
    rects: list[tuple[int, int, int, int, tuple[int, int, int]]] | None = None,
) -> bytes:
    buf = bytearray(bytes(bg) * (width * height))
    stride = width * 3
    for x, y, w, h, color in rects or []:
        row_fill = bytes(color) * w
        for dy in range(h):
            start = (y + dy) * stride + x * 3
            buf[start:start + w * 3] = row_fill
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return header + bytes(buf)


def _build_jpeg(width: int = 16, height: int = 8) -> bytes:
    def segment(marker: int, data: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))
    ac = bytes((16, 1)) + bytes(15) + bytes(1)
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    top = blocks // 2
    bits = "000" * top + "01011111111110" + "000" * (blocks - top - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    return b"\xff\xd8" + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def _build_tiff_ifd(endian: str, items: list[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    out = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        out += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            out += struct.pack(endian + "H", value) + b"\0\0"
        else:
            out += struct.pack(endian + "I", value)
    out += struct.pack(endian + "I", next_ifd)
    return bytes(out)


def _build_nef(
    width: int = DX_WIDTH,
    height: int = DX_HEIGHT,
    *,
    frame_id: int = 0,
    mode: int = 13,
    bits_per_sample: int = 14,
) -> bytes:
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = _build_jpeg(16, 8)
    sensor = b"\xff\x10\xff\x50" + struct.pack("<I", frame_id) + b"m5-dry-run\xff\x11"
    pixels = preview + len(thumbnail)
    model = pixels + len(sensor)
    model_string = b"NIKON Z50II\0"
    payload = bytearray(model + len(model_string))
    payload[:8] = header

    def place(offset: int, blob: bytes) -> None:
        payload[offset:offset + len(blob)] = blob

    place(root, _build_tiff_ifd(endian, [
        (272, 2, len(model_string), model),
        (330, 4, 1, raw),
        (513, 4, 1, preview),
        (514, 4, 1, len(thumbnail)),
        (34665, 4, 1, exif),
    ]))
    place(raw, _build_tiff_ifd(endian, [
        (254, 4, 1, 0),
        (256, 4, 1, width),
        (257, 4, 1, height),
        (258, 3, 1, bits_per_sample),
        (259, 3, 1, 0x8799),
        (262, 3, 1, 32803),
        (273, 4, 1, pixels),
        (279, 4, 1, len(sensor)),
    ]))
    makernote = (
        b"Nikon\0\x02\x10\0\0"
        + header
        + _build_tiff_ifd(endian, [(0x51, 7, 12, 26)])
        + bytes(10)
        + struct.pack(endian + "H", mode)
    )
    place(exif, _build_tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail)
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


def _write_nef_series(base_dir: Path, count: int, *, start_seq: int = 1, id_offset: int = 0) -> None:
    dcim = base_dir / "DCIM" / "100NZ502"
    dcim.mkdir(parents=True, exist_ok=True)
    for idx in range(count):
        seq = start_seq + idx
        (dcim / f"DSC_{seq:04d}.NEF").write_bytes(_build_nef(frame_id=id_offset + seq))


def build_dry_run_fixture(root: Path, *, base_eg_path: Path | None = None) -> Path:
    """Synthesize a complete positive M5 fixture tree and return its manifest.json path."""
    # 1. Synthetic stock identity + patched EG binary (4 KiB lightweight stand-in)
    if base_eg_path is not None:
        stock_eg = base_eg_path.read_bytes()
    else:
        eg_prefix = b"\x01\x02Z502-C103-SYNTH-EG" + bytes(range(256)) * 15
        stock_eg = eg_prefix + b"\xaa" * (4096 - len(eg_prefix))
        (root / "eg_stock.bi").write_bytes(stock_eg)
    patched_eg = stock_eg[:-4] + b"V11!" if len(stock_eg) >= 4 else stock_eg + b"V11!"
    identity_path = root / "eg_identity.json"
    identity_path.write_text(
        json.dumps({
            "schema": "z502-c103-firmware-identity/1",
            "fixed_modules": {
                "eg": {
                    "filename": "eg_synthetic.bi",
                    "size": len(stock_eg),
                    "sha256": hashlib.sha256(stock_eg).hexdigest(),
                }
            },
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    eg_patch_path = root / "eg_patched.bi"
    eg_patch_path.write_bytes(patched_eg)

    # 2. Synthetic 720x480 HUD frames (stock vs patched + view15..view18 in measured ROI 650,392,70,38)
    hud_dir = root / "hud"
    hud_dir.mkdir(parents=True, exist_ok=True)
    base_chrome = [(20, 20, 60, 20, (180, 180, 180))]
    (hud_dir / "stock.ppm").write_bytes(
        _make_ppm_bytes(rects=base_chrome + [(658, 400, 20, 12, (100, 220, 100))])
    )
    (hud_dir / "patched.ppm").write_bytes(
        _make_ppm_bytes(rects=base_chrome + [(658, 400, 48, 18, (255, 255, 255))])
    )
    (hud_dir / "view15.ppm").write_bytes(
        _make_ppm_bytes(rects=base_chrome + [(658, 400, 42, 16, (240, 240, 240))])
    )
    (hud_dir / "view16.ppm").write_bytes(
        _make_ppm_bytes(
            rects=base_chrome + [(658, 400, 44, 16, (240, 240, 240)), (400, 420, 42, 16, (240, 240, 240))]
        )
    )
    (hud_dir / "view17.ppm").write_bytes(
        _make_ppm_bytes(
            rects=base_chrome + [(658, 400, 46, 16, (255, 70, 70)), (40, 40, 80, 20, (200, 0, 0))]
        )
    )
    (hud_dir / "view18.ppm").write_bytes(
        _make_ppm_bytes(
            rects=base_chrome + [(658, 400, 48, 16, (255, 220, 80)), (400, 440, 46, 16, (255, 220, 80)), (40, 40, 80, 20, (200, 0, 0))]
        )
    )

    # 3. Synthetic pre-capture ladder scenarios
    scen_root = root / "scenarios"
    _write_nef_series(scen_root / "1+1", 2, start_seq=1, id_offset=1000)
    _write_nef_series(scen_root / "3+1", 4, start_seq=1, id_offset=2000)
    _write_nef_series(scen_root / "15+3", 18, start_seq=1, id_offset=3000)
    _write_nef_series(scen_root / "cancel", 0)
    _write_nef_series(scen_root / "early-full", 3, start_seq=5, id_offset=4000)
    _write_nef_series(scen_root / "wrap", 16, start_seq=20, id_offset=5000)

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "run_label": "dry-run",
        "eg_patch": {
            "path": "eg_patched.bi",
            "identity": "eg_identity.json",
            "require_patched": True,
        },
        "hud": {
            "stock": "hud/stock.ppm",
            "patched": "hud/patched.ppm",
            "roi": DEFAULT_BATTERY_ROI_STR,
            "modes": {
                "view15": "hud/view15.ppm",
                "view16": "hud/view16.ppm",
                "view17": "hud/view17.ppm",
                "view18": "hud/view18.ppm",
            },
        },
        "required_scenarios": list(DRY_RUN_SCENARIOS),
        "scenarios": {
            "1+1": "scenarios/1+1",
            "3+1": "scenarios/3+1",
            "15+3": "scenarios/15+3",
            "cancel": "scenarios/cancel",
            "early-full": "scenarios/early-full",
            "wrap": {"input": "scenarios/wrap", "expected_nef": 16},
        },
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def run_dry_run(
    *,
    run_label: str | None = None,
    zplugin_path: Path | None = None,
    patch_map_path: Path | None = None,
    base_eg_path: Path | None = None,
    out_dir: Path | None = None,
    roi: m5_hud_audit.Roi | None = None,
    stock_modes_json: Path | None = None,
    v18_live_json: Path | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="m5-regression-dryrun-") as scratch:
        scratch_path = Path(scratch)
        use_base_for_identity = base_eg_path if (base_eg_path is not None and base_eg_path.is_file()) else None
        manifest_path = build_dry_run_fixture(scratch_path, base_eg_path=use_base_for_identity)
        effective_base_eg = (
            base_eg_path
            if base_eg_path is not None
            else (scratch_path / "eg_stock.bi" if (zplugin_path is not None or patch_map_path is not None) else None)
        )
        return run_manifest(
            manifest_path,
            mode="dry-run",
            run_label=run_label or "dry-run",
            zplugin_path=zplugin_path,
            patch_map_path=patch_map_path,
            base_eg_path=effective_base_eg,
            out_dir=out_dir,
            roi=roi,
            stock_modes_json=stock_modes_json,
            v18_live_json=v18_live_json,
        )


def render_markdown(report: dict[str, Any]) -> str:
    verdict = report["verdict"]
    lines = [
        "# M5 V1.1 Combo Regression Release Gate Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Mode**: `{report['mode']}`",
        f"- **Run Label**: `{report['run_label']}`",
        f"- **Timestamp (UTC)**: `{report['timestamp_utc']}`",
        f"- **Gates**: `{report['passed_gates']}/{report['total_gates']}` passed (`{report['failed_gates']}` failed)",
        f"- **Total Duration**: `{report['duration_ms']:.2f} ms`",
    ]
    if report.get("hud_source") == "v18_live_json":
        faults = report.get("hud_fault_totals") or {}
        unmodelled = faults.get("UNMODELLED", "?")
        z63_stop = faults.get("Z63_STOP", "?")
        halt_label = "CONFIRMED" if report.get("hud_zero_halt_confirmed") else "FAILED"
        lines.append("- **HUD Source**: `v18_live_json`")
        lines.append(
            f"- **Zero-Halt Confirmation**: `{halt_label}` (`UNMODELLED={unmodelled}`, `Z63_STOP={z63_stop}`)"
        )
    if report.get("zplugin_converted"):
        lines.append(
            f"- **ZPlugin Converted**: `true` (`{report.get('zplugin_hunk_count', 0)}` hunks)"
        )
    lines.extend([
        "",
        "## Gate Matrix",
        "",
        "| Gate | Tool | Status | Duration (ms) | Summary |",
        "| --- | --- | --- | ---: | --- |",
    ])

    for gate in report["gates"]:
        summary_cell = str(gate["summary"]).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| `{gate['id']}` | `{gate['tool']}` | **{gate['status']}** "
            f"| {gate['duration_ms']:.2f} | {summary_cell} |"
        )

    hud_gate = next((g for g in report["gates"] if g.get("id") == "hud_audit"), None)
    per_mode = (
        hud_gate.get("details", {}).get("per_mode_roi_diff")
        if isinstance(hud_gate, dict)
        else None
    )
    if isinstance(per_mode, dict) and per_mode:
        roi_info = hud_gate.get("details", {}).get("roi") if isinstance(hud_gate, dict) else None
        if isinstance(roi_info, dict) and all(k in roi_info for k in ("x", "y", "w", "h")):
            roi_label = f"{roi_info['x']},{roi_info['y']},{roi_info['w']},{roi_info['h']}"
        else:
            roi_label = DEFAULT_BATTERY_ROI_STR
        lines.extend([
            "",
            f"## Per-Mode Battery ROI Diff (`{roi_label}`)",
            "",
            "| Mode | Status | Diff Pixels | Diff Ratio | Stock FG px | Patched FG px |",
            "| --- | --- | ---: | ---: | ---: | ---: |",
        ])
        for mode_name, entry in per_mode.items():
            status_str = "PASS" if entry.get("pass") else "FAIL"
            diff_px = entry.get("diff_pixels")
            diff_ratio = entry.get("diff_ratio")
            stock_fg = entry.get("stock_roi_foreground_pixels")
            patched_fg = entry.get("patched_roi_foreground_pixels")
            lines.append(
                f"| `{mode_name}` | **{status_str}** "
                f"| {'-' if diff_px is None else diff_px} "
                f"| {'-' if diff_ratio is None else f'{diff_ratio:.6f}'} "
                f"| {'-' if stock_fg is None else stock_fg} "
                f"| {'-' if patched_fg is None else patched_fg} |"
            )

    if isinstance(hud_gate, dict) and hud_gate.get("details", {}).get("hud_source") == "v18_live_json":
        hud_det = hud_gate["details"]
        roi_info = hud_det.get("roi")
        if isinstance(roi_info, dict) and all(k in roi_info for k in ("x", "y", "w", "h")):
            roi_label = f"{roi_info['x']},{roi_info['y']},{roi_info['w']},{roi_info['h']}"
        else:
            roi_label = DEFAULT_BATTERY_ROI_STR
        faults = hud_det.get("fault_totals") or {}
        halt_label = "CONFIRMED" if hud_det.get("zero_halt_confirmed") else "FAILED"
        lines.extend([
            "",
            f"## Live v18 HUD Audit (`v18_live_json`, ROI `{roi_label}`)",
            "",
            f"- **Zero-Halt Confirmation**: **{halt_label}** "
            f"(`UNMODELLED={faults.get('UNMODELLED', '?')}`, `Z63_STOP={faults.get('Z63_STOP', '?')}`)",
        ])
        live_roi_diffs = hud_det.get("roi_diffs")
        if isinstance(live_roi_diffs, dict) and live_roi_diffs:
            lines.extend([
                "",
                "| Mode | Diff Pixels | Total Pixels | Diff Ratio | Mean Abs Channel Diff |",
                "| --- | ---: | ---: | ---: | ---: |",
            ])
            for mode_name, entry in live_roi_diffs.items():
                if isinstance(entry, dict):
                    dpx = entry.get("diff_pixels")
                    tpx = entry.get("total_pixels")
                    dratio = entry.get("diff_ratio")
                    mad = entry.get("mean_abs_channel_diff")
                    lines.append(
                        f"| `{mode_name}` "
                        f"| {'-' if dpx is None else dpx} "
                        f"| {'-' if tpx is None else tpx} "
                        f"| {'-' if dratio is None else f'{dratio:.6f}'} "
                        f"| {'-' if mad is None else f'{mad:.4f}'} |"
                    )
                else:
                    lines.append(f"| `{mode_name}` | - | - | - | - |")

    lines.extend(["", "## Release Decision & Diagnostics", ""])
    if report["pass"]:
        lines.append("All M5 regression gates passed with zero errors. Cleared for release gate sign-off.")
    else:
        failed_ids = ", ".join(f"`{gid}`" for gid in report["failed_gate_ids"])
        lines.append(f"Release gate **BLOCKED**. Failed gates: {failed_ids}.")
        lines.append("")
        for gate in report["gates"]:
            if gate["pass"]:
                continue
            lines.append(f"### Failed Gate: `{gate['id']}` (`{gate['tool']}`)")
            lines.append("")
            for err in gate["errors"]:
                lines.append(f"- {err}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--manifest",
        type=Path,
        help="JSON manifest specifying EG patch, four-mode HUD frames, and pre-capture scenarios",
    )
    source.add_argument(
        "--dry-run",
        action="store_true",
        help="synthesize complete positive fixtures in a temp directory and run all M5 gates",
    )
    patch_source = parser.add_mutually_exclusive_group()
    patch_source.add_argument(
        "--zplugin",
        type=Path,
        help="path to .zplugin.json or v6 .zplugin package (converted via zplugin_to_patchmap.py; mutually exclusive with --patch-map)",
    )
    patch_source.add_argument(
        "--patch-map",
        type=Path,
        help="path to standard apply_patch_map.py JSON patch map (mutually exclusive with --zplugin)",
    )
    parser.add_argument(
        "--base-eg",
        "--base",
        dest="base_eg",
        type=Path,
        help="read-only stock base EG image used with --zplugin or --patch-map",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        help="output directory for derived-patch-map.json and temporary patched EG image",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="write structured JSON release gate report to path",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="write Markdown release gate report (with VERDICT: PASS/FAIL) to path",
    )
    parser.add_argument(
        "--roi",
        type=m5_hud_audit.parse_roi,
        default=None,
        metavar="X,Y,W,H",
        help=(
            "optional override for HUD battery ROI (default: "
            f"{DEFAULT_BATTERY_ROI_STR}, or manifest hud.roi)"
        ),
    )
    parser.add_argument(
        "--stock-modes-json",
        type=Path,
        default=None,
        help="optional stock four-mode JSON manifest to compare per-mode battery ROI against hud.modes",
    )
    parser.add_argument(
        "--v18-live-json",
        type=Path,
        default=None,
        help="consume structured hud-audit.json produced by tests/m5_v18_hud_live.py as HUD gate input",
    )
    parser.add_argument(
        "--run-label",
        default=None,
        help="optional label recorded in the JSON and Markdown reports",
    )
    args = parser.parse_args(argv)

    for opt_name, out_path in (("--json-out", args.json_out), ("--md-out", args.md_out)):
        if out_path is not None and out_path.suffix.lower() in FORBIDDEN_REPORT_SUFFIXES:
            parser.error(f"{opt_name} must use a report filename, not a media/binary extension")

    if args.dry_run:
        report = run_dry_run(
            run_label=args.run_label,
            zplugin_path=args.zplugin,
            patch_map_path=args.patch_map,
            base_eg_path=args.base_eg,
            out_dir=args.out_dir,
            roi=args.roi,
            stock_modes_json=args.stock_modes_json,
            v18_live_json=args.v18_live_json,
        )
    else:
        report = run_manifest(
            args.manifest,
            mode="manifest",
            run_label=args.run_label,
            zplugin_path=args.zplugin,
            patch_map_path=args.patch_map,
            base_eg_path=args.base_eg,
            out_dir=args.out_dir,
            roi=args.roi,
            stock_modes_json=args.stock_modes_json,
            v18_live_json=args.v18_live_json,
        )

    markdown = render_markdown(report)
    rendered_json = json.dumps(report, indent=2) + "\n"

    try:
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered_json, encoding="utf-8")
        if args.md_out is not None:
            args.md_out.parent.mkdir(parents=True, exist_ok=True)
            args.md_out.write_text(markdown, encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    if args.json_out is None and args.md_out is None:
        print(markdown, end="")
    else:
        if report["pass"]:
            print(
                f"VERDICT: PASS ({report['passed_gates']}/{report['total_gates']} gates, "
                f"{report['duration_ms']:.2f} ms)"
            )
        else:
            failed = ", ".join(report["failed_gate_ids"])
            print(
                f"VERDICT: FAIL ({report['passed_gates']}/{report['total_gates']} gates; "
                f"failed: {failed})"
            )

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
