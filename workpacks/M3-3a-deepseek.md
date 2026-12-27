# Workpack M3-3a (DeepSeek) — 单点静态核对：Z50II `ex2295_010300.bi` 快门电机与镜头供电 GPIO 引脚

> **原则**：极短、纯静态单点核对（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不展开其他问题**。
> **工作区**：独立 worktree `../z502-c103-m3-3a`（分支 `m3/shutter-lens-pins`，基于最新 `main`）。

## 1. 背景与唯一目标

M2-3 与 M3-3 暴露出两个共同根因：
- `nikon-z63-stm32.h:2812-2868` 的快门电机状态机硬编码检查 `PA11`（供电）、`TIM2 CH1/CH3`（`PA15`/`PB10`）、`PC6/PC7`（`TIM3 TI1/TI2` 位置传感器）；但 Z50II 的 `PA11` 是副拨盘 D2，导致每次开 Live View / 退菜单 / 格式化都触发快门超时 → Err。
- `nikon-z63-lens.h:182-192` 的镜头检测与供电硬编码检查 `PG0`（存在）与 `PB0`/`PA9`（供电输出）；M3-3 设 `G0=0` 后录到 8 次 `lens unpowered`。

仅在 `ex2295_010300.bi`（对照 `../zf-qemu/qemu/hw/arm/nikon-z63-stm32.h:2812-2925` 与 `nikon-z63-lens.h:180-195`）静态核对以下 5 项：

1. **快门电机供电使能输出引脚**（Z63 为 `PA11`）→ 给出 Z50II 准确 `(port, pin)` 及极性。
2. **快门电机驱动 PWM 定时器与通道**（Z63 为 `TIM2 CH1=PA15 / CH3=PB10`）→ 给出 Z50II 准确 TIM、通道、GPIO 及方向（正/反转）。
3. **快门位置传感器输入引脚与 4 态码表**（Z63 为 `PC6/PC7` `TIM3 TI1/TI2`、码表 `3,2,0,1` = HH/LH/LL/HL，初始态 2=LL）→ 给出 Z50II 准确引脚、TIM 捕获通道与 4 态码表（若与 Z63 相同请明确写「相同」）。
4. **镜头在位检测输入引脚**（Z63 为 `PG0` 低有效）→ 确认 Z50II 引脚与极性。
5. **镜头供电使能输出引脚**（Z63 为 `PB0` / `PA9` 高有效）→ 给出 Z50II 准确 `(port, pin)` 及极性（所有供电路径）。

## 2. 交付物（极简）

1. `docs/evidence/M3-3a-shutter-lens-pins.md`（≤ 50 行，列函数地址与对比表）。
2. `.local/specs/M3-3a-shutter-lens-spec.md`（无敏感词纯规格表，供 ChatGPT 10 分钟接入 QEMU）。
3. `workpacks/M3-3a-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m3/shutter-lens-pins` 提交。
