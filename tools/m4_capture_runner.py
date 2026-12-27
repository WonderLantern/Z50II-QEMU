#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""M4 end-to-end still capture orchestrator for Nikon Z50II C1.03 QEMU.

Chains pre-capture HUD frame hashing, repeated shutter half->full->release
sequences with post-capture liveview recovery checks, virtual SD FAT32 export
via ``tools/sd_export.py``, and independent DX media auditing via
``tools/audit_media_c103.py``. Supports ``--dry-run`` with a built-in mock QMP
monitor and synthetic FAT32 SD card image for offline Windows/host testing.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from z502_webui.qmp_client import QmpClient, QmpError

SD_EXPORT_SCRIPT = REPO_ROOT / "tools" / "sd_export.py"
AUDIT_MEDIA_SCRIPT = REPO_ROOT / "tools" / "audit_media_c103.py"
DEFAULT_OUT_DIR = REPO_ROOT / ".local" / "runs" / "m4-capture"
DEFAULT_GEOMETRY = "5600x3728"

# Known Z50II C1.03 full-frame PPM SHA-256 prefixes for Err screens
# (from tests/inputs_z502.py and tests/m2_menu_regression.py).
DEFAULT_ERR_HASHES: tuple[str, ...] = (
    "84adbe84e6da",
    "1a5a1a84d29c",
    "e1d3914e5da9",
    "55c89db328d7",
)


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    shots: int
    min_jpg: int
    min_nef: int
    dry_run_jpg: int
    dry_run_nef: int
    description: str


SCENARIOS: dict[str, ScenarioSpec] = {
    "jpg3": ScenarioSpec(
        name="jpg3",
        shots=3,
        min_jpg=3,
        min_nef=0,
        dry_run_jpg=3,
        dry_run_nef=0,
        description="3x DX 5600x3728 JPEG still captures",
    ),
    "nef3": ScenarioSpec(
        name="nef3",
        shots=3,
        min_jpg=0,
        min_nef=3,
        dry_run_jpg=0,
        dry_run_nef=3,
        description="3x DX 5600x3728 HE NEF still captures",
    ),
    "combo3x3": ScenarioSpec(
        name="combo3x3",
        shots=3,
        min_jpg=3,
        min_nef=3,
        dry_run_jpg=3,
        dry_run_nef=3,
        description="3x DX JPEG + 3x DX HE NEF combo still captures",
    ),
}


