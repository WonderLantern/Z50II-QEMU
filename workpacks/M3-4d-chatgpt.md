# Workpack M3-4d · ChatGPT #1：在最新 `main` 上实测 `G8=a3:12`（`EXPEED a3:12 → MCU PG8`）冲刺根治 `0x34`

## 1. 三方铁证汇总（纯开源 QEMU 10.2.4 板级接线修正与验收）

1. **`M4-1n` 静态核死**：`[0x2001B230+0x1C] = 0x2000E49C` = **`PG8`**（`id=0x68, GPIO_base=0x40021800, mask=0x100`）。
2. **`M3-4c` 活体核死**：HUD 就绪后 `SYSCFG_EXTICR3 = 0x00000006`（**`PG8`**），`EXTI_IMR = EXTI_RTSR = 0x000221C9`（`EXTI line 8` 上升沿已开启，触发 `0x08033CEC` → `McMngFlg bit9` → `DspDa bit12` → `McMngFlg` 归 `0`）。
3. **参考仓 `../zf-qemu/qemu/hw/arm/nikon-zf.c:21-25` 实锤**：Zf 同构采用 **`G8=a3:12+D7=a3:7`**（`EXPEED port 3 bit 12` → `MCU PG8` 请求 EXTI，`MCU PD7` → `EXPEED port 3 bit 7` 完成线）；而当前 `nikon-z502-c103.c` 仍沿用 Z63 的 `F4=a3:12`（在 Z50II 上 `PF4` 是 4×5 矩阵扫描行）。
   - 注：上轮 `M3-4b` 在测 `G8=a3:12` 时误检了反向 `PG8→EXPEED` 且未在最新构建上测退 MENU 与原厂 SD 格式化。

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4d`（分支 `m3/g8-a3-12-fix`）。
2. 在 WSL 中用 `tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12` 完整构建最新 QEMU 10.2.4。
3. **以 `mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D7=a3:7` 实测**：
   - 使用 `-machine ...,mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0` + 4 GiB FAT32 卡 + 5600×3728 DX 彩条冷启动：
     - 核查 **`EXPEED port 3 bit 12 → MCU PG8`** 是否出现上升沿（以及 `nikon-z502-shutter-lens.h` 中对 `PG8` 的读取/监听是否干扰了 `PG8` 作为外部输入）；
     - 核查 **`0x08033CEC`** 是否命中、**`[0x2001533D]` (`McMngFlg`)** 是否从 `0x02` 归 **`0x00`**、**`[0x0A03CF1138]` (`bit 123`)** 是否清零；
     - 实测 **原厂 MENU 进入 → 退出回取景 HUD**（是否彻底消除 `0x34` Err！）；
     - 实测 **空白 4 GiB 稀疏卡原厂菜单格式化（`是 → OK`）**（是否彻底消除 `0x34` Err 并写出真实 FAT32 分区！）。
4. **若实测证实 `G8=a3:12` 有效（触发 `0x08033CEC` 或消除 `0x34`）**：
   - 更新 `qemu/hw/arm/nikon-z502-c103.c` 的默认 `mcu-wires` 为 `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D7=a3:7`（若 `PG8` 存在输入冲突一并最小修复并说明），重编 QEMU 并跑通 `smoke_z502.py --count`、`battery_z502.py`、`touch_eye_z502.py`、`mode_dial_z502.py`、`sd_z502.py`。
   - **若 `EXPEED a3:12` 仍未在冷启动拉高**：如实记录 EXPEED `0x0d15100c` / `a3:12` 输出值与驱动者线索（不盲改 `qemu/`）。

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅允许改动：`qemu/hw/arm/nikon-z502-c103.c`（仅验证有效时修改）与新增 `docs/evidence/M3-4d-g8-a3-12-verify.md`（≤ 55 行）。
- 禁止修改 `tests/inputs_z502.py`、`tests/m2_menu_regression.py`、`tests/m3_lens_sd_lv.py`、`tools/`、`docs/USER-GUIDE.md`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止使用 `guest_writes`。

## 4. 验收与提交

运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
