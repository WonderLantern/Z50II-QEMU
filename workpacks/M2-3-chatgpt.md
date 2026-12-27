# Workpack M2-3 (ChatGPT) — M2 Milestone Gate: Full Menu Walk, Settings Change & 3× Independent Cold-Boot Regression

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m2/menu-regression`, e.g. `../z502-c103-m2-3`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Integration Verification — No Firmware Editing)

Verify the **M2 Milestone Definition of Done** end-to-end on `nikon-z502-c103` using the already-built QEMU 10.2.4 binary and QMP controls (zero `guest_writes`, zero fake MCU replies, zero manual 18-pin `mcu-pins` overrides):

1. **3× Independent Cold-Boot Reproducibility**:
   - Run 3 independent cold boots (each with a fresh disposable copy of the provisioned NAND image).
   - Confirm each boot transitions cleanly to the native shooting HUD after QMP `mcu-keys=full` (release `""`), with **0** `UNMODELLED`, **0** `Z63_STOP`, and **0** `bank 0 / bank 3` `0x38` I2C NACKs.
   - Verify deterministic frame hashes across all 3 runs.
2. **Full Menu Tab Traversal & Setting Modification**:
   - From the shooting HUD, open `MENU` via QMP `mcu-keys=menu` (then release).
   - Navigate across the top-level menu tabs using `left` / `down` / `up` / `right` / `ok` (and verify `i` / `disp` from HUD as well), capturing `screendump` frames to `.local/runs/m2-3/` and confirming distinct rendered frames for each top-level tab visited.
   - Enter a submenu (e.g., Custom Settings `d3`/`d6` or Setup menu item) and toggle/modify at least one visible setting via `ok`/`down`/`ok`, proving the UI reflects the change (distinct frame hash) and exits cleanly back to the shooting HUD.
3. **Touch & Eye-Sensor Interaction Check**:
   - Confirm QMP `touch` tap on the live UI and eye-sensor near/far toggle complete cleanly with zero unmodeled MMIO or hangs.

## 2. Reference Files

- `tests/inputs_z502.py`
- `tests/touch_eye_z502.py`
- `../z8-qemu/tools/nav_sequence.py` (navigation timing/debounce reference)

## 3. Deliverables & Constraints

1. **`tests/m2_menu_regression.py`**:
   - Self-contained WSL Python test script that executes the 3× cold-boot check + menu tab traversal + setting toggle + touch/eye check, saves PNG/PPM screenshots only under `.local/runs/m2-3/` (never in Git), and prints a clear pass/fail table with frame SHA-256 prefixes.
2. **`docs/evidence/M2-3-menu-regression.md`**:
   - Concise acceptance report (≤ 80 lines) listing:
     - Exact reproduction commands
     - 3× cold-boot table (frame hashes, exit codes, NACK/UNMODELLED counts)
     - Menu tab traversal & setting modification table (action sequence → distinct frame hashes)
     - Touch & eye-sensor verification summary
3. **Strict Boundaries**:
   - Do **NOT** modify `qemu/` unless a genuine minimal bug blocks menu navigation (if so, document it clearly; otherwise keep `qemu/` untouched).
   - Do **NOT** modify `project/roadmap.json` or `dashboard/index.html`.
   - Do **NOT** commit any `.local/` files, PNG/PPM screenshots, or logs.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tests/m2_menu_regression.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/touch_eye_z502.py
python tools/check_project.py
```

Commit on branch `m2/menu-regression` and report commit hash, file list, and real test outputs.
