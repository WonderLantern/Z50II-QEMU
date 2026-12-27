# Workpack M3-4i · ChatGPT #1：核实 Z50II 镜头检测脚与 SIO 3 唤醒，冲刺 `M3-3` 100% 关门

## 1. 背景与目标（纯开源 GPL-2.0 QEMU 10.2.4 板级验证与 M3 关门）

- `M3-4h` 已 100% 打通 DX 5600×3728 彩条 Live View、4×DISP、原厂菜单格式化 4 GiB 空白 SD 卡（2,192 写块、FAT32 卷标 `NIKON Z50_2`）以及带卡重启识别（显示 231/322 张），`UNMODELLED=0`、`Z63_STOP=0`、`0x38 NACK=0`。
- `M3-3` 唯一剩余失败项是 `m3_lens_sd_lv.py` 的合成 Z 镜头有效帧为 `0`（早期把 `PD5` 误当镜头检测脚，但 `M3-4e`/`M3-4f` 已实证 `PD5` 是 MCU 输出的 `capture-sync` 完成线 `D5=a3:7`）。
- `M4-1t` 静态指出：MCU 镜头检测入口在 `0x08039C3C` / `0x08039CF4`，读脚在 `[0x2001B0E8+0x34]`（低有效；恒等表下为 `PC12`，`GPIOC mask 0x1000`），供电写者在 `0x0803A080` (`[+0x30]`)。

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4i`（分支 `m3/lens-detect-and-m3-close`）。
2. **第 1 步（活体 1 分钟核死 `[0x2001B0E8+0x34]` 与 `[+0x30]` 运行时真实引脚）**：
   - 复用当前 QEMU 10.2.4，冷启动到 HUD 后用 HMP `xp` 读 `0x2001B0E8+0x34` 与 `+0x30` 指向的 16 B pin 对象 `(id, nameptr, GPIO_base, mask)`，一次性确认运行时真实镜头检测脚（`PC12` 还是其它）与供电脚；
   - 同步核查 `0x41143750`（EG SIO 3 镜头驱动）是否打开了 SIO 3、为何未拉起 `REQ`（`port 4 bit 11`）。
3. **第 2 步（最小修复 `nikon-z502-shutter-lens.h` / `m3_lens_sd_lv.py` 与 `mode_dial_z502.py` 兼容导入）**：
   - 将 Z50II 镜头在位检测与供电脚修正为第 1 步实测的真实引脚（移除过时的 `D5=0` 镜头冲突）；
   - 顺手修复 `tests/mode_dial_z502.py` / `tests/m4_still_live_probe.py` 导入 `m3_lens_sd_lv.scanout` 缺失的兼容问题；
   - WSL 完整重编 QEMU 10.2.4，实跑 **`tests/m3_lens_sd_lv.py`** 冲刺退出码 **`0`**（DX 彩条 + 4×DISP + 原厂 4 GiB SD 格式化 + 重启识别 + 合成 Z 镜头有效帧 > 0）！
4. 复跑回归：`mode_dial_z502.py`、`smoke_z502.py --count`、`sd_z502.py`、`sensor_z502.py`、`m2_menu_regression.py`、`check_project.py`。

## 3. 允许改动范围（零重叠）

- `qemu/hw/arm/nikon-z502-shutter-lens.h`、`qemu/z502-shutter-lens.patch`、`tests/shutter_lens_z502_contract.c`、`tests/m3_lens_sd_lv.py`、`tests/mode_dial_z502.py`、`tests/m4_still_live_probe.py`、`docs/evidence/M3-4i-lens-and-m3-close.md`（≤ 55 行）。
- 禁止修改 `project/roadmap.json`、`dashboard/index.html`、`tools/`、`qemu/z502-scanout-outputs.patch`。
