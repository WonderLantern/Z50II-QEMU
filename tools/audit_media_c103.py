#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Audit DX JPG and NEF files offline. Reports separate container and pixel results."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from io import BytesIO
import json
import math
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

if __package__:
    from .make_dx_bayer import DX_WIDTH, DX_HEIGHT, SAMPLE_BITS
else:
    from make_dx_bayer import DX_WIDTH, DX_HEIGHT, SAMPLE_BITS


SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
SCAN_END = re.compile(rb"\xff+([^\x00\xff\xd0-\xd7])")
RESTART = re.compile(rb"\xff+([\xd0-\xd7])")
JPEG_ZIGZAG = [(x, diagonal - x) for diagonal in range(15)
               for x in sorted(range(max(0, diagonal - 7), min(7, diagonal) + 1),
                               reverse=diagonal % 2 == 1)]
IDCT = tuple(tuple(math.cos((2 * x + 1) * u * math.pi / 16) / (math.sqrt(2) if u == 0 else 1)
                   for u in range(8)) for x in range(8))
TIFF_TYPE_SIZES = dict(enumerate((1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8, 4), 1))
NIKON_COMPRESSED = 0x8799
DX_JPG_WIDTH = 5568
DX_JPG_HEIGHT = 3712
DEFAULT_JPG_GEOMETRIES = ((DX_JPG_WIDTH, DX_JPG_HEIGHT), (DX_WIDTH, DX_HEIGHT))


@dataclass
class Jpeg:
    frame: bytes
    mode: int
    segments: list
    scans: list
    end_offset: int = 0
    segment_offsets: list = field(default_factory=list)

    @property
    def size(self):
        height, width = struct.unpack_from(">HH", self.frame, 1)
        return width, height


def parse_jpeg(data, *, allow_trailing=False):
    if not data.startswith(b"\xff\xd8") or (not allow_trailing and not data.endswith(b"\xff\xd9")):
        raise ValueError("JPEG needs SOI and EOI markers")
    pos = 2
    frame, mode = b"", 0
    segments, segment_offsets, scans = [], [], []
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ValueError("invalid JPEG marker boundary")
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise ValueError("truncated JPEG marker")
        marker = data[pos]
        pos += 1
        if marker == 0xD9:
            if (not allow_trailing and pos != len(data)) or not frame or not scans:
                raise ValueError("unexpected EOI or missing JPEG frame/scan")
            return Jpeg(frame, mode, segments, scans, end_offset=pos, segment_offsets=segment_offsets)
        if marker < 0xC0 or marker == 0xD8 or 0xD0 <= marker <= 0xD7 or pos + 2 > len(data):
            raise ValueError("invalid standalone JPEG marker")
        length = int.from_bytes(data[pos:pos + 2], "big")
        if length < 2 or pos + length > len(data) - 2:
            raise ValueError("truncated JPEG marker segment")
        seg_start = pos + 2
        segment = data[seg_start:pos + length]
        pos += length
        if marker in SOF:
            if frame or len(segment) < 6 or not segment[5] or len(segment) != 6 + 3 * segment[5]:
                raise ValueError("invalid JPEG frame header")
            if not all(struct.unpack_from(">HH", segment, 1)):
                raise ValueError("zero JPEG dimension")
            if len(set(segment[6::3])) != segment[5]:
                raise ValueError("duplicate JPEG frame component")
            frame, mode = segment, marker
        if marker == 0xDA:
            if not frame or len(segment) < 4 or not segment[0] or len(segment) != 4 + 2 * segment[0]:
                raise ValueError("invalid JPEG scan header")
            ids = segment[1:1 + 2 * segment[0]:2]
            if len(set(ids)) != len(ids) or not set(ids).issubset(frame[6::3]):
                raise ValueError("unknown or duplicate JPEG scan component")
            end = SCAN_END.search(data, pos)
            if end is None or end.start() == pos:
                raise ValueError("empty or unterminated JPEG scan")
            scans.append((segment, pos, end.start()))
            pos = end.start()
        elif not scans:
            segments.append((marker, segment))
            segment_offsets.append(seg_start)
    raise ValueError("missing JPEG EOI")


