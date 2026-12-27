# M6-3d (Gemini · 文档隐私清理)：清理 13 篇早期证据文档中的本机 Unix home 路径残留

## 背景（基于 `main@fdbfeed`）
- `M6-3b` 发布就绪审计发现 `docs/evidence/` 中有 13 篇早期证据文档在构建命令示例里残留了本机 Unix home 路径（如 `--subprojects` 后的 `/home/...` 绝对路径），会导致发布前 `tools/audit_release_readiness.py` 隐私路径检查判负。

## 任务目标（仅编辑 `docs/evidence/` 下命中的早期证据文档，不改动 `qemu/`、`tools/`、`tests/`、`project/roadmap.json`，不运行本机 git/wsl）
1. 参考 `docs/evidence/M6-3b-release-readiness-audit.md`（以及运行 `tools/audit_release_readiness.py` 的规则），逐一检查 `docs/evidence/` 下全部命中本机绝对路径的文档（约 12–13 篇）。
2. 仅将文档中残留的本机绝对路径（例如 `/home/<user>/...`、`F:\...`、`C:\Users\...`）替换为统一占位符（例如 `<SUBPROJECTS_DIR>`、`<QEMU_BUILD_DIR>` 或相对路径），**严禁改动任何技术地址、测试数据、哈希值或结论文字**。
3. 在沙盒中运行 `python3 tools/audit_release_readiness.py --repo .`（以及 `python3 -m unittest discover -s tests -p test_audit_release_readiness.py -v`），确认 `docs/evidence/` 下的隐私路径泄漏数降为 **0**，并汇报修改的文件清单与清理条数。
