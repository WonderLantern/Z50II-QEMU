# Workpack M3-3v (DeepSeek) — 5 分钟单脚本批量静态核对：Z50II 模式拨盘 `M` 档 ADC 值 + `ex2295` `9/1/2` 状态机

> **原则**：**只用 1–2 个批量 Python 脚本一次性查完，严禁写几十个 `pN.py` 刷回合！**（预计 4–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3v`（分支 `m3/mode-dial-and-fam9`，基于最新 `main`）。

## 1. 两个精确静态问题

1. **Z50II 模式拨盘 9 段 ADC 阶梯（`0x0803E668`）与 `M / A / S / P / AUTO` 对应表**：
   - `M1-3` 已定位 `ex2295` 模式拨盘 ADC 阶梯 `0x0803E668`（9 段输出 code `0..10`），但未标定哪一个 code 对应 **`M` 档（手动曝光，允许无镜头释放快门）**。
   - 请对照 `eg2295_0103d0.bi`（或 `ex2295` + `../zf-qemu/qemu/hw/arm/nikon-z63-mcukeys.h` 的模式拨盘表），给出 Z50II 模式拨盘 **code `0..10` 各自对应的挡位名称（重点标出 `M`、`A`、`S`、`P`、`AUTO`）以及对应的 STM32 ADC 通道号与推荐 ADC 原始值**！
2. **`ex2295` 收到 `family=9, route=1, kind=2` 的状态机入口**：
   - 已知 `0x08033f86` 附近构造 `family=9` 帧、`0x08031e74` 为 RX 回调。请用 1 个批量脚本定位处理 `family=9 kind=2` 的 MCU 分发函数，列出它在什么状态下会回复 `9/1/3`、什么状态下会丢弃或等待（为 `M3-3u` 实测分叉 PC 做对照）。

## 2. 交付物（极简）

1. `docs/evidence/M3-3v-mode-dial-and-fam9.md`（≤ 55 行）。
2. `.local/specs/M3-3v-mode-dial-spec.md`（无敏感词纯规格表）。
3. `workpacks/M3-3v-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/mode-dial-and-fam9` 提交。