class ScanBits:
    def __init__(self, data):
        self.data = data
        self.pos = self.buffer = self.count = 0

    def read(self, count):
        if count == 0:
            return 0
        while self.count < count:
            if self.pos == len(self.data):
                raise ValueError("truncated JPEG entropy data")
            self.buffer = (self.buffer << 8) | self.data[self.pos]
            self.pos += 1
            self.count += 8
        self.count -= count
        value = self.buffer >> self.count
        self.buffer &= (1 << self.count) - 1
        return value

    def huffman(self, table):
        code = 1
        for _ in range(16):
            code = (code << 1) | self.read(1)
            if code in table:
                return table[code]
        raise ValueError("invalid JPEG Huffman code")

    def signed(self, count):
        value = self.read(count)
        if count and value < 1 << (count - 1):
            return value - (1 << count) + 1
        return value

    def finish(self):
        if self.pos != len(self.data) or self.buffer != (1 << self.count) - 1:
            raise ValueError("extra JPEG entropy data or invalid padding")


def jpeg_tables(segments):
    quantizers, huffman = {}, {}
    interval = 0
    for marker, data in segments:
        pos = 0
        if marker == 0xDB:
            while pos < len(data):
                table_id = data[pos]
                values = data[pos + 1:pos + 65]
                if table_id > 3 or len(values) != 64 or 0 in values:
                    raise ValueError("invalid baseline JPEG quantization table")
                quantizers[table_id] = values
                pos += 65
        if marker == 0xC4:
            while pos < len(data):
                table_id = data[pos]
                lengths = data[pos + 1:pos + 17]
                pos += 17
                if table_id not in (0, 1, 2, 3, 16, 17, 18, 19) or len(lengths) != 16:
                    raise ValueError("invalid JPEG Huffman table")
                code, table = 1, {}
                for length, count in enumerate(lengths, 1):
                    code <<= 1
                    if code + count >= 1 << (length + 1) or pos + count > len(data):
                        raise ValueError("overfull or truncated JPEG Huffman table")
                    for value in data[pos:pos + count]:
                        table[code] = value
                        code += 1
                    pos += count
                huffman[table_id] = table
        if marker == 0xDD:
            if len(data) != 2:
                raise ValueError("invalid JPEG restart interval")
            interval = int.from_bytes(data, "big")
    return quantizers, huffman, interval


def jpeg_block(bits, dc_table, ac_table, predictor, measure):
    category = bits.huffman(dc_table)
    if category > 11:
        raise ValueError("invalid baseline JPEG DC magnitude")
    predictor += bits.signed(category)
    index, ac = 1, []
    while index < 64:
        symbol = bits.huffman(ac_table)
        if symbol == 0:
            break
        if symbol == 0xF0:
            index += 16
            if index > 64:
                raise ValueError("JPEG coefficient run exceeds block")
            continue
        run, category = divmod(symbol, 16)
        index += run
        if index >= 64 or not 1 <= category <= 10:
            raise ValueError("invalid baseline JPEG AC coefficient")
        value = bits.signed(category)
        if measure:
            ac.append((index, value))
        index += 1
    return predictor, ac


def block_varies(dc, ac, quantizer, width, height, reference):
    level = dc * quantizer[0] / 8 + 128
    if not ac:
        first = min(255, max(0, math.floor(level + 0.5)))
        return (reference is not None and first != reference), first
    terms = [(JPEG_ZIGZAG[index], value * quantizer[index] / 4) for index, value in ac]
    for y in range(height):
        for x in range(width):
            spatial = level + sum(value * IDCT[x][u] * IDCT[y][v] for (u, v), value in terms)
            sample = min(255, max(0, math.floor(spatial + 0.5)))
            if reference is None:
                reference = sample
            elif sample != reference:
                return True, reference
    return False, reference


def baseline_supported(jpeg):
    if jpeg.mode != 0xC0 or jpeg.frame[0] != 8 or len(jpeg.scans) != 1:
        return False
    scan = jpeg.scans[0][0]
    return scan[0] == jpeg.frame[5] and scan[-3:] == b"\x00\x3f\x00"


