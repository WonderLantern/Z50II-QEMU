# Workpack M4-1i · ChatGPT #2：补齐 `PC5` 关机 12 处 Sensor-IF 只读快照偏移并验证正常关机

## 1. 工程目标（纯开源 GPL-2.0 QEMU 10.2.4 板级补丁）

`M4-1h` 已证实：在 `nikon-z502-c103` 上执行 `PC5`（电源键高电平）正常关机时，来宾的同一 RAM dump 拷贝循环（`PC=0x40c07cb4`，与 `M5-1b` 已声明放行的 `0x1508004c` / `0x15080058` 完全同源）会顺序执行以下 **12 个 4 字节只读快照读取**，导致关机进程停机退出码 `3`：
- `0x15080130`（相对 `0x15080000` 偏移 `0x0130`）
- `0x15080140`, `0x15080144`, `0x15080148`, `0x1508014c`, `0x15080150`, `0x15080154`, `0x15080158`, `0x1508015c`, `0x15080160`, `0x15080164`, `0x15080168`（偏移 `0x0140..0x0168`，夹在中间的 `0x0134/0x0138/0x013c` 已在原白名单内）

本工单将这 12 个 4 B 只读偏移补充进 `qemu/z502-sensorif-dump.patch`（仅对 `nikon-z502-c103` 的 4 B 读返回 `0`，保持对这些偏移的写入及其他未知偏移读取一律停机），并实测 `PC5` 关机不再因 Sensor-IF 停机！

## 2. 允许改动范围（与其他并行工单零重叠）

- 更新 `qemu/z502-sensorif-dump.patch`：补充上述 12 个 4 B 只读快照偏移（逐项显式枚举，严禁放宽通配范围）；保留写入与相邻未声明偏移（如 `0x012c`、`0x016c`）的停机守卫。
- 新增 `tests/shutdown_z502.py`：
  - QTest 验证这 12 个偏移 4 B 读返回 `0`，写入及相邻未声明偏移（`0x012c`、`0x016c`）触发停机；
  - 活体冷启动进入 HUD 后通过 QMP 拉高 `PC5` 执行正常关机，验证 `UNMODELLED=0`、`Z63_STOP=0`（无 Sensor-IF 停机）并记录关机后 QEMU 退出行为。
- 新增 `docs/evidence/M4-1i-pc5-shutdown.md`（≤ 45 行，记录 QTest 与活体 PC5 关机实测结果）。
- 禁止修改 `tools/`、`z502_webui/`、`project/roadmap.json`、`dashboard/index.html` 或其他补丁文件。

## 3. 独立 Worktree 与验收命令

基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1i`（分支 `m4/pc5-shutdown-sensorif`），全部通过后提交：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/shutdown_z502.py
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/mode_dial_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/sensor_z502.py
python tools/check_project.py
```
