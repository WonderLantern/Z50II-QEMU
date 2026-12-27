# Workpack M3-4b · ChatGPT #1：核实 `EXTI line 8` 端口并实测 `G8=a3:12`（或实测 `P?8`）是否根治 `0x34`

## 1. 重大线索（纯开源 QEMU 10.2.4 板级接线核对与实测）

- `M3-4a` 静态证实：`McMngFlg` 状态 2 归零唯一缺失的 `0x08033CEC` 回调挂在 **STM32 `EXTI line 8` 上升沿**（`EXTI_PR bit 8 = 0x100` → `EXTI9_5` ISR `0x08041148` → 槽 `0x2000F098`），其引脚对象位于 `[0x2001B230 + 0x1C]`。
- 同时对照 `../zf-qemu/qemu/hw/arm/nikon-zf.c:25`：Zf 的默认 6 线是
  `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D7=a3:7`（用 **`G8`** 接 `a3:12`，正好对应 **`EXTI line 8`**！）。
- 而 `nikon-z502-c103.c` 当前沿用了 Z63 的 **`F4=a3:12`**，且 `M1-4` 早已证明 `PF4` 在 Z50II 上是 **4×5 按键矩阵第 4 行**！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4b`（分支 `m3/exti8-wire-fix`）。
2. **第 1 步（只读确认 `SYSCFG_EXTICR3` 精确端口）**：
   - 复用当前 QEMU 10.2.4（`tools/build.py` 构建），在冷启动进入 HUD 后读取 STM32 `SYSCFG_EXTICR3`（`0x40013810` 低 4 位，以及 `EXTI_IMR=0x40013c00`、`EXTI_RTSR=0x40013c08`、`[0x2001B230+0x1C]` 指向的 GPIO base 与 mask），**确认 MCU 把 `EXTI line 8` 配置到了哪一个端口 `PA8/PB8/PC8/PD8/PE8/PF8/PG8`**（例如 `6 = PG8`）。
   - 同时观察 EXPEED `a3:12`（pin 43 / port 3 bit 12）在冷启动第 1 次 `9/1/2` 期间是否产生上升沿！
3. **第 2 步（实测改线）**：
   - 使用 CLI 覆盖 `mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D7=a3:7`（若第 1 步测出为其他端口 `P?8`，则测 `P?8=a3:12`），验证：
     - `0x08033CEC` 是否被触发、`McMngFlg` (`[0x2001533d]`) 是否从 `0x02` 回到 `0x00`；
     - 退 MENU 是否不再报 `0x34` Err 且顺利回到取景 HUD；
     - 原厂菜单格式化 4 GiB 虚拟 SD 卡（`是 → OK`）是否不再报 `0x34` Err 并写出 FAT32！
4. **第 3 步（若实测证实 `P?8=a3:12` 有效）**：
   - 更新 `qemu/hw/arm/nikon-z502-c103.c` 的默认 `mcu-wires`（并在 `tools/build.py` 重编），跑通回归（`smoke_z502.py --count`, `battery_z502.py`, `touch_eye_z502.py`, `mode_dial_z502.py`, `sd_z502.py`）。
   - 若实测发现 `a3:12` 并未驱动 `EXTI line 8`（或 `P?8` 实际由别的外部信号/快门脉冲驱动），则**不改 `qemu/`**，如实记录精确测量数据到证据报告！

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅允许改动：`qemu/hw/arm/nikon-z502-c103.c`（仅在实测证实有效时修改默认 `mcu-wires`）与新增 `docs/evidence/M3-4b-exti8-wire-probe.md`（≤ 55 行）。
- 禁止修改 `qemu/z502-sensorif-dump.patch`、`qemu/z502-stm32-rng.patch`、`tools/`、`tests/shutdown_z502.py`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止使用 `guest_writes`。

## 4. 验收与提交

运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
