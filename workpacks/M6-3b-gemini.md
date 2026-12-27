# M6-3b (Gemini · 纯 Python 发布自检工具与单测)：发布前全仓文档、隐私与测试覆盖审计器

## 背景（基于 `main@0efdf3a`）
- 项目核心进度已达 77.3%，在 M4/M5 收官后将使用 `tools/release_bundle.py --zip` 打包发布 `z502-c103-qemu`。
- 为确保发布包严格遵守防泄密纪律（零私密路径、零固件字节/密钥）、文档链接无死链、`project/roadmap.json` 与 `dashboard/index.html` 一致、以及 `tools/*.py` 均有对应测试覆盖，需要一个独立的发布就绪审计工具。

## 任务目标（纯新建 3 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\`，不改现有文件、不运行本机 git/wsl）
1. `tools/audit_release_readiness.py`：
   - 支持 `--repo <dir>`、`--json-out <path>`、`--md-out <path>`、`--strict`。
   - 执行 5 项纯静态只读检查：
     1. **隐私/路径泄漏扫描**：扫描跟踪的 `docs/`、`tools/`、`tests/`、`qemu/`、`README.md`（跳过 `.local/` 与 `.git/`），检测是否出现绝对本机路径（如 `C:\Users\`、`F:\`、`/home/a/`）或疑似固件二进制大文件（> 256 KiB 的非文本文件）；
     2. **Markdown 内部相对链接有效性**：检查 `README.md` 与 `docs/*.md` 中相对路径链接指向的文件是否真实存在；
     3. **Roadmap 与 Dashboard 同步检查**：检查 `project/roadmap.json` 可解析、`updated_at` 与任务总数合法、且 `dashboard/index.html` 存在并包含关键里程碑 ID（M0..M6）；
     4. **工具-单测覆盖清单**：枚举 `tools/*.py`，统计哪些已有对应 `tests/test_*.py` 引用或命名匹配，输出覆盖率报告（非 `--strict` 下仅告警，`--strict` 下可按阈值检查）；
     5. **Release Bundle 配置检查**：核对 `tools/release_bundle.py` 存在且排除规则覆盖 `.local`、`*.bi`、`*.bin`、`*.img`。
   - 全部核心检查通过返回 `0`，任一硬违规返回 `1`。
2. `tests/test_audit_release_readiness.py`：
   - 基于 `tempfile.TemporaryDirectory()` 合成迷你仓库夹具（零二进制入库），覆盖全绿正例、私密路径泄露判负、死链检测判负、大体积二进制文件判负、roadmap 缺失/损坏判负、JSON 与 Markdown 报告导出（≥ 8 项单测）。
3. `docs/evidence/M6-3b-release-readiness-audit.md`（≤ 45 行）：
   - 对当前 `z502-c103-qemu` 仓库静态核对一次，汇总发现的死链、路径残留（若有）与工具测试覆盖率现状。

## 验收
- 沙盒运行 `python3 -m unittest discover -s tests -p test_audit_release_readiness.py -v` 全绿。
