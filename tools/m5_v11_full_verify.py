#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unified M5 V1.1 Combo Plugin End-to-End DoD Verification Pipeline.

Chains all five M5 verification stages into one reproducible runner & report
generator:
  1. plugin_check      — optional .zplugin / .zplugin.json validation & patchmap
                         conversion via tools/zplugin_to_patchmap.py
  2. v18_hud_audit     — four-mode battery HUD audit (view15..view18, default
                         ROI 650,392,70,38) via tools/m5_hud_audit.py or
                         --v18-live-json ingestion
  3. precapture_ladder — C15/C30 RAW-only pre-capture ladder & edge cases
                         (1+1, 3+1, 15+3, cancel, early-full, wrap) via
                         tools/m5_precapture_runner.py & tools/m5_plugin_audit.py
  4. pixel_decode      — optional independent NEF pixel decode verification via
                         tools/nef_decode_bridge.py
  5. verdict_and_report — structured JSON + evidence-grade Markdown matrix report
                         with overall M5_DOD_PASS / M5_DOD_FAIL verdict

Supports ``--dry-run`` for full synthetic end-to-end simulation with zero
external binaries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import time
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

if __package__:
    from . import m5_hud_audit
    from . import m5_plugin_audit
    from . import m5_precapture_runner
    from . import m5_report_sanitizer
    from . import nef_decode_bridge
    from . import zplugin_to_patchmap
    from .make_dx_bayer import DX_HEIGHT, DX_WIDTH
else:
    import m5_hud_audit
    import m5_plugin_audit
    import m5_precapture_runner
    import m5_report_sanitizer
    import nef_decode_bridge
    import zplugin_to_patchmap
    from make_dx_bayer import DX_HEIGHT, DX_WIDTH


SCHEMA_VERSION = "z502-c103-m5-v11-full-verify/1"
DEFAULT_OUT_DIR = Path(".local") / "runs" / "m5-v11-full"
DEFAULT_SCENARIOS: tuple[str, ...] = (
    "1+1",
    "3+1",
    "15+3",
    "cancel",
    "early-full",
    "wrap",
)
DEFAULT_REQUIRED_MODES: tuple[str, ...] = m5_hud_audit.DEFAULT_REQUIRED_MODES
DEFAULT_BATTERY_ROI: m5_hud_audit.Roi = m5_hud_audit.DEFAULT_BATTERY_ROI
DEFAULT_GEOMETRY: tuple[int, int] = (DX_WIDTH, DX_HEIGHT)
DEFAULT_ERR_HASHES: tuple[str, ...] = tuple(
    dict.fromkeys(
        list(m5_hud_audit.DEFAULT_ERR_HASHES)
        + list(m5_precapture_runner.DEFAULT_ERR_HASHES)
    )
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_scenarios(raw: str) -> tuple[str, ...]:
    """Parse and validate a comma-separated list of pre-capture scenarios."""
    if not raw or not raw.strip():
        raise ValueError(
            f"--scenarios must specify at least one scenario; valid: {', '.join(DEFAULT_SCENARIOS)}"
        )
    parts = [part.strip() for part in raw.split(",")]
    if any(not part for part in parts):
        raise ValueError(
            f"empty scenario token in --scenarios={raw!r}; valid: {', '.join(DEFAULT_SCENARIOS)}"
        )
    invalid = [part for part in parts if part not in m5_precapture_runner.SCENARIOS]
    if invalid:
        raise ValueError(
            f"invalid scenario name(s): {', '.join(invalid)}; "
            f"valid scenarios: {', '.join(DEFAULT_SCENARIOS)}"
        )
    return tuple(dict.fromkeys(parts))


def parse_scenario_sd_map(raw: str | None) -> dict[str, Path]:
    """Parse --scenario-sd-map from a JSON file path, inline JSON object, or comma-separated k=v pairs."""
    if raw is None or not raw.strip():
        return {}
    text = raw.strip()
    mapping_raw: dict[str, Any] | None = None

    if text.startswith("{"):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid inline JSON in --scenario-sd-map: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("--scenario-sd-map JSON must be an object mapping scenario -> path")
        mapping_raw = parsed
    else:
        candidate = Path(text)
        if "=" not in text and candidate.is_file():
            try:
                parsed = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"failed to load --scenario-sd-map JSON file: {exc}") from exc
            if not isinstance(parsed, dict):
                raise ValueError("--scenario-sd-map JSON file root must be an object")
            mapping_raw = parsed

    result: dict[str, Path] = {}
    if mapping_raw is not None:
        for key, value in mapping_raw.items():
            sc = str(key).strip()
            if sc not in m5_precapture_runner.SCENARIOS:
                raise ValueError(
                    f"invalid scenario {sc!r} in --scenario-sd-map; "
                    f"valid scenarios: {', '.join(DEFAULT_SCENARIOS)}"
                )
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"empty path for scenario {sc!r} in --scenario-sd-map")
            result[sc] = Path(value.strip())
        return result

    for token in text.split(","):
        item = token.strip()
        if not item:
            continue
        if "=" not in item:
            raise ValueError(
                f"invalid --scenario-sd-map entry {item!r}; expected scenario=path or JSON object"
            )
        sc_raw, _, path_raw = item.partition("=")
        sc = sc_raw.strip()
        path_str = path_raw.strip()
        if sc not in m5_precapture_runner.SCENARIOS:
            raise ValueError(
                f"invalid scenario {sc!r} in --scenario-sd-map; "
                f"valid scenarios: {', '.join(DEFAULT_SCENARIOS)}"
            )
        if not path_str:
            raise ValueError(f"empty path for scenario {sc!r} in --scenario-sd-map")
        result[sc] = Path(path_str)
    return result


