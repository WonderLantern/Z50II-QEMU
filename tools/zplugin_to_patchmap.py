#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Convert Z50II .zplugin / .zplugin.json metadata into an apply_patch_map.py JSON patch map."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import zlib

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EG_CONFIG = REPO_ROOT / "config" / "firmware-c103.json"

ZPLUGIN_MAGIC = b"ZPLUGIN\x00"
ZPLUGIN_VERSION = 6
ZPLUGIN_HEADER_SIZE = 256
ZPLUGIN_RECORD_SIZE = 32
ZPLUGIN_HEADER_FMT = "<8s4H4I32s32s4Q32s32s32s32s"
ZPLUGIN_RECORD_FMT = "<IIQQII"
Z502_NOR_UNIT_SIZE = 65536  # Z50II SPI NOR PATCH_EG erase unit (64 KiB)

HUNK_ARRAY_KEYS = ("hunks", "patches", "records", "edits", "entries")
HUNK_NAME_KEYS = ("name", "label", "id", "symbol")
HUNK_OFFSET_KEYS = ("offset", "eg_offset", "file_offset", "addr", "address")
HUNK_EXPECT_KEYS = ("expect_hex", "expect", "orig_hex", "original_hex", "old_hex", "before_hex")
HUNK_WRITE_KEYS = ("write_hex", "write", "patch_hex", "new_hex", "after_hex", "data_hex", "replace_hex")


@dataclass(frozen=True)
class PatchHunk:
    name: str
    offset: int
    expect: bytes
    write: bytes

    @property
    def size(self) -> int:
        return len(self.expect)

    @property
    def end(self) -> int:
        return self.offset + len(self.expect)

    @property
    def bytes_changed(self) -> int:
        return sum(old != new for old, new in zip(self.expect, self.write))

    def to_patch_map_entry(self) -> dict[str, object]:
        return {
            "name": self.name,
            "offset": f"0x{self.offset:x}",
            "expect_hex": self.expect.hex(),
            "write_hex": self.write.hex(),
        }


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def read_json_object(path: Path) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name} is not valid UTF-8 JSON") from error
    try:
        data = json.loads(text, object_pairs_hook=unique_object)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path.name} is not valid JSON: {error.msg}") from error
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def parse_sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError(f"{label} must be a 64-digit SHA-256 hex string")
    return value.lower()


def parse_nonneg_int(value: object, label: str) -> int:
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]+", value):
        value = int(value, 16)
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} must be a nonnegative integer or 0x hex string")
    return value


def parse_cli_size(raw: str) -> int:
    text = raw.strip()
    if re.fullmatch(r"0[xX][0-9a-fA-F]+", text):
        value = int(text, 16)
    elif re.fullmatch(r"[0-9]+", text):
        value = int(text, 10)
    else:
        raise argparse.ArgumentTypeError(
            f"--base-size must be a positive integer or 0x hex string (got {raw!r})"
        )
    if value <= 0:
        raise argparse.ArgumentTypeError("--base-size must be positive")
    return value


def parse_hex_bytes(value: object, label: str) -> bytes:
    if (
        not isinstance(value, str)
        or len(value) == 0
        or len(value) % 2 != 0
        or not re.fullmatch(r"[0-9a-fA-F]+", value)
    ):
        raise ValueError(f"{label} must be a nonempty even-length hex string")
    return bytes.fromhex(value)


def read_default_eg_size(config_path: Path) -> int:
    data = read_json_object(config_path)
    try:
        eg = data["fixed_modules"]["eg"]  # type: ignore[index]
        size = eg["size"]  # type: ignore[index]
    except (KeyError, TypeError) as error:
        raise ValueError(f"{config_path.name} must define fixed_modules.eg.size") from error
    if type(size) is not int or size <= 0:
        raise ValueError(f"{config_path.name}: fixed_modules.eg.size must be a positive integer")
    return size


def _pick_first(mapping: dict[str, object], keys: tuple[str, ...]) -> tuple[str | None, object]:
    for key in keys:
        if key in mapping:
            return key, mapping[key]
    return None, None


