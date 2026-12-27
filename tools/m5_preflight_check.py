#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5 V1.1 Combo Plugin Pre-Flight Validator & Execution Plan Generator.

Zero-side-effect pure-Python pre-flight checker run before live WSL QEMU
execution of M5 V1.1 (v18 4-mode battery HUD + C15/C30 RAW-only pre-capture):

1. Audits all 6 M5 tool scripts under ``tools/`` for presence, valid Python
   syntax, executable ``main`` entry point, and required CLI parameter contracts.
2. When ``--stock-eg`` and ``--patched-eg`` are supplied, validates equal length
   (default ``80,017,781`` B from ``config/firmware-c103.json`` or ``--expected-eg-size``),
   non-zero payloads, and computes differing byte count and contiguous offset
   ranges without ever printing or emitting raw firmware bytes.
3. Generates the complete 6-scenario (``1+1``, ``3+1``, ``15+3``, ``cancel``,
   ``early-full``, ``wrap``) + v18 4-mode battery HUD execution checklist in
   structured JSON and Markdown formats.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import json
from pathlib import Path
import re
from stat import S_ISREG
import sys
from typing import Any, Sequence


SCHEMA_VERSION = "z502-c103-m5-preflight/1"
DEFAULT_EG_SIZE = 80_017_781
CHUNK_SIZE = 1024 * 1024
REPO_ROOT = Path(__file__).resolve().parent.parent

PRIVATE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\s\"'`]+", re.IGNORECASE),
    re.compile(r"[A-Za-z]:[\\/]+qwen3\.8[\\/]+[^\s\"'`]+", re.IGNORECASE),
    re.compile(r"/home/[^\s\"'`]+", re.IGNORECASE),
    re.compile(r"/mnt/[a-z]/[^\s\"'`]+", re.IGNORECASE),
)


@dataclass(frozen=True)
class ToolContract:
    rel_path: str
    role: str
    required_flags: tuple[str, ...]
    optional_flags: tuple[str, ...]
    emits_json: bool
    verdict_key: str | None


TOOL_CONTRACTS: tuple[ToolContract, ...] = (
    ToolContract(
        rel_path="tools/m5_v11_full_verify.py",
        role="Unified 5-stage M5 V1.1 DoD verification pipeline",
        required_flags=(
            "--scenarios",
            "--qmp-socket",
            "--sd-image",
            "--v18-live-json",
            "--dry-run",
            "--json-out",
            "--md-out",
        ),
        optional_flags=("--zplugin", "--zplugin-base", "--roi", "--decoder-cmd", "--require-pixel-decode"),
        emits_json=True,
        verdict_key="M5_DOD_PASS",
    ),
    ToolContract(
        rel_path="tools/m5_precapture_runner.py",
        role="Single-scenario C15/C30 QMP pre-capture runner & SD exporter",
        required_flags=(
            "--scenario",
            "--qmp-socket",
            "--sd-image",
            "--dry-run",
            "--json-out",
            "--md-out",
        ),
        optional_flags=("--expected-nef", "--expected-geometry", "--half-hold-s", "--full-hold-s", "--post-wait-s"),
        emits_json=True,
        verdict_key="pass",
    ),
    ToolContract(
        rel_path="tools/m5_plugin_audit.py",
        role="Offline SD/directory RAW-only NEF container & dedup auditor",
        required_flags=(
            "--input",
            "--scenario",
            "--expected-nef",
            "--json-out",
            "--md-out",
        ),
        optional_flags=("--expected-geometry", "--nef-decoder", "--nef-decoder-exe", "--require-nef-pixels"),
        emits_json=True,
        verdict_key="pass",
    ),
    ToolContract(
        rel_path="tools/m5_precapture_timing_audit.py",
        role="Virtual-clock (virtual_ns) pre-capture timing & buffer-lifetime auditor",
        required_flags=(
            "--trace",
            "--scenario",
            "--json-out",
            "--md-out",
        ),
        optional_flags=(),
        emits_json=True,
        verdict_key="passed",
    ),
    ToolContract(
        rel_path="tools/m5_regression_matrix.py",
        role="M4/M5 DoD gate aggregator & privacy leak scanner",
        required_flags=(
            "--m4-json",
            "--hud-json",
            "--v11-json",
            "--json-out",
            "--md-out",
            "--allow-partial",
        ),
        optional_flags=("--hud-diff-json",),
        emits_json=True,
        verdict_key="pass",
    ),
    ToolContract(
        rel_path="tools/eg_patch_check.py",
        role="External C1.03 EG image size/non-zero/digest validator",
        required_flags=("--eg-patch",),
        optional_flags=(),
        emits_json=False,
        verdict_key=None,
    ),
)


