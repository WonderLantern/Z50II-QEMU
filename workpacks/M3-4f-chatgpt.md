# Workpack M3-4f · ChatGPT #1：合入 `G8=a3:12+D5=a3:7` 默认接线，冲刺 `M2-3` 全绿关门并复核 `bit 123`

## 1. 背景与目标（纯开源 GPL-2.0 QEMU 10.2.4 板级接线落盘与 M2 关门验收）

`M3-4e`（`ea34140`）已实测证实：
- Z50II 真实 MCU 收到 `EXPEED a3:12 → PG8` 上升沿后，在 `0.286 ms` 拉高 **`PD5`**（`GPIOD_BSRR=0x20`, `0x2000E16C`），`2.202 ms` 复位，从不拉高 `PD7`；
- 将 `a3:7` 对端切为 `D5`（`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7`）后，**退 MENU 直接返回彩条 HUD（`173e049e796c`），`0x34` 与 `0x35` 全部消失**，原厂 SD 格式化也不再报 `0x35`！

本工单目标：
1. 将 `nikon-z502-c103.c` 的默认 `mcu-wires` 更新为 **`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7`**（同步更新 `tests/smoke_z502.py` 的 `WIRES` 常量）；
2. 检查 `qemu/hw/arm/nikon-z502-matrix.h` / `qemu/hw/arm/nikon-z502-shutter-lens.h`：确认 `D5` 不再被强拉为输入冲突（避免覆盖 MCU 输出的 `PD5` 完成脉冲）；
3. WSL 完整重编 QEMU 10.2.4，冲刺 **`tests/m2_menu_regression.py` 全绿 PASS**（同时核查之前提到的“详细 DISP / 眼感远离重绘”问题是否一并稳定，如存在纯测试节拍问题可做最小合理适配，严禁篡改断言或使用 `guest_writes`）；
4. 顺手在 `G8=a3:12+D5=a3:7` 下用 QMP `xp` 读一次 M 档 HUD 时的 **`[0x0A03CF1138]`（`bit 123` 是否在 `PD5` 打通后自动清零！）**；
5. 复跑全部核心回归：`smoke_z502.py --count`、`inputs_z502.py`、`battery_z502.py`、`touch_eye_z502.py`、`mode_dial_z502.py`、`sd_z502.py`、`sensor_z502.py`、`m5_hud_z502.py`、`webui_z502_e2e.py`、`check_project.py`。

## 2. 允许改动范围（零重叠）

- `qemu/hw/arm/nikon-z502-c103.c`、`qemu/hw/arm/nikon-z502-matrix.h`、`qemu/hw/arm/nikon-z502-shutter-lens.h`（仅在解除 `D5` 冲突时）、`tests/smoke_z502.py`、`tests/m2_menu_regression.py`、`docs/evidence/M3-4f-d5-wire-and-m2-close.md`（≤ 55 行）。
- 禁止修改 `project/roadmap.json`、`dashboard/index.html`、`tools/`、`tests/m3_lens_sd_lv.py`。

## 3. 独立 Worktree 与验收

基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4f`（分支 `m3/d5-wire-and-m2-close`），全部验证通过后提交并回报。
