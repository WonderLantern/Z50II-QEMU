#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Declarative QMP camera macro engine and frame-assertion runner for Z50II QEMU.

Executes declarative JSON camera UI/shutter macros over ``z502_webui/qmp_client.py``
with built-in frame-change waits, Err-screen and black-frame guardrails, guaranteed
``mcu-keys=""`` release in ``finally``, and step-by-step screenshot + JSON/Markdown
report export. Supports ``--validate-only`` and ``--dry-run`` (synthetic 720x480
PPM frames, zero external binaries).
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import time
from typing import Any, Callable, Sequence
import zlib

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from z502_webui.qmp_client import QmpClient, QmpError


WIDTH = 720
HEIGHT = 480
QOM_MACHINE_PATH = "/machine"
DEFAULT_OUT_DIR = Path(".local") / "runs" / "macro"
DEFAULT_QMP_TIMEOUT_S = 2.0

# Known Z50II C1.03 full-frame PPM SHA-256 prefixes for Err screens.
DEFAULT_ERR_HASHES: tuple[str, ...] = (
    "84adbe84e6da",
    "1a5a1a84d29c",
)

# Mode dial ADC mapping matching z502_webui/server.py.
MODE_DIAL_ADC: dict[str, int] = {
    "P": 118,
    "S": 490,
    "A": 1010,
    "M": 1531,
    "U3": 2034,
    "U2": 2535,
    "U1": 3048,
    "SCN": 3571,
    "AUTO": 3964,
}

EYE_POSITIONS: tuple[str, ...] = ("near", "far")

SUPPORTED_ACTIONS: tuple[str, ...] = (
    "key",
    "keys_set",
    "touch",
    "mode",
    "eye",
    "sleep",
    "screendump",
    "wait_frame_change",
    "assert_not_err",
    "assert_hash_prefix",
)

HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
SAFE_LABEL_RE = re.compile(r"[^A-Za-z0-9._-]+")


