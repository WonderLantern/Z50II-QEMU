# Workpack M5-1b (DeepSeek) — 5 分钟纯静态单点：SPI4 电池帧满电字节偏移与 Sensor-IF `0x1508004c/0x15080058`

> **原则**：极短、纯静态单点核对（预计 3–5 分钟）。**不跑 QEMU、不改 `qemu/`、不改 `project/roadmap.json`**。
> **工作区**：独立 worktree `../z502-c103-m5-1b`（分支 `m5/battery-full-spec`，基于最新 `main`）。

## 1. 唯一目标（仅回答 2 个精准问题）

`M5-1` 实测：`battery-standin=on` 命中了 SPI4/serial1 的 `family=4, route=2, kind=3, len=112` 电池帧，但因 `nikon-zf-battery-standin.h` 把 `wire[9..119]` 全置 `0`，EG 正确将其识别为空电（「快门释放按钮已禁用。给电池重新充电。」），且延长运行时在 Sensor-IF 读 **`0x1508004c`**、**`0x15080058`** 处触发未建模停机。

请仅在 `eg2295_0103d0.bi` 中静态回答：

1. **SPI4 电池帧（`family=4, route=2, kind=3, len=112`）满电字段**：
   - 定位消费该 112 字节 payload 并写入 `0x0A03CAF3EC`（F3EC 电压）与 `0x0A03CAEE1C`（0–100% 电量）的 EG 函数；
   - 列出决定「电量格数 / 百分比 / 电压 / 电池状态正常（不弹『给电池重新充电』）」的具体 payload 字节偏移与典型满电值（例如 100% / ~8.2V）。
2. **Sensor-IF 两个未建模寄存器偏移**：
   - 查 `0x1508004c` 与 `0x15080058` 在 `eg2295_0103d0.bi` 中的读写引用，说明它们是状态轮询位还是配置寄存器，以及期望读回值（对照 `../zf-qemu/qemu/hw/arm/nikon-z9-sensorif.h`）。

## 2. 交付物（极简）

1. `docs/evidence/M5-1b-battery-full.md`（≤ 50 行）。
2. `.local/specs/M5-1b-battery-full-spec.md`（无敏感词纯规格表，供 ChatGPT 补齐满电字节）。
3. `workpacks/M5-1b-deepseek-deliverable.md`（≤ 20 行回执）。

## 3. 约束

- 禁止启动 QEMU、禁止修改 `qemu/` 或 `project/roadmap.json`。
- 完成后运行 `python tools/check_project.py` → PASS，在分支 `m5/battery-full-spec` 提交。