def validate_hunks(hunks: list[PatchHunk], base_size: int) -> list[PatchHunk]:
    if type(base_size) is not int or base_size <= 0:
        raise ValueError("base_size must be a positive integer")
    if not hunks:
        raise ValueError("patch input must contain at least one hunk")

    for index, hunk in enumerate(hunks):
        label = f"hunks[{index}] ({hunk.name!r})"
        if hunk.offset < 0:
            raise ValueError(f"{label}: offset {hunk.offset} must be nonnegative")
        if len(hunk.expect) == 0 or len(hunk.write) == 0:
            raise ValueError(f"{label}: expect and write bytes must be nonempty")
        if len(hunk.expect) != len(hunk.write):
            raise ValueError(f"{label}: expect_hex and write_hex must have equal lengths")
        if hunk.end > base_size:
            raise ValueError(
                f"{label}: range {hunk.offset:#x}..{hunk.end:#x} is out of bounds "
                f"for base_size {base_size} ({base_size:#x})"
            )

    ordered = sorted(hunks, key=lambda item: (item.offset, item.end, item.name))
    for previous, current in zip(ordered, ordered[1:]):
        if current.offset < previous.end:
            raise ValueError(
                f"overlapping hunks: {previous.name!r} ({previous.offset:#x}..{previous.end:#x}) "
                f"and {current.name!r} ({current.offset:#x}..{current.end:#x})"
            )
    return ordered


def compute_nor_unit_footprint(
    hunks: list[PatchHunk],
    *,
    unit_size: int = Z502_NOR_UNIT_SIZE,
) -> dict[str, object]:
    if type(unit_size) is not int or unit_size <= 0:
        raise ValueError("unit_size must be a positive integer")
    units: set[int] = set()
    cross_unit_hunks: list[str] = []
    for hunk in hunks:
        first_unit = hunk.offset // unit_size
        last_unit = (hunk.end - 1) // unit_size
        for unit in range(first_unit, last_unit + 1):
            units.add(unit)
        if last_unit > first_unit:
            cross_unit_hunks.append(hunk.name)
    ordered_units = sorted(units)
    return {
        "nor_unit_size": unit_size,
        "nor_units_touched": len(ordered_units),
        "nor_unit_indices": ordered_units,
        "cross_unit_hunks": cross_unit_hunks,
    }


def _build_output(
    source_format: str,
    base_size: int,
    hunks: list[PatchHunk],
    *,
    base_sha256: str | None = None,
    expected_out_sha256: str | None = None,
    nor_unit_size: int = Z502_NOR_UNIT_SIZE,
) -> tuple[dict[str, object], dict[str, object]]:
    ordered = validate_hunks(hunks, base_size)
    nor_stats = compute_nor_unit_footprint(ordered, unit_size=nor_unit_size)
    patch_map: dict[str, object] = {"base_size": base_size}
    if base_sha256 is not None:
        patch_map["base_sha256"] = base_sha256
    if expected_out_sha256 is not None:
        patch_map["expected_out_sha256"] = expected_out_sha256
    patch_map["hunks"] = [hunk.to_patch_map_entry() for hunk in ordered]

    summary: dict[str, object] = {
        "source_format": source_format,
        "base_size": base_size,
        "hunk_count": len(ordered),
        "total_patch_bytes": sum(hunk.size for hunk in ordered),
        "bytes_changed": sum(hunk.bytes_changed for hunk in ordered),
        "min_offset": f"0x{ordered[0].offset:x}",
        "max_end": f"0x{ordered[-1].end:x}",
        "base_sha256": base_sha256,
        "expected_out_sha256": expected_out_sha256,
        **nor_stats,
    }
    return patch_map, summary


