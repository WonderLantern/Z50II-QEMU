# Workpack M4-1k · ChatGPT #2：补齐 PC5 关机最后 15 个 Sensor-IF 偏移与 STM32 RNG，打通无停机正常关机

## 1. 工程目标（纯开源 GPL-2.0 QEMU 10.2.4 板级补丁）

`M4-1i` 已成功放行 PC5 关机的前 12 个 Sensor-IF RAM dump 偏移并实测证实：
1. 同一 RAM dump 拷贝循环（`PC=0x40c07cb4`）在 PC5 关机中还会顺序读取下一段 **`0x15080190..0x150801c8`** 共 **15 个 4 B 只读快照偏移**（`0x0190, 0x0194, 0x0198, 0x019c, 0x01a0, 0x01a4, 0x01a8, 0x01ac, 0x01b0, 0x01b4, 0x01b8, 0x01bc, 0x01c0, 0x01c4, 0x01c8`）。
2. 放行这 15 个偏移后，关机流程推进到 STM32F4 侧 `PC=0x0804456c` 读取 **`0x50060800`**（标准 STM32F4 `RNG` 随机数发生器基址：`+0x00 RNG_CR`, `+0x04 RNG_SR`, `+0x08 RNG_DR`）。

本工单目标：补齐上述 15 个 4 B Sensor-IF 只读快照偏移与最小 STM32F4 RNG 寄存器模型（仅建模标准 STM32F4 `RNG_CR / RNG_SR / RNG_DR`，保持所有其他未知地址一律停机），打通 **`PC5` 正常关机 0 `UNMODELLED`、0 `Z63_STOP`**！

## 2. 允许改动范围（与其他并行工单零重叠）

- 更新 `qemu/z502-sensorif-dump.patch`：补充上述 15 个 4 B 只读快照偏移（逐项显式枚举，写入与未声明相邻偏移如 `0x01cc` 仍停机）。
- 新增独立小补丁 `qemu/z502-stm32-rng.patch`（接入 `tools/build.py` 补丁栈末尾，同步更新 `tests/test_build.py`）：
  - 在 `nikon-z502-c103` 的 STM32F4 地址空间 `0x50060800..0x5006080b` 提供最小标准 STM32F4 RNG 模型（`CR` 读/写、`SR` 在 `RNGEN` 置位时置 `DRDY=1`、`DR` 返回确定性非零伪随机数）；
  - 严禁放宽通配范围，严禁影响 `nikon-z63` 与 `nikon-zf`。
- 更新 `tests/shutdown_z502.py` 与 `docs/evidence/M4-1i-pc5-shutdown.md`（≤ 55 行）：
  - QTest 覆盖全部 29 个 Sensor-IF 只读快照偏移的读 `0`、写停机、相邻未声明偏移 `0x01cc` 停机；
  - 活体 `PC5` 关机验收：记录从 HUD 拉高 `PC5` 到完整关机的日志，验证 `UNMODELLED=0`、`Z63_STOP=0`（若关机还遇到新的未知地址，如实记录精确地址与 PC）。

## 3. 严禁触碰

- 禁止修改 `tests/battery_z502.py`、`tests/touch_eye_z502.py`、`tests/m5_hud_z502.py`、`tests/webui_z502_e2e.py`、`project/roadmap.json`、`dashboard/index.html`。
- 禁止使用 `guest_writes`。

## 4. 独立 Worktree 与验收命令

基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1k`（分支 `m4/pc5-shutdown-complete`），全部通过后提交：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/shutdown_z502.py
wsl.exe --exec python3 tests/mode_dial_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/sensor_z502.py
python tools/check_project.py
```
