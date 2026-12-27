# Workpack M4-1c (ChatGPT #2) — First Live Still Capture Probe (4 GiB Pre-Formatted FAT32 SD + DX 5600×3728 Bayer + `battery-standin=on`)

> **Project**: Open-source QEMU 10.2.4 Python integration probe (`GPL-2.0-or-later`) for `nikon-z502-c103` — **Zero `qemu/` C changes**
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m4/live-still-probe`, e.g. `../z502-c103-m4-1c`, based on latest `main`)

## 1. Objective (First Real Still-Capture Test on Err-Free DX Live View)

`M3-3s` just proved that a host-formatted 4 GiB FAT32 virtual SD card is recognized by `nikon-z502-c103` on cold boot (8,205 block reads, shooting HUD displays remaining shots) while booting directly into Err-free DX `5600×3728` Live View!

Run a clean live still-capture integration test (`tests/m4_still_live_probe.py`) without modifying `qemu/`:
1. Prepare a fresh host-formatted 4 GiB FAT32 raw SD image (using `mkfs.vfat` / `mformat` or Python FAT32 formatter in `.local/runs/m4-1c/`) and a `5600×3728` 14-bit RGGB DX colorbars frame via `tools/make_dx_bayer.py`.
2. Boot `nikon-z502-c103` with `battery-standin=on`, DX Bayer attached, and the 4 GiB FAT32 SD image attached (`zf-sd-drive=sd0`).
3. Confirm Err-free DX Live View HUD (showing remaining shots count, no `[For]`).
4. Send a real shutter release sequence via QMP `mcu-keys`: `"half"` (hold 0.5s) → `"half+full"` (hold 0.5s) → `""` (release), then wait up to 15s (and repeat for up to 3 shots if shot 1 succeeds!).
5. Shut down QEMU cleanly (`quit`, exit 0), then run `tools/sd_export.py` and `tools/audit_media_c103.py` on the SD image!
6. Record in `docs/evidence/M4-1c-still-probe.md` (≤ 65 lines):
   - Did shutter release trigger capture-sync / D980 / JPEG / TENC / SDHCI block writes?
   - How many `.JPG` / `.NEF` files were written to `DCIM/` and did `tools/audit_media_c103.py` pass?
   - If shot 1 stalled or posted an error code, record the exact last QEMU log lines (`UNMODELLED`, `Z63_STOP`, `Z502_FRAME`, SDHCI writes, capture-sync edges) so we know the exact M4 blocker (if any).

## 2. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files, `.img` files, `.JPG`/`.NEF` captures, or screenshots.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tests/m4_still_live_probe.py
python tools/check_project.py
```

Commit `tests/m4_still_live_probe.py` and `docs/evidence/M4-1c-still-probe.md` on branch `m4/live-still-probe` and report commit hash, captured file counts, and exact observations.