def parse_binary_zplugin(
    pkg_path: Path,
    *,
    base_path: Path | None = None,
    base_size_override: int | None = None,
) -> tuple[dict[str, object], dict[str, object]]:
    blob = pkg_path.read_bytes()
    if len(blob) < ZPLUGIN_HEADER_SIZE:
        raise ValueError(f"{pkg_path.name}: file too small to be a v6 .zplugin header")

    (
        magic,
        version,
        header_size,
        record_size,
        _reserved,
        count,
        region_id,
        _fw,
        _flags,
        _vendor_raw,
        _model_raw,
        region_length,
        rec_off,
        data_off,
        file_len,
        _pkg_id,
        old_hash,
        exp_hash,
        body_hash,
    ) = struct.unpack_from(ZPLUGIN_HEADER_FMT, blob)

    if magic != ZPLUGIN_MAGIC:
        raise ValueError(f"{pkg_path.name}: invalid magic (expected ZPLUGIN)")
    if version != ZPLUGIN_VERSION or header_size != ZPLUGIN_HEADER_SIZE or record_size != ZPLUGIN_RECORD_SIZE:
        raise ValueError(
            f"{pkg_path.name}: unsupported .zplugin header "
            f"(version={version}, header_size={header_size}, record_size={record_size})"
        )
    if file_len != len(blob):
        raise ValueError(f"{pkg_path.name}: file length mismatch (header={file_len}, actual={len(blob)})")
    if hashlib.sha256(blob[ZPLUGIN_HEADER_SIZE:]).digest() != body_hash:
        raise ValueError(f"{pkg_path.name}: package body SHA-256 mismatch")
    if region_length <= 0:
        raise ValueError(f"{pkg_path.name}: region length must be positive")
    if base_size_override is not None and base_size_override != region_length:
        raise ValueError(
            f"--base-size ({base_size_override}) does not match .zplugin region length ({region_length})"
        )
    if count == 0:
        raise ValueError(f"{pkg_path.name}: package contains zero patch records")

    rec_end = rec_off + count * ZPLUGIN_RECORD_SIZE
    if rec_off < ZPLUGIN_HEADER_SIZE or rec_end > len(blob):
        raise ValueError(f"{pkg_path.name}: record table extends beyond file bounds")
    if data_off < rec_end or data_off > len(blob):
        raise ValueError(f"{pkg_path.name}: literal data section offset is invalid")

    if base_path is None:
        raise ValueError(
            "binary .zplugin v6 packages store pre-image CRC32s rather than raw expect_hex; "
            "pass --base <stock_image> to extract and verify expect_hex"
        )
    if not base_path.is_file():
        raise ValueError("--base must be a regular file")
    base_bytes = base_path.read_bytes()
    if len(base_bytes) != region_length:
        raise ValueError(
            f"--base size mismatch: expected {region_length}, got {len(base_bytes)}"
        )
    base_sha256 = hashlib.sha256(base_bytes).hexdigest()
    expected_base_sha256 = old_hash.hex()
    if base_sha256 != expected_base_sha256:
        raise ValueError("--base SHA-256 does not match .zplugin old_hash")

    hunks: list[PatchHunk] = []
    simulated = bytearray(base_bytes)
    for index in range(count):
        target, size, start, data_at, pre_crc, post_crc = struct.unpack_from(
            ZPLUGIN_RECORD_FMT, blob, rec_off + index * ZPLUGIN_RECORD_SIZE
        )
        if target != region_id or size == 0:
            raise ValueError(f"{pkg_path.name}: record[{index}] has invalid target or zero size")
        if start + size > region_length:
            raise ValueError(
                f"{pkg_path.name}: record[{index}] range {start:#x}..{start + size:#x} is out of bounds"
            )
        if data_at < data_off or data_at + size > len(blob):
            raise ValueError(f"{pkg_path.name}: record[{index}] literal slice is out of file bounds")

        expect_bytes = base_bytes[start : start + size]
        write_bytes = blob[data_at : data_at + size]
        actual_pre = zlib.crc32(expect_bytes) & 0xFFFFFFFF
        if actual_pre != pre_crc:
            raise ValueError(
                f"{pkg_path.name}: record[{index}] at {start:#x} pre-image CRC32 mismatch "
                f"(expected {pre_crc:#010x}, got {actual_pre:#010x})"
            )
        actual_post = zlib.crc32(write_bytes) & 0xFFFFFFFF
        if actual_post != post_crc:
            raise ValueError(
                f"{pkg_path.name}: record[{index}] at {start:#x} post-image CRC32 mismatch "
                f"(expected {post_crc:#010x}, got {actual_post:#010x})"
            )
        simulated[start : start + size] = write_bytes
        hunks.append(
            PatchHunk(
                name=f"rec_{index:04d}_{start:08x}",
                offset=start,
                expect=expect_bytes,
                write=write_bytes,
            )
        )

    expected_out_sha256 = exp_hash.hex()
    actual_out_sha256 = hashlib.sha256(simulated).hexdigest()
    if actual_out_sha256 != expected_out_sha256:
        raise ValueError(f"{pkg_path.name}: simulated output SHA-256 does not match header expected_hash")

    return _build_output(
        "zplugin-v6-binary",
        region_length,
        hunks,
        base_sha256=expected_base_sha256,
        expected_out_sha256=expected_out_sha256,
    )


