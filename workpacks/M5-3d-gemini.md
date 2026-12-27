# Workpack M5-3d (Client Gemini #2) — M5 V1.1 Combo End-to-End Regression Orchestrator (`tools/m5_regression_runner.py`)

> **原则**：纯 Python 编排与汇总工具，**无需 WSL 构建，不改 `qemu/`、`tools/build.py`、`tools/m5_hud_audit.py`、`tools/m5_plugin_audit.py`、`tools/run_smoke_suite.py`、`project/roadmap.json`**。如本机命令行策略拦截，可直接将 2 个新增文件写入主仓 `tools/` 与 `tests/`（或暂存目录）并回报沙盒单测结果。
> **工作区**：独立 worktree `../z502-c103-m5-3d`（分支 `m5/regression-orchestrator`，基于最新 `main`）。

## 1. 目标

将已合入的 M5 三大核心工具——`tools/eg_patch_check.py`、`tools/m5_hud_audit.py`（v18 四模电量 HUD 裁判）与 `tools/m5_plugin_audit.py`（C15/C30 RAW-only 预拍阶梯裁判）——串联为一个统一的 **M5 端到端回归编排与放行报告生成器 `tools/m5_regression_runner.py`**，输出面向真机刷写前门槛的 Markdown + JSON 综合放行报告。

## 2. 只读参考文件

- `docs/evidence/M5-2a-v11-regression-spec.md`
- `tools/eg_patch_check.py`
- `tools/m5_hud_audit.py`
- `tools/m5_plugin_audit.py`

## 3. 交付物与要求

1. **`tools/m5_regression_runner.py`**：
   - CLI 参数：
     - `--manifest <json>`（描述本次回归的待测补丁 EG、四模 HUD 截图路径与 `1+1`/`3+1`/`15+3`/`cancel`/`wrap` 各场景导出目录/SD 镜像）
     - `--dry-run`（在临时目录动态合成完整正向夹具，串联调用 `eg_patch_check`、`m5_hud_audit` 与 `m5_plugin_audit` 跑完全部阶梯，便于 Windows 本地单测与演示）
     - `--json-out <path>` 与 `--md-out <path>`（输出带每项子门禁状态、耗时、失败原因的综合放行报告；全部通过输出 `VERDICT: PASS` 并退出 `0`，任一门禁失败输出 `VERDICT: FAIL` 并退出 `1`）
2. **`tests/test_m5_regression_runner.py`**（`tempfile.TemporaryDirectory()` 自包含主机单测，零二进制入库）：
   - 验证 `--dry-run` 全门禁通过并同时生成合法 JSON 与 Markdown 报告（含 `VERDICT: PASS`）；
   - 验证当任一子门禁失败（如 `15+3` 混入 1 张 JPG、或四模 HUD 命中 Err 屏哈希、或 EG 补丁截断损坏）时，总编排器准确标出失败项、输出 `VERDICT: FAIL` 并返回非 `0` 退出码。

## 4. 严格边界

- **严禁**修改 `qemu/`、`tools/build.py`、`tools/m5_hud_audit.py`、`tools/m5_plugin_audit.py`、`tools/eg_patch_check.py`、`tools/launch_z502.py`、`project/roadmap.json` 或 `dashboard/index.html`。
- **严禁**提交 `.local/` 或任何二进制文件。

## 5. 本地验证命令

```powershell
python -m unittest discover -s tests -p test_m5_regression_runner.py -v
python tools/check_project.py
```
