#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only offline SNOR_USER capture-resource structural auditor.

Pure Python standard-library tool for scanning Nikon EXPEED 7 SNOR_USER
record streams, reporting per-record structural statistics, highlighting key
capture/error records (0x4d, 0x5f, 0x63), and verifying required record IDs.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Iterable


SCHEMA_VERSION = "z502-c103-snor-audit/1"

# EXPEED 7 SNOR_USER little-endian record header:
#   uint32 record_id
#   uint32 version_flags
#   uint32 length (payload byte length)
#   uint32 reserved
HEADER_STRUCT = struct.Struct("<IIII")
HEADER_SIZE = HEADER_STRUCT.size
ENDM_MARKER = b"ENDM"
MAX_VALID_RECORD_ID = 0xFFFF

KEY_RECORD_SPECS: dict[int, tuple[str, str]] = {
    0x4D: ("saved_error", "Saved camera error record"),
    0x5F: ("upper_unit_still_table", "Upper-unit still capture table"),
    0x63: ("capture_timing_resources", "Capture / sensor timing resources"),
}


@dataclass(frozen=True)
class RecordInfo:
    record_id: int
    offset: int
    version_flags: int
    length: int
    payload_offset: int
    payload_end: int
    nonzero_bytes: int
    nonzero_ratio: float
    sha256_prefix: str
    is_all_zero: bool
    role: str = ""

    def to_dict(self) -> dict:
        return {
            "record_id": f"0x{self.record_id:x}",
            "offset": self.offset,
            "offset_hex": f"0x{self.offset:x}",
            "version_flags": f"0x{self.version_flags:x}",
            "length": self.length,
            "payload_offset": self.payload_offset,
            "payload_end": self.payload_end,
            "nonzero_bytes": self.nonzero_bytes,
            "nonzero_ratio": self.nonzero_ratio,
            "sha256_prefix": self.sha256_prefix,
            "is_all_zero": self.is_all_zero,
            "role": self.role,
        }


@dataclass(frozen=True)
class ScanResult:
    image_size: int
    records: list[RecordInfo]
    endm_offsets: list[int]
    structural_errors: list[str]


def pack_record(
    record_id: int,
    payload: bytes,
    *,
    version_flags: int = 0x00000004,
    reserved: int = 0,
) -> bytes:
    """Serialize a single synthetic SNOR_USER record (header + payload)."""
    if not (1 <= record_id <= MAX_VALID_RECORD_ID):
        raise ValueError(f"record_id out of range: 0x{record_id:x}")
    header = HEADER_STRUCT.pack(record_id, version_flags, len(payload), reserved)
    return header + payload


def parse_require_ids(raw: str | None) -> list[int]:
    """Parse a comma-separated list of hex/decimal record IDs."""
    if raw is None or not raw.strip():
        return []
    parsed: list[int] = []
    seen: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        try:
            value = int(token, 0)
        except ValueError as exc:
            raise ValueError(f"invalid record id token: {token!r}") from exc
        if not (1 <= value <= MAX_VALID_RECORD_ID):
            raise ValueError(
                f"record id out of valid range (0x1..0x{MAX_VALID_RECORD_ID:x}): {token!r}"
            )
        if value not in seen:
            seen.add(value)
            parsed.append(value)
    return parsed


