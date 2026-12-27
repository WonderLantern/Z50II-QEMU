# Workpack M3-4e · ChatGPT #1：攻破 `0x35` 最后一关——对齐 Z50II 快门电机驱动让 MCU 拉高 `PD7`

## 1. 背景与决定性突破（纯开源 GPL-2.0 QEMU 10.2.4 板级模型）

`M3-4d`（`742a40a`）已将默认接线修正为 **`G8=a3:12`** 并彻底根治了 `0x34`：
- EXPEED `PC=0x40c161e0` 成功驱动 `a3:12 → PG8` 上升沿；
- CPU4 命中 `0x08033CEC`，`McMngFlg` (`[0x2001533D]`) 完整从 `0x02` 归 `0x00`；
- 退 MENU 与原厂 SD 格式化的错误码已推进为 **`0x35`**！

对照 `../zf-qemu/qemu/hw/arm/nikon-z63-stm32.h:2814-2818`：
> `the EXPEED's capture-sync request (pin 43) is answered on PD7 only once the shutter has moved (sub_803B194 -> sub_803A820), and without a mechanism the motor ran into its drive timeout at every request and the EXPEED's mode-0 request never completed (error 0x35 on the next one).`

**`0x35` 与 Z63 当年遇到的快门未步进错误 100% 同源！** 一旦 Z50II 快门电机响应真实 MCU 驱动并步进 `PC6/PC7`，MCU 就会拉高 `PD7 (D7=a3:7)` 回完成脉冲，`M2-3`（退 MENU）与 `M3-3`（原厂 SD 格式化）将同时关门！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m3-4e`（分支 `m3/fix-0x35-shutter-pd7`）。
2. **第 1 步（定位真实 MCU 在 `PG8` 上升沿后的 150 ms 内写了什么供电脚与 PWM/TIM 寄存器）**：
   - 在 `G8=a3:12` 触发 `0x08033CEC` 后的 200 ms 窗口内，记录真实 MCU 对所有 GPIO `MODER/ODR/BSRR`（尤其 `PB11`/`PC1` 及各端口）和所有定时器 `TIM1..TIM8` (`CR1/CCMR/CCER/CCR1..4`) 的写入，同时观察 `0x08033E18`（Z63 `0x803b194` 同源）和 `0x08033490`（`0x803a820` 同源，拉高 `PD7`）为何未走到 `PD7=1`。
3. **第 2 步（在 `nikon-z502-shutter-lens.h` / `qemu/z502-shutter-lens.patch` 做最小真实硬件对齐）**：
   - 对齐第 1 步实测到的供电使能极性、PWM 通道与 `PC6/PC7` 步进逻辑（严禁使用 `guest_writes` 或伪造 `PD7` 脉冲，必须由真实 MCU 读到 `PC6/PC7` 步进后自行拉高 `PD7`！）。
4. **第 3 步（重编并双关门验收）**：
   - WSL 构建 QEMU 10.2.4；
   - 确认实测日志中出现真实 MCU 驱动快门步进 + **`PD7 -> EXPEED port 3 bit 7` 完成上升沿**；
   - 实跑 **`tests/m2_menu_regression.py`**（验证退 MENU 回到取景 HUD，无 `0x35` Err！）和 **`tests/m3_lens_sd_lv.py`**（验证原厂菜单格式化 4 GiB 稀疏卡写出真实 FAT32 并重启识别！）；
   - 复跑 `smoke_z502.py --count`、`inputs_z502.py`、`battery_z502.py`、`touch_eye_z502.py`、`mode_dial_z502.py`、`sd_z502.py`、`sensor_z502.py`、`check_project.py`。

## 3. 允许改动范围（零重叠）

- `qemu/hw/arm/nikon-z502-shutter-lens.h`、`qemu/z502-shutter-lens.patch`、`tests/shutter_lens_z502_contract.c`、`docs/evidence/M3-4e-fix-0x35-pd7.md`（≤ 55 行）。
- 禁止修改 `project/roadmap.json`、`dashboard/index.html`、`tools/`。
