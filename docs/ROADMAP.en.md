<p align="right"><b>English</b> | <a href="ROADMAP.md">简体中文</a></p>

# Nikon Z50II C1.03 QEMU Roadmap & Acceptance Gates

> **Single Source of Truth**: [project/roadmap.json](../project/roadmap.json). Use `python tools/dashboard.py` to view live progress bars or update task states.

---

## 1. Milestone Tiers & Current Completion

| Tier | Scope | Baseline Estimate | Current Status | Deliverable Value |
| :--- | :--- | :---: | :---: | :--- |
| **M0 – M2** | **Minimum Viable** (Bring-up + Real MCU + Display/Menu) | 7 – 12 days | ✅ **100%** | Offline verification of HUD, menu, and battery-display plugins |
| **M0 – M5** | **Full Core** (DX Live View + SD + HE NEF + C1.03 Plugin Testbed) | 17 – 27 days | ✅ **100%** | End-to-end QEMU validation of new C1.03 `.zplugin` packages (C15/C30 pre-capture, RAW/NEF, HUD) before real-camera testing |
| **M0 – M6** | **Full Desktop Experience** (WebUI + Smoke Suite + Optional Extensions) | 19 – 31 days | 🔄 **96.0%** (24/25) | Browser-based camera control, live view, SD export, and automated regressions |

---

## 2. Stage Goals & Strict Definition of Done (DoD)

### M0 · Repository Setup, Input Slicing & Clean Boot Skeleton — ✅ Done (6/6)
- **Scope**: Git guardrails & dashboard → C1.03 firmware fingerprint verification & read-only 128 MiB NOR slicing (`loader` + `snor_user`) → `zf-qemu` offline builder & minimal `nikon-z502-c103` board → 4×A53 RTOS + CPU3 Linux boot + `z63log-c103`.
- **DoD**:
  1. `python tools/verify_inputs.py --config .local/config.json` passes cleanly;
  2. WSL offline build of `qemu-system-aarch64` succeeds with zero unmodeled MMIO crashes;
  3. CPU3 Linux 4.14.313 boots from provisioned NAND and outputs serial console logs;
  4. `z63log-c103` captures native firmware logs.

### M1 · Real STM32F4 Body MCU Co-Simulation — ✅ Done (4/4)
- **Scope**: Static verification of `ex2295_010300.bi` EX↔EG GPIO/SPI/EXTI wiring (`mcu-wires`) → `-smp 4,maxcpus=5` co-simulation → Z50II PF 4×5 key matrix, mode dial 9-step ADC, dials, two-stage shutter, RTC/IMU.
- **DoD**:
  1. Zero `guest_writes` and zero fake MCU responders; EX and EG complete bidirectional 256-byte handshakes naturally;
  2. QMP key/dial/shutter inputs are consumed by stock tasks and transition the camera to shooting-ready state.

### M2 · Display Output (LCD / EVF), Menus & Touch — ✅ Done (3/3)
- **Scope**: 2D GFX, dual LCD/EVF scanout, FT5x rear touch, eye sensor, and NoC cross-window rendering.
- **DoD**:
  1. Clean Z50II shooting HUD rendered on both LCD and EVF;
  2. Full menu traversal and settings modification (`d3`/`d6`) via QMP keys and touch;
  3. 3/3 independent cold boots reproduce cleanly with zero NACKs or unmodeled stops.

### M3 · DX Live View & Virtual SD Storage — ✅ Done (3/3)
- **Scope**: Synthetic DX `5600×3728` 14-bit RGGB Bayer generator → live view frame loop → single-slot `nikon-zf-sd.h` (`0x17820000`/`0x17828200`) + FAT32 card → synthetic Z-mount lens (`lens=on`).
- **DoD**:
  1. Continuous live view with DX color bars and stock overlays (`DISP`/histogram) with lens attached;
  2. In-camera formatting of a 4 GiB virtual SD card succeeds and remounts cleanly after reboot.

### M4 · Still Capture Closure (JPG + HE NEF) — ✅ Done (3/3)
- **Scope**: Full shutter press → D980 single-frame DMA → JPEG + C++17 HE encoder (`0x152c`) → stock Writer to `DCIM/xxxNZ502/` → post-shot Live View recovery → offline export & independent 14-bit pixel decode.
- **DoD**:
  1. Stock flow captures 3 consecutive paired `DSC_*.JPG` + `DSC_*.NEF` files with clean Live View recovery after every shot;
  2. Offline export passes independent 14-bit pixel decoding (`5600×3728`) and MPF 3-member JPEG validation with zero errors.

### M5 · C1.03 Plugin Regression Testbed (C15/C30 Pre-Capture + Battery HUD) — ✅ Done (3/3)
- **Scope**: External patched EG loading (`--eg-patch` with validation), battery stand-in (`battery-standin=on`), stock C15/C30 HSFC internal-port pipeline (`0x150c0008=0xff00` → TENC → TDEC → `1510` → `15e2` + C30 bank 0/1 ping-pong), and V1.1 combo plugin end-to-end regression.
- **DoD**:
  1. Stock C15 (23 JPEGs) & C30 (45 JPEGs) pre-capture complete with restored `PRE` & DX HUD;
  2. Loaded with sealed C1.03 V1.1 combo plugin (`eg_v11.bi`), C15 `15+3` outputs **18 independently decodable 14-bit HE NEFs and 0 standalone JPGs**, and `cancel` / `early-full` / `wrap` run with zero leaks;
  3. v18 battery percentage HUD verified live on still LCD (`0x15`) and EVF (`0x16`).

### M6 (Optional) · Interactive WebUI & Extensions — 🔄 In Progress (2/3)
- **Scope**: Localhost WebUI (3 FPS stream, keys/touch/eye sensor/9-position mode dial, M4/M5 capture counters, DCIM JPG/NEF export) and automated smoke suite (`M6-1` & `M6-2` done); optional playback / video / PTP extensions tracked under `M6-3`.
- **DoD**: Full boot, menu, live view, still capture, and SD export operable from a local browser; smoke suite passes unattended.

---

## 3. Key Risk Mitigations

1. **Body key & pin differences (M1)**: Always extract EXTI/SPI/I2C tables statically from `ex2295_010300.bi` before configuring `mcu-wires`.
2. **Single-slot SD & NoC windows (M3/M5)**: Anchor on `nikon-zf-sd.h` and verify INTIDs, `0x17a00000` EXS card detect, and contiguous NoC group 12 mappings across the `0x8e0000000` 512 MiB boundary.
3. **DX sensor descriptors (M4/M5)**: Always supply the full 38.5 MiB camera `SNOR_USER` slice so readout tables and calibration indices match stock firmware expectations.
