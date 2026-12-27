# Workpack M4-1m · ChatGPT #2：补齐 PC5 关机剩余快照偏移并验证 4 套 Err-free 回归全绿

## 1. 工程目标（纯开源 GPL-2.0 QEMU 10.2.4 板级补丁与回归）

`M4-1k` 已补齐 STM32F4 RNG (`0x50060800`) 并将 Sensor-IF 快照放行扩展至 29 个，实测 `PC5` 关机时同一 RAM dump 拷贝循环（`PC=0x40c07cb4`）仅剩最后两段只读快照偏移：
1. **Sensor-IF**（`0x15080000`）：`0x01f0, 0x01f4, 0x01f8, 0x01fc` 与 `0x0204, 0x0208, 0x020c, 0x0210, 0x0214, 0x0218`（共 10 个 4 B 只读偏移）
2. **ISP-APB-DEV-0x199**（`0x150c8800`）：`0x150c8818..0x150c8838`（9 个 4 B 只读偏移：`0x18, 0x1c, 0x20, 0x24, 0x28, 0x2c, 0x30, 0x34, 0x38`）

同时，`main` 刚刚收编了 4 套已适配 Err-free DX Live View 启动契约的测试（`tests/battery_z502.py`, `tests/touch_eye_z502.py`, `tests/m5_hud_z502.py`, `tests/webui_z502_e2e.py`），需要在最新 QEMU 10.2.4 构建上做一次统一实跑验收！

## 2. 允许改动范围（与其他并行工单零重叠）

- 更新 `qemu/z502-sensorif-dump.patch`：
  - 逐项显式补充上述 10 个 Sensor-IF 4 B 只读快照偏移及 `ISP-APB-DEV-0x199` 的 9 个 4 B 只读快照偏移（仅限 `nikon-z502-c103` 的 4 B 读返回 `0`，保持写入与相邻未声明偏移一律停机）；
  - 严禁放宽通配范围，严禁影响 `nikon-z63` / `nikon-zf`。
- 更新 `tests/shutdown_z502.py` 与 `docs/evidence/M4-1i-pc5-shutdown.md`（≤ 55 行）：
  - QTest 覆盖全部新增只读偏移的读 `0` 与写停机；
  - 活体 `PC5` 关机验收：记录到完整关机为止的 `UNMODELLED` / `Z63_STOP` 与退出码（若遇到新段快照读取也如实列出）。
- 禁止修改 `qemu/hw/arm/nikon-z502-c103.c`、`tools/`、`project/roadmap.json`、`dashboard/index.html`。

## 3. 独立 Worktree 与验收命令

基于 `main` 最新提交创建独立 worktree `../z502-c103-m4-1m`（分支 `m4/pc5-shutdown-final`），全部通过后提交：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/shutdown_z502.py
wsl.exe --exec python3 tests/battery_z502.py
wsl.exe --exec python3 tests/touch_eye_z502.py
wsl.exe --exec python3 tests/m5_hud_z502.py
wsl.exe --exec python3 tests/webui_z502_e2e.py
wsl.exe --exec python3 tests/mode_dial_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```
