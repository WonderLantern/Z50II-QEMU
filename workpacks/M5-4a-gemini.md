# M5-4a (Gemini · 纯 Python 预检工具与单测)：M5 V1.1 合体插件回归实跑前一键预检器

## 背景（基于 `main@0efdf3a`）
- M4 一旦关门，主线将立即进入 M5（C1.03 V1.1 合体插件回归：v18 四模电量 HUD + C15/C30 RAW-only 预拍 `1+1` / `3+1` / `15+3` / `cancel` / `early-full` / `wrap`）。
- 仓库内已合入 `tools/m5_v11_full_verify.py`、`tools/m5_precapture_runner.py`、`tools/m5_plugin_audit.py`、`tools/m5_precapture_timing_audit.py`、`tools/m5_regression_matrix.py` 与 `tools/eg_patch_check.py`。
- 在进入真实 WSL QEMU 实跑前，需要提前核对上述 6 个 M5 工具之间的 CLI 参数/JSON schema 契约是否完全对齐，并建立一个零副作用的实跑前预检器。

## 任务目标（纯新建 3 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\`，不改现有文件、不运行本机 git/wsl）
1. `tools/m5_preflight_check.py`：
   - 支持 `--repo <dir>`、`--stock-eg <path>`（可选）、`--patched-eg <path>`（可选）、`--scenario-plan`、`--dry-run`、`--json-out <path>`、`--md-out <path>`。
   - 检查所有 6 个 M5 工具脚本存在性、可执行入口与关键 CLI 参数契约（`--scenario`、`--json-out`、`--eg-patch` 等）；
   - 当提供 `--stock-eg` 与 `--patched-eg` 时，校验二者等长（`80,017,781` B 或指定长度）、非全零、计算差异字节数与差异偏移区间（不输出任何固件原始字节），确认补丁镜像有效；
   - 生成完整的 6 场景（`1+1` / `3+1` / `15+3` / `cancel` / `early-full` / `wrap`）+ v18 四模电量 HUD 执行计划清单（JSON + Markdown），全绿返回 `0`，任一缺失/不匹配返回 `1`。
2. `tests/test_m5_preflight_check.py`：
   - 使用 `tempfile.TemporaryDirectory()` 合成小尺寸 stock/patched 夹具（零二进制入库），覆盖 `--dry-run` 全绿、工具缺失判负、长度不匹配/全零/无差异补丁判负、差异区间统计正确性、JSON 与 Markdown 报告导出校验（≥ 8 项单测）。
3. `docs/evidence/M5-4a-v11-preflight-audit.md`（≤ 50 行）：
   - 交叉审计现有 6 个 M5 工具的 CLI 参数、输出 JSON 字段与 `M5-2a-v11-regression-spec.md` 的一致性，列出已对齐项与任何需要实跑前注意的参数细节。

## 验收
- 沙盒运行 `python3 -m unittest discover -s tests -p test_m5_preflight_check.py -v` 全绿。
