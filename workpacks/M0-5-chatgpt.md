# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.

## Task Metadata
- **Task ID**: `M0-5` (Milestone `M0`: 前期准备、建仓与纯净启动骨架)
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: 2026-12-23
- **Current Status**: `todo`

## Objective
移植 zf-qemu/tools/build.py 与最小模块化 nikon-z502-c103 板级并完成 WSL 构建

## Technical Notes & Scope
基于本地 qemu-10.2.4，禁止拷贝 C1.02 单文件

## Milestone Definition of Done (DoD)
固件/NOR 校验切分工具通过；WSL 一键构建 nikon-z502-c103；4 核 RTOS+Linux 无未建模停机启动；z63log 可输出原厂日志。

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.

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
