<p align="right"><b>English</b> | <a href="USER-GUIDE.md">简体中文</a></p>

# Nikon Z50II C1.03 QEMU User Guide

This guide covers the complete `z502-c103-qemu` workflow: environment preparation, offline QEMU 10.2.4 build, one-command launch, localhost WebUI, smoke testing, M4 still-capture auditing, and M5 firmware-plugin regression testing. All private firmware binaries, NOR slices, runtime logs, and exported reports remain inside the Git-ignored `.local/` directory.

## 1. Environment Setup & Input Verification

1. Copy `config/local.example.json` to `.local/config.json` and fill in the local paths to your own C1.03 firmware files and 128 MiB NOR dump. Pinned SHA-256 fingerprints and NOR partition offsets live in `config/firmware-c103.json`.
2. Verify local inputs and slice `loader` + `snor_user` read-only (one-time setup):

```powershell
python tools/verify_inputs.py --config .local/config.json --extract-nor
```

3. Build QEMU 10.2.4 offline inside WSL (no camera data required; online downloads are disabled; pass `--subprojects <path>` if local wrap subprojects live elsewhere):

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --jobs 12
```

After passing version and machine checks, the builder publishes `qemu-system-aarch64`, `qemu-img`, and `libinsn.so` into `.local/build/`.

## 2. One-Command Launch & Localhost WebUI

`tools/launch_z502.py` orchestrates QEMU arguments, read-only NAND seed copies, sparse virtual SD cards, synthetic DX Bayer frames, and the localhost WebUI (bound to `127.0.0.1` by default).

```powershell
# Preview the complete launch plan as JSON without starting QEMU
python tools/launch_z502.py --config .local/config.json --lens --battery-standin --dx-pattern colorbars --webui --dry-run

# Launch in WSL with linked WebUI (default http://127.0.0.1:8765/)
wsl.exe --exec python3 tools/launch_z502.py --config .local/config.json --lens --battery-standin --dx-pattern colorbars --sd-size-gb 4 --webui --webui-port 8765

# Launch directly into a chosen mode dial position with an offline .zplugin patch
wsl.exe --exec python3 tools/launch_z502.py --config .local/config.json --lens --battery-standin --mode M --zplugin .local/plugin.zplugin.json --dx-pattern colorbars --webui
```

Key options:

- `--mode <P|S|A|M|U1|U2|U3|SCN|AUTO>`: selects one of the 9 Z50II mode-dial presets (case-insensitive) or a raw 12-bit ADC value (`0..4095`), mapped to `mcu-mode-adc=<val>`.
- `--zplugin <path>`: accepts a `.zplugin.json` or SAPLUGIN v6 `.zplugin` package and synthesizes a temporary patched EG image inside the run directory without modifying the stock seed (mutually exclusive with `--eg-override`).
- `--eg-override <path>`: mounts an external patched C1.03 EG image (pre-checked via `tools/eg_patch_check.py`).
- `--sd-image <path>` / `--no-sd`: mounts an existing FAT32/qcow2 card image or disables SD.
- `--no-nand` / `--nand-seed <path>`: disables NAND or copies a read-only NAND seed into `.local/runs/`.

To run or preview the WebUI standalone:

```powershell
# Offline dry-run preview (no QEMU required)
python tools/webui.py --dry-run --port 8765

# Attach to a running QEMU QMP socket
wsl.exe --exec python3 tools/webui.py --qmp-socket .local/qmp.sock --sd-image .local/sd.img --port 8765
```

`z502_webui` provides 3 FPS live LCD/EVF streaming, body keys, rear touch, eye sensor, a 9-position mode dial (`POST /api/mode`), live capture stats (`d980_frames`, `he_jobs`, `he_acks`, `jpeg_jobs`), and safe single-file DCIM JPG/NEF downloads.

## 3. Dashboard, Audits & Smoke Suites

`project/roadmap.json` is the single source of truth for progress. Use `tools/dashboard.py`, `tools/check_project.py`, and `tools/run_smoke_suite.py`:

```powershell
# CLI progress bars / interactive Web dashboard / update task status
python tools/dashboard.py
python tools/dashboard.py --serve --port 8770
python tools/dashboard.py set M6-3 done

# Full host integrity check (schema + privacy/binary guard + unit tests)
python tools/check_project.py

