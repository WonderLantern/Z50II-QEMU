# Workpack M6-2b · Gemini #1：将新增测试注册进 `run_smoke_suite.py`

## 1. 目标（纯 Python，不运行 WSL 构建）

近期 `main` 新增了以下已完成验证的测试脚本：
- `tests/mode_dial_z502.py`（WSL 集成测试，验证 Z50II 9 档 `mcu-mode-adc` 与 M 档 HUD）
- `tests/m5_hud_z502.py`（WSL 集成测试，验证 720×480 HUD 审计与 EG 覆盖预检）
- `tests/test_zplugin_to_patchmap.py`、`tests/test_docs_links.py`（主机单测）

请更新 `tools/run_smoke_suite.py` 与 `tests/test_smoke_suite.py`：
1. 检查 `--host-only` 发现逻辑，确保所有 `tests/test_*.py`（含 `test_zplugin_to_patchmap.py`、`test_docs_links.py`）均被自动列出并执行。
2. 将 `tests/mode_dial_z502.py` 和 `tests/m5_hud_z502.py` 注册进 `--wsl-full`（并按耗时决定是否把轻量的 `mode_dial_z502.py` 纳入 `--wsl-quick`）。
3. 更新 `tests/test_smoke_suite.py` 覆盖新注册套件的 `--list` 与 `--wsl-full --dry-run` 断言。

## 2. 限制与交付

- **只允许修改**：`tools/run_smoke_suite.py`、`tests/test_smoke_suite.py`。
- 禁止修改 `qemu/`、`z502_webui/`、`tools/launch_z502.py`、`tools/m5_regression_runner.py`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_smoke_suite.py`，由总控在本机验收提交。
