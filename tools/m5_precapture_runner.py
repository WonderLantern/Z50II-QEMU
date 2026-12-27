#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M5 C15/C30 pre-capture QMP orchestrator for Nikon Z50II C1.03 QEMU.

Orchestrates pre-capture HUD validation, scenario-specific shutter sequences
(half -> half+full -> release in finally), post-capture HUD validation, virtual
SD FAT32 export via ``tools/sd_export.py``, and RAW-only pre-capture auditing
via ``tools/m5_plugin_audit.py``. Supports ``--dry-run`` with an in-process
mock QMP monitor and synthesized FAT32 SD image (zero external binaries).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import sys
import time
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from z502_webui.qmp_client import QmpClient, QmpError

if __package__:
    from . import m5_plugin_audit
    from . import sd_export
    from .make_dx_bayer import DX_HEIGHT, DX_WIDTH
else:
    import m5_plugin_audit
    import sd_export
    from make_dx_bayer import DX_HEIGHT, DX_WIDTH


DEFAULT_OUT_DIR = Path(".local") / "runs" / "m5-precapture"
DEFAULT_GEOMETRY = f"{DX_WIDTH}x{DX_HEIGHT}"
DEFAULT_FULL_HOLD_S = 0.35
DEFAULT_POST_WAIT_S = 2.0

# Known Z50II C1.03 full-frame PPM SHA-256 prefixes for Err screens.
DEFAULT_ERR_HASHES: tuple[str, ...] = (
    "84adbe84e6da",
    "1a5a1a84d29c",
    "e1d3914e5da9",
    "55c89db328d7",
)


@dataclass(frozen=True)
class PreCaptureScenario:
    name: str
    default_half_hold_s: float
    default_full_hold_s: float
    dry_run_nef_count: int
    dry_run_start_seq: int
    description: str


