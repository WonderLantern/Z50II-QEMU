# Workpack M5-3b (ChatGPT) — WSL Live HUD Frame Capture & ROI Verification Integration Test (`tests/m5_hud_z502.py`)

> **Project**: Open-source QEMU 10.2.4 Python integration testing (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m5/hud-live-test`, e.g. `../z502-c103-m5-3b`, based on latest `main`)

## 1. Objective (Pure Python WSL Integration Test — Zero Conflict with `qemu/`)

Connect the already-verified full-charge `battery-standin=on` QEMU boot (`tests/battery_z502.py`) with the newly merged `tools/m5_hud_audit.py` and `tools/eg_patch_check.py` into a reusable WSL integration test (`tests/m5_hud_z502.py`):

1. Boot `nikon-z502-c103` with `battery-standin=on` (using stock C1.03 EG image by default, plus optional `--eg-override <path>` validated via `tools/eg_patch_check.py`), clear the startup prompt via QMP `mcu-keys=full` (release `""`), and capture the `720×480` PPM shooting HUD frame under `.local/runs/m5-3b/`.
2. Feed the captured live `720×480` PPM frame into `tools/m5_hud_audit.py` (validating exact `720×480` dimensions, non-black/non-degenerate scanout, non-Err hash, and clean JSON report output).
3. Verify `--eg-override` rejects truncated/corrupted files cleanly via `tools/eg_patch_check.py` before launching QEMU, and accepts a valid same-size copy cleanly.
4. Register `tests/m5_hud_z502.py` in `tools/run_smoke_suite.py` (`--wsl-full` list) and update `tests/test_smoke_suite.py` if needed.

## 2. Reference Files

- `tests/battery_z502.py`
- `tools/m5_hud_audit.py`
- `tools/eg_patch_check.py`
- `tools/run_smoke_suite.py`

## 3. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files or PNG/PPM screenshots.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tests/m5_hud_z502.py
python -m unittest discover -s tests -p test_m5_hud_audit.py -v
python -m unittest discover -s tests -p test_smoke_suite.py -v
python tools/check_project.py
```

Commit on branch `m5/hud-live-test` and report commit hash, file list, and real test outputs.
