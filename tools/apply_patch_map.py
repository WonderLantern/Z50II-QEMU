#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Apply a JSON patch map to a read-only binary image and verify the result."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Hunk:
    label: str
    offset: int
    expected: bytes
    replacement: bytes

    @property
    def end(self) -> int:
        return self.offset + len(self.expected)


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def read_json_object(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return data


def parse_sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ValueError(f"{label} must be a 64-digit SHA-256 hex string")
    return value.lower()


def parse_hex(value: object, label: str) -> bytes:
    if (
        not isinstance(value, str)
        or len(value) % 2
        or not re.fullmatch(r"[0-9a-fA-F]+", value)
    ):
        raise ValueError(f"{label} must be a nonempty hex string of complete bytes")
    return bytes.fromhex(value)


def parse_hunks(records: object, base_size: int) -> list[Hunk]:
    if not isinstance(records, list):
        raise ValueError("hunks must be a JSON array")

    hunks = []
    for index, record in enumerate(records):
        label = f"hunks[{index}]"
        if not isinstance(record, dict):
            raise ValueError(f"{label} must be a JSON object")
        if "name" in record:
            name = record["name"]
            if not isinstance(name, str):
                raise ValueError(f"{label}.name must be a string")
            label += f" ({name!r})"

        offset = record.get("offset")
        if isinstance(offset, str) and re.fullmatch(r"0[xX][0-9a-fA-F]+", offset):
            offset = int(offset, 16)
        if type(offset) is not int or offset < 0:
            raise ValueError(f"{label}.offset must be a nonnegative integer or 0x hex string")

        expected = parse_hex(record.get("expect_hex"), f"{label}.expect_hex")
        replacement = parse_hex(record.get("write_hex"), f"{label}.write_hex")
        if len(expected) != len(replacement):
            raise ValueError(f"{label}: expect_hex and write_hex must have equal lengths")
        hunk = Hunk(label, offset, expected, replacement)
        if hunk.end > base_size:
            raise ValueError(f"{label}: range {offset:#x}..{hunk.end:#x} is out of bounds")
        hunks.append(hunk)

    hunks.sort(key=lambda hunk: hunk.offset)
    for previous, current in zip(hunks, hunks[1:]):
        if current.offset < previous.end:
            raise ValueError(f"overlapping hunks: {previous.label} and {current.label}")
    return hunks


def check_eg_metadata(config: Path, image: bytearray, output_sha256: str) -> str:
    """Match eg_patch_check's size and stock/patched checks on an in-memory image."""
    try:
        stock = read_json_object(config)["fixed_modules"]["eg"]
        size = stock["size"]
        digest = parse_sha256(stock["sha256"], "EG config sha256")
    except (KeyError, TypeError) as error:
        raise ValueError("EG config must define fixed_modules.eg.size and sha256") from error

    if type(size) is not int or size <= 0:
        raise ValueError("EG config size must be a positive integer")
    if len(image) != size:
        raise ValueError(f"EG output size {len(image):,} B; expected {size:,} B")
    if image.count(0) == size:
        raise ValueError("EG output is all zero")
    if output_sha256 == digest:
        return f"EG: stock ({size:,} B; SHA-256 matches C1.03)"
    return f"EG: patched ({size:,} B; SHA-256 differs from stock C1.03)"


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


def atomic_write(destination: Path, contents: bytes | bytearray, protected: tuple[Path, ...]) -> None:
    # A sibling temp file keeps the final replacement on the same filesystem.
    directory = destination.parent.resolve(strict=True)
    target = directory / destination.name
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


def prepare_image(base: Path, patch_map: Path) -> tuple[bytearray, dict]:
    spec = read_json_object(patch_map)
    base_size = spec.get("base_size")
    if type(base_size) is not int or base_size < 0:
        raise ValueError("base_size must be a nonnegative integer")
    hunks = parse_hunks(spec.get("hunks"), base_size)
    digests = {
        key: parse_sha256(spec[key], key)
        for key in ("base_sha256", "expected_out_sha256")
        if key in spec
    }

    if not base.is_file():
        raise ValueError("--base must be a regular file")
    image = bytearray(base.read_bytes())
    if len(image) != base_size:
        raise ValueError(f"base_size mismatch: expected {base_size}, got {len(image)}")
    base_sha256 = hashlib.sha256(image).hexdigest()
    if "base_sha256" in digests and base_sha256 != digests["base_sha256"]:
        raise ValueError("base_sha256 mismatch")

    for hunk in hunks:
        if image[hunk.offset:hunk.end] != hunk.expected:
            raise ValueError(f"{hunk.label}: expect_hex mismatch at {hunk.offset:#x}")

    bytes_changed = 0
    for hunk in hunks:
        bytes_changed += sum(old != new for old, new in zip(hunk.expected, hunk.replacement))
        image[hunk.offset:hunk.end] = hunk.replacement

    output_sha256 = hashlib.sha256(image).hexdigest()
    if "expected_out_sha256" in digests and output_sha256 != digests["expected_out_sha256"]:
        raise ValueError("expected_out_sha256 mismatch")
    return image, {
        "base_sha256": base_sha256,
        "output_sha256": output_sha256,
        "hunk_count": len(hunks),
        "bytes_changed": bytes_changed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="read-only source image")
    parser.add_argument("--patch-map", type=Path, required=True, help="JSON patch map")
    parser.add_argument("--output", type=Path, help="output image (ignored with --verify-only)")
    parser.add_argument("--verify-only", action="store_true", help="validate without writing an image")
    parser.add_argument("--json-out", type=Path, help="write a JSON report on success")
    parser.add_argument("--check-eg-config", type=Path, help="check result against EG size and stock digest")
    args = parser.parse_args(argv)
    output = None if args.verify_only else args.output
    if not args.verify_only and output is None:
        parser.error("--output is required unless --verify-only is set")

    protected = (args.base, args.patch_map)
    if args.check_eg_config is not None:
        protected += (args.check_eg_config,)

    try:
        if output is not None:
            require_distinct(output, protected)
        if args.json_out is not None:
            report_protected = protected if output is None else (*protected, output)
            require_distinct(args.json_out, report_protected)

        image, report = prepare_image(args.base, args.patch_map)
        if args.check_eg_config is not None:
            print(check_eg_metadata(args.check_eg_config, image, report["output_sha256"]))
        report["status"] = "verified" if args.verify_only else "applied"
        if output is not None:
            output_protected = protected if args.json_out is None else (*protected, args.json_out)
            atomic_write(output, image, output_protected)
        if args.json_out is not None:
            contents = (json.dumps(report, indent=2) + "\n").encode("utf-8")
            atomic_write(args.json_out, contents, report_protected)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"apply_patch_map: {error}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
