# Open-Source QEMU 10.2.4 Device/Tooling Engineering Task

> **Context & License**: This is an open-source, clean-room hardware emulation and testing engineering task built on official **QEMU 10.2.4** (GPL-2.0-or-later) and public open-source ARM/STM32 emulation patterns. No proprietary binaries, keys, decryption, or physical hardware modification are involved. All inputs are user-supplied locally and verified purely by file size/checksum or synthetic test fixtures.
>
> **Engineering Style**: Write clean, modular, warning-free C/Python code following QEMU 10.2.4 conventions, include automated unit tests, and keep changes minimal and well-structured.

## Task Metadata
- **Task ID**: `M4-1` (Milestone `M4`: 普通单张/连拍拍照闭环（JPG + HE NEF）)
- **Assigned Worker**: `ChatGPT` (Clean-Room QEMU / Tooling Track)
- **Generated**: 2026-12-23
- **Current Status**: `in_progress`

## Objective
打通快门全按采集提交与 JPEG 拍照落盘（DCIM/xxxNZ502/DSC_xxxx.JPG）

## Technical Notes & Scope
已派发 ChatGPT：移植上游 z63-qemu 补丁 0059/0060（拍照准入竞态与拍后实时取景恢复）

## Milestone Definition of Done (DoD)
纯原厂流程连续拍摄 3 张 JPG 及 3 张普通 HE NEF 落盘至虚拟 SD 卡；停机导出后独立解码器完整解出 5600x3728 14-bit 像素与预览，零误差且拍后正常回取景。

## Reference Open-Source Codebases (GPL-2.0-or-later, Local)
- Official QEMU 10.2.4 tree (`../qemu-10.2.4`)
- Modular EXPEED 7 open-source references (`../zf-qemu`, `../z63-qemu`, `../z8-qemu`)
- See `docs/REUSE-MAP.md` and `config/upstreams.json` for exact reusable headers/patches.

## Additional Specification
Clean-Room Open-Source QEMU 10.2.4 (GPL-2.0-or-later) Task (Parallel Track — zero overlap with M1-4 / M3-1b):
Please work in an isolated git worktree/branch (e.g. ../z502-c103-m4-1, branch m4/still-patches-0059-0060).

Objectives:
1. Port the two open-source upstream patches cleanly into our modular qemu/ tree (wired in tools/build.py, matching our existing qemu/mcu-0058.patch and qemu/gfx-0061.patch pattern):
   - ../z63-qemu/patches/0059-Z-6III-still-capture-admission-race.patch
   - ../z63-qemu/patches/0060-Z-6III-still-live-view-recovery.patch
   (Combine as qemu/still-0059-0060.patch or two separate patch files in tools/build.py.)
2. Add focused unit/contract checks verifying the patches apply cleanly against the pinned zf-qemu + QEMU 10.2.4 tree without regressing nikon-z63/nikon-zf/nikon-z502-c103.
3. Rebuild in WSL (tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12) and run smoke_z502.py, handshake_z502.py, reset_z502.py, sd_z502.py, and python tools/check_project.py.
4. Keep M4-1 status as in_progress (full JPG/HE capture acceptance will follow once M1-4 clears the boot Err screen and M3-1b wires DX sensor geometry).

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
