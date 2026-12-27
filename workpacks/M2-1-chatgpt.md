# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.

## Task Metadata
- **Task ID**: `M2-1` (Milestone `M2`: 显示输出（LCD/EVF）、菜单交互与触控)
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: 2026-12-23
- **Current Status**: `in_progress`

## Objective
移植 2D 图形引擎、NoC 跨窗与 scanout 管线，适配 Z50II 面板几何

## Technical Notes & Scope
已派发 ChatGPT：合入 z63-qemu 补丁 0061 (GFX op2/第5 DISP) + 设 6 线/1:0+4:1 默认值 + scanout 截图验证

## Milestone Definition of Done (DoD)
冷启动稳定渲染原厂取景 HUD；MENU 全部标签页可完整遍历并修改设置；触控与 EVF/LCD 切换正常；三次独立冷启动 100% 复现。

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.

## Additional Specification
Clean-Room Open-Source QEMU 10.2.4 (GPL-2.0-or-later) Task:
1. Port the open-source patch ../z63-qemu/patches/0061-Z-6III-render-GFX-op-2-upright-and-disp5-sentinel.patch cleanly into our modular qemu/ tree (as qemu/gfx-0061.patch wired in tools/build.py, matching our existing qemu/mcu-0058.patch pattern).
2. In qemu/hw/arm/nikon-z502-c103.c, update the default verified wiring properties (all 6 GPIO handshake/capture-sync wires and dual SPI pairing are now runtime-verified in M0-6/M1-2):
   - mcu-wires = B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7
   - mcu-spi-peer = 1:0+4:1
   Keep both properties overridable from the command line.
3. Rebuild in WSL using tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12, run existing tests (smoke_z502.py, handshake_z502.py, reset_z502.py, check_project.py), and run a bounded cold-boot with scanout-dump=.local/runs/m2-1/frame.ppm to inspect whether display/GFX scanout renders or hits any Z50II-specific unmodeled display MMIO (strictly fail-stop on unknown MMIO, zero guesses).
4. Work on a dedicated branch/worktree (e.g. m2/gfx-0061-scanout) so it does not collide with parallel M1-3 work.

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
