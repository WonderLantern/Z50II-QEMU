# Workpack M6-2c · Gemini #2：在 `run_smoke_suite.py` 注册 `m5_v18_hud_live` 并新增 `--tag` 过滤

## 1. 目标（纯 Python，不运行 WSL 构建）

`M5-3h` 已使 `tests/m5_v18_hud_live.py` 在真实 Z50II QEMU 10.2.4 上达成 100% 全绿 PASS（退出 `0`）。请扩展 `tools/run_smoke_suite.py` 与 `tests/test_smoke_suite.py`：

1. **新增 `--tag <tag>` 过滤选项**（可重复指定，例如 `--tag m5`、`--tag host`、`--tag wsl`）：允许按标签筛选要运行的测试套件，与 `--list`、`--dry-run` 协同工作；未知 tag 给出清晰错误并退出非 0。
2. **注册 `m5_v18_hud_live` 可选套件**：
   - 将 `tests/m5_v18_hud_live.py` 以 `tags=["wsl", "m5", "optional"]` 注册到套件清单中（避免默认 `--wsl-full` 在未配置本地插件路径时误红，仅在显式 `--tag m5` 或传 `--include-optional` 时纳入运行，且自动从环境变量 `Z502_V18_ZPLUGIN` / `Z502_V18_OVERLAY_EG` 传参，未设置时清晰标 `SKIPPED` 或干跑提示）。
3. **更新 `tests/test_smoke_suite.py`**：
   - 覆盖 `--list` 包含 `m5_v18_hud_live`、`--tag m5 --dry-run` 过滤、未知 `--tag` 退出非 0，以及默认 `--wsl-full --dry-run` 保持不误触发可选插件用例。

## 2. 限制与交付

- **只允许修改**：`tools/run_smoke_suite.py`、`tests/test_smoke_suite.py`。
- 禁止修改 `qemu/`、`tools/m5_regression_runner.py`、`docs/`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_smoke_suite.py`，由总控在本机验收提交。