def baseline_variance(data, jpeg, *, measure_variance=True):
    """Validate baseline Huffman data and optionally measure visible component variance."""
    frame = jpeg.frame
    scan, start, end = jpeg.scans[0]
    quantizers, huffman, interval = jpeg_tables(jpeg.segments)
    components = {key: (sample >> 4, sample & 15, table)
                  for key, sample, table in zip(frame[6::3], frame[7::3], frame[8::3])}
    if any(not 1 <= h <= 4 or not 1 <= v <= 4 for h, v, _ in components.values()):
        raise ValueError("invalid JPEG sampling factor")
    if len(components) == 1:
        key = next(iter(components))
        components[key] = (1, 1, components[key][2])
    max_h = max(h for h, _, _ in components.values())
    max_v = max(v for _, v, _ in components.values())
    width, height = jpeg.size
    columns, rows = math.ceil(width / (8 * max_h)), math.ceil(height / (8 * max_v))
    order = []
    for key, tables in zip(scan[1:-3:2], scan[2:-3:2]):
        h, v, quantizer = components[key]
        try:
            order.append((key, h, v, quantizers[quantizer], huffman[tables >> 4],
                          huffman[16 + (tables & 15)], math.ceil(width * h / max_h),
                          math.ceil(height * v / max_v)))
        except KeyError as exc:
            raise ValueError("missing JPEG quantization or Huffman table") from exc

    varied = False
    reference = dict.fromkeys(components)
    total_mcus = rows * columns
    restart_markers = RESTART.finditer(data, start, end)
    restart_number = 0
    for first in range(0, total_mcus, interval or total_mcus):
        last = min(first + (interval or total_mcus), total_mcus)
        marker = next(restart_markers, None)
        if last < total_mcus:
            if marker is None or marker[1][0] != 0xD0 + restart_number % 8:
                raise ValueError("missing or out-of-order JPEG restart marker")
        elif marker is not None:
            raise ValueError("unexpected JPEG restart marker")
        stop = marker.start() if marker else end
        bits = ScanBits(data[start:stop].replace(b"\xff\x00", b"\xff"))
        predictors = dict.fromkeys(components, 0)
        for mcu in range(first, last):
            mcu_y, mcu_x = divmod(mcu, columns)
            for key, h, v, q, dc, ac, visible_w, visible_h in order:
                for dy in range(v):
                    for dx in range(h):
                        w = min(8, visible_w - 8 * (mcu_x * h + dx))
                        hgt = min(8, visible_h - 8 * (mcu_y * v + dy))
                        measure = measure_variance and not varied and w > 0 and hgt > 0
                        predictor, detail = jpeg_block(bits, dc, ac, predictors[key], measure)
                        predictors[key] = predictor
                        if measure:
                            varied, reference[key] = block_varies(predictor, detail, q, w, hgt,
                                                                  reference[key])
        bits.finish()
        if marker:
            start = marker.end()
            restart_number += 1
    return varied


class Tiff:
    """Bounds-checked classic TIFF with integer and byte access to IFD tags."""

    def __init__(self, data):
        self.data = memoryview(data)
        self.endian = {b"II": "<", b"MM": ">"}.get(bytes(self.data[:2]))
        if len(data) < 8 or self.endian is None or self.unpack("H", 2) != (42,):
            raise ValueError("invalid classic TIFF header")
        self.first, = self.unpack("I", 4)
        if not self.first:
            raise ValueError("missing TIFF IFD0")

    def unpack(self, fmt, offset):
        return struct.unpack_from(self.endian + fmt, self.data, offset)

    def region(self, start, size):
        if start < 8 or size <= 0 or start + size > len(self.data):
            raise ValueError("TIFF offset/size outside file")
        return self.data[start:start + size]

    def ifd(self, offset):
        self.region(offset, 2)
        entry_count, = self.unpack("H", offset)
        end = offset + 2 + 12 * entry_count
        self.region(offset, end + 4 - offset)
        tags = {}
        for pos in range(offset + 2, end, 12):
            tag, kind, count = self.unpack("HHI", pos)
            if tag in tags or kind not in TIFF_TYPE_SIZES or not count:
                raise ValueError(f"invalid or duplicate TIFF tag {tag:#06x}")
            size = TIFF_TYPE_SIZES[kind] * count
            start = pos + 8 if size <= 4 else self.unpack("I", pos + 8)[0]
            self.region(start, size)
            tags[tag] = (kind, count, start, size)
        next_ifd, = self.unpack("I", end)
        return tags, next_ifd

    def ints(self, tags, tag):
        if tag not in tags:
            return ()
        kind, count, start, _ = tags[tag]
        fmt = {1: "B", 3: "H", 4: "I", 13: "I"}.get(kind)
        if fmt is None or count > 65536:
            raise ValueError(f"invalid integer TIFF tag {tag:#06x}")
        return self.unpack(f"{count}{fmt}", start)

    def scalar(self, tags, tag, default=None):
        values = self.ints(tags, tag)
        if values and len(values) != 1:
            raise ValueError(f"non-scalar TIFF tag {tag:#06x}")
        return values[0] if values else default

    def ascii(self, tags, tag):
        if tag not in tags:
            return None
        kind, count, start, _ = tags[tag]
        if kind != 2:
            raise ValueError(f"non-ASCII TIFF tag {tag:#06x}")
        return bytes(self.data[start:start + min(256, count)]).split(b"\0", 1)[0].decode("ascii", "replace")

    def tree(self):
        image_ifds, metadata_ifds, active = {}, {}, set()

        def visit(offset, metadata=False):
            if offset in active:
                raise ValueError("cyclic TIFF IFD link")
            seen = metadata_ifds if metadata else image_ifds
            if offset in seen:
                return
            if len(image_ifds) + len(metadata_ifds) >= 128:
                raise ValueError("too many TIFF IFDs")
            active.add(offset)
            tags, next_ifd = self.ifd(offset)
            seen[offset] = tags
            for child in self.ints(tags, 330):
                visit(child, metadata)
            for tag in (34665, 34853, 40965):  # Exif, GPS and Interoperability IFDs
                if tag in tags:
                    visit(self.scalar(tags, tag), True)
            if next_ifd:
                visit(next_ifd, metadata)
            active.remove(offset)

        visit(self.first)
        return image_ifds, metadata_ifds


