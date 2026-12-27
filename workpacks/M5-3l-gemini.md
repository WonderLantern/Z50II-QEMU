# Workpack M5-3l · Gemini #2：为 `tools/m5_plugin_audit.py` 新增 `--md-out` 审计报告输出与单测

## 1. 目标（纯 Python，不运行 WSL 构建）

扩展 M5 C15/C30 预拍审计裁判 `tools/m5_plugin_audit.py` 及其单测 `tests/test_m5_plugin_audit.py`：
1. **新增 `--md-out <path>` 参数**：
   - 将场景审计结果（`scenario`、`verdict`、`jpg_count`、`nef_count`、`geometry`、序号连续性、SHA-256 去重与违规列表）导出为结构化 Markdown 报告（与 `m5_regression_runner.py` 风格一致，零私密绝对路径与固件原始字节）；
   - 保持现有退出码语义不变（全通过退出 `0`，任一违规退出 `1`，且失败时同样正常写出 `--md-out` 以便留档排查）。
2. **更新 `tests/test_m5_plugin_audit.py`**：
   - 新增 `--md-out` 在正向（`15+3` PASS）与负向（混入 1 张 JPG FAIL）两种情况下的完整校验单测（全部在 `tempfile.TemporaryDirectory()` 中运行，零二进制入库）。

## 2. 限制与交付

- **只允许修改**：`tools/m5_plugin_audit.py`、`tests/test_m5_plugin_audit.py`。
- 禁止修改其他任何文件。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_m5_plugin_audit.py`，由总控在本机验收提交。
