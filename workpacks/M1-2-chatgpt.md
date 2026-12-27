# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.

## Task Metadata
- **Task ID**: `M1-2` (Milestone `M1`: 真实 STM32F4 机身 MCU 联仿)
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: 2026-12-23
- **Current Status**: `in_progress`

## Objective
挂接 STM32F4 (-smp 4,maxcpus=5) 并跑通 EX↔EG 开机双向 256B 帧握手

## Technical Notes & Scope
已派发 ChatGPT：合入 z63-qemu 补丁 0058 (50MHz/TIM10/M4局部复位) 并接入已实证的 4 条核心握手线

## Milestone Definition of Done (DoD)
不依赖任何 guest_writes 或伪应答，ex2295_010300.bi 与 EXPEED 完成双向 256B 帧握手；QMP 按键/拨盘/模式盘/快门两段触点被原厂固件正确消费。

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.

## Additional Specification
Upstream Patch & Verified Wiring Specification (Pure Open-Source QEMU 10.2.4 GPL-2.0):
1. Port the open-source patch ../z63-qemu/patches/0058-Z-6III-body-MCU-50MHz-tim10-and-local-reset.patch cleanly onto our modular qemu/ tree (nikon-z63-stm32.h, nikon-z63.c, nikon-z63-z9lab.c, hw/timer/stm32f2xx_timer.c). Preserve the 50 MHz MCU clock, 1 ms TIM10 throttle, and M4-local SYSRESETREQ isolation.
2. In qemu/hw/arm/nikon-z502-c103.c, wire ONLY the 4 statically verified GPIO handshake links from .local/specs/M1-1-spec.md:
   mcu-wires = B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7
   Leave capture-sync lines and mcu-spi-peer overridable via machine properties (do not hardcode unverified assumptions).
3. Rebuild in WSL using tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12, run tests/smoke_z502.py --count and python tools/check_project.py, and verify zero compiler warnings and clean QMP/TCG execution.
4. Keep changes on a dedicated feature branch (e.g. m1/mcu-patch0058-wires) or ready-to-apply patch so it does not conflict with parallel M0-6 work.

## Mandatory Engineering Constraints
- **G1 (拒绝单文件大泥球)**: 严格按 zf-qemu / z63-qemu 拆分 qemu/hw/arm/nikon-z502-*.h，板级文件 <200 行
- **G2 (真 STM32F4 MCU 联仿)**: 直接挂载 ex2295_010300.bi (-smp 4,maxcpus=5) 跑真实 Cortex-M4 固件
- **G3 (TCG 插件日志替代 GDB 断点海)**: 优先移植 z63log / z63watch / z63ftrace 直接采集原厂日志与调用栈
- **G4 (未知 MMIO 零猜测停机)**: 未建模 MMIO 一律停机打印 PC；所有 DECLARED 替身必须标注固件地址依据
- **G5 (完整 128 MiB NOR 与真实 SNOR_USER)**: 直接从真机 nor-full-before.bin 只读切分完整 loader 与 0x2680000B SNOR_USER 到 .local/
- **G6 (单一数据源进度与零私密入库)**: project/roadmap.json 为唯一进度源；check_project.py 强制拦截二进制泄密与漂移

## Before Guessing: GitHub-First Rule
If you hit any QEMU 10.2.4 API mismatch, device-model timing issue, or peripheral quirk, stop and list the exact symbol/error so the coordinator can run `python tools/github_search.py` against upstream QEMU and reference repos before guessing.

## Required Deliverables (Return to Coordinator)
1. Exact list of created/modified files (or unified `git diff`).
2. Short design summary (<=10 lines), explicitly marking any synthetic/placeholder behavior.
3. Reproducible build/test commands and their actual outputs.
4. Any open blockers or questions for coordinator review.