def exif_summary(tiff, images, metadata):
    root = images[tiff.first]
    report = {name: tiff.ascii(root, tag)
              for tag, name in ((271, "make"), (272, "model"), (306, "date_time"))}
    report["orientation"] = tiff.scalar(root, 274)
    exif = metadata.get(tiff.scalar(root, 34665), {})
    report["date_time_original"] = tiff.ascii(exif, 36867)
    report["pixel_x_dimension"] = tiff.scalar(exif, 40962)
    report["pixel_y_dimension"] = tiff.scalar(exif, 40963)
    return {key: value for key, value in report.items() if value is not None}


def check_size(size, expected):
    if (isinstance(expected, tuple) and len(expected) == 2
            and all(isinstance(axis, int) for axis in expected)):
        allowed = (expected,)
    else:
        allowed = tuple(tuple(pair) for pair in expected)
    if tuple(size) not in allowed:
        wanted = " or ".join(f"{w}x{h}" for w, h in allowed)
        raise ValueError(f"expected {wanted}, got {size[0]}x{size[1]}")


def parse_mpf_entries(data, primary_jpeg):
    mpf_tiff_offset = None
    mpf_tiff_data = None
    for (marker, segment), seg_offset in zip(primary_jpeg.segments, primary_jpeg.segment_offsets):
        if marker == 0xE2 and segment.startswith(b"MPF\0"):
            mpf_tiff_offset = seg_offset + 4
            mpf_tiff_data = segment[4:]
            break
    if mpf_tiff_data is None:
        raise ValueError("unexpected trailing bytes after JPEG EOI without MPF index")
    mpf_tiff = Tiff(mpf_tiff_data)
    tags, _ = mpf_tiff.ifd(mpf_tiff.first)
    if 0xB002 not in tags:
        raise ValueError("missing MPF index tag 0xB002")
    kind, count, start, byte_size = tags[0xB002]
    if kind != 7 or byte_size < 16 or byte_size % 16 != 0:
        raise ValueError("invalid MPF entry table tag 0xB002")
    entry_count = byte_size // 16
    declared = mpf_tiff.scalar(tags, 0xB001)
    if declared is not None and declared != entry_count:
        raise ValueError("MPF image count does not match MP entry table")
    entries = []
    for idx in range(entry_count):
        _attr, size, rel_offset, _dep1, _dep2 = mpf_tiff.unpack("IIIHH", start + idx * 16)
        if size <= 0:
            raise ValueError(f"MPF member {idx} has non-positive size")
        if idx == 0:
            if rel_offset != 0:
                raise ValueError("MPF member 0 offset must be 0")
            offset = 0
        else:
            if rel_offset == 0:
                raise ValueError(f"MPF member {idx} offset must be non-zero")
            offset = mpf_tiff_offset + rel_offset
        entries.append((idx, offset, size))
    if entries[0][2] != primary_jpeg.end_offset:
        raise ValueError(
            f"MPF member 0 size {entries[0][2]} does not match primary JPEG EOI {primary_jpeg.end_offset}"
        )
    ordered = sorted(entries, key=lambda item: item[1])
    if ordered[0][0] != 0 or ordered[0][1] != 0:
        raise ValueError("MPF member 0 must start at offset 0")
    cursor = 0
    for idx, offset, size in ordered:
        if offset < cursor:
            raise ValueError(f"MPF member {idx} overlaps previous member")
        if offset + size > len(data):
            raise ValueError(f"MPF member {idx} extends beyond EOF")
        if offset > cursor and any(data[cursor:offset]):
            raise ValueError(f"non-zero padding before MPF member {idx}")
        cursor = offset + size
    if cursor < len(data) and any(data[cursor:]):
        raise ValueError("non-zero trailing bytes after final MPF member")
    members = []
    for idx, offset, size in entries:
        if idx == 0:
            member_jpeg = primary_jpeg
        else:
            member_jpeg = parse_jpeg(data[offset:offset + size])
        members.append((idx, offset, size, member_jpeg))
    return members


