# Workpack M4-1d (ChatGPT #1) — Mode-Dial `M` + Shutter Release Live Capture Probe (Break Through First JPG on 4 GiB FAT32 SD)

> **Project**: Open-source QEMU 10.2.4 Python integration probe (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m4/mode-m-still-probe`, e.g. `../z502-c103-m4-1d`, based on latest `main`)

## 1. Objective (Break Through First Live Still Capture to 4 GiB FAT32 SD)

`M4-1c` (`d6aba1a`) confirmed that `nikon-z502-c103` boots directly into Err-free `5600×3728` DX Live View HUD with the host-formatted 4 GiB FAT32 SD card recognized (`231` remaining shots shown), and the real MCU reads half/full shutter presses — yet no shot fired. On real Nikon Z bodies without a communicating lens, **auto/P/S/A modes block shutter release; only Manual (`M`) mode (or lens-present) allows release**, AND we must verify whether EXPEED's shutter-contact `EXT_INT_4/5` and mode-dial ADC value are reaching the shooting service!

Enhance `tests/m4_still_live_probe.py` and run targeted live probes (without changing `qemu/`):
1. **Inspect current HUD exposure mode & test Mode Dial (`M` mode)**:
   - Check what mode-dial QMP/CLI property `nikon-z502-c103` inherits from `nikon-z63` (e.g., `mode-dial`, `mcu-adc`, or `nikon-z63-mcukeys.h` ADC channel for mode dial; see `docs/evidence/M1-3-inputs.md` 9-step ADC ladder `0x0803E668`).
   - Test booting with mode dial swept across the candidate `M`-mode ADC steps (confirming the HUD top-left exposure mode icon changes to **`M`**!) and then sending `"half"` → `"half+full"` → `""`!
2. **Verify EXPEED-Side Shutter Contacts & Capture Path**:
   - Confirm whether `mcu-keys="half"` / `"half+full"` raises EXPEED `EXT_INT_4` / `EXT_INT_5` (per `nikon-z63-mcukeys.h` `z63_release_contacts`) and whether the guest triggers capture-sync, D980 single-frame, JPEG/TENC, and SDHCI block writes (`DCIM/100NZ502/DSC_0001.JPG`).
   - If shot 1 succeeds, fire **3 consecutive shots**, export via `tools/sd_export.py`, and audit via `tools/audit_media_c103.py`!
   - If shot 1 still does not fire in `M` mode, capture the exact reason (e.g. HUD icon / blocking indicator / EXPEED log line around `full` press) in `docs/evidence/M4-1c-still-probe.md`.

## 2. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `docs/evidence/M3-3*`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files, `.img`, `.JPG`, `.NEF`, or screenshots.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tests/m4_still_live_probe.py
python tools/check_project.py
```

Commit on branch `m4/mode-m-still-probe` and report commit hash, observed HUD exposure mode, whether JPG/NEF files were written to SD, and exact observations.