def normalize_timing_audit_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize m5_precapture_timing_audit.py JSON (passed/violations/schema_version) or pass/errors."""
    schema = raw.get("schema") or raw.get("schema_version")
    raw_passed = raw.get("passed")
    if not isinstance(raw_passed, bool):
        raw_passed = raw.get("pass")
    if not isinstance(raw_passed, bool):
        status_val = str(raw.get("status") or "").strip().upper()
        if status_val == "PASS":
            raw_passed = True
        elif status_val == "FAIL":
            raw_passed = False

    normalized_errors: list[str] = []
    raw_violations = raw.get("violations")
    violations_list: list[Any] = raw_violations if isinstance(raw_violations, list) else []
    for v in violations_list:
        if isinstance(v, dict):
            check = str(v.get("check") or "timing")
            code = str(v.get("code") or "violation")
            msg = str(v.get("message") or "").strip()
            normalized_errors.append(
                f"timing_audit[{check}:{code}]: {msg}" if msg else f"timing_audit[{check}:{code}]"
            )
        else:
            normalized_errors.append(f"timing_audit: {v}")

    raw_errors = raw.get("errors")
    if isinstance(raw_errors, list):
        for err in raw_errors:
            msg = f"timing_audit: {err}"
            if msg not in normalized_errors:
                normalized_errors.append(msg)

    if raw_passed is None:
        normalized_errors.append("timing_audit: missing boolean 'passed'/'pass' or PASS/FAIL 'status'")
        passed = False
    else:
        passed = bool(raw_passed and not normalized_errors)
        if raw_passed is False and not normalized_errors:
            normalized_errors.append("timing_audit: timing report recorded passed=false")

    return {
        "stage": "timing_audit",
        "schema": schema,
        "scenario": raw.get("scenario"),
        "pass": passed,
        "passed": passed,
        "status": "pass" if passed else "fail",
        "checks": raw.get("checks") if isinstance(raw.get("checks"), dict) else {},
        "counts": raw.get("counts") if isinstance(raw.get("counts"), dict) else {},
        "violation_count": len(violations_list),
        "violations": violations_list,
        "errors": normalized_errors,
    }


def ingest_timing_audit_json(timing_json_path: Path | None) -> dict[str, Any]:
    """Ingest an optional m5_precapture_timing_audit.py JSON report."""
    started = time.monotonic()
    if timing_json_path is None:
        return {
            "stage": "timing_audit",
            "pass": True,
            "passed": True,
            "status": "skipped",
            "source": None,
            "schema": None,
            "scenario": None,
            "checks": {},
            "counts": {},
            "violation_count": 0,
            "violations": [],
            "errors": [],
            "duration_s": round(time.monotonic() - started, 4),
        }

    resolved = Path(timing_json_path).resolve()
    try:
        if not resolved.is_file():
            raise ValueError(f"--timing-json file does not exist: {resolved}")
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("--timing-json root must be a JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "stage": "timing_audit",
            "pass": False,
            "passed": False,
            "status": "fail",
            "source": str(resolved),
            "schema": None,
            "scenario": None,
            "checks": {},
            "counts": {},
            "violation_count": 0,
            "violations": [],
            "errors": [f"timing_audit: {exc}"],
            "duration_s": round(time.monotonic() - started, 4),
        }

    normalized = normalize_timing_audit_report(raw)
    normalized["source"] = str(resolved)
    normalized["duration_s"] = round(time.monotonic() - started, 4)
    return normalized


def make_synthetic_hud_ppm(
    width: int = m5_hud_audit.EXPECTED_WIDTH,
    height: int = m5_hud_audit.EXPECTED_HEIGHT,
    *,
    bg: tuple[int, int, int] = (14, 18, 24),
    rects: Sequence[tuple[int, int, int, int, tuple[int, int, int]]] = (),
) -> bytes:
    """Build a synthetic 720x480 binary PPM P6 HUD frame using only stdlib."""
    buf = bytearray(bytes(bg) * (width * height))
    stride = width * 3
    for x, y, w, h, color in rects:
        row_fill = bytes(color) * w
        for dy in range(h):
            start = (y + dy) * stride + x * 3
            buf[start : start + w * 3] = row_fill
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return header + bytes(buf)


def build_synthetic_v18_hud_manifests(
    dest_dir: Path,
    *,
    roi: m5_hud_audit.Roi = DEFAULT_BATTERY_ROI,
) -> tuple[Path, Path]:
    """Synthesize stock & patched 4-mode (view15..view18) PPMs and JSON manifests."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    # Distinct per-mode HUD bars outside ROI so all 4 modes are pairwise distinct.
    mode_base_rects: dict[str, list[tuple[int, int, int, int, tuple[int, int, int]]]] = {
        "view15": [(24, 24, 140, 22, (190, 210, 230))],
        "view16": [(24, 24, 140, 22, (190, 210, 230)), (24, 420, 220, 20, (90, 180, 240))],
        "view17": [(24, 24, 140, 22, (190, 210, 230)), (260, 220, 200, 18, (110, 220, 140))],
        "view18": [(24, 24, 140, 22, (190, 210, 230)), (480, 32, 180, 24, (235, 195, 75))],
    }

    # Stock battery outline inside ROI; patched adds distinct percentage glyph pixels inside ROI.
    stock_roi_rect = (roi.x + 8, roi.y + 10, min(20, max(4, roi.w - 16)), min(14, max(4, roi.h - 20)), (110, 210, 110))
    patched_roi_rects: dict[str, tuple[int, int, int, int, tuple[int, int, int]]] = {
        "view15": (roi.x + 4, roi.y + 6, min(58, max(8, roi.w - 8)), min(22, max(6, roi.h - 12)), (250, 250, 250)),
        "view16": (roi.x + 6, roi.y + 6, min(54, max(8, roi.w - 10)), min(22, max(6, roi.h - 12)), (240, 245, 255)),
        "view17": (roi.x + 4, roi.y + 8, min(56, max(8, roi.w - 8)), min(20, max(6, roi.h - 14)), (245, 255, 220)),
        "view18": (roi.x + 5, roi.y + 5, min(60, max(8, roi.w - 10)), min(24, max(6, roi.h - 10)), (255, 235, 120)),
    }

    stock_modes: dict[str, str] = {}
    patched_modes: dict[str, str] = {}
    for mode in DEFAULT_REQUIRED_MODES:
        base_rects = mode_base_rects[mode]
        stock_file = dest_dir / f"stock_{mode}.ppm"
        patched_file = dest_dir / f"patched_{mode}.ppm"
        stock_file.write_bytes(make_synthetic_hud_ppm(rects=base_rects + [stock_roi_rect]))
        patched_file.write_bytes(
            make_synthetic_hud_ppm(rects=base_rects + [stock_roi_rect, patched_roi_rects[mode]])
        )
        stock_modes[mode] = stock_file.name
        patched_modes[mode] = patched_file.name

    stock_manifest = dest_dir / "stock_modes.json"
    patched_manifest = dest_dir / "patched_modes.json"
    stock_manifest.write_text(json.dumps({"modes": stock_modes}, indent=2) + "\n", encoding="utf-8")
    patched_manifest.write_text(json.dumps({"modes": patched_modes}, indent=2) + "\n", encoding="utf-8")
    return stock_manifest, patched_manifest


# ---------------------------------------------------------------------------
# Stage 1: plugin_check
# ---------------------------------------------------------------------------


