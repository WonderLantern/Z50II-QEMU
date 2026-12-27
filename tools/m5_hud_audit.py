#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Automated 720x480 HUD frame ROI and four-mode regression auditor for v18 battery HUD."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys

EXPECTED_WIDTH = 720
EXPECTED_HEIGHT = 480
EXPECTED_GEOMETRY = (EXPECTED_WIDTH, EXPECTED_HEIGHT)
DEFAULT_REQUIRED_MODES = ("view15", "view16", "view17", "view18")
# Known M1-4 full-frame PPM SHA-256 prefixes for the two phases of the Err screen.
DEFAULT_ERR_HASHES = ("84adbe84e6da", "1a5a1a84d29c")
IMAGE_SUFFIXES = {".ppm", ".png"}
GEOMETRY_PATTERN = re.compile(r"^(\d+)[xX](\d+)$")


@dataclass(frozen=True)
class Roi:
    x: int
    y: int
    w: int
    h: int

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    def validate(self, width: int, height: int) -> None:
        if self.x < 0 or self.y < 0 or self.w <= 0 or self.h <= 0:
            raise ValueError(
                f"invalid ROI ({self.x},{self.y},{self.w},{self.h}): "
                "x,y must be >= 0 and w,h must be > 0"
            )
        if self.x + self.w > width or self.y + self.h > height:
            raise ValueError(
                f"ROI ({self.x},{self.y},{self.w},{self.h}) exceeds frame bounds "
                f"{width}x{height}"
            )


# Default v18 battery HUD strip in 720x480 scanout coordinates (measured in M5-3g).
DEFAULT_BATTERY_ROI = Roi(650, 392, 70, 38)


@dataclass(frozen=True)
class FrameImage:
    width: int
    height: int
    rgb: bytes
    file_sha256: str
    pixel_sha256: str
    format_name: str


def parse_geometry(text: str) -> tuple[int, int]:
    match = GEOMETRY_PATTERN.match(text.strip())
    if match is None:
        raise argparse.ArgumentTypeError(f"invalid geometry {text!r}; expected WIDTHxHEIGHT")
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise argparse.ArgumentTypeError("geometry dimensions must be positive")
    return width, height


