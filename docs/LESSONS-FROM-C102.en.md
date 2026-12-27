<p align="right"><b>English</b> | <a href="LESSONS-FROM-C102.md">简体中文</a></p>

# Eight Lessons from Early C1.02 Emulation & C1.03 Guardrails

> This post-mortem captures why the earlier `z502-c102-qemu` effort stalled after 38 days at 20% formal acceptance, and defines the mandatory engineering guardrails enforced throughout `z502-c103-qemu`.

---

## Lesson 1: Hand-Written Fake MCU Protocols Are a Bottomless Pit → Co-Simulate the Real STM32F4 MCU

- **C1.02 failure**: Instead of running the real body MCU firmware (`ex2295_*.bi`), diagnostic switches guessed 256-byte EX↔EG frames and poked `GuiMsEv1` state words by hand. After 76 runs, `GuiMsEv1` still never entered shooting dispatch (`arming=0`, `frame-submit=0`).
- **C1.03 rule**: Co-simulate the real Cortex-M4 `ex2295_010300.bi` via `-smp 4,maxcpus=5` using `nikon-z63-stm32.h` + `nikon-z63-mcu.h`. Fake MCU responders are strictly forbidden.

## Lesson 2: Monolithic 14.5k-Line File & Divergent Trees → Modular Headers & Unified `main`

- **C1.02 failure**: All peripherals, DMA, NAND, GPIO, SPI, and debug hooks accumulated into a single 14,528-line `nikon-z502-c102.c` across diverged local trees, making merges and reviews intractable.
- **C1.03 rule**: Follow the `zf-qemu` modular layout (`qemu/hw/arm/nikon-*.h` + concise board file), develop in short-lived Git worktrees/branches, and merge verified changes promptly into `main`.

## Lesson 3: Heavy GDB Breakpoint Storms Distort Timing → Use Lightweight TCG Plugins

- **C1.02 failure**: Attaching dozens of GDB breakpoints caused 180-second timeouts, 1.12 GB logs, and RTOS timer/interrupt distortion.
- **C1.03 rule**: Port lightweight TCG plugins (`z63log-c103`, read-only MMIO probes) from M0 onward for non-intrusive firmware tracing; reserve GDB for rare pinpoint checks.

## Lesson 4: Never Jump Ahead of the Natural Boot Dependency Chain

- **C1.02 failure**: Attempting to force shutter capture before CPU3 Linux, display scanout, and menus were operational left upstream state machines (`appc`/`GuiMsEv1`) missing entire layers.
- **C1.03 rule**: Progress strictly in dependency order: `M0 Boot (RTOS+Linux) → M1 Real MCU → M2 Display & Menu → M3 DX Live View & SD → M4 Still JPG/HE NEF → M5 Plugin Testbed`.

## Lesson 5: Partial NOR Fragments Cause Endless Calibration Guesswork → Slice a Complete 128 MiB NOR

- **C1.02 failure**: Assembling partial NOR reads left 9 holes and lacked a full `SNOR_USER` calibration region, forcing synthetic memory seeds.
- **C1.03 rule**: Slice verified `loader` (`0x160000` B) and full `SNOR_USER` (`0x2680000` B) read-only from a complete 128 MiB camera NOR backup via `tools/verify_inputs.py --extract-nor` into `.local/inputs/`.

## Lesson 6: Diagnostic Switches & `guest_writes` Create Illusory Progress → Fail-Stop on Unknown MMIO

- **C1.02 failure**: Stacking 30+ `--*-diagnostic` flags and `guest_writes` inflated claimed progress while formal acceptance remained stuck.
- **C1.03 rule**: Unknown MMIO accesses halt and print the guest PC. Zero `guest_writes` are allowed for acceptance; any functional stand-in (synthetic lens, battery) must be explicitly declared and firmware-anchored.

## Lesson 7: Duplicated Hand-Edited Progress Docs Drift → Single Source of Truth + Automated Dashboard

- **C1.02 failure**: Maintaining conflicting percentages across multiple hand-edited status/handoff files burned time and context.
- **C1.03 rule**: `project/roadmap.json` is the sole progress source, updated via `tools/dashboard.py` to regenerate `dashboard/index.html`.

## Lesson 8: Reuse Proven Sibling SD Controller Models Instead of Re-Deriving `0x17820000`

- **C1.02 failure**: Weeks were spent debating whether `0x17820000` was SDHCI or UHS-II while shipping zero SD code.
- **C1.03 rule**: Adapt `nikon-zf-sd.h` directly for Z50II's single SD slot, verifying INTIDs, EXS card detect, and NoC group 12 mappings against C1.03 firmware.