PRESETS: dict[str, dict[str, Any]] = {
    "enter-hud-m": {
        "name": "enter-hud-m",
        "description": "Switch mode dial to M, verify non-Err HUD, and capture screendump.",
        "steps": [
            {"action": "mode", "mode": "M"},
            {"action": "sleep", "seconds": 0.3},
            {"action": "assert_not_err", "label": "hud-m-check"},
            {"action": "screendump", "label": "hud-m"},
        ],
    },
    "menu-roundtrip": {
        "name": "menu-roundtrip",
        "description": "Enter MENU, wait for frame change, exit MENU back to HUD, and verify non-Err.",
        "steps": [
            {"action": "assert_not_err", "label": "before-menu"},
            {"action": "key", "key": "menu", "hold_s": 0.5},
            {"action": "wait_frame_change", "timeout_s": 5.0, "poll_s": 0.25, "label": "menu-open"},
            {"action": "assert_not_err", "label": "menu-open-check"},
            {"action": "screendump", "label": "in-menu"},
            {"action": "key", "key": "menu", "hold_s": 0.5},
            {"action": "wait_frame_change", "timeout_s": 5.0, "poll_s": 0.25, "label": "menu-close"},
            {"action": "assert_not_err", "label": "after-menu"},
            {"action": "screendump", "label": "after-menu"},
        ],
    },
    "i-menu-roundtrip": {
        "name": "i-menu-roundtrip",
        "description": "Open the quick i-menu, capture layout, step navigation, exit back to HUD, and verify non-Err.",
        "steps": [
            {"action": "assert_not_err", "label": "before-i-menu"},
            {"action": "key", "key": "i", "hold_s": 0.35},
            {"action": "wait_frame_change", "timeout_s": 5.0, "poll_s": 0.25, "label": "i-menu-open"},
            {"action": "assert_not_err", "label": "i-menu-open-check"},
            {"action": "screendump", "label": "in-i-menu"},
            {"action": "key", "key": "right", "hold_s": 0.35},
            {"action": "sleep", "seconds": 0.25},
            {"action": "assert_not_err", "label": "i-menu-nav-check"},
            {"action": "screendump", "label": "in-i-menu-nav"},
            {"action": "key", "key": "i", "hold_s": 0.35},
            {"action": "wait_frame_change", "timeout_s": 5.0, "poll_s": 0.25, "label": "i-menu-close"},
            {"action": "assert_not_err", "label": "after-i-menu"},
            {"action": "screendump", "label": "after-i-menu"},
        ],
    },
    "shutter-single": {
        "name": "shutter-single",
        "description": "Single M-mode shutter sequence (half -> half+full -> release) with Err guardrails.",
        "steps": [
            {"action": "mode", "mode": "M"},
            {"action": "assert_not_err", "label": "pre-shutter"},
            {"action": "keys_set", "keys": "half", "hold_s": 0.3},
            {"action": "keys_set", "keys": "half+full", "hold_s": 0.35},
            {"action": "keys_set", "keys": ""},
            {"action": "sleep", "seconds": 0.5},
            {"action": "assert_not_err", "label": "post-shutter"},
            {"action": "screendump", "label": "post-shutter"},
        ],
    },
    "precapture-15-3": {
        "name": "precapture-15-3",
        "description": "Pre-capture 15+3 shutter sequence (1.5s half-press ring fill -> full-press -> release).",
        "steps": [
            {"action": "mode", "mode": "M"},
            {"action": "assert_not_err", "label": "pre-precapture"},
            {"action": "keys_set", "keys": "half", "hold_s": 1.5},
            {"action": "keys_set", "keys": "half+full", "hold_s": 0.35},
            {"action": "keys_set", "keys": ""},
            {"action": "sleep", "seconds": 1.0},
            {"action": "assert_not_err", "label": "post-precapture"},
            {"action": "screendump", "label": "post-precapture-15-3"},
        ],
    },
    "disp-cycle-4": {
        "name": "disp-cycle-4",
        "description": "Cycle DISP overlay 4 times, verifying frame changes and non-Err screens.",
        "steps": [
            {"action": "assert_not_err", "label": "disp-0"},
            {"action": "key", "key": "disp", "hold_s": 0.15},
            {"action": "wait_frame_change", "timeout_s": 4.0, "poll_s": 0.2, "label": "disp-1"},
            {"action": "assert_not_err", "label": "disp-1-check"},
            {"action": "key", "key": "disp", "hold_s": 0.15},
            {"action": "wait_frame_change", "timeout_s": 4.0, "poll_s": 0.2, "label": "disp-2"},
            {"action": "assert_not_err", "label": "disp-2-check"},
            {"action": "key", "key": "disp", "hold_s": 0.15},
            {"action": "wait_frame_change", "timeout_s": 4.0, "poll_s": 0.2, "label": "disp-3"},
            {"action": "assert_not_err", "label": "disp-3-check"},
            {"action": "key", "key": "disp", "hold_s": 0.15},
            {"action": "wait_frame_change", "timeout_s": 4.0, "poll_s": 0.2, "label": "disp-4"},
            {"action": "assert_not_err", "label": "disp-4-check"},
            {"action": "screendump", "label": "disp-final"},
        ],
    },
}


class MacroValidationError(ValueError):
    """Raised when a macro JSON document fails schema validation."""


