# Workpack M2-3f · ChatGPT #2：定位并攻克 `m2_menu_regression.py` 仅剩 2 项尾巴（详细 DISP `0x40` & 眼感离开电源线）

## 1. 背景与目标（纯开源 QEMU 10.2.4 M2 关门冲刺）

`M3-4f` 在默认 `G8=a3:12+D5=a3:7`（已合入 `main`）下实测：
- `m2_menu_regression.py` 的 **3/3 冷启动、7/7 菜单页、USB 供电触控开关、MENU 退出回 HUD (`1a4a157c63c8`)、i 菜单开关**已全部通过！
- 距离 **M2 100% 关门** 仅剩最后 2 个尾巴：
  1. **详细 DISP 时命中 `0x40e9c9f8` (`x0=0x40, LR=0x40f1b1b8`)**：而同仓库的 `tests/m5_v18_hud_live.py` 连续按 4 次 DISP 采集 4 个视图是 100% 全绿的（无 `0x40` Err）！需要对比两者差异，查清 `0x40` 是由什么引发的（例如前一步操作残留、按键映射、还是 IMU/水平仪或连按节拍）。
  2. **眼感离开后 EXPEED 拉低电源保持线导致 QMP `Broken pipe`**：查清是空闲自动关机/待机超时触发，还是 `eye_near=false` 时的唤醒节拍问题（注意 `M3-4f` 的 TCG 复测轮中眼感远离后 i 菜单和 HUD 恢复曾通过！）。

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m2-3f`（分支 `m2/close-disp0x40-and-eye`）。
2. 在 WSL 中用 `tools/build.py` 构建含最新 `G8=a3:12+D5=a3:7` 默认接线的 QEMU 10.2.4。
3. 精准诊断上述 2 项尾巴（对照 `m5_v18_hud_live.py` 的 DISP 节拍，并用只读 TCG / 日志定位 `0x40` 的触发条件与眼感离开时拉低电源保持线的原因）：
   - 若属于 `tests/m2_menu_regression.py` 的按键节拍/待机保活/重置间隔问题，做最小合理修复（严禁篡改断言、严禁放宽 Err 检查、严禁使用 `guest_writes`），并复跑 **`tests/m2_menu_regression.py`** 冲刺退出码 **`0`**！
   - 若证实 `0x40` 或眼感离开属于某个未建模外设（如电子水平仪 IMU / 待机定时器），如实记录精确地址与 PC 到证据报告（不盲改 `qemu/`）。
4. 复跑 `smoke_z502.py --count`、`inputs_z502.py`、`touch_eye_z502.py`、`check_project.py`。

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅允许修改：`tests/m2_menu_regression.py` 与新增 `docs/evidence/M2-3f-disp0x40-and-eye.md`（≤ 55 行）。
- 禁止修改 `qemu/`、`tests/m3_lens_sd_lv.py`、`project/roadmap.json`、`dashboard/index.html`、`tools/`。