def _extract_hunk_records(data: dict[str, object]) -> tuple[str | None, list[object] | None]:
    for key in HUNK_ARRAY_KEYS:
        if key in data and isinstance(data[key], list):
            return key, data[key]  # type: ignore[return-value]
    for container_key in ("patch_map", "payload"):
        nested = data.get(container_key)
        if isinstance(nested, dict):
            for key in HUNK_ARRAY_KEYS:
                if key in nested and isinstance(nested[key], list):
                    return f"{container_key}.{key}", nested[key]  # type: ignore[return-value]
    return None, None


def _parse_manifest_sidecar(
    manifest_path: Path,
    data: dict[str, object],
    *,
    base_path: Path | None,
    base_size_override: int | None,
) -> tuple[dict[str, object], dict[str, object]]:
    package_name = data.get("package")
    if not isinstance(package_name, str) or not package_name.strip():
        raise ValueError(f"{manifest_path.name}: package manifest is missing a valid 'package' filename")

    pkg_path = Path(package_name)
    if not pkg_path.is_absolute():
        pkg_path = manifest_path.parent / pkg_path
    if not pkg_path.is_file():
        raise ValueError(f"{manifest_path.name}: referenced package file not found: {pkg_path}")

    if "package_sha256" in data:
        expected_pkg_sha = parse_sha256(data["package_sha256"], "package_sha256")
        actual_pkg_sha = hashlib.sha256(pkg_path.read_bytes()).hexdigest()
        if actual_pkg_sha != expected_pkg_sha:
            raise ValueError(f"{manifest_path.name}: package_sha256 mismatch for {pkg_path.name}")

    patch_map, summary = parse_binary_zplugin(
        pkg_path,
        base_path=base_path,
        base_size_override=base_size_override,
    )

    region = data.get("region")
    if isinstance(region, dict):
        if "bytes" in region and parse_nonneg_int(region["bytes"], "region.bytes") != patch_map["base_size"]:
            raise ValueError(f"{manifest_path.name}: region.bytes does not match binary package length")
        if "sha256" in region and parse_sha256(region["sha256"], "region.sha256") != patch_map.get("base_sha256"):
            raise ValueError(f"{manifest_path.name}: region.sha256 does not match binary package old_hash")

    if "expected_region_sha256" in data:
        want_out = parse_sha256(data["expected_region_sha256"], "expected_region_sha256")
        if want_out != patch_map.get("expected_out_sha256"):
            raise ValueError(
                f"{manifest_path.name}: expected_region_sha256 does not match binary package expected_hash"
            )

    if isinstance(data.get("records"), int) and not isinstance(data.get("records"), bool):
        if data["records"] != summary["hunk_count"]:
            raise ValueError(
                f"{manifest_path.name}: manifest records count ({data['records']}) "
                f"does not match package ({summary['hunk_count']})"
            )

    summary["source_format"] = "zplugin-manifest-v1+binary"
    return patch_map, summary


