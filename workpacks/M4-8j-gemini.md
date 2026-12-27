# M4-8j (Gemini · 发布自检清零)：修复 `audit_release_readiness.py` 剩余 4 处伪链接与 101 处正则误报/残留

## 背景（基于 `main@eefedf5`）
- 本机运行 `python tools/audit_release_readiness.py --repo .` 最新输出：
  - `roadmap_dashboard_sync`: PASS
  - `tools_test_coverage`: **PASS (41/41 = 100.0%)**
  - `release_bundle_config`: PASS (4/4)
  - `markdown_relative_links`: FAIL (4 broken)
  - `privacy_and_binary_scan`: FAIL (101 private path leak(s))

## 任务目标（不改动 `qemu/`、`project/roadmap.json`，不运行本机 git/wsl）
1. 在沙盒运行 `python3 tools/audit_release_readiness.py --repo . --json-out /tmp/rr.json` 查看这 4 处 `broken` 链接与 101 处 `private path leak(s)` 的精确文件与行号。
2. 分类精准修复：
   - 对文档中真实的本机绝对路径残留（若有）做占位符脱敏；
   - 对 4 处 Markdown 伪链接（如寄存器记法 `[root+4](D1)` 等）改为行内反引号包裹，或修正真实笔误链接；
   - 对 `tools/audit_release_readiness.py` 自身扫描规则：合理跳过守卫/脱敏测试脚本中作为断言输入或正则模式的示例路径（或在扫描器中对明确标记的测试/守卫样本防误报），同时确保真实路径泄漏依然 100% 被拦截！
3. 同步确保 `tests/test_audit_release_readiness.py` 全部通过，且在沙盒中运行 `python3 tools/audit_release_readiness.py --repo . --strict` **退出码为 0（5/5 全 PASS）**！
