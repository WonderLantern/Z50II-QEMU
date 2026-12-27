# Workpack M3-3b (DeepSeek) — 5 分钟纯静态收尾：闭合 Z50II 快门电机最终引脚/码表与镜头供电脚

> **原则**：极短、纯静态收尾（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3b`（分支 `m3/shutter-lens-final`，基于最新 `main`）。

## 1. 唯一目标（基于 M3-3a 已定位锚点收口）

`M3-3a` 已在 `ex2295_010300.bi` 中找到快门状态结构 `0x2001b230` 及核心同源函数（`0x8033e18`、`0x8033490`、`0x8033514`、`0x80336ce`、`0x803c570`、`0x803c8b4`、`0x803be40`、`0x803b390`）。本轮仅需闭合剩余 3 个具体问题：

1. **快门供电使能二选一**：查 `0x803c570`（及其调用方）在驱动电机前拉高的是 `state+0x10 (PB11)` 还是 `state+0x14 (PC1)`（或两个都要），给出准确引脚与极性。
2. **快门位置传感器与 4 态码表**：查 `0x803be40` / `0x803b390` 实际读取的两个传感器引脚（确认是否为 `PC9`/`PC11` 或其他）、所配 STM32 定时器捕获通道（TIMx TI1/TI2），以及 4 态码表（对照 Z63 `0x8058670` 的 `3,2,0,1` 与初始态 `2`）。
3. **镜头检测与供电脚**：在 `ex2295_010300.bi` 中定位 Z63 `lenshw_detect_read (0x08035600)` 及镜头供电使能的同源函数，给出镜头在位检测脚（是否 `PG0` 低有效）与全部镜头供电使能输出脚（Z63 为 `PB0`/`PA9`）。

## 2. 交付物（极简）

1. `docs/evidence/M3-3b-shutter-lens-final.md`（≤ 50 行，给最终闭合对照表）。
2. `.local/specs/M3-3b-shutter-lens-final.md`（无敏感词纯规格表，供 ChatGPT 直接编码 `qemu/z502-shutter-lens.patch`）。
3. `workpacks/M3-3b-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/shutter-lens-final` 提交。