PRECAPTURE_SCENARIO_PLAN: tuple[dict[str, Any], ...] = (
    {
        "scenario": "1+1",
        "trigger_sequence": "half-press (>=1 buffered frame) -> full-press (1 post frame) -> release",
        "expected_nef": 2,
        "min_nef": 2,
        "max_jpg": 0,
        "acceptance_gate": "Minimal closed loop: 2 valid 5600x3728 14-bit NEFs, 0 JPG, contiguous seq, unique SHA-256",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario 1+1 --qmp-socket <qmp> --sd-image <sd> --json-out runs/1plus1.json --md-out runs/1plus1.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario 1+1 --json-out runs/audit-1plus1.json",
    },
    {
        "scenario": "3+1",
        "trigger_sequence": "half-press (>=3 buffered frames) -> full-press (1 post frame) -> release",
        "expected_nef": 4,
        "min_nef": 4,
        "max_jpg": 0,
        "acceptance_gate": "Shallow ladder: 4 valid NEFs, 0 JPG, contiguous seq, unique SHA-256",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario 3+1 --qmp-socket <qmp> --sd-image <sd> --json-out runs/3plus1.json --md-out runs/3plus1.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario 3+1 --json-out runs/audit-3plus1.json",
    },
    {
        "scenario": "15+3",
        "trigger_sequence": "C15 1s pre-capture (15 buffered frames) -> full-press (3 post frames) -> release",
        "expected_nef": 18,
        "min_nef": 18,
        "max_jpg": 0,
        "acceptance_gate": "Full 1s ladder: 18 valid NEFs, 0 JPG, contiguous seq, 18 distinct SHA-256",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario 15+3 --qmp-socket <qmp> --sd-image <sd> --json-out runs/15plus3.json --md-out runs/15plus3.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario 15+3 --json-out runs/audit-15plus3.json",
    },
    {
        "scenario": "cancel",
        "trigger_sequence": "half-press into pre-capture -> release without full-press",
        "expected_nef": 0,
        "min_nef": 0,
        "max_jpg": 0,
        "acceptance_gate": "Zero media written (0 NEF, 0 JPG); single a2_release via RING_FREE with no Pool 0x3E leak",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario cancel --qmp-socket <qmp> --sd-image <sd> --json-out runs/cancel.json --md-out runs/cancel.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario cancel --json-out runs/audit-cancel.json",
    },
    {
        "scenario": "early-full",
        "trigger_sequence": "short half-press before ring fills -> immediate full-press -> release",
        "expected_nef": None,
        "min_nef": 1,
        "max_jpg": 0,
        "acceptance_gate": ">=1 valid NEF, 0 JPG; only buffered + post frames saved, contiguous seq, unique SHA-256",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario early-full --qmp-socket <qmp> --sd-image <sd> --json-out runs/early-full.json --md-out runs/early-full.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario early-full --json-out runs/audit-early-full.json",
    },
    {
        "scenario": "wrap",
        "trigger_sequence": "extended half-press beyond ring depth -> full-press -> release",
        "expected_nef": None,
        "min_nef": 2,
        "max_jpg": 0,
        "acceptance_gate": ">=2 valid NEF, 0 JPG; oldest frames cleanly evicted, contiguous seq, unique SHA-256",
        "runner_cmd": "python3 tools/m5_precapture_runner.py --scenario wrap --qmp-socket <qmp> --sd-image <sd> --json-out runs/wrap.json --md-out runs/wrap.md",
        "audit_cmd": "python3 tools/m5_plugin_audit.py --input <sd_or_dir> --scenario wrap --json-out runs/audit-wrap.json",
    },
)