def scan_snor_bytes(data: bytes) -> ScanResult:
    """Scan a SNOR_USER byte buffer into structured records and framing markers."""
    size = len(data)
    records: list[RecordInfo] = []
    endm_offsets: list[int] = []
    structural_errors: list[str] = []

    offset = 0
    while offset < size:
        # 1. Check ENDM bank/stream framing marker.
        if offset + 4 <= size and data[offset : offset + 4] == ENDM_MARKER:
            endm_offsets.append(offset)
            offset += 4
            continue

        # 2. Skip erased NOR flash fill (0xFF words) and trailing erased bytes.
        if data[offset] == 0xFF:
            if offset + 4 <= size and data[offset : offset + 4] == b"\xff\xff\xff\xff":
                while offset + 4 <= size and data[offset : offset + 4] == b"\xff\xff\xff\xff":
                    offset += 4
                continue
            if all(b == 0xFF for b in data[offset:]):
                offset = size
                break

        # 3. Skip aligned zero padding (0x00 words) and trailing zero bytes.
        if data[offset] == 0x00:
            if offset + 4 <= size and data[offset : offset + 4] == b"\x00\x00\x00\x00":
                while offset + 4 <= size and data[offset : offset + 4] == b"\x00\x00\x00\x00":
                    offset += 4
                continue
            if all(b == 0x00 for b in data[offset:]):
                offset = size
                break

        # 4. Verify enough bytes remain for a full record header.
        if offset + HEADER_SIZE > size:
            structural_errors.append(
                f"truncated record header at offset 0x{offset:x}: "
                f"{size - offset} bytes remaining (need {HEADER_SIZE})"
            )
            break

        record_id, version_flags, length, _reserved = HEADER_STRUCT.unpack_from(data, offset)

        if not (1 <= record_id <= MAX_VALID_RECORD_ID):
            structural_errors.append(
                f"corrupt record header at offset 0x{offset:x}: "
                f"invalid record_id 0x{record_id:x}"
            )
            break

        payload_offset = offset + HEADER_SIZE
        payload_end = payload_offset + length
        if payload_end > size:
            structural_errors.append(
                f"truncated record 0x{record_id:x} at offset 0x{offset:x}: "
                f"payload span 0x{payload_offset:x}..0x{payload_end:x} exceeds image size 0x{size:x}"
            )
            break

        payload = data[payload_offset:payload_end]
        nonzero_bytes = length - payload.count(0)
        nonzero_ratio = round(nonzero_bytes / length, 6) if length > 0 else 0.0
        sha256_prefix = hashlib.sha256(payload).hexdigest()[:16]
        is_all_zero = (length == 0) or (nonzero_bytes == 0)
        role = KEY_RECORD_SPECS.get(record_id, ("", ""))[0]

        records.append(
            RecordInfo(
                record_id=record_id,
                offset=offset,
                version_flags=version_flags,
                length=length,
                payload_offset=payload_offset,
                payload_end=payload_end,
                nonzero_bytes=nonzero_bytes,
                nonzero_ratio=nonzero_ratio,
                sha256_prefix=sha256_prefix,
                is_all_zero=is_all_zero,
                role=role,
            )
        )
        offset = payload_end

    return ScanResult(
        image_size=size,
        records=records,
        endm_offsets=endm_offsets,
        structural_errors=structural_errors,
    )


def audit_snor_bytes(
    data: bytes,
    *,
    snor_name: str = "snor_image",
    require_ids: Iterable[int] = (),
) -> dict:
    """Audit a SNOR_USER byte buffer and produce a structured report dict."""
    scan = scan_snor_bytes(data)
    req_list = list(require_ids)

    by_id: dict[int, list[RecordInfo]] = {}
    for rec in scan.records:
        by_id.setdefault(rec.record_id, []).append(rec)

    highlighted_records: dict[str, dict] = {}
    for key_id, (role, description) in KEY_RECORD_SPECS.items():
        matches = by_id.get(key_id, [])
        nonzero_count = sum(1 for item in matches if not item.is_all_zero)
        hex_id = f"0x{key_id:x}"
        highlighted_records[hex_id] = {
            "record_id": hex_id,
            "role": role,
            "description": description,
            "present": bool(matches),
            "count": len(matches),
            "nonzero_count": nonzero_count,
            "all_zero": bool(matches) and nonzero_count == 0,
            "offsets": [f"0x{item.offset:x}" for item in matches],
        }

    errors: list[str] = list(scan.structural_errors)
    missing_required_ids: list[str] = []
    all_zero_required_ids: list[str] = []
    required_checks: list[dict] = []

    for req_id in req_list:
        hex_id = f"0x{req_id:x}"
        matches = by_id.get(req_id, [])
        nonzero_count = sum(1 for item in matches if not item.is_all_zero)
        if not matches:
            status = "missing"
            missing_required_ids.append(hex_id)
            errors.append(f"required record {hex_id} is missing")
        elif nonzero_count == 0:
            status = "all_zero"
            all_zero_required_ids.append(hex_id)
            errors.append(f"required record {hex_id} has all-zero payload")
        else:
            status = "ok"
        required_checks.append(
            {
                "record_id": hex_id,
                "status": status,
                "count": len(matches),
                "nonzero_count": nonzero_count,
            }
        )

    passed = len(errors) == 0
    return {
        "schema": SCHEMA_VERSION,
        "snor_file": snor_name,
        "image_size": scan.image_size,
        "pass": passed,
        "verdict": "PASS" if passed else "FAIL",
        "record_count": len(scan.records),
        "endm_offsets": [f"0x{off:x}" for off in scan.endm_offsets],
        "required_ids": [f"0x{rid:x}" for rid in req_list],
        "required_checks": required_checks,
        "missing_required_ids": missing_required_ids,
        "all_zero_required_ids": all_zero_required_ids,
        "highlighted_records": highlighted_records,
        "records": [rec.to_dict() for rec in scan.records],
        "structural_errors": list(scan.structural_errors),
        "errors": errors,
    }


