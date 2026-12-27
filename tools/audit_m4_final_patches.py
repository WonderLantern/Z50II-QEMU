#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Static hygiene and completeness auditor for Z50II C1.03 M4-final QEMU patches."""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "z502-c103-m4-final-patch-audit/1"

DEBUG_MARKERS: tuple[str, ...] = (
    "Z502_HE_FAIL",
    "Z502_151_REJECT",
    "Z502_151_CTRL_REJECT",
    "ZF_SD_G12",
    "DEBUG_TMP",
    "TODO_REMOVE",
)

DEBUG_MARKER_RE = re.compile(
    r"\b(" + "|".join(re.escape(tok) for tok in DEBUG_MARKERS) + r")\b"
)
GUEST_WRITES_RE = re.compile(r"\bguest_writes\b", re.IGNORECASE)

PRIVATE_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("windows_drive_path", re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/](?:[^\s\"'<>|]+)")),
    ("unix_home_path", re.compile(r"(?<![A-Za-z0-9_])/(?:home|Users|root)/[A-Za-z0-9._-]+")),
    ("wsl_mount_path", re.compile(r"(?<![A-Za-z0-9_])/mnt/[a-z]/[^\s\"']+")),
)

SENSORIF_PC_HEX = "0x40c07cb4"
SENSORIF_PC_GATE_RE = re.compile(
    r"(?:cpu->env\.pc|pc)\s*(?:==|!=)\s*0x40c07cb4(?:ULL|UL|LL|U|L)?\b",
    re.IGNORECASE,
)

# Matches hex literals with optional C integer suffixes.
HEX_LIT = r"0x[0-9a-fA-F]+(?:ULL|UL|LL|U|L)?"
INT_LIT = r"(?:0x[0-9a-fA-F]+|\d+)(?:ULL|UL|LL|U|L)?"

NAMED_WINDOW_RE = re.compile(
    r"\.(?:bus_start|bus_addr|start|base)\s*=\s*(?P<start>"
    + INT_LIT
    + r")\b.*?\.(?:size|len|length)\s*=\s*(?P<size>"
    + INT_LIT
    + r")\b",
    re.IGNORECASE,
)
NAMED_WINDOW_REV_RE = re.compile(
    r"\.(?:size|len|length)\s*=\s*(?P<size>"
    + INT_LIT
    + r")\b.*?\.(?:bus_start|bus_addr|start|base)\s*=\s*(?P<start>"
    + INT_LIT
    + r")\b",
    re.IGNORECASE,
)
POSITIONAL_WINDOW_RE = re.compile(
    r"\{\s*(?P<start>"
    + HEX_LIT
    + r")\s*,\s*(?P<size>"
    + HEX_LIT
    + r")\s*(?:,|\})",
    re.IGNORECASE,
)

GROUP12_HINT_RE = re.compile(
    r"(?:group\s*12|group_?12|noc_?g12|g12_win|Z63_BUFFER_EXT|noc_window)",
    re.IGNORECASE,
)

RAMDMP_WINDOW_ENTRY_RE = re.compile(
    r"\{\s*0x[0-9a-fA-F]+(?:ULL|UL|LL|U|L)?\s*,\s*0x[0-9a-fA-F]+(?:ULL|UL|LL|U|L)?",
    re.IGNORECASE,
)


def _parse_c_int(token: str) -> int:
    clean = re.sub(r"[uUlL]+$", "", token.strip())
    return int(clean, 0)


def _iter_active_lines(path: Path) -> list[tuple[int, str]]:
    """Return (1-based line_no, text) skipping removed ('-') lines in unified diffs."""
    text = path.read_text(encoding="utf-8", errors="replace")
    is_patch = path.suffix == ".patch"
    out: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if is_patch and line.startswith("-") and not line.startswith("---"):
            continue
        out.append((lineno, line))
    return out


def collect_target_files(repo: Path) -> list[Path]:
    """Collect qemu/z502-*.patch, qemu/hw/arm/nikon-z502-*.h, and nikon-he-* files."""
    files: list[Path] = []
    qemu_dir = repo / "qemu"
    if qemu_dir.is_dir():
        files.extend(sorted(qemu_dir.glob("z502-*.patch")))
    arm_dir = qemu_dir / "hw" / "arm"
    if arm_dir.is_dir():
        files.extend(sorted(arm_dir.glob("nikon-z502-*.h")))
        files.extend(
            sorted(p for p in arm_dir.glob("nikon-he-*") if p.is_file())
        )
    return files


