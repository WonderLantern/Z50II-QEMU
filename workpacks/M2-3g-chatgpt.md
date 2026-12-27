# Workpack M2-3g · ChatGPT #1：启用 Z50II 双输出 scanout 路由，冲刺 `M2-3` 100% 全绿关门

## 1. 背景与目标（纯开源 GPL-2.0 QEMU 10.2.4 板级补丁与 M2 关门）

`M2-3f`（`aa42af4`）已经验证通过 `m2_menu_regression.py` 的：
- 3/3 冷启动、7/7 原厂菜单页、USB 供电触控开关、MENU 退出回 HUD、i 菜单、4 个 DISP 模式及绕回！
- **唯一失败项**（眼感远离后无法返回 LCD 重绘）已精准定位到 QEMU 源码的 1 处板级开关：
  - `zf_scanout_output_delta()` 仅在 `zf_outputs` 打开时支持双输出（mode 1 的 `+0x1280`），而当前板级代码只给 `nikon-zf` 打开了 `zf_outputs`；
  - Z50II 眼感近侧切入 EVF（`0x15485280=0x11`、`0x15485200=0x12`）后，扫描输出继续检查 `+0x1200` 并记录 `no frame -- the output is not running (+0x1200 is 0x12)`，导致远离后无法切回 LCD。

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m2-3g`（分支 `m2/z502-scanout-outputs`）。
2. 对照 `../zf-qemu/qemu/hw/arm/nikon-zf.c` 与 `nikon-z63-scanout.h` 中 `zf_outputs` 的初始化与切换逻辑，新增最小独立补丁 `qemu/z502-scanout-outputs.patch`（接入 `tools/build.py` 补丁栈末尾，同步更新 `tests/test_build.py`）：
   - 仅对 `nikon-z502-c103` 启用同构的双输出 scanout 路由（严禁影响 `nikon-z63` / `nikon-zf`）；
   - 如眼感远离后固件在显示单元 1 还依赖特定读回/完成位，按实测 MMIO 访问如实最小建模（严禁使用 `guest_writes`）。
3. WSL 完整重编 QEMU 10.2.4，运行 **`tests/m2_menu_regression.py`** 冲刺退出码 **`0`**（连续跑通 2 次确认稳定无偶发！）。
4. 复跑核心回归：`smoke_z502.py --count`、`inputs_z502.py`、`touch_eye_z502.py`、`battery_z502.py`、`mode_dial_z502.py`、`sd_z502.py`、`sensor_z502.py`、`m5_hud_z502.py`、`webui_z502_e2e.py`、`check_project.py`。

## 3. 允许改动范围（与其他并行工单零重叠）

- `qemu/z502-scanout-outputs.patch`、`qemu/hw/arm/nikon-z502-c103.c`（如在板级启用属性）、`tools/build.py`、`tests/test_build.py`、`docs/evidence/M2-3g-scanout-outputs-close.md`（≤ 50 行）。
- 禁止修改 `tests/m3_lens_sd_lv.py`、`project/roadmap.json`、`dashboard/index.html`。
