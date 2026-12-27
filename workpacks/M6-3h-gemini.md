# Workpack M6-3h · Gemini #1：同步 `docs/USER-GUIDE.md` 的 `--md-out` 报告能力与链接单测

## 1. 目标（纯文档与 Python 链接单测，不运行 WSL 构建）

`51bb5c7` 已为 `tools/worktree_audit.py` 与 `tools/m5_plugin_audit.py` 补齐 `--md-out` Markdown 报告输出能力，`4c1b911` 新增了 `docs/evidence/M2-3d-wsl-regression-baseline.md` 全套回归基线。请同步更新 `docs/USER-GUIDE.md` 与 `tests/test_docs_links.py`：
1. 在 `docs/USER-GUIDE.md` 中补充 `tools/worktree_audit.py --md-out` 和 `tools/m5_plugin_audit.py --md-out` 的示例命令，并更新自动化回归章节说明 `run_smoke_suite.py --wsl-full` 现含 15 个 WSL 套件与 `--tag` 过滤。
2. 更新 `tests/test_docs_links.py` 覆盖上述新 CLI 参数/文档段落断言，保持行数上限、路径存在性与零泄密扫描全部通过。

## 2. 限制与交付

- **只允许修改**：`docs/USER-GUIDE.md`、`tests/test_docs_links.py`。
- 禁止修改其他任何文件。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_docs_links.py`，由总控在本机验收提交。
