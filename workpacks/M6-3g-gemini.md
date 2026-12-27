# Workpack M6-3g · Gemini #1：为 `tools/worktree_audit.py` 新增 `--md-out` 报告输出与单测

## 1. 目标（纯 Python，不运行 WSL 构建）

扩展刚合入的只读工作树安全审计工具 `tools/worktree_audit.py` 及其单测 `tests/test_worktree_audit.py`：
1. **新增 `--md-out <path>` 参数**：
   - 将审计结果导出为清晰可读的 Markdown 报告，包含概览统计（`base`, `non_main`, `safe_to_prune`, `dirty_protected`, `unmerged_protected`, `keep_protected`）以及按状态分组的表格（分支名、相对/展示路径、分类、原因）；
   - 保持严格只读属性（绝不执行任何 `git worktree remove` 或写操作到仓库）。
2. **更新 `tests/test_worktree_audit.py`**：
   - 覆盖 `--md-out` 生成文件存在性、包含全部状态分类与原因、绝不遗漏 `dirty_protected` 警示，且与 `--json-out` / `--emit-ps1` 协同工作。

## 2. 限制与交付

- **只允许修改**：`tools/worktree_audit.py`、`tests/test_worktree_audit.py`。
- 禁止修改其他任何文件。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_worktree_audit.py`，由总控在本机验收提交。
