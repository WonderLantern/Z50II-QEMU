#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate an optional external C1.03 EG image for local QEMU use."""

import argparse
import hashlib
import json
from pathlib import Path
from stat import S_ISREG

IDENTITY = Path(__file__).resolve().parents[1] / "config/firmware-c103.json"
CHUNK_SIZE = 1024 * 1024


def check_eg_patch(override: Path | None, *, identity: Path = IDENTITY) -> str:
    """Return a stock/patched summary without exposing the override path or digest."""
    stock = json.loads(identity.read_text(encoding="utf-8"))["fixed_modules"]["eg"]
    expected_size = stock["size"]
    if override is None:
        return f"EG: stock ({expected_size:,} B expected; no override)"

    digest = hashlib.sha256()
    size = 0
    nonzero = False
    try:
        info = override.stat()
        if not S_ISREG(info.st_mode):
            raise ValueError("EG override must be a regular file")
        if info.st_size != expected_size:
            raise ValueError(f"EG override size {info.st_size:,} B; expected {expected_size:,} B")
        with override.open("rb") as image:
            while size < expected_size:
                chunk = image.read(min(CHUNK_SIZE, expected_size - size))
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
                if not nonzero and chunk.count(0) != len(chunk):
                    nonzero = True
            if size != expected_size or image.read(1):
                raise ValueError("EG override size changed during validation")
    except FileNotFoundError:
        raise ValueError("EG override file does not exist") from None
    except OSError:
        raise ValueError("EG override file could not be read") from None

    if not nonzero:
        raise ValueError("EG override is all zero")
    if digest.hexdigest() == stock["sha256"]:
        return f"EG: stock ({size:,} B; SHA-256 matches C1.03)"
    return f"EG: patched ({size:,} B; SHA-256 differs from stock C1.03)"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eg-patch", type=Path, metavar="PATH", help="external EG image")
    args = parser.parse_args(argv)
    try:
        print(check_eg_patch(args.eg_patch))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