SCENARIOS: dict[str, PreCaptureScenario] = {
    "1+1": PreCaptureScenario(
        name="1+1",
        default_half_hold_s=0.4,
        default_full_hold_s=DEFAULT_FULL_HOLD_S,
        dry_run_nef_count=2,
        dry_run_start_seq=1,
        description="1 pre-capture + 1 post-release NEF, 0 JPG",
    ),
    "3+1": PreCaptureScenario(
        name="3+1",
        default_half_hold_s=0.8,
        default_full_hold_s=DEFAULT_FULL_HOLD_S,
        dry_run_nef_count=4,
        dry_run_start_seq=1,
        description="3 pre-capture + 1 post-release NEF, 0 JPG",
    ),
    "15+3": PreCaptureScenario(
        name="15+3",
        default_half_hold_s=1.5,
        default_full_hold_s=DEFAULT_FULL_HOLD_S,
        dry_run_nef_count=18,
        dry_run_start_seq=1,
        description="15 pre-capture + 3 post-release NEF, 0 JPG",
    ),
    "cancel": PreCaptureScenario(
        name="cancel",
        default_half_hold_s=0.8,
        default_full_hold_s=0.0,
        dry_run_nef_count=0,
        dry_run_start_seq=1,
        description="half-press cancel without full-press: 0 NEF, 0 JPG",
    ),
    "early-full": PreCaptureScenario(
        name="early-full",
        default_half_hold_s=0.1,
        default_full_hold_s=DEFAULT_FULL_HOLD_S,
        dry_run_nef_count=2,
        dry_run_start_seq=1,
        description="early full-press before pre-capture ring fills: >=1 NEF, 0 JPG",
    ),
    "wrap": PreCaptureScenario(
        name="wrap",
        default_half_hold_s=3.0,
        default_full_hold_s=DEFAULT_FULL_HOLD_S,
        dry_run_nef_count=16,
        dry_run_start_seq=10,
        description="ring wraparound after extended half-press: >=2 contiguous NEF, 0 JPG",
    ),
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_ppm_frame(
    width: int = 64,
    height: int = 48,
    *,
    color: tuple[int, int, int] = (28, 118, 184),
    accent: tuple[int, int, int] = (242, 206, 56),
    stripe_row: int = 8,
) -> bytes:
    """Build a valid binary P6 PPM image for mock screendump frames."""
    base_row = bytes(color) * width
    stripe = bytes(accent) * width
    stripe_row = max(0, min(height - 1, stripe_row))
    pixels = base_row * stripe_row + stripe + base_row * (height - stripe_row - 1)
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return header + pixels


def make_black_ppm_frame(width: int = 64, height: int = 48) -> bytes:
    """Build an all-black P6 PPM frame (for black-screen rejection checks)."""
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return header + bytes(width * height * 3)


def parse_ppm_p6(data: bytes) -> tuple[int, int, bytes]:
    """Parse a binary P6 PPM image and return (width, height, rgb_pixels)."""
    idx = 0
    length = len(data)
    tokens: list[bytes] = []
    while len(tokens) < 4:
        while idx < length and data[idx] in b" \t\r\n":
            idx += 1
        if idx >= length:
            raise ValueError("truncated PPM header")
        if data[idx] == ord("#"):
            while idx < length and data[idx] != ord("\n"):
                idx += 1
            continue
        start = idx
        while idx < length and data[idx] not in b" \t\r\n#":
            idx += 1
        tokens.append(data[start:idx])
    if idx >= length or data[idx] not in b" \t\r\n":
        raise ValueError("missing whitespace after PPM maxval")
    idx += 1
    magic, w_tok, h_tok, max_tok = tokens
    if magic != b"P6":
        raise ValueError(f"expected P6 PPM magic, got {magic!r}")
    width, height, maxval = int(w_tok), int(h_tok), int(max_tok)
    if width <= 0 or height <= 0 or maxval != 255:
        raise ValueError(f"unsupported PPM geometry/maxval: {width}x{height} max={maxval}")
    pixels = data[idx:]
    expected_len = width * height * 3
    if len(pixels) != expected_len:
        raise ValueError(f"PPM pixel payload length {len(pixels)} != expected {expected_len}")
    return width, height, pixels


def inspect_ppm_frame(
    path: Path,
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
) -> dict[str, Any]:
    """Read a screendump PPM, compute SHA-256, and detect black/Err screen states."""
    data = path.read_bytes()
    digest = _sha256_bytes(data)
    width, height, pixels = parse_ppm_p6(data)
    is_black = (not pixels) or (max(pixels) == 0)
    normalized_err = tuple(prefix.lower() for prefix in err_hashes if prefix)
    is_err = any(digest.lower().startswith(prefix) for prefix in normalized_err)
    return {
        "path": str(path),
        "sha256": digest,
        "width": width,
        "height": height,
        "size_bytes": len(data),
        "is_black": is_black,
        "is_err": is_err,
    }


def build_synthetic_jpeg(width: int = 16, height: int = 8, *, variant: int = 0) -> bytes:
    """Build a minimal valid 8-bit grayscale baseline JPEG."""

    def segment(marker: int, payload: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))
    ac = bytes((16, 1)) + bytes(15) + bytes(1)
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))

    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    split = max(1, min(blocks - 1, (blocks // 2) + (variant * 13))) if blocks > 1 else 0
    bits = "000" * split + "01011111111110" + "000" * max(0, blocks - split - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    exif = struct.pack("<2sHIH", b"II", 42, 8, 0) + bytes(4)
    app1 = segment(0xE1, b"Exif\0\0" + exif)
    return b"\xff\xd8" + app1 + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def _tiff_ifd(endian: str, items: Sequence[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    out = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        out += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            out += struct.pack(endian + "H", value) + b"\0\0"
        else:
            out += struct.pack(endian + "I", value)
    out += struct.pack(endian + "I", next_ifd)
    return bytes(out)


def build_synthetic_dx_nef(
    width: int = DX_WIDTH,
    height: int = DX_HEIGHT,
    *,
    frame_id: int = 1,
    mode: int = 13,
    bits_per_sample: int = 14,
) -> bytes:
    """Build a valid synthetic DX 14-bit Nikon HE NEF with unique frame payload."""
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = build_synthetic_jpeg(16, 8, variant=0)
    sensor = b"\xff\x10\xff\x50" + struct.pack("<I", frame_id) + b"m5-precapture\xff\x11"
    pixels = preview + len(thumbnail)
    model = pixels + len(sensor)
    model_string = b"NIKON Z50II\0"
    payload = bytearray(model + len(model_string))
    payload[:8] = header

    def place(offset: int, blob: bytes) -> None:
        payload[offset:offset + len(blob)] = blob

    place(
        root,
        _tiff_ifd(
            endian,
            [
                (272, 2, len(model_string), model),
                (330, 4, 1, raw),
                (513, 4, 1, preview),
                (514, 4, 1, len(thumbnail)),
                (34665, 4, 1, exif),
            ],
        ),
    )
    place(
        raw,
        _tiff_ifd(
            endian,
            [
                (254, 4, 1, 0),
                (256, 4, 1, width),
                (257, 4, 1, height),
                (258, 3, 1, bits_per_sample),
                (259, 3, 1, 0x8799),
                (262, 3, 1, 32803),
                (273, 4, 1, pixels),
                (279, 4, 1, len(sensor)),
            ],
        ),
    )
    makernote = (
        b"Nikon\0\x02\x10\0\0"
        + header
        + _tiff_ifd(endian, [(0x51, 7, 12, 26)])
        + bytes(10)
        + struct.pack(endian + "H", mode)
    )
    place(exif, _tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail)
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


def _format_fat_83_name(filename: str) -> bytes:
    stem, _, ext = filename.upper().partition(".")
    if not stem or len(stem) > 8 or len(ext) > 3:
        raise ValueError(f"filename does not fit FAT 8.3 short name: {filename!r}")
    return stem.encode("ascii").ljust(8, b" ") + ext.encode("ascii").ljust(3, b" ")


def _fat_dir_entry(name83: bytes, cluster: int, size: int = 0, directory: bool = False) -> bytes:
    entry = bytearray(32)
    entry[:11] = name83
    entry[11] = 0x10 if directory else 0x20
    struct.pack_into("<H", entry, 20, cluster >> 16)
    struct.pack_into("<HI", entry, 26, cluster & 0xFFFF, size)
    return bytes(entry)


def build_synthetic_fat32_image(files: Sequence[tuple[str, bytes]]) -> bytes:
    """Build a superfloppy FAT32 image with DCIM/100NZ502/<files>."""
    sector = 512
    entries_per_sector = sector // 32
    dir_clusters_needed = max(1, (len(files) + entries_per_sector - 1) // entries_per_sector)

    first_file_cluster = 4 + dir_clusters_needed
    next_cluster = first_file_cluster
    chains: list[list[int]] = []
    for _, data in files:
        count = max(1, (len(data) + sector - 1) // sector) if data else 0
        chain = list(range(next_cluster, next_cluster + count))
        next_cluster += count
        chains.append(chain)

    last_cluster = max(first_file_cluster - 1, next_cluster - 1)
    fat_size = (4 * (last_cluster + 1) + sector - 1) // sector
    metadata = 1 + fat_size
    total_sectors = metadata + (last_cluster - 1)

    image = bytearray(sector * total_sectors)
    image[:3] = b"\xeb\x58\x90"
    image[3:11] = b"MSWIN4.1"
    struct.pack_into("<HBHB", image, 11, sector, 1, 1, 1)
    image[21] = 0xF8
    struct.pack_into("<IIHHI", image, 32, total_sectors, fat_size, 0, 0, 2)
    image[82:90] = b"FAT32   "
    image[510:512] = b"\x55\xaa"

    def cluster_offset(cluster: int) -> int:
        return sector * (metadata + cluster - 2)

    def set_fat(cluster: int, value: int) -> None:
        struct.pack_into("<I", image, sector + cluster * 4, value)

    eoc = 0x0FFFFFFF
    set_fat(0, 0x0FFFFFF8)
    set_fat(1, eoc)
    set_fat(2, eoc)
    set_fat(3, eoc)
    for idx in range(dir_clusters_needed):
        c = 4 + idx
        set_fat(c, c + 1 if idx + 1 < dir_clusters_needed else eoc)

    for chain, (_, data) in zip(chains, files):
        for idx, cluster in enumerate(chain):
            start = idx * sector
            chunk = data[start:start + sector]
            off = cluster_offset(cluster)
            image[off:off + len(chunk)] = chunk
            set_fat(cluster, chain[idx + 1] if idx + 1 < len(chain) else eoc)

    root_off = cluster_offset(2)
    image[root_off:root_off + 32] = _fat_dir_entry(b"DCIM       ", 3, directory=True)
    dcim_off = cluster_offset(3)
    image[dcim_off:dcim_off + 32] = _fat_dir_entry(b"100NZ502   ", 4, directory=True)

    for idx, ((filename, data), chain) in enumerate(zip(files, chains)):
        dir_cluster = 4 + (idx // entries_per_sector)
        slot_offset = cluster_offset(dir_cluster) + (idx % entries_per_sector) * 32
        first_c = chain[0] if chain else 0
        image[slot_offset:slot_offset + 32] = _fat_dir_entry(
            _format_fat_83_name(filename), first_c, len(data), directory=False
        )

    return bytes(image)


def build_scenario_sd_image(
    dest: Path,
    *,
    nef_count: int,
    jpg_count: int = 0,
    start_seq: int = 1,
    width: int = DX_WIDTH,
    height: int = DX_HEIGHT,
) -> Path:
    """Create a synthetic FAT32 SD card image with requested NEF and JPG counts."""
    files: list[tuple[str, bytes]] = []
    for idx in range(nef_count):
        seq = start_seq + idx
        files.append((f"DSC_{seq:04d}.NEF", build_synthetic_dx_nef(width, height, frame_id=seq)))
    for idx in range(jpg_count):
        seq = start_seq + idx
        files.append((f"DSC_{seq:04d}.JPG", build_synthetic_jpeg(16, 8, variant=seq)))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(build_synthetic_fat32_image(files))
    return dest


class MockQmp:
    """Deterministic in-process QMP monitor for --dry-run and unit tests."""

    def __init__(
        self,
        *,
        pre_frame: bytes | None = None,
        post_frame: bytes | None = None,
        running: bool = True,
        fail_on_key: str | None = None,
    ) -> None:
        self.properties: dict[str, Any] = {"mcu-keys": ""}
        self.key_history: list[str] = []
        self.running = running
        self.pre_frame = pre_frame if pre_frame is not None else make_ppm_frame(stripe_row=8)
        self.post_frame = post_frame if post_frame is not None else self.pre_frame
        self.fail_on_key = fail_on_key
        self.screendump_count = 0

    def execute(self, command: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        arguments = arguments or {}
        if command == "query-status":
            return {"status": "running" if self.running else "paused", "running": self.running}
        if command == "qom-set":
            prop = arguments["property"]
            value = arguments["value"]
            if prop == "mcu-keys":
                text = str(value)
                self.key_history.append(text)
                if self.fail_on_key is not None and text == self.fail_on_key:
                    raise QmpError(f"injected qom-set failure on mcu-keys={text!r}")
                self.properties[prop] = text
            else:
                self.properties[prop] = value
            return {}
        if command == "qom-get":
            return self.properties.get(arguments["property"], "")
        if command == "screendump":
            target = Path(arguments["filename"])
            target.parent.mkdir(parents=True, exist_ok=True)
            frame = self.pre_frame if self.screendump_count == 0 else self.post_frame
            self.screendump_count += 1
            target.write_bytes(frame)
            return {}
        raise QmpError(f"Unsupported mock QMP command: {command}")


def _unique_child_path(parent: Path, base_name: str, suffix: str = "") -> Path:
    candidate = parent / f"{base_name}{suffix}"
    if not candidate.exists():
        return candidate
    index = 1
    while True:
        candidate = parent / f"{base_name}_{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _qmp_screendump(qmp: Any, dest: Path, err_hashes: Sequence[str]) -> dict[str, Any]:
    status = qmp.execute("query-status")
    if not status.get("running", False):
        raise QmpError(f"guest is not running (status={status.get('status')!r})")
    dest.parent.mkdir(parents=True, exist_ok=True)
    qmp.execute("screendump", {"filename": str(dest), "format": "ppm"})
    return inspect_ppm_frame(dest, err_hashes=err_hashes)


def _set_mcu_keys(qmp: Any, value: str) -> None:
    qmp.execute("qom-set", {"path": "/machine", "property": "mcu-keys", "value": value})


def _parse_geometry(text: str) -> tuple[int, int]:
    parts = text.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise ValueError(f"invalid geometry {text!r}, expected WIDTHxHEIGHT")
    width, height = int(parts[0]), int(parts[1])
    if width <= 0 or height <= 0:
        raise ValueError(f"invalid non-positive geometry {text!r}")
    return width, height


def _nonnegative_float(text: str) -> float:
    value = float(text)
    if value < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return value


def _nonnegative_int(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return value


def run_precapture(
    *,
    scenario: str,
    qmp_socket: str | None = None,
    sd_image: Path | None = None,
    out_dir: Path = DEFAULT_OUT_DIR,
    half_hold_s: float | None = None,
    full_hold_s: float | None = None,
    post_wait_s: float | None = None,
    dry_run: bool = False,
    expected_geometry: str = DEFAULT_GEOMETRY,
    expected_nef: int | None = None,
    nef_decoder: str = "none",
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    qmp_timeout: float = 5.0,
    qemu_img: str = "qemu-img",
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
    qmp_client: Any | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Execute the C15/C30 pre-capture QMP orchestration pipeline and return a report."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unsupported scenario: {scenario!r}")
    spec = SCENARIOS[scenario]
    width, height = _parse_geometry(expected_geometry)

    resolved_half_hold_s = spec.default_half_hold_s if half_hold_s is None else float(half_hold_s)
    resolved_full_hold_s = spec.default_full_hold_s if full_hold_s is None else float(full_hold_s)
    resolved_post_wait_s = DEFAULT_POST_WAIT_S if post_wait_s is None else float(post_wait_s)
    if resolved_half_hold_s < 0 or resolved_full_hold_s < 0 or resolved_post_wait_s < 0:
        raise ValueError("timing arguments must be non-negative")

    if sleep_fn is None:
        def _sleep(seconds: float) -> None:
            if not dry_run and seconds > 0:
                time.sleep(seconds)
    else:
        _sleep = sleep_fn

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    if qmp_client is not None:
        qmp = qmp_client
    elif dry_run:
        qmp = MockQmp()
    else:
        if not qmp_socket:
            raise ValueError("--qmp-socket is required unless --dry-run is set")
        qmp = QmpClient(qmp_socket, timeout=qmp_timeout)

    run_started = time.monotonic()
    steps: list[dict[str, Any]] = []
    errors: list[str] = []

    # Step 1: pre_hud — verify non-black, non-Err HUD frame before shutter
    pre_hud_ok = False
    pre_hud_sha256: str | None = None
    pre_hud_detail: dict[str, Any] = {"name": "pre_hud"}
    step_start = time.monotonic()
    pre_frame_path = _unique_child_path(frames_dir, "pre_hud", ".ppm")
    try:
        pre_info = _qmp_screendump(qmp, pre_frame_path, err_hashes)
        pre_hud_sha256 = pre_info["sha256"]
        if pre_info["is_black"]:
            errors.append(f"pre_hud frame is black ({pre_hud_sha256[:12]})")
        elif pre_info["is_err"]:
            errors.append(f"pre_hud frame matched known Err screen ({pre_hud_sha256[:12]})")
        else:
            pre_hud_ok = True
        pre_hud_detail.update(
            ok=pre_hud_ok,
            status="pass" if pre_hud_ok else "fail",
            sha256=pre_hud_sha256,
            width=pre_info["width"],
            height=pre_info["height"],
            is_black=pre_info["is_black"],
            is_err=pre_info["is_err"],
            frame_path=pre_info["path"],
        )
    except (QmpError, OSError, ValueError) as exc:
        errors.append(f"pre_hud screendump failed: {exc}")
        pre_hud_detail.update(ok=False, status="error", error=str(exc))
    pre_hud_detail["duration_s"] = round(time.monotonic() - step_start, 4)
    steps.append(pre_hud_detail)

    # Step 2: shutter_sequence — half -> (half+full if not cancel) -> always release "" in finally -> post_wait
    shutter_ok = False
    shutter_released = False
    key_sequence: list[str] = []
    shutter_detail: dict[str, Any] = {"name": "shutter_sequence"}
    step_start = time.monotonic()
    press_error: str | None = None
    release_error: str | None = None
    try:
        try:
            key_sequence.append("half")
            _set_mcu_keys(qmp, "half")
            _sleep(resolved_half_hold_s)
            if scenario != "cancel":
                key_sequence.append("half+full")
                _set_mcu_keys(qmp, "half+full")
                _sleep(resolved_full_hold_s)
        except (QmpError, OSError, ValueError) as exc:
            press_error = f"shutter press sequence failed: {exc}"
            errors.append(press_error)
        finally:
            try:
                key_sequence.append("")
                _set_mcu_keys(qmp, "")
                shutter_released = True
            except (QmpError, OSError, ValueError) as exc:
                release_error = f"shutter release failed: {exc}"
                errors.append(release_error)

        if press_error is None and release_error is None:
            _sleep(resolved_post_wait_s)
            shutter_ok = shutter_released
    except (QmpError, OSError, ValueError) as exc:
        errors.append(f"shutter sequence error: {exc}")

    shutter_detail.update(
        ok=shutter_ok,
        status="pass" if shutter_ok else "fail",
        key_sequence=key_sequence,
        shutter_released=shutter_released,
        half_hold_s=resolved_half_hold_s,
        full_hold_s=0.0 if scenario == "cancel" else resolved_full_hold_s,
        post_wait_s=resolved_post_wait_s,
        duration_s=round(time.monotonic() - step_start, 4),
    )
    if press_error:
        shutter_detail["press_error"] = press_error
    if release_error:
        shutter_detail["release_error"] = release_error
    steps.append(shutter_detail)

    # Step 3: post_hud — verify non-black, non-Err HUD frame after shutter & wait
    post_hud_ok = False
    post_hud_sha256: str | None = None
    post_hud_detail: dict[str, Any] = {"name": "post_hud"}
    step_start = time.monotonic()
    post_frame_path = _unique_child_path(frames_dir, "post_hud", ".ppm")
    try:
        post_info = _qmp_screendump(qmp, post_frame_path, err_hashes)
        post_hud_sha256 = post_info["sha256"]
        if post_info["is_black"]:
            errors.append(f"post_hud frame is black ({post_hud_sha256[:12]})")
        elif post_info["is_err"]:
            errors.append(f"post_hud frame matched known Err screen ({post_hud_sha256[:12]})")
        else:
            post_hud_ok = True
        post_hud_detail.update(
            ok=post_hud_ok,
            status="pass" if post_hud_ok else "fail",
            sha256=post_hud_sha256,
            width=post_info["width"],
            height=post_info["height"],
            is_black=post_info["is_black"],
            is_err=post_info["is_err"],
            matches_pre_hud=(pre_hud_sha256 is not None and post_hud_sha256 == pre_hud_sha256),
            frame_path=post_info["path"],
        )
    except (QmpError, OSError, ValueError) as exc:
        errors.append(f"post_hud screendump failed: {exc}")
        post_hud_detail.update(ok=False, status="error", error=str(exc))
    post_hud_detail["duration_s"] = round(time.monotonic() - step_start, 4)
    steps.append(post_hud_detail)

    # Step 4: sd_export — export DCIM/ from virtual SD image (or reuse an exported directory)
    export_ok = False
    export_dir = _unique_child_path(out_dir, "sd_export")
    export_detail: dict[str, Any] = {"name": "sd_export", "export_dir": str(export_dir)}
    step_start = time.monotonic()
    effective_sd_image: Path | None = Path(sd_image).resolve() if sd_image is not None else None
    try:
        if effective_sd_image is None:
            if dry_run:
                synthetic_img = _unique_child_path(out_dir, "synthetic_sd", ".img")
                effective_sd_image = build_scenario_sd_image(
                    synthetic_img,
                    nef_count=spec.dry_run_nef_count,
                    jpg_count=0,
                    start_seq=spec.dry_run_start_seq,
                    width=width,
                    height=height,
                )
            else:
                raise ValueError("--sd-image is required unless --dry-run is set")

        if effective_sd_image.is_dir():
            export_dir = effective_sd_image
            media_files = m5_plugin_audit.collect_media_files(export_dir)
            rel_files = []
            jpg_cnt = 0
            nef_cnt = 0
            for media_path in media_files:
                try:
                    rel_files.append(media_path.relative_to(export_dir).as_posix())
                except ValueError:
                    rel_files.append(media_path.name)
                if media_path.suffix.lower() == ".nef":
                    nef_cnt += 1
                else:
                    jpg_cnt += 1
            export_ok = True
            export_detail.update(
                ok=True,
                status="pass",
                input_kind="directory",
                export_dir=str(export_dir),
                sd_image=str(effective_sd_image),
                jpg_count=jpg_cnt,
                nef_count=nef_cnt,
                file_count=len(rel_files),
                files=rel_files,
            )
        else:
            export_report = sd_export.export(effective_sd_image, export_dir, qemu_img=qemu_img)
            export_ok = True
            export_detail.update(
                ok=True,
                status="pass",
                input_kind="sd_image",
                sd_image=str(effective_sd_image),
                jpg_count=export_report["jpg_count"],
                nef_count=export_report["nef_count"],
                file_count=len(export_report["files"]),
                files=export_report["files"],
            )
    except (OSError, ValueError) as exc:
        errors.append(f"sd_export failed: {exc}")
        export_detail.update(
            ok=False,
            status="fail",
            sd_image=str(effective_sd_image) if effective_sd_image is not None else None,
            jpg_count=0,
            nef_count=0,
            file_count=0,
            files=[],
            error=str(exc),
        )
    export_detail["duration_s"] = round(time.monotonic() - step_start, 4)
    steps.append(export_detail)

    # Step 5: plugin_audit — invoke tools/m5_plugin_audit.py logic for scenario
    audit_ok = False
    audit_report: dict[str, Any] = {}
    audit_detail: dict[str, Any] = {"name": "plugin_audit"}
    step_start = time.monotonic()
    if export_ok:
        try:
            audit_report = m5_plugin_audit.audit_directory(
                export_dir,
                scenario,
                expected_geometry=(width, height),
                expected_nef=expected_nef,
                nef_decoder=nef_decoder,
                nef_decoder_exe=nef_decoder_exe,
                require_nef_pixels=require_nef_pixels,
                display_root=export_dir,
            )
            audit_ok = bool(audit_report.get("pass", False))
            for err in audit_report.get("errors", []):
                errors.append(f"plugin_audit: {err}")
            audit_detail.update(
                ok=audit_ok,
                status="pass" if audit_ok else "fail",
                nef_count=audit_report.get("nef_count", 0),
                jpg_count=audit_report.get("jpg_count", 0),
                expected_nef=audit_report.get("expected_nef"),
                min_nef=audit_report.get("min_nef"),
                max_jpg=audit_report.get("max_jpg", 0),
                require_nef_pixels=require_nef_pixels,
                pixel_decode_passed_count=audit_report.get("pixel_decode_passed_count", 0),
                sequence_contiguous=audit_report.get("sequence_contiguous", False),
                unique_sha256_count=audit_report.get("unique_sha256_count", 0),
                errors=audit_report.get("errors", []),
            )
        except (OSError, ValueError) as exc:
            errors.append(f"plugin_audit failed: {exc}")
            audit_detail.update(ok=False, status="error", error=str(exc))
    else:
        errors.append("plugin_audit skipped because sd_export failed")
        audit_detail.update(ok=False, status="skipped", error="sd_export failed")
    audit_detail["duration_s"] = round(time.monotonic() - step_start, 4)
    steps.append(audit_detail)

    overall_pass = bool(pre_hud_ok and shutter_ok and post_hud_ok and export_ok and audit_ok)

    return {
        "schema": "z502-c103-m5-precapture-report/1",
        "scenario": scenario,
        "description": spec.description,
        "dry_run": dry_run,
        "pass": overall_pass,
        "pre_hud_ok": pre_hud_ok,
        "shutter_ok": shutter_ok,
        "post_hud_ok": post_hud_ok,
        "export_ok": export_ok,
        "audit_ok": audit_ok,
        "expected_geometry": [width, height],
        "timings": {
            "half_hold_s": resolved_half_hold_s,
            "full_hold_s": 0.0 if scenario == "cancel" else resolved_full_hold_s,
            "post_wait_s": resolved_post_wait_s,
        },
        "pre_hud": pre_hud_detail,
        "shutter": shutter_detail,
        "post_hud": post_hud_detail,
        "export": export_detail,
        "audit": audit_report,
        "steps": steps,
        "errors": errors,
        "duration_s": round(time.monotonic() - run_started, 4),
    }


def _sanitize_paths(text: str, candidates: Sequence[str]) -> str:
    sanitized = text
    for candidate in sorted({c for c in candidates if c}, key=len, reverse=True):
        if candidate in sanitized:
            sanitized = sanitized.replace(candidate, "<path>")
    return sanitized


def render_markdown(report: dict[str, Any]) -> str:
    """Render a concise, privacy-safe Markdown summary for a runner report."""
    passed = bool(report.get("pass", False))
    verdict = "PASS" if passed else "FAIL"
    scenario = str(report.get("scenario", "unknown"))
    description = str(report.get("description", ""))
    dry_run = bool(report.get("dry_run", False))
    timings = report.get("timings") or {}
    pre_hud = report.get("pre_hud") or {}
    shutter = report.get("shutter") or {}
    post_hud = report.get("post_hud") or {}
    export_info = report.get("export") or {}
    audit_info = report.get("audit") or {}

    geom = report.get("expected_geometry")
    geom_str = f"{geom[0]}x{geom[1]}" if isinstance(geom, (list, tuple)) and len(geom) == 2 else "-"

    path_secrets: list[str] = [str(REPO_ROOT)]
    for candidate in (
        pre_hud.get("frame_path"),
        post_hud.get("frame_path"),
        export_info.get("export_dir"),
        export_info.get("sd_image"),
    ):
        if isinstance(candidate, str) and candidate:
            path_secrets.append(candidate)
            try:
                p = Path(candidate)
                path_secrets.append(str(p.parent))
                path_secrets.append(str(p.parent.parent))
            except OSError:
                pass

    def _gate_row(label: str, ok: bool) -> str:
        return f"| `{label}` | **{'PASS' if ok else 'FAIL'}** | `{str(bool(ok)).lower()}` |"

    key_seq = shutter.get("key_sequence") or []
    key_seq_str = " -> ".join(repr(k) for k in key_seq) if key_seq else "-"

    lines = [
        "# M5 Pre-Capture QMP Runner Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Scenario**: `{scenario}`" + (f" ({description})" if description else ""),
        f"- **Mode**: `{'dry-run' if dry_run else 'live-qmp'}`",
        f"- **Expected Geometry**: `{geom_str}`",
        (
            f"- **Timings**: `half_hold_s={timings.get('half_hold_s', 0)}`, "
            f"`full_hold_s={timings.get('full_hold_s', 0)}`, "
            f"`post_wait_s={timings.get('post_wait_s', 0)}`"
        ),
        "",
        "## Gate Summary",
        "",
        "| Gate | Status | Value |",
        "| --- | --- | --- |",
        _gate_row("pre_hud_ok", bool(report.get("pre_hud_ok"))),
        _gate_row("shutter_ok", bool(report.get("shutter_ok"))),
        _gate_row("post_hud_ok", bool(report.get("post_hud_ok"))),
        _gate_row("export_ok", bool(report.get("export_ok"))),
        _gate_row("audit_ok", bool(report.get("audit_ok"))),
        "",
        "## HUD & Shutter",
        "",
        f"- **Pre-HUD SHA-256**: `{pre_hud.get('sha256') or '-'}` (black=`{str(bool(pre_hud.get('is_black'))).lower()}`, err=`{str(bool(pre_hud.get('is_err'))).lower()}`)",
        f"- **Shutter Keys**: `{key_seq_str}` (released=`{str(bool(shutter.get('shutter_released'))).lower()}`)",
        f"- **Post-HUD SHA-256**: `{post_hud.get('sha256') or '-'}` (black=`{str(bool(post_hud.get('is_black'))).lower()}`, err=`{str(bool(post_hud.get('is_err'))).lower()}`)",
        "",
        "## SD Export & Plugin Audit",
        "",
        f"- **Exported Media**: `nef_count={export_info.get('nef_count', 0)}`, `jpg_count={export_info.get('jpg_count', 0)}`",
        f"- **Audited Media**: `nef_count={audit_info.get('nef_count', 0)}`, `jpg_count={audit_info.get('jpg_count', 0)}`, `sequence_contiguous={str(bool(audit_info.get('sequence_contiguous', False))).lower()}`, `unique_sha256_count={audit_info.get('unique_sha256_count', 0)}`",
        "",
        "## Diagnostics",
        "",
    ]

    errors = report.get("errors") or []
    if passed and not errors:
        lines.append(f"All gates passed for scenario `{scenario}`.")
    else:
        lines.append(f"Run **FAILED** with `{len(errors)}` error(s):")
        lines.append("")
        for err in errors:
            safe_err = _sanitize_paths(str(err), path_secrets).replace("\n", " ")
            lines.append(f"- {safe_err}")

    return "\n".join(lines).rstrip() + "\n"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="C15/C30 pre-capture QMP runner, SD exporter, and plugin auditor for Z50II C1.03."
    )
    parser.add_argument(
        "--scenario",
        choices=tuple(SCENARIOS.keys()),
        required=True,
        help="pre-capture scenario to execute",
    )
    parser.add_argument(
        "--qmp-socket",
        default=None,
        help="QMP Unix socket path or tcp:127.0.0.1:PORT (required unless --dry-run)",
    )
    parser.add_argument(
        "--sd-image",
        type=Path,
        default=None,
        help="virtual SD card image path (raw FAT32 or qcow2; required unless --dry-run)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="output directory for screendumps and exported SD files (default: .local/runs/m5-precapture/)",
    )
    parser.add_argument(
        "--half-hold-s",
        type=_nonnegative_float,
        default=None,
        help="seconds to hold half-press (defaults vary by scenario)",
    )
    parser.add_argument(
        "--full-hold-s",
        type=_nonnegative_float,
        default=None,
        help="seconds to hold half+full (default: 0.35; 0.0 for cancel)",
    )
    parser.add_argument(
        "--post-wait-s",
        type=_nonnegative_float,
        default=None,
        help="seconds to wait after shutter release before post-HUD check (default: 2.0)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run full orchestration against mock QMP and synthesized FAT32 SD image",
    )
    parser.add_argument(
        "--expected-geometry",
        default=DEFAULT_GEOMETRY,
        metavar="WIDTHxHEIGHT",
        help=f"expected active RAW geometry (default: {DEFAULT_GEOMETRY})",
    )
    parser.add_argument(
        "--expected-nef",
        type=_nonnegative_int,
        default=None,
        help="optional exact NEF count override passed to m5_plugin_audit",
    )
    parser.add_argument(
        "--nef-decoder-exe",
        type=Path,
        default=None,
        help="external 14-bit NEF pixel decoder accepting INPUT.NEF OUTPUT.u16le",
    )
    parser.add_argument(
        "--require-nef-pixels",
        action="store_true",
        help="require decoded non-uniform 14-bit RAW pixels for every exported NEF",
    )
    parser.add_argument(
        "--qmp-timeout",
        type=_nonnegative_float,
        default=5.0,
        help="QMP socket timeout in seconds (default: 5.0)",
    )
    parser.add_argument(
        "--qemu-img",
        default="qemu-img",
        help="qemu-img executable for qcow2 SD images",
    )
    parser.add_argument(
        "--err-hashes",
        default=",".join(DEFAULT_ERR_HASHES),
        help="comma-separated SHA-256 prefixes of known Err screens",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="write structured JSON report to path (prints to stdout when omitted)",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=None,
        help="write concise Markdown summary report to path",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.dry_run:
        missing = []
        if not args.qmp_socket:
            missing.append("--qmp-socket")
        if args.sd_image is None:
            missing.append("--sd-image")
        if missing:
            parser.error(f"{', '.join(missing)} required unless --dry-run is specified")

    err_hashes = tuple(
        token.strip().lower() for token in str(args.err_hashes).split(",") if token.strip()
    )

    try:
        report = run_precapture(
            scenario=args.scenario,
            qmp_socket=args.qmp_socket,
            sd_image=args.sd_image,
            out_dir=args.out_dir,
            half_hold_s=args.half_hold_s,
            full_hold_s=args.full_hold_s,
            post_wait_s=args.post_wait_s,
            dry_run=args.dry_run,
            expected_geometry=args.expected_geometry,
            expected_nef=args.expected_nef,
            nef_decoder_exe=args.nef_decoder_exe,
            require_nef_pixels=args.require_nef_pixels,
            qmp_timeout=args.qmp_timeout,
            qemu_img=args.qemu_img,
            err_hashes=err_hashes,
        )
    except (OSError, ValueError, QmpError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    rendered_json = json.dumps(report, indent=2) + "\n"
    rendered_md = render_markdown(report) if args.md_out is not None else None

    try:
        if args.json_out is None:
            print(rendered_json, end="")
        else:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered_json, encoding="utf-8")
        if args.md_out is not None and rendered_md is not None:
            args.md_out.parent.mkdir(parents=True, exist_ok=True)
            args.md_out.write_text(rendered_md, encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
