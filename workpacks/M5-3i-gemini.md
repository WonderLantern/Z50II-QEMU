# Workpack M5-3i · Gemini #1：对齐 `m5_hud_audit.py` 实测电池 ROI `650,392,70,38` 与四模逐帧对比

## 1. 目标（纯 Python，不运行 WSL 构建）

`M5-3g` 在真实 Z50II QEMU 10.2.4 上实测确认：
- Z50II 720×480 拍摄 HUD 中电池图标条带的精确 ROI 坐标是 **`650,392,70,38`**（旧默认值 `560,448,150,32` 落在右下角剩余张数区域）。

请更新 `tools/m5_hud_audit.py` 与 `tests/test_m5_hud_audit.py`：
1. 将默认电池 ROI 更新为 `650,392,70,38`（同时保持 `--roi x,y,w,h` 可覆盖，向后兼容已有调用方）。
2. 新增可选参数 `--stock-modes-json <manifest>`（与现有的 `--modes-json` 配合使用）：当同时提供基准 4 视图清单与覆盖 4 视图清单时，对每个视图（`view15..view18`）逐一计算 ROI 像素差异数、差异率与非黑前景像素，并在 JSON 报告中输出 `per_mode_roi_diff` 字典（不破坏现有 `--stock`/`--patched` 单帧对比接口）。
3. 更新 `tests/test_m5_hud_audit.py` 覆盖新默认 ROI `650,392,70,38` 与 `--stock-modes-json` 四模逐视图对比的正负向单测（全部在 `tempfile.TemporaryDirectory()` 中动态合成 720×480 PPM，零二进制入库）。

## 2. 限制与交付

- **只允许修改**：`tools/m5_hud_audit.py`、`tests/test_m5_hud_audit.py`。
- 禁止修改 `qemu/`、`z502_webui/`、`docs/`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的两个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `test_m5_hud_audit.py`，由总控在本机验收提交。
