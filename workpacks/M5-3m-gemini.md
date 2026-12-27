# Workpack M5-3m · Gemini #2：为 `tools/m4_capture_runner.py` 新增 `--md-out` 报告输出与单测

## 1. 目标（纯 Python，不运行 WSL 构建）

目前 `tools/m5_plugin_audit.py`、`tools/m5_regression_runner.py`、`tools/worktree_audit.py`、`tools/run_smoke_suite.py` 均已统一支持 `--json-out` 与 `--md-out`。请为 `tools/m4_capture_runner.py` 补齐同样的 `--md-out <path>` 能力并更新 `tests/test_m4_capture_runner.py`：
1. **修改 `tools/m4_capture_runner.py`**：
   - 新增 `--md-out <path>` 参数，输出结构化 Markdown 拍照验收报告（包含 `scenario`、`verdict`、`capture_ok`、`liveview_recovered`、`export_ok`、`audit_ok`、`jpg_count`、`nef_count`、逐拍 HUD SHA-256 与耗时表，零私密绝对路径）。
   - 保持退出码语义不变（通过退出 `0`，失败退出 `1`，且失败时同样正常写出 `--md-out` 留档）。
2. **更新 `tests/test_m4_capture_runner.py`**：
   - 新增 `--md-out` 在 `--dry-run` 正向通过与 Err 屏失败两种情况下的单测校验（全部在 `tempfile.TemporaryDirectory()` 中运行，零二进制入库）。

## 2. 限制与交付

- **只允许修改**：`tools/m4_capture_runner.py`、`tests/test_m4_capture_runner.py`。
- 禁止修改其他任何文件。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_m4_capture_runner.py`，由总控在本机验收提交。