class MacroStepError(RuntimeError):
    """Raised when a macro step fails an assertion, timeout, or QMP call."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _sanitize_label(label: str) -> str:
    cleaned = SAFE_LABEL_RE.sub("_", label.strip()).strip("._-")
    return cleaned or "frame"


def parse_ppm_p6(ppm_data: bytes) -> tuple[int, int, bytes]:
    """Parse a binary P6 PPM image and return (width, height, rgb_pixels)."""
    try:
        magic, geometry, max_val, pixels = ppm_data.split(b"\n", 3)
        width, height = map(int, geometry.split())
    except ValueError as exc:
        raise ValueError("Invalid P6 PPM header") from exc
    if magic != b"P6" or max_val.strip() != b"255" or width <= 0 or height <= 0:
        raise ValueError("Unsupported or malformed P6 PPM header")
    expected_len = width * height * 3
    if len(pixels) != expected_len:
        raise ValueError(
            f"Truncated P6 PPM payload: got {len(pixels)} bytes, expected {expected_len}"
        )
    return width, height, pixels


def is_black_ppm(ppm_data: bytes) -> bool:
    """Return True if a P6 PPM frame consists entirely of zero-intensity pixels."""
    _, _, pixels = parse_ppm_p6(ppm_data)
    return pixels == b"\x00" * len(pixels)


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def ppm_to_png(ppm_data: bytes) -> bytes:
    """Convert a P6 PPM image to an uncompressed/fast-zlib RGB PNG."""
    width, height, pixels = parse_ppm_p6(ppm_data)
    stride = width * 3
    rows = b"".join(
        b"\x00" + pixels[y * stride : (y + 1) * stride] for y in range(height)
    )
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(rows, level=1))
        + _png_chunk(b"IEND", b"")
    )


def make_synthetic_ppm(
    frame_index: int,
    width: int = WIDTH,
    height: int = HEIGHT,
    *,
    black: bool = False,
) -> bytes:
    """Generate a deterministic 720x480 P6 PPM frame for --dry-run and tests."""
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    if black:
        return header + (b"\x00" * (width * height * 3))
    bands = (
        (32, 39, 53),
        (57, 77, 98),
        (129, 152, 154),
        (217, 195, 147),
        (215, 165, 64),
        (232, 229, 198),
    )
    band_w = width // len(bands)
    rem_w = width - band_w * len(bands)
    row = b"".join(bytes(color) * band_w for color in bands) + bytes(bands[-1]) * rem_w
    bar_r = (40 + (frame_index * 37) % 200) & 0xFF
    bar_g = (180 + (frame_index * 19) % 70) & 0xFF
    bar_b = (70 + (frame_index * 53) % 180) & 0xFF
    bar = bytes((bar_r, bar_g, bar_b)) * width
    bar_h = min(12, height)
    offset = (frame_index * 23) % max(1, height - bar_h)
    pixels = row * offset + bar * bar_h + row * (height - offset - bar_h)
    return header + pixels


class MockQmpClient:
    """In-process QMP monitor double for --dry-run and unit tests."""

    def __init__(
        self,
        *,
        static_frame: bool = False,
        black_frame: bool = False,
    ) -> None:
        self.static_frame = static_frame
        self.black_frame = black_frame
        self.frame_counter = 0
        self.properties: dict[str, Any] = {
            "mcu-keys": "",
            "touch": "up",
            "eye-near": False,
            "mcu-mode-adc": None,
        }
        self.history: list[tuple[str, dict[str, Any] | None]] = []

    def execute(
        self,
        command: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args_copy = deepcopy(arguments) if arguments is not None else None
        self.history.append((command, args_copy))
        if command == "query-status":
            return {"status": "running", "running": True}
        if command == "qom-set":
            if not isinstance(arguments, dict) or "property" not in arguments:
                raise QmpError("qom-set missing property")
            self.properties[arguments["property"]] = arguments.get("value")
            return {}
        if command == "screendump":
            if not isinstance(arguments, dict) or "filename" not in arguments:
                raise QmpError("screendump missing filename")
            if not self.static_frame:
                self.frame_counter += 1
            ppm = make_synthetic_ppm(
                0 if self.static_frame else self.frame_counter,
                black=self.black_frame,
            )
            out_path = Path(arguments["filename"])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(ppm)
            return {}
        raise QmpError(f"Unsupported simulated QMP command: {command}")


def _qom_set(qmp: Any, prop: str, value: Any) -> None:
    qmp.execute(
        "qom-set",
        {"path": QOM_MACHINE_PATH, "property": prop, "value": value},
    )


def validate_macro(raw_macro: Any) -> dict[str, Any]:
    """Validate and normalize a declarative macro dictionary (or step list)."""
    if isinstance(raw_macro, list):
        macro_obj: dict[str, Any] = {
            "name": "unnamed-macro",
            "description": "",
            "steps": raw_macro,
        }
    elif isinstance(raw_macro, dict):
        macro_obj = raw_macro
    else:
        raise MacroValidationError("Macro root must be a JSON object or a list of steps.")

    name = macro_obj.get("name", "unnamed-macro")
    description = macro_obj.get("description", "")
    if not isinstance(name, str) or not name.strip():
        raise MacroValidationError("Macro 'name' must be a non-empty string.")
    if not isinstance(description, str):
        raise MacroValidationError("Macro 'description' must be a string.")

    steps = macro_obj.get("steps")
    if not isinstance(steps, list) or not steps:
        raise MacroValidationError("Macro 'steps' must be a non-empty list.")

    normalized_steps: list[dict[str, Any]] = []
    errors: list[str] = []

    for idx, step in enumerate(steps, start=1):
        prefix = f"step[{idx}]"
        if not isinstance(step, dict):
            errors.append(f"{prefix}: must be a JSON object.")
            continue
        action = step.get("action")
        if not isinstance(action, str) or action not in SUPPORTED_ACTIONS:
            errors.append(
                f"{prefix}: unsupported action {action!r} "
                f"(expected one of {', '.join(SUPPORTED_ACTIONS)})."
            )
            continue

        norm = dict(step)
        if action == "key":
            key_val = step.get("key")
            if not isinstance(key_val, str) or not key_val.strip():
                errors.append(f"{prefix} (key): 'key' must be a non-empty string.")
            hold_s = step.get("hold_s", 0.15)
            if not _is_number(hold_s) or hold_s < 0:
                errors.append(f"{prefix} (key): 'hold_s' must be a number >= 0.")
            release_wait_s = step.get("release_wait_s", 0.0)
            if not _is_number(release_wait_s) or release_wait_s < 0:
                errors.append(f"{prefix} (key): 'release_wait_s' must be a number >= 0.")
            norm["hold_s"] = float(hold_s) if _is_number(hold_s) else 0.15
            norm["release_wait_s"] = (
                float(release_wait_s) if _is_number(release_wait_s) else 0.0
            )

        elif action == "keys_set":
            keys_val = step.get("keys")
            if not isinstance(keys_val, str):
                errors.append(f"{prefix} (keys_set): 'keys' must be a string.")
            hold_s = step.get("hold_s", 0.0)
            if not _is_number(hold_s) or hold_s < 0:
                errors.append(f"{prefix} (keys_set): 'hold_s' must be a number >= 0.")
            norm["hold_s"] = float(hold_s) if _is_number(hold_s) else 0.0

        elif action == "touch":
            x = step.get("x")
            y = step.get("y")
            if not _is_int(x) or not (0 <= x <= WIDTH):
                errors.append(f"{prefix} (touch): 'x' must be an int in 0..{WIDTH}.")
            if not _is_int(y) or not (0 <= y <= HEIGHT):
                errors.append(f"{prefix} (touch): 'y' must be an int in 0..{HEIGHT}.")
            hold_s = step.get("hold_s", 0.12)
            if not _is_number(hold_s) or hold_s < 0:
                errors.append(f"{prefix} (touch): 'hold_s' must be a number >= 0.")
            norm["hold_s"] = float(hold_s) if _is_number(hold_s) else 0.12

        elif action == "mode":
            mode_val = step.get("mode")
            if not isinstance(mode_val, str) or mode_val.strip().upper() not in MODE_DIAL_ADC:
                errors.append(
                    f"{prefix} (mode): invalid mode {mode_val!r} "
                    f"(expected one of {', '.join(MODE_DIAL_ADC)})."
                )
            else:
                norm["mode"] = mode_val.strip().upper()

        elif action == "eye":
            pos = step.get("position", step.get("state"))
            if not isinstance(pos, str) or pos.strip().lower() not in EYE_POSITIONS:
                errors.append(
                    f"{prefix} (eye): 'position' (or 'state') must be 'near' or 'far'."
                )
            else:
                norm["position"] = pos.strip().lower()

        elif action == "sleep":
            secs = step.get("seconds")
            if not _is_number(secs) or secs < 0:
                errors.append(f"{prefix} (sleep): 'seconds' must be a number >= 0.")
            else:
                norm["seconds"] = float(secs)

        elif action == "screendump":
            label = step.get("label", f"step-{idx:02d}")
            if not isinstance(label, str) or not label.strip():
                errors.append(f"{prefix} (screendump): 'label' must be a non-empty string.")
            else:
                norm["label"] = label.strip()
            png_flag = step.get("png", False)
            if not isinstance(png_flag, bool):
                errors.append(f"{prefix} (screendump): 'png' must be a boolean.")

        elif action == "wait_frame_change":
            timeout_s = step.get("timeout_s", 5.0)
            poll_s = step.get("poll_s", 0.25)
            if not _is_number(timeout_s) or timeout_s <= 0:
                errors.append(
                    f"{prefix} (wait_frame_change): 'timeout_s' must be a number > 0."
                )
            if not _is_number(poll_s) or poll_s <= 0:
                errors.append(
                    f"{prefix} (wait_frame_change): 'poll_s' must be a number > 0."
                )
            label = step.get("label", f"wait-change-{idx:02d}")
            if not isinstance(label, str) or not label.strip():
                errors.append(
                    f"{prefix} (wait_frame_change): 'label' must be a non-empty string."
                )
            norm["timeout_s"] = float(timeout_s) if _is_number(timeout_s) else 5.0
            norm["poll_s"] = float(poll_s) if _is_number(poll_s) else 0.25
            norm["label"] = label.strip() if isinstance(label, str) else f"wait-change-{idx:02d}"

        elif action == "assert_not_err":
            label = step.get("label", f"assert-not-err-{idx:02d}")
            if not isinstance(label, str) or not label.strip():
                errors.append(
                    f"{prefix} (assert_not_err): 'label' must be a non-empty string."
                )
            else:
                norm["label"] = label.strip()
            extra = step.get("err_hashes")
            if extra is not None:
                if not isinstance(extra, list) or not all(
                    isinstance(h, str) and HEX_RE.match(h) for h in extra
                ):
                    errors.append(
                        f"{prefix} (assert_not_err): 'err_hashes' must be a list of hex strings."
                    )

        elif action == "assert_hash_prefix":
            pref = step.get("prefix")
            if not isinstance(pref, str) or not HEX_RE.match(pref):
                errors.append(
                    f"{prefix} (assert_hash_prefix): 'prefix' must be a non-empty hex string."
                )
            else:
                norm["prefix"] = pref.lower()
            label = step.get("label", f"assert-hash-{idx:02d}")
            if not isinstance(label, str) or not label.strip():
                errors.append(
                    f"{prefix} (assert_hash_prefix): 'label' must be a non-empty string."
                )
            else:
                norm["label"] = label.strip()

        normalized_steps.append(norm)

    if errors:
        raise MacroValidationError("; ".join(errors))

    return {
        "name": name.strip(),
        "description": description,
        "steps": normalized_steps,
    }


def load_macro_file(path: Path) -> dict[str, Any]:
    """Load and validate a JSON macro file."""
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MacroValidationError(f"Could not read macro file {path}: {exc}") from exc
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise MacroValidationError(f"Invalid JSON in {path}: {exc}") from exc
    return validate_macro(parsed)


def get_preset(name: str) -> dict[str, Any]:
    if name not in PRESETS:
        raise MacroValidationError(
            f"Unknown preset {name!r} (expected one of {', '.join(PRESETS)})."
        )
    return validate_macro(deepcopy(PRESETS[name]))


def _capture_frame(
    qmp: Any,
    out_dir: Path,
    step_idx: int,
    label: str,
    *,
    write_png: bool,
    hash_fn: Callable[[bytes], str],
) -> tuple[Path, bytes, str]:
    safe = _sanitize_label(label)
    ppm_path = out_dir / f"{step_idx:02d}_{safe}.ppm"
    qmp.execute("screendump", {"filename": str(ppm_path), "format": "ppm"})
    if not ppm_path.is_file():
        raise MacroStepError(f"screendump did not create {ppm_path}")
    ppm_bytes = ppm_path.read_bytes()
    frame_hash = hash_fn(ppm_bytes).lower()
    saved_path = ppm_path
    if write_png:
        png_path = ppm_path.with_suffix(".png")
        png_path.write_bytes(ppm_to_png(ppm_bytes))
        saved_path = png_path
    return saved_path, ppm_bytes, frame_hash


def run_macro(
    macro: dict[str, Any],
    qmp: Any,
    out_dir: Path,
    *,
    err_hashes: Sequence[str] = DEFAULT_ERR_HASHES,
    write_png: bool = False,
    dry_run: bool = False,
    sleep_fn: Callable[[float], None] | None = None,
    monotonic_fn: Callable[[], float] = time.monotonic,
    hash_fn: Callable[[bytes], str] | None = None,
) -> dict[str, Any]:
    """Execute a validated macro against a QMP client with guaranteed cleanup."""
    validated = validate_macro(macro)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    actual_sleep = sleep_fn if sleep_fn is not None else ((lambda _s: None) if dry_run else time.sleep)
    actual_hash_fn = hash_fn if hash_fn is not None else sha256_bytes
    base_err_hashes = tuple(h.lower() for h in err_hashes)

    started_at_utc = datetime.now(timezone.utc).isoformat()
    run_t0 = monotonic_fn()

    step_results: list[dict[str, Any]] = []
    last_frame_sha256: str | None = None
    touch_active = False
    overall_ok = True
    cleanup_keys_released = False
    cleanup_error: str | None = None

    try:
        for idx, step in enumerate(validated["steps"], start=1):
            action = step["action"]
            step_t0 = monotonic_fn()
            frame_sha256: str | None = None
            frame_path: str | None = None
            detail = ""
            try:
                if action == "key":
                    key_val = step["key"]
                    _qom_set(qmp, "mcu-keys", key_val)
                    if step["hold_s"] > 0:
                        actual_sleep(step["hold_s"])
                    _qom_set(qmp, "mcu-keys", "")
                    if step["release_wait_s"] > 0:
                        actual_sleep(step["release_wait_s"])
                    detail = f"key={key_val} hold={step['hold_s']}s"

                elif action == "keys_set":
                    keys_val = step["keys"]
                    _qom_set(qmp, "mcu-keys", keys_val)
                    if step["hold_s"] > 0:
                        actual_sleep(step["hold_s"])
                    detail = f"keys={keys_val!r} hold={step['hold_s']}s"

                elif action == "touch":
                    x, y = step["x"], step["y"]
                    touch_active = True
                    _qom_set(qmp, "touch", f"{x}:{y}")
                    if step["hold_s"] > 0:
                        actual_sleep(step["hold_s"])
                    _qom_set(qmp, "touch", "up")
                    touch_active = False
                    detail = f"touch={x}:{y} hold={step['hold_s']}s"

                elif action == "mode":
                    mode_name = step["mode"]
                    adc = MODE_DIAL_ADC[mode_name]
                    _qom_set(qmp, "mcu-mode-adc", str(adc))
                    detail = f"mode={mode_name} (adc={adc})"

                elif action == "eye":
                    pos = step["position"]
                    _qom_set(qmp, "eye-near", pos == "near")
                    detail = f"eye={pos}"

                elif action == "sleep":
                    actual_sleep(step["seconds"])
                    detail = f"sleep={step['seconds']}s"

                elif action == "screendump":
                    saved, _, frame_sha256 = _capture_frame(
                        qmp,
                        out_dir,
                        idx,
                        step["label"],
                        write_png=write_png or bool(step.get("png", False)),
                        hash_fn=actual_hash_fn,
                    )
                    frame_path = str(saved)
                    last_frame_sha256 = frame_sha256
                    detail = f"label={step['label']}"

                elif action == "wait_frame_change":
                    timeout_s = step["timeout_s"]
                    poll_s = step["poll_s"]
                    label = step["label"]
                    if last_frame_sha256 is None:
                        _, _, baseline_hash = _capture_frame(
                            qmp,
                            out_dir,
                            idx,
                            f"{label}_baseline",
                            write_png=False,
                            hash_fn=actual_hash_fn,
                        )
                    else:
                        baseline_hash = last_frame_sha256

                    deadline = monotonic_fn() + timeout_s
                    polls = 0
                    changed = False
                    while True:
                        polls += 1
                        saved, _, current_hash = _capture_frame(
                            qmp,
                            out_dir,
                            idx,
                            label,
                            write_png=write_png,
                            hash_fn=actual_hash_fn,
                        )
                        frame_sha256 = current_hash
                        frame_path = str(saved)
                        if current_hash != baseline_hash:
                            last_frame_sha256 = current_hash
                            changed = True
                            break
                        now = monotonic_fn()
                        if now >= deadline:
                            break
                        actual_sleep(min(poll_s, max(0.0, deadline - now)))
                    if not changed:
                        raise MacroStepError(
                            f"wait_frame_change timed out after {timeout_s}s "
                            f"(frame hash remained {baseline_hash[:12]} after {polls} polls)"
                        )
                    detail = f"changed {baseline_hash[:12]}->{frame_sha256[:12]} in {polls} poll(s)"

                elif action == "assert_not_err":
                    saved, ppm_bytes, frame_sha256 = _capture_frame(
                        qmp,
                        out_dir,
                        idx,
                        step["label"],
                        write_png=write_png,
                        hash_fn=actual_hash_fn,
                    )
                    frame_path = str(saved)
                    last_frame_sha256 = frame_sha256
                    step_err_hashes = base_err_hashes + tuple(
                        h.lower() for h in step.get("err_hashes", ())
                    )
                    for bad_prefix in step_err_hashes:
                        if frame_sha256.startswith(bad_prefix):
                            raise MacroStepError(
                                f"Err screen detected: hash {frame_sha256[:12]} "
                                f"matches blocked prefix {bad_prefix}"
                            )
                    if is_black_ppm(ppm_bytes):
                        raise MacroStepError(
                            f"All-black frame detected ({frame_sha256[:12]})"
                        )
                    detail = f"non-err ok ({frame_sha256[:12]})"

                elif action == "assert_hash_prefix":
                    saved, _, frame_sha256 = _capture_frame(
                        qmp,
                        out_dir,
                        idx,
                        step["label"],
                        write_png=write_png,
                        hash_fn=actual_hash_fn,
                    )
                    frame_path = str(saved)
                    last_frame_sha256 = frame_sha256
                    expected = step["prefix"].lower()
                    if not frame_sha256.startswith(expected):
                        raise MacroStepError(
                            f"Hash prefix mismatch: got {frame_sha256[:max(12, len(expected))]}, "
                            f"expected prefix {expected}"
                        )
                    detail = f"prefix {expected} matched ({frame_sha256[:12]})"

                step_results.append(
                    {
                        "index": idx,
                        "action": action,
                        "status": "pass",
                        "duration_s": round(monotonic_fn() - step_t0, 6),
                        "frame_sha256": frame_sha256,
                        "frame_path": frame_path,
                        "detail": detail,
                        "error": None,
                    }
                )
            except Exception as exc:
                overall_ok = False
                step_results.append(
                    {
                        "index": idx,
                        "action": action,
                        "status": "fail",
                        "duration_s": round(monotonic_fn() - step_t0, 6),
                        "frame_sha256": frame_sha256,
                        "frame_path": frame_path,
                        "detail": detail,
                        "error": str(exc),
                    }
                )
                break
    finally:
        try:
            _qom_set(qmp, "mcu-keys", "")
            cleanup_keys_released = True
        except Exception as exc:
            cleanup_error = f"mcu-keys release failed: {exc}"
        if touch_active:
            try:
                _qom_set(qmp, "touch", "up")
            except Exception as exc:
                msg = f"touch release failed: {exc}"
                cleanup_error = f"{cleanup_error}; {msg}" if cleanup_error else msg

    passed = sum(1 for item in step_results if item["status"] == "pass")
    failed = sum(1 for item in step_results if item["status"] != "pass")

    return {
        "schema_version": "1.0",
        "macro_name": validated["name"],
        "description": validated["description"],
        "status": "pass" if overall_ok else "fail",
        "dry_run": dry_run,
        "started_at_utc": started_at_utc,
        "total_duration_s": round(monotonic_fn() - run_t0, 6),
        "steps_total": len(validated["steps"]),
        "steps_executed": len(step_results),
        "steps_passed": passed,
        "steps_failed": failed,
        "cleanup_keys_released": cleanup_keys_released,
        "cleanup_error": cleanup_error,
        "out_dir": str(out_dir),
        "steps": step_results,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a step-by-step Markdown execution report."""
    lines = [
        f"# Camera Macro Report: {report.get('macro_name', 'unnamed')}",
        "",
        f"- **Status**: `{report.get('status', 'unknown').upper()}`",
        f"- **Dry Run**: `{report.get('dry_run', False)}`",
        f"- **Steps**: {report.get('steps_passed', 0)}/{report.get('steps_total', 0)} passed "
        f"({report.get('steps_executed', 0)} executed, {report.get('steps_failed', 0)} failed)",
        f"- **Total Duration**: {report.get('total_duration_s', 0.0):.4f}s",
        f"- **Cleanup (`mcu-keys=\"\"`)**: `{report.get('cleanup_keys_released', False)}`",
    ]
    if report.get("description"):
        lines.append(f"- **Description**: {report['description']}")
    if report.get("cleanup_error"):
        lines.append(f"- **Cleanup Error**: {report['cleanup_error']}")
    lines.extend(
        [
            "",
            "| # | Action | Status | Duration (s) | Frame SHA-256 | Frame Path | Detail / Error |",
            "|---:|---|---|---:|---|---|---|",
        ]
    )
    for step in report.get("steps", []):
        sha_short = step["frame_sha256"][:12] if step.get("frame_sha256") else ""
        fpath = step.get("frame_path") or ""
        info = step.get("error") or step.get("detail") or ""
        info = str(info).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {step['index']} | `{step['action']}` | `{step['status']}` | "
            f"{step['duration_s']:.4f} | `{sha_short}` | `{fpath}` | {info} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_reports(
    report: dict[str, Any],
    json_out: Path | None,
    md_out: Path | None,
) -> None:
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if md_out is not None:
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(render_markdown_report(report), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Declarative QMP camera macro engine and frame-assertion runner."
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--macro", type=Path, help="Path to a declarative JSON macro file.")
    source.add_argument(
        "--preset",
        choices=sorted(PRESETS.keys()),
        help="Name of a built-in camera macro preset.",
    )
    parser.add_argument(
        "--list-presets",
        action="store_true",
        help="List built-in macro presets and exit 0.",
    )
    parser.add_argument(
        "--qmp-socket",
        help="Local QMP Unix socket path or tcp:127.0.0.1:PORT endpoint.",
    )
    parser.add_argument(
        "--qmp-timeout",
        type=float,
        default=DEFAULT_QMP_TIMEOUT_S,
        help=f"QMP socket timeout in seconds (default: {DEFAULT_QMP_TIMEOUT_S}).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Directory for captured PPM/PNG frames (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--png",
        action="store_true",
        help="Also convert captured PPM screendumps to PNG files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use an in-process mock QMP monitor producing synthetic 720x480 PPM frames.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate the macro JSON schema without executing any QMP commands.",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        help="Write the step-by-step execution or validation report as JSON.",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        help="Write the step-by-step execution or validation report as Markdown.",
    )
    parser.add_argument(
        "--err-hash",
        action="append",
        default=[],
        help="Additional SHA-256 hex prefix to reject in assert_not_err (repeatable).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_presets:
        for name in sorted(PRESETS):
            print(f"{name}: {PRESETS[name]['description']}")
        return 0

    if args.macro is None and args.preset is None:
        print("FAIL: specify either --macro PATH or --preset NAME.", file=sys.stderr)
        return 1

    try:
        macro = (
            load_macro_file(args.macro)
            if args.macro is not None
            else get_preset(args.preset)
        )
    except MacroValidationError as exc:
        print(f"FAIL: macro validation error: {exc}", file=sys.stderr)
        return 1

    if args.validate_only:
        report = {
            "schema_version": "1.0",
            "macro_name": macro["name"],
            "description": macro["description"],
            "status": "valid",
            "validate_only": True,
            "dry_run": bool(args.dry_run),
            "steps_total": len(macro["steps"]),
            "steps_executed": 0,
            "steps_passed": 0,
            "steps_failed": 0,
            "total_duration_s": 0.0,
            "cleanup_keys_released": False,
            "steps": [],
        }
        write_reports(report, args.json_out, args.md_out)
        print(f"VALID: {macro['name']} ({len(macro['steps'])} steps)")
        return 0

    if not args.dry_run and not args.qmp_socket:
        print(
            "FAIL: --qmp-socket is required unless --dry-run or --validate-only is specified.",
            file=sys.stderr,
        )
        return 1

    try:
        qmp: Any = (
            MockQmpClient()
            if args.dry_run
            else QmpClient(args.qmp_socket, timeout=args.qmp_timeout)
        )
    except (ValueError, QmpError) as exc:
        print(f"FAIL: invalid QMP endpoint: {exc}", file=sys.stderr)
        return 1

    err_hashes = DEFAULT_ERR_HASHES + tuple(args.err_hash)
    report = run_macro(
        macro,
        qmp,
        args.out_dir,
        err_hashes=err_hashes,
        write_png=args.png,
        dry_run=args.dry_run,
    )
    write_reports(report, args.json_out, args.md_out)

    if report["status"] == "pass":
        print(
            f"PASS: {report['macro_name']} "
            f"({report['steps_passed']}/{report['steps_total']} steps, "
            f"{report['total_duration_s']:.3f}s)"
        )
        return 0

    failed_step = next(
        (step for step in report["steps"] if step["status"] != "pass"),
        None,
    )
    err_detail = failed_step["error"] if failed_step else "unknown failure"
    print(
        f"FAIL: {report['macro_name']} failed at step "
        f"{failed_step['index'] if failed_step else '?'}: {err_detail}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
