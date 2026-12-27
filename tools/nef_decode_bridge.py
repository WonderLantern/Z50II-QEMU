#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Independent JPG & 14-bit HE NEF pixel decode bridge for Nikon Z50II C1.03.

Reuses ``tools/audit_media_c103.py`` container validation and bridges to
independent pixel decoders (``rawpy``, ``dcraw_emu``, ``darktable-cli``,
or a user-supplied ``--decoder-cmd`` template) for single-file or batch
directory verification of 5600x3728 JPG and 14-bit HE NEF captures.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Sequence

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import audit_media_c103 as audit_media
from make_dx_bayer import DX_HEIGHT, DX_WIDTH, SAMPLE_BITS

MAX_14BIT = (1 << SAMPLE_BITS) - 1
SUPPORTED_MEDIA_SUFFIXES = (".jpg", ".jpeg", ".nef")
SOF_NAMES: dict[int, str] = {
    0xC0: "SOF0 (Baseline DCT)",
    0xC1: "SOF1 (Extended Sequential DCT)",
    0xC2: "SOF2 (Progressive DCT)",
    0xC3: "SOF3 (Lossless)",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def split_command_template(template: str) -> list[str]:
    """Split a command template into argv tokens across POSIX and Windows."""
    if not template or not template.strip():
        raise ValueError("decoder command template must not be empty")
    if "{input}" not in template or "{output}" not in template:
        raise ValueError("decoder command template must contain both {input} and {output}")
    tokens = shlex.split(template, posix=(os.name != "nt"))
    if os.name == "nt":
        cleaned: list[str] = []
        for token in tokens:
            if len(token) >= 2 and token[0] == token[-1] and token[0] in ('"', "'"):
                cleaned.append(token[1:-1])
            else:
                cleaned.append(token)
        tokens = cleaned
    if not tokens:
        raise ValueError("decoder command template produced no tokens")
    return tokens


def build_decoder_command(template: str, input_path: Path, output_path: Path) -> list[str]:
    """Substitute {input} and {output} into pre-split command template tokens."""
    tokens = split_command_template(template)
    inp = str(input_path)
    out = str(output_path)
    return [tok.replace("{input}", inp).replace("{output}", out) for tok in tokens]


def _resolve_executable(exe: str) -> str | None:
    candidate = Path(exe)
    if candidate.is_file():
        return str(candidate.resolve())
    return shutil.which(exe)


def probe_decoders(decoder_cmd: str | None = None) -> dict[str, Any]:
    """Detect installed independent decoders without raising on missing tools."""
    decoders: dict[str, dict[str, Any]] = {}

    # 1. rawpy (Python binding to LibRaw)
    rawpy_info: dict[str, Any] = {
        "available": False,
        "he_capable": False,
        "version": None,
        "libraw_version": None,
        "detail": "not installed",
    }
    if importlib.util.find_spec("rawpy") is not None:
        try:
            import rawpy  # type: ignore

            libraw_ver = getattr(rawpy, "libraw_version", None)
            he_capable = bool(isinstance(libraw_ver, tuple) and libraw_ver > (0, 22, 2))
            rawpy_info.update(
                available=True,
                he_capable=he_capable,
                version=getattr(rawpy, "__version__", None),
                libraw_version=list(libraw_ver) if isinstance(libraw_ver, tuple) else None,
                detail="HE capable" if he_capable else "installed (LibRaw <= 0.22.2 lacks HE support)",
            )
        except Exception as exc:
            rawpy_info["detail"] = f"import error: {exc}"
    decoders["rawpy"] = rawpy_info

    # 2. CLI tools: dcraw_emu, darktable-cli, exiftool
    for tool_name in ("dcraw_emu", "darktable-cli", "exiftool"):
        found = shutil.which(tool_name)
        decoders[tool_name] = {
            "available": found is not None,
            "path": found,
            "role": "metadata" if tool_name == "exiftool" else "nef_pixel_decoder",
        }

    # 3. Pillow (optional JPG / TIFF pixel decoder)
    pil_info: dict[str, Any] = {"available": False, "version": None}
    if importlib.util.find_spec("PIL") is not None:
        try:
            import PIL  # type: ignore

            pil_info.update(available=True, version=getattr(PIL, "__version__", None))
        except Exception as exc:
            pil_info["detail"] = f"import error: {exc}"
    decoders["pillow"] = pil_info

    # 4. User-supplied --decoder-cmd template
    cmd_info: dict[str, Any] = {
        "configured": decoder_cmd is not None,
        "available": False,
        "valid_template": False,
        "template": decoder_cmd,
        "executable": None,
        "resolved_executable": None,
        "detail": "not configured",
    }
    if decoder_cmd is not None:
        try:
            tokens = split_command_template(decoder_cmd)
            exe = tokens[0]
            resolved = _resolve_executable(exe)
            cmd_info.update(
                valid_template=True,
                executable=exe,
                resolved_executable=resolved,
                available=resolved is not None,
                detail="ready" if resolved else f"executable not found: {exe}",
            )
        except ValueError as exc:
            cmd_info["detail"] = str(exc)
    decoders["decoder_cmd"] = cmd_info

    available_nef: list[str] = []
    if cmd_info["available"]:
        available_nef.append("decoder_cmd")
    if rawpy_info["available"]:
        available_nef.append("rawpy")
    if decoders["dcraw_emu"]["available"]:
        available_nef.append("dcraw_emu")
    if decoders["darktable-cli"]["available"]:
        available_nef.append("darktable-cli")

    return {
        "tool": "nef_decode_bridge",
        "decoders": decoders,
        "available_nef_decoders": available_nef,
        "has_nef_pixel_decoder": bool(available_nef),
        "preferred_nef_decoder": available_nef[0] if available_nef else None,
    }


def parse_pnm(data: bytes) -> tuple[int, int, int, int, bytes]:
    """Parse binary P5 (PGM) or P6 (PPM) image into (w, h, maxval, channels, payload)."""
    idx = 0
    length = len(data)
    tokens: list[bytes] = []
    while len(tokens) < 4:
        while idx < length and data[idx] in b" \t\r\n":
            idx += 1
        if idx >= length:
            raise ValueError("truncated PNM header")
        if data[idx] == ord("#"):
            while idx < length and data[idx] != ord("\n"):
                idx += 1
            continue
        start = idx
        while idx < length and data[idx] not in b" \t\r\n#":
            idx += 1
        tokens.append(data[start:idx])
    if idx >= length or data[idx] not in b" \t\r\n":
        raise ValueError("missing whitespace after PNM maxval")
    idx += 1

    magic, w_tok, h_tok, max_tok = tokens
    if magic == b"P6":
        channels = 3
    elif magic == b"P5":
        channels = 1
    else:
        raise ValueError(f"unsupported PNM magic {magic!r} (expected P5 or P6)")
    width, height, maxval = int(w_tok), int(h_tok), int(max_tok)
    if width <= 0 or height <= 0 or not (1 <= maxval <= 65535):
        raise ValueError(f"invalid PNM header geometry/maxval: {width}x{height} maxval={maxval}")

    bytes_per_sample = 1 if maxval < 256 else 2
    expected_len = width * height * channels * bytes_per_sample
    payload = data[idx:]
    if len(payload) != expected_len:
        raise ValueError(
            f"PNM payload length {len(payload)} != expected {expected_len} "
            f"({width}x{height}x{channels}x{bytes_per_sample}B)"
        )
    return width, height, maxval, channels, payload


def _dynamic_range_14bit_summary(min_val: int, max_val: int, maxval: int) -> dict[str, Any]:
    if maxval == MAX_14BIT:
        in_range = 0 <= min_val <= max_val <= MAX_14BIT
        eff_min, eff_max = min_val, max_val
        note = "native 14-bit range (0..16383)"
    elif maxval == 65535:
        in_range = 0 <= min_val <= max_val <= 65535
        if max_val > MAX_14BIT:
            eff_min, eff_max = min_val >> 2, max_val >> 2
            note = "16-bit container mapped to 14-bit via >>2"
        else:
            eff_min, eff_max = min_val, max_val
            note = "16-bit container holding 0..16383 samples"
    else:
        in_range = 0 <= min_val <= max_val <= maxval
        eff_min = round(min_val * MAX_14BIT / maxval) if maxval else 0
        eff_max = round(max_val * MAX_14BIT / maxval) if maxval else 0
        note = f"maxval={maxval} scaled to 14-bit reference"
    return {
        "in_range": in_range,
        "effective_min": eff_min,
        "effective_max": eff_max,
        "span": eff_max - eff_min,
        "note": note,
    }


def compute_raster_stats(
    payload: bytes,
    width: int,
    height: int,
    channels: int,
    maxval: int,
    *,
    big_endian_16: bool = True,
) -> dict[str, Any]:
    """Compute pixel statistics on a raw 8-bit or 16-bit interleaved raster."""
    bytes_per_sample = 1 if maxval < 256 else 2
    pixel_stride = channels * bytes_per_sample
    total_pixels = width * height
    if len(payload) != total_pixels * pixel_stride:
        raise ValueError("raster payload size mismatch")

    # Fast C-level exact checks on the entire buffer.
    is_all_black = payload.count(0) == len(payload)
    first_pixel = payload[:pixel_stride]
    is_flat = is_all_black or (payload == first_pixel * total_pixels)

    try:
        import numpy as np  # type: ignore
    except ImportError:
        np = None

    if np is not None:
        dtype = np.uint8 if bytes_per_sample == 1 else (">u2" if big_endian_16 else "<u2")
        arr = np.frombuffer(payload, dtype=dtype).reshape((total_pixels, channels))
        min_val = int(arr.min())
        max_val = int(arr.max())
        mean_val = float(arr.mean())
        var_val = float(arr.var())
        std_val = math.sqrt(var_val)
        non_black_count = int(np.count_nonzero(np.any(arr > 0, axis=1)))
        non_black_ratio = non_black_count / total_pixels if total_pixels else 0.0
        stats_mode = "full"
    else:
        # Pure-Python deterministic sampling when frame is large, while keeping
        # exact full-buffer all-black and single-color flat detection above.
        step = max(1, total_pixels // 65536)
        sample_count = 0
        non_black_samples = 0
        min_val = 65535
        max_val = 0
        total_sum = 0.0
        total_sq = 0.0
        sample_values = 0

        if bytes_per_sample == 1:
            for pix_idx in range(0, total_pixels, step):
                base = pix_idx * channels
                pix_nz = False
                for ch in range(channels):
                    v = payload[base + ch]
                    if v < min_val:
                        min_val = v
                    if v > max_val:
                        max_val = v
                    if v:
                        pix_nz = True
                    total_sum += v
                    total_sq += v * v
                    sample_values += 1
                if pix_nz:
                    non_black_samples += 1
                sample_count += 1
        else:
            unpack_fmt = (">" if big_endian_16 else "<") + ("H" * channels)
            unpack_pix = struct.Struct(unpack_fmt).unpack_from
            for pix_idx in range(0, total_pixels, step):
                vals = unpack_pix(payload, pix_idx * pixel_stride)
                pix_nz = False
                for v in vals:
                    if v < min_val:
                        min_val = v
                    if v > max_val:
                        max_val = v
                    if v:
                        pix_nz = True
                    total_sum += v
                    total_sq += v * v
                    sample_values += 1
                if pix_nz:
                    non_black_samples += 1
                sample_count += 1

        if sample_values == 0:
            min_val = max_val = 0
            mean_val = var_val = std_val = non_black_ratio = 0.0
        else:
            mean_val = total_sum / sample_values
            var_val = max(0.0, (total_sq / sample_values) - (mean_val * mean_val))
            std_val = math.sqrt(var_val)
            non_black_ratio = non_black_samples / sample_count
        # If exact full-buffer check says not all-black, avoid reporting 0 max from sparse sampling.
        if not is_all_black and max_val == 0:
            max_val = 1
            non_black_ratio = max(non_black_ratio, 1.0 / max(1, total_pixels))
        stats_mode = "full" if step == 1 else "sampled"

    bit_depth = 8 if maxval < 256 else (14 if maxval == MAX_14BIT else 16)
    dyn14 = _dynamic_range_14bit_summary(min_val, max_val, maxval)

    return {
        "width": width,
        "height": height,
        "channels": channels,
        "maxval": maxval,
        "bit_depth": bit_depth,
        "min": min_val,
        "max": max_val,
        "mean": round(mean_val, 4),
        "variance": round(var_val, 4),
        "stddev": round(std_val, 4),
        "non_black_ratio": round(non_black_ratio, 6),
        "is_all_black": is_all_black,
        "is_flat": is_flat,
        "dynamic_range_14bit": dyn14,
        "stats_mode": stats_mode,
    }


def compute_numpy_raw_stats(pixels: Any, maxval: int = MAX_14BIT) -> dict[str, Any]:
    """Compute pixel statistics on a 2D/3D numpy array (e.g. from rawpy)."""
    import numpy as np  # type: ignore

    arr = np.asarray(pixels)
    if arr.ndim == 2:
        height, width = int(arr.shape[0]), int(arr.shape[1])
        channels = 1
        flat_pixels = arr.reshape((-1, 1))
    elif arr.ndim == 3:
        height, width, channels = int(arr.shape[0]), int(arr.shape[1]), int(arr.shape[2])
        flat_pixels = arr.reshape((-1, channels))
    else:
        raise ValueError(f"unsupported decoded array shape: {arr.shape}")

    min_val = int(arr.min())
    max_val = int(arr.max())
    mean_val = float(arr.mean())
    var_val = float(arr.var())
    std_val = math.sqrt(var_val)
    total_pixels = width * height
    non_black_count = int(np.count_nonzero(np.any(flat_pixels > 0, axis=1)))
    non_black_ratio = non_black_count / total_pixels if total_pixels else 0.0
    is_all_black = max_val == 0
    is_flat = min_val == max_val
    dyn14 = _dynamic_range_14bit_summary(min_val, max_val, maxval)

    return {
        "width": width,
        "height": height,
        "channels": channels,
        "maxval": maxval,
        "bit_depth": 14 if maxval == MAX_14BIT else (8 if maxval < 256 else 16),
        "min": min_val,
        "max": max_val,
        "mean": round(mean_val, 4),
        "variance": round(var_val, 4),
        "stddev": round(std_val, 4),
        "non_black_ratio": round(non_black_ratio, 6),
        "is_all_black": is_all_black,
        "is_flat": is_flat,
        "dynamic_range_14bit": dyn14,
        "stats_mode": "full",
    }


def _check_decoded_geometry(
    decoded_size: tuple[int, int],
    expected: tuple[int, int],
    allow_half_size: bool,
) -> str:
    if decoded_size == expected:
        return "full"
    half = (expected[0] // 2, expected[1] // 2)
    if allow_half_size and decoded_size == half:
        return "half-size"
    raise ValueError(
        f"decoded dimensions {decoded_size[0]}x{decoded_size[1]} do not match "
        f"expected {expected[0]}x{expected[1]}"
        + (f" (or half-size {half[0]}x{half[1]})" if allow_half_size else "")
    )


def _decode_output_file(
    output_path: Path,
    expected: tuple[int, int],
) -> tuple[tuple[int, int], dict[str, Any]]:
    """Load a decoded output raster (PPM/PGM, TIFF, or raw u16le) and compute stats."""
    if not output_path.is_file():
        raise ValueError(f"decoder did not produce output file: {output_path}")
    raw_bytes = output_path.read_bytes()
    if not raw_bytes:
        raise ValueError("decoder produced an empty output file")

    # 1. Binary P5/P6 PNM
    if raw_bytes.startswith((b"P6", b"P5")):
        w, h, maxval, channels, payload = parse_pnm(raw_bytes)
        stats = compute_raster_stats(payload, w, h, channels, maxval, big_endian_16=True)
        return (w, h), stats

    # 2. TIFF (via tifffile or Pillow)
    if raw_bytes.startswith((b"II\x2a\x00", b"MM\x00\x2a")):
        try:
            import tifffile  # type: ignore

            with tifffile.TiffFile(io.BytesIO(raw_bytes)) as tif:
                arr = tif.asarray()
            maxval = 65535 if arr.dtype.itemsize >= 2 else 255
            stats = compute_numpy_raw_stats(arr, maxval=maxval)
            return (stats["width"], stats["height"]), stats
        except ImportError:
            pass
        try:
            from PIL import Image  # type: ignore

            with Image.open(io.BytesIO(raw_bytes)) as img:
                img.load()
                rgb = img.convert("RGB")
                w, h = rgb.size
                stats = compute_raster_stats(rgb.tobytes(), w, h, 3, 255)
                return (w, h), stats
        except ImportError as exc:
            raise ValueError("decoded TIFF output requires tifffile or Pillow to inspect") from exc

    # 3. Raw 16-bit little-endian active Bayer raster (.u16le)
    if output_path.suffix.lower() == ".u16le":
        exp_w, exp_h = expected
        if len(raw_bytes) != exp_w * exp_h * 2:
            raise ValueError(
                f"raw u16le output size {len(raw_bytes)} != expected {exp_w * exp_h * 2}"
            )
        stats = compute_raster_stats(raw_bytes, exp_w, exp_h, 1, MAX_14BIT, big_endian_16=False)
        return (exp_w, exp_h), stats

    raise ValueError(
        f"unsupported decoded output format for {output_path.name} "
        f"(magic={raw_bytes[:4]!r}; expected P5/P6 PPM, TIFF, or .u16le)"
    )


def verify_jpg(
    path: Path,
    data: bytes,
    expected: tuple[int, int],
    *,
    require_pixel_decode: bool = False,
) -> dict[str, Any]:
    """Verify JPG container markers/geometry and decode RGB pixel statistics."""
    record: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": "jpg",
        "size_bytes": len(data),
        "sha256": sha256_bytes(data),
        "container_status": "failed",
        "container_error": None,
        "container_details": {},
        "pixel_decode_status": "skipped",
        "pixel_decoder": None,
        "pixel_decode_error": None,
        "geometry": {
            "expected": list(expected),
            "container": None,
            "decoded": None,
            "geometry_mode": None,
        },
        "pixel_stats": None,
        "pass": False,
        "errors": [],
    }

    try:
        jpeg = audit_media.parse_jpeg(data)
        record["geometry"]["container"] = list(jpeg.size)
        sof_name = SOF_NAMES.get(jpeg.mode, f"0x{jpeg.mode:02X}")
        container_details: dict[str, Any] = {
            "sof_marker": f"0x{jpeg.mode:02x}",
            "sof_type": sof_name,
            "sample_precision": jpeg.frame[0],
            "components": jpeg.frame[5],
            "scans": len(jpeg.scans),
        }
        for marker, segment in jpeg.segments:
            if marker == 0xE1 and segment.startswith(b"Exif\0\0"):
                tiff = audit_media.Tiff(segment[6:])
                container_details["exif"] = audit_media.exif_summary(tiff, *tiff.tree())
                break
        record["container_details"] = container_details
        audit_media.check_size(jpeg.size, expected)
        record["container_status"] = "passed"
    except (OSError, ValueError, struct.error) as exc:
        record["container_error"] = str(exc)
        record["errors"].append(f"container: {exc}")
        return record

    # Pixel-level verification
    try:
        from PIL import Image, ImageChops, ImageStat  # type: ignore
    except ImportError:
        Image = None  # type: ignore

    baseline_ok = audit_media.baseline_supported(jpeg)
    if Image is not None:
        record["pixel_decoder"] = "pillow"
        try:
            if baseline_ok:
                # Validate complete baseline Huffman MCU stream before trusting recovered pixels.
                audit_media.baseline_variance(data, jpeg, measure_variance=False)
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as img:
                img.load()
                record["geometry"]["decoded"] = list(img.size)
                record["geometry"]["geometry_mode"] = _check_decoded_geometry(
                    img.size, expected, allow_half_size=False
                )
                rgb = img.convert("RGB")
                stat = ImageStat.Stat(rgb)
                extrema = stat.extrema
                min_val = min(low for low, _ in extrema)
                max_val = max(high for _, high in extrema)
                mean_val = sum(stat.mean) / len(stat.mean)
                var_val = sum(stat.var) / len(stat.var)
                std_val = math.sqrt(var_val)
                r_band, g_band, b_band = rgb.split()
                max_band = ImageChops.lighter(r_band, ImageChops.lighter(g_band, b_band))
                hist = max_band.histogram()
                total_pixels = rgb.width * rgb.height
                black_pixels = hist[0] if hist else total_pixels
                non_black_ratio = (total_pixels - black_pixels) / total_pixels if total_pixels else 0.0
                is_all_black = max_val == 0
                is_flat = all(low == high for low, high in extrema)
                distinct_levels = [sum(1 for count in band.histogram() if count > 0) for band in (r_band, g_band, b_band)]

                record["pixel_stats"] = {
                    "width": rgb.width,
                    "height": rgb.height,
                    "channels": 3,
                    "maxval": 255,
                    "bit_depth": 8,
                    "min": min_val,
                    "max": max_val,
                    "mean": round(mean_val, 4),
                    "variance": round(var_val, 4),
                    "stddev": round(std_val, 4),
                    "non_black_ratio": round(non_black_ratio, 6),
                    "distinct_levels_per_channel": distinct_levels,
                    "is_all_black": is_all_black,
                    "is_flat": is_flat,
                    "stats_mode": "full",
                }
                if is_all_black:
                    raise ValueError("decoded JPEG image is all-black")
                if is_flat:
                    raise ValueError("decoded JPEG image is single-color flat")
            record["pixel_decode_status"] = "passed"
            record["pass"] = True
        except Exception as exc:
            record["pixel_decode_status"] = "failed"
            record["pixel_decode_error"] = str(exc)
            record["errors"].append(f"pixel_decode: {exc}")
        return record

    # Pure-Python fallback when Pillow is not installed
    if baseline_ok:
        record["pixel_decoder"] = "python-baseline"
        try:
            varied = audit_media.baseline_variance(data, jpeg, measure_variance=True)
            record["geometry"]["decoded"] = list(jpeg.size)
            record["geometry"]["geometry_mode"] = "full"
            record["pixel_stats"] = {
                "width": jpeg.size[0],
                "height": jpeg.size[1],
                "channels": jpeg.frame[5],
                "maxval": 255,
                "bit_depth": 8,
                "is_all_black": not varied,
                "is_flat": not varied,
                "stats_mode": "entropy-variance",
            }
            if not varied:
                raise ValueError("decoded JPEG pixels are uniform (all-black or single-color)")
            record["pixel_decode_status"] = "passed"
            record["pass"] = True
        except Exception as exc:
            record["pixel_decode_status"] = "failed"
            record["pixel_decode_error"] = str(exc)
            record["errors"].append(f"pixel_decode: {exc}")
        return record

    record["pixel_decode_status"] = "unavailable"
    record["pixel_decode_error"] = (
        "Pillow is not installed and JPEG is not single-scan baseline; install Pillow for pixel decode"
    )
    if require_pixel_decode:
        record["errors"].append(f"pixel_decode: {record['pixel_decode_error']}")
    else:
        record["pass"] = True
    return record


def _select_nef_decoder(
    decoder_mode: str,
    decoder_cmd: str | None,
    compression: str | None,
    probe: dict[str, Any],
) -> tuple[str | None, str | None]:
    """Return (selected_decoder_name, unavailable_reason)."""
    if decoder_mode == "none":
        return "none", None

    decoders = probe["decoders"]

    def rawpy_usable() -> tuple[bool, str | None]:
        info = decoders["rawpy"]
        if not info["available"]:
            return False, "rawpy is not installed"
        if compression == "he" and not info["he_capable"]:
            return False, "rawpy LibRaw <= 0.22.2 does not support Nikon HE NEF; use --decoder-cmd or newer LibRaw"
        return True, None

    if decoder_mode == "cmd":
        if not decoder_cmd:
            return None, "--decoder cmd requires --decoder-cmd <template>"
        if not decoders["decoder_cmd"]["available"]:
            return None, f"--decoder-cmd unavailable: {decoders['decoder_cmd']['detail']}"
        return "decoder_cmd", None

    if decoder_mode == "rawpy":
        ok, reason = rawpy_usable()
        return ("rawpy", None) if ok else (None, reason)

    if decoder_mode == "dcraw_emu":
        if decoders["dcraw_emu"]["available"]:
            return "dcraw_emu", None
        return None, "dcraw_emu executable not found in PATH"

    if decoder_mode == "darktable-cli":
        if decoders["darktable-cli"]["available"]:
            return "darktable-cli", None
        return None, "darktable-cli executable not found in PATH"

    # auto mode
    if decoder_cmd is not None:
        if decoders["decoder_cmd"]["available"]:
            return "decoder_cmd", None
        return None, f"--decoder-cmd unavailable: {decoders['decoder_cmd']['detail']}"

    ok, rawpy_reason = rawpy_usable()
    if ok:
        return "rawpy", None
    if decoders["dcraw_emu"]["available"]:
        return "dcraw_emu", None
    if decoders["darktable-cli"]["available"]:
        return "darktable-cli", None

    reason = (
        "no independent NEF pixel decoder available "
        "(install rawpy with LibRaw > 0.22.2, dcraw_emu, darktable-cli, or pass --decoder-cmd)"
    )
    if decoders["rawpy"]["available"] and rawpy_reason:
        reason = f"{rawpy_reason}; no other NEF pixel decoder found"
    return None, reason


def verify_nef(
    path: Path,
    data: bytes,
    expected: tuple[int, int],
    *,
    decoder_mode: str = "auto",
    decoder_cmd: str | None = None,
    allow_half_size: bool = False,
    require_pixel_decode: bool = False,
    probe: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify NEF container via audit_media_c103 and run independent pixel decode."""
    record: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": "nef",
        "size_bytes": len(data),
        "sha256": sha256_bytes(data),
        "container_status": "failed",
        "container_error": None,
        "container_details": {},
        "pixel_decode_status": "skipped",
        "pixel_decoder": None,
        "pixel_decode_error": None,
        "geometry": {
            "expected": list(expected),
            "container": None,
            "decoded": None,
            "geometry_mode": None,
        },
        "pixel_stats": None,
        "pass": False,
        "errors": [],
    }

    container_report: dict[str, Any] = {}
    try:
        active = audit_media.audit_nef(data, expected, container_report)
        record["geometry"]["container"] = list(container_report["dimensions"])
        record["container_details"] = {
            "raw_dimensions": list(container_report.get("raw_dimensions", ())),
            "active_area": list(active),
            "bits_per_sample": container_report.get("bits_per_sample"),
            "compression_tag": container_report.get("compression_tag"),
            "compression": container_report.get("compression"),
            "nikon_nef_compression": container_report.get("nikon_nef_compression"),
            "codec": container_report.get("codec"),
            "raw_payload_bytes": container_report.get("raw_payload_bytes"),
            "image_ifds": container_report.get("image_ifds"),
            "previews_count": len(container_report.get("previews", [])),
            "exif": container_report.get("exif", {}),
        }
        record["container_status"] = "passed"
    except (OSError, ValueError, struct.error) as exc:
        record["container_error"] = str(exc)
        record["errors"].append(f"container: {exc}")
        return record

    probe_info = probe if probe is not None else probe_decoders(decoder_cmd)
    selected, unavailable_reason = _select_nef_decoder(
        decoder_mode,
        decoder_cmd,
        container_report.get("compression"),
        probe_info,
    )

    if selected == "none":
        record["pixel_decode_status"] = "skipped"
        if require_pixel_decode:
            record["pixel_decode_error"] = "pixel decode was skipped while --require-pixel-decode is enabled"
            record["errors"].append(f"pixel_decode: {record['pixel_decode_error']}")
        else:
            record["pass"] = True
        return record

    if selected is None:
        record["pixel_decode_status"] = "unavailable"
        record["pixel_decode_error"] = unavailable_reason
        if require_pixel_decode:
            record["errors"].append(f"pixel_decode: {unavailable_reason}")
        else:
            record["pass"] = True
        return record

    record["pixel_decoder"] = selected
    try:
        if selected == "decoder_cmd":
            assert decoder_cmd is not None
            with tempfile.TemporaryDirectory(prefix="nef-bridge-cmd-") as tmpdir:
                output_path = Path(tmpdir) / "decoded.ppm"
                cmd = build_decoder_command(decoder_cmd, path.resolve(), output_path)
                proc = subprocess.run(
                    cmd,
                    timeout=180,
                    capture_output=True,
                    text=True,
                    errors="replace",
                )
                if proc.returncode != 0:
                    stderr_tail = (proc.stderr or proc.stdout or "").strip()[-512:]
                    raise ValueError(f"decoder_cmd exited {proc.returncode}: {stderr_tail}")
                decoded_size, stats = _decode_output_file(output_path, expected)

        elif selected == "rawpy":
            import rawpy  # type: ignore

            with rawpy.imread(str(path)) as raw:
                pixels = raw.raw_image
                top, left, bottom, right = active
                raw_dims = tuple(container_report["raw_dimensions"])
                if pixels.shape == raw_dims[::-1]:
                    pixels = pixels[top:bottom, left:right]
                decoded_size = (int(pixels.shape[1]), int(pixels.shape[0]))
                stats = compute_numpy_raw_stats(pixels, maxval=MAX_14BIT)

        elif selected == "dcraw_emu":
            dcraw_exe = probe_info["decoders"]["dcraw_emu"]["path"]
            with tempfile.TemporaryDirectory(prefix="nef-bridge-dcraw-") as tmpdir:
                output_path = Path(tmpdir) / "decoded.tif"
                cmd = [dcraw_exe, "-4", "-T", "-Z", str(output_path), str(path.resolve())]
                proc = subprocess.run(
                    cmd,
                    timeout=180,
                    capture_output=True,
                    text=True,
                    errors="replace",
                )
                if proc.returncode != 0:
                    stderr_tail = (proc.stderr or proc.stdout or "").strip()[-512:]
                    raise ValueError(f"dcraw_emu exited {proc.returncode}: {stderr_tail}")
                decoded_size, stats = _decode_output_file(output_path, expected)

        elif selected == "darktable-cli":
            dt_exe = probe_info["decoders"]["darktable-cli"]["path"]
            with tempfile.TemporaryDirectory(prefix="nef-bridge-dt-") as tmpdir:
                output_path = Path(tmpdir) / "decoded.tif"
                cmd = [dt_exe, str(path.resolve()), str(output_path)]
                proc = subprocess.run(
                    cmd,
                    timeout=180,
                    capture_output=True,
                    text=True,
                    errors="replace",
                )
                if proc.returncode != 0:
                    stderr_tail = (proc.stderr or proc.stdout or "").strip()[-512:]
                    raise ValueError(f"darktable-cli exited {proc.returncode}: {stderr_tail}")
                decoded_size, stats = _decode_output_file(output_path, expected)
        else:
            raise ValueError(f"unsupported NEF decoder: {selected}")

        record["geometry"]["decoded"] = list(decoded_size)
        record["pixel_stats"] = stats
        record["geometry"]["geometry_mode"] = _check_decoded_geometry(
            decoded_size, expected, allow_half_size=allow_half_size
        )

        dyn14 = stats.get("dynamic_range_14bit", {})
        if not dyn14.get("in_range", True):
            raise ValueError(
                f"decoded samples outside {SAMPLE_BITS}-bit dynamic range "
                f"(min={stats['min']}, max={stats['max']}, maxval={stats['maxval']})"
            )
        if stats["is_all_black"]:
            raise ValueError("decoded NEF image is all-black")
        if stats["is_flat"]:
            raise ValueError("decoded NEF image is single-color flat")

        record["pixel_decode_status"] = "passed"
        record["pass"] = True
    except Exception as exc:
        record["pixel_decode_status"] = "failed"
        record["pixel_decode_error"] = str(exc)
        record["errors"].append(f"pixel_decode: {exc}")

    return record


def discover_media_files(*, single_file: Path | None = None, directory: Path | None = None) -> list[Path]:
    if single_file is not None:
        if not single_file.is_file():
            raise ValueError(f"file does not exist: {single_file}")
        if single_file.suffix.lower() not in SUPPORTED_MEDIA_SUFFIXES:
            raise ValueError(f"unsupported media file extension: {single_file}")
        return [single_file.resolve()]
    if directory is not None:
        if not directory.is_dir():
            raise ValueError(f"directory does not exist: {directory}")
        found = sorted(
            child.resolve()
            for child in directory.rglob("*")
            if child.is_file() and child.suffix.lower() in SUPPORTED_MEDIA_SUFFIXES
        )
        return found
    raise ValueError("either --file or --dir must be specified")


def run_bridge(
    *,
    single_file: Path | None = None,
    directory: Path | None = None,
    expected_geometry: tuple[int, int] = (DX_WIDTH, DX_HEIGHT),
    decoder_mode: str = "auto",
    decoder_cmd: str | None = None,
    allow_half_size: bool = False,
    require_pixel_decode: bool = False,
) -> dict[str, Any]:
    """Run container + pixel verification across one file or a directory."""
    probe = probe_decoders(decoder_cmd)
    errors: list[str] = []
    file_records: list[dict[str, Any]] = []

    try:
        paths = discover_media_files(single_file=single_file, directory=directory)
    except (OSError, ValueError) as exc:
        paths = []
        errors.append(str(exc))

    if not paths and not errors:
        errors.append("no JPG or NEF files found")

    for path in paths:
        try:
            data = path.read_bytes()
        except OSError as exc:
            rec = {
                "path": str(path),
                "filename": path.name,
                "kind": "nef" if path.suffix.lower() == ".nef" else "jpg",
                "size_bytes": 0,
                "sha256": None,
                "container_status": "failed",
                "container_error": str(exc),
                "container_details": {},
                "pixel_decode_status": "skipped",
                "pixel_decoder": None,
                "pixel_decode_error": None,
                "geometry": {
                    "expected": list(expected_geometry),
                    "container": None,
                    "decoded": None,
                    "geometry_mode": None,
                },
                "pixel_stats": None,
                "pass": False,
                "errors": [f"io: {exc}"],
            }
            file_records.append(rec)
            errors.append(f"{path}: {exc}")
            continue

        if path.suffix.lower() == ".nef":
            rec = verify_nef(
                path,
                data,
                expected_geometry,
                decoder_mode=decoder_mode,
                decoder_cmd=decoder_cmd,
                allow_half_size=allow_half_size,
                require_pixel_decode=require_pixel_decode,
                probe=probe,
            )
        else:
            rec = verify_jpg(
                path,
                data,
                expected_geometry,
                require_pixel_decode=require_pixel_decode,
            )
        file_records.append(rec)
        if not rec["pass"]:
            for err in rec["errors"]:
                errors.append(f"{rec['filename']}: {err}")

    jpg_count = sum(1 for r in file_records if r["kind"] == "jpg")
    nef_count = sum(1 for r in file_records if r["kind"] == "nef")
    passed_files = sum(1 for r in file_records if r["pass"])
    failed_files = len(file_records) - passed_files
    summary = {
        "total_files": len(file_records),
        "jpg_count": jpg_count,
        "nef_count": nef_count,
        "passed_files": passed_files,
        "failed_files": failed_files,
        "container_passed": sum(1 for r in file_records if r["container_status"] == "passed"),
        "container_failed": sum(1 for r in file_records if r["container_status"] == "failed"),
        "pixel_passed": sum(1 for r in file_records if r["pixel_decode_status"] == "passed"),
        "pixel_failed": sum(1 for r in file_records if r["pixel_decode_status"] == "failed"),
        "pixel_unavailable": sum(1 for r in file_records if r["pixel_decode_status"] == "unavailable"),
    }

    return {
        "tool": "nef_decode_bridge",
        "pass": (len(errors) == 0 and len(file_records) > 0),
        "require_pixel_decode": require_pixel_decode,
        "expected_geometry": list(expected_geometry),
        "allow_half_size": allow_half_size,
        "decoder_mode": decoder_mode,
        "decoders": probe["decoders"],
        "available_nef_decoders": probe["available_nef_decoders"],
        "summary": summary,
        "files": file_records,
        "errors": errors,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a concise Markdown summary report from a bridge run dict."""
    verdict = "PASS" if report.get("pass") else "FAIL"
    exp = report.get("expected_geometry", [DX_WIDTH, DX_HEIGHT])
    summary = report.get("summary", {})
    lines = [
        f"# NEF & JPG Pixel Decode Bridge Report — {verdict}",
        "",
        f"- **Overall**: `{verdict}`",
        f"- **Expected Geometry**: `{exp[0]}x{exp[1]}`"
        + (" (half-size allowed)" if report.get("allow_half_size") else ""),
        f"- **Require Pixel Decode**: `{report.get('require_pixel_decode')}`",
        f"- **Files Checked**: {summary.get('total_files', 0)} "
        f"(JPG: {summary.get('jpg_count', 0)}, NEF: {summary.get('nef_count', 0)}, "
        f"Passed: {summary.get('passed_files', 0)}, Failed: {summary.get('failed_files', 0)})",
        f"- **Available NEF Decoders**: "
        + (", ".join(f"`{d}`" for d in report.get("available_nef_decoders", [])) or "_none_"),
        "",
        "## Per-File Results",
        "",
        "| File | Kind | Container | Pixel Decode | Decoder | Geometry (Container / Decoded) | Pixel Stats | SHA-256 | Result |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report.get("files", []):
        geom = row.get("geometry", {})
        c_dim = geom.get("container")
        d_dim = geom.get("decoded")
        c_str = f"{c_dim[0]}x{c_dim[1]}" if c_dim else "-"
        d_str = f"{d_dim[0]}x{d_dim[1]}" if d_dim else "-"
        stats = row.get("pixel_stats")
        if stats and "min" in stats and "max" in stats:
            stats_str = (
                f"min={stats['min']}, max={stats['max']}, "
                f"mean={stats.get('mean', '-')}, non_black={stats.get('non_black_ratio', '-')}"
            )
        elif stats:
            stats_str = f"mode={stats.get('stats_mode', '-')}, flat={stats.get('is_flat')}"
        else:
            stats_str = "-"
        sha = (row.get("sha256") or "-")[:12]
        res = "PASS" if row.get("pass") else "FAIL"
        lines.append(
            f"| `{row.get('filename')}` | `{row.get('kind')}` | `{row.get('container_status')}` "
            f"| `{row.get('pixel_decode_status')}` | `{row.get('pixel_decoder') or '-'}` "
            f"| `{c_str}` / `{d_str}` | {stats_str} | `{sha}` | **{res}** |"
        )

    errors = report.get("errors", [])
    if errors:
        lines.extend(["", "## Errors", ""])
        for err in errors:
            lines.append(f"- {err}")

    lines.append("")
    return "\n".join(lines)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Independent 5600x3728 JPG & 14-bit HE NEF pixel decode bridge "
            "reusing tools/audit_media_c103.py container checks."
        )
    )
    parser.add_argument(
        "--probe-decoders",
        action="store_true",
        help="Probe installed independent decoders (rawpy, dcraw_emu, darktable-cli, exiftool, --decoder-cmd) and print JSON.",
    )
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--file", type=Path, dest="single_file", help="Verify a single JPG or NEF file.")
    target.add_argument("--dir", type=Path, dest="directory", help="Recursively verify JPG and NEF files in a directory.")
    parser.add_argument(
        "--expected-geometry",
        type=audit_media.geometry,
        default=(DX_WIDTH, DX_HEIGHT),
        metavar="WIDTHxHEIGHT",
        help=f"Expected active geometry (default: {DX_WIDTH}x{DX_HEIGHT}).",
    )
    parser.add_argument(
        "--decoder",
        choices=("auto", "cmd", "rawpy", "dcraw_emu", "darktable-cli", "none"),
        default="auto",
        help="Independent NEF pixel decoder selection (default: auto).",
    )
    parser.add_argument(
        "--decoder-cmd",
        type=str,
        default=None,
        help="External NEF decoder command template containing {input} and {output} placeholders.",
    )
    parser.add_argument(
        "--allow-half-size",
        action="store_true",
        help="Allow exact half-size decoded NEF geometry (e.g. 2800x1864 for 5600x3728).",
    )
    parser.add_argument(
        "--require-pixel-decode",
        action="store_true",
        help="Strict mode: exit 1 if independent pixel decoding is unavailable for any checked file.",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Write JSON summary report to this path.")
    parser.add_argument("--md-out", type=Path, default=None, help="Write Markdown summary report to this path.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.probe_decoders:
        probe_report = probe_decoders(args.decoder_cmd)
        rendered = json.dumps(probe_report, indent=2) + "\n"
        if args.json_out is not None:
            _write_text(args.json_out, rendered)
        print(rendered, end="")
        return 0

    if args.single_file is None and args.directory is None:
        parser.error("one of --probe-decoders, --file, or --dir is required")

    report = run_bridge(
        single_file=args.single_file,
        directory=args.directory,
        expected_geometry=args.expected_geometry,
        decoder_mode=args.decoder,
        decoder_cmd=args.decoder_cmd,
        allow_half_size=args.allow_half_size,
        require_pixel_decode=args.require_pixel_decode,
    )

    rendered_json = json.dumps(report, indent=2) + "\n"
    if args.json_out is not None:
        _write_text(args.json_out, rendered_json)
    if args.md_out is not None:
        _write_text(args.md_out, render_markdown_report(report))
    if args.json_out is None and args.md_out is None:
        print(rendered_json, end="")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
