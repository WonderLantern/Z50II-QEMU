#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline 720x480 Z50II HUD region analyzer and two-frame diff tool.

Pure Python standard-library implementation with optional Pillow PNG fallback.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

EXPECTED_WIDTH = 720
EXPECTED_HEIGHT = 480
DEFAULT_THRESHOLD = 16
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PPM_WHITESPACE = frozenset(b" \t\r\n\v\f")


@dataclass(frozen=True)
class Roi:
    x: int
    y: int
    w: int
    h: int

    @property
    def total_pixels(self) -> int:
        return self.w * self.h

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


# Built-in Z50II 720x480 HUD ROIs.
DEFAULT_ROIS: dict[str, Roi] = {
    "top_bar": Roi(0, 0, 720, 56),
    "bottom_exposure": Roi(0, 412, 720, 68),
    "bottom_shutter_aperture": Roi(120, 420, 320, 52),
    "right_battery": Roi(560, 412, 160, 68),
    "center_liveview": Roi(120, 80, 480, 310),
}


@dataclass(frozen=True)
class FrameImage:
    path: str
    width: int
    height: int
    rgb: bytes
    frame_sha256: str
    file_sha256: str
    format_name: str


def parse_ppm_p6(data: bytes) -> tuple[int, int, bytes]:
    """Parse binary PPM (P6) bytes using pure stdlib.

    Handles '#' comments in the header and consumes strictly a single
    whitespace byte after maxval so pixel data starting with whitespace byte
    values (e.g. 0x0a or 0x20) is never corrupted.
    """
    n = len(data)
    if n < 3:
        raise ValueError("invalid PPM header: file too short")

    pos = 0
    tokens: list[bytes] = []

    while len(tokens) < 4:
        # Skip whitespace and '#' comments before the next header token.
        while pos < n:
            b = data[pos]
            if b in PPM_WHITESPACE:
                pos += 1
            elif b == ord("#"):
                nl = data.find(b"\n", pos)
                if nl == -1:
                    raise ValueError("invalid PPM header: unterminated comment")
                pos = nl + 1
            else:
                break

        if pos >= n:
            raise ValueError("invalid PPM header: unexpected end of header")

        start = pos
        while pos < n and data[pos] not in PPM_WHITESPACE and data[pos] != ord("#"):
            pos += 1
        tokens.append(data[start:pos])

        if len(tokens) == 1 and tokens[0] != b"P6":
            raise ValueError(
                f"invalid PPM header: expected magic 'P6', got {tokens[0]!r}"
            )

    magic, width_raw, height_raw, maxval_raw = tokens
    if magic != b"P6":
        raise ValueError(f"invalid PPM header: expected magic 'P6', got {magic!r}")

    try:
        width = int(width_raw.decode("ascii"))
        height = int(height_raw.decode("ascii"))
        maxval = int(maxval_raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("invalid PPM header: non-integer dimension or maxval") from exc

    if width <= 0 or height <= 0:
        raise ValueError(f"invalid PPM dimensions: {width}x{height}")
    if maxval != 255:
        raise ValueError(f"unsupported PPM maxval {maxval}: expected 255")

    # Per Netpbm P6 specification, a single whitespace character separates
    # maxval from the raw binary raster data.
    if pos >= n or data[pos] not in PPM_WHITESPACE:
        raise ValueError("invalid PPM header: missing single whitespace after maxval")
    pos += 1

    expected_bytes = width * height * 3
    pixel_data = data[pos:]
    if len(pixel_data) < expected_bytes:
        raise ValueError(
            f"truncated PPM payload: expected {expected_bytes} bytes for "
            f"{width}x{height}, got {len(pixel_data)}"
        )
    if len(pixel_data) > expected_bytes:
        raise ValueError(
            f"unexpected trailing bytes in PPM payload: expected {expected_bytes} "
            f"bytes for {width}x{height}, got {len(pixel_data)}"
        )

    return width, height, pixel_data


def _load_png_with_pillow(path: Path) -> tuple[int, int, bytes]:
    try:
        from PIL import Image  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ValueError(
            f"cannot read PNG {path}: Pillow is not installed (PPM P6 is natively supported)"
        ) from exc

    try:
        with Image.open(path) as img:
            rgb_img = img.convert("RGB")
            width, height = rgb_img.size
            rgb = rgb_img.tobytes()
    except Exception as exc:  # pragma: no cover - Pillow internal decode errors
        raise ValueError(f"failed to decode PNG {path}: {exc}") from exc

    return width, height, rgb


def load_image(
    path: Path,
    expected_width: int = EXPECTED_WIDTH,
    expected_height: int = EXPECTED_HEIGHT,
) -> FrameImage:
    """Load and validate a 720x480 PPM (or optional PNG via Pillow) image."""
    if not path.is_file():
        raise ValueError(f"image file not found: {path}")

    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"unable to read image {path}: {exc}") from exc

    file_sha256 = hashlib.sha256(raw).hexdigest()
    suffix = path.suffix.lower()

    if suffix == ".png" or raw.startswith(PNG_SIGNATURE):
        width, height, rgb = _load_png_with_pillow(path)
        format_name = "PNG"
    else:
        width, height, rgb = parse_ppm_p6(raw)
        format_name = "PPM"

    if (width, height) != (expected_width, expected_height):
        raise ValueError(
            f"wrong image dimensions for {path}: got {width}x{height}, "
            f"expected {expected_width}x{expected_height}"
        )

    frame_sha256 = hashlib.sha256(rgb).hexdigest()
    return FrameImage(
        path=str(path),
        width=width,
        height=height,
        rgb=rgb,
        frame_sha256=frame_sha256,
        file_sha256=file_sha256,
        format_name=format_name,
    )