def run_plugin_check(
    *,
    zplugin_path: Path | None,
    out_dir: Path,
    zplugin_base: Path | None = None,
    eg_config: Path = zplugin_to_patchmap.DEFAULT_EG_CONFIG,
) -> dict[str, Any]:
    """Stage 1: Validate & convert optional .zplugin / .zplugin.json via zplugin_to_patchmap."""
    started = time.monotonic()
    if zplugin_path is None:
        return {
            "stage": "plugin_check",
            "mode": "stock_or_external_overlay",
            "pass": True,
            "status": "skipped_external",
            "input": None,
            "sha256": None,
            "source_format": None,
            "patch_count": 0,
            "total_patch_bytes": 0,
            "bytes_changed": 0,
            "patchmap_path": None,
            "note": "no --zplugin provided; running in stock/external-overlay mode",
            "errors": [],
            "duration_s": round(time.monotonic() - started, 4),
        }

    resolved = Path(zplugin_path).resolve()
    errors: list[str] = []
    stage_dir = out_dir / "plugin_check"
    patchmap_out = stage_dir / "patchmap.json"
    try:
        if not resolved.is_file():
            raise ValueError(f"--zplugin path does not exist or is not a file: {resolved}")
        file_sha = _sha256_file(resolved)
        patch_map, summary = zplugin_to_patchmap.convert_zplugin(
            resolved,
            base_path=zplugin_base,
            eg_config=eg_config,
        )
        protected: list[Path] = [resolved]
        if zplugin_base is not None:
            protected.append(Path(zplugin_base).resolve())
        zplugin_to_patchmap.atomic_write_json(patchmap_out, patch_map, tuple(protected))
        return {
            "stage": "plugin_check",
            "mode": "zplugin",
            "pass": True,
            "status": "pass",
            "input": str(resolved),
            "sha256": file_sha,
            "source_format": summary.get("source_format"),
            "patch_count": int(summary.get("hunk_count", 0)),
            "total_patch_bytes": int(summary.get("total_patch_bytes", 0)),
            "bytes_changed": int(summary.get("bytes_changed", 0)),
            "patchmap_path": str(patchmap_out),
            "summary": summary,
            "errors": [],
            "duration_s": round(time.monotonic() - started, 4),
        }
    except (OSError, ValueError, RuntimeError, struct.error) as exc:
        errors.append(f"plugin_check: {exc}")
        return {
            "stage": "plugin_check",
            "mode": "zplugin",
            "pass": False,
            "status": "fail",
            "input": str(resolved),
            "sha256": None,
            "source_format": None,
            "patch_count": 0,
            "total_patch_bytes": 0,
            "bytes_changed": 0,
            "patchmap_path": None,
            "errors": errors,
            "duration_s": round(time.monotonic() - started, 4),
        }


# ---------------------------------------------------------------------------
# Stage 2: v18_hud_audit
# ---------------------------------------------------------------------------


def _ingest_v18_live_json(
    live_json_path: Path,
    *,
    forbid_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
) -> dict[str, Any]:
    """Validate and summarize an existing v18 live HUD audit JSON report."""
    started = time.monotonic()
    resolved = Path(live_json_path).resolve()
    errors: list[str] = []

    try:
        if not resolved.is_file():
            raise ValueError(f"--v18-live-json file does not exist: {resolved}")
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("--v18-live-json root must be a JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"v18_live_json: {exc}")
        return {
            "stage": "v18_hud_audit",
            "mode": "v18_live_json",
            "source": str(resolved),
            "pass": False,
            "status": "fail",
            "roi": DEFAULT_BATTERY_ROI.to_dict(),
            "unique_sha256_count": 0,
            "modes_checked": [],
            "per_mode_roi_diff": None,
            "errors": errors,
            "duration_s": round(time.monotonic() - started, 4),
        }

    # 1. Top-level pass/verdict gate
    top_pass: bool | None = None
    if isinstance(raw.get("pass"), bool):
        top_pass = raw["pass"]
    elif isinstance(raw.get("verdict"), str):
        verdict_upper = raw["verdict"].strip().upper()
        if verdict_upper in ("PASS", "M5_DOD_PASS"):
            top_pass = True
        elif verdict_upper in ("FAIL", "M5_DOD_FAIL"):
            top_pass = False
    if top_pass is None:
        errors.append("v18_live_json: missing boolean 'pass' or PASS/FAIL 'verdict' field")
    elif not top_pass:
        errors.append("v18_live_json: live HUD report recorded pass=false")

    raw_errors = raw.get("errors")
    if isinstance(raw_errors, list):
        for err in raw_errors:
            errors.append(f"v18_live_json: {err}")

    # 2. Validate modes block if present
    modes_block = raw.get("modes")
    modes_checked: list[str] = []
    unique_sha_count = 0
    if isinstance(modes_block, dict):
        if modes_block.get("pass") is False:
            errors.append("v18_live_json: modes.pass is false")
        if isinstance(modes_block.get("unique_sha256_count"), int):
            unique_sha_count = int(modes_block["unique_sha256_count"])
            if unique_sha_count < len(DEFAULT_REQUIRED_MODES):
                errors.append(
                    f"v18_live_json: expected {len(DEFAULT_REQUIRED_MODES)} unique mode hashes, "
                    f"got {unique_sha_count}"
                )
        inner_modes = modes_block.get("modes")
        if isinstance(inner_modes, dict):
            modes_checked = list(inner_modes.keys())
            for req in DEFAULT_REQUIRED_MODES:
                if req not in inner_modes:
                    errors.append(f"v18_live_json: missing required mode {req!r}")
                    continue
                entry = inner_modes[req]
                if not isinstance(entry, dict):
                    continue
                if entry.get("pass") is False:
                    errors.append(f"v18_live_json: mode {req} failed")
                if entry.get("all_black") is True:
                    errors.append(f"v18_live_json: mode {req} is all-black")
                if entry.get("forbidden_hash_match"):
                    errors.append(
                        f"v18_live_json: mode {req} matched forbidden Err hash "
                        f"{entry.get('forbidden_hash_match')!r}"
                    )
                for hkey in ("sha256", "pixel_sha256"):
                    hval = entry.get(hkey)
                    if isinstance(hval, str):
                        matched = m5_hud_audit.match_forbidden_hash(hval, forbid_hashes)
                        if matched is not None:
                            errors.append(
                                f"v18_live_json: mode {req} {hkey} matched forbidden Err-screen "
                                f"hash prefix {matched!r}"
                            )

    # 3. Validate per_mode_roi_diff if present
    per_mode_roi = raw.get("per_mode_roi_diff")
    if isinstance(per_mode_roi, dict):
        for req in ("view15", "view18"):
            if req in per_mode_roi and isinstance(per_mode_roi[req], dict):
                entry = per_mode_roi[req]
                if entry.get("pass") is False:
                    errors.append(f"v18_live_json: per_mode_roi_diff[{req}] failed")
                diff_px = entry.get("diff_pixels")
                if isinstance(diff_px, int) and diff_px <= 0:
                    errors.append(f"v18_live_json: per_mode_roi_diff[{req}] has 0 diff pixels")

    roi_dict = raw.get("roi") if isinstance(raw.get("roi"), dict) else DEFAULT_BATTERY_ROI.to_dict()
    passed = not errors
    return {
        "stage": "v18_hud_audit",
        "mode": "v18_live_json",
        "source": str(resolved),
        "pass": passed,
        "status": "pass" if passed else "fail",
        "roi": roi_dict,
        "unique_sha256_count": unique_sha_count,
        "modes_checked": modes_checked,
        "modes": modes_block if isinstance(modes_block, dict) else None,
        "per_mode_roi_diff": per_mode_roi if isinstance(per_mode_roi, dict) else None,
        "errors": errors,
        "duration_s": round(time.monotonic() - started, 4),
    }


def run_v18_hud_audit(
    *,
    v18_live_json: Path | None,
    stock_modes_json: Path | None,
    patched_modes_json: Path | None,
    out_dir: Path,
    dry_run: bool = False,
    roi: m5_hud_audit.Roi = DEFAULT_BATTERY_ROI,
    forbid_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
) -> dict[str, Any]:
    """Stage 2: Execute four-mode battery HUD audit or ingest --v18-live-json."""
    started = time.monotonic()

    if v18_live_json is not None:
        return _ingest_v18_live_json(v18_live_json, forbid_hashes=forbid_hashes)

    mode_label = "manifests"
    if stock_modes_json is None and patched_modes_json is None:
        if dry_run:
            mode_label = "dry_run_synthetic"
            stock_modes_json, patched_modes_json = build_synthetic_v18_hud_manifests(
                out_dir / "v18_hud" / "synthetic",
                roi=roi,
            )
        else:
            return {
                "stage": "v18_hud_audit",
                "mode": "unconfigured",
                "pass": False,
                "status": "fail",
                "roi": roi.to_dict(),
                "unique_sha256_count": 0,
                "modes_checked": [],
                "modes": None,
                "per_mode_roi_diff": None,
                "errors": [
                    "v18_hud_audit: provide --v18-live-json, or both --stock-modes-json and "
                    "--patched-modes-json, or enable --dry-run"
                ],
                "duration_s": round(time.monotonic() - started, 4),
            }
    elif stock_modes_json is None or patched_modes_json is None:
        return {
            "stage": "v18_hud_audit",
            "mode": "manifests",
            "pass": False,
            "status": "fail",
            "roi": roi.to_dict(),
            "unique_sha256_count": 0,
            "modes_checked": [],
            "modes": None,
            "per_mode_roi_diff": None,
            "errors": [
                "v18_hud_audit: --stock-modes-json and --patched-modes-json must be provided together"
            ],
            "duration_s": round(time.monotonic() - started, 4),
        }

    errors: list[str] = []
    forbid_list = list(forbid_hashes)
    try:
        stock_paths, stock_extra_forbid, _ = m5_hud_audit.load_modes_manifest(stock_modes_json)
        patched_paths, patched_extra_forbid, manifest_roi = m5_hud_audit.load_modes_manifest(patched_modes_json)
        for item in stock_extra_forbid + patched_extra_forbid:
            if item not in forbid_list:
                forbid_list.append(item)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"v18_hud_audit: {exc}")
        return {
            "stage": "v18_hud_audit",
            "mode": mode_label,
            "stock_modes_json": str(stock_modes_json),
            "patched_modes_json": str(patched_modes_json),
            "pass": False,
            "status": "fail",
            "roi": roi.to_dict(),
            "unique_sha256_count": 0,
            "modes_checked": [],
            "modes": None,
            "per_mode_roi_diff": None,
            "errors": errors,
            "duration_s": round(time.monotonic() - started, 4),
        }

    forbid_tuple = tuple(forbid_list)
    modes_report = m5_hud_audit.audit_four_modes(
        patched_paths,
        required_modes=DEFAULT_REQUIRED_MODES,
        expected_geometry=m5_hud_audit.EXPECTED_GEOMETRY,
        battery_roi=roi,
        hud_roi=manifest_roi,
        forbid_hashes=forbid_tuple,
    )
    errors.extend(f"v18_hud_audit: {err}" for err in modes_report["errors"])

    per_mode_roi_diff, per_mode_errors = m5_hud_audit.audit_per_mode_roi_diff(
        stock_paths,
        patched_paths,
        required_modes=DEFAULT_REQUIRED_MODES,
        expected_geometry=m5_hud_audit.EXPECTED_GEOMETRY,
        roi=roi,
        forbid_hashes=forbid_tuple,
    )
    errors.extend(f"v18_hud_audit: {err}" for err in per_mode_errors)

    # Explicitly assert expected ROI diff on view15 and view18.
    for key_mode in ("view15", "view18"):
        entry = per_mode_roi_diff.get(key_mode)
        if not entry or not entry.get("pass") or not (entry.get("diff_pixels") or 0) > 0:
            msg = f"v18_hud_audit: expected positive ROI diff on {key_mode} (ROI {roi.x},{roi.y},{roi.w},{roi.h})"
            if msg not in errors:
                errors.append(msg)

    passed = not errors
    return {
        "stage": "v18_hud_audit",
        "mode": mode_label,
        "stock_modes_json": str(Path(stock_modes_json).resolve()),
        "patched_modes_json": str(Path(patched_modes_json).resolve()),
        "pass": passed,
        "status": "pass" if passed else "fail",
        "roi": roi.to_dict(),
        "unique_sha256_count": int(modes_report.get("unique_sha256_count", 0)),
        "modes_checked": list(modes_report.get("modes", {}).keys()),
        "modes": modes_report,
        "per_mode_roi_diff": per_mode_roi_diff,
        "errors": errors,
        "duration_s": round(time.monotonic() - started, 4),
    }


