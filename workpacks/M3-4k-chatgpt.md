# Workpack M3-4k · ChatGPT #1：实测 Z63/Zf 同构 `PG0=0`（与 `PB0/PA9`）唤醒 Z50II 合成 Z 镜头，冲刺 `M3-3` 100% 关门

## 1. 纠偏与目标（纯开源 GPL-2.0 QEMU 10.2.4 板级验证与 M3 关门）

- `M3-4i` 发现 `PC12/PC11` 触发的是 `SPI3 (0xa1, 0xff)`；对照 `../zf-qemu/qemu/hw/arm/nikon-z63-stm32.h:1934`，`SPI3` 属于**热靴闪光灯（`SbCtl`）**而非 Z 卡口镜头。
- 对照 `../zf-qemu/qemu/hw/arm/nikon-z63-lens.h:66-70`，Z63/Zf 的真正 Z 卡口镜头引脚为：
  - 在位检测：**`PG0` 低有效**（`G0=0`）
  - 供电使能：**`PB0` / `PA9` 高有效**
- 此前早期试过 `G0=0` 时，Z50II 尚未打通 `G8=a3:12+D5=a3:7` 与 `OK` 键；现在默认接线与原厂 4 GiB SD 格式化均已 100% 打通！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4k`（分支 `m3/lens-pg0-and-m3-close`）。
2. **第 1 步（实测 `PG0=0` 与 `PB0/PA9`）**：
   - 检查 `nikon-z502-shutter-lens.h` 中 `z502_lens_present` / `z502_lens_powered`（当前改成了 `PC12/PC11` 闪光灯脚）：临时/正式对比还原为 `PG0` 低有效检测 + `PB0/PA9` 供电（同时观察冷启动期间 MCU 是否拉高 `PB0` 或 `PA9`）；
   - 在最新 `G8=a3:12+D5=a3:7` + `lens=on` + `G0=0` 下冷启动，观察 EG `SIO 3` 是否拉起 `REQ`（`port 4 bit 11`）并出现 `Z63_LENS: #N cmd 0x001f ...` 有效帧、HUD 光圈是否变为 **`F1`**！
   - 若有效帧 > 0，顺手用 HMP `xp /1wx 0x0A03CF1134` 检查 **`bit 92` 是否随镜头握手成功自动清零**！
3. **第 2 步（若 `PG0` 打通合成 Z 镜头，落地并冲刺 `M3-3` 全绿退出 `0`）**：
   - 更新 `qemu/hw/arm/nikon-z502-shutter-lens.h`、`qemu/z502-shutter-lens.patch`、`tests/shutter_lens_z502_contract.c`、`tests/m3_lens_sd_lv.py`；
   - WSL 完整重编 QEMU 10.2.4，运行 **`tests/m3_lens_sd_lv.py`** 冲刺退出码 **`0`**（DX 5600×3728 彩条 + 4×DISP + 原厂 4 GiB SD 格式化 `NIKON Z50_2` + 带卡重启识别 + 合成 Z 镜头有效帧 > 0）；
   - 复跑 `smoke_z502.py --count`、`sd_z502.py`、`sensor_z502.py`、`mode_dial_z502.py`、`check_project.py`。
   - **若 `G0=0` 仍未引出 `SIO 3` `REQ`**：不盲改 `qemu/`，如实记录 `PB0/PA9/PG0` 实测电平和 EG `0x41143750` 状态到 `docs/evidence/M3-4k-lens-pg0-verify.md`。

## 3. 允许改动范围（与其他并行工单零重叠）

- `qemu/hw/arm/nikon-z502-shutter-lens.h`、`qemu/z502-shutter-lens.patch`、`tests/shutter_lens_z502_contract.c`、`tests/m3_lens_sd_lv.py`、`docs/evidence/M3-4k-lens-pg0-verify.md`（≤ 55 行）。
- 禁止修改 `project/roadmap.json`、`dashboard/index.html`、`tools/`、`qemu/z502-scanout-outputs.patch`。
