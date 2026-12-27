<p align="right"><b>English</b> | <a href="REUSE-MAP.md">简体中文</a></p>

# Cross-Repository Reuse Map (`z502-c103-qemu`)

> Core principle: **Reuse proven EXPEED 7 peripherals, offline builders, TCG plugins, and WebUI components from sibling open-source QEMU repositories (with proper attribution under GPL-2.0-or-later), and focus engineering effort strictly on Nikon Z50II C1.03 hardware differences.**

---

## 1. Reference Repositories

| Reference Repo | QEMU Base | Camera / Storage | Primary Value for Z50II C1.03 |
| :--- | :--- | :--- | :--- |
| `qemu-10.2.4` | `10.2.4` (`3e0bcba1ca7d`) | Upstream QEMU | Pinned offline build baseline |
| `zf-qemu` | `10.2.4` | Nikon Zf C3.01 / SD + microSD (`e673d38`) | **Primary base**: 45-line board subclassing, SD `0x17820000/0x17828200`, battery stand-in, offline `build.py`, Python launcher, and WebUI |
| `z63-qemu` | `10.2.4` | Nikon Z6III C2.00 / CFexpress + SD (`2587125`) | Patches `0058–0061` (MCU 50 MHz / TIM10 / M4 local reset, still admission race, post-shot live-view recovery, GFX op2 & DISP5 sentinel), real STM32F4 MCU, `z63log`/`z63watch`/`z63ftrace`, `nand_provision.py` |
| `RdWing/z8-qemu` | `11.1.1` | Nikon Z8 C3.11 / CFexpress (`d50b07d`) | Functional HE/HE★ NEF capture & audit scripts, `0x17a00000/0x17a00044` EXS card-detect trace, syscon semaphore regression, `nav_sequence.py` |
| `YCX81/z8-qemu` | `11.1.1` | Nikon Z8 hardware emulation | QMP/QTest/GDB socket buffering, register-poll coalescing, C11 build fixes |
| `zr-qemu` | `10.2.4` | Nikon ZR / CFexpress (`a188b37`) | Isomorphic `rom_base=0x40160000` capture chain, Wave5 codec & `make_cmos.py` |
| `z502-precapture-c103` | — | **Nikon Z50II C1.03 hardware** | C1.03 authoritative symbol dictionary and real-camera-verified V1.1 pre-capture + battery HUD plugin |

---

## 2. Subsystem Reuse Breakdown

### 2.1 Build System & Board Skeleton (M0)
- **Sources**: `zf-qemu/tools/build.py`, `nikon-zf.c`, `Kconfig`, `meson.build`.
- **Z50II C1.03 adaptation**: Offline export + patch application via `tools/build.py`; minimal `nikon-z502-c103` board subclass inheriting `nikon-z63` with Z50II firmware fingerprint and `mcu-wires`.

### 2.2 Flash (NOR / SNOR_USER / NAND) & CPU3 Linux (M0)
- **Sources**: `nikon-z63-nor.h`, `nikon-z63-nand.h`, `z63-tools/nand_provision.py`, `li_debug_console.py`.
- **Verified Z50II C1.03 128 MiB NOR layout**:
  - `0x00000000 .. 0x00160000` (`1,441,792` B): `loader`
  - `0x00160000 .. 0x04daf975` (`80,017,781` B): `eg2295_0103d0.bi`
  - `0x05980000 .. 0x08000000` (`40,370,176` B): full `SNOR_USER` calibration & settings area
- Extracted read-only into `.local/inputs/` via `tools/verify_inputs.py --extract-nor`.

### 2.3 Observability TCG Plugins (M0)
- **Sources**: `z63log.c`, `z63watch.c`, `z63ftrace.c`.
- **Z50II C1.03 adaptation**: Rebound to C1.03 EG/LI/EX native log entry points for non-intrusive tracing without GDB breakpoint stalls.

### 2.4 Real Body MCU Co-Simulation (M1)
- **Sources**: `nikon-z63-stm32.h`, `nikon-z63-mcu.h`, `nikon-z63-mcukeys.h`, `nikon-zf-matrix.h`, `nikon-z63-imu.h`, plus `z63-qemu` patch `0058` (50 MHz / TIM10 / local M4 reset).
- **Z50II C1.03 specifics**: Verified 6-wire EX↔EG GPIO/EXTI mapping (`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7`), dual SPI peer `1:0+4:1`, PF 4×5 key matrix, and 9-step ADC mode dial.

### 2.5 Display, 2D GFX, Eye Sensor & Touch (M2)
- **Sources**: `nikon-z63-gfx.h`, `nikon-z63-display.h`, `nikon-z63-scanout.h`, `nikon-z63-touch.h`, `nikon-zf-eye.h`, plus `z63-qemu` patch `0061` (GFX op2 + DISP5 sentinel).
- **Z50II C1.03 specifics**: Dual LCD (`720×480`) and EVF (`1024×768`) scanout outputs, FT5x `0x38` touch, no top LCD.

### 2.6 Single-Slot SD Storage (M3 & M5)
- **Sources**: `nikon-zf-sd.h`, `nikon-zf-sd-mode3.h`, `hw/sd/*`.
- **Z50II C1.03 specifics**: Single SDHCI slot (`0x17820000`, `INTID 132`), EXS `0x17a0000c` card detect, and 8-pair NoC group 12 window table with contiguous ascending `0x8c0000000` / `0x8e0000000` mapping for large HE NEF bursts.

### 2.7 DX Sensor, Synthetic Lens, HE Codec & HSFC Pipeline (M3–M5)
- **Sources**: `nikon-z63-sensorif.h`, `nikon-z9-d980.h`, `nikon-z63-tenc.h`, `nikon-z63-tdec.h`, `nikon-z9-jpeg.h`, `nikon-z63-lens.h`, plus `z63-qemu` patches `0059–0060`.
- **Z50II C1.03 specifics**: DX `5600×3728` 14-bit RGGB active area, C++17 HE encoder with 5-level `sig_bytes` fix (`w=5600`), PG0/PB11/PA9 lens pins, and C15/C30 HSFC internal-port (`0x150c0008=0xff00`) + C30 continuous bank 0/1 ping-pong model.

### 2.8 Plugin Testbed & WebUI (M5–M6)
- **Sources**: `nikon-zf-battery-standin.h`, `zf-qemu/zf_qemu/*`, and C1.03 V1.1 plugin release assets.
- **Z50II C1.03 specifics**: Automated 6-scenario V1.1 pre-capture runner, external 14-bit HE NEF pixel decoder bridge, and Z50II WebUI layout with 9-position mode dial and DCIM export.

---

## 3. Upstream Tracking

Run `python tools/sync_upstreams.py --fetch --online` to compare pinned baselines in [config/upstreams.json](../config/upstreams.json) against upstream repositories.

## 4. Explicit Do-Not-Reuse Blacklist

- **Never reuse** monolithic C1.02 board code (`nikon-z502-c102.c`).
- **Never reuse** fake L2 MCU responder switches or `guest_writes` injection chains.
- **Never reuse** fragmented partial NOR assembly scripts with unpopulated holes.