def make_ppm_frame(
    width: int = 64,
    height: int = 48,
    *,
    color: tuple[int, int, int] = (32, 128, 192),
    accent: tuple[int, int, int] = (240, 210, 60),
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
    """Build an all-black P6 PPM frame (used to test black-screen rejection)."""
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


def inspect_ppm_frame(path: Path, err_hashes: Sequence[str] = DEFAULT_ERR_HASHES) -> dict[str, Any]:
    """Read a screendump PPM, compute SHA-256, and check black/Err screen states."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    width, height, pixels = parse_ppm_p6(data)
    is_black = (not pixels) or (max(pixels) == 0)
    normalized_err = tuple(prefix.lower() for prefix in err_hashes if prefix)
    is_err = any(digest.startswith(prefix) for prefix in normalized_err)
    return {
        "path": str(path),
        "sha256": digest,
        "width": width,
        "height": height,
        "size_bytes": len(data),
        "is_black": is_black,
        "is_err": is_err,
    }


def build_synthetic_dx_jpeg(width: int = 5600, height: int = 3728, *, variant: int = 0) -> bytes:
    """Build a valid non-uniform 8-bit grayscale baseline JPEG with Exif."""

    def segment(marker: int, payload: bytes) -> bytes:
        return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload

    dqt = segment(0xDB, bytes(1) + bytes([1]) * 64)
    frame = segment(0xC0, struct.pack(">BHHBBBB", 8, height, width, 1, 1, 0x11, 0))
    dc = bytes((0, 0, 2)) + bytes(14) + bytes((0, 11))
    ac = bytes((16, 1)) + bytes(15) + bytes(1)
    dht = segment(0xC4, dc + ac)
    scan = segment(0xDA, bytes((1, 1, 0, 0, 63, 0)))

    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    split = max(1, min(blocks - 1, (blocks // 2) + (variant * 17)))
    bits = "000" * split + "01011111111110" + "000" * (blocks - split - 1)
    bits += "1" * (-len(bits) % 8)
    entropy = int(bits, 2).to_bytes(len(bits) // 8, "big").replace(b"\xff", b"\xff\x00")
    exif = struct.pack("<2sHIH", b"II", 42, 8, 0) + bytes(4)
    app1 = segment(0xE1, b"Exif\0\0" + exif)
    return b"\xff\xd8" + app1 + dqt + frame + dht + scan + entropy + b"\xff\xd9"


def _tiff_ifd(endian: str, items: Sequence[tuple[int, int, int, int]], next_ifd: int = 0) -> bytes:
    result = bytearray(struct.pack(endian + "H", len(items)))
    for tag, kind, count, value in sorted(items):
        result += struct.pack(endian + "HHI", tag, kind, count)
        if kind == 3 and count == 1:
            result += struct.pack(endian + "H", value) + b"\0\0"
        else:
            result += struct.pack(endian + "I", value)
    result += struct.pack(endian + "I", next_ifd)
    return bytes(result)


def build_synthetic_dx_he_nef(width: int = 5600, height: int = 3728, *, variant: int = 0) -> bytes:
    """Build a valid synthetic DX 14-bit Nikon HE NEF (TicoRAW container + JPEG preview)."""
    endian = "<"
    header = b"II" + struct.pack(endian + "HI", 42, 8)
    root, raw, exif, maker, preview = (8, 96, 256, 312, 400)
    thumbnail = build_synthetic_dx_jpeg(16, 8, variant=0)
    sensor = b"\xff\x10\xff\x50synthetic-he-" + f"{variant:04d}".encode("ascii") + b"\xff\x11"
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
                (258, 3, 1, 14),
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
        + struct.pack(endian + "H", 13)
    )
    place(exif, _tiff_ifd(endian, [(37500, 7, len(makernote), maker)]))
    place(maker, makernote)
    place(preview, thumbnail)
    place(pixels, sensor)
    place(model, model_string)
    return bytes(payload)


def _format_fat_83_name(filename: str) -> bytes:
    stem, dot, ext = filename.upper().partition(".")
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

    # Cluster 2: root, Cluster 3: DCIM, Clusters 4..(4+dir_clusters_needed-1): 100NZ502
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
    for offset_idx in range(dir_clusters_needed):
        c = 4 + offset_idx
        set_fat(c, c + 1 if offset_idx + 1 < dir_clusters_needed else eoc)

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
    jpg_count: int,
    nef_count: int,
    width: int = 5600,
    height: int = 3728,
) -> Path:
    """Create a synthetic FAT32 SD card image with requested DX JPG/NEF counts."""
    files: list[tuple[str, bytes]] = []
    for idx in range(1, jpg_count + 1):
        files.append((f"DSC_{idx:04d}.JPG", build_synthetic_dx_jpeg(width, height, variant=idx)))
    for idx in range(1, nef_count + 1):
        files.append((f"DSC_{idx:04d}.NEF", build_synthetic_dx_he_nef(width, height, variant=idx)))
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(build_synthetic_fat32_image(files))
    return dest


class MockQmp:
    """Deterministic in-process QMP monitor for --dry-run and unit tests."""

    def __init__(
        self,
        *,
        pre_frame: bytes | None = None,
        post_frame_factory: Callable[[int], bytes] | None = None,
        running: bool = True,
    ):
        self.properties: dict[str, Any] = {"mcu-keys": ""}
        self.key_history: list[str] = []
        self.shot_count: int = 0
        self.running = running
        self.pre_frame = pre_frame if pre_frame is not None else make_ppm_frame(stripe_row=8)
        self.post_frame_factory = post_frame_factory
        self._saw_full_press = False

    def execute(self, command: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        arguments = arguments or {}
        if command == "query-status":
            return {"status": "running" if self.running else "paused", "running": self.running}
        if command == "qom-set":
            prop = arguments["property"]
            value = arguments["value"]
            self.properties[prop] = value
            if prop == "mcu-keys":
                self.key_history.append(str(value))
                if "full" in str(value):
                    self._saw_full_press = True
                elif value == "" and self._saw_full_press:
                    self.shot_count += 1
                    self._saw_full_press = False
            return {}
        if command == "qom-get":
            prop = arguments["property"]
            return self.properties.get(prop, "")
        if command == "screendump":
            target = Path(arguments["filename"])
            target.parent.mkdir(parents=True, exist_ok=True)
            if self.shot_count == 0:
                frame_bytes = self.pre_frame
            elif self.post_frame_factory is not None:
                frame_bytes = self.post_frame_factory(self.shot_count)
            else:
                frame_bytes = self.pre_frame
            target.write_bytes(frame_bytes)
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


def run_capture(
    *,
    scenario: str,
    qmp_socket: str | None = None,
    sd_image: Path | None = None,
    out_dir: Path = DEFAULT_OUT_DIR,
    dry_run: bool = False,
    shots: int | None = None,
    half_hold: float | None = None,
    full_hold: float | None = None,
    shot_interval: float | None = None,
    recovery_timeout: float | None = None,
    poll_interval: float | None = None,
    qmp_timeout: float = 5.0,
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
    require_exact_hud: bool = False,
    qemu_img: str = "qemu-img",
    nef_decoder: str | None = None,
    nef_decoder_exe: Path | None = None,
    require_nef_pixels: bool = False,
    expected_geometry: str = DEFAULT_GEOMETRY,
    qmp_client: Any | None = None,
) -> dict[str, Any]:
    """Execute the full M4 still capture orchestration pipeline and return a report."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unsupported scenario: {scenario!r}")
    spec = SCENARIOS[scenario]
    shot_count = shots if shots is not None else spec.shots
    if shot_count <= 0:
        raise ValueError("shots must be a positive integer")

    width, height = _parse_geometry(expected_geometry)

    # Default timing: instant in --dry-run unless overridden by caller.
    eff_half_hold = (0.0 if dry_run else 0.35) if half_hold is None else half_hold
    eff_full_hold = (0.0 if dry_run else 0.25) if full_hold is None else full_hold
    eff_shot_interval = (0.0 if dry_run else 1.5) if shot_interval is None else shot_interval
    eff_recovery_timeout = (0.0 if dry_run else 15.0) if recovery_timeout is None else recovery_timeout
    eff_poll_interval = (0.0 if dry_run else 0.4) if poll_interval is None else poll_interval
    eff_nef_decoder = ("none" if dry_run else "auto") if nef_decoder is None else nef_decoder

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    run_started = time.monotonic()
    steps: list[dict[str, Any]] = []
    errors: list[str] = []

    if qmp_client is not None:
        qmp = qmp_client
    elif dry_run:
        qmp = MockQmp()
    else:
        if not qmp_socket:
            raise ValueError("--qmp-socket is required unless --dry-run is set")
        qmp = QmpClient(qmp_socket, timeout=qmp_timeout)

    # Step 1: Pre-capture baseline HUD frame hash
    pre_hud_sha256: str | None = None
    pre_hud_ok = False
    step1_start = time.monotonic()
    pre_frame_path = _unique_child_path(frames_dir, "pre_hud", ".ppm")
    step1_detail: dict[str, Any] = {"name": "pre_capture_hud"}
    try:
        pre_info = _qmp_screendump(qmp, pre_frame_path, err_hashes)
        pre_hud_sha256 = pre_info["sha256"]
        if pre_info["is_black"]:
            errors.append(f"pre-capture HUD frame is black ({pre_hud_sha256[:12]})")
        elif pre_info["is_err"]:
            errors.append(f"pre-capture HUD frame matched known Err screen ({pre_hud_sha256[:12]})")
        else:
            pre_hud_ok = True
        step1_detail.update(
            ok=pre_hud_ok,
            status="pass" if pre_hud_ok else "fail",
            frame_sha256=pre_hud_sha256,
            is_black=pre_info["is_black"],
            is_err=pre_info["is_err"],
            frame_path=pre_info["path"],
        )
    except (QmpError, OSError, ValueError) as exc:
        errors.append(f"pre-capture HUD capture failed: {exc}")
        step1_detail.update(ok=False, status="error", error=str(exc))
    step1_detail["duration_s"] = round(time.monotonic() - step1_start, 4)
    steps.append(step1_detail)

    # Step 2: Shutter sequence (half -> full -> release) + post-shot HUD recovery check
    shots_report: list[dict[str, Any]] = []
    capture_ok = True
    all_shots_recovered = True
    last_post_hud_sha256: str | None = None
    step2_start = time.monotonic()

    for shot_idx in range(1, shot_count + 1):
        shot_started = time.monotonic()
        shot_entry: dict[str, Any] = {"shot_index": shot_idx}
        try:
            try:
                _set_mcu_keys(qmp, "half")
                if eff_half_hold > 0:
                    time.sleep(eff_half_hold)
                _set_mcu_keys(qmp, "half+full")
                if eff_full_hold > 0:
                    time.sleep(eff_full_hold)
            finally:
                _set_mcu_keys(qmp, "")

            if eff_shot_interval > 0:
                time.sleep(eff_shot_interval)

            post_frame_path = _unique_child_path(frames_dir, f"shot_{shot_idx:02d}_post", ".ppm")
            deadline = time.monotonic() + max(0.0, eff_recovery_timeout)
            recovered = False
            last_info: dict[str, Any] | None = None
            while True:
                last_info = _qmp_screendump(qmp, post_frame_path, err_hashes)
                sha = last_info["sha256"]
                valid_hud = (
                    not last_info["is_black"]
                    and not last_info["is_err"]
                    and (not require_exact_hud or sha == pre_hud_sha256)
                )
                if valid_hud:
                    recovered = True
                    break
                if time.monotonic() >= deadline:
                    break
                if eff_poll_interval > 0:
                    time.sleep(min(eff_poll_interval, max(0.0, deadline - time.monotonic())))

            assert last_info is not None
            last_post_hud_sha256 = last_info["sha256"]
            shot_entry.update(
                post_hud_sha256=last_info["sha256"],
                matches_pre_hud=(last_info["sha256"] == pre_hud_sha256),
                is_black=last_info["is_black"],
                is_err=last_info["is_err"],
                recovered=recovered,
                frame_path=last_info["path"],
                ok=recovered,
            )
            if not recovered:
                all_shots_recovered = False
                if last_info["is_err"]:
                    reason = f"shot {shot_idx}: post-capture frame matched Err screen ({last_info['sha256'][:12]})"
                elif last_info["is_black"]:
                    reason = f"shot {shot_idx}: post-capture frame stayed black ({last_info['sha256'][:12]})"
                else:
                    reason = (
                        f"shot {shot_idx}: post-capture HUD hash {last_info['sha256'][:12]} "
                        f"did not match pre-HUD {str(pre_hud_sha256)[:12]}"
                    )
                shot_entry["error"] = reason
                errors.append(reason)
        except (QmpError, OSError, ValueError) as exc:
            capture_ok = False
            all_shots_recovered = False
            reason = f"shot {shot_idx}: shutter/screendump error: {exc}"
            shot_entry.update(ok=False, recovered=False, error=reason)
            errors.append(reason)

        shot_entry["duration_s"] = round(time.monotonic() - shot_started, 4)
        shots_report.append(shot_entry)

    liveview_recovered = bool(pre_hud_ok and all_shots_recovered and len(shots_report) == shot_count)
    steps.append(
        {
            "name": "shutter_sequence",
            "ok": capture_ok and liveview_recovered,
            "status": "pass" if (capture_ok and liveview_recovered) else "fail",
            "shots_requested": shot_count,
            "shots_completed": len(shots_report),
            "capture_ok": capture_ok,
            "liveview_recovered": liveview_recovered,
            "post_hud_sha256": last_post_hud_sha256,
            "duration_s": round(time.monotonic() - step2_start, 4),
        }
    )

    # Step 3: Export DCIM files from virtual SD card via tools/sd_export.py
    step3_start = time.monotonic()
    export_ok = False
    export_dir = _unique_child_path(out_dir, "sd_export")
    export_summary: dict[str, Any] = {"export_dir": str(export_dir)}
    effective_sd_image: Path | None = Path(sd_image).resolve() if sd_image is not None else None

    try:
        if effective_sd_image is None:
            if dry_run:
                synthetic_img = _unique_child_path(out_dir, "synthetic_sd", ".img")
                effective_sd_image = build_scenario_sd_image(
                    synthetic_img,
                    jpg_count=spec.dry_run_jpg,
                    nef_count=spec.dry_run_nef,
                    width=width,
                    height=height,
                )
            else:
                raise ValueError("--sd-image is required unless --dry-run is set")

        export_summary["sd_image"] = str(effective_sd_image)
        export_cmd = [
            sys.executable,
            str(SD_EXPORT_SCRIPT),
            str(effective_sd_image),
            "--output",
            str(export_dir),
            "--qemu-img",
            qemu_img,
        ]
        proc = subprocess.run(
            export_cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        export_summary["returncode"] = proc.returncode
        if proc.returncode == 0:
            manifest = json.loads(proc.stdout)
            export_ok = True
            export_summary["jpg_count"] = manifest.get("jpg_count", 0)
            export_summary["nef_count"] = manifest.get("nef_count", 0)
            export_summary["files"] = manifest.get("files", [])
        else:
            detail = (proc.stderr or proc.stdout).strip() or f"sd_export exited {proc.returncode}"
            export_summary["error"] = detail
            errors.append(f"sd_export failed: {detail}")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        export_summary["error"] = str(exc)
        errors.append(f"sd_export failed: {exc}")

    steps.append(
        {
            "name": "sd_export",
            "ok": export_ok,
            "status": "pass" if export_ok else "fail",
            "sd_image": export_summary.get("sd_image"),
            "export_dir": str(export_dir),
            "jpg_count": export_summary.get("jpg_count", 0),
            "nef_count": export_summary.get("nef_count", 0),
            "duration_s": round(time.monotonic() - step3_start, 4),
        }
    )

    # Step 4: Audit exported media via tools/audit_media_c103.py
    step4_start = time.monotonic()
    audit_ok = False
    audit_json_path = _unique_child_path(out_dir, "audit_report", ".json")
    audit_summary: dict[str, Any] = {
        "report_path": str(audit_json_path),
        "min_jpg": spec.min_jpg,
        "min_nef": spec.min_nef,
        "expected_geometry": [width, height],
    }

    if export_ok and export_dir.is_dir():
        audit_cmd = [
            sys.executable,
            str(AUDIT_MEDIA_SCRIPT),
            str(export_dir),
            "--expected-geometry",
            f"{width}x{height}",
            "--min-jpg",
            str(spec.min_jpg),
            "--min-nef",
            str(spec.min_nef),
            "--json-out",
            str(audit_json_path),
        ]
        if nef_decoder_exe is not None:
            audit_cmd.extend(["--nef-decoder-exe", str(Path(nef_decoder_exe).resolve())])
        else:
            audit_cmd.extend(["--nef-decoder", eff_nef_decoder])
        if require_nef_pixels:
            audit_cmd.append("--require-nef-pixels")

        try:
            proc = subprocess.run(
                audit_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            audit_summary["returncode"] = proc.returncode
            if audit_json_path.is_file():
                audit_data = json.loads(audit_json_path.read_text(encoding="utf-8"))
                audit_summary["jpg_count"] = audit_data.get("jpg_count", 0)
                audit_summary["nef_count"] = audit_data.get("nef_count", 0)
                audit_summary["errors"] = audit_data.get("errors", [])
                audit_summary["pass"] = bool(audit_data.get("pass"))
                audit_ok = proc.returncode == 0 and bool(audit_data.get("pass"))
                if not audit_ok:
                    for err in audit_data.get("errors", []):
                        errors.append(f"audit_media_c103: {err}")
                    if not audit_data.get("errors"):
                        errors.append(f"audit_media_c103 exited {proc.returncode}")
            else:
                detail = (proc.stderr or proc.stdout).strip() or f"audit exited {proc.returncode}"
                audit_summary["error"] = detail
                errors.append(f"audit_media_c103 failed: {detail}")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            audit_summary["error"] = str(exc)
            errors.append(f"audit_media_c103 failed: {exc}")
    else:
        audit_summary["skipped"] = True
        audit_summary["error"] = "skipped because sd_export did not succeed"

    steps.append(
        {
            "name": "media_audit",
            "ok": audit_ok,
            "status": "pass" if audit_ok else ("skipped" if audit_summary.get("skipped") else "fail"),
            "jpg_count": audit_summary.get("jpg_count", 0),
            "nef_count": audit_summary.get("nef_count", 0),
            "min_jpg": spec.min_jpg,
            "min_nef": spec.min_nef,
            "report_path": str(audit_json_path),
            "duration_s": round(time.monotonic() - step4_start, 4),
        }
    )

    overall_pass = bool(capture_ok and liveview_recovered and export_ok and audit_ok)
    return {
        "schema": "z502-c103-m4-capture-report/1",
        "scenario": scenario,
        "description": spec.description,
        "dry_run": dry_run,
        "pass": overall_pass,
        "capture_ok": capture_ok,
        "liveview_recovered": liveview_recovered,
        "export_ok": export_ok,
        "audit_ok": audit_ok,
        "pre_hud_sha256": pre_hud_sha256,
        "post_hud_sha256": last_post_hud_sha256,
        "shots": shots_report,
        "steps": steps,
        "export": export_summary,
        "audit": audit_summary,
        "errors": errors,
        "total_duration_s": round(time.monotonic() - run_started, 4),
    }


_ABS_WIN_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^\s'\"<>|,;)]+")
_ABS_POSIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.:/-])/(?:home|Users|tmp|var|mnt|opt|etc|root|working_dir|private|Volumes)(?:/[^\s'\"<>|,;)]+)*"
)


def _md_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _collect_private_paths(report: dict[str, Any]) -> list[tuple[str, str]]:
    labeled: list[tuple[str, str]] = []

    def add(label: str, raw: Any) -> None:
        if not isinstance(raw, str) or not raw:
            return
        labeled.append((label, raw))
        try:
            resolved = str(Path(raw).resolve())
            if resolved != raw:
                labeled.append((label, resolved))
        except OSError:
            pass

    export_info = report.get("export")
    if isinstance(export_info, dict):
        add("<sd-image>", export_info.get("sd_image"))
        add("<export-dir>", export_info.get("export_dir"))

    audit_info = report.get("audit")
    if isinstance(audit_info, dict):
        add("<audit-report>", audit_info.get("report_path"))

    for step in report.get("steps") or []:
        if isinstance(step, dict):
            add("<frame>", step.get("frame_path"))
            add("<sd-image>", step.get("sd_image"))
            add("<export-dir>", step.get("export_dir"))
            add("<audit-report>", step.get("report_path"))

    for shot in report.get("shots") or []:
        if isinstance(shot, dict):
            add("<frame>", shot.get("frame_path"))

    labeled.sort(key=lambda pair: len(pair[1]), reverse=True)
    return labeled


def _sanitize_private_paths(text: str, labeled_paths: Sequence[tuple[str, str]]) -> str:
    sanitized = text
    for label, raw_path in labeled_paths:
        if raw_path and raw_path in sanitized:
            sanitized = sanitized.replace(raw_path, label)
        posix_variant = raw_path.replace("\\", "/")
        if posix_variant and posix_variant in sanitized:
            sanitized = sanitized.replace(posix_variant, label)
    sanitized = _ABS_WIN_PATH_RE.sub("<path>", sanitized)
    sanitized = _ABS_POSIX_PATH_RE.sub("<path>", sanitized)
    return sanitized


def _format_geometry(value: Any) -> str:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f"{value[0]}x{value[1]}"
    return "-"


def render_markdown(report: dict[str, Any]) -> str:
    """Render a structured, privacy-safe Markdown M4 capture acceptance report."""
    passed = bool(report.get("pass", False))
    verdict = "PASS" if passed else "FAIL"
    scenario = str(report.get("scenario", "unknown"))
    description = str(report.get("description") or "")
    mode = "dry-run" if report.get("dry_run") else "live"
    total_duration = float(report.get("total_duration_s", 0.0))

    capture_ok = bool(report.get("capture_ok", False))
    liveview_recovered = bool(report.get("liveview_recovered", False))
    export_ok = bool(report.get("export_ok", False))
    audit_ok = bool(report.get("audit_ok", False))

    export_info = report.get("export") if isinstance(report.get("export"), dict) else {}
    audit_info = report.get("audit") if isinstance(report.get("audit"), dict) else {}
    export_jpg = int(export_info.get("jpg_count", 0))
    export_nef = int(export_info.get("nef_count", 0))
    audit_jpg = int(audit_info.get("jpg_count", export_jpg))
    audit_nef = int(audit_info.get("nef_count", export_nef))
    min_jpg = audit_info.get("min_jpg", 0)
    min_nef = audit_info.get("min_nef", 0)
    jpg_count = audit_jpg if "jpg_count" in audit_info else export_jpg
    nef_count = audit_nef if "nef_count" in audit_info else export_nef
    geometry_str = _format_geometry(audit_info.get("expected_geometry"))

    pre_hud = report.get("pre_hud_sha256")
    post_hud = report.get("post_hud_sha256")
    pre_hud_short = f"`{pre_hud[:16]}`" if isinstance(pre_hud, str) and pre_hud else "-"
    post_hud_short = f"`{post_hud[:16]}`" if isinstance(post_hud, str) and post_hud else "-"

    shots = report.get("shots") if isinstance(report.get("shots"), list) else []
    steps = report.get("steps") if isinstance(report.get("steps"), list) else []
    errors = report.get("errors") if isinstance(report.get("errors"), list) else []
    labeled_paths = _collect_private_paths(report)

    def _flag(ok: bool) -> str:
        return "PASS" if ok else "FAIL"

    lines = [
        "# M4 Still Capture Acceptance Report",
        "",
        f"**VERDICT: {verdict}**",
        "",
        f"- **Scenario**: `{_md_cell(scenario)}`" + (f" ({_md_cell(description)})" if description else ""),
        f"- **Verdict**: `{verdict}`",
        f"- **Mode**: `{mode}`",
        f"- **Total Duration**: `{total_duration:.4f}s`",
        "",
        "## Gate Summary",
        "",
        "| Check | Result | Value | Details |",
        "| --- | --- | --- | --- |",
        f"| `capture_ok` | **{_flag(capture_ok)}** | `{str(capture_ok).lower()}` | `{len(shots)}` shot(s) executed |",
        f"| `liveview_recovered` | **{_flag(liveview_recovered)}** | `{str(liveview_recovered).lower()}` | pre-HUD {pre_hud_short}, post-HUD {post_hud_short} |",
        f"| `export_ok` | **{_flag(export_ok)}** | `{str(export_ok).lower()}` | `jpg_count={export_jpg}`, `nef_count={export_nef}` |",
        f"| `audit_ok` | **{_flag(audit_ok)}** | `{str(audit_ok).lower()}` | `jpg_count={audit_jpg}` (min `{min_jpg}`), `nef_count={audit_nef}` (min `{min_nef}`) |",
        "",
        "## Media & HUD Summary",
        "",
        f"- **`jpg_count`**: `{jpg_count}` (exported: `{export_jpg}`, audited: `{audit_jpg}`, min: `{min_jpg}`)",
        f"- **`nef_count`**: `{nef_count}` (exported: `{export_nef}`, audited: `{audit_nef}`, min: `{min_nef}`)",
        f"- **Expected Geometry**: `{geometry_str}`",
        f"- **Pre-Capture HUD SHA-256**: " + (f"`{pre_hud}`" if pre_hud else "-"),
        f"- **Final Post-Capture HUD SHA-256**: " + (f"`{post_hud}`" if post_hud else "-"),
        "",
        "## Per-Shot HUD SHA-256 & Timing",
        "",
    ]

    if shots:
        lines.extend([
            "| Shot | Status | Recovered | Matches Pre-HUD | Err | Black | Post-HUD SHA-256 | Duration (s) |",
            "| ---: | --- | --- | --- | --- | --- | --- | ---: |",
        ])
        for shot in shots:
            shot_idx = shot.get("shot_index", "-")
            shot_ok = bool(shot.get("ok", False))
            recovered = bool(shot.get("recovered", False))
            matches_pre = bool(shot.get("matches_pre_hud", False))
            is_err = bool(shot.get("is_err", False))
            is_black = bool(shot.get("is_black", False))
            sha = shot.get("post_hud_sha256")
            sha_cell = f"`{sha}`" if isinstance(sha, str) and sha else "-"
            duration = float(shot.get("duration_s", 0.0))
            lines.append(
                f"| {shot_idx} | **{_flag(shot_ok)}** | `{str(recovered).lower()}` | "
                f"`{str(matches_pre).lower()}` | `{str(is_err).lower()}` | "
                f"`{str(is_black).lower()}` | {sha_cell} | {duration:.4f} |"
            )
    else:
        lines.append("_No shots recorded._")

    if steps:
        lines.extend([
            "",
            "## Pipeline Steps",
            "",
            "| Step | Status | Duration (s) |",
            "| --- | --- | ---: |",
        ])
        for step in steps:
            step_name = _md_cell(step.get("name", "unknown"))
            step_status = _md_cell(str(step.get("status", "fail")).upper())
            step_dur = float(step.get("duration_s", 0.0))
            lines.append(f"| `{step_name}` | **{step_status}** | {step_dur:.4f} |")

    lines.extend(["", "## Diagnostics & Errors", ""])
    if passed and not errors:
        lines.append(f"No errors detected. Scenario `{_md_cell(scenario)}` passed all M4 still capture checks.")
    else:
        lines.append(f"Capture run **FAILED** with `{len(errors)}` error(s):")
        lines.append("")
        for err in errors:
            safe_err = _sanitize_private_paths(str(err), labeled_paths).replace("\r", " ").replace("\n", " ")
            lines.append(f"- {safe_err}")

    return "\n".join(lines).rstrip() + "\n"


def _nonnegative_float(value: str) -> float:
    parsed = float(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("expected a non-negative number")
    return parsed


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="M4 end-to-end still capture orchestrator for Z50II C1.03 QEMU."
    )
    parser.add_argument(
        "--scenario",
        choices=tuple(SCENARIOS.keys()),
        required=True,
        help="M4 acceptance scenario: jpg3 (3 JPG), nef3 (3 HE NEF), or combo3x3 (3 JPG + 3 HE NEF)",
    )
    parser.add_argument(
        "--qmp-socket",
        help="QMP Unix socket path or tcp:127.0.0.1:PORT (not needed in --dry-run)",
    )
    parser.add_argument(
        "--sd-image",
        type=Path,
        help="virtual FAT32/qcow2 SD card image path (synthesized automatically in --dry-run if omitted)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"output run directory (default: {DEFAULT_OUT_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run full pipeline with built-in mock QMP and synthetic FAT32 SD image (no QEMU)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="write structured M4 acceptance JSON report to this path",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="write structured Markdown M4 acceptance report to this path",
    )
    parser.add_argument("--shots", type=_positive_int, help="override number of shutter releases")
    parser.add_argument("--half-hold", type=_nonnegative_float, help="half-press hold seconds")
    parser.add_argument("--full-hold", type=_nonnegative_float, help="full-press hold seconds")
    parser.add_argument("--shot-interval", type=_nonnegative_float, help="pause seconds between shots")
    parser.add_argument("--recovery-timeout", type=_nonnegative_float, help="post-shot HUD recovery timeout seconds")
    parser.add_argument("--poll-interval", type=_nonnegative_float, help="post-shot HUD poll interval seconds")
    parser.add_argument("--qmp-timeout", type=_nonnegative_float, default=5.0, help="QMP socket timeout seconds")
    parser.add_argument(
        "--err-hashes",
        default=",".join(DEFAULT_ERR_HASHES),
        help="comma-separated known Err screen PPM SHA-256 prefixes",
    )
    parser.add_argument(
        "--require-exact-hud",
        action="store_true",
        help="require post-capture HUD SHA-256 to match pre_hud_sha256 exactly",
    )
    parser.add_argument("--qemu-img", default="qemu-img", help="qemu-img executable for qcow2 SD images")
    parser.add_argument(
        "--nef-decoder",
        choices=("auto", "rawpy", "tifffile", "none"),
        help="NEF pixel decoder passed to audit_media_c103.py (default: none in --dry-run, auto otherwise)",
    )
    parser.add_argument("--nef-decoder-exe", type=Path, help="external NEF decoder executable")
    parser.add_argument(
        "--require-nef-pixels",
        action="store_true",
        help="require nonuniform decoded RAW pixels in audit_media_c103.py",
    )
    parser.add_argument(
        "--expected-geometry",
        default=DEFAULT_GEOMETRY,
        metavar="WIDTHxHEIGHT",
        help=f"expected DX media geometry (default: {DEFAULT_GEOMETRY})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.dry_run and not args.qmp_socket:
        parser.error("--qmp-socket is required unless --dry-run is specified")
    if not args.dry_run and args.sd_image is None:
        parser.error("--sd-image is required unless --dry-run is specified")
    if (
        args.json_out is not None
        and args.md_out is not None
        and args.json_out.resolve() == args.md_out.resolve()
    ):
        parser.error("--json-out and --md-out must point to different files")

    err_hashes = tuple(part.strip().lower() for part in args.err_hashes.split(",") if part.strip())
    report = run_capture(
        scenario=args.scenario,
        qmp_socket=args.qmp_socket,
        sd_image=args.sd_image,
        out_dir=args.out_dir,
        dry_run=args.dry_run,
        shots=args.shots,
        half_hold=args.half_hold,
        full_hold=args.full_hold,
        shot_interval=args.shot_interval,
        recovery_timeout=args.recovery_timeout,
        poll_interval=args.poll_interval,
        qmp_timeout=args.qmp_timeout,
        err_hashes=err_hashes,
        require_exact_hud=args.require_exact_hud,
        qemu_img=args.qemu_img,
        nef_decoder=args.nef_decoder,
        nef_decoder_exe=args.nef_decoder_exe,
        require_nef_pixels=args.require_nef_pixels,
        expected_geometry=args.expected_geometry,
    )

    rendered = json.dumps(report, indent=2) + "\n"
    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")

    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(render_markdown(report), encoding="utf-8")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
