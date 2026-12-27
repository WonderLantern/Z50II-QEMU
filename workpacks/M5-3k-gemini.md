# Workpack M5-3k · Gemini #2：`m5_regression_runner.py` 支持直接消费 `m5_v18_hud_live.py` 审计 JSON

## 1. 目标（纯 Python，不运行 WSL 构建）

`tests/m5_v18_hud_live.py` 已在真实 Z50II QEMU 10.2.4 上 100% 全绿 PASS，并输出结构化的 `hud-audit.json`（含 `view15..view18` 四模审计、起始 ROI 变化像素与 `UNMODELLED`/`Z63_STOP` 日志计数）。

请扩展 `tools/m5_regression_runner.py` 与 `tests/test_m5_regression_runner.py`：
1. **新增 `--v18-live-json <path>` 参数**（同时支持在 manifest 的 `hud` 段声明 `v18_live_json`）：
   - 直接读取并校验 `m5_v18_hud_live.py` 产出的实机审计 JSON（校验 `pass/verdict`、四模审计通过、`view15` ROI 变化 > 0、`UNMODELLED == 0` 且 `Z63_STOP == 0`），作为 `m5_regression_runner.py` 的 HUD 门禁输入，无需重复调用 `m5_hud_audit.py` 或重跑 QEMU；
   - 在最终 JSON 与 Markdown 报告中透传 `hud_source: "v18_live_json"`、ROI 差异统计与零停机确认。
2. **更新 `tests/test_m5_regression_runner.py`**：
   - 新增 `--v18-live-json` 正向通过单测（全在 `tempfile.TemporaryDirectory()` 构造合成 JSON，零二进制/私密路径入库）；
   - 新增负向单测：当 `v18_live_json` 中 `UNMODELLED > 0`、`Z63_STOP > 0` 或 ROI 变化为 `0` 时，总编排器判 `FAIL` 并退出非 `0`。

## 2. 限制与交付

- **只允许修改**：`tools/m5_regression_runner.py`、`tests/test_m5_regression_runner.py`。
- 禁止修改 `qemu/`、`tools/run_smoke_suite.py`、`docs/`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_m5_regression_runner.py`，由总控在本机验收提交。