# List and run smoke test suites (reports saved under .local/reports/)
python tools/run_smoke_suite.py --list
python tools/run_smoke_suite.py --host-only
python tools/run_smoke_suite.py --wsl-quick
python tools/run_smoke_suite.py --wsl-full
python tools/run_smoke_suite.py --tag m4
```

### 3.1 Read-Only Worktree Audit

```powershell
python tools/worktree_audit.py --base-ref main --keep-pattern "*wip*" --json-out .local/reports/worktree-audit.json --md-out .local/reports/worktree-audit.md --emit-ps1 .local/reports/prune-worktrees.ps1
```

## 4. M4 Still-Capture & Offline SD Media Audit

### 4.1 Generate & Verify DX Bayer Fixtures

```powershell
python tools/make_dx_bayer.py --output .local/dx_bars.raw --pattern bars --nz9raw1 --frame-id 1
python tools/make_dx_bayer.py --verify .local/dx_bars.raw
```

### 4.2 End-to-End Capture Runner (`jpg3` / `nef3` / `combo3x3`)

```powershell
# Offline dry-run with mock QMP and synthetic FAT32 image
python tools/m4_capture_runner.py --scenario combo3x3 --dry-run --json-out .local/reports/m4-dryrun.json

# Live QEMU run
wsl.exe --exec python3 tools/m4_capture_runner.py --scenario nef3 --qmp-socket .local/qmp.sock --sd-image .local/sd.img --json-out .local/reports/m4-nef3.json
```

### 4.3 Post-Shutdown Export & Independent Pixel Audit

Always wait for QEMU to exit cleanly before reading the virtual SD image:

```powershell
python tools/sd_export.py .local/sd.img --list
python tools/sd_export.py .local/sd.img --output .local/exports/run1
python tools/audit_media_c103.py .local/exports/run1 --min-jpg 3 --min-nef 3 --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels --json-out .local/reports/m4-audit.json
```

## 5. M5 C1.03 Plugin Regression Workflow

### 5.1 Offline Patch Synthesis & Verification

```powershell
python tools/zplugin_to_patchmap.py --input .local/plugin.zplugin --base .local/eg_stock.bin --output .local/patch_map.json --summary
python tools/apply_patch_map.py --base .local/eg_stock.bin --patch-map .local/patch_map.json --output .local/eg_patched.bin --check-eg-config config/firmware-c103.json --json-out .local/reports/patch-apply.json
python tools/eg_patch_check.py --eg-patch .local/eg_patched.bin
```

### 5.2 HUD Audit, Live Pre-Capture & Full Release Gate

```powershell
# 1. HUD battery ROI diff audit
python tools/m5_hud_audit.py --stock .local/hud_stock.ppm --patched .local/hud_patched.ppm --modes-json .local/hud_modes.json --json-out .local/reports/m5-hud.json

# 2. Pre-capture scenario audit (1+1 / 3+1 / 15+3 / cancel / early-full / wrap)
python tools/m5_plugin_audit.py --input .local/sd.img --scenario 15+3 --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels --json-out .local/reports/m5-precap.json --md-out .local/reports/m5-precap.md

# 3. Live 6-scenario V1.1 pre-capture runner in WSL
wsl.exe --exec python3 tests/m5_v11_precapture_live.py --mode C15 --scenario all --eg-patch .local/inputs/eg_v11.bi --sd-seed <clean-4g-card.img> --nand-seed <nand.img> --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels

# 4. Offline full-verify gate and regression matrix
python tools/m5_regression_runner.py --dry-run --json-out .local/reports/m5-gate.json --md-out .local/reports/m5-gate.md
```

## 6. Engineering & Safety Rules (8 Invariants)

1. **No monolithic board file**: keep peripherals modular under `qemu/hw/arm/nikon-*.h` and the board file concise.
2. **Real STM32F4 MCU only**: always co-simulate `-smp 4,maxcpus=5` with `ex2295_010300.bi`; never fake MCU frames.
3. **Zero `guest_writes` or silent stubs**: unknown MMIO stops and reports PC; never fake acceptance states.
4. **Prefer TCG plugins over heavy GDB breakpoints**: use lightweight plugins such as `z63log-c103` for tracing.
5. **No long-lived fork drift**: develop in isolated branches/worktrees and merge cleanly into `main` after passing `tools/check_project.py`.
6. **Zero private data or binaries in Git**: keep firmware, NOR, SD/NAND images, keys, and logs strictly in `.local/`.
7. **Single progress source**: update progress only via `project/roadmap.json` and `tools/dashboard.py`.
8. **Simulation only**: never flash real camera hardware or write NOR/NAND from host tooling in this repository.
