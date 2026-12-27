# Workpack M3-3n (DeepSeek) — 2 分钟单函数破案：`ex2295` `0x803bb65` (`code=10002 value=0x0`) 为何触发 `status=6`

> **原则**：**只用 1 个 Python 脚本一次性反汇编 `0x803ba00..0x803bd00`（以及它直接 `BL` 的 1–2 个读取引脚/寄存器的小 helper）**，严禁写多个 `pN.py` 刷回合！预计 **2–3 分钟**交卷。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3n`（分支 `m3/mcu-0x803bb65-root`，基于最新 `main`）。

## 1. 唯一现场铁证

`M3-3l` 实测抓到：
- `1.397882s`：整个 37 秒运行中 **MCU 原厂日志唯一命中 1 次**：`cpu4 mcu code=10002 value=0x0 from=0x803bb65`
- `1.950067s`：EX→EG 发出 `family=9, route=2, kind=1`，载荷 **`01 00 00 00 06 00 00 00`**（`status = 6` → EXPEED 报 `0x39` Err）。

## 2. 唯一要回答的问题

反汇编 `ex2295_010300.bi` 中 `0x803bb65` 所在函数，直接给出：
1. 跳到 `0x803bb65` 打印 `code=10002 value=0x0` 之前，**精确检查了哪几个引脚电平（port/pin/期望值）、定时器寄存器（TIMx）、或内存状态变量**？
2. 为什么在当前 QEMU 状态（`PC9=0, PC11=0`）下该检查失败并导致 `status = 6`？
3. 在 QEMU STM32 侧需要满足什么精确硬件条件（例如某个引脚电平、TIM 捕获/比较中断、或某个初始传感器状态），才能让 `0x803bb65` 不报错、MCU 报 `status = 0`？

## 3. 交付物（极简）

1. `docs/evidence/M3-3n-mcu-0x803bb65.md`（≤ 45 行）。
2. `.local/specs/M3-3n-mcu-0x803bb65-spec.md`（无敏感词纯规格表，供 ChatGPT 直接修复）。
3. `workpacks/M3-3n-deepseek-deliverable.md`（≤ 15 行回执）。

## 4. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/mcu-0x803bb65-root` 提交。