V18_HUD_MODES: tuple[dict[str, Any], ...] = (
    {
        "mode": "view15",
        "label": "Still LCD",
        "view_id": "0x15",
        "handler_va": "0x4042409c",
        "pack_record": "0x1f4a",
        "battery_bbox": [1134, 914, 1226, 954],
        "check": "In-place item[2] percentage (XX% / ---%), zero overlap with shots-remaining",
    },
    {
        "mode": "view16",
        "label": "Still EVF",
        "view_id": "0x16",
        "handler_va": "0x40424294",
        "pack_record": "0x1f4d",
        "battery_bbox": [802, 966, 894, 1006],
        "check": "EVF_ROOT (0x403ff880) mounts item[2] percentage cleanly",
    },
    {
        "mode": "view17",
        "label": "Video LCD",
        "view_id": "0x17",
        "handler_va": "0x40424498",
        "pack_record": "0x1f4d",
        "battery_bbox": [1134, 914, 1226, 954],
        "check": "In-place item[2] percentage, zero overlap with remaining recording time",
    },
    {
        "mode": "view18",
        "label": "Video EVF",
        "view_id": "0x18",
        "handler_va": "0x4042469c",
        "pack_record": "0x1f56",
        "battery_bbox": [802, 1114, 894, 1154],
        "check": "EVF_ROOT (0x403ff880) mounts item[2] percentage cleanly in video EVF",
    },
)


def _sanitize_text(text: str) -> str:
    sanitized = text
    for pattern in PRIVATE_PATH_PATTERNS:
        sanitized = pattern.sub("<private-path>", sanitized)
    return sanitized


def resolve_expected_eg_size(repo: Path, explicit_size: int | None = None) -> int:
    if explicit_size is not None:
        if explicit_size <= 0:
            raise ValueError("expected EG size must be positive")
        return explicit_size
    cfg_path = repo / "config" / "firmware-c103.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            size = data.get("fixed_modules", {}).get("eg", {}).get("size")
            if isinstance(size, int) and size > 0:
                return size
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    return DEFAULT_EG_SIZE


def _inspect_python_tool(path: Path, contract: ToolContract) -> dict[str, Any]:
    errors: list[str] = []
    exists = path.is_file()
    syntax_ok = False
    has_main = False
    has_main_guard = False
    discovered_flags: set[str] = set()

    if not exists:
        errors.append(f"missing required tool: {contract.rel_path}")
    else:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=contract.rel_path)
            syntax_ok = True
        except (OSError, UnicodeDecodeError, SyntaxError) as exc:
            errors.append(f"{contract.rel_path}: failed to parse Python source ({exc.__class__.__name__})")
            tree = None

        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "main":
                    has_main = True
                elif isinstance(node, ast.If):
                    test = node.test
                    if (
                        isinstance(test, ast.Compare)
                        and isinstance(test.left, ast.Name)
                        and test.left.id == "__name__"
                        and len(test.comparators) == 1
                        and isinstance(test.comparators[0], ast.Constant)
                        and test.comparators[0].value == "__main__"
                    ):
                        has_main_guard = True
                elif isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute) and func.attr == "add_argument":
                        for arg in node.args:
                            if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("--"):
                                discovered_flags.add(arg.value)

            if not has_main:
                errors.append(f"{contract.rel_path}: missing main() entry point")
            if not has_main_guard:
                errors.append(f"{contract.rel_path}: missing __name__ == '__main__' guard")

            missing_flags = [flag for flag in contract.required_flags if flag not in discovered_flags]
            if missing_flags:
                errors.append(
                    f"{contract.rel_path}: missing required CLI flag(s): {', '.join(missing_flags)}"
                )

    missing_required = [flag for flag in contract.required_flags if flag not in discovered_flags]
    return {
        "tool": contract.rel_path,
        "role": contract.role,
        "exists": exists,
        "syntax_ok": syntax_ok,
        "has_main": has_main,
        "has_main_guard": has_main_guard,
        "emits_json": contract.emits_json,
        "verdict_key": contract.verdict_key,
        "required_flags": list(contract.required_flags),
        "missing_flags": missing_required,
        "discovered_flag_count": len(discovered_flags),
        "pass": exists and syntax_ok and has_main and has_main_guard and not missing_required,
        "errors": errors,
    }


def audit_tools(repo: Path) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    for contract in TOOL_CONTRACTS:
        item = _inspect_python_tool(repo / contract.rel_path, contract)
        results.append(item)
        errors.extend(item["errors"])
    passed = all(item["pass"] for item in results)
    return {
        "pass": passed,
        "checked_count": len(results),
        "passed_count": sum(1 for item in results if item["pass"]),
        "tools": results,
        "errors": errors,
    }


def _stat_regular_file(path: Path, label: str) -> int:
    try:
        info = path.stat()
    except FileNotFoundError:
        raise ValueError(f"{label} file does not exist") from None
    except OSError:
        raise ValueError(f"{label} file could not be accessed") from None
    if not S_ISREG(info.st_mode):
        raise ValueError(f"{label} must be a regular file")
    return info.st_size