def audit_snor_file(
    snor_path: Path,
    *,
    require_ids: Iterable[int] = (),
) -> dict:
    """Read a SNOR_USER image file (read-only) and return the audit report."""
    if not snor_path.exists():
        raise ValueError("SNOR_USER input file does not exist")
    if not snor_path.is_file():
        raise ValueError("SNOR_USER input path is not a regular file")
    data = snor_path.read_bytes()
    return audit_snor_bytes(data, snor_name=snor_path.name, require_ids=require_ids)


def render_markdown(report: dict) -> str:
    """Render an audit report dict into a human-readable Markdown document."""
    lines: list[str] = [
        "# SNOR_USER Capture-Resource Structural Audit",
        "",
        f"- **File**: `{report['snor_file']}`",
        f"- **Image size**: {report['image_size']} bytes (`0x{report['image_size']:x}`)",
        f"- **Verdict**: **{report['verdict']}**",
        f"- **Records scanned**: {report['record_count']}",
        f"- **ENDM markers**: {', '.join(report['endm_offsets']) if report['endm_offsets'] else 'none'}",
    ]
    if report["required_ids"]:
        lines.append(f"- **Required IDs**: {', '.join(report['required_ids'])}")
    lines.append("")

    lines.extend(
        [
            "## Highlighted Key Records",
            "",
            "| Record ID | Role | Present | Count | Non-Zero | All-Zero | Offsets |",
            "| --- | --- | --- | ---: | ---: | --- | --- |",
        ]
    )
    for key_id, info in report["highlighted_records"].items():
        offsets_str = ", ".join(info["offsets"]) if info["offsets"] else "-"
        lines.append(
            f"| `{key_id}` | {info['role']} | {'yes' if info['present'] else 'no'} "
            f"| {info['count']} | {info['nonzero_count']} "
            f"| {'yes' if info['all_zero'] else 'no'} | {offsets_str} |"
        )
    lines.append("")

    if report["required_checks"]:
        lines.extend(
            [
                "## Required Record Checks",
                "",
                "| Record ID | Status | Count | Non-Zero |",
                "| --- | --- | ---: | ---: |",
            ]
        )
        for check in report["required_checks"]:
            lines.append(
                f"| `{check['record_id']}` | `{check['status']}` "
                f"| {check['count']} | {check['nonzero_count']} |"
            )
        lines.append("")

    lines.extend(["## Scanned Records", ""])
    if report["records"]:
        lines.extend(
            [
                "| Record ID | Offset | Version/Flags | Length | Non-Zero Bytes | Non-Zero Ratio | SHA-256 Prefix | Role |",
                "| --- | --- | --- | ---: | ---: | ---: | --- | --- |",
            ]
        )
        for rec in report["records"]:
            lines.append(
                f"| `{rec['record_id']}` | `{rec['offset_hex']}` | `{rec['version_flags']}` "
                f"| {rec['length']} | {rec['nonzero_bytes']} | {rec['nonzero_ratio']:.6f} "
                f"| `{rec['sha256_prefix']}` | {rec['role'] or '-'} |"
            )
    else:
        lines.append("_No valid records found._")
    lines.append("")

    if report["errors"]:
        lines.extend(["## Errors", ""])
        for err in report["errors"]:
            lines.append(f"- {err}")
        lines.append("")

    return "\n".join(lines)


def write_json(report: dict, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_markdown(report: dict, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_markdown(report), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only offline SNOR_USER capture-resource structural auditor."
    )
    parser.add_argument(
        "--snor",
        required=True,
        type=Path,
        help="Path to the SNOR_USER binary image to scan (read-only).",
    )
    parser.add_argument(
        "--require-ids",
        default=None,
        help="Comma-separated required record IDs (e.g. 0x5f,0x63); fails if missing or all-zero.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Optional path to write the structured JSON audit report.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="Optional path to write the Markdown audit report.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        req_ids = parse_require_ids(args.require_ids)
        report = audit_snor_file(args.snor, require_ids=req_ids)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json_out is not None:
        write_json(report, args.json_out)
    if args.md_out is not None:
        write_markdown(report, args.md_out)

    print(
        f"SNOR_USER audit [{report['verdict']}]: file={report['snor_file']} "
        f"size={report['image_size']}B records={report['record_count']}"
    )
    for key_id, info in report["highlighted_records"].items():
        state = "missing" if not info["present"] else ("all-zero" if info["all_zero"] else "nonzero")
        print(
            f"  key {key_id} ({info['role']}): {state} "
            f"count={info['count']} nonzero={info['nonzero_count']}"
        )
    for err in report["errors"]:
        print(f"  ! {err}", file=sys.stderr)

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
