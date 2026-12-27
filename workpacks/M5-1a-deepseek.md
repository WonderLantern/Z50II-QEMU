# Workpack M5-1a (DeepSeek) — 单点静态核对：C1.03 电池数据源与 v18 四模电量 HUD 对接规格

> **原则**：极短、纯静态单点核对（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不展开其他模块**。
> **工作区**：独立 worktree `../z502-c103-m5-1a`（分支 `m5/battery-spec`，基于最新 `main`）。

## 1. 唯一目标

对照 `../zf-qemu/qemu/hw/arm/nikon-zf-battery-standin.h` 以及 `../z502-c102-qemu/plugins/z502-precapture-c103/` 中真机已验收的 v18 电量 HUD 符号/文档，在 C1.03 `eg2295_0103d0.bi` 与 `ex2295_010300.bi` 中静态核对：

1. **MCU → EG 电池状态上报路径**：
   - `nikon-zf-battery-standin.h` 拦截/提供的是哪条链路（SPI 256B 帧字节、I2C 电池芯片还是 STM32 ADC 通道）？
   - C1.03 `ex2295_010300.bi` 读电池电量/百分比/电压用的是不是同一条链路（列出关键引脚/外设地址/帧偏移）？
2. **EG 侧电量 HUD 读取路径**：
   - C1.03 `eg2295_0103d0.bi` 中电池百分比（0–100%）、电压或格数存放在哪里，v18 四模电量 HUD 插件读取的是哪个符号/内存地址？
3. **差异结论**：给出给 ChatGPT 实现 `nikon-z502-battery-standin.h` 所需的最小纯规格（若与 `nikon-zf-battery-standin.h` 完全同构则直接写明，若有地址/通道/字节差异则逐项列出）。

## 2. 交付物（极简）

1. `docs/evidence/M5-1a-battery.md`（≤ 50 行，含对比表）。
2. `.local/specs/M5-1a-battery-spec.md`（无敏感词纯规格表，供 ChatGPT 后续实现 M5-1）。
3. `workpacks/M5-1a-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m5/battery-spec` 提交。
