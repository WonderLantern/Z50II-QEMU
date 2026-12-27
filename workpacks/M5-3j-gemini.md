# Workpack M5-3j · Gemini #1：将实测 ROI `650,392,70,38` 与 `--stock-modes-json` 接入 `m5_regression_runner.py`

## 1. 目标（纯 Python，不运行 WSL 构建）

`M5-3i` 已将 `tools/m5_hud_audit.py` 的默认电池 ROI 更新为 Z50II 实测坐标 `650,392,70,38`，并新增了 `--stock-modes-json <manifest>` 四模逐帧 ROI 对比能力。请将其同步接入 `tools/m5_regression_runner.py` 与 `tests/test_m5_regression_runner.py`：

1. **对齐默认 ROI**：将 `tools/m5_regression_runner.py` 中的默认电池 ROI 对齐为 `650,392,70,38`（同时保留 CLI/manifest 覆盖能力）。
2. **支持 `stock_modes` 清单透传**：在 manifest 的 `hud` 段支持可选字段 `stock_modes`（或 `stock_modes_json`），若存在则在调用 `tools/m5_hud_audit.py` 时自动追加 `--stock-modes-json <path>`，并将 `per_mode_roi_diff` 摘要透传到最终 JSON 与 Markdown 报告中。
3. **更新 `--dry-run` 与单测**：在 `tests/test_m5_regression_runner.py` 中更新默认 ROI 断言并补充带 `stock_modes` 四模逐帧对比的端到端测试（全部在 `tempfile.TemporaryDirectory()` 中动态合成 720×480 PPM，零二进制入库）。

## 2. 限制与交付

- **只允许修改**：`tools/m5_regression_runner.py`、`tests/test_m5_regression_runner.py`。
- 禁止修改 `qemu/`、`tools/m5_hud_audit.py`、`tools/run_smoke_suite.py`、`docs/`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_m5_regression_runner.py`，由总控在本机验收提交。
