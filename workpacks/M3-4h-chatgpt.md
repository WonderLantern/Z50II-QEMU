# Workpack M3-4h · ChatGPT #1：修复 Z50II `OK` 键位（误中优化校准键）并冲刺 `M3-3` 原厂 SD 格式化全绿关门

## 1. 重大线索（纯开源 GPL-2.0 QEMU 10.2.4 输入映射修复与 M3 验收）

`M3-4g`（`9b9571b`）在 `G8=a3:12+D5=a3:7`（现已合入 `main` 默认值）下实测发现：
- 原厂格式化确认页（「是」高亮）时，SDHCI `0x17820024 = 0x01ff0000`（允许写入、卡在位、无 inhibit），EXS `0x17a0000c = 0x01010200`（卡在位），`0x34` / `0x35` 零命中；
- 但发送 `mcu-keys=ok`（当前映射到 `PG10`）后，画面直接跳到了 **`Japaneseque_Arashida` 优化校准（Picture Control）滤镜选择画面**！
- Z50II 机身顶部新增了专属的实体 **「优化校准（Picture Control）」键**，现有 `nikon-z502-matrix.h` 把 `PG10` 误映射为了 `ok`，导致格式化确认页从未真正收到 `OK` 确认！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4h`（分支 `m3/fix-ok-key-and-sd-format`）。
2. **第 1 步（1 分钟验证原厂 SD 格式化链）**：
   - 在格式化确认页（红色「是」高亮）先用 **QMP 触控直接点击屏幕上红色「是」按钮**（或在确认页逐一探测 `M1-4` 4×5 矩阵中尚未命名的实体键：`PF1[4]`, `PF2[0..4]`, `PF3[4]`, `PF4[0]`，找到在菜单里真正执行确认的中心 **`OK`** 键！）；
   - 一旦触发真正确认，立即验证 SDHCI 是否发出 `CMD24/25`、4 GiB 空白稀疏卡是否写出真实 FAT32 分区（LBA0 签名 `55aa` + FAT32 VBR），以及重启后是否被相机识别显示剩余张数！
3. **第 2 步（修正 `nikon-z502-matrix.h` 的 `ok` 键位映射）**：
   - 将 `ok` 修正为第 1 步实测证实的 Z50II 真正中心 `OK` 键（并将原 `PG10` 保留/命名为 `pic_ctrl` 或 `picture_control`），同步更新 `tests/matrix_z502_contract.c`（如涉及）；
   - WSL 完整重编 QEMU 10.2.4。
4. **第 3 步（冲刺 `M3-3` 100% 关门验收）**：
   - 运行 **`tests/m3_lens_sd_lv.py`**（验证 DX 5600×3728 彩条取景 + 4×DISP + 原厂菜单格式化 4 GiB 空白卡写出 FAT32 + 带卡重启识别）；
   - 复跑 `smoke_z502.py --count`、`inputs_z502.py`、`sd_z502.py`、`sensor_z502.py`、`battery_z502.py`、`touch_eye_z502.py`、`check_project.py`。

## 3. 允许改动范围（与其他并行工单零重叠）

- `qemu/hw/arm/nikon-z502-matrix.h`、`tests/matrix_z502_contract.c`、`tests/m3_lens_sd_lv.py`、`docs/evidence/M3-4h-ok-key-and-sd-format.md`（≤ 55 行）。
- 禁止修改 `tests/m2_menu_regression.py`、`project/roadmap.json`、`dashboard/index.html`、`tools/`。
- 禁止使用 `guest_writes`。
