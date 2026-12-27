# Workpack M3-3j (DeepSeek) — 5 分钟纯静态终极破案：在 `ex2295_010300.bi` 中找出把 `0x39` 写入 `family 9 kind 1` 的确凿条件

> **原则**：极短、纯静态反汇编 `ex2295_010300.bi`（仅 512 KB，预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m3-3j`（分支 `m3/mcu-0x39-source`，基于最新 `main`）。

## 1. 背景与唯一目标

对照 `z63-qemu` 补丁 `0004`（第 4478–4511 行）与 `M3-3h` 结论：
- `0x411458f8` 的 `byte==1`（`0x03030011`）和 `byte==3`（`0x03030021`）对应 **MCU SPI `family 9` 的 `kind 1` 与 `kind 3`**；
- 冷启动时，真实 STM32F4 固件 **`ex2295_010300.bi`** 自己发出了带着 **`0x39`** 的 `family 9 kind 1`（或将错误状态打包成 `0x39`），导致 EXPEED 记录冷启动 Err `0x39`，且 MCU 机制服务锁死不再响应退菜单时的 `family 9 kind 2`（不回 `kind 3` → 超时 `0x34`）。

请仅在 **`ex2295_010300.bi`** 中静态定位：
1. **构造并发送 `family 9 kind 1`（以及响应 `family 9 kind 2 → kind 3`）的 MCU 函数**；
2. **是什么精确条件导致 MCU 在冷启动时向该帧填入 `0x39`**（例如：某快门位置传感器 `PC9`/`PC11` 在初始化时被读成什么电平？还是某个 TIM 比较中断没来？还是某个机制/反光板/光圈/电源检测 GPIO 引脚电平不对？或是某个 ADC 通道值不对？）。
3. 给出能让 `ex2295_010300.bi` 在冷启动时报告 **`family 9 kind 1` 正常状态（0，非 `0x39`）** 且正常响应 `family 9 kind 2 → kind 3` 所需的**精确 QEMU STM32 引脚/外设条件**！

## 2. 交付物（极简）

1. `docs/evidence/M3-3j-mcu-0x39-source.md`（≤ 60 行，给出 MCU 函数地址与确凿条件）。
2. `.local/specs/M3-3j-mcu-0x39-spec.md`（无敏感词纯规格表，供 ChatGPT 10 分钟彻底摘掉 `0x39`/`0x34`）。
3. `workpacks/M3-3j-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/mcu-0x39-source` 提交。
