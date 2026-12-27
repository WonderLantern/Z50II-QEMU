# Workpack M2-3d · ChatGPT #2：最新 `main` 全套 WSL 集成回归摸底验收

## 1. 目标（纯开源 QEMU 10.2.4 全量回归验收，不改 `qemu/`）

近期 `main` 连续合入了多项核心改动与适配：
- `M4-1e`（Z50II 模式拨盘 `mcu-mode-adc`）
- `M4-1i`/`M4-1k`（29 个 PC5 关机 Sensor-IF 偏移 + STM32F4 RNG）
- `M2-3c`（4 套 Err-free DX Live View 适配测试：`battery_z502.py`, `touch_eye_z502.py`, `m5_hud_z502.py`, `webui_z502_e2e.py` + `live_view_z502.py`）
- `M6-2b`/`M6-2c`/`M6-3f`（`run_smoke_suite.py` 注册了全部新 WSL 套件与 `--tag` 过滤）

本工单在最新 `main` 上执行一次完整的 WSL 构建与全套回归实测摸底，核实 4 套新收编的 Err-free 测试及全部基础套件均在最新 QEMU 10.2.4 上全绿 PASS！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m2-3d`（分支 `m2/wsl-regression-baseline`）。
2. 在 WSL 中完整构建最新 QEMU 10.2.4：
   ```powershell
   wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
   ```
3. 运行完整 WSL 回归套件（记录每项退出码、耗时与失败摘要）：
   ```powershell
   wsl.exe --exec python3 tools/run_smoke_suite.py --wsl-full --json-out .local/runs/m2-3d/wsl-full.json --md-out .local/runs/m2-3d/wsl-full.md
   ```
4. 重点核查 `battery_z502.py`、`touch_eye_z502.py`、`m5_hud_z502.py`、`webui_z502_e2e.py`、`mode_dial_z502.py`、`shutdown_z502.py`、`smoke_z502.py`、`sd_z502.py`、`sensor_z502.py`、`tenc_z502.py`、`still_z502.py`、`reset_z502.py`、`handshake_z502.py` 的真实通过情况。
   - 如发现任何仅属于**测试脚本路径/夹具传参**的小 bug（不含 `0x34` 已知阻塞项），可直接在对应 `tests/*.py` 修复并复跑至通过；**严禁修改 `qemu/`**。

## 3. 允许改动范围（与其他并行工单零重叠）

- 新增 `docs/evidence/M2-3d-wsl-regression-baseline.md`（≤ 55 行，逐项列出所有 WSL 套件实测结果、耗时与当前通过率）。
- 仅在必要时微调 `tests/*.py` 中的夹具路径/参数 bug（严禁修改 `qemu/`、`tools/`、`docs/USER-GUIDE.md`、`project/roadmap.json`、`dashboard/index.html`）。

## 4. 验收与提交

运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
