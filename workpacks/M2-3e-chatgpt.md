# Workpack M2-3e · ChatGPT #2：适配剩余 3 套旧测试到 Err-free DX Live View 启动契约

## 1. 背景与目标（纯开源 QEMU 测试适配，不改 `qemu/`）

`M2-3d` 全套 `--wsl-full` 回归摸底已达 **12/15 PASS**，剩余 3 个失败套件（`tests/inputs_z502.py`、`tests/m2_menu_regression.py`、`tests/m3_lens_sd_lv.py`）全部卡在**等待历史 Err 启动画面超时**，因为它们尚未适配 `tests/live_view_z502.py` 的 Err-free DX Live View 启动契约！

本地只读参考工作树中已有早期适配原型：
- `../z502-c103-m2-3b/tests/inputs_z502.py`
- `../z502-c103-m2-3b/tests/m2_menu_regression.py`
- `../z502-c103-m3-3s/tests/m3_lens_sd_lv.py`

本工单目标：将这 3 套测试在当前最新 `main` 上干净适配到 `tests/live_view_z502.py`（默认直进 DX Live View HUD，不再等待历史开机 Err 屏），并在最新 QEMU 10.2.4 上实跑验证——确保三套测试均能顺畅通过启动阶段、真实抵达菜单退出与原厂 SD 格式化检查点！

## 2. 执行步骤

1. 基于 `main` 最新提交创建独立 worktree `../z502-c103-m2-3e`（分支 `m2/adapt-remaining-3-tests`）。
2. 参考 `../z502-c103-m2-3b/tests/{inputs_z502.py,m2_menu_regression.py}` 与 `../z502-c103-m3-3s/tests/m3_lens_sd_lv.py`，将 Err-free DX Live View 启动适配 cleanly 整合到当前 `tests/inputs_z502.py`、`tests/m2_menu_regression.py`、`tests/m3_lens_sd_lv.py`（注意保留 `main` 中已有最新参数与约定，不引入临时硬编码路径）。
3. 复用最新 `main` 的 QEMU 10.2.4 构建（或用 `tools/build.py` 构建），逐一实跑：
   - `wsl.exe --exec python3 tests/inputs_z502.py`
   - `wsl.exe --exec python3 tests/m2_menu_regression.py`
   - `wsl.exe --exec python3 tests/m3_lens_sd_lv.py`
   如实记录每一项通过的子检查点（冷启动、7/7 菜单、触控、i 菜单、4×DISP、DX 彩条）以及当前在菜单退出/格式化处触发的 `0x34` 状态（绝不篡改断言来伪造 PASS！）。

## 3. 允许改动范围（与其他并行工单零重叠）

- 仅修改：`tests/inputs_z502.py`、`tests/m2_menu_regression.py`、`tests/m3_lens_sd_lv.py` 与新增 `docs/evidence/M2-3e-remaining-tests-adapt.md`（≤ 50 行）。
- 禁止修改 `qemu/`、`tools/`、`docs/USER-GUIDE.md`、`project/roadmap.json`、`dashboard/index.html`。

## 4. 验收与提交

运行 `python tools/check_project.py` → `check_project: PASS` 后提交分支并回报。
