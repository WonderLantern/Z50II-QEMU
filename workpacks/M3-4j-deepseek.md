# Workpack M3-4j · DeepSeek 极速静态（<5 秒）：在 `ex2295_010300.bi` 中定位 Z50II 真正的 Z 卡口镜头检测与供电脚

## 1. 背景与唯一问题（只查 512 KB `ex2295_010300.bi`，运行须 <3 秒！）

- `M3-4i` 实测证实：`0x0803997c`（`PC12/PC11`）会写 `SPI3 DR (0x40003c0c) = 0xa1, 0xff`；对照 `../zf-qemu/qemu/hw/arm/nikon-z63-stm32.h:1934`，**`SPI3` 是热靴闪光灯控制（`SbCtl`），不是 Z 卡口镜头！**
- 对照 `../zf-qemu/qemu/hw/arm/nikon-z63-lens.h:66-70`：在 Z63 / Zf 中，机身 MCU 的 Z 卡口镜头接口由：
  - **在位检测输入**：`PG0`（低有效，`lenshw_detect_read` Z63 `0x08035600`）
  - **供电使能输出**：`PB0`（path A，`0x08035850`）与 `PA9`（path B，`0x0803586C`）
  构成，不走 MCU SPI3，而是由 MCU 报告卡口在位/供电后由 EXPEED 走 `SIO 3` 与镜头通信。

**唯一问题**：在 512 KB 的 `ex2295_010300.bi` + `ex-static-init-2000d000.bin` 中，找出 **Z50II 真正的 Z 卡口镜头在位检测脚与供电使能脚**（核对是否同 Z63/Zf 为 `PG0` + `PB0/PA9`，或对应的精确 `GPIOx + mask` 与极性），以及 MCU 报告镜头在位给 EG 的路径！

## 2. 强约束

- **单批脚本原则**：仅写 **1 个 Python 脚本**（放 `.local/m3-4j/`），运行时间必须 **< 5 秒**！
- **纯静态只读**：禁止启动 QEMU；禁止修改 `qemu/`、`tools/`、`project/roadmap.json`。
- **独立 worktree**：基于 `main` 最新提交创建 `../z502-c103-m3-4j`（分支 `m3/true-lens-pins-static`）。

## 3. 交付物与验收

- `docs/evidence/M3-4j-true-lens-pins.md`（≤ 45 行，明确给出 Z50II Z 卡口镜头在位检测脚、供电脚、极性及对应函数地址）
- `workpacks/M3-4j-deepseek-deliverable.md`（≤ 15 行回执）
- 运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