def parse_json_zplugin(
    json_path: Path,
    *,
    base_path: Path | None = None,
    base_size_override: int | None = None,
    eg_config: Path = DEFAULT_EG_CONFIG,
) -> tuple[dict[str, object], dict[str, object]]:
    data = read_json_object(json_path)

    array_key, raw_records = _extract_hunk_records(data)
    if raw_records is None:
        if data.get("schema") == "z502-c103-package-manifest/1" or isinstance(data.get("package"), str):
            return _parse_manifest_sidecar(
                json_path,
                data,
                base_path=base_path,
                base_size_override=base_size_override,
            )
        raise ValueError(
            f"{json_path.name}: missing patch hunk array "
            f"(expected one of {', '.join(HUNK_ARRAY_KEYS)})"
        )

    # Determine base_size: CLI override > JSON metadata > config/firmware-c103.json EG size.
    if base_size_override is not None:
        base_size = base_size_override
    elif "base_size" in data:
        base_size = parse_nonneg_int(data["base_size"], "base_size")
    elif "image_size" in data:
        base_size = parse_nonneg_int(data["image_size"], "image_size")
    elif isinstance(data.get("region"), dict) and "bytes" in data["region"]:  # type: ignore[operator]
        base_size = parse_nonneg_int(data["region"]["bytes"], "region.bytes")  # type: ignore[index]
    else:
        base_size = read_default_eg_size(eg_config)

    if base_size <= 0:
        raise ValueError("base_size must be a positive integer")

    base_sha256: str | None = None
    if "base_sha256" in data:
        base_sha256 = parse_sha256(data["base_sha256"], "base_sha256")
    elif "orig_sha256" in data:
        base_sha256 = parse_sha256(data["orig_sha256"], "orig_sha256")
    elif isinstance(data.get("region"), dict) and "sha256" in data["region"]:  # type: ignore[operator]
        base_sha256 = parse_sha256(data["region"]["sha256"], "region.sha256")  # type: ignore[index]

    expected_out_sha256: str | None = None
    if "expected_out_sha256" in data:
        expected_out_sha256 = parse_sha256(data["expected_out_sha256"], "expected_out_sha256")
    elif "expected_region_sha256" in data:
        expected_out_sha256 = parse_sha256(data["expected_region_sha256"], "expected_region_sha256")
    elif isinstance(data.get("patched"), dict) and "sha256" in data["patched"]:  # type: ignore[operator]
        expected_out_sha256 = parse_sha256(data["patched"]["sha256"], "patched.sha256")  # type: ignore[index]

    hunks: list[PatchHunk] = []
    for index, record in enumerate(raw_records):
        label = f"{array_key}[{index}]"
        if not isinstance(record, dict):
            raise ValueError(f"{label} must be a JSON object")

        name_key, name_val = _pick_first(record, HUNK_NAME_KEYS)
        if name_key is not None:
            if not isinstance(name_val, str) or not name_val.strip():
                raise ValueError(f"{label}.{name_key} must be a nonempty string")
            name = name_val
        else:
            name = f"hunk_{index:04d}"

        offset_key, offset_val = _pick_first(record, HUNK_OFFSET_KEYS)
        if offset_key is None:
            raise ValueError(f"{label} is missing an offset field")
        offset = parse_nonneg_int(offset_val, f"{label}.{offset_key}")

        expect_key, expect_val = _pick_first(record, HUNK_EXPECT_KEYS)
        if expect_key is None:
            raise ValueError(f"{label} is missing an expect_hex field")
        expect_bytes = parse_hex_bytes(expect_val, f"{label}.{expect_key}")

        write_key, write_val = _pick_first(record, HUNK_WRITE_KEYS)
        if write_key is None:
            raise ValueError(f"{label} is missing a write_hex field")
        write_bytes = parse_hex_bytes(write_val, f"{label}.{write_key}")

        if len(expect_bytes) != len(write_bytes):
            raise ValueError(f"{label} ({name!r}): expect_hex and write_hex must have equal lengths")

        for size_key in ("size", "length"):
            if size_key in record:
                declared_size = parse_nonneg_int(record[size_key], f"{label}.{size_key}")
                if declared_size != len(write_bytes):
                    raise ValueError(
                        f"{label} ({name!r}): {size_key} ({declared_size}) does not match "
                        f"hex byte length ({len(write_bytes)})"
                    )

        hunks.append(PatchHunk(name=name, offset=offset, expect=expect_bytes, write=write_bytes))

    return _build_output(
        "zplugin-json",
        base_size,
        hunks,
        base_sha256=base_sha256,
        expected_out_sha256=expected_out_sha256,
    )


def convert_zplugin(
    input_path: Path,
    *,
    base_path: Path | None = None,
    base_size: int | None = None,
    eg_config: Path = DEFAULT_EG_CONFIG,
) -> tuple[dict[str, object], dict[str, object]]:
    if not input_path.is_file():
        raise ValueError(f"--input must be a regular file: {input_path}")
    with input_path.open("rb") as stream:
        head = stream.read(len(ZPLUGIN_MAGIC))
    if head == ZPLUGIN_MAGIC:
        return parse_binary_zplugin(
            input_path,
            base_path=base_path,
            base_size_override=base_size,
        )
    return parse_json_zplugin(
        input_path,
        base_path=base_path,
        base_size_override=base_size,
        eg_config=eg_config,
    )


def require_distinct(destination: Path, protected: tuple[Path, ...]) -> None:
    resolved = destination.resolve()
    for path in protected:
        aliases = resolved == path.resolve()
        if not aliases:
            try:
                aliases = destination.samefile(path)
            except FileNotFoundError:
                pass
        if aliases:
            raise ValueError(f"destination {destination} aliases protected path {path}")


