# Workpack M3-3 (ChatGPT) — M3 Milestone Gate: Synthetic Z Lens (`lens=on`), Native SD Format (4 GiB FAT32) & DX Live View Verification

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/lens-sd-liveview`, e.g. `../z502-c103-m3-3`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Integration Verification)

Verify the **M3 Milestone Definition of Done** end-to-end on `nikon-z502-c103` (zero `guest_writes`, zero fake MCU replies):

1. **Synthetic Z Lens (`lens=on`) + DX Bayer (`5600×3728`) Live View**:
   - Generate a synthetic `5600×3728` 14-bit RGGB Bayer frame via `tools/make_dx_bayer.py` (e.g. colorbars / checkerboard) in a temporary directory under `.local/runs/m3-3/`.
   - Boot `nikon-z502-c103` with `lens=on`, the DX Bayer frame attached, and a fresh 4 GiB sparse virtual SD image (`-drive if=none,id=sd0,format=raw,file=...` + `zf-sd-drive=sd0`).
   - Clear startup prompt via QMP `mcu-keys=full` (release `""`) and verify:
     - Camera enters shooting HUD with synthetic Z lens recognized (no unmodeled MMIO, no `Z63_STOP`, no `bank0/3 0x38` I2C NACK).
     - Live View / DISP cycling (`mcu-keys=disp`) renders distinct HUD/Live View frames (including histogram / DISP overlay if visible) with non-degenerate scanout.
2. **Native Menu Format of 4 GiB Virtual SD Card & Reboot Recognition**:
   - Navigate the native Setup menu via QMP `mcu-keys` (`menu` / `left` / `down` / `right` / `ok`) to **Format memory card** (格式化存储卡) and confirm formatting the 4 GiB virtual SD image.
   - Shut down QEMU cleanly, inspect the formatted 4 GiB SD image offline on the host (using `tools/sd_export.py` or Python FAT32/exFAT BPB & partition-table inspection) to prove the guest wrote a valid filesystem / volume structure (non-zero MBR/VBR/FAT/DCIM or Nikon volume label).
   - Reboot QEMU cleanly with the same formatted SD image attached and confirm it reaches the shooting HUD without card-error prompts or unmodeled MMIO.

## 2. Reference Files

- `tests/sensor_z502.py`, `tests/sd_z502.py`, `tests/inputs_z502.py`
- `tools/make_dx_bayer.py`, `tools/sd_export.py`
- `../zf-qemu/qemu/hw/arm/nikon-z63-lens.h` and `../zf-qemu/qemu/hw/arm/nikon-zf-lens-profile.h` (if any minimal Z50II lens-enable glue is needed, keep it strictly isolated; otherwise do not touch `qemu/`)

## 3. Deliverables & Constraints

1. **`tests/m3_lens_sd_lv.py`**:
   - Self-contained WSL Python test script that automates:
     - Generating temporary DX `5600×3728` Bayer + 4 GiB sparse SD image under `.local/runs/m3-3/`
     - Cold boot with `lens=on` + DX Bayer + SD card → clear prompt to HUD → `disp` cycling check
     - Native menu format of the 4 GiB SD card → offline filesystem structure check → clean reboot with the formatted card
     - Zero `UNMODELLED`, zero `Z63_STOP`, exit code `0`.
2. **`docs/evidence/M3-3-liveview-sd.md`**:
   - Concise acceptance report (≤ 80 lines) listing reproduction commands, lens/Live View observations, menu-format key sequence, offline SD filesystem inspection results (partition/FAT/volume details), and reboot check.
3. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or any `M2-3` files (`tests/m2_menu_regression.py`, `docs/evidence/M2-3-*`).
   - Do **NOT** modify `qemu/` unless a genuine minimal lens/SD/LiveView bug blocks M3-3 (if a minimal fix is required, put it in a dedicated patch `qemu/z502-m3-fix.patch` and run full regression).
   - Do **NOT** commit any `.local/` files, `.img` disk images, `.raw` frames, or PNG screenshots.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tests/m3_lens_sd_lv.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
python tools/check_project.py
```

Commit on branch `m3/lens-sd-liveview` and report commit hash, file list, and real test outputs.