def _rel(path: Path, repo: Path) -> str:
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.as_posix()


def check_debug_markers(repo: Path, files: list[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for path in files:
        for lineno, line in _iter_active_lines(path):
            for m in DEBUG_MARKER_RE.finditer(line):
                findings.append(
                    {
                        "file": _rel(path, repo),
                        "line": lineno,
                        "marker": m.group(1),
                        "snippet": line.strip()[:160],
                    }
                )
    return {
        "id": "debug_markers",
        "status": "fail" if findings else "pass",
        "message": (
            f"Found {len(findings)} temporary debug marker(s)"
            if findings
            else "No temporary debug markers found"
        ),
        "findings": findings,
    }


def check_guest_writes(repo: Path, files: list[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for path in files:
        for lineno, line in _iter_active_lines(path):
            if GUEST_WRITES_RE.search(line):
                findings.append(
                    {
                        "file": _rel(path, repo),
                        "line": lineno,
                        "snippet": line.strip()[:160],
                    }
                )
    return {
        "id": "guest_writes",
        "status": "fail" if findings else "pass",
        "message": (
            f"Found {len(findings)} forbidden guest_writes reference(s)"
            if findings
            else "No guest_writes references found"
        ),
        "findings": findings,
    }


def check_private_paths(repo: Path, files: list[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for path in files:
        for lineno, line in _iter_active_lines(path):
            for kind, pattern in PRIVATE_PATH_PATTERNS:
                for m in pattern.finditer(line):
                    findings.append(
                        {
                            "file": _rel(path, repo),
                            "line": lineno,
                            "kind": kind,
                            "match": m.group(0),
                            "snippet": line.strip()[:160],
                        }
                    )
    return {
        "id": "private_paths",
        "status": "fail" if findings else "pass",
        "message": (
            f"Found {len(findings)} private absolute path(s)"
            if findings
            else "No private absolute paths found"
        ),
        "findings": findings,
    }


def _extract_build_py_patches(build_py: Path) -> list[str]:
    """Extract patch filenames declared in PATCHES inside tools/build.py."""
    source = build_py.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source, filename=str(build_py))
    declared: list[str] = []

    def _visit_value(node: ast.AST) -> None:
        if isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                _visit_value(elt)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
                declared.append(node.right.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value.endswith(".patch"):
                declared.append(Path(node.value).name)

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "PATCHES":
                    _visit_value(stmt.value)
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id == "PATCHES" and stmt.value:
                _visit_value(stmt.value)
    return declared


def check_build_manifest(repo: Path) -> dict[str, Any]:
    build_py = repo / "tools" / "build.py"
    qemu_dir = repo / "qemu"
    if not build_py.is_file():
        return {
            "id": "build_manifest",
            "status": "fail",
            "message": "tools/build.py not found",
            "findings": [{"error": "missing tools/build.py"}],
        }

    try:
        declared_all = _extract_build_py_patches(build_py)
    except SyntaxError as exc:
        return {
            "id": "build_manifest",
            "status": "fail",
            "message": f"Failed to parse tools/build.py: {exc}",
            "findings": [{"error": str(exc)}],
        }

    declared_z502 = [p for p in declared_all if p.startswith("z502-") and p.endswith(".patch")]
    seen: set[str] = set()
    duplicates: list[str] = []
    missing: list[str] = []

    for name in declared_z502:
        if name in seen:
            duplicates.append(name)
        seen.add(name)
        if not (qemu_dir / name).is_file():
            missing.append(name)

    disk_z502 = sorted(p.name for p in qemu_dir.glob("z502-*.patch")) if qemu_dir.is_dir() else []
    unlisted = [name for name in disk_z502 if name not in seen]

    findings: list[dict[str, Any]] = []
    for name in missing:
        findings.append({"kind": "missing_patch", "patch": name})
    for name in duplicates:
        findings.append({"kind": "duplicate_patch", "patch": name})
    for name in unlisted:
        findings.append({"kind": "unlisted_patch", "patch": name})

    if missing or duplicates or not declared_z502:
        status = "fail"
        parts = []
        if not declared_z502:
            parts.append("no z502-*.patch entries declared in PATCHES")
        if missing:
            parts.append(f"missing={missing}")
        if duplicates:
            parts.append(f"duplicates={duplicates}")
        message = "build.py PATCHES integrity failure: " + "; ".join(parts)
    elif unlisted:
        status = "warn"
        message = f"Unlisted z502-*.patch file(s) on disk: {unlisted}"
    else:
        status = "pass"
        message = f"All {len(declared_z502)} z502-*.patch entries exist with no duplicates"

    return {
        "id": "build_manifest",
        "status": status,
        "message": message,
        "declared_z502_count": len(declared_z502),
        "disk_z502_count": len(disk_z502),
        "findings": findings,
    }


def _expected_5level_sig_bytes(width: int) -> tuple[int, int, int]:
    """Compute (base_sig_bytes, bits_5level, need_sig_bytes) for a given Bayer width."""
    cols = width // 2
    g = (cols + 7) // 8
    n = (g + 1) // 2
    l = (n + 1) // 2
    ng = ((l + 3) // 4, (n - l + 3) // 4, (g + 7) // 8, (g + 3) // 4, (g + 1) // 2, g)
    bits_5l = sum((x + 7) // 8 for x in ng)
    need = (bits_5l + 7) // 8
    base = (cols + 255) // 256
    return base, bits_5l, need


def check_he_sig_bytes(repo: Path) -> dict[str, Any]:
    inc_path = repo / "qemu" / "hw" / "arm" / "nikon-he-forward.inc"
    base_5600, bits_5600, need_5600 = _expected_5level_sig_bytes(5600)

    if not inc_path.is_file():
        return {
            "id": "he_sig_bytes",
            "status": "warn",
            "message": "qemu/hw/arm/nikon-he-forward.inc not present (skipped unless --strict)",
            "w5600_expected": {
                "base_sig_bytes": base_5600,
                "bits_5level": bits_5600,
                "need_sig_bytes": need_5600,
            },
            "findings": [{"kind": "missing_file", "file": "qemu/hw/arm/nikon-he-forward.inc"}],
        }

    text = inc_path.read_text(encoding="utf-8", errors="replace")
    has_sig_bytes = bool(re.search(r"\bsig_bytes\b", text))
    # Locate encode_precinct body or region around sig_bytes
    precinct_idx = text.find("encode_precinct")
    region = text[precinct_idx:] if precinct_idx >= 0 else text

    has_group_counts_call = bool(re.search(r"group_counts\s*\(\s*w\s*/\s*2\s*\)", region))
    has_6band_sum = bool(
        re.search(r"for\s*\([^)]*<\s*6\b", region)
        and re.search(r"\(\s*ng\s*\[\s*\w+\s*\]\s*\+\s*7\s*\)\s*/\s*8", region)
    )
    has_ceil_update = bool(
        re.search(r"\+\s*7\s*\)\s*/\s*8", region)
        and (
            re.search(r"if\s*\(\s*\w+\s*>\s*sig_bytes\s*\)\s*sig_bytes\s*=", region)
            or re.search(r"sig_bytes\s*=\s*std::max\s*\(", region)
        )
    )

    if has_sig_bytes and has_group_counts_call and has_6band_sum and has_ceil_update:
        return {
            "id": "he_sig_bytes",
            "status": "pass",
            "message": (
                f"nikon-he-forward.inc contains 5-level sig_bytes fix "
                f"(w=5600: {bits_5600} bits -> {need_5600} bytes vs base {base_5600})"
            ),
            "w5600_expected": {
                "base_sig_bytes": base_5600,
                "bits_5level": bits_5600,
                "need_sig_bytes": need_5600,
            },
            "findings": [],
        }

    missing_parts: list[str] = []
    if not has_sig_bytes:
        missing_parts.append("sig_bytes variable")
    if not has_group_counts_call:
        missing_parts.append("group_counts(w/2) call in encode_precinct")
    if not has_6band_sum:
        missing_parts.append("6-subband (ng[j]+7)/8 summation loop")
    if not has_ceil_update:
        missing_parts.append("sig_bytes max/clamp update")

    return {
        "id": "he_sig_bytes",
        "status": "fail",
        "message": "nikon-he-forward.inc missing 5-level sig_bytes fix: " + ", ".join(missing_parts),
        "w5600_expected": {
            "base_sig_bytes": base_5600,
            "bits_5level": bits_5600,
            "need_sig_bytes": need_5600,
        },
        "findings": [
            {
                "file": _rel(inc_path, repo),
                "missing": missing_parts,
            }
        ],
    }


def check_sd_noc_group12(repo: Path) -> dict[str, Any]:
    patch_path = repo / "qemu" / "z502-sd.patch"
    if not patch_path.is_file():
        return {
            "id": "sd_noc_group12",
            "status": "fail",
            "message": "qemu/z502-sd.patch not found",
            "findings": [{"kind": "missing_file", "file": "qemu/z502-sd.patch"}],
        }

    active_lines = _iter_active_lines(patch_path)
    full_active = "\n".join(line for _, line in active_lines)
    has_group12 = bool(GROUP12_HINT_RE.search(full_active))

    if not has_group12:
        return {
            "id": "sd_noc_group12",
            "status": "warn",
            "message": "No NoC group 12 window table found in qemu/z502-sd.patch (pending cache sync)",
            "windows_checked": 0,
            "findings": [
                {
                    "kind": "pending_sync",
                    "file": _rel(patch_path, repo),
                    "detail": "group 12 8-pair R/W NoC window table not yet present in patch",
                }
            ],
        }

    windows: list[dict[str, Any]] = []
    wrap_findings: list[dict[str, Any]] = []

    for lineno, line in active_lines:
        # Skip diff headers
        if line.startswith(("diff ", "---", "+++", "@@")):
            continue
        m = NAMED_WINDOW_RE.search(line) or NAMED_WINDOW_REV_RE.search(line)
        if not m:
            m = POSITIONAL_WINDOW_RE.search(line)
        if not m:
            continue

        start = _parse_c_int(m.group("start"))
        size = _parse_c_int(m.group("size"))
        end = start + size
        entry = {
            "file": _rel(patch_path, repo),
            "line": lineno,
            "bus_start": hex(start),
            "size": hex(size),
            "bus_end": hex(end),
        }
        windows.append(entry)

        if size == 0:
            wrap_findings.append({**entry, "error": "zero-sized NoC window"})
        elif start < (1 << 32) and end > (1 << 32):
            wrap_findings.append(
                {
                    **entry,
                    "error": f"32-bit wrap-around: {hex(start)} + {hex(size)} = {hex(end)} > 0x100000000",
                }
            )

    if wrap_findings:
        return {
            "id": "sd_noc_group12",
            "status": "fail",
            "message": f"Detected {len(wrap_findings)} NoC group 12 window 32-bit wrap-around/invalid error(s)",
            "windows_checked": len(windows),
            "findings": wrap_findings,
        }

    if not windows:
        return {
            "id": "sd_noc_group12",
            "status": "warn",
            "message": "Group 12 marker present in qemu/z502-sd.patch, but no parseable window entries found",
            "windows_checked": 0,
            "findings": [{"kind": "no_windows_parsed", "file": _rel(patch_path, repo)}],
        }

    return {
        "id": "sd_noc_group12",
        "status": "pass",
        "message": f"Verified {len(windows)} NoC group 12 window(s) with zero 32-bit wrap-around",
        "windows_checked": len(windows),
        "findings": [],
    }


def check_sensorif_pc_gate(repo: Path) -> dict[str, Any]:
    patch_path = repo / "qemu" / "z502-sensorif-dump.patch"
    if not patch_path.is_file():
        return {
            "id": "sensorif_pc_gate",
            "status": "fail",
            "message": "qemu/z502-sensorif-dump.patch not found",
            "findings": [{"kind": "missing_file", "file": "qemu/z502-sensorif-dump.patch"}],
        }

    active_lines = _iter_active_lines(patch_path)
    pc_gate_lines: list[int] = []
    ramdmp_table_entries = 0

    for lineno, line in active_lines:
        if line.startswith(("diff ", "---", "+++", "@@")):
            continue
        if SENSORIF_PC_GATE_RE.search(line):
            pc_gate_lines.append(lineno)
        if RAMDMP_WINDOW_ENTRY_RE.search(line):
            ramdmp_table_entries += 1

    if not pc_gate_lines:
        return {
            "id": "sensorif_pc_gate",
            "status": "fail",
            "message": f"Missing strict {SENSORIF_PC_HEX} PC gate in qemu/z502-sensorif-dump.patch",
            "ramdmp_windows_found": ramdmp_table_entries,
            "findings": [
                {
                    "kind": "missing_pc_gate",
                    "file": _rel(patch_path, repo),
                    "expected_pc": SENSORIF_PC_HEX,
                }
            ],
        }

    # If the patch only gates Z63_SENSORIF_BASE (1 window) and has < 11 EXPEED 7 RAMDMP windows,
    # flag as warn (pending cache sync) so default mode passes PC gate while --strict enforces 11 windows.
    has_single_sensorif_only = ramdmp_table_entries < 11
    if has_single_sensorif_only:
        windows_count = max(1, ramdmp_table_entries)
        return {
            "id": "sensorif_pc_gate",
            "status": "warn",
            "message": (
                f"PC {SENSORIF_PC_HEX} gate present (line {pc_gate_lines[0]}), "
                f"but only {windows_count}/11 EXPEED 7 RAMDMP windows synced in patch"
            ),
            "pc_gate_lines": pc_gate_lines,
            "ramdmp_windows_found": windows_count,
            "findings": [
                {
                    "kind": "pending_sync",
                    "file": _rel(patch_path, repo),
                    "detail": f"expected 11 EXPEED 7 RAMDMP windows, found {windows_count}",
                }
            ],
        }

    return {
        "id": "sensorif_pc_gate",
        "status": "pass",
        "message": (
            f"Verified strict {SENSORIF_PC_HEX} PC gate (line {pc_gate_lines[0]}) "
            f"and {ramdmp_table_entries} EXPEED 7 RAMDMP windows"
        ),
        "pc_gate_lines": pc_gate_lines,
        "ramdmp_windows_found": ramdmp_table_entries,
        "findings": [],
    }


def audit_repo(repo: Path, strict: bool = False) -> dict[str, Any]:
    repo = repo.resolve()
    target_files = collect_target_files(repo)

    checks = [
        check_debug_markers(repo, target_files),
        check_guest_writes(repo, target_files),
        check_private_paths(repo, target_files),
        check_build_manifest(repo),
        check_he_sig_bytes(repo),
        check_sd_noc_group12(repo),
        check_sensorif_pc_gate(repo),
    ]

    passed = sum(1 for c in checks if c["status"] == "pass")
    warned = sum(1 for c in checks if c["status"] == "warn")
    failed = sum(1 for c in checks if c["status"] == "fail")

    violations = [c for c in checks if c["status"] == "fail"]
    warnings = [c for c in checks if c["status"] == "warn"]

    ok = (failed == 0) and (not strict or warned == 0)

    return {
        "schema": SCHEMA_VERSION,
        "repo": repo.as_posix(),
        "strict": strict,
        "ok": ok,
        "summary": {
            "total_checks": len(checks),
            "passed": passed,
            "warned": warned,
            "failed": failed,
            "scanned_files": len(target_files),
        },
        "scanned_files": [_rel(p, repo) for p in target_files],
        "checks": checks,
        "violations": [
            {"id": c["id"], "message": c["message"], "findings": c["findings"]}
            for c in violations
        ],
        "warnings": [
            {"id": c["id"], "message": c["message"], "findings": c["findings"]}
            for c in warnings
        ],
    }


def _print_report(report: dict[str, Any]) -> None:
    status_tag = "PASS" if report["ok"] else "FAIL"
    mode = "strict" if report["strict"] else "default"
    s = report["summary"]
    print(
        f"audit_m4_final_patches [{status_tag}] (mode={mode}, "
        f"pass={s['passed']}, warn={s['warned']}, fail={s['failed']}, "
        f"files={s['scanned_files']})"
    )
    for chk in report["checks"]:
        print(f"  [{chk['status'].upper():4s}] {chk['id']}: {chk['message']}")


def main(argv: list[str] | None = None) -> int:
    default_repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Audit Z50II C1.03 M4-final QEMU patches for hygiene and completeness."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=default_repo,
        help="Target repository directory (default: current repository root).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional output path for structured JSON audit report.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings (e.g. pending cache-to-patch sync items) as failures.",
    )
    args = parser.parse_args(argv)

    if not args.repo.is_dir():
        print(f"ERROR: repository directory does not exist: {args.repo}", file=sys.stderr)
        return 1

    report = audit_repo(args.repo, strict=args.strict)
    _print_report(report)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
