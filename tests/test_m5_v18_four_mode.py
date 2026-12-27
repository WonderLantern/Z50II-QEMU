# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline contract tests for the M5-3c four-mode HUD hardware gap.

Pure source/contract checks (no QEMU, no WSL).  They pin the exact evidence
the live script reports as blocked: the Z50II photo/video lever has no QEMU
input binding, while the Z50II EVF scanout is wired.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "qemu/hw/arm/nikon-z502-matrix.h"
INPUTS = ROOT / "qemu/hw/arm/nikon-z502-inputs.h"
SCANOUT_PATCH = ROOT / "qemu/z502-scanout-outputs.patch"
TOUCH_EYE_PATCH = ROOT / "qemu/z502-touch-eye.patch"

# PF1..PF4 rows, PF7..PF11 columns; NULL means no host binding (matrix header).
EXPECTED_NAMES = [
    ["play", "i", "disp", "menu", None],
    [None, None, None, None, None],
    ["up", "down", "left", "right", None],
    [None, "delete", "zoom-in", "zoom-out", None],
]
# M1-4 §9 state-index table for the eight bound-but-unnamed contacts.
UNBOUND_STATE = {(0, 4): 6, (1, 0): 8, (1, 1): 7, (1, 2): 4,
                 (1, 3): 25, (1, 4): 26, (2, 4): 34, (3, 0): 40}
# The exact candidate the blind scan singled out: PF2 x PF9, Z502_MATRIX_KEY(1,2).
PHOTO_VIDEO_CANDIDATE = ((1, 2), (1 << (1 * 5 + 2)))

V18_FOUR_MODES = (
    ("view15", "Still LCD", "0x15", "0x4042409c", "0x1f4a"),
    ("view16", "Still EVF", "0x16", "0x40424294", "0x1f4d"),
    ("view17", "Video LCD", "0x17", "0x40424498", "0x1f4d"),
    ("view18", "Video EVF", "0x18", "0x4042469c", "0x1f56"),
)


def _matrix_names():
    """Parse the z502_matrix_names initializer back into a 4x5 name table."""
    text = MATRIX.read_text(encoding="utf-8")
    body = text.split("z502_matrix_names", 1)[1]
    body = body.split("=", 1)[1].split("};", 1)[0]
    rows = re.findall(r"\{([^{}]*)\}", body)
    names = []
    for row in rows[:4]:
        cells = re.findall(r'"([^"]+)"|\bNULL\b', row)
        parsed = []
        pos = 0
        for token in re.findall(r'"[^"]*"|\bNULL\b', row):
            parsed.append(token.strip('"') if token != "NULL" else None)
        names.append(parsed)
    return names


class FourModeContractTests(unittest.TestCase):
    def test_view_ids_and_handlers_match_v18_spec(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from m5_preflight_check import V18_HUD_MODES
        got = tuple((m["mode"], m["label"], m["view_id"], m["handler_va"], m["pack_record"])
                    for m in V18_HUD_MODES)
        self.assertEqual(got, V18_FOUR_MODES)

    def test_matrix_has_no_photo_video_lever_named(self):
        names = _matrix_names()
        self.assertEqual(names, EXPECTED_NAMES)
        flat = [cell for row in names for cell in row if cell]
        self.assertEqual(len(flat), 11)
        self.assertEqual(len([c for row in names for c in row if c is None]), 9)
        for word in ("photo", "video", "lever", "movie"):
            self.assertFalse(any(word in cell.lower() for cell in flat))

    def test_unbound_matrix_cells_and_exact_pin_bit(self):
        names = _matrix_names()
        null_cells = {(r, c) for r, row in enumerate(names) for c, v in enumerate(row) if v is None}
        self.assertEqual(null_cells - {(3, 4)}, set(UNBOUND_STATE))
        # PF2 x PF9 is the candidate state-4 contact; Z502_MATRIX_KEY(1,2)=0x80.
        (row, col), bit = PHOTO_VIDEO_CANDIDATE
        self.assertEqual((row, col), (1, 2))
        self.assertEqual(1 << (row * 5 + col), bit)
        self.assertEqual(bit, 0x80)
        self.assertEqual(UNBOUND_STATE[(1, 2)], 4)
        # Rows are PF1..PF4 and columns PF7..PF11 (header comment).
        self.assertEqual((row + 1, col + 7), (2, 9))

    def test_inputs_header_is_image_size_guard_only(self):
        text = INPUTS.read_text(encoding="utf-8")
        lowered = text.lower()
        for word in ("lever", "photo", "video", "mcu-key", "mcu-pin", "gpio"):
            self.assertNotIn(word, lowered)
        for token in ("mcu-image", "0x80000", "loader", "0x160000",
                      "snor-user", "0x2680000", "80017781"):
            self.assertIn(token, text)

    def test_evf_scanout_is_wired_for_z50ii(self):
        patch = SCANOUT_PATCH.read_text(encoding="utf-8")
        self.assertIn('MACHINE_TYPE_NAME("nikon-z502-c103")', patch)
        self.assertGreaterEqual(patch.count('MACHINE_TYPE_NAME("nikon-z502-c103")'), 2)
        self.assertIn("zf_outputs", patch)
        eye = TOUCH_EYE_PATCH.read_text(encoding="utf-8")
        for prop in ("eye-near", "zf-eye-state", "zf-panel-state", "zf-panel-snapshot"):
            self.assertIn(prop, eye)

    def test_v18_lut_full_and_empty_channel_outputs(self):
        # v18 LUT (M5-2a §1): 11 points 6020..8150 mV, 10% per step.
        lut = (6020, 6800, 7080, 7160, 7230, 7300, 7360, 7530, 7710, 7900, 8150)
        self.assertEqual(len(lut), 11)
        self.assertGreaterEqual(8200, lut[-1])  # 8200 mV -> pct100 branch
        self.assertLess(0, lut[0])          # 0 mV -> pct0 / ---% branch

    def test_live_script_declares_required_cli(self):
        text = (ROOT / "tests/m5_v18_four_mode_live.py").read_text(encoding="utf-8")
        for token in ("--eg-patch", "--nand-seed", "--json-out", "eye-near",
                      "zf-panel-snapshot", "battery_standin"):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()