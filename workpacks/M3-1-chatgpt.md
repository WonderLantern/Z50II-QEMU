# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.

## Task Metadata
- **Task ID**: `M3-1` (Milestone `M3`: DX 实时取景（Live View）与虚拟 SD 存储)
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: 2026-12-23
- **Current Status**: `in_progress`

## Objective
移植合成 DX (5600x3728 14-bit RGGB) Bayer 生成器与实时取景帧完成链

## Technical Notes & Scope
已派发 ChatGPT：实现纯开源 DX 5600x3728 14-bit RGGB Bayer 生成器与传感器几何适配单测

## Milestone Definition of Done (DoD)
5600x3728 合成 Bayer 实时取景持续刷新（含 DISP/直方图）；合成 Z 镜头挂载正常；原厂菜单格式化 4 GiB 虚拟 SD 卡成功且重启可识别。

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.

## Additional Specification
Clean-Room Open-Source QEMU 10.2.4 (GPL-2.0-or-later) Task (Parallel Track — zero overlap with M1-4 / M3-2):
Please work in an isolated git worktree/branch (e.g. ../z502-c103-m3-1, branch m3/dx-bayer-generator) and do NOT modify MCU/SD files.

Objectives:
1. Reference open-source ../zf-qemu/zf_qemu/media.py, ../z63-qemu/z63-tools/make_raw.py, and ../z8-qemu/tools/make_cmos.py (GPL-2.0-or-later).
2. Implement tools/make_dx_bayer.py (Python 3 stdlib only, Pillow optional for custom PNG/JPG import):
   - Generates deterministic DX 5600x3728 14-bit little-endian RGGB Bayer frames (color bars, checkerboard, and optional frame-ID watermark pattern);
   - Supports raw 16-bit LE output and optional NZ9RAW1 header framing;
   - Includes a fast self-verify mode checking exact byte length (5600 * 3728 * 2 = 41,753,600 bytes) and 14-bit value range [0, 16383].
3. Audit open-source sensor/capture headers in ../zf-qemu/qemu/hw/arm/ (nikon-z9-d980.h, nikon-z63-sensorif.h, nikon-z63-z9lab.c) to document and prepare a clean, modular DX 5600x3728 geometry profile header (qemu/hw/arm/nikon-z502-sensor-geometry.h) without breaking existing Z63/Zf 6048x4032 defaults.
4. Add unit tests in tests/test_dx_bayer.py (fast synthetic tests, <2s) and verify python tools/check_project.py passes 100%.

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
