# Workpack M2-3c · Gemini #1：收编 Err-free Live View 适配版 4 套测试到主仓

## 1. 背景与目标（纯 Python，不运行 WSL 构建）

自从 `c0a76d9` 修复了 Z50II 开机 `0x39` Err 后，`nikon-z502-c103` 冷启动已直接进入无 Err 的 5600×3728 DX 实时取景 HUD（不再先停在 Err 屏等 `full` 清除）。
因此主仓里旧版的 `tests/battery_z502.py` 仍期待“默认释放态启动到 Err 屏”导致误报失败。

邻近只读参考目录 `../z502-c103-m2-3b/tests/` 中**已经验证全绿（退出码 0）**的 4 套测试与共享辅助模块为：
- `tests/live_view_z502.py`
- `tests/battery_z502.py`
- `tests/touch_eye_z502.py`
- `tests/m5_hud_z502.py`
- `tests/webui_z502_e2e.py`

（注意：**不要**引入 `../z502-c103-m2-3b` 中仍在等 `0x34` 修复的 `inputs_z502.py` 与 `m2_menu_regression.py`。）

## 2. 具体要求

1. 只读检视 `../z502-c103-m2-3b/tests/live_view_z502.py` 以及上述 4 个测试文件与当前 `main` 版本的差异。
2. 将 `tests/live_view_z502.py` 以及上述 4 个测试文件的 Err-free DX Live View 启动适配干净地整合到当前主仓（保留 `main` 在这期间新增的任何改进，例如 `M5-1c` / `M5-3b` / `M6-1b` 的最新断言，切勿回退主仓新改动）。
3. 检查这 5 个文件均可通过 Python 语法编译（`py_compile`）且无对 `inputs_z502.py` / `m2_menu_regression.py` 的破坏性依赖。

## 3. 限制与交付

- **只允许新增/修改**：`tests/live_view_z502.py`、`tests/battery_z502.py`、`tests/touch_eye_z502.py`、`tests/m5_hud_z502.py`、`tests/webui_z502_e2e.py`。
- 禁止修改 `qemu/`、`tools/`、`project/roadmap.json`、`dashboard/index.html`、`tests/shutdown_z502.py`、`tests/test_build.py`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的 5 个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并回报差异摘要，由总控在本机执行最终验收与提交。