def compare_eg_images(
    stock_path: Path,
    patched_path: Path,
    *,
    expected_size: int = DEFAULT_EG_SIZE,
) -> dict[str, Any]:
    """Validate equal-length non-zero stock/patched EG images and compute diff spans.

    Never reads or emits raw firmware byte values into the returned report.
    """
    errors: list[str] = []
    stock_size: int | None = None
    patched_size: int | None = None

    try:
        stock_size = _stat_regular_file(stock_path, "stock EG")
    except ValueError as exc:
        errors.append(str(exc))

    try:
        patched_size = _stat_regular_file(patched_path, "patched EG")
    except ValueError as exc:
        errors.append(str(exc))

    if errors:
        return {
            "checked": True,
            "pass": False,
            "expected_size_bytes": expected_size,
            "stock_size_bytes": stock_size,
            "patched_size_bytes": patched_size,
            "stock_nonzero": False,
            "patched_nonzero": False,
            "diff_byte_count": 0,
            "diff_range_count": 0,
            "diff_ranges": [],
            "errors": errors,
        }

    assert stock_size is not None and patched_size is not None
    if stock_size != patched_size:
        errors.append(f"EG size mismatch: stock={stock_size:,} B vs patched={patched_size:,} B")
    if stock_size != expected_size:
        errors.append(f"stock EG size {stock_size:,} B != expected {expected_size:,} B")
    if patched_size != expected_size:
        errors.append(f"patched EG size {patched_size:,} B != expected {expected_size:,} B")

    if errors:
        return {
            "checked": True,
            "pass": False,
            "expected_size_bytes": expected_size,
            "stock_size_bytes": stock_size,
            "patched_size_bytes": patched_size,
            "stock_nonzero": False,
            "patched_nonzero": False,
            "diff_byte_count": 0,
            "diff_range_count": 0,
            "diff_ranges": [],
            "errors": errors,
        }

    stock_nonzero = False
    patched_nonzero = False
    diff_byte_count = 0
    diff_ranges: list[dict[str, Any]] = []
    active_start: int | None = None
    offset = 0

    try:
        with stock_path.open("rb") as f_stock, patched_path.open("rb") as f_patched:
            while offset < expected_size:
                to_read = min(CHUNK_SIZE, expected_size - offset)
                s_chunk = f_stock.read(to_read)
                p_chunk = f_patched.read(to_read)
                if len(s_chunk) != len(p_chunk) or not s_chunk:
                    errors.append("EG image size changed while reading")
                    break
                if not stock_nonzero and s_chunk.count(0) != len(s_chunk):
                    stock_nonzero = True
                if not patched_nonzero and p_chunk.count(0) != len(p_chunk):
                    patched_nonzero = True

                if s_chunk == p_chunk:
                    if active_start is not None:
                        diff_ranges.append(
                            {
                                "start_offset": active_start,
                                "end_offset": offset,
                                "start_hex": f"0x{active_start:08x}",
                                "end_hex": f"0x{offset:08x}",
                                "length": offset - active_start,
                            }
                        )
                        active_start = None
                else:
                    for idx, (sb, pb) in enumerate(zip(s_chunk, p_chunk)):
                        pos = offset + idx
                        if sb != pb:
                            diff_byte_count += 1
                            if active_start is None:
                                active_start = pos
                        elif active_start is not None:
                            diff_ranges.append(
                                {
                                    "start_offset": active_start,
                                    "end_offset": pos,
                                    "start_hex": f"0x{active_start:08x}",
                                    "end_hex": f"0x{pos:08x}",
                                    "length": pos - active_start,
                                }
                            )
                            active_start = None
                offset += len(s_chunk)

            if not errors and (offset != expected_size or f_stock.read(1) or f_patched.read(1)):
                errors.append("EG image size changed while reading")
    except OSError:
        errors.append("failed to read stock or patched EG image")

    if active_start is not None:
        diff_ranges.append(
            {
                "start_offset": active_start,
                "end_offset": offset,
                "start_hex": f"0x{active_start:08x}",
                "end_hex": f"0x{offset:08x}",
                "length": offset - active_start,
            }
        )

    if not errors:
        if not stock_nonzero:
            errors.append("stock EG image is all zero")
        if not patched_nonzero:
            errors.append("patched EG image is all zero")
        if diff_byte_count == 0:
            errors.append("patched EG image has 0 differing bytes compared to stock EG")

    return {
        "checked": True,
        "pass": not errors,
        "expected_size_bytes": expected_size,
        "stock_size_bytes": stock_size,
        "patched_size_bytes": patched_size,
        "stock_nonzero": stock_nonzero,
        "patched_nonzero": patched_nonzero,
        "diff_byte_count": diff_byte_count,
        "diff_range_count": len(diff_ranges),
        "diff_ranges": diff_ranges,
        "errors": errors,
    }


