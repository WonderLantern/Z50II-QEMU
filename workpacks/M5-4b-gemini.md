# M5-4b (Gemini · 纯 Python 工具与单测)：M5 报告路径脱敏器 `tools/m5_report_sanitizer.py`

## 背景（基于 `main@fdbfeed`）
- `M5-4a` 交叉审计提前发现：`tools/m5_v11_full_verify.py` 产出的 JSON 报告中包含解析后的本机绝对路径（如 `C:\Users\...`、`F:\...`、`/home/...`、`/mnt/...`），若直接喂给 `tools/m5_regression_matrix.py --v11-json` 会触发其 `Privacy Leak Gate` 判负。

## 任务目标（纯新建 2 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\`，不改动现有文件、不运行本机 git/wsl）
1. `tools/m5_report_sanitizer.py`：
   - 支持 `--in <input.json>`、`--out <output.json>`（可原地写或写新文件）、`--repo-root <dir>`（可选，默认当前目录）、`--check-only`（只检不改，有未脱敏路径返回 1，干净返回 0）。
   - 递归遍历 JSON 中所有字符串值：
     - 若路径落在 `--repo-root` 之下，归一化为 POSIX 风格相对路径（如 `.local/runs/m5/report.json`）；
     - 若命中其他本机绝对路径特征（Windows 盘符 `X:\` / `X:/`、`/home/<user>/`、`/Users/<user>/`、`/mnt/<drive>/`），替换为 `<REDACTED_PATH>/<basename>`（保留文件名便于排障，彻底消除本机用户名与盘符）；
     - 保留所有非路径字段、数值、布尔值、SHA-256 与结构不变。
2. `tests/test_m5_report_sanitizer.py`（基于 `tempfile.TemporaryDirectory()`，≥ 8 项单测）：
   - 覆盖仓库内绝对路径转相对路径、外部 Windows/Linux/WSL 路径脱敏、`--check-only` 正反例、嵌套列表/字典递归处理、以及**将脱敏后的模拟 `v11` JSON 直接喂给 `tools/m5_regression_matrix.py` 验证 `privacy_clean=True`** 的集成测试！
3. 在沙盒运行 `python3 -m unittest discover -s tests -p test_m5_report_sanitizer.py -v` 全绿后汇报结果。
