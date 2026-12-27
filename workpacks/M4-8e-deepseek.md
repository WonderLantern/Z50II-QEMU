# M4-8e (DeepSeek · 纯静态 < 5 s)：`0x40c161a4` 全部 power-hold 断电调用者 + `0x0A03CAF3EC`（6050 mV）独立电压源精确溯源

## 背景（基于 `main@432aee7`）
- `M4-8c` 已确认 `pc=0x40c161e0` 是通用 GPIO 位写助手 `0x40c161a4(pin_desc, val)` 中的 `str w8,[x10]`；其一个调用者是 `0x40c083d8`（紧急断电状态机 `0x40c08270`，监测 port 3 bit 6 连续 10 次为 1）。
- 但在 `m4-final` 实测（`tmpm3mxjln_/cam/qemu.log`）中，拍完第 1 张 RAW+JPEG 约 16 秒后的停机顺序是：
  1. `Z63_NOR` 擦写 `+0x5980000` / `+0x64e0000` / `+0x64c0000`（保存设置）
  2. `Z502_RAMDMP`（`pc=0x40c07cb4`）读取 11 段寄存器
  3. `Z63_NOR` 擦写 `+0x5a00000`（写入 RAMDMP）
  4. `Z63_POWER` 在 `pc=0x40c161e0` 拉低 `port 3 bit 11`（`power-hold`）
- 与此同时，`M5-1c` 与 `M4-8d` 指出：`0x0A03CAF3EC` 独立电压采样当前读为 **6050 mV**（仅比空电 LUT 下限 6020 mV 高 30 mV），由 `0x0A03CAF1E8+0x10..+0x16 -> 0x0A03CAF40C` 供给，而非 SPI4 `0x18` 的 8200 mV。

## 目标（纯静态，严禁启动 QEMU、严禁全镜像反汇编、单脚本执行 < 5 s）
1. **枚举 `eg2295_0103d0.bi` 中所有会通过 `0x40c161a4`（或直接写 `0x0d15100c`）拉低 `port 3 bit 11`（`power-hold`）的调用者**，以及 **谁调用了 `0x40c07bc0`（RAMDMP 循环所在函数）**：
   - 用 `numpy` 扫描全部 `BL 0x40c161a4` 与 `BL 0x40c07bc0`，结合附近 `0xa02c38438`（或 `w1=0`/`wzr`）过滤出所有拉低 `power-hold` 的路径；
   - 明确回答：执行「保存 NOR `+0x5980000` → 调用 `0x40c07bc0` RAMDMP → 保存 `+0x5a00000` → 拉低 `power-hold` (`0x40c161e0`)」这一整套序列的函数地址与触发条件是什么？（是待机 `c3`、低电量、还是某个特定错误/看门狗？）
2. **精确溯源 `0x0A03CAF3EC`（6050 mV）的原始输入源**：
   - 在 `eg2295_0103d0.bi` 中追查 `0x0A03CAF1E8+0x10..+0x16` 的写入者：它来自 EX→EG SPI4 `family=4/kind=3`（112 字节帧）里的哪个具体偏移，还是另一条 MCU 帧 / EXPEED ADC 寄存器？
   - 若来自 MCU 帧，在 `ex2295_010300.bi`（512 KB）中定位对应字段是从哪一个 STM32F4 ADC（`ADC1/2/3` + 通道号 `ch`）读出，并给出使 `0x0A03CAF3EC == 8200 mV` 所需的精确字节偏移/ADC 原始值。

## 硬约束
- 独立 worktree：`git worktree add ../z502-c103-m4-8e -b m4/power-off-and-6050mv-static main`（基线 `main@432aee7`）
- 仅写单一批处理分析脚本 `.local/m4-8e/batch_m4_8e.py`（总耗时 < 5 s），不修改 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`。
- 禁止启动 QEMU；禁止在提交中出现固件字节、密钥或私有绝对路径。
- 交付文件：
  - `docs/evidence/M4-8e-power-off-and-6050mv.md`（≤ 55 行，表格化）
  - `workpacks/M4-8e-deepseek-deliverable.md`（≤ 15 行回执）
- 提交前运行 `python tools/check_project.py` 确认 PASS，然后提交分支。
