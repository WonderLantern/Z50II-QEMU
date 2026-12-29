<p align="right"><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

# Nikon Z50II C1.03 QEMU (`z502-c103-qemu`)

A standalone, modular, clean-room **QEMU 10.2.4** emulation and firmware-plugin regression testbed for the **Nikon Z50II (firmware C1.03 / Ver.01.03.d0)**.

Built on modular EXPEED 7 reference foundations (`zf-qemu` / `z63-qemu` / `z8-qemu`), this repository co-simulates the real **STM32F4 body MCU (`ex2295_010300.bi`, `-smp 4,maxcpus=5`)** alongside a full **128 MiB camera NOR slice (`loader` + `SNOR_USER`)**, with **zero `guest_writes` and zero forged image bytes**.

## Current Status (Core Milestones M0–M5: 100%)

| Milestone | Status | Key Capabilities & Verified Acceptance |
| :--- | :---: | :--- |
| **M0 · Bring-Up & Skeleton** | ✅ 100% | Firmware/NOR integrity & read-only slicing, offline QEMU 10.2.4 build (`1997/1997`, `-Werror`), 4×A53 RTOS + Linux 4.14.313 BusyBox + NAND + `z63log-c103` cold boot |
| **M1 · Real Body MCU Co-Sim** | ✅ 100% | Real `ex2295_010300.bi` ↔ EXPEED bidirectional 256-byte frame handshake, PF 4×5 key matrix, dials, 9-position mode dial ADC, and two-stage shutter |
| **M2 · Display, Menu & Touch** | ✅ 100% | Dual LCD/EVF scanout, eye-sensor switching, FT5x rear touchscreen, full menu traversal, and 3× independent cold-boot regression |
| **M3 · DX Live View & SD Card** | ✅ 100% | Synthetic DX `5600×3728` 14-bit RGGB live view, synthetic Z-mount lens, single-slot SDHCI, and in-camera formatting of a 4 GiB FAT32 virtual SD card |
| **M4 · Still Capture (JPG + HE NEF)** | ✅ 100% | 3 consecutive stock MPF JPEGs (`5568×3712`) + 14-bit TicoRAW HE NEFs (`5600×3728`) written to SD, external independent pixel decode, and post-shot Live View recovery ([M4 evidence](docs/evidence/M4-final-3jpg-3he-nef.md)) |
| **M5 · C1.03 Plugin Testbed** | ✅ 100% | Stock C15 (23 JPEGs) & C30 (45 JPEGs) pre-release capture closure ([M5-2c](docs/evidence/M5-2c-hsfc-pipeline-pass.md), [M5-2d](docs/evidence/M5-2d-stock-c30-continuous-pass.md)); external C1.03 V1.1 combo plugin verified end-to-end with C15 `15+3` producing **18 NEF / 0 JPG**, zero-leak `cancel`/`early-full`/`wrap`, independent 14-bit HE pixel decode ([M5-3e](docs/evidence/M5-3e-v11-e2e-acceptance.md)), and v18 still LCD/EVF battery HUD ([M5-3c](docs/evidence/M5-3c-v18-four-mode-hud.md)) |
| **M6 · WebUI & Extensions** *(Optional)* | ✅ Polished | Interactive localhost WebUI (3 FPS live stream, Pause/Resume/Restart/PNG download, isolated session cleanup, body keys/touch/eye sensor/9-position mode dial, DCIM export) + Windows one-liner [`z502.ps1`](z502.ps1) |
| **M7 · 4K 10-bit H.265 Movie** *(New)* | ✅ Dual-Track Closed | Photo/video lever (`PF4×PF7`) + Wave5 `INTID 120` verified; native stock dual-track `3840×2160` `30000/1001` 10-bit HEVC + `soun` 48 kHz 2ch `DSC_*.MOV` (**216 frames / 7.207 s**, full decode pass, 0 faults) + Open Gate `engine1542` diagnosis ([M7 evidence](docs/evidence/M7-movie-h265.md), [Open Gate diag](docs/evidence/M7-opengate-diag.md)) |

See [CHANGELOG.md](CHANGELOG.md), [project/roadmap.json](project/roadmap.json), [docs/ROADMAP.en.md](docs/ROADMAP.en.md), and the offline dashboard [dashboard/index.html](dashboard/index.html) for full tracking.

---

## Quick Start

### 1. Project Progress Dashboard (CLI + Web)

```powershell
# Terminal progress bars across M0–M6
python tools/dashboard.py

# Interactive localhost Web dashboard
python tools/dashboard.py --serve --port 8770

# Or open the static HTML dashboard directly
start dashboard\index.html
```

### 2. Prepare Local Inputs (One-Time, Ignored in `.local/`)

Supply your own legally obtained Nikon Z50II C1.03 stock firmware files and a 128 MiB NOR backup from your own camera, then verify fingerprints and slice `loader` + `SNOR_USER` read-only into `.local/inputs/`:

```powershell
python tools/verify_inputs.py --config .local/config.json --extract-nor
```

### 3. Offline QEMU 10.2.4 Build in WSL

