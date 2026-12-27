# SPDX-License-Identifier: GPL-2.0-or-later
"""Self-contained FAT32, JPEG and TIFF/NEF fixtures for the offline tools."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_media_c103 as audit
import sd_export


SIZE = (5600, 3728)


def jpeg(width, height, uniform=False, exif=None, app2=None):
    """Build an 8-bit grayscale baseline JPEG with DC-only blocks."""
    def segment(marker, data):
        return bytes((0xFF, marker)) + struct.pack(">H", len(data) + 2) + data

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))  # 00 -> 0, 01 -> 11
    ac = bytes((16, 1)) + bytes(15) + bytes(1)  # 0 -> EOB
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    top = 0 if uniform else blocks // 2
    # DC difference -1024 maps to 01111111111 for the first black block.
    bits = "000" * top + "01011111111110" + "000" * (blocks - top - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    app1 = segment(0xE1, b"Exif\0\0" + exif) if exif else b""
    app2_seg = segment(0xE2, app2) if app2 else b""
    return b"\xff\xd8" + app1 + app2_seg + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def mpf_jpeg(primary_size, previews, *, endian="<", gaps=None, tail_padding=b"",
             exif=None, corrupt_entry=None):
    """Build a synthetic Nikon MPF multi-picture JPEG with APP2 MPF\0 index."""
    member_count = 1 + len(previews)
    table_offset = 50  # 8-byte TIFF header + 42-byte 3-entry IFD
    app2_size = 4 + table_offset + 16 * member_count
    placeholder = jpeg(*primary_size, exif=exif, app2=b"MPF\0" + bytes(app2_size - 4))
    app1_len = (4 + 6 + len(exif)) if exif else 0
    mpf_tiff_offset = 2 + app1_len + 4 + 4  # SOI + APP1 + APP2 header + "MPF\0"
    gap_list = list(gaps) if gaps is not None else [b""] * len(previews)
    entries = [(0x00030000, len(placeholder), 0)]
    cursor = len(placeholder)
    for idx, (preview, gap) in enumerate(zip(previews, gap_list), 1):
        cursor += len(gap)
        size = len(preview)
        rel_offset = cursor - mpf_tiff_offset
        if corrupt_entry == "oob" and idx == len(previews):
            size += 64
        elif corrupt_entry == "overlap" and idx == len(previews):
            rel_offset = max(1, rel_offset - 8)
        entries.append((0x00010002, size, rel_offset))
        cursor += len(preview)

    header = (b"II" if endian == "<" else b"MM") + struct.pack(endian + "HI", 42, 8)
    version_word, = struct.unpack(endian + "I", b"0100")
    ifd = tiff_ifd(endian, [
        (0xB000, 7, 4, version_word),
        (0xB001, 4, 1, member_count),
        (0xB002, 7, 16 * member_count, table_offset),
    ])
    table = b"".join(struct.pack(endian + "IIIHH", attr, size, rel_off, 0, 0)
                     for attr, size, rel_off in entries)
    primary = jpeg(*primary_size, exif=exif, app2=b"MPF\0" + header + bytes(ifd) + table)
    assert len(primary) == len(placeholder)
    body = bytearray(primary)
    for preview, gap in zip(previews, gap_list):
        body += gap
        body += preview
    body += tail_padding
    return bytes(body), entries, mpf_tiff_offset


def tiff_ifd(endian, items, next_ifd=0):
    result = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        result += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            result += struct.pack(endian + "H", value) + b"\0\0"
        else:
            result += struct.pack(endian + "I", value)
    result += struct.pack(endian + "I", next_ifd)
    return result


def nef(width, height, *, endian="<", broken=None, mode=13):
    """Classic TIFF thumbnail + RAW SubIFD + Exif IFD + Nikon type 3 MakerNote."""
    header = (b"II" if endian == "<" else b"MM") + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = jpeg(16, 8)
    sensor = b"\xff\x10\xff\x50synthetic\xff\x11" if mode in (13, 14) else b"\x12synthetic"
    pixels = preview + len(thumbnail)
    model = pixels + len(sensor)
    if broken == "zero_raw":
        sensor = bytes(len(sensor))
    model_string = b"NIKON Z50II\0"
    payload = bytearray(model + len(model_string))
    payload[:8] = header

    def place(offset, blob):
        payload[offset:offset + len(blob)] = blob

    place(root, tiff_ifd(endian, [(272, 2, len(model_string), model),
                                  (330, 4, 1, len(payload) - 1 if broken == "subifd" else raw),
                                  (513, 4, 1, preview), (514, 4, 1, len(thumbnail)),
                                  (34665, 4, 1, exif)]))
    place(raw, tiff_ifd(endian, [(254, 4, 1, 0), (256, 4, 1, width), (257, 4, 1, height),
                                 (258, 3, 1, 14), (259, 3, 1, 0x8799), (262, 3, 1, 32803),
                                 (273, 4, 1, pixels), (279, 4, 1, len(sensor))],
                        root if broken == "cycle" else 0))
    makernote = (b"Nikon\0\x02\x10\0\0" + header
                 + tiff_ifd(endian, [(0x51, 7, 12, 26)]) + bytes(10) + struct.pack(endian + "H", mode))
    place(exif, tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail if broken != "preview" else bytes(len(thumbnail)))
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


def directory_entry(name, cluster, size=0, directory=False):
    entry = bytearray(32)
    entry[:11] = name
    entry[11] = 0x10 if directory else 0x20
    struct.pack_into("<H", entry, 20, cluster >> 16)
    struct.pack_into("<HI", entry, 26, cluster & 0xFFFF, size)
    return entry


def fat_image(files, *, partitioned=False, broken=False, long_name=None):
    """A small FAT32-BPB image with fragmented chains and optional MBR."""
    sector = 512
    chains = [[(index * len(files)) + number + 5
               for index in range((len(data) + sector - 1) // sector)]
              for number, data in enumerate(files)]
    last = max(chain[-1] for chain in chains)
    fat_size = (4 * (last + 1) + sector - 1) // sector
    metadata = 1 + fat_size
    sectors = metadata + last - 1
    image = bytearray(sector * sectors)
    image[:3] = b"\xeb\x58\x90"
    image[3:11] = b"MSWIN4.1"
    struct.pack_into("<HBHB", image, 11, sector, 1, 1, 1)
    image[21] = 0xF8
    struct.pack_into("<IIHHI", image, 32, sectors, fat_size, 0, 0, 2)
    image[82:90] = b"FAT32   "
    image[510:512] = b"\x55\xaa"

    def offset(cluster):
        return sector * (metadata + cluster - 2)

    def fat(cluster, next_cluster):
        struct.pack_into("<I", image, sector + cluster * 4, next_cluster)

    eoc = 0x0FFFFFFF
    for cluster in range(5):
        fat(cluster, eoc)
    for chain, data in zip(chains, files):
        for index, cluster in enumerate(chain):
            start = index * sector
            chunk = data[start:start + sector]
            image[offset(cluster):offset(cluster) + len(chunk)] = chunk
            fat(cluster, chain[index + 1] if index + 1 < len(chain) else eoc)
    if broken:
        fat(chains[0][0], chains[0][0])
    image[offset(2):offset(2) + 32] = directory_entry(b"DCIM       ", 3, directory=True)
    image[offset(3):offset(3) + 32] = directory_entry(b"100NZ502   ", 4, directory=True)
    pos = offset(4)
    for name, chain, data in zip((b"DSC_0001JPG", b"DSC_0001NEF"), chains, files):
        if long_name and name.endswith(b"JPG"):
            checksum = 0
            for byte in name:
                checksum = (((checksum & 1) << 7) + (checksum >> 1) + byte) & 255
            encoded = (long_name + "\0").ljust(13, "\uffff").encode("utf-16-le")
            slot = bytearray(32)
            slot[0], slot[11], slot[13] = 0x41, 0x0F, checksum
            slot[1:11], slot[14:26], slot[28:32] = encoded[:10], encoded[10:22], encoded[22:26]
            image[pos:pos + 32] = slot
            pos += 32
        image[pos:pos + 32] = directory_entry(name, chain[0], len(data))
        pos += 32
    if partitioned:
        mbr = bytearray(sector)
        mbr[450] = 0x0C
        struct.pack_into("<II", mbr, 454, 1, sectors)
        mbr[510:512] = b"\x55\xaa"
        return mbr + image
    return image


class TestMediaTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid_jpg = jpeg(*SIZE, exif=struct.pack("<2sHIH", b"II", 42, 8, 0) + bytes(4))
        cls.valid_nef = nef(*SIZE)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def gate(self, directory, *flags):
        report_path = self.root / "audit.json"
        report_path.unlink(missing_ok=True)
        code = audit.main([str(directory), "--nef-decoder", "none",
                           "--json-out", str(report_path), *flags])
        return code, json.loads(report_path.read_text(encoding="utf-8"))

    def test_fat32_list_and_export_exact_hashes(self):
        card = self.write("card.img", fat_image((self.valid_jpg, self.valid_nef)))
        out = self.root / "export"
        stdout = io.StringIO()
        original = card.read_bytes()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(sd_export.main([str(card), "--list"]), 0)
        listed = json.loads(stdout.getvalue())
        self.assertEqual((listed["jpg_count"], listed["nef_count"]), (1, 1))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sd_export.main([str(card), "--output", str(out)]), 0)
        self.assertEqual(listed, json.loads((out / "manifest.json").read_text()))
        for row, ext, data in zip(listed["files"], ("JPG", "NEF"), (self.valid_jpg, self.valid_nef)):
            self.assertEqual(row, {"path": f"DCIM/100NZ502/DSC_0001.{ext}", "size": len(data),
                                   "sha256": hashlib.sha256(data).hexdigest()})
            self.assertEqual((out / row["path"]).read_bytes(), data)
        self.assertEqual(card.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            sd_export.export(card, out)

    def test_fat32_mbr_and_long_filename(self):
        card = self.write("card.img", fat_image((self.valid_jpg, self.valid_nef), partitioned=True,
                                               long_name="DSC_00123.jpg"))
        self.assertEqual(sd_export.export(card)["files"][1]["path"], "DCIM/100NZ502/DSC_00123.jpg")

    def test_fat32_does_not_publish_failed_export(self):
        card = self.write("bad.img", fat_image((self.valid_jpg, self.valid_nef), broken=True))
        out = self.root / "export"
        with self.assertRaisesRegex(ValueError, "cyclic"):
            sd_export.export(card, out)
        self.assertEqual(list(self.root.iterdir()), [card])

    def test_fat32_rejects_unsafe_long_media_name(self):
        card = self.write("unsafe.img", fat_image((self.valid_jpg, self.valid_nef),
                                                 long_name="DSC_a/b.JPG"))
        with self.assertRaisesRegex(ValueError, "unsafe FAT name"):
            sd_export.export(card, self.root / "export")

    def test_qcow2_conversion_uses_temporary_raw(self):
        card = self.write("card.qcow2", b"QFI\xfbfixture")
        converted = []

        def run(command, **kwargs):
            self.assertEqual(command[:-1], ["qemu-img", "convert", "-f", "qcow2", "-O", "raw",
                                           str(card.resolve())])
            raw = Path(command[-1])
            raw.write_bytes(fat_image((self.valid_jpg, self.valid_nef)))
            converted.append(raw)
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(sd_export.subprocess, "run", side_effect=run):
            self.assertEqual(sd_export.export(card)["nef_count"], 1)
        self.assertFalse(converted[0].exists())

    def test_jpeg_software_decode_rejects_black_and_corrupt_scan(self):
        good = self.write("good.jpg", self.valid_jpg)
        black = self.write("black.jpg", jpeg(*SIZE, uniform=True))
        damaged = self.write("damaged.jpg", self.valid_jpg[:-16] + b"\xff\xd9")
        with patch.dict(sys.modules, {"PIL": None}):
            for path, expected in ((good, True), (black, False), (damaged, False)):
                with self.subTest(path=path.name):
                    result = audit.audit_file(path, SIZE, "none", None)
                    self.assertTrue(result["structural_pass"], result)
                    self.assertIs(result["pixel_decode_pass"], expected, result)
                    self.assertEqual(result["pixel_decoder"], "python-baseline")

    def test_jpeg_validates_baseline_entropy_before_optional_decoder(self):
        data = jpeg(64, 64)
        path = self.write("damaged.JPG", data[:-12] + b"\xff\xd9")
        pillow = Mock()
        with patch.dict(sys.modules, {"PIL": SimpleNamespace(Image=pillow)}):
            result = audit.audit_file(path, (64, 64), "none", None)
        self.assertTrue(result["structural_pass"])
        self.assertFalse(result["pixel_decode_pass"])
        pillow.open.assert_not_called()

    def test_nef_he_structure_geometry_metadata_and_preview(self):
        for endian in ("<", ">"):
            with self.subTest(endian=endian):
                path = self.write("capture.nef", nef(*SIZE, endian=endian))
                result = audit.audit_file(path, SIZE, "none", None)
                self.assertTrue(result["structural_pass"], result)
                self.assertIsNone(result["pixel_decode_pass"])
                self.assertEqual(result["compression"], "he")
                self.assertEqual(result["codec"], "TicoRAW")
                self.assertEqual(result["nikon_nef_compression"], 13)
                self.assertEqual(result["bits_per_sample"], 14)
                self.assertEqual(result["dimensions"], SIZE)
                self.assertEqual(result["exif"]["model"], "NIKON Z50II")
                self.assertEqual(result["previews"][0]["dimensions"], (16, 8))
        lossless = self.write("lossless.nef", nef(*SIZE, mode=3))
        self.assertEqual(audit.audit_file(lossless, SIZE, "none", None)["compression"], "lossless")

    def test_nef_empty_reduced_strip_requires_explicit_zero_dimensions(self):
        for kind, width, offset, count, valid in ((1, 0, 0, 0, True), (1, 0, 400, 0, True),
                                                  (1, 0, 10**9, 0, False), (1, 1, 0, 0, False),
                                                  (0, 0, 0, 0, False), (1, 0, 0, 1, False)):
            with self.subTest(kind=kind, width=width, offset=offset, count=count):
                data = bytearray(nef(*SIZE))
                # Chain a reduced-image IFD after the root thumbnail.
                struct.pack_into("<I", data, 8 + 2 + 5 * 12, len(data))
                data += tiff_ifd("<", [(254, 4, 1, kind), (256, 4, 1, width),
                                      (257, 4, 1, 0), (273, 4, 1, offset), (279, 4, 1, count)])
                result = audit.audit_file(self.write("strip.nef", data), SIZE, "none", None)
                self.assertEqual(result["structural_pass"], valid, result)
                if not valid:
                    self.assertIn("outside file", result["error"])

    def test_nef_rejects_wrong_geometry_truncated_ifd_and_missing_pixels(self):
        for data, message in ((nef(6048, 4032), "expected 5600x3728"),
                              (nef(*SIZE, broken="subifd"), "outside file"),
                              (nef(*SIZE, broken="cycle"), "cyclic"),
                              (nef(*SIZE, broken="preview"), "SOI and EOI"),
                              (nef(*SIZE, broken="zero_raw"), "all zero")):
            with self.subTest(message=message):
                path = self.write("invalid.nef", data)
                result = audit.audit_file(path, SIZE, "none", None)
                self.assertFalse(result["structural_pass"])
                self.assertIn(message, result["error"])

    def test_m4_and_m5_batch_gates(self):
        m4, m5 = self.root / "m4", self.root / "m5"
        m4.mkdir()
        m5.mkdir()
        sample = jpeg(16, 8)
        raw = nef(16, 8)
        for index in range(3):
            (m4 / f"DSC_{index:04}.JPG").write_bytes(sample)
            (m4 / f"DSC_{index:04}.NEF").write_bytes(raw)
        for index in range(18):
            (m5 / f"DSC_{index:04}.NEF").write_bytes(raw)
        with patch.dict(sys.modules, {"PIL": None}):
            for directory, jpg, count, success, flags in (
                (m4, 3, 3, True, ["--min-jpg", "3", "--min-nef", "3"]),
                (m4, 3, 3, False, ["--min-jpg", "4", "--min-nef", "3"]),
                (m4, 3, 3, False, ["--min-jpg", "3", "--min-nef", "3", "--require-nef-pixels"]),
                (m5, 0, 18, True, ["--max-jpg", "0", "--min-nef", "18"]),
                (m5, 0, 18, False, ["--max-jpg", "0", "--min-nef", "19"]),
                (m4, 3, 3, False, ["--max-jpg", "0", "--min-nef", "3"]),
            ):
                with self.subTest(directory=directory.name, flags=flags):
                    code, result = self.gate(directory, "--expected-geometry", "16x8", *flags)
                    self.assertEqual(code, int(not success), result)
                    self.assertIs(result["pass"], success)
                    self.assertEqual((result["jpg_count"], result["nef_count"]), (jpg, count))

    def test_external_nef_decoder_checks_bayer_samples(self):
        path = self.write("capture.nef", nef(16, 8))

        def decode(command, **kwargs):
            self.assertEqual(command[:2], ["fake-decoder", str(path.resolve())])
            raster = Path(command[-1])
            values = [x + (y % 2) * 20 for y in range(8) for x in range(16)]
            raster.write_bytes(struct.pack("<128H", *values))
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch.object(audit.subprocess, "run", side_effect=decode):
            result = audit.audit_file(path, (16, 8), "auto", Path("fake-decoder"))
        self.assertTrue(result["structural_pass"], result)
        self.assertTrue(result["pixel_decode_pass"], result)

    def test_mpf_three_member_nikon_jpeg_passes_and_reports_members(self):
        exif_stub = struct.pack("<2sHIH", b"II", 42, 8, 0) + bytes(4)
        preview1 = jpeg(640, 424)
        preview2 = jpeg(1620, 1080)
        mpf_data, entries, tiff_off = mpf_jpeg(
            (5568, 3712), [preview1, preview2],
            gaps=[b"\x00" * 341, b"\x00" * 187],
            exif=exif_stub,
        )
        batch = self.root / "mpf_batch"
        batch.mkdir()
        (batch / "DSC_7826.JPG").write_bytes(mpf_data)
        (batch / "DSC_7826.NEF").write_bytes(self.valid_nef)
        with patch.dict(sys.modules, {"PIL": None}):
            code, report = self.gate(batch)
        self.assertEqual(code, 0, report)
        self.assertTrue(report["pass"], report)
        jpg_row = next(row for row in report["files"] if row["kind"] == "jpg")
        self.assertTrue(jpg_row["structural_pass"])
        self.assertTrue(jpg_row["pixel_decode_pass"])
        self.assertEqual(jpg_row["dimensions"], [5568, 3712])
        self.assertEqual(jpg_row["mpf_member_count"], 3)
        expected_members = [
            {"index": 0, "offset": 0, "size": entries[0][1], "width": 5568, "height": 3712},
            {"index": 1, "offset": tiff_off + entries[1][2], "size": entries[1][1], "width": 640, "height": 424},
            {"index": 2, "offset": tiff_off + entries[2][2], "size": entries[2][1], "width": 1620, "height": 1080},
        ]
        self.assertEqual(jpg_row["mpf_members"], expected_members)

        be_data, _, _ = mpf_jpeg(
            (32, 16), [jpeg(16, 8)], endian=">", gaps=[b"\x00" * 12], tail_padding=b"\x00" * 8
        )
        be_path = self.write("big_endian_mpf.jpg", be_data)
        with patch.dict(sys.modules, {"PIL": None}):
            be_res = audit.audit_file(be_path, (32, 16), "none", None)
        self.assertTrue(be_res["structural_pass"], be_res)
        self.assertTrue(be_res["pixel_decode_pass"], be_res)
        self.assertEqual(be_res["mpf_member_count"], 2)

    def test_non_mpf_trailing_garbage_after_eoi_fails(self):
        for name, blob in (
            ("garbage.jpg", self.valid_jpg + b"TRAILING_GARBAGE"),
            ("zero_tail_no_mpf.jpg", self.valid_jpg + b"\x00" * 16),
        ):
            with self.subTest(name=name):
                path = self.write(name, blob)
                result = audit.audit_file(path, SIZE, "none", None)
                self.assertFalse(result["structural_pass"], result)
                self.assertIn("without MPF index", result["error"])

    def test_mpf_rejects_oob_overlap_nonzero_gap_and_corrupt_member(self):
        p1, p2 = jpeg(16, 8), jpeg(32, 16)
        cases = (
            ("oob", mpf_jpeg((64, 32), [p1, p2], corrupt_entry="oob")[0], "extends beyond EOF"),
            ("overlap", mpf_jpeg((64, 32), [p1, p2], corrupt_entry="overlap")[0], "overlaps"),
            ("nonzero_gap", mpf_jpeg((64, 32), [p1, p2], gaps=[b"\x00\x01\x00", b""])[0], "non-zero padding"),
            ("nonzero_tail", mpf_jpeg((64, 32), [p1], tail_padding=b"\x00\xfe")[0], "non-zero trailing bytes"),
            ("bad_member_soi", mpf_jpeg((64, 32), [b"\x00\x00" + p1[2:]])[0], "SOI and EOI"),
        )
        for label, data, expected_msg in cases:
            with self.subTest(label=label):
                path = self.write(f"{label}.jpg", data)
                result = audit.audit_file(path, (64, 32), "none", None)
                self.assertFalse(result["structural_pass"], result)
                self.assertIn(expected_msg, result["error"])

        corrupt_scan = p1[:-4] + b"\xff\xd9"
        corrupt_mpf, _, _ = mpf_jpeg((64, 32), [corrupt_scan])
        corrupt_path = self.write("corrupt_member_scan.jpg", corrupt_mpf)
        with patch.dict(sys.modules, {"PIL": None}):
            corrupt_res = audit.audit_file(corrupt_path, (64, 32), "none", None)
        self.assertTrue(corrupt_res["structural_pass"], corrupt_res)
        self.assertFalse(corrupt_res["pixel_decode_pass"], corrupt_res)

    def test_expected_jpg_geometry_override_and_strict_nef_geometry(self):
        jpg_5568 = self.root / "dir_5568"
        jpg_5568.mkdir()
        (jpg_5568 / "DSC_0001.JPG").write_bytes(jpeg(5568, 3712))
        (jpg_5568 / "DSC_0001.NEF").write_bytes(self.valid_nef)

        with patch.dict(sys.modules, {"PIL": None}):
            code, report = self.gate(jpg_5568)
            self.assertEqual(code, 0, report)
            self.assertTrue(report["pass"])

            code, report = self.gate(jpg_5568, "--expected-jpg-geometry", "5600x3728")
            self.assertEqual(code, 1, report)
            self.assertFalse(report["pass"])
            jpg_row = next(row for row in report["files"] if row["kind"] == "jpg")
            self.assertIn("expected 5600x3728, got 5568x3712", jpg_row["error"])

            code, report = self.gate(jpg_5568, "--expected-jpg-geometry", "5568x3712")
            self.assertEqual(code, 0, report)
            self.assertTrue(report["pass"])

        nef_wrong = self.root / "dir_nef_5568"
        nef_wrong.mkdir()
        (nef_wrong / "DSC_0002.NEF").write_bytes(nef(5568, 3712))
        code, report = self.gate(nef_wrong)
        self.assertEqual(code, 1, report)
        self.assertFalse(report["pass"])
        self.assertIn("expected 5600x3728", report["files"][0]["error"])


if __name__ == "__main__":
    unittest.main()
