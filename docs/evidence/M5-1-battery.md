# M5-1 电池与 Sensor-IF 仿真证据

基线为 `059b55c`。验收使用 WSL 下的 QEMU 10.2.4、`nikon-z502-c103`、通过本地指纹检查的 C1.03 EG/EX 和 M0-6 NAND 夹具。每次冷启动使用独立的 NAND 副本。

## 满电报告

第一轮沿用 M5-1b 的统一 `SOURCE - 0x24` 映射。SPI4 替换帧的加和校验通过，但来宾仍显示「给电池重新充电」。使用带递增标记的合成帧和 QMP 只读采样，确认报告前半段逐字段解包，百分比所在的后半段才符合该偏移假设。

| 字段 | payload 偏移 | 满电值 |
| --- | --- | --- |
| 两组 A 档位 | `0x0c`、`0x0d` | 0 |
| 两组 A 值 | `0x14`、`0x15` | 100 |
| 报告电压，16 位小端 | `0x18` | 8200 mV |
| 百分比组使能 | `0x40` | 2 |
| 两组百分比 | `0x45`、`0x4d` | 100 |

只覆盖表内字段，供电状态沿用原生 EX 帧。帧尾保持输入帧的加和校验余量。独立的合成帧检查覆盖了正确和错误的输入校验、关闭时透传、非目标帧透传与 Zf 的原有替换行为。

拍摄 HUD 稳定后，QMP 读取 EG 的电池服务百分比 `0x0a03caee1c` 和解包后的电压字段 `0x0a03caee94`。诊断中独立采样链的 `0x0a03caf3ec` 读回 6050 mV，8200 mV 对应的是 SPI4 报告字段。

## Sensor-IF

C1.03 在 PC `0x40c07cb4` 读取 `0x1508004c` 和 `0x15080058`，将 32 位值复制到 RAM 快照。Z50II 模型将这两个快照源声明为常零。QTest 检查两个读操作、两个地址的写操作和未知地址 `0x15080130` 的读取，后面三项应触发原有停机路径。

## 实测结果

| 命令 | 结果 |
| --- | --- |
| WSL `tools/build.py` | QEMU 和 qemu-img 10.2.4 构建成功，`nikon-z502-c103` 已注册 |
| `battery_z502.py`，off | 默认 `D13=1`，一条有效电池帧，`reports=0`，进入拍摄 HUD |
| `battery_z502.py`，on | 默认 `D13=1`，`reports=1`、`matched=1`、`sum=ok`，进入拍摄 HUD，监测期间未出现充电提示。来宾读回 100% 和 8200 mV 报告字段 |
| `battery_z502.py`，QTest | `readl 0x1508004c=0`、`readl 0x15080058=0`，两个写操作和未知读均命中停机路径 |
| `sensor_z502.py` | 2/2 通过，DX 5600×3728 14-bit RGGB，20,876,800 个采样 |
| `inputs_z502.py` | Err → 拍摄 HUD → Setup 菜单，QEMU 退出码 0 |
| `smoke_z502.py --count` | 5/5 通过，CPU0 和 MCU 分别执行 168,500 和 95,899 条 TCG 指令 |
| Windows `check_project.py` | 74/74 通过 |

off 和 on 的释放后 HUD 均为 `7c384d46984d58773ed2fcbabddb951a2662b07c0eaf86865ee9ced67b2c7866`。两次启动的 `UNMODELLED`、`Z63_STOP` 和 bank 0/3 的 `0x38` NACK 计数均为 0。电池冷启动日志和截屏位于本地 `.local/runs/battery-7ybarww8/`。

## 复跑

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/sensor_z502.py
wsl.exe --exec python3 tests/inputs_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```