WSL (Ubuntu) requires Python 3.12+ (with `venv`), Git, GCC, Make, Meson, Ninja, `pkg-config`, and development packages for GLib, zlib, libfdt, pixman, libjpeg, x264, and x265. Building QEMU itself requires no camera firmware data:

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /path/to/subprojects --jobs 12
```

The builder exports pinned upstream QEMU `10.2.4` (`3e0bcba1ca7d`) and `zf-qemu` (`e673d38`), applies `qemu/z502-*.patch`, and publishes `qemu-system-aarch64`, `qemu-img`, and `libinsn.so` to `.local/build/`.

### 4. Core Self-Checks & Live Firmware Regressions

```powershell
# Host static, hygiene, and unit-test gates (Windows or WSL)
python tools/check_project.py
python tools/audit_m4_final_patches.py --repo . --strict
python tools/audit_release_readiness.py --repo . --strict

# Live WSL regressions (requires .local/build and .local/inputs)
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/m4_he_still.py --sd-seed <clean-4g-card.img> --nand-seed <nand.img>
wsl.exe --exec python3 tests/m5_stock_c15_live.py --sd-seed <clean-4g-card.img> --nand-seed <nand.img> --mode both

# V1.1 combo plugin 6-scenario RAW-only pre-capture runner (also supports --dry-run)
wsl.exe --exec python3 tests/m5_v11_precapture_live.py --mode C15 --scenario all --eg-patch .local/inputs/eg_v11.bi --sd-seed <clean-4g-card.img> --nand-seed <nand.img> --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels

# M7 native stock 4K 29.97p 10-bit H.265 movie recording & evidence check
wsl.exe --exec python3 -B tests/m7_movie_live.py --contact --stock-menu
wsl.exe --exec python3 tools/m7_evidence.py
```

### 5. Interactive Camera WebUI & Windows One-Liner (`z502.ps1`)

```powershell
# Recommended Windows one-liner (auto-configures WSL /tmp QMP socket & colorbars)
.\z502.ps1 webui
.\z502.ps1 verify
.\z502.ps1 movie

# Or invoke the Python launcher directly
python tools/webui.py --help
```

---

## Documentation

| English | 简体中文 | Description |
| :--- | :--- | :--- |
| [docs/USER-GUIDE.en.md](docs/USER-GUIDE.en.md) | [docs/USER-GUIDE.md](docs/USER-GUIDE.md) | End-to-end operator manual: build, WebUI, M4 capture audit, M5 plugin workflow |
| [docs/ROADMAP.en.md](docs/ROADMAP.en.md) | [docs/ROADMAP.md](docs/ROADMAP.md) | M0–M6 milestone goals, strict DoD criteria, and risk mitigations |
| [docs/REUSE-MAP.en.md](docs/REUSE-MAP.en.md) | [docs/REUSE-MAP.md](docs/REUSE-MAP.md) | Cross-repository reuse matrix (`zf-qemu`, `z63-qemu`, `z8-qemu`, `zr-qemu`) |
| [docs/LESSONS-FROM-C102.en.md](docs/LESSONS-FROM-C102.en.md) | [docs/LESSONS-FROM-C102.md](docs/LESSONS-FROM-C102.md) | Post-mortem of the 8 anti-patterns from early C1.02 emulation and C1.03 guards |
| [CHANGELOG.md](CHANGELOG.md) | [CHANGELOG.md](CHANGELOG.md) | Release & milestone changelog (including M7 4K 10-bit H.265 movie closure) |
| [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md) | [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md) | Plugin development standards: 64 KiB NOR alignment, SD assets, and QEMU loop |

## Repository Layout

| Path | Responsibility |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | Engineering hard rules (8 invariants) and standard Git / DoD workflow |
| [qemu/](qemu/) | Modular `nikon-z502-c103` patches and board headers for QEMU 10.2.4 |
| [tools/](tools/) | Offline builder, input/NOR verifier, 14-bit HE NEF & media auditors, M5 plugin regression toolchain, dashboard, and release-readiness checks |
| [tests/](tests/) | Offline unit tests, WSL M0–M5 integration suites, V1.1 6-scenario live runner, and WebUI contract tests |
| [z502_webui/](z502_webui/) | Localhost browser camera console and DCIM SD export server |
| [docs/evidence/](docs/evidence/) | Verification reports across M0–M6 |
| [config/](config/) | Pinned C1.03 firmware fingerprints and upstream reference baselines |
| [project/roadmap.json](project/roadmap.json) | Single source of truth (SSOT) for project progress |
| [dashboard/index.html](dashboard/index.html) | Auto-generated offline visual dashboard |
| `.local/` | **Git-ignored** workspace for local firmware inputs, QEMU build artifacts, SD/NAND seeds, and run logs |

---

## Acknowledgments

This project builds on and gratefully acknowledges:

- **QEMU** (`10.2.4`) and **WonderLantern / `zf-qemu`, `z63-qemu`, `z8-qemu`** for modular EXPEED 7 board and peripheral emulation foundations.
- The **Nikon Z open-source community** for public research on EXPEED 7 firmware architecture, TicoRAW HE encoding/decoding, and camera plugin tooling.

## License & Disclaimer

- Source code, patches, and scripts in this repository are licensed under the **[GNU General Public License v2.0 or later (GPL-2.0-or-later)](LICENSE)**.
- This repository contains **zero** Nikon firmware images, decrypted binaries, 128 MiB NOR backups, encryption keys, camera-captured `.NEF`/`.JPG` files, or private host paths.
- This is an unofficial, independent research project and is **not** affiliated with, endorsed by, or sponsored by Nikon Corporation. "Nikon" and "Z50II" are trademarks of Nikon Corporation.
