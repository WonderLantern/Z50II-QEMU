# Workpack M5-3f · Gemini #1：将 `zplugin_to_patchmap.py` 集成到 `m5_regression_runner.py`

## 1. 目标（纯 Python 工具集成，不运行 WSL 构建）

目前仓库已具备：
- `tools/zplugin_to_patchmap.py`（将 `.zplugin` / `.zplugin.json` 转换为 `apply_patch_map.py` 所需的 patch-map JSON）
- `tools/apply_patch_map.py`（根据 patch-map JSON 离线合成临时补丁 EG 镜像）
- `tools/m5_regression_runner.py`（M5 回归总编排脚本）

本工单将三者串成一条命令：在 `tools/m5_regression_runner.py` 中新增 `--zplugin <path>` 参数，支持直接输入插件描述文件，由编排器在 `--out-dir` 内自动转换为临时 `patch-map.json` 并调用 `apply_patch_map.py` 合成临时补丁镜像。

## 2. 具体要求

1. **修改 `tools/m5_regression_runner.py`**：
   - 新增 `--zplugin <path>`（与现有的 `--patch-map` 互斥；同时传入时给出清晰错误并退出非 0）。
   - 当传入 `--zplugin` 时：
     - 调用 `tools/zplugin_to_patchmap.py`（或导入其核心函数）将输入转换为 `<out_dir>/derived-patch-map.json`；
     - 随后复用现有 `apply_patch_map.py` 链路将补丁应用到基础 EG 镜像副本（绝不修改原输入文件）；
     - 在最终 JSON 报告中记录 `zplugin_converted: true` 及转换出的 hunk 数量（不记录原始字节/私密路径）。
   - 保持 `--dry-run` 无需真实固件或真实插件即可完整跑通（使用合成临时夹具）。
2. **更新 `tests/test_m5_regression_runner.py`**：
   - 新增 `--zplugin --dry-run` 端到端通过单测（在 `tempfile.TemporaryDirectory()` 动态构造合成 `.zplugin.json` 与合成基础镜像，零二进制入库）。
   - 新增 `--zplugin` 与 `--patch-map` 互斥报错单测。
   - 新增损坏/非法 `.zplugin.json` 导致退出非 0 的负向单测。

## 3. 限制与交付

- **只允许修改**：`tools/m5_regression_runner.py`、`tests/test_m5_regression_runner.py`。
- 禁止修改 `qemu/`、`project/roadmap.json`、`dashboard/index.html`、`z502_webui/`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `unittest`，由总控在本机执行最终验收与提交。