def decode_jpeg_member(member_data, member_jpeg, Image, *, expected_size=None, measure_variance=True):
    varied = False
    baseline_checked = False
    if baseline_supported(member_jpeg):
        # Some JPEG decoders recover incomplete scans by filling missing blocks.
        # Validate the MCU count and Huffman data before using any recovered pixels.
        varied = baseline_variance(member_data, member_jpeg, measure_variance=measure_variance and Image is None)
        baseline_checked = True
    elif Image is None:
        raise ValueError("install Pillow to decode this JPEG format (fallback uses baseline single-scan)")
    if Image is not None:
        with Image.open(BytesIO(member_data), formats=["JPEG"]) as image:
            image.load()
            check_size(image.size, expected_size if expected_size is not None else member_jpeg.size)
            if measure_variance:
                varied = any(low < high for low, high in image.convert("RGB").getextrema())
    return varied, baseline_checked


def audit_jpg(data, expected, report):
    jpeg = parse_jpeg(data, allow_trailing=True)
    report["dimensions"] = jpeg.size
    check_size(jpeg.size, expected)
    for marker, segment in jpeg.segments:
        if marker == 0xE1 and segment.startswith(b"Exif\0\0"):
            tiff = Tiff(segment[6:])
            report["exif"] = exif_summary(tiff, *tiff.tree())
            break
    if jpeg.end_offset < len(data):
        members = parse_mpf_entries(data, jpeg)
        report["mpf_member_count"] = len(members)
        report["mpf_members"] = [
            {"index": idx, "offset": offset, "size": size,
             "width": mjpeg.size[0], "height": mjpeg.size[1]}
            for idx, offset, size, mjpeg in members
        ]
    else:
        members = [(0, 0, jpeg.end_offset, jpeg)]
    report["structural_pass"] = True
    try:
        from PIL import Image
    except ImportError:
        Image = None
    report["pixel_decoder"] = "Pillow" if Image is not None else "python-baseline"
    primary_varied, baseline_checked = decode_jpeg_member(
        data[:jpeg.end_offset], jpeg, Image, expected_size=expected, measure_variance=True
    )
    if baseline_checked:
        report["entropy_validation"] = "baseline-huffman"
    for idx, offset, size, mjpeg in members[1:]:
        decode_jpeg_member(data[offset:offset + size], mjpeg, Image,
                           expected_size=mjpeg.size, measure_variance=False)
    report["pixel_decode_pass"] = primary_varied
    if not primary_varied:
        raise ValueError("JPEG pixels are uniform")


def payload_ranges(tiff, tags, offset_tag, size_tag, *, allow_empty_placeholder=False):
    offsets, sizes = tiff.ints(tags, offset_tag), tiff.ints(tags, size_tag)
    if len(offsets) != len(sizes):
        raise ValueError("unpaired TIFF payload offsets and byte counts")
    if (allow_empty_placeholder and offsets and
            all(size == 0 and (offset == 0 or 8 <= offset <= len(tiff.data))
                for offset, size in zip(offsets, sizes))):
        return []
    for offset, size in zip(offsets, sizes):
        tiff.region(offset, size)
    return list(zip(offsets, sizes))


def nikon_compression(tiff, images, metadata):
    for tags in (*metadata.values(), images[tiff.first]):
        if 37500 not in tags:
            continue
        _, _, start, size = tags[37500]
        note = tiff.region(start, size)
        if len(note) < 10 or bytes(note[:7]) != b"Nikon\0\x02":
            continue
        # Nikon type 3 offsets are relative to the embedded TIFF header.
        notes = Tiff(tiff.data[start + 10:])
        entries, _ = notes.ifd(notes.first)
        if 0x51 in entries:
            _, _, start51, size51 = entries[0x51]
            if size51 >= 12:
                mode, = notes.unpack("H", start51 + 10)
                if mode:
                    return mode
        return notes.scalar(entries, 0x93)
    return None


