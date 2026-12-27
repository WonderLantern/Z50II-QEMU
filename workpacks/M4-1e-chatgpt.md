# Workpack M4-1e · ChatGPT #1：开放 `nikon-z502-c103` 的 `mcu-mode-adc` 与模式拨盘支持

## 1. 工程目标（纯开源 GPL-2.0 QEMU 10.2.4 板级模型）

在 `nikon-z502-c103` 机型上正式启用模式拨盘 ADC 输入属性 `mcu-mode-adc`（当前继承的 setter 仅放行 `nikon-zf`，对 `nikon-z502-c103` 返回 `mcu-mode-adc requires a running native Zf MCU`），并在 Z50II 按键解析器中支持 `mode=<name>` token。

## 2. 已验证的 Z50II 9 段 ADC1 CH1 阶梯规格（来自 `M3-3v` 与 `M4-1d`）

| 模式名 | code | 12-bit L 区间 | 推荐中点 L（写入 ADC1 CH1） |
|---|---:|---|---:|
| `P` | 0 | `0x000-0x0EC` | `0x076` (118) |
| `S` | 1 | `0x0ED-0x2E8` | `0x1EA` (490) |
| `A` | 2 | `0x2E9-0x4FC` | `0x3F2` (1010) |
| `M` | 3 | `0x4FD-0x6FA` | `0x5FB` (1531) |
| `U3` | 6 | `0x6FB-0x8EA` | `0x7F2` (2034) |
| `U2` | 5 | `0x8EB-0xAE3` | `0x9E7` (2535) |
| `U1` | 4 | `0xAE4-0xCED` | `0xBE8` (3048) |
| `SCN` | 9 | `0xCEE-0xEF9` | `0xDF3` (3571) |
| `AUTO` | 10 | `0xEFA-0xFFF` | `0xF7C` (3964) |

## 3. 允许改动的文件范围（与其他并行工单零重叠）

- 新增独立补丁 `qemu/z502-mode-dial.patch`（接入 `tools/build.py` 补丁栈末尾）：
  - 放行 `nikon-z502-c103` 的 `mcu-mode-adc` CLI/QMP 属性设置（写入 STM32 ADC1 CH1 输入值并同步回读）；不得破坏 `nikon-zf` 与 `nikon-z63`。
- 更新 `qemu/hw/arm/nikon-z502-matrix.h`：
  - 定义 Z50II 模式拨盘表与 `mode=P|S|A|M|U1|U2|U3|SCN|AUTO`（以及整数 ADC 值）辅助解析，允许通过 `mcu-keys` 或 `mcu-mode-adc` 切换模式。
- 更新 `tools/build.py`、`tests/test_build.py`（仅同步新增补丁）。
- 新增 `tests/mode_dial_z502.py`：
  - 验收 CLI `-machine nikon-z502-c103,mcu-mode-adc=1531` 与 QMP `qom-set /machine mcu-mode-adc 1531` 均可回读 `1531`；
  - 验收带 5600×3728 DX 彩条与 `battery-standin=on` 冷启动直接进入 **`M` 档 HUD**（无 Err、0 `UNMODELLED`、0 `Z63_STOP`）；
  - 验收 `nikon-zf` 与 `nikon-z63` 既有行为未回归。

## 4. 严禁触碰

- 禁止修改 `project/roadmap.json`、`dashboard/index.html`、`z502_webui/`、`tools/m5_regression_runner.py` 或其他已有补丁文件。
- 禁止使用 `guest_writes` 或修改来宾内存。

## 5. 独立 Worktree 与验收命令

基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1e`（分支 `m4/z502-mode-dial`），全部通过后提交：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/mode_dial_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/sd_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
python tools/check_project.py
```
