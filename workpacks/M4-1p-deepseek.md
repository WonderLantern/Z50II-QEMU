# Workpack M4-1p · DeepSeek 纯静态单点：EG `0x0A03F54758` `bit 8 / bit 0x10`（SENSOR-IF 置位者）

## 1. 背景与唯一问题

`M4-1o` 已锁定 M4 首拍被 `bit 92` 挡住的根因：`FrontEndService` 的 `0x4100144C` 起手等待事件对象 **`0x0A03F54758`** 的 **`bit 8 (0x8)`** 与 **`bit 0x10`**（`0x40d30a8c(0x0A03F54758, 8/0x10, timeout 0x3e8)`），因为无人置位导致超时退出、`FrontEndService` 永远停在 `state 0`、`clrA(92)` 永不触发。

请用 **1 个 Python 批处理脚本**在 `eg2295_0103d0.bi` 中查清：
1. **所有向 `0x0A03F54758` 置位 `bit 8 (0x8)` 或 `bit 0x10` 的调用点与函数**（例如 `0x40c002a0(0x0A03F54758, ...)` 或 `0x40d309b4`）。
2. **向上追出触发这两个置位的源头**：对应的 **EXPEED GIC 中断号（INTID）**、**MMIO 寄存器基址与状态位**（例如 `SENSOR-IF 0x15080000` 或 `D980` 或 `ISP`），或者是否来自某条内部/MCU 消息。
3. 简明对照 `../zf-qemu/qemu/hw/arm/nikon-z63-sensorif.h`（只读），指出 Z63/Zf 是否已经建模了同类寄存器/中断、Z50II 的地址或位偏移有何差异。

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 批处理脚本**（放 `.local/m4-1p/`，禁止多脚本串行探索）。
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m4-1p`（分支 `m4/frontend-ev-0x8-0x10`）。
- **零泄密**：严禁把原始固件字节、密钥或私密路径写入 Git 跟踪文件。

## 3. 交付物与验收

- `docs/evidence/M4-1p-frontend-ev-source.md`（≤ 50 行，清晰列出 `bit 8` / `bit 0x10` 置位者、INTID/MMIO 与 `nikon-z63-sensorif.h` 差异）
- `workpacks/M4-1p-deepseek-deliverable.md`（≤ 18 行回执）
- `.local/specs/M4-1p-frontend-ev-source-spec.md`（纯规格表，不入 Git，供 ChatGPT 接力改 QEMU）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
