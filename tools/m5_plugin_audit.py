#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Automated pre-capture regression auditor for C1.03 V1.1 combo plugin outputs."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from . import audit_media_c103 as media_audit
    from . import sd_export
    from .make_dx_bayer import DX_HEIGHT, DX_WIDTH
else:
    import audit_media_c103 as media_audit
    import sd_export
    from make_dx_bayer import DX_HEIGHT, DX_WIDTH


MEDIA_SUFFIXES = {".jpg", ".jpeg", ".nef"}
SEQ_PATTERN = re.compile(r"(\d+)$")


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    exact_nef: int | None
    min_nef: int
    max_jpg: int = 0
    description: str = ""


SCENARIOS: dict[str, ScenarioSpec] = {
    "1+1": ScenarioSpec("1+1", exact_nef=2, min_nef=2, max_jpg=0,
                        description="1 pre-capture + 1 post-release NEF, 0 JPG"),
    "3+1": ScenarioSpec("3+1", exact_nef=4, min_nef=4, max_jpg=0,
                        description="3 pre-capture + 1 post-release NEF, 0 JPG"),
    "15+3": ScenarioSpec("15+3", exact_nef=18, min_nef=18, max_jpg=0,
                         description="15 pre-capture + 3 post-release NEF, 0 JPG"),
    "cancel": ScenarioSpec("cancel", exact_nef=0, min_nef=0, max_jpg=0,
                           description="half-press cancel: 0 NEF, 0 JPG"),
    "early-full": ScenarioSpec("early-full", exact_nef=None, min_nef=1, max_jpg=0,
                               description="early full-press before ring fills: >=1 NEF, 0 JPG"),
    "wrap": ScenarioSpec("wrap", exact_nef=None, min_nef=2, max_jpg=0,
                         description="ring wraparound: latest N pre + post NEF, 0 JPG"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_sequence_number(path: Path) -> int | None:
    match = SEQ_PATTERN.search(path.stem)
    if match is None:
        return None
    return int(match.group(1))


def check_sequence_continuity(numbers: list[int]) -> tuple[bool, list[str]]:
    if len(numbers) <= 1:
        return True, []
    errors: list[str] = []
    seen: set[int] = set()
    duplicates: list[int] = []
    for num in numbers:
        if num in seen and num not in duplicates:
            duplicates.append(num)
        seen.add(num)
    if duplicates:
        errors.append(f"duplicate NEF sequence numbers: {duplicates}")
        return False, errors

    ordered = sorted(numbers)
    gaps = [(ordered[i - 1], ordered[i]) for i in range(1, len(ordered))
            if ordered[i] != ordered[i - 1] + 1]
    if not gaps:
        return True, []
    # Allow standard 4-digit DCF rollover (e.g. 9998, 9999 -> 0001, 0002).
    if len(gaps) == 1 and ordered[0] == 1 and ordered[-1] == 9999:
        return True, []
    gap_text = ", ".join(f"{left}->{right}" for left, right in gaps)
    errors.append(f"non-contiguous NEF sequence numbers (gaps: {gap_text})")
    return False, errors


def collect_media_files(root: Path) -> list[Path]:
    return sorted(
        child.resolve()
        for child in root.rglob("*")
        if child.is_file() and child.suffix.lower() in MEDIA_SUFFIXES
    )


def audit_directory(
    directory: Path,
    scenario: str,
    *,
    expected_geometry: tuple[int, int] = (DX_WIDTH, DX_HEIGHT),
    expected_nef: int | None = None,
    nef_decoder: str = "none",
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    display_root: Path | None = None,
) -> dict:
    spec = SCENARIOS[scenario]
    target_exact_nef = expected_nef if expected_nef is not None else spec.exact_nef
    target_min_nef = expected_nef if expected_nef is not None else spec.min_nef

    paths = collect_media_files(directory)
    base_root = (display_root or directory).resolve()

    errors: list[str] = []
    file_rows: list[dict] = []
    nef_sequences: list[int] = []
    hash_to_files: dict[str, list[str]] = {}

    jpg_count = 0
    nef_count = 0
    pixel_decode_passed_count = 0
    effective_decoder = "external" if nef_decoder_exe is not None else nef_decoder

    for path in paths:
        try:
            rel_path = path.relative_to(base_root).as_posix()
        except ValueError:
            rel_path = path.name
        size = path.stat().st_size
        digest = sha256_file(path)
        kind = "nef" if path.suffix.lower() == ".nef" else "jpg"
        seq = extract_sequence_number(path) if kind == "nef" else None

        if kind == "jpg":
            jpg_count += 1
        else:
            nef_count += 1
            hash_to_files.setdefault(digest, []).append(rel_path)

        row = media_audit.audit_file(path, expected_geometry, effective_decoder, nef_decoder_exe)
        row["relative_path"] = rel_path
        row["name"] = path.name
        row["size"] = size
        row["sha256"] = digest
        row["sequence"] = seq
        file_rows.append(row)

        if size == 0:
            errors.append(f"{rel_path}: zero-byte file")
        if kind == "nef":
            if seq is None:
                errors.append(f"{rel_path}: missing numeric sequence suffix")
            else:
                nef_sequences.append(seq)
            if not row["structural_pass"]:
                detail = row.get("error") or "container check failed"
                errors.append(f"{rel_path}: {detail}")
            else:
                if row.get("pixel_decode_pass") is True:
                    pixel_decode_passed_count += 1
                if ((require_nef_pixels or row.get("pixel_decode_status") == "degenerate")
                        and row.get("pixel_decode_pass") is not True):
                    detail = row.get("pixel_decode_error")
                    if not detail:
                        if row.get("pixel_decode_status") == "skipped":
                            detail = "pixel decode required but skipped (configure --nef-decoder or --nef-decoder-exe)"
                        else:
                            detail = "pixel decode failed"
                    errors.append(f"{rel_path}: {detail}")

    if jpg_count > spec.max_jpg:
        errors.append(
            f"RAW-only violation for scenario {scenario}: found {jpg_count} JPG (max {spec.max_jpg})"
        )

    if target_exact_nef is not None:
        if nef_count != target_exact_nef:
            errors.append(
                f"scenario {scenario}: expected exactly {target_exact_nef} NEF, found {nef_count}"
            )
    elif nef_count < target_min_nef:
        errors.append(
            f"scenario {scenario}: expected at least {target_min_nef} NEF, found {nef_count}"
        )

    seq_ok = True
    if nef_count > 0:
        if len(nef_sequences) != nef_count:
            seq_ok = False
        else:
            seq_ok, seq_errors = check_sequence_continuity(nef_sequences)
            errors.extend(seq_errors)

    duplicate_hashes = {
        digest: names for digest, names in hash_to_files.items() if len(names) > 1
    }
    for digest, names in sorted(duplicate_hashes.items()):
        errors.append(
            f"duplicate SHA-256 {digest[:16]}... across {len(names)} NEF files: {', '.join(names)}"
        )

    return {
        "pass": not errors,
        "scenario": scenario,
        "expected_geometry": list(expected_geometry),
        "expected_nef": target_exact_nef,
        "min_nef": target_min_nef,
        "max_jpg": spec.max_jpg,
        "jpg_count": jpg_count,
        "nef_count": nef_count,
        "nef_decoder": effective_decoder,
        "require_nef_pixels": require_nef_pixels,
        "pixel_decode_passed_count": pixel_decode_passed_count,
        "sequence_numbers": sorted(nef_sequences),
        "sequence_contiguous": seq_ok,
        "unique_sha256_count": len(hash_to_files),
        "duplicate_hashes": duplicate_hashes,
        "files": file_rows,
        "errors": errors,
    }


def audit_input(
    input_path: Path,
    scenario: str,
    *,
    expected_geometry: tuple[int, int] = (DX_WIDTH, DX_HEIGHT),
    expected_nef: int | None = None,
    nef_decoder: str = "none",
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    qemu_img: str = "qemu-img",
) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario: {scenario!r}")

    if not input_path.exists():
        raise ValueError(f"input path does not exist: {input_path}")

    if input_path.is_dir():
        report = audit_directory(
            input_path,
            scenario,
            expected_geometry=expected_geometry,
            expected_nef=expected_nef,
            nef_decoder=nef_decoder,
            nef_decoder_exe=nef_decoder_exe,
            require_nef_pixels=require_nef_pixels,
        )
        report["input"] = str(input_path)
        report["input_kind"] = "directory"
        return report

    if input_path.is_file():
        with tempfile.TemporaryDirectory(prefix="m5-audit-") as scratch:
            exported = Path(scratch) / "export"
            sd_export.export(input_path, exported, qemu_img=qemu_img)
            report = audit_directory(
                exported,
                scenario,
                expected_geometry=expected_geometry,
                expected_nef=expected_nef,
                nef_decoder=nef_decoder,
                nef_decoder_exe=nef_decoder_exe,
                require_nef_pixels=require_nef_pixels,
                display_root=exported,
            )
            report["input"] = str(input_path)
            report["input_kind"] = "sd_image"
            return report

    raise ValueError(f"unsupported input path: {input_path}")


def _sanitize_private_paths(message: str, input_path: str | None) -> str:
    if not input_path:
        return message
    sanitized = message
    candidates: list[str] = [input_path]
    try:
        resolved = str(Path(input_path).resolve())
        if resolved not in candidates:
            candidates.append(resolved)
    except OSError:
        pass
    for candidate in sorted(candidates, key=len, reverse=True):
        if candidate and candidate in sanitized:
            sanitized = sanitized.replace(candidate, "<input>")
    return sanitized


def _format_geometry(value: object) -> str:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f"{value[0]}x{value[1]}"
    return "-"


def render_markdown(report: dict) -> str:
    passed = bool(report.get("pass", False))
    verdict = "PASS" if passed else "FAIL"
    scenario = str(report.get("scenario", "unknown"))
    spec = SCENARIOS.get(scenario)
    input_kind = str(report.get("input_kind", "unknown"))
    raw_input = report.get("input") if isinstance(report.get("input"), str) else None

    geometry_str = _format_geometry(report.get("expected_geometry"))
    jpg_count = int(report.get("jpg_count", 0))
    max_jpg = int(report.get("max_jpg", 0))
    nef_count = int(report.get("nef_count", 0))
    expected_nef = report.get("expected_nef")
    min_nef = report.get("min_nef")
    if expected_nef is not None:
        nef_target = f"expected == {expected_nef}"
    elif min_nef is not None:
        nef_target = f"expected >= {min_nef}"
    else:
        nef_target = "unconstrained"

    seq_contiguous = bool(report.get("sequence_contiguous", False))
    seq_numbers = report.get("sequence_numbers") or []
    if seq_numbers:
        seq_range = f"{seq_numbers[0]}..{seq_numbers[-1]}"
    else:
        seq_range = "none"

    unique_sha256 = int(report.get("unique_sha256_count", 0))
    duplicate_hashes = report.get("duplicate_hashes") or {}
    dup_groups = len(duplicate_hashes)
    dedup_status = "PASS" if dup_groups == 0 else "FAIL"

    lines = [
        "# M5 Pre-Capture Plugin Audit Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Scenario**: `{scenario}`" + (f" ({spec.description})" if spec and spec.description else ""),
        f"- **Input Kind**: `{input_kind}`",
        f"- **Geometry**: `{geometry_str}`",
        f"- **NEF Count**: `{nef_count}` (`{nef_target}`)",
        f"- **JPG Count**: `{jpg_count}` (`max {max_jpg}`)",
        f"- **Sequence Continuity**: `{'PASS' if seq_contiguous else 'FAIL'}` (`contiguous={str(seq_contiguous).lower()}`, range `{seq_range}`)",
        f"- **SHA-256 Deduplication**: `{dedup_status}` (`{unique_sha256}/{nef_count}` unique NEF hashes, `{dup_groups}` duplicate group(s))",
    ]

    files = report.get("files") or []
    if files:
        lines.extend([
            "",
            "## Audited Media Files",
            "",
            "| Relative Path | Type | Size (bytes) | Geometry | Sequence | Structural | SHA-256 (prefix) |",
            "| --- | --- | ---: | --- | ---: | --- | --- |",
        ])
        for row in files:
            rel_path = str(row.get("relative_path") or row.get("name") or "-").replace("|", "\\|")
            suffix = Path(rel_path).suffix.lower()
            kind = "NEF" if suffix == ".nef" else "JPG"
            size = row.get("size", "-")
            dims = _format_geometry(row.get("dimensions"))
            seq = row.get("sequence")
            seq_cell = "-" if seq is None else str(seq)
            struct_cell = "PASS" if row.get("structural_pass") else "FAIL"
            digest = str(row.get("sha256") or "")
            digest_cell = f"`{digest[:16]}`" if digest else "-"
            lines.append(
                f"| `{rel_path}` | `{kind}` | {size} | `{dims}` | {seq_cell} | **{struct_cell}** | {digest_cell} |"
            )

    errors = report.get("errors") or []
    lines.extend(["", "## Violations & Diagnostics", ""])
    if passed and not errors:
        lines.append(f"No violations detected. Scenario `{scenario}` passed all pre-capture audit checks.")
    else:
        lines.append(f"Audit **FAILED** with `{len(errors)}` violation(s):")
        lines.append("")
        for err in errors:
            safe_err = _sanitize_private_paths(str(err), raw_input).replace("\n", " ")
            lines.append(f"- {safe_err}")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="exported media directory or virtual SD image (raw FAT32 or qcow2)",
    )
    parser.add_argument(
        "--scenario",
        choices=tuple(SCENARIOS.keys()),
        required=True,
        help="pre-capture regression scenario to enforce",
    )
    parser.add_argument(
        "--expected-geometry",
        type=media_audit.geometry,
        default=(DX_WIDTH, DX_HEIGHT),
        metavar="WIDTHxHEIGHT",
        help=f"expected active RAW geometry (default {DX_WIDTH}x{DX_HEIGHT})",
    )
    parser.add_argument(
        "--expected-nef",
        type=media_audit.nonnegative,
        default=None,
        help="optional exact NEF count override (useful for early-full or wrap)",
    )
    decoder = parser.add_mutually_exclusive_group()
    decoder.add_argument(
        "--nef-decoder",
        choices=("none", "auto", "rawpy", "tifffile"),
        default="none",
        help="optional NEF pixel decoder (default: none, container audit only)",
    )
    decoder.add_argument(
        "--nef-decoder-exe",
        type=Path,
        help="external decoder accepting INPUT.NEF OUTPUT.u16le",
    )
    parser.add_argument(
        "--require-nef-pixels",
        action="store_true",
        help="require decoded non-uniform RAW pixels in addition to container audit",
    )
    parser.add_argument(
        "--qemu-img",
        default="qemu-img",
        help="qemu-img executable for qcow2 SD image inputs",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="write structured JSON regression report to path (prints to stdout when omitted)",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="write structured Markdown audit report (with VERDICT: PASS/FAIL) to path",
    )
    args = parser.parse_args(argv)

    for opt_name, out_path in (("--json-out", args.json_out), ("--md-out", args.md_out)):
        if out_path is not None and out_path.suffix.lower() in MEDIA_SUFFIXES:
            parser.error(f"{opt_name} must use a report filename, not a media extension")

    try:
        report = audit_input(
            args.input,
            args.scenario,
            expected_geometry=args.expected_geometry,
            expected_nef=args.expected_nef,
            nef_decoder=args.nef_decoder,
            nef_decoder_exe=args.nef_decoder_exe,
            require_nef_pixels=args.require_nef_pixels,
            qemu_img=args.qemu_img,
        )
    except (OSError, ValueError) as exc:
        spec = SCENARIOS[args.scenario]
        report = {
            "pass": False,
            "scenario": args.scenario,
            "input": str(args.input),
            "input_kind": "unknown",
            "expected_geometry": list(args.expected_geometry),
            "expected_nef": args.expected_nef if args.expected_nef is not None else spec.exact_nef,
            "min_nef": args.expected_nef if args.expected_nef is not None else spec.min_nef,
            "max_jpg": spec.max_jpg,
            "jpg_count": 0,
            "nef_count": 0,
            "sequence_numbers": [],
            "sequence_contiguous": False,
            "unique_sha256_count": 0,
            "duplicate_hashes": {},
            "files": [],
            "errors": [str(exc)],
        }

    rendered = json.dumps(report, indent=2) + "\n"
    markdown = render_markdown(report) if args.md_out is not None else None
    try:
        if args.json_out is None:
            print(rendered, end="")
        else:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered, encoding="utf-8")
        if args.md_out is not None and markdown is not None:
            args.md_out.parent.mkdir(parents=True, exist_ok=True)
            args.md_out.write_text(markdown, encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