def atomic_write_json(destination: Path, payload: dict[str, object], protected: tuple[Path, ...]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    directory = destination.parent.resolve(strict=True)
    target = directory / destination.name
    contents = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    stream = tempfile.NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        require_distinct(target, protected)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def format_summary(summary: dict[str, object]) -> str:
    lines = [
        f"format: {summary['source_format']}",
        f"base_size: {summary['base_size']:,} B",
        f"hunks: {summary['hunk_count']}",
        f"patch_bytes: {summary['total_patch_bytes']:,} B (changed: {summary['bytes_changed']:,} B)",
        f"span: {summary['min_offset']}..{summary['max_end']}",
    ]
    if "nor_units_touched" in summary and "nor_unit_size" in summary:
        unit_size = int(summary["nor_unit_size"])  # type: ignore[arg-type]
        unit_kib = unit_size // 1024 if unit_size % 1024 == 0 else unit_size
        unit_label = f"{unit_kib} KiB" if unit_size % 1024 == 0 else f"{unit_size} B"
        indices = summary.get("nor_unit_indices")
        idx_preview = ""
        if isinstance(indices, list) and indices:
            shown = [f"0x{int(u) * unit_size:x}" for u in indices[:8]]
            suffix = ", ..." if len(indices) > 8 else ""
            idx_preview = f" [{', '.join(shown)}{suffix}]"
        lines.append(f"nor_units: {summary['nor_units_touched']} x {unit_label}{idx_preview}")
        cross = summary.get("cross_unit_hunks")
        if isinstance(cross, list) and cross:
            lines.append(f"cross_unit_hunks: {len(cross)} ({', '.join(str(x) for x in cross[:5])})")
    if summary.get("base_sha256"):
        lines.append(f"base_sha256: {summary['base_sha256']}")
    if summary.get("expected_out_sha256"):
        lines.append(f"expected_out_sha256: {summary['expected_out_sha256']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="path to .zplugin.json descriptor/manifest or v6 .zplugin binary",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="destination path for standard apply_patch_map.py JSON (required unless --summary)",
    )
    parser.add_argument(
        "--base-size",
        type=parse_cli_size,
        help="override base image size in bytes (default: input metadata or config/firmware-c103.json EG size)",
    )
    parser.add_argument(
        "--base",
        type=Path,
        help="read-only stock base image (required when converting a binary v6 .zplugin)",
    )
    parser.add_argument(
        "--eg-config",
        type=Path,
        default=DEFAULT_EG_CONFIG,
        help="firmware config JSON used for default EG base_size",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print conversion summary to stdout",
    )
    parser.add_argument(
        "--nor-unit-size",
        type=parse_cli_size,
        default=Z502_NOR_UNIT_SIZE,
        help="NOR erase unit size in bytes for footprint reporting (default: 65536 / 64 KiB)",
    )
    parser.add_argument(
        "--max-nor-units",
        type=int,
        help="fail if touched NOR erase units exceed this budget (e.g. SAPHIST2/wear gate)",
    )
    args = parser.parse_args(argv)

    if args.output is None and not args.summary:
        parser.error("--output is required unless --summary is set")
    if args.max_nor_units is not None and args.max_nor_units <= 0:
        parser.error("--max-nor-units must be positive")

    protected: list[Path] = [args.input]
    if args.base is not None:
        protected.append(args.base)
    if args.eg_config.exists():
        protected.append(args.eg_config)

    try:
        if args.output is not None:
            require_distinct(args.output, tuple(protected))
        patch_map, summary = convert_zplugin(
            args.input,
            base_path=args.base,
            base_size=args.base_size,
            eg_config=args.eg_config,
        )
        if args.nor_unit_size != Z502_NOR_UNIT_SIZE:
            raw_hunks = [
                PatchHunk(
                    name=str(item["name"]),
                    offset=int(str(item["offset"]), 16),
                    expect=bytes.fromhex(str(item["expect_hex"])),
                    write=bytes.fromhex(str(item["write_hex"])),
                )
                for item in patch_map["hunks"]  # type: ignore[index]
            ]
            summary.update(compute_nor_unit_footprint(raw_hunks, unit_size=args.nor_unit_size))
        if args.max_nor_units is not None:
            touched = int(summary["nor_units_touched"])  # type: ignore[arg-type]
            if touched > args.max_nor_units:
                raise ValueError(
                    f"NOR erase unit budget exceeded: touches {touched} units "
                    f"(limit: {args.max_nor_units}, unit_size={summary['nor_unit_size']} B)"
                )
        if args.output is not None:
            atomic_write_json(args.output, patch_map, tuple(protected))
        if args.summary:
            print(format_summary(summary))
    except (OSError, ValueError, RuntimeError, struct.error) as error:
        parser.exit(1, f"zplugin_to_patchmap: {error}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