def classify_compression(tag, mode, tico):
    if tag == NIKON_COMPRESSED:
        if tico or mode in (13, 14):
            return "he"
        if mode == 3:
            return "lossless"
        if mode in (2, 5, 6, 7, 9, 10):
            return "uncompressed"
        return "nikon_compressed"
    if tag == 1:
        return "uncompressed"
    if tag in (5, 8, 32946, 32773):
        return "lossless"
    return "unknown"


def audit_nef(data, expected, report):
    tiff = Tiff(data)
    images, metadata = tiff.tree()
    report["exif"] = exif_summary(tiff, images, metadata)
    report["image_ifds"] = len(images)
    candidates, previews = [], []
    for offset, tags in images.items():
        bits = tiff.ints(tags, 258)
        photo = tiff.scalar(tags, 262)
        is_raw = (tiff.scalar(tags, 254, 0) == 0 and
                  (photo == 32803 or (bits == (SAMPLE_BITS,) and tiff.scalar(tags, 277, 1) == 1)))
        # C1.03 reserves two reduced-image IFDs with an explicit 0x0
        # geometry and empty placeholder ranges. RAW ranges stay strict.
        placeholder = (not is_raw and tiff.scalar(tags, 254, 0) != 0 and
                       tiff.scalar(tags, 256, 0) == 0 and tiff.scalar(tags, 257, 0) == 0)
        strips = payload_ranges(tiff, tags, 273, 279, allow_empty_placeholder=placeholder)
        tiles = payload_ranges(tiff, tags, 324, 325, allow_empty_placeholder=placeholder)
        embedded = payload_ranges(tiff, tags, 513, 514, allow_empty_placeholder=placeholder)
        if embedded and len(embedded) != 1:
            raise ValueError("invalid JPEG preview offset/count pair")
        if not is_raw and tiff.scalar(tags, 259) in (6, 7):
            embedded += [(start, size) for start, size in strips + tiles
                         if data.startswith(b"\xff\xd8", start)]
        for start, size in embedded:
            jpeg = parse_jpeg(data[start:start + size])
            previews.append({"ifd_offset": offset, "dimensions": jpeg.size, "size": size})
        if is_raw:
            candidates.append((offset, tags, bits, strips, tiles))

    if len(candidates) != 1:
        raise ValueError("expected exactly one full-resolution RAW IFD")
    offset, tags, bits, strips, tiles = candidates[0]
    if bits != (SAMPLE_BITS,):
        raise ValueError(f"expected one {SAMPLE_BITS}-bit RAW sample per pixel, got BitsPerSample={bits}")
    if tiff.scalar(tags, 277, 1) != 1:
        raise ValueError("expected a single RAW sample per pixel")
    width, height = (tiff.scalar(tags, tag, 0) for tag in (256, 257))
    active = tiff.ints(tags, 50829) or (0, 0, height, width)
    if len(active) != 4:
        raise ValueError("invalid RAW ActiveArea")
    top, left, bottom, right = active
    if not (0 <= top < bottom <= height and 0 <= left < right <= width):
        raise ValueError("RAW ActiveArea lies outside the raster")
    report["raw_dimensions"] = (width, height)
    report["dimensions"] = (right - left, bottom - top)
    report["bits_per_sample"] = bits[0]
    check_size(report["dimensions"], expected)
    if not previews:
        raise ValueError("missing embedded JPEG preview")
    report["previews"] = previews

    if bool(strips) == bool(tiles):
        raise ValueError("expected either strips or tiles for the RAW IFD")
    ranges = strips or tiles
    if not any(data.count(0, start, start + size) < size for start, size in ranges):
        raise ValueError("RAW payload is all zero")
    compression = tiff.scalar(tags, 259, 1)
    size = sum(size for _, size in ranges)
    if compression == 1 and size < ((width * SAMPLE_BITS + 7) // 8) * height:
        raise ValueError("uncompressed RAW payload is shorter than the raster")
    start, length = ranges[0]
    tico = length >= 4 and data.startswith(b"\xff\x10\xff\x50", start)
    mode = nikon_compression(tiff, images, metadata)
    report.update(raw_ifd_offset=offset, raw_payload_bytes=size, compression_tag=compression,
                  nikon_nef_compression=mode, compression=classify_compression(compression, mode, tico),
                  codec="TicoRAW" if tico and compression == NIKON_COMPRESSED else None,
                  structural_pass=True)
    return active


def array_variance(pixels, active, report):
    import numpy as np

    width, height = report["dimensions"]
    top, left, bottom, right = active
    if pixels.shape == report["raw_dimensions"][::-1]:
        pixels = pixels[top:bottom, left:right]
    if pixels.shape != (height, width) or pixels.dtype.kind not in "ui":
        raise ValueError(f"unexpected decoded RAW shape or type: {pixels.shape} {pixels.dtype}")
    if int(pixels.min()) < 0 or int(pixels.max()) >= 1 << SAMPLE_BITS:
        raise ValueError(f"decoded samples outside {SAMPLE_BITS}-bit range")
    return any(np.ptp(pixels[y::2, x::2]) > 0
               for y in range(min(2, height)) for x in range(min(2, width)))


def external_variance(path, executable, report):
    """The decoder receives INPUT.NEF OUTPUT.u16le and emits the active Bayer raster."""
    width, height = report["dimensions"]
    with tempfile.TemporaryDirectory(prefix="nef-decode-") as directory:
        raster = Path(directory) / "active.u16le"
        result = subprocess.run([str(executable), str(path.resolve()), str(raster)], timeout=120,
                                capture_output=True, text=True, errors="replace")
        if result.returncode:
            raise ValueError(f"decoder exited {result.returncode}: {result.stderr.strip()[-512:]}")
        if raster.stat().st_size != 2 * width * height:
            raise ValueError("decoder output size differs from active RAW raster")
        row_format = struct.Struct(f"<{width}H")
        references = [None, None]
        varied = False
        with raster.open("rb") as stream:
            for y in range(height):
                row = row_format.unpack(stream.read(row_format.size))
                if max(row) >= 1 << SAMPLE_BITS:
                    raise ValueError(f"decoded samples outside {SAMPLE_BITS}-bit range")
                if not varied:
                    parity = y % 2
                    if references[parity] is None:
                        references[parity] = row[:2]
                    varied = any(value != references[parity][x % 2] for x, value in enumerate(row))
    return varied


def decode_nef(path, active, report, decoder, executable):
    if decoder == "none":
        report["pixel_decode_status"] = "skipped"
        return
    if executable:
        decoder = "external"
    elif decoder == "auto":
        decoder = "tifffile" if report["compression_tag"] == 1 else "rawpy"
    report["pixel_decoder"] = decoder
    try:
        if decoder == "external":
            varied = external_variance(path, executable, report)
        elif decoder == "rawpy":
            import rawpy

            # Older LibRaw can dispatch HE to the legacy decoder and return garbage pixels.
            if report["compression"] == "he" and rawpy.libraw_version <= (0, 22, 2):
                raise ImportError("HE needs a capable LibRaw build or --nef-decoder-exe")
            with rawpy.imread(str(path)) as raw:
                varied = array_variance(raw.raw_image, active, report)
        else:
            import tifffile

            with tifffile.TiffFile(path) as tif:
                pending = list(tif.pages)
                while pending:
                    page = pending.pop()
                    if page.offset == report["raw_ifd_offset"]:
                        varied = array_variance(page.asarray(), active, report)
                        break
                    if page.pages is not None:
                        pending.extend(page.pages)
                else:
                    raise ValueError("decoder did not find the RAW IFD")
    except ImportError as exc:
        report.update(pixel_decode_status="unavailable", pixel_decode_error=str(exc))
    except Exception as exc:
        # Optional decoders have different exception types for unsupported or corrupt files.
        report.update(pixel_decode_pass=False, pixel_decode_status="error", pixel_decode_error=str(exc))
    else:
        report.update(pixel_decode_pass=varied, pixel_decode_status="passed" if varied else "degenerate")
        if not varied:
            report["pixel_decode_error"] = "RAW pixels are uniform within every Bayer phase"


def audit_file(path, expected, decoder, executable, expected_jpg=None):
    kind = "nef" if path.suffix.lower() == ".nef" else "jpg"
    report = {"path": str(path), "kind": kind, "structural_pass": False, "pixel_decode_pass": None}
    try:
        data = path.read_bytes()
        if kind == "jpg":
            audit_jpg(data, expected_jpg if expected_jpg is not None else expected, report)
        else:
            active = audit_nef(data, expected, report)
            decode_nef(path, active, report, decoder, executable)
    except (OSError, ValueError, struct.error) as exc:
        report["error"] = str(exc)
        if kind == "jpg" and report["structural_pass"]:
            report["pixel_decode_pass"] = False
    return report


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("expected a non-negative integer")
    return number


def geometry(value):
    try:
        width, height = map(int, value.lower().replace("×", "x").split("x"))
        if not (0 < width <= 65535 and 0 < height <= 65535):
            raise ValueError
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected positive WIDTHxHEIGHT (up to 65535 per axis)") from exc
    return width, height


def media_paths(inputs):
    paths = set()
    for path in inputs:
        if path.is_dir():
            children = path.rglob("*")
        elif path.is_file() and path.suffix.lower() in (".jpg", ".jpeg", ".nef"):
            children = (path,)
        else:
            raise ValueError(f"expected a media file or directory: {path}")
        paths.update(child.resolve() for child in children
                     if child.suffix.lower() in (".jpg", ".jpeg", ".nef") and child.is_file())
    return sorted(paths)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+", help="media files or recursive export directories")
    parser.add_argument("--expected-geometry", type=geometry, default=None,
                        metavar="WIDTHxHEIGHT")
    parser.add_argument("--expected-jpg-geometry", type=geometry, default=None,
                        metavar="WIDTHxHEIGHT")
    parser.add_argument("--min-jpg", type=nonnegative, default=0)
    parser.add_argument("--min-nef", type=nonnegative, default=0)
    parser.add_argument("--max-jpg", type=nonnegative)
    decoder = parser.add_mutually_exclusive_group()
    decoder.add_argument("--nef-decoder", choices=("auto", "rawpy", "tifffile", "none"), default="auto")
    decoder.add_argument("--nef-decoder-exe", type=Path, help="decoder accepting INPUT.NEF OUTPUT.u16le")
    parser.add_argument("--require-nef-pixels", action="store_true", help="require nonuniform decoded RAW")
    parser.add_argument("--json-out", type=Path, help="new JSON report path (or stdout when omitted)")
    args = parser.parse_args(argv)
    if args.max_jpg is not None and args.max_jpg < args.min_jpg:
        parser.error("--max-jpg is smaller than --min-jpg")

    expected_nef = args.expected_geometry or (DX_WIDTH, DX_HEIGHT)
    if args.expected_jpg_geometry is not None:
        expected_jpg = (args.expected_jpg_geometry,)
    elif args.expected_geometry is not None:
        expected_jpg = (args.expected_geometry,)
    else:
        expected_jpg = DEFAULT_JPG_GEOMETRIES

    errors, rows = [], []
    try:
        paths = media_paths(args.inputs)
        if args.json_out is not None and args.json_out.suffix.lower() in (".jpg", ".jpeg", ".nef"):
            parser.error("--json-out must use a report filename")
        rows = [audit_file(path, expected_nef, args.nef_decoder, args.nef_decoder_exe,
                           expected_jpg=expected_jpg)
                for path in paths]
    except (OSError, ValueError) as exc:
        errors.append(str(exc))

    jpg_count = sum(row["kind"] == "jpg" for row in rows)
    nef_count = len(rows) - jpg_count
    if not rows:
        errors.append("no JPG or NEF files found")
    if jpg_count < args.min_jpg:
        errors.append(f"found {jpg_count} JPG, minimum is {args.min_jpg}")
    if nef_count < args.min_nef:
        errors.append(f"found {nef_count} NEF, minimum is {args.min_nef}")
    if args.max_jpg is not None and jpg_count > args.max_jpg:
        errors.append(f"found {jpg_count} JPG, maximum is {args.max_jpg}")
    for row in rows:
        if not row["structural_pass"]:
            errors.append(f"{row['path']}: container check failed")
        elif ((row["kind"] == "jpg" or args.require_nef_pixels
               or row.get("pixel_decode_status") == "degenerate") and not row["pixel_decode_pass"]):
            errors.append(f"{row['path']}: pixel check failed")
    report = {"pass": not errors, "expected_geometry": expected_nef,
              "expected_jpg_geometry": list(expected_jpg),
              "jpg_count": jpg_count, "nef_count": nef_count, "files": rows, "errors": errors}
    rendered = json.dumps(report, indent=2) + "\n"
    try:
        if args.json_out is None:
            print(rendered, end="")
        else:
            with args.json_out.open("x", encoding="utf-8") as stream:
                stream.write(rendered)
    except OSError as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