def build_execution_plan() -> dict[str, Any]:
    return {
        "v18_hud_modes": [dict(item) for item in V18_HUD_MODES],
        "precapture_scenarios": [dict(item) for item in PRECAPTURE_SCENARIO_PLAN],
        "pipeline_commands": [
            "python3 tools/eg_patch_check.py --eg-patch <patched_eg.bi>",
            "python3 tools/m5_v11_full_verify.py --v18-live-json <v18_hud.json> --qmp-socket <qmp> --sd-image <sd> --scenarios 1+1,3+1,15+3,cancel,early-full,wrap --json-out runs/m5-v11.json --md-out runs/m5-v11.md",
            "python3 tools/m5_precapture_timing_audit.py --trace <trace.json> --scenario 15+3 --json-out runs/timing-15plus3.json",
            "python3 tools/m5_regression_matrix.py --m4-json <m4.json> --hud-json <v18_hud.json> --v11-json runs/m5-v11.json --json-out runs/matrix.json --md-out runs/matrix.md",
        ],
    }


def run_preflight(
    *,
    repo: Path = REPO_ROOT,
    stock_eg: Path | None = None,
    patched_eg: Path | None = None,
    expected_eg_size: int | None = None,
    scenario_plan: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    repo_path = Path(repo)
    tool_audit = audit_tools(repo_path)
    errors: list[str] = list(tool_audit["errors"])

    resolved_size = resolve_expected_eg_size(repo_path, expected_eg_size)
    if stock_eg is None and patched_eg is None:
        eg_check: dict[str, Any] = {
            "checked": False,
            "skipped": True,
            "pass": True,
            "expected_size_bytes": resolved_size,
            "reason": "no --stock-eg / --patched-eg provided (dry-run / contract-only mode)"
            if dry_run
            else "optional --stock-eg / --patched-eg omitted",
            "diff_byte_count": 0,
            "diff_range_count": 0,
            "diff_ranges": [],
            "errors": [],
        }
    elif stock_eg is None or patched_eg is None:
        msg = "both --stock-eg and --patched-eg must be provided together"
        errors.append(msg)
        eg_check = {
            "checked": True,
            "skipped": False,
            "pass": False,
            "expected_size_bytes": resolved_size,
            "diff_byte_count": 0,
            "diff_range_count": 0,
            "diff_ranges": [],
            "errors": [msg],
        }
    else:
        eg_check = compare_eg_images(stock_eg, patched_eg, expected_size=resolved_size)
        eg_check["skipped"] = False
        errors.extend(eg_check["errors"])

    plan = build_execution_plan()
    overall_pass = bool(tool_audit["pass"] and eg_check["pass"] and not errors)

    return {
        "schema": SCHEMA_VERSION,
        "verdict": "PREFLIGHT_PASS" if overall_pass else "PREFLIGHT_FAIL",
        "pass": overall_pass,
        "dry_run": dry_run,
        "scenario_plan_requested": scenario_plan,
        "tool_audit": tool_audit,
        "eg_patch_diff": eg_check,
        "execution_plan": plan,
        "errors": [_sanitize_text(e) for e in errors],
    }


def render_markdown(report: dict[str, Any]) -> str:
    verdict = str(report.get("verdict", "PREFLIGHT_FAIL"))
    tool_audit = report.get("tool_audit") or {}
    eg_diff = report.get("eg_patch_diff") or {}
    plan = report.get("execution_plan") or {}
    errors = report.get("errors") or []

    lines: list[str] = [
        "# M5 V1.1 Pre-Flight Check & Execution Plan",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Mode**: `{'dry-run' if report.get('dry_run') else 'standard'}`",
        f"- **Tools Passed**: `{tool_audit.get('passed_count', 0)}/{tool_audit.get('checked_count', 0)}`",
        f"- **EG Patch Diff**: `{'SKIPPED' if eg_diff.get('skipped') else ('PASS' if eg_diff.get('pass') else 'FAIL')}`",
        "",
        "## 1. M5 Tool Contract Audit",
        "",
        "| Tool | Exists | Entry | Missing Flags | Status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in tool_audit.get("tools") or []:
        missing = ", ".join(item.get("missing_flags") or []) or "-"
        entry_ok = bool(item.get("has_main") and item.get("has_main_guard"))
        lines.append(
            f"| `{item.get('tool')}` | `{str(bool(item.get('exists'))).lower()}` | "
            f"`{str(entry_ok).lower()}` | `{missing}` | **{'PASS' if item.get('pass') else 'FAIL'}** |"
        )

    lines.extend(["", "## 2. EG Patch Image Diff Summary", ""])
    if eg_diff.get("skipped"):
        lines.append(f"- Skipped: {eg_diff.get('reason', 'not provided')}")
    else:
        lines.append(
            f"- Expected size: `{eg_diff.get('expected_size_bytes', DEFAULT_EG_SIZE):,}` B | "
            f"Diff bytes: `{eg_diff.get('diff_byte_count', 0)}` | "
            f"Diff ranges: `{eg_diff.get('diff_range_count', 0)}`"
        )
        diff_ranges = eg_diff.get("diff_ranges") or []
        if diff_ranges:
            lines.extend(["", "| # | Start Offset | End Offset | Length (B) |", "| ---: | --- | --- | ---: |"])
            for idx, span in enumerate(diff_ranges, start=1):
                lines.append(
                    f"| {idx} | `{span['start_hex']}` | `{span['end_hex']}` | {span['length']} |"
                )

    lines.extend(
        [
            "",
            "## 3. v18 4-Mode Battery HUD Checklist",
            "",
            "| Mode | View ID | Handler VA | Pack Record | Battery BBox |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for hud in plan.get("v18_hud_modes") or []:
        bbox = ",".join(str(v) for v in hud.get("battery_bbox") or [])
        lines.append(
            f"| `{hud['mode']}` ({hud['label']}) | `{hud['view_id']}` | `{hud['handler_va']}` | "
            f"`{hud['pack_record']}` | `({bbox})` |"
        )

    lines.extend(
        [
            "",
            "## 4. C15/C30 RAW-Only 6-Scenario Execution Plan",
            "",
            "| Scenario | Expected NEF | Max JPG | Acceptance Gate |",
            "| --- | --- | ---: | --- |",
        ]
    )
    for sc in plan.get("precapture_scenarios") or []:
        nef_str = f"== {sc['expected_nef']}" if sc["expected_nef"] is not None else f">= {sc['min_nef']}"
        lines.append(
            f"| `{sc['scenario']}` | `{nef_str}` | {sc['max_jpg']} | {sc['acceptance_gate']} |"
        )

    lines.extend(["", "## 5. Diagnostics", ""])
    if not errors:
        lines.append("All pre-flight checks passed.")
    else:
        for err in errors:
            lines.append(f"- {_sanitize_text(str(err))}")

    return "\n".join(lines).rstrip() + "\n"


def _positive_int(raw: str) -> int:
    try:
        value = int(raw, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer: {raw!r}") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return value


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="m5_preflight_check.py",
        description="Pre-flight contract validator, EG patch diff checker, and M5 V1.1 execution plan generator.",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=REPO_ROOT,
        help="Repository root directory containing tools/ and config/ (default: auto-detected repo root)",
    )
    parser.add_argument(
        "--stock-eg",
        type=Path,
        default=None,
        help="Optional path to stock C1.03 EG image for equal-length diff verification",
    )
    parser.add_argument(
        "--patched-eg",
        type=Path,
        default=None,
        help="Optional path to patched V1.1 EG image for equal-length diff verification",
    )
    parser.add_argument(
        "--expected-eg-size",
        type=_positive_int,
        default=None,
        help=f"Optional expected EG image length in bytes (default: config/firmware-c103.json or {DEFAULT_EG_SIZE})",
    )
    parser.add_argument(
        "--scenario-plan",
        action="store_true",
        help="Include/highlight the full 6-scenario + v18 4-mode HUD execution checklist",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run zero-side-effect contract check and execution plan generation without live binaries",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Write structured JSON preflight report to path (prints JSON to stdout when omitted)",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Write structured Markdown preflight report to path",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        report = run_preflight(
            repo=args.repo,
            stock_eg=args.stock_eg,
            patched_eg=args.patched_eg,
            expected_eg_size=args.expected_eg_size,
            scenario_plan=args.scenario_plan,
            dry_run=args.dry_run,
        )
    except ValueError as exc:
        print(f"m5_preflight_check: {exc}", file=sys.stderr)
        return 1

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
        print(f"m5_preflight_check: {exc}", file=sys.stderr)
        return 1

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
