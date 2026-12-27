# Workpack M3-3s (ChatGPT #2) — Close M3-3 Gate: Native 4 GiB SD Format (With `battery-standin=on`), DX Live View & Lens SIO 3 Check

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m3/sd-format-and-liveview`, e.g. `../z502-c103-m3-3s`, based on latest `main`)

## 1. Objective (Close M3 Milestone 100%)

In `M3-3r` (`c0a76d9`), `nikon-z502-c103` booted cleanly with `9/2/1 status=0`, rendered live DX `5600×3728` colorbars + 4 distinct DISP modes + `[For]` card indicator, and reached the native Setup menu **Format memory card → Yes (`8cd30decefa4`)**. Two items remain to close **M3-3**:

1. **Adapt `tests/m3_lens_sd_lv.py` to Err-Free DX Live View & Enable `battery-standin=on`**:
   - Update startup detection in `tests/m3_lens_sd_lv.py` to accept direct Err-free DX Live View + HUD (verify central DX colorbars + 4 distinct DISP states without waiting for old Err screen).
   - Enable `battery-standin=on` (100% / 8200 mV) during the native SD format test (Nikon bodies refuse to format memory cards when battery telemetry is absent/low!) and test `menu → Format memory card → Yes → OK` (with short 0.25s key presses as verified in `M3-3r`).
   - If the 4 GiB sparse raw SD image still receives 0 write blocks after `OK` with `battery-standin=on`, capture the SDHCI command trace around `OK` (CMD17/CMD24/CMD25/ACMD51/EXS) to pinpoint why the guest aborts or skips formatting (e.g. whether `sd-spec-version`/ACMD51/write-protect bit or `zf-sd-capability` needs a minimal fix in `qemu/z502-sd.patch` — if a minimal SD fix is needed and passes full regression, include it!).
   - Once formatting succeeds, verify the offline FAT32/exFAT volume structure (`tools/sd_export.py` or MBR/BPB check) AND verify clean reboot with the formatted 4 GiB SD card attached (no `[For]` error, reaches Live View HUD cleanly).
2. **Verify `lens=on` (`D5=0`) Behavior**:
   - Record exact `Z502_LENS_TRACE=1` observations in `docs/evidence/M3-3-liveview-sd.md` (note whether enabling `battery-standin=on` + Err-free boot causes the guest to clock SIO 3 lens frames).

## 2. Strict Boundaries

- Do **NOT** modify `tests/inputs_z502.py`, `tests/touch_eye_z502.py`, `tests/battery_z502.py`, `tests/m5_hud_z502.py`, `tests/webui_z502_e2e.py`, `tests/m2_menu_regression.py`, `docs/evidence/M2-3-menu-regression.md`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit `.local/` files, `.img` disk images, or screenshots.

## 3. Verification Commands

```powershell
wsl.exe --exec python3 tests/m3_lens_sd_lv.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```

Commit on branch `m3/sd-format-and-liveview` and report commit hash, file list, SD format offline volume check, reboot check, lens frame count, and real test outputs.