# ---------------------------------------------------------------------------
# Stage 3: precapture_ladder
# ---------------------------------------------------------------------------


def run_precapture_ladder(
    *,
    scenarios: Sequence[str],
    out_dir: Path,
    qmp_socket: str | None = None,
    sd_image: Path | None = None,
    scenario_sd_images: dict[str, Path] | None = None,
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    dry_run: bool = False,
    expected_geometry: tuple[int, int] = DEFAULT_GEOMETRY,
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
    qmp_client_factory: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Stage 3: Run C15/C30 RAW-only pre-capture ladder via m5_precapture_runner & m5_plugin_audit."""
    started = time.monotonic()
    geom_str = f"{expected_geometry[0]}x{expected_geometry[1]}"
    ladder_dir = out_dir / "precapture"
    ladder_dir.mkdir(parents=True, exist_ok=True)

    scenario_reports: dict[str, dict[str, Any]] = {}
    scenario_summary: list[dict[str, Any]] = []
    exported_nefs: list[dict[str, str]] = []
    errors: list[str] = []
    total_nef = 0
    total_jpg = 0

    for sc in scenarios:
        sc_dir = ladder_dir / sc.replace("+", "_plus_")
        sc_sd_img = (
            scenario_sd_images.get(sc)
            if scenario_sd_images is not None and sc in scenario_sd_images
            else sd_image
        )
        sc_qmp = qmp_client_factory(sc) if qmp_client_factory is not None else None
        try:
            if not dry_run and qmp_socket is None and sc_qmp is None and sc_sd_img is not None:
                audit_only = m5_plugin_audit.audit_input(
                    sc_sd_img,
                    sc,
                    expected_geometry=(expected_geometry[0], expected_geometry[1]),
                    nef_decoder="external" if nef_decoder_exe is not None else "none",
                    nef_decoder_exe=nef_decoder_exe,
                    require_nef_pixels=require_nef_pixels,
                )
                export_dir_str = str(sc_sd_img) if sc_sd_img.is_dir() else None
                rep = {
                    "scenario": sc,
                    "pass": bool(audit_only.get("pass", False)),
                    "pre_hud_ok": True,
                    "shutter_ok": True,
                    "post_hud_ok": True,
                    "export_ok": True,
                    "audit_ok": bool(audit_only.get("pass", False)),
                    "audit": audit_only,
                    "export": {
                        "export_dir": export_dir_str,
                        "nef_count": audit_only.get("nef_count", 0),
                        "jpg_count": audit_only.get("jpg_count", 0),
                    },
                    "errors": list(audit_only.get("errors") or []),
                }
            else:
                rep = m5_precapture_runner.run_precapture(
                    scenario=sc,
                    qmp_socket=qmp_socket,
                    sd_image=sc_sd_img,
                    out_dir=sc_dir,
                    dry_run=dry_run,
                    expected_geometry=geom_str,
                    nef_decoder_exe=nef_decoder_exe,
                    require_nef_pixels=require_nef_pixels,
                    err_hashes=err_hashes,
                    qmp_client=sc_qmp,
                )
        except Exception as exc:
            err_msg = f"precapture[{sc}]: {exc}"
            errors.append(err_msg)
            rep = {
                "scenario": sc,
                "pass": False,
                "pre_hud_ok": False,
                "shutter_ok": False,
                "post_hud_ok": False,
                "export_ok": False,
                "audit_ok": False,
                "audit": {},
                "export": {},
                "errors": [str(exc)],
            }

        audit = rep.get("audit") or {}
        export_info = rep.get("export") or {}
        nef_count = int(audit.get("nef_count", export_info.get("nef_count", 0)) or 0)
        jpg_count = int(audit.get("jpg_count", export_info.get("jpg_count", 0)) or 0)
        seq_ok = bool(audit.get("sequence_contiguous", False)) if rep.get("audit_ok") or audit else False
        unique_sha = int(audit.get("unique_sha256_count", 0) or 0)
        dup_hashes = audit.get("duplicate_hashes") or {}
        sc_pass = bool(rep.get("pass", False))

        total_nef += nef_count
        total_jpg += jpg_count

        if not sc_pass:
            for err in rep.get("errors") or ["scenario failed"]:
                errors.append(f"precapture[{sc}]: {err}")

        export_dir_str = export_info.get("export_dir")
        if export_dir_str:
            export_dir_path = Path(export_dir_str)
            if export_dir_path.is_dir():
                for media_path in m5_plugin_audit.collect_media_files(export_dir_path):
                    if media_path.suffix.lower() == ".nef":
                        exported_nefs.append({"scenario": sc, "path": str(media_path)})

        spec = m5_plugin_audit.SCENARIOS[sc]
        scenario_reports[sc] = rep
        scenario_summary.append(
            {
                "scenario": sc,
                "description": spec.description,
                "pass": sc_pass,
                "status": "pass" if sc_pass else "fail",
                "nef_count": nef_count,
                "expected_nef": spec.exact_nef,
                "min_nef": spec.min_nef,
                "jpg_count": jpg_count,
                "max_jpg": spec.max_jpg,
                "require_nef_pixels": require_nef_pixels,
                "pixel_decode_passed_count": int(audit.get("pixel_decode_passed_count", 0) or 0),
                "sequence_contiguous": seq_ok,
                "unique_sha256_count": unique_sha,
                "duplicate_hash_groups": len(dup_hashes),
                "errors": list(rep.get("errors") or []),
            }
        )

    passed = (len(errors) == 0) and all(item["pass"] for item in scenario_summary)
    return {
        "stage": "precapture_ladder",
        "pass": passed,
        "status": "pass" if passed else "fail",
        "scenarios_requested": list(scenarios),
        "scenarios_passed": sum(1 for item in scenario_summary if item["pass"]),
        "scenarios_total": len(scenario_summary),
        "total_nef": total_nef,
        "total_jpg": total_jpg,
        "exported_nefs": exported_nefs,
        "scenario_summary": scenario_summary,
        "scenarios": scenario_reports,
        "errors": errors,
        "duration_s": round(time.monotonic() - started, 4),
    }


# ---------------------------------------------------------------------------
# Stage 4: pixel_decode
# ---------------------------------------------------------------------------


def run_pixel_decode(
    *,
    exported_nefs: Sequence[dict[str, str]],
    expected_geometry: tuple[int, int] = DEFAULT_GEOMETRY,
    decoder_cmd: str | None = None,
    require_pixel_decode: bool = False,
) -> dict[str, Any]:
    """Stage 4: Optional independent NEF pixel decode pass via nef_decode_bridge."""
    started = time.monotonic()
    probe = nef_decode_bridge.probe_decoders(decoder_cmd)
    available = list(probe.get("available_nef_decoders") or [])
    has_decoder = bool(probe.get("has_nef_pixel_decoder", False))
    decoder_mode = "cmd" if decoder_cmd is not None else "auto"

    if not has_decoder:
        if require_pixel_decode:
            detail = (
                probe["decoders"]["decoder_cmd"]["detail"]
                if decoder_cmd is not None
                else "no independent NEF pixel decoder available (install rawpy/dcraw_emu/darktable-cli or pass --decoder-cmd)"
            )
            err = f"pixel_decode: --require-pixel-decode enabled but {detail}"
            return {
                "stage": "pixel_decode",
                "pass": False,
                "status": "fail",
                "require_pixel_decode": True,
                "decoder_mode": decoder_mode,
                "available_nef_decoders": available,
                "nef_checked": 0,
                "nef_passed": 0,
                "nef_failed": 0,
                "nef_unavailable": len(exported_nefs),
                "files": [],
                "errors": [err],
                "duration_s": round(time.monotonic() - started, 4),
            }
        return {
            "stage": "pixel_decode",
            "pass": True,
            "status": "skipped_no_decoder",
            "require_pixel_decode": False,
            "decoder_mode": decoder_mode,
            "available_nef_decoders": available,
            "nef_checked": 0,
            "nef_passed": 0,
            "nef_failed": 0,
            "nef_unavailable": len(exported_nefs),
            "files": [],
            "note": "optional pixel decode skipped (no independent NEF decoder installed)",
            "errors": [],
            "duration_s": round(time.monotonic() - started, 4),
        }

    if not exported_nefs:
        return {
            "stage": "pixel_decode",
            "pass": True,
            "status": "skipped_no_nefs",
            "require_pixel_decode": require_pixel_decode,
            "decoder_mode": decoder_mode,
            "available_nef_decoders": available,
            "nef_checked": 0,
            "nef_passed": 0,
            "nef_failed": 0,
            "nef_unavailable": 0,
            "files": [],
            "note": "no NEF files exported by selected scenarios",
            "errors": [],
            "duration_s": round(time.monotonic() - started, 4),
        }

    file_records: list[dict[str, Any]] = []
    errors: list[str] = []
    nef_passed = 0
    nef_failed = 0
    nef_unavailable = 0

    for item in exported_nefs:
        sc = item["scenario"]
        nef_path = Path(item["path"])
        try:
            data = nef_path.read_bytes()
        except OSError as exc:
            nef_failed += 1
            errors.append(f"pixel_decode[{sc}/{nef_path.name}]: {exc}")
            file_records.append(
                {
                    "scenario": sc,
                    "filename": nef_path.name,
                    "path": str(nef_path),
                    "pass": False,
                    "pixel_decode_status": "failed",
                    "errors": [str(exc)],
                }
            )
            continue

        rec = nef_decode_bridge.verify_nef(
            nef_path,
            data,
            expected_geometry,
            decoder_mode=decoder_mode,
            decoder_cmd=decoder_cmd,
            require_pixel_decode=require_pixel_decode,
            probe=probe,
        )
        rec["scenario"] = sc
        file_records.append(rec)

        status = rec.get("pixel_decode_status")
        if status == "passed":
            nef_passed += 1
        elif status == "unavailable":
            nef_unavailable += 1
        else:
            nef_failed += 1

        if not rec.get("pass", False):
            for err in rec.get("errors") or ["pixel decode failed"]:
                errors.append(f"pixel_decode[{sc}/{nef_path.name}]: {err}")

    passed = len(errors) == 0
    return {
        "stage": "pixel_decode",
        "pass": passed,
        "status": "pass" if passed else "fail",
        "require_pixel_decode": require_pixel_decode,
        "decoder_mode": decoder_mode,
        "available_nef_decoders": available,
        "nef_checked": len(file_records),
        "nef_passed": nef_passed,
        "nef_failed": nef_failed,
        "nef_unavailable": nef_unavailable,
        "files": file_records,
        "errors": errors,
        "duration_s": round(time.monotonic() - started, 4),
    }


# ---------------------------------------------------------------------------
# Stage 5: verdict_and_report
# ---------------------------------------------------------------------------


def _build_summary_matrix(
    plugin_stage: dict[str, Any],
    hud_stage: dict[str, Any],
    ladder_stage: dict[str, Any],
    decode_stage: dict[str, Any],
    overall_pass: bool,
    timing_stage: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    if plugin_stage["mode"] == "zplugin":
        plugin_detail = (
            f"format={plugin_stage.get('source_format')}, "
            f"hunks={plugin_stage.get('patch_count')}, "
            f"sha256={(plugin_stage.get('sha256') or '-')[:12]}"
        )
    else:
        plugin_detail = "stock / external-overlay mode"
    rows.append(
        {
            "gate": "plugin_check",
            "stage": "Stage 1",
            "pass": bool(plugin_stage["pass"]),
            "status": plugin_stage["status"].upper(),
            "detail": plugin_detail,
        }
    )

    roi = hud_stage.get("roi") or DEFAULT_BATTERY_ROI.to_dict()
    hud_detail = (
        f"mode={hud_stage.get('mode')}, "
        f"unique_views={hud_stage.get('unique_sha256_count', 0)}/4, "
        f"roi={roi.get('x')},{roi.get('y')},{roi.get('w')},{roi.get('h')}"
    )
    rows.append(
        {
            "gate": "v18_hud",
            "stage": "Stage 2",
            "pass": bool(hud_stage["pass"]),
            "status": "PASS" if hud_stage["pass"] else "FAIL",
            "detail": hud_detail,
        }
    )

    for item in ladder_stage.get("scenario_summary", []):
        sc = item["scenario"]
        target = (
            f"=={item['expected_nef']}"
            if item["expected_nef"] is not None
            else f">={item['min_nef']}"
        )
        detail = (
            f"NEF={item['nef_count']} ({target}), JPG={item['jpg_count']}/{item['max_jpg']}, "
            f"seq_ok={str(item['sequence_contiguous']).lower()}, "
            f"unique_sha={item['unique_sha256_count']}/{item['nef_count']}"
        )
        rows.append(
            {
                "gate": f"precapture:{sc}",
                "stage": "Stage 3",
                "pass": bool(item["pass"]),
                "status": "PASS" if item["pass"] else "FAIL",
                "detail": detail,
            }
        )

    decode_detail = (
        f"status={decode_stage.get('status')}, "
        f"checked={decode_stage.get('nef_checked', 0)}, "
        f"passed={decode_stage.get('nef_passed', 0)}, "
        f"failed={decode_stage.get('nef_failed', 0)}, "
        f"strict={str(bool(decode_stage.get('require_pixel_decode'))).lower()}"
    )
    rows.append(
        {
            "gate": "pixel_decode",
            "stage": "Stage 4",
            "pass": bool(decode_stage["pass"]),
            "status": "PASS" if decode_stage["pass"] else "FAIL",
            "detail": decode_detail,
        }
    )

    timing_errors_count = 0
    if timing_stage is not None and timing_stage.get("status") != "skipped":
        timing_errors_count = len(timing_stage.get("errors") or [])
        rows.append(
            {
                "gate": "timing_audit",
                "stage": "Stage 4b",
                "pass": bool(timing_stage["pass"]),
                "status": "PASS" if timing_stage["pass"] else "FAIL",
                "detail": (
                    f"schema={timing_stage.get('schema') or '-'}, "
                    f"scenario={timing_stage.get('scenario') or '-'}, "
                    f"violations={timing_stage.get('violation_count', 0)}"
                ),
            }
        )

    rows.append(
        {
            "gate": "M5_DOD_PASS",
            "stage": "Stage 5",
            "pass": overall_pass,
            "status": "M5_DOD_PASS" if overall_pass else "M5_DOD_FAIL",
            "detail": (
                f"all enabled gates passed ({ladder_stage['scenarios_passed']}/"
                f"{ladder_stage['scenarios_total']} scenarios, "
                f"{ladder_stage['total_nef']} NEF / {ladder_stage['total_jpg']} JPG)"
                if overall_pass
                else f"failed with {len(plugin_stage['errors']) + len(hud_stage['errors']) + len(ladder_stage['errors']) + len(decode_stage['errors']) + timing_errors_count} error(s)"
            ),
        }
    )
    return rows


def render_markdown(report: dict[str, Any]) -> str:
    """Render an evidence-grade Markdown verification matrix report."""
    passed = bool(report.get("M5_DOD_PASS", False))
    verdict = "M5_DOD_PASS" if passed else "M5_DOD_FAIL"
    stages = report.get("stages") or {}
    plugin_stage = stages.get("plugin_check") or {}
    hud_stage = stages.get("v18_hud_audit") or {}
    ladder_stage = stages.get("precapture_ladder") or {}
    decode_stage = stages.get("pixel_decode") or {}
    roi = report.get("hud_roi") or DEFAULT_BATTERY_ROI.to_dict()
    geom = report.get("expected_geometry") or list(DEFAULT_GEOMETRY)

    lines = [
        "# M5 V1.1 Combo Plugin End-to-End Verification Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Schema**: `{report.get('schema', SCHEMA_VERSION)}`",
        f"- **Mode**: `{'dry-run' if report.get('dry_run') else 'live'}`",
        f"- **Scenarios**: `{', '.join(report.get('scenarios') or [])}`",
        f"- **HUD Battery ROI**: `{roi.get('x')},{roi.get('y')},{roi.get('w')},{roi.get('h')}`",
        f"- **Expected RAW Geometry**: `{geom[0]}x{geom[1]}` (14-bit HE NEF, RAW-only 0 JPG)",
        f"- **Duration**: `{report.get('duration_s', 0.0)}s`",
        "",
        "## Summary Matrix",
        "",
        "| Stage | Gate | Verdict | Details |",
        "| --- | --- | --- | --- |",
    ]

    for row in report.get("summary_matrix") or []:
        detail = str(row.get("detail", "")).replace("|", "\\|")
        lines.append(
            f"| {row.get('stage')} | `{row.get('gate')}` | **{row.get('status')}** | {detail} |"
        )

    # Stage 1 details
    lines.extend(
        [
            "",
            "## Stage 1: Plugin Check (`.zplugin`)",
            "",
            f"- **Mode**: `{plugin_stage.get('mode')}`",
            f"- **Status**: `{plugin_stage.get('status')}`",
            f"- **Patch Hunks**: `{plugin_stage.get('patch_count', 0)}`",
            f"- **SHA-256**: `{plugin_stage.get('sha256') or '-'}`",
        ]
    )

    # Stage 2 details
    lines.extend(
        [
            "",
            "## Stage 2: v18 Four-Mode Battery HUD Audit",
            "",
            f"- **Mode**: `{hud_stage.get('mode')}`",
            f"- **Unique 720x480 Views**: `{hud_stage.get('unique_sha256_count', 0)}/4`",
        ]
    )
    per_mode = hud_stage.get("per_mode_roi_diff")
    if isinstance(per_mode, dict) and per_mode:
        lines.extend(
            [
                "",
                "| View Mode | ROI Diff Pixels | ROI Diff Ratio | Patched ROI FG Pixels | Result |",
                "| --- | ---: | ---: | ---: | --- |",
            ]
        )
        for mode_name, entry in per_mode.items():
            if not isinstance(entry, dict):
                continue
            res = "PASS" if entry.get("pass") else "FAIL"
            lines.append(
                f"| `{mode_name}` | {entry.get('diff_pixels', '-')} | "
                f"{entry.get('diff_ratio', '-')} | {entry.get('patched_roi_foreground_pixels', '-')} | "
                f"**{res}** |"
            )

    # Stage 3 details
    lines.extend(
        [
            "",
            "## Stage 3: C15/C30 RAW-Only Pre-Capture Ladder",
            "",
            "| Scenario | NEF Count | Expected NEF | JPG Count | Sequence Contiguous | Unique SHA-256 | Result |",
            "| --- | ---: | --- | ---: | --- | ---: | --- |",
        ]
    )
    for item in ladder_stage.get("scenario_summary") or []:
        exp_str = (
            f"== {item['expected_nef']}"
            if item["expected_nef"] is not None
            else f">= {item['min_nef']}"
        )
        res = "PASS" if item["pass"] else "FAIL"
        lines.append(
            f"| `{item['scenario']}` | {item['nef_count']} | `{exp_str}` | {item['jpg_count']} | "
            f"`{str(item['sequence_contiguous']).lower()}` | "
            f"{item['unique_sha256_count']}/{item['nef_count']} | **{res}** |"
        )

    # Stage 4 details
    lines.extend(
        [
            "",
            "## Stage 4: Independent Pixel Decode",
            "",
            f"- **Status**: `{decode_stage.get('status')}`",
            f"- **Strict (`--require-pixel-decode`)**: `{str(bool(decode_stage.get('require_pixel_decode'))).lower()}`",
            f"- **Available NEF Decoders**: "
            + (", ".join(f"`{d}`" for d in decode_stage.get("available_nef_decoders") or []) or "_none_"),
            f"- **NEFs Checked / Passed / Failed**: "
            f"`{decode_stage.get('nef_checked', 0)}` / `{decode_stage.get('nef_passed', 0)}` / `{decode_stage.get('nef_failed', 0)}`",
        ]
    )

    # Diagnostics
    errors = report.get("errors") or []
    lines.extend(["", "## Diagnostics", ""])
    if passed and not errors:
        lines.append("All M5 V1.1 Combo Plugin DoD verification stages passed with zero errors.")
    else:
        lines.append(f"Pipeline **FAILED** with `{len(errors)}` error(s):")
        lines.append("")
        for err in errors:
            lines.append(f"- {str(err).replace(chr(10), ' ')}")

    return "\n".join(lines).rstrip() + "\n"


def run_full_verify(
    *,
    zplugin: Path | None = None,
    zplugin_base: Path | None = None,
    eg_config: Path = zplugin_to_patchmap.DEFAULT_EG_CONFIG,
    v18_live_json: Path | None = None,
    stock_modes_json: Path | None = None,
    patched_modes_json: Path | None = None,
    qmp_socket: str | None = None,
    sd_image: Path | None = None,
    scenario_sd_images: dict[str, Path] | None = None,
    scenarios: Sequence[str] = DEFAULT_SCENARIOS,
    out_dir: Path = DEFAULT_OUT_DIR,
    decoder_cmd: str | None = None,
    require_pixel_decode: bool = False,
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    timing_json: Path | None = None,
    dry_run: bool = False,
    roi: m5_hud_audit.Roi = DEFAULT_BATTERY_ROI,
    expected_geometry: tuple[int, int] = DEFAULT_GEOMETRY,
    err_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
    json_out: Path | None = None,
    md_out: Path | None = None,
    qmp_client_factory: Callable[[str], Any] | None = None,
) -> dict[str, Any]:
    """Execute all 5 M5 V1.1 verification stages and return the unified report."""
    started = time.monotonic()
    resolved_out_dir = Path(out_dir).resolve()
    resolved_out_dir.mkdir(parents=True, exist_ok=True)

    # Stage 1: plugin_check
    plugin_stage = run_plugin_check(
        zplugin_path=zplugin,
        out_dir=resolved_out_dir,
        zplugin_base=zplugin_base,
        eg_config=eg_config,
    )

    # Stage 2: v18_hud_audit
    hud_stage = run_v18_hud_audit(
        v18_live_json=v18_live_json,
        stock_modes_json=stock_modes_json,
        patched_modes_json=patched_modes_json,
        out_dir=resolved_out_dir,
        dry_run=dry_run,
        roi=roi,
        forbid_hashes=err_hashes,
    )

    # Stage 3: precapture_ladder
    ladder_stage = run_precapture_ladder(
        scenarios=scenarios,
        out_dir=resolved_out_dir,
        qmp_socket=qmp_socket,
        sd_image=sd_image,
        scenario_sd_images=scenario_sd_images,
        nef_decoder_exe=nef_decoder_exe,
        require_nef_pixels=require_nef_pixels,
        dry_run=dry_run,
        expected_geometry=expected_geometry,
        err_hashes=err_hashes,
        qmp_client_factory=qmp_client_factory,
    )

    # Stage 4: pixel_decode
    decode_stage = run_pixel_decode(
        exported_nefs=ladder_stage["exported_nefs"],
        expected_geometry=expected_geometry,
        decoder_cmd=decoder_cmd,
        require_pixel_decode=require_pixel_decode,
    )

    # Optional Stage 4b: timing_audit (m5_precapture_timing_audit.py compatibility)
    timing_stage = ingest_timing_audit_json(timing_json)

    # Stage 5: verdict_and_report
    all_errors: list[str] = []
    for st in (plugin_stage, hud_stage, ladder_stage, decode_stage, timing_stage):
        all_errors.extend(st.get("errors") or [])

    overall_pass = bool(
        plugin_stage["pass"]
        and hud_stage["pass"]
        and ladder_stage["pass"]
        and decode_stage["pass"]
        and timing_stage["pass"]
        and not all_errors
    )
    verdict = "M5_DOD_PASS" if overall_pass else "M5_DOD_FAIL"
    summary_matrix = _build_summary_matrix(
        plugin_stage,
        hud_stage,
        ladder_stage,
        decode_stage,
        overall_pass,
        timing_stage=timing_stage,
    )

    stages_payload: dict[str, Any] = {
        "plugin_check": plugin_stage,
        "v18_hud_audit": hud_stage,
        "precapture_ladder": ladder_stage,
        "pixel_decode": decode_stage,
        "verdict_and_report": {
            "stage": "verdict_and_report",
            "pass": overall_pass,
            "verdict": verdict,
            "json_out": str(json_out) if json_out is not None else None,
            "md_out": str(md_out) if md_out is not None else None,
        },
    }
    if timing_json is not None:
        stages_payload["timing_audit"] = timing_stage

    report: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "verdict": verdict,
        "M5_DOD_PASS": overall_pass,
        "pass": overall_pass,
        "dry_run": dry_run,
        "scenarios": list(scenarios),
        "expected_geometry": [expected_geometry[0], expected_geometry[1]],
        "hud_roi": roi.to_dict(),
        "out_dir": str(resolved_out_dir),
        "stages": stages_payload,
        "summary_matrix": summary_matrix,
        "errors": all_errors,
        "duration_s": round(time.monotonic() - started, 4),
    }

    # Normalize repo-internal paths to relative POSIX paths and redact external host paths.
    report, _ = m5_report_sanitizer.sanitize_data(report, repo_root=REPO_ROOT)

    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if md_out is not None:
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(render_markdown(report), encoding="utf-8")

    return report


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Unified M5 V1.1 Combo Plugin DoD acceptance pipeline "
            "(.zplugin check -> v18 4-mode HUD audit -> C15/C30 RAW-only pre-capture ladder "
            "-> independent pixel decode -> JSON/Markdown matrix report)."
        )
    )
    parser.add_argument(
        "--zplugin",
        type=Path,
        default=None,
        help="optional path to .zplugin binary or .zplugin.json descriptor/manifest",
    )
    parser.add_argument(
        "--zplugin-base",
        type=Path,
        default=None,
        help="optional stock base image (required only when --zplugin is a binary v6 .zplugin)",
    )
    parser.add_argument(
        "--v18-live-json",
        type=Path,
        default=None,
        help="existing live v18 four-mode HUD audit JSON report to ingest for Stage 2",
    )
    parser.add_argument(
        "--stock-modes-json",
        type=Path,
        default=None,
        help="stock 4-mode HUD manifest JSON (view15..view18) for Stage 2 ROI diff",
    )
    parser.add_argument(
        "--patched-modes-json",
        type=Path,
        default=None,
        help="patched v18 4-mode HUD manifest JSON (view15..view18) for Stage 2 audit",
    )
    parser.add_argument(
        "--roi",
        type=m5_hud_audit.parse_roi,
        default=DEFAULT_BATTERY_ROI,
        metavar="X,Y,W,H",
        help=(
            "battery HUD ROI for Stage 2 stock vs patched diff "
            f"(default: {DEFAULT_BATTERY_ROI.x},{DEFAULT_BATTERY_ROI.y},"
            f"{DEFAULT_BATTERY_ROI.w},{DEFAULT_BATTERY_ROI.h})"
        ),
    )
    parser.add_argument(
        "--qmp-socket",
        type=str,
        default=None,
        help="QMP Unix socket or tcp:HOST:PORT for live pre-capture runs",
    )
    parser.add_argument(
        "--sd-image",
        type=Path,
        default=None,
        help="virtual SD card image path (raw FAT32 or qcow2) or exported directory for Stage 3 pre-capture",
    )
    parser.add_argument(
        "--scenario-sd-map",
        type=str,
        default=None,
        help="per-scenario SD image or exported directory mapping as JSON file, inline JSON, or comma-separated k=v pairs",
    )
    parser.add_argument(
        "--scenarios",
        type=str,
        default=",".join(DEFAULT_SCENARIOS),
        help=f"comma-separated pre-capture scenarios (default: {','.join(DEFAULT_SCENARIOS)})",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"output working directory (default: {DEFAULT_OUT_DIR.as_posix()}/)",
    )
    parser.add_argument(
        "--decoder-cmd",
        type=str,
        default=None,
        help="external NEF pixel decoder command template with {input} and {output}",
    )
    parser.add_argument(
        "--require-pixel-decode",
        action="store_true",
        help="strict mode: fail Stage 4 if no independent NEF pixel decoder is available or any NEF fails decode",
    )
    parser.add_argument(
        "--nef-decoder-exe",
        type=Path,
        default=None,
        help="external 14-bit HE NEF decoder executable (INPUT.NEF OUTPUT.u16le) passed to m5_plugin_audit",
    )
    parser.add_argument(
        "--require-nef-pixels",
        action="store_true",
        help="require decoded non-uniform 14-bit RAW pixels per NEF in Stage 3 m5_plugin_audit",
    )
    parser.add_argument(
        "--timing-json",
        "--timing-audit-json",
        dest="timing_json",
        type=Path,
        default=None,
        help="optional m5_precapture_timing_audit.py JSON report (supports passed/violations/schema_version)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run full synthetic simulation across v18 HUD and pre-capture ladder without external binaries",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="write structured JSON verification report to path (prints to stdout when omitted)",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="write evidence-grade Markdown matrix report to path",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        scenarios = parse_scenarios(args.scenarios)
        scenario_sd_images = parse_scenario_sd_map(args.scenario_sd_map) or None
    except ValueError as exc:
        print(f"m5_v11_full_verify: {exc}", file=sys.stderr)
        return 1

    report = run_full_verify(
        zplugin=args.zplugin,
        zplugin_base=args.zplugin_base,
        v18_live_json=args.v18_live_json,
        stock_modes_json=args.stock_modes_json,
        patched_modes_json=args.patched_modes_json,
        qmp_socket=args.qmp_socket,
        sd_image=args.sd_image,
        scenario_sd_images=scenario_sd_images,
        scenarios=scenarios,
        out_dir=args.out_dir,
        decoder_cmd=args.decoder_cmd,
        require_pixel_decode=args.require_pixel_decode,
        nef_decoder_exe=args.nef_decoder_exe,
        require_nef_pixels=args.require_nef_pixels,
        timing_json=args.timing_json,
        dry_run=args.dry_run,
        roi=args.roi,
        json_out=args.json_out,
        md_out=args.md_out,
    )

    if args.json_out is None:
        print(json.dumps(report, indent=2))

    return 0 if report["M5_DOD_PASS"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