def parse_roi_override(spec: str) -> tuple[str, Roi]:
    """Parse a custom '--roi name=x,y,w,h' specification."""
    if "=" not in spec:
        raise ValueError(f"invalid --roi {spec!r}: expected 'name=x,y,w,h'")
    name, coords_raw = spec.split("=", 1)
    name = name.strip()
    if not name:
        raise ValueError(f"invalid --roi {spec!r}: ROI name must not be empty")

    parts = [part.strip() for part in coords_raw.split(",")]
    if len(parts) != 4:
        raise ValueError(f"invalid --roi {spec!r}: expected 4 integers 'x,y,w,h'")
    try:
        x, y, w, h = (int(part) for part in parts)
    except ValueError as exc:
        raise ValueError(f"invalid --roi {spec!r}: coordinates must be integers") from exc

    return name, Roi(x, y, w, h)


def build_rois(
    overrides: list[str] | None,
    width: int = EXPECTED_WIDTH,
    height: int = EXPECTED_HEIGHT,
) -> dict[str, Roi]:
    """Construct the active ROI map from built-in defaults plus CLI overrides."""
    rois = dict(DEFAULT_ROIS)
    for spec in overrides or []:
        name, roi = parse_roi_override(spec)
        roi.validate(width, height)
        rois[name] = roi
    for roi in rois.values():
        roi.validate(width, height)
    return rois


def extract_roi_rows(rgb: bytes, width: int, roi: Roi) -> list[bytes]:
    """Extract raw RGB bytes per row for the given ROI."""
    stride = width * 3
    row_len = roi.w * 3
    x_off = roi.x * 3
    return [
        rgb[row_start : row_start + row_len]
        for row_start in range(
            roi.y * stride + x_off,
            (roi.y + roi.h) * stride + x_off,
            stride,
        )
    ]


