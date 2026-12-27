# M6-3c (Gemini · 纯 Python 单测)：补齐 `tools/nand_provision_c103.py` 单元测试，实现全仓工具 100% 测试覆盖

## 背景（基于 `main@fdbfeed`）
- `M6-3b` 发布就绪审计显示，全仓 38 个 `tools/*.py` 已有 37 个被 `tests/test_*.py` 覆盖（97.4%），唯一缺口是 `tools/nand_provision_c103.py`。

## 任务目标（纯新建 1 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\tests\test_nand_provision_c103.py`，不改动任何现有文件、不运行本机 git/wsl）
1. 阅读 `tools/nand_provision_c103.py`，理解其 CLI 参数、输入校验、分区/镜像生成逻辑与错误处理。
2. 编写自包含单测 `tests/test_nand_provision_c103.py`（使用 `tempfile.TemporaryDirectory()` 构造轻量合成输入，零二进制文件入库，≥ 8 项测试）：
   - 覆盖正常灌装/输出生成、参数解析、缺失输入文件判负、非法/截断固件输入判负、输出目录自动创建或防覆盖保护、关键元数据/偏移计算校验等核心分支。
3. 在沙盒运行 `python3 -m unittest discover -s tests -p test_nand_provision_c103.py -v` 确认全绿并汇报结果。