def parse_roi(text: str) -> Roi:
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError(f"invalid ROI {text!r}; expected x,y,w,h")
    try:
        x, y, w, h = (int(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ROI {text!r}; coordinates must be integers") from exc
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("ROI requires x>=0, y>=0, w>0, h>0")
    return Roi(x, y, w, h)


def parse_nonnegative_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid float {text!r}") from exc
    if value < 0.0:
        raise argparse.ArgumentTypeError("value must be >= 0")
    return value


def parse_nonnegative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid integer {text!r}") from exc
    if value < 0:
        raise argparse.ArgumentTypeError("value must be >= 0")
    return value


def normalize_hash_pattern(raw: str) -> str:
    cleaned = raw.strip().lower()
    if not cleaned or any(ch not in "0123456789abcdef" for ch in cleaned) or len(cleaned) > 64:
        raise ValueError(f"invalid SHA-256 hash/prefix: {raw!r}")
    return cleaned


def match_forbidden_hash(digest: str, forbidden: tuple[str, ...] | list[str]) -> str | None:
    lower = digest.lower()
    for pattern in forbidden:
        if lower.startswith(pattern):
            return pattern
    return None


def parse_ppm_p6(data: bytes) -> tuple[int, int, bytes]:
    """Parse binary Netpbm PPM P6 using only the Python standard library.

    Strictly consumes only the single whitespace byte after maxval so a leading
    raster byte equal to whitespace (e.g. 0x0a or 0x20) is preserved verbatim.
    """
    length = len(data)
    pos = 0
    tokens: list[bytes] = []
    whitespace = b" \t\r\n"

    while len(tokens) < 4:
        while pos < length and data[pos:pos + 1] in whitespace:
            pos += 1
        if pos >= length:
            raise ValueError("truncated PPM header")
        if data[pos:pos + 1] == b"#":
            nl = data.find(b"\n", pos)
            if nl == -1:
                raise ValueError("unterminated comment in PPM header")
            pos = nl + 1
            continue
        start = pos
        while pos < length and data[pos:pos + 1] not in whitespace and data[pos:pos + 1] != b"#":
            pos += 1
        tokens.append(data[start:pos])
        if len(tokens) == 4:
            # Per Netpbm P6 specification, exactly one whitespace byte separates
            # maxval from binary pixel raster data.
            if pos >= length or data[pos:pos + 1] not in whitespace:
                raise ValueError("missing single whitespace separator after PPM maxval")
            pos += 1

    magic, width_b, height_b, maxval_b = tokens
    if magic != b"P6":
        raise ValueError(f"unsupported PPM magic {magic!r}; expected b'P6'")

    try:
        width = int(width_b)
        height = int(height_b)
        maxval = int(maxval_b)
    except ValueError as exc:
        raise ValueError("non-integer PPM header dimensions or maxval") from exc

    if width <= 0 or height <= 0:
        raise ValueError(f"invalid PPM dimensions: {width}x{height}")
    if maxval != 255:
        raise ValueError(f"unsupported PPM maxval {maxval}; expected 255")

    expected_bytes = width * height * 3
    raster = data[pos:]
    if len(raster) != expected_bytes:
        raise ValueError(
            f"PPM pixel payload length mismatch: expected {expected_bytes} bytes "
            f"for {width}x{height} RGB, got {len(raster)}"
        )
    return width, height, raster


def load_frame(path: Path) -> FrameImage:
    raw = path.read_bytes()
    if not raw:
        raise ValueError(f"{path.name}: empty image file")

    file_sha256 = hashlib.sha256(raw).hexdigest()
    suffix = path.suffix.lower()

    if raw[:2] == b"P6" or suffix == ".ppm":
        width, height, rgb = parse_ppm_p6(raw)
        format_name = "ppm_p6"
    elif suffix == ".png" or raw[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            from PIL import Image  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ValueError(
                f"{path.name}: PNG input requires Pillow (install Pillow or provide PPM P6)"
            ) from exc
        with Image.open(path) as img:
            rgb_img = img.convert("RGB")
            width, height = rgb_img.size
            rgb = rgb_img.tobytes()
        format_name = "png"
    else:
        raise ValueError(f"{path.name}: unsupported image format (expected PPM P6 or PNG)")

    pixel_sha256 = hashlib.sha256(rgb).hexdigest()
    return FrameImage(
        width=width,
        height=height,
        rgb=rgb,
        file_sha256=file_sha256,
        pixel_sha256=pixel_sha256,
        format_name=format_name,
    )


def is_all_black(rgb: bytes) -> bool:
    return not any(rgb)


def is_uniform_color(rgb: bytes) -> bool:
    if len(rgb) < 3:
        return True
    first = rgb[:3]
    return rgb == first * (len(rgb) // 3)


def extract_roi_bytes(frame: FrameImage, roi: Roi) -> bytes:
    roi.validate(frame.width, frame.height)
    if roi.x == 0 and roi.y == 0 and roi.w == frame.width and roi.h == frame.height:
        return frame.rgb
    stride = frame.width * 3
    row_bytes = roi.w * 3
    x_off = roi.x * 3
    chunks = [
        frame.rgb[(roi.y + dy) * stride + x_off:(roi.y + dy) * stride + x_off + row_bytes]
        for dy in range(roi.h)
    ]
    return b"".join(chunks)


def count_foreground_pixels(rgb: bytes, threshold: int = 0) -> int:
    """Count RGB pixels with any channel strictly greater than threshold."""
    if threshold <= 0:
        return sum(
            1 for i in range(0, len(rgb), 3)
            if rgb[i] or rgb[i + 1] or rgb[i + 2]
        )
    return sum(
        1 for i in range(0, len(rgb), 3)
        if rgb[i] > threshold or rgb[i + 1] > threshold or rgb[i + 2] > threshold
    )


def diff_rgb_buffers(buf_a: bytes, buf_b: bytes) -> dict[str, int | float]:
    if len(buf_a) != len(buf_b):
        raise ValueError(f"RGB buffer size mismatch: {len(buf_a)} vs {len(buf_b)}")
    total_pixels = len(buf_a) // 3
    if total_pixels == 0:
        return {
            "total_pixels": 0,
            "diff_pixels": 0,
            "diff_ratio": 0.0,
            "mean_abs_channel_diff": 0.0,
        }

    diff_pixels = 0
    abs_channel_sum = 0
    for i in range(0, len(buf_a), 3):
        dr = abs(buf_a[i] - buf_b[i])
        dg = abs(buf_a[i + 1] - buf_b[i + 1])
        db = abs(buf_a[i + 2] - buf_b[i + 2])
        if dr or dg or db:
            diff_pixels += 1
            abs_channel_sum += dr + dg + db

    return {
        "total_pixels": total_pixels,
        "diff_pixels": diff_pixels,
        "diff_ratio": round(diff_pixels / total_pixels, 6),
        "mean_abs_channel_diff": round(abs_channel_sum / (total_pixels * 3), 4),
    }


def inspect_frame(
    path: Path,
    *,
    expected_geometry: tuple[int, int] = EXPECTED_GEOMETRY,
    roi: Roi = DEFAULT_BATTERY_ROI,
    forbid_hashes: tuple[str, ...] = (),
    fg_threshold: int = 0,
) -> tuple[FrameImage | None, dict]:
    errors: list[str] = []
    if not path.exists():
        errors.append(f"{path}: file does not exist")
        return None, {
            "path": str(path),
            "pass": False,
            "errors": errors,
        }

    try:
        frame = load_frame(path)
    except (OSError, ValueError) as exc:
        errors.append(str(exc))
        return None, {
            "path": str(path),
            "pass": False,
            "errors": errors,
        }

    if (frame.width, frame.height) != expected_geometry:
        errors.append(
            f"{path.name}: expected geometry {expected_geometry[0]}x{expected_geometry[1]}, "
            f"got {frame.width}x{frame.height}"
        )

    black = is_all_black(frame.rgb)
    uniform = is_uniform_color(frame.rgb)
    if black:
        errors.append(f"{path.name}: all-black degenerate frame")
    elif uniform:
        r, g, b = frame.rgb[0], frame.rgb[1], frame.rgb[2]
        errors.append(f"{path.name}: uniform solid-color degenerate frame (rgb=({r},{g},{b}))")

    matched_forbid = (
        match_forbidden_hash(frame.file_sha256, forbid_hashes)
        or match_forbidden_hash(frame.pixel_sha256, forbid_hashes)
    )
    if matched_forbid is not None:
        errors.append(
            f"{path.name}: matched forbidden Err-screen hash prefix {matched_forbid!r} "
            f"(sha256={frame.file_sha256[:16]}...)"
        )

    roi_fg_pixels: int | None = None
    roi_sha256: str | None = None
    if (frame.width, frame.height) == expected_geometry:
        try:
            roi_buf = extract_roi_bytes(frame, roi)
            roi_fg_pixels = count_foreground_pixels(roi_buf, threshold=fg_threshold)
            roi_sha256 = hashlib.sha256(roi_buf).hexdigest()
        except ValueError as exc:
            errors.append(f"{path.name}: {exc}")

    return frame, {
        "path": str(path),
        "format": frame.format_name,
        "geometry": [frame.width, frame.height],
        "sha256": frame.file_sha256,
        "pixel_sha256": frame.pixel_sha256,
        "all_black": black,
        "uniform": uniform,
        "forbidden_hash_match": matched_forbid,
        "roi_foreground_pixels": roi_fg_pixels,
        "roi_sha256": roi_sha256,
        "pass": not errors,
        "errors": errors,
    }


def audit_stock_vs_patched(
    stock_path: Path,
    patched_path: Path,
    *,
    expected_geometry: tuple[int, int] = EXPECTED_GEOMETRY,
    roi: Roi = DEFAULT_BATTERY_ROI,
    forbid_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
    min_roi_diff_ratio: float = 0.0001,
    fg_threshold: int = 0,
) -> dict:
    errors: list[str] = []
    stock_frame, stock_info = inspect_frame(
        stock_path,
        expected_geometry=expected_geometry,
        roi=roi,
        forbid_hashes=forbid_hashes,
        fg_threshold=fg_threshold,
    )
    patched_frame, patched_info = inspect_frame(
        patched_path,
        expected_geometry=expected_geometry,
        roi=roi,
        forbid_hashes=forbid_hashes,
        fg_threshold=fg_threshold,
    )
    errors.extend(f"stock: {err}" for err in stock_info["errors"])
    errors.extend(f"patched: {err}" for err in patched_info["errors"])

    roi_diff: dict[str, int | float] | None = None
    if stock_frame is not None and patched_frame is not None and stock_info["pass"] and patched_info["pass"]:
        stock_roi = extract_roi_bytes(stock_frame, roi)
        patched_roi = extract_roi_bytes(patched_frame, roi)
        roi_diff = diff_rgb_buffers(stock_roi, patched_roi)
        if roi_diff["diff_pixels"] == 0 or roi_diff["diff_ratio"] < min_roi_diff_ratio:
            errors.append(
                f"ROI diff too small between stock and patched: "
                f"diff_pixels={roi_diff['diff_pixels']}, "
                f"diff_ratio={roi_diff['diff_ratio']} (min {min_roi_diff_ratio})"
            )
        if patched_info["roi_foreground_pixels"] == 0:
            errors.append("patched frame has 0 non-black foreground pixels inside ROI")

    return {
        "pass": not errors,
        "roi": roi.to_dict(),
        "min_roi_diff_ratio": min_roi_diff_ratio,
        "stock": stock_info,
        "patched": patched_info,
        "roi_diff": roi_diff,
        "errors": errors,
    }


def load_modes_manifest(manifest_path: Path) -> tuple[dict[str, Path], list[str], Roi | None]:
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{manifest_path}: manifest root must be a JSON object")

    base_dir = manifest_path.parent
    raw_modes = raw.get("modes", raw)
    if not isinstance(raw_modes, dict):
        raise ValueError(f"{manifest_path}: 'modes' must be a JSON object")

    modes: dict[str, Path] = {}
    meta_keys = {"forbid_hashes", "roi", "hud_roi", "required_modes"}
    for key, val in raw_modes.items():
        if raw_modes is raw and key in meta_keys:
            continue
        if isinstance(val, str):
            p = Path(val)
        elif isinstance(val, dict) and isinstance(val.get("path"), str):
            p = Path(val["path"])
        else:
            raise ValueError(f"{manifest_path}: mode {key!r} must map to a path string or {{'path': ...}}")
        if not p.is_absolute():
            p = (base_dir / p).resolve()
        modes[key] = p

    extra_forbid: list[str] = []
    if "forbid_hashes" in raw:
        if not isinstance(raw["forbid_hashes"], list):
            raise ValueError(f"{manifest_path}: 'forbid_hashes' must be a list of strings")
        for item in raw["forbid_hashes"]:
            if not isinstance(item, str):
                raise ValueError(f"{manifest_path}: forbid_hashes entries must be strings")
            extra_forbid.append(normalize_hash_pattern(item))

    manifest_roi: Roi | None = None
    if "hud_roi" in raw and isinstance(raw["hud_roi"], str):
        manifest_roi = parse_roi(raw["hud_roi"])
    elif "roi" in raw and isinstance(raw["roi"], str):
        manifest_roi = parse_roi(raw["roi"])

    return modes, extra_forbid, manifest_roi


def parse_mode_frame_arg(text: str) -> tuple[str, Path]:
    if "=" not in text:
        raise argparse.ArgumentTypeError(f"invalid --mode-frame {text!r}; expected mode=path")
    mode, path_str = text.split("=", 1)
    mode = mode.strip()
    path_str = path_str.strip()
    if not mode or not path_str:
        raise argparse.ArgumentTypeError(f"invalid --mode-frame {text!r}; mode and path must be non-empty")
    return mode, Path(path_str)


def audit_four_modes(
    mode_paths: dict[str, Path],
    *,
    required_modes: tuple[str, ...] = DEFAULT_REQUIRED_MODES,
    expected_geometry: tuple[int, int] = EXPECTED_GEOMETRY,
    battery_roi: Roi = DEFAULT_BATTERY_ROI,
    hud_roi: Roi | None = None,
    forbid_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
    min_pair_diff_ratio: float = 0.0001,
    fg_threshold: int = 0,
) -> dict:
    errors: list[str] = []
    compare_roi = hud_roi or Roi(0, 0, expected_geometry[0], expected_geometry[1])

    missing = [mode for mode in required_modes if mode not in mode_paths]
    if missing:
        errors.append(f"missing required mode frames: {', '.join(missing)}")

    ordered_modes = list(required_modes) + [
        mode for mode in sorted(mode_paths) if mode not in required_modes
    ]

    frames: dict[str, FrameImage] = {}
    mode_reports: dict[str, dict] = {}
    full_hash_to_modes: dict[str, list[str]] = {}

    for mode in ordered_modes:
        if mode not in mode_paths:
            continue
        frame, info = inspect_frame(
            mode_paths[mode],
            expected_geometry=expected_geometry,
            roi=battery_roi,
            forbid_hashes=forbid_hashes,
            fg_threshold=fg_threshold,
        )
        mode_reports[mode] = info
        if not info["pass"]:
            errors.extend(f"mode {mode}: {err}" for err in info["errors"])
        if frame is not None and info["pass"]:
            frames[mode] = frame
            full_hash_to_modes.setdefault(frame.file_sha256, []).append(mode)

    duplicate_full_hashes = {
        digest: names for digest, names in full_hash_to_modes.items() if len(names) > 1
    }
    for digest, names in sorted(duplicate_full_hashes.items()):
        errors.append(
            f"duplicate full-frame SHA-256 {digest[:16]}... across modes: {', '.join(names)}"
        )

    pairwise_diffs: list[dict] = []
    valid_modes = [mode for mode in ordered_modes if mode in frames]
    hud_buffers: dict[str, bytes] = {}
    for mode in valid_modes:
        try:
            hud_buffers[mode] = extract_roi_bytes(frames[mode], compare_roi)
        except ValueError as exc:
            errors.append(f"mode {mode}: {exc}")

    for idx_a in range(len(valid_modes)):
        for idx_b in range(idx_a + 1, len(valid_modes)):
            mode_a, mode_b = valid_modes[idx_a], valid_modes[idx_b]
            if mode_a not in hud_buffers or mode_b not in hud_buffers:
                continue
            stats = diff_rgb_buffers(hud_buffers[mode_a], hud_buffers[mode_b])
            distinct = stats["diff_pixels"] > 0 and stats["diff_ratio"] >= min_pair_diff_ratio
            pairwise_diffs.append({
                "mode_a": mode_a,
                "mode_b": mode_b,
                "distinct": distinct,
                **stats,
            })
            if not distinct:
                errors.append(
                    f"modes {mode_a} and {mode_b} are indistinguishable in HUD ROI "
                    f"(diff_pixels={stats['diff_pixels']}, diff_ratio={stats['diff_ratio']})"
                )

    return {
        "pass": not errors,
        "required_modes": list(required_modes),
        "missing_modes": missing,
        "hud_roi": compare_roi.to_dict(),
        "min_pair_diff_ratio": min_pair_diff_ratio,
        "unique_sha256_count": len(full_hash_to_modes),
        "duplicate_hashes": duplicate_full_hashes,
        "modes": mode_reports,
        "pairwise_diffs": pairwise_diffs,
        "errors": errors,
    }


def audit_per_mode_roi_diff(
    stock_mode_paths: dict[str, Path],
    patched_mode_paths: dict[str, Path],
    *,
    required_modes: tuple[str, ...] = DEFAULT_REQUIRED_MODES,
    expected_geometry: tuple[int, int] = EXPECTED_GEOMETRY,
    roi: Roi = DEFAULT_BATTERY_ROI,
    forbid_hashes: tuple[str, ...] = DEFAULT_ERR_HASHES,
    min_roi_diff_ratio: float = 0.0001,
    fg_threshold: int = 0,
) -> tuple[dict[str, dict], list[str]]:
    all_extra = sorted(
        (set(stock_mode_paths) | set(patched_mode_paths)) - set(required_modes)
    )
    ordered_modes = list(required_modes) + all_extra

    per_mode: dict[str, dict] = {}
    errors: list[str] = []

    for mode in ordered_modes:
        stock_path = stock_mode_paths.get(mode)
        patched_path = patched_mode_paths.get(mode)
        mode_errors: list[str] = []
        if stock_path is None:
            mode_errors.append(f"missing stock frame for mode {mode}")
        if patched_path is None:
            mode_errors.append(f"missing patched frame for mode {mode}")

        if mode_errors:
            per_mode[mode] = {
                "pass": False,
                "total_pixels": None,
                "diff_pixels": None,
                "diff_ratio": None,
                "mean_abs_channel_diff": None,
                "stock_roi_foreground_pixels": None,
                "patched_roi_foreground_pixels": None,
                "roi_foreground_pixels": None,
                "stock": None,
                "patched": None,
                "roi_diff": None,
                "errors": mode_errors,
            }
            errors.extend(f"per_mode_roi_diff[{mode}]: {err}" for err in mode_errors)
            continue

        assert stock_path is not None and patched_path is not None
        comp = audit_stock_vs_patched(
            stock_path,
            patched_path,
            expected_geometry=expected_geometry,
            roi=roi,
            forbid_hashes=forbid_hashes,
            min_roi_diff_ratio=min_roi_diff_ratio,
            fg_threshold=fg_threshold,
        )
        roi_diff = comp["roi_diff"]
        stock_fg = comp["stock"].get("roi_foreground_pixels")
        patched_fg = comp["patched"].get("roi_foreground_pixels")
        per_mode[mode] = {
            "pass": comp["pass"],
            "total_pixels": roi_diff["total_pixels"] if roi_diff is not None else None,
            "diff_pixels": roi_diff["diff_pixels"] if roi_diff is not None else None,
            "diff_ratio": roi_diff["diff_ratio"] if roi_diff is not None else None,
            "mean_abs_channel_diff": (
                roi_diff["mean_abs_channel_diff"] if roi_diff is not None else None
            ),
            "stock_roi_foreground_pixels": stock_fg,
            "patched_roi_foreground_pixels": patched_fg,
            "roi_foreground_pixels": patched_fg,
            "stock": comp["stock"],
            "patched": comp["patched"],
            "roi_diff": roi_diff,
            "errors": comp["errors"],
        }
        errors.extend(f"per_mode_roi_diff[{mode}]: {err}" for err in comp["errors"])

    return per_mode, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stock",
        type=Path,
        help="stock (unpatched) 720x480 PPM P6 (or PNG with Pillow) screenshot",
    )
    parser.add_argument(
        "--patched",
        type=Path,
        help="patched (v18 HUD) 720x480 PPM P6 (or PNG with Pillow) screenshot",
    )
    parser.add_argument(
        "--roi",
        type=parse_roi,
        default=None,
        metavar="X,Y,W,H",
        help=(
            "ROI for stock vs patched comparison and battery foreground count "
            f"(default: {DEFAULT_BATTERY_ROI.x},{DEFAULT_BATTERY_ROI.y},"
            f"{DEFAULT_BATTERY_ROI.w},{DEFAULT_BATTERY_ROI.h})"
        ),
    )
    parser.add_argument(
        "--hud-roi",
        type=parse_roi,
        default=None,
        metavar="X,Y,W,H",
        help="optional HUD ROI for four-mode pairwise differentiation (default: full frame or --roi)",
    )
    parser.add_argument(
        "--modes-json",
        type=Path,
        help="JSON manifest mapping four view modes (e.g. view15..view18) to frame paths",
    )
    parser.add_argument(
        "--stock-modes-json",
        type=Path,
        help=(
            "optional stock (baseline) four-mode JSON manifest to compare per-mode "
            "battery ROI against --modes-json"
        ),
    )
    parser.add_argument(
        "--mode-frame",
        action="append",
        default=[],
        metavar="MODE=PATH",
        help="repeatable mode frame assignment, e.g. --mode-frame view15=v15.ppm",
    )
    parser.add_argument(
        "--required-modes",
        default=",".join(DEFAULT_REQUIRED_MODES),
        help=f"comma-separated required mode names (default: {','.join(DEFAULT_REQUIRED_MODES)})",
    )
    parser.add_argument(
        "--forbid-hash",
        action="append",
        default=[],
        metavar="SHA256_OR_PREFIX",
        help="repeatable forbidden full-frame SHA-256 hash or prefix (e.g. Err screen)",
    )
    parser.add_argument(
        "--no-default-forbid-hashes",
        action="store_true",
        help="do not include built-in M1-4 Err screen hash prefixes",
    )
    parser.add_argument(
        "--expected-geometry",
        type=parse_geometry,
        default=EXPECTED_GEOMETRY,
        metavar="WIDTHxHEIGHT",
        help=f"expected frame geometry (default: {EXPECTED_WIDTH}x{EXPECTED_HEIGHT})",
    )
    parser.add_argument(
        "--min-roi-diff-ratio",
        type=parse_nonnegative_float,
        default=0.0001,
        help="minimum ROI pixel difference ratio required for stock vs patched (default: 0.0001)",
    )
    parser.add_argument(
        "--min-pair-diff-ratio",
        type=parse_nonnegative_float,
        default=0.0001,
        help="minimum HUD ROI pixel difference ratio between distinct modes (default: 0.0001)",
    )
    parser.add_argument(
        "--fg-threshold",
        type=parse_nonnegative_int,
        default=0,
        help="channel threshold above which an ROI pixel counts as non-black foreground (default: 0)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="write structured JSON audit report to path (prints to stdout when omitted)",
    )
    args = parser.parse_args(argv)

    if args.json_out is not None and args.json_out.suffix.lower() in IMAGE_SUFFIXES:
        parser.error("--json-out must use a report filename, not an image extension")

    has_pair = args.stock is not None or args.patched is not None
    has_modes = args.modes_json is not None or bool(args.mode_frame)
    has_stock_modes = args.stock_modes_json is not None
    if has_stock_modes and not has_modes:
        parser.error("--stock-modes-json requires --modes-json or --mode-frame")
    if not has_pair and not has_modes:
        parser.error("provide --stock/--patched, --modes-json, and/or --mode-frame")
    if has_pair and (args.stock is None or args.patched is None):
        parser.error("--stock and --patched must be provided together")

    required_modes = tuple(m.strip() for m in args.required_modes.split(",") if m.strip())
    if has_modes and not required_modes:
        parser.error("--required-modes must contain at least one mode name")

    forbid_list: list[str] = []
    if not args.no_default_forbid_hashes:
        forbid_list.extend(DEFAULT_ERR_HASHES)

    setup_errors: list[str] = []
    for raw_hash in args.forbid_hash:
        try:
            norm = normalize_hash_pattern(raw_hash)
            if norm not in forbid_list:
                forbid_list.append(norm)
        except ValueError as exc:
            setup_errors.append(str(exc))

    mode_paths: dict[str, Path] = {}
    manifest_roi: Roi | None = None
    if args.modes_json is not None:
        try:
            loaded_modes, extra_forbid, manifest_roi = load_modes_manifest(args.modes_json)
            mode_paths.update(loaded_modes)
            for item in extra_forbid:
                if item not in forbid_list:
                    forbid_list.append(item)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            setup_errors.append(f"modes-json: {exc}")

    stock_mode_paths: dict[str, Path] = {}
    if args.stock_modes_json is not None:
        try:
            loaded_stock_modes, stock_extra_forbid, _ = load_modes_manifest(args.stock_modes_json)
            stock_mode_paths.update(loaded_stock_modes)
            for item in stock_extra_forbid:
                if item not in forbid_list:
                    forbid_list.append(item)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            setup_errors.append(f"stock-modes-json: {exc}")

    for raw_pair in args.mode_frame:
        try:
            mode_name, mode_path = parse_mode_frame_arg(raw_pair)
            mode_paths[mode_name] = mode_path
        except argparse.ArgumentTypeError as exc:
            setup_errors.append(str(exc))

    battery_roi = args.roi or DEFAULT_BATTERY_ROI
    effective_hud_roi = args.hud_roi or (
        args.roi if not has_pair and not has_stock_modes and args.roi is not None else manifest_roi
    )
    forbid_tuple = tuple(forbid_list)

    errors: list[str] = list(setup_errors)
    comparison_report: dict | None = None
    if has_pair and not setup_errors:
        comparison_report = audit_stock_vs_patched(
            args.stock,
            args.patched,
            expected_geometry=args.expected_geometry,
            roi=battery_roi,
            forbid_hashes=forbid_tuple,
            min_roi_diff_ratio=args.min_roi_diff_ratio,
            fg_threshold=args.fg_threshold,
        )
        errors.extend(comparison_report["errors"])

    modes_report: dict | None = None
    if has_modes and not setup_errors:
        modes_report = audit_four_modes(
            mode_paths,
            required_modes=required_modes,
            expected_geometry=args.expected_geometry,
            battery_roi=battery_roi,
            hud_roi=effective_hud_roi,
            forbid_hashes=forbid_tuple,
            min_pair_diff_ratio=args.min_pair_diff_ratio,
            fg_threshold=args.fg_threshold,
        )
        errors.extend(modes_report["errors"])

    per_mode_roi_diff: dict[str, dict] | None = None
    if has_stock_modes and has_modes and not setup_errors:
        per_mode_roi_diff, per_mode_errors = audit_per_mode_roi_diff(
            stock_mode_paths,
            mode_paths,
            required_modes=required_modes,
            expected_geometry=args.expected_geometry,
            roi=battery_roi,
            forbid_hashes=forbid_tuple,
            min_roi_diff_ratio=args.min_roi_diff_ratio,
            fg_threshold=args.fg_threshold,
        )
        errors.extend(per_mode_errors)

    report = {
        "pass": not errors,
        "expected_geometry": list(args.expected_geometry),
        "roi": battery_roi.to_dict(),
        "forbid_hashes": list(forbid_tuple),
        "comparison": comparison_report,
        "modes": modes_report,
        "per_mode_roi_diff": per_mode_roi_diff,
        "errors": errors,
    }

    rendered = json.dumps(report, indent=2) + "\n"
    try:
        if args.json_out is None:
            print(rendered, end="")
        else:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(rendered, encoding="utf-8")
    except OSError as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