def analyze_roi(
    rgb: bytes,
    width: int,
    roi: Roi,
    threshold: int = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Compute single-frame statistics for one ROI."""
    rows = extract_roi_rows(rgb, width, roi)
    roi_bytes = b"".join(rows)
    total_pixels = roi.total_pixels

    r_band = roi_bytes[0::3]
    g_band = roi_bytes[1::3]
    b_band = roi_bytes[2::3]

    non_black_pixels = sum(
        1
        for r, g, b in zip(r_band, g_band, b_band)
        if r > threshold or g > threshold or b > threshold
    )
    non_black_ratio = round(non_black_pixels / total_pixels, 6)
    unique_rgb_sample_count = len(set(zip(r_band, g_band, b_band)))
    mean_luma = round(
        (0.2126 * sum(r_band) + 0.7152 * sum(g_band) + 0.0722 * sum(b_band))
        / total_pixels,
        4,
    )
    roi_sha256 = hashlib.sha256(roi_bytes).hexdigest()

    return {
        "rect": roi.to_dict(),
        "total_pixels": total_pixels,
        "non_black_pixels": non_black_pixels,
        "non_black_ratio": non_black_ratio,
        "unique_rgb_sample_count": unique_rgb_sample_count,
        "mean_luma": mean_luma,
        "is_blank": non_black_pixels == 0,
        "roi_sha256": roi_sha256,
    }


def inspect_frame(
    frame: FrameImage,
    rois: dict[str, Roi],
    threshold: int = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Run single-frame inspection across all configured ROIs."""
    roi_results = {
        name: analyze_roi(frame.rgb, frame.width, roi, threshold=threshold)
        for name, roi in rois.items()
    }
    return {
        "mode": "single",
        "image": frame.path,
        "format": frame.format_name,
        "geometry": f"{frame.width}x{frame.height}",
        "threshold": threshold,
        "frame_sha256": frame.frame_sha256,
        "file_sha256": frame.file_sha256,
        "rois": roi_results,
    }


def _count_non_black(roi_bytes: bytes, threshold: int) -> int:
    return sum(
        1
        for r, g, b in zip(roi_bytes[0::3], roi_bytes[1::3], roi_bytes[2::3])
        if r > threshold or g > threshold or b > threshold
    )


def compare_roi(
    base_rgb: bytes,
    cand_rgb: bytes,
    width: int,
    roi: Roi,
    threshold: int = DEFAULT_THRESHOLD,
) -> dict[str, Any]:
    """Compare one ROI between baseline and candidate frames."""
    base_rows = extract_roi_rows(base_rgb, width, roi)
    cand_rows = extract_roi_rows(cand_rgb, width, roi)
    base_bytes = b"".join(base_rows)
    cand_bytes = b"".join(cand_rows)
    total_pixels = roi.total_pixels

    baseline_non_black = _count_non_black(base_bytes, threshold)
    if base_bytes == cand_bytes:
        candidate_non_black = baseline_non_black
        diff_pixels = 0
        abs_diff_sum = 0
    else:
        candidate_non_black = _count_non_black(cand_bytes, threshold)
        diff_pixels = 0
        abs_diff_sum = 0
        for b_row, c_row in zip(base_rows, cand_rows):
            if b_row == c_row:
                continue
            for br, bg, bb, cr, cg, cb in zip(
                b_row[0::3],
                b_row[1::3],
                b_row[2::3],
                c_row[0::3],
                c_row[1::3],
                c_row[2::3],
            ):
                if br != cr or bg != cg or bb != cb:
                    diff_pixels += 1
                    abs_diff_sum += abs(br - cr) + abs(bg - cg) + abs(bb - cb)

    diff_ratio = round(diff_pixels / total_pixels, 6)
    mean_abs_diff = round(abs_diff_sum / (total_pixels * 3), 4)

    return {
        "rect": roi.to_dict(),
        "total_pixels": total_pixels,
        "diff_pixels": diff_pixels,
        "diff_ratio": diff_ratio,
        "mean_abs_diff": mean_abs_diff,
        "baseline_non_black": baseline_non_black,
        "candidate_non_black": candidate_non_black,
        "changed": diff_pixels > 0,
        "baseline_roi_sha256": hashlib.sha256(base_bytes).hexdigest(),
        "candidate_roi_sha256": hashlib.sha256(cand_bytes).hexdigest(),
    }


def compare_frames(
    baseline: FrameImage,
    candidate: FrameImage,
    rois: dict[str, Roi],
    threshold: int = DEFAULT_THRESHOLD,
    require_roi_changed: list[str] | None = None,
) -> dict[str, Any]:
    """Compare baseline and candidate frames across all configured ROIs."""
    required = list(require_roi_changed or [])
    unknown = [name for name in required if name not in rois]
    if unknown:
        raise ValueError(
            f"unknown ROI in --require-roi-changed: {', '.join(unknown)} "
            f"(available: {', '.join(rois)})"
        )

    roi_results = {
        name: compare_roi(
            baseline.rgb,
            candidate.rgb,
            baseline.width,
            roi,
            threshold=threshold,
        )
        for name, roi in rois.items()
    }

    failed_required = [
        name for name in required if roi_results[name]["diff_pixels"] == 0
    ]
    passed = len(failed_required) == 0

    return {
        "mode": "compare",
        "baseline": baseline.path,
        "candidate": candidate.path,
        "geometry": f"{baseline.width}x{baseline.height}",
        "threshold": threshold,
        "baseline_frame_sha256": baseline.frame_sha256,
        "candidate_frame_sha256": candidate.frame_sha256,
        "frame_identical": baseline.frame_sha256 == candidate.frame_sha256,
        "require_roi_changed": required,
        "failed_required_rois": failed_required,
        "pass": passed,
        "rois": roi_results,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render a single-frame or two-frame report as Markdown."""
    lines: list[str] = []
    mode = report["mode"]
    if mode == "single":
        lines.append("# HUD Single-Frame Inspection Report")
        lines.append("")
        lines.append(f"- **Image**: `{report['image']}`")
        lines.append(f"- **Format**: `{report['format']}`")
        lines.append(f"- **Geometry**: `{report['geometry']}`")
        lines.append(f"- **Non-black threshold**: `{report['threshold']}`")
        lines.append(f"- **Frame SHA-256**: `{report['frame_sha256']}`")
        lines.append("")
        lines.append(
            "| ROI | Rect (x,y,w,h) | Non-Black | Ratio | Unique RGB | Mean Luma | Blank | ROI SHA-256 |"
        )
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | --- | --- |")
        for name, stats in report["rois"].items():
            rect = stats["rect"]
            rect_str = f"{rect['x']},{rect['y']},{rect['w']},{rect['h']}"
            lines.append(
                f"| `{name}` | `{rect_str}` | {stats['non_black_pixels']} | "
                f"{stats['non_black_ratio']:.6f} | {stats['unique_rgb_sample_count']} | "
                f"{stats['mean_luma']:.4f} | {'yes' if stats['is_blank'] else 'no'} | "
                f"`{stats['roi_sha256'][:12]}` |"
            )
    else:
        lines.append("# HUD Two-Frame Comparison Report")
        lines.append("")
        lines.append(f"- **Baseline**: `{report['baseline']}`")
        lines.append(f"- **Candidate**: `{report['candidate']}`")
        lines.append(f"- **Geometry**: `{report['geometry']}`")
        lines.append(f"- **Non-black threshold**: `{report['threshold']}`")
        lines.append(f"- **Baseline Frame SHA-256**: `{report['baseline_frame_sha256']}`")
        lines.append(f"- **Candidate Frame SHA-256**: `{report['candidate_frame_sha256']}`")
        if report["require_roi_changed"]:
            req = ", ".join(f"`{r}`" for r in report["require_roi_changed"])
            lines.append(f"- **Required Changed ROIs**: {req}")
        lines.append(f"- **Result**: `{'PASS' if report['pass'] else 'FAIL'}`")
        lines.append("")
        lines.append(
            "| ROI | Rect (x,y,w,h) | Diff Pixels | Diff Ratio | Mean Abs Diff | Baseline Non-Black | Candidate Non-Black | Changed |"
        )
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |")
        for name, stats in report["rois"].items():
            rect = stats["rect"]
            rect_str = f"{rect['x']},{rect['y']},{rect['w']},{rect['h']}"
            lines.append(
                f"| `{name}` | `{rect_str}` | {stats['diff_pixels']} | "
                f"{stats['diff_ratio']:.6f} | {stats['mean_abs_diff']:.4f} | "
                f"{stats['baseline_non_black']} | {stats['candidate_non_black']} | "
                f"{'yes' if stats['changed'] else 'no'} |"
            )

    lines.append("")
    return "\n".join(lines)


class _CliArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _CliArgumentParser(
        prog="compare_hud_diff.py",
        description="Offline 720x480 Z50II HUD region analyzer and two-frame diff tool.",
    )
    parser.add_argument(
        "--image",
        type=Path,
        help="Single-frame inspection image path (720x480 PPM P6 or optional PNG).",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Baseline frame image path for two-frame comparison.",
    )
    parser.add_argument(
        "--candidate",
        type=Path,
        help="Candidate frame image path for two-frame comparison.",
    )
    parser.add_argument(
        "--roi",
        action="append",
        default=[],
        metavar="NAME=X,Y,W,H",
        help="Add or override a named ROI (repeatable).",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_THRESHOLD,
        help=f"Non-black pixel threshold max(r,g,b) > threshold (default: {DEFAULT_THRESHOLD}).",
    )
    parser.add_argument(
        "--require-roi-changed",
        action="append",
        default=[],
        metavar="ROI_NAME",
        help="Require named ROI to have diff_pixels > 0 in compare mode (repeatable).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Optional output path to write JSON report.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="Optional output path to write Markdown report.",
    )
    return parser


def _write_text_output(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if args.threshold < 0 or args.threshold > 255:
            raise ValueError(f"invalid --threshold {args.threshold}: must be in 0..255")

        has_single = args.image is not None
        has_pair = args.baseline is not None or args.candidate is not None

        if has_single and has_pair:
            raise ValueError(
                "cannot combine --image with --baseline/--candidate; choose one mode"
            )
        if not has_single and not has_pair:
            raise ValueError(
                "must specify either --image <path> or both --baseline <path> and --candidate <path>"
            )

        rois = build_rois(args.roi, EXPECTED_WIDTH, EXPECTED_HEIGHT)

        if has_single:
            if args.require_roi_changed:
                raise ValueError(
                    "--require-roi-changed is only valid in two-frame comparison mode"
                )
            frame = load_image(args.image)
            report = inspect_frame(frame, rois, threshold=args.threshold)
            exit_code = 0
        else:
            if args.baseline is None or args.candidate is None:
                raise ValueError(
                    "two-frame comparison requires both --baseline and --candidate"
                )
            baseline = load_image(args.baseline)
            candidate = load_image(args.candidate)
            report = compare_frames(
                baseline,
                candidate,
                rois,
                threshold=args.threshold,
                require_roi_changed=args.require_roi_changed,
            )
            exit_code = 0 if report["pass"] else 1

        json_text = json.dumps(report, indent=2, sort_keys=False) + "\n"
        if args.json_out is not None:
            _write_text_output(args.json_out, json_text)
        if args.md_out is not None:
            _write_text_output(args.md_out, render_markdown(report))

        sys.stdout.write(json_text)
        return exit_code
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
