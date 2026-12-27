# Workpack M3-4c · ChatGPT #1：验证 `PA8=a3:12` 与 `EXTI line 8` 对 `0x08033CEC`、`0x34` 及 `bit 123` 的实测效果

## 1. 背景与目标（纯开源 QEMU 10.2.4 板级接线验收）

- `M3-4a` 静态证实：`McMngFlg` 状态 2 归零唯一缺失的 `0x08033CEC` 回调挂在 **STM32 `EXTI line 8` 上升沿**（`EXTI9_5` ISR `0x08041148` → 槽 `0x2000F098`）。
- `M3-4b` 实测证实：`SYSCFG_EXTICR3 = 0x00000000`（`EXTI line 8` 映射 **`PA8`**，而非 `PG8` 或 `PF4`），且在 `PA8=a3:12` 下观察到了 `PA8`/`a3:12` 的边沿变化。
- `M4-1l` 同时证实：EG 锁定首拍的 `bit 123 (0x7b)` 唯一清零路径是 `CaptureSequenceService` 收到 `0x03030004` → `0x40F16E24 clrA(123)`。

本工单在最新 `main` 构建的 QEMU 10.2.4 上，直接验证 **`A8=a3:12`**（替换 `F4=a3:12`）能否打通 `0x08033CEC`、`McMngFlg` 归 `0`、退 MENU 无 `0x34`、原厂 SD 格式化及 `bit 123` 清零！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4c`（分支 `m3/pa8-exti8-verify`）。
2. 在 WSL 中用 `tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12` 从最新 `main` 完整构建 QEMU 10.2.4（确保包含 `z502-sd.patch` 支持 `zf-sd-drive`）。
3. **只读探针验证 `A8=a3:12`**：
   - 以 `mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+A8=a3:12+D7=a3:7`、`-machine ...,mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0` + 4 GiB FAT32 卡 + DX 彩条冷启动：
     - 用轻量 TCG 钩子检查 `0x08033CEC` 是否命中、`McMngFlg` (`[0x2001533d]`) 在冷启动第 1 次 `9/1/2` 后是否从 `0x02` 回到 `0x00`；
     - 在 HUD 就绪后通过 QMP 读取 `0x0A03CF1138` 检查 **`bit 123` (`0x08000000`) 是否自动清零**；
     - 按 `menu` 进入菜单再按 `menu` 退出，检查是否回到取景 HUD（无 `0x34` Err）；
     - 另用空白 4 GiB 稀疏卡执行原厂菜单格式化（`是 → OK`），检查是否写出 FAT32 分区（无 `0x34` Err）。
   - 同时确认 `PA8` 在 `GPIOA MODER` 中的方向（是输入还是输出？以及 `EXPEED a3:12` 的驱动方向）。
4. **若实测证实 `A8=a3:12` 有效解除 `0x34`**：
   - 更新 `qemu/hw/arm/nikon-z502-c103.c` 的默认 `mcu-wires`，重编并跑 `smoke_z502.py --count`、`battery_z502.py`、`mode_dial_z502.py`、`sd_z502.py`。
   - **若实测 `A8=a3:12` 未命中 `0x08033CEC`**：不改 `qemu/`，如实记录 `GPIOA MODER/IDR`、`EXTI_IMR/RTSR/PR` 与 `a3:12` 方向证据！

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅允许改动：`qemu/hw/arm/nikon-z502-c103.c`（仅验证有效时修改）与新增 `docs/evidence/M3-4c-pa8-exti8-verify.md`（≤ 55 行）。
- 禁止修改 `tools/`、`tests/`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止使用 `guest_writes`。

## 4. 验收与提交

运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
