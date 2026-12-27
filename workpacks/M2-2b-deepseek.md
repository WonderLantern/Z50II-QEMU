# Workpack M2-2b (DeepSeek) — 单点静态核对：C1.03 触摸屏与眼传感器/LCD-EVF 引脚

> **原则**：极度聚焦的**纯静态单点核对**（预计 3–5 分钟）。**不跑 QEMU、不改 QEMU 源码、不展开追踪其他问题**。
> **工作区**：独立 worktree `../z502-c103-m2-2b`（分支 `m2/touch-eye-spec`，基于 `main`）。

## 1. 唯一目标

仅对照 `../zf-qemu/qemu/hw/arm/nikon-z63-touch.h`、`../zf-qemu/qemu/hw/arm/nikon-zf-eye.h`、`../zf-qemu/qemu/hw/arm/nikon-zf-eye-i2c.h`，在 C1.03 `eg2295_0103d0.bi`（以及必要时 `ex2295_010300.bi`）中静态核对以下 3 组硬件接线是否与 Z6III / Zf 一致：

1. **后屏触摸控制器（TPIS 驱动）**：
   - I2C bank 与从机地址（Z63 为 `bank 0`, `slave 0x55`）
   - 中断引脚描述符（Z63 为 `resource 0x2d` → `port 3, bit 14, EXT_INT_14`）
   - 电源使能引脚描述符（Z63 为 `resource 0x8c` → `port 9, bit 15`）
   - 触控坐标范围（Z63 为 `1024×682`）
2. **眼传感器（Eye Sensor）**：
   - 确认 Z50II C1.03 使用的是 GPIO 数字信号（类似 Zf `GPIO44 port3/bit13 EXT_INT_13`）还是 I2C 接近传感器（类似 `nikon-zf-eye-i2c.h`），给出准确地址/bank/pin 描述符。
3. **翻转屏 / LCD-EVF 切换开关**（如有）：
   - 若在 EG pin 表 `0x4856bf8` 或 EX 开关表 `0x0804F630` 中能直接定位 LCD/EVF 或 monitor-mode / 翻转屏霍尔开关，一并列出；若 2 分钟内无法静态闭合则直接标注「待运行期确认」，**不要陷入深挖**。

## 2. 交付物（仅 2 个文件 + 1 个 `.local` 纯规格）

1. `docs/evidence/M2-2b-touch-eye.md`（≤ 60 行，列固件函数地址、pin 描述符与对比表）。
2. `.local/specs/M2-2-touch-eye-spec.md`（无敏感词纯规格表，供 ChatGPT 后续核对 `touch` 与 `eye` 接线）。
3. `workpacks/M2-2b-deepseek-deliverable.md`（≤ 25 行简短回执）。

## 3. 硬性止损与约束

- **禁止**启动 QEMU、编写运行期脚本或追踪开机错误码。
- **禁止**修改任何 `qemu/` 代码或 `project/roadmap.json`。
- **禁止**把任何固件字节、大段反汇编或 `.local/` 文件提交进 Git。
- 完成后运行 `python tools/check_project.py` 确认 PASS，并在分支 `m2/touch-eye-spec` 提交。
