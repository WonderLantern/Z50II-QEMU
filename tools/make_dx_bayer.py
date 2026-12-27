#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate and verify synthetic 5600x3728 14-bit RGGB Bayer fixtures."""

import argparse
import os
from pathlib import Path
import struct

DX_WIDTH = 5600
DX_HEIGHT = 3728
SAMPLE_BITS = 14
WHITE = (1 << SAMPLE_BITS) - 1
NZ9RAW1 = struct.Struct("<8s6I")
BAR_COLORS = (
    (WHITE, WHITE, WHITE), (WHITE, WHITE, 0), (0, WHITE, WHITE), (0, WHITE, 0),
    (WHITE, 0, WHITE), (WHITE, 0, 0), (0, 0, WHITE), (0, 0, 0),
)
TILE = 64
MARK_CELL = 8
FRAME_ID_BITS = 32


def nz9raw1_header():
    return NZ9RAW1.pack(b"NZ9RAW1\0", DX_WIDTH, DX_HEIGHT, SAMPLE_BITS, 0, 0, WHITE)


def pattern_rows(pattern):
    """Reuse the two CFA rows or two checkerboard phases."""
    row_format = struct.Struct(f"<{DX_WIDTH}H")
    if pattern == "checkerboard":
        white_tile = struct.pack("<H", WHITE) * TILE
        black_tile = bytes(len(white_tile))
        repeats = (DX_WIDTH + 2 * TILE - 1) // (2 * TILE)
        row_bytes = row_format.size
        rows = tuple(((left + right) * repeats)[:row_bytes] for left, right in
                     ((white_tile, black_tile), (black_tile, white_tile)))
        for y in range(DX_HEIGHT):
            yield rows[(y // TILE) % 2]
    else:
        colors = [BAR_COLORS[x * len(BAR_COLORS) // DX_WIDTH] for x in range(DX_WIDTH)]
        rows = tuple(row_format.pack(*(rgb[cfa[x % 2]] for x, rgb in enumerate(colors)))
                     for cfa in ((0, 1), (1, 2)))
        for y in range(DX_HEIGHT):
            yield rows[y % 2]


def image_rows(path):
    """Fit a PNG or JPEG to DX and mosaic linearized sRGB as RGGB."""
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ValueError("--image requires Pillow") from exc

    with Image.open(path, formats=["PNG", "JPEG"]) as image:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
    scale = min(DX_WIDTH / rgb.width, DX_HEIGHT / rgb.height)
    size = (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale)))
    fitted = rgb.resize(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (DX_WIDTH, DX_HEIGHT))
    canvas.paste(fitted, ((DX_WIDTH - size[0]) // 2, (DX_HEIGHT - size[1]) // 2))
    pixels = canvas.tobytes()

    def linear_sample(value):
        srgb = value / 255
        linear = srgb / 12.92 if srgb <= 0.04045 else ((srgb + 0.055) / 1.055) ** 2.4
        return round(WHITE * linear)

    samples = [linear_sample(value) for value in range(256)]
    low = bytes(sample & 0xff for sample in samples)
    high = bytes(sample >> 8 for sample in samples)
    row = bytearray(DX_WIDTH * 2)
    for y in range(DX_HEIGHT):
        offset = y * DX_WIDTH * 3
        rgb_row = pixels[offset:offset + DX_WIDTH * 3]
        even = rgb_row[y % 2::6]
        odd = rgb_row[4 + y % 2::6]
        row[0::4] = even.translate(low)
        row[1::4] = even.translate(high)
        row[2::4] = odd.translate(low)
        row[3::4] = odd.translate(high)
        yield bytes(row)


def watermark_rows(rows, frame_id):
    """Put 32 MSB-first 8x8 cells and their inverse at the upper left."""
    cells = (bytes(2 * MARK_CELL), struct.pack("<H", WHITE) * MARK_CELL)
    bits = [(frame_id >> shift) & 1 for shift in reversed(range(FRAME_ID_BITS))]
    mark = b"".join(cells[bit] for bit in bits)
    inverse = b"".join(cells[1 - bit] for bit in bits)
    for y, row in enumerate(rows):
        if y < 2 * MARK_CELL:
            prefix = mark if y < MARK_CELL else inverse
            row = prefix + row[len(prefix):]
        yield row


def write_frame(output, *, pattern="bars", image=None, framed=False, frame_id=None):
    rows = image_rows(image) if image is not None else pattern_rows(pattern)
    if frame_id is not None:
        rows = watermark_rows(rows, frame_id)

    stream = output.open("xb")
    try:
        with stream:
            if framed:
                stream.write(nz9raw1_header())
            stream.writelines(rows)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def verify_frame(path):
    """Check the entire payload and return whether an NZ9RAW1 header is present."""
    payload_bytes = DX_WIDTH * DX_HEIGHT * 2
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        framed = size == payload_bytes + NZ9RAW1.size
        if framed:
            if stream.read(NZ9RAW1.size) != nz9raw1_header():
                raise ValueError("invalid NZ9RAW1 header for the DX profile")
        elif size != payload_bytes:
            raise ValueError(f"expected {payload_bytes} or {payload_bytes + NZ9RAW1.size}"
                             f" bytes, got {size}")

        remaining = payload_bytes
        while remaining:
            count = min(remaining, 1024 * 1024)
            chunk = stream.read(count)
            if len(chunk) != count:
                raise ValueError("truncated Bayer payload")
            # The high byte of each 14-bit little-endian word is at most 0x3f.
            if max(chunk[1::2]) > WHITE >> 8:
                raise ValueError(f"Bayer sample out of range [0, {WHITE}]")
            remaining -= count
        if stream.read(1):
            raise ValueError("trailing bytes after the Bayer payload")
    return framed


def parse_frame_id(value):
    try:
        frame_id = int(value, 16 if value.lower().startswith("0x") else 10)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a decimal or 0x frame ID") from exc
    if not 0 <= frame_id < 1 << FRAME_ID_BITS:
        raise argparse.ArgumentTypeError("frame ID must fit in 32 unsigned bits")
    return frame_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="create a Bayer file")
    action.add_argument("--verify", type=Path, help="verify an existing raw or NZ9RAW1 file")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--pattern", choices=("bars", "checkerboard"), help="default: bars")
    source.add_argument("--image", type=Path, help="import PNG or JPEG with Pillow")
    parser.add_argument("--nz9raw1", action="store_true", help="prepend the NZ9RAW1 header")
    parser.add_argument("--frame-id", type=parse_frame_id, help="overlay a 32-bit frame ID")
    args = parser.parse_args(argv)

    if args.verify and (args.pattern or args.image or args.nz9raw1 or args.frame_id is not None):
        parser.error("--verify takes a file path with no generation options")
    try:
        if args.verify:
            path = args.verify
            framed = verify_frame(path)
            action_name = "Verified"
        else:
            path = args.output
            framed = args.nz9raw1
            write_frame(path, pattern=args.pattern or "bars", image=args.image,
                        framed=framed, frame_id=args.frame_id)
            action_name = "Wrote"
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    layout = "NZ9RAW1" if framed else "raw u16 LE"
    print(f"{action_name} {path} ({DX_WIDTH}x{DX_HEIGHT}, {SAMPLE_BITS}-bit RGGB, {layout})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
