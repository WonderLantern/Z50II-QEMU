# Workpack M6-1c · Gemini #2：WebUI 新增 Z50II 模式拨盘切换控件

## 1. 目标（纯 Python / HTML，不运行 WSL 构建）

为 `z502_webui/` 控制台增加 Z50II 9 档模式拨盘切换功能，对接 QEMU 的 `/machine` `mcu-mode-adc` 属性（由并行工单 `M4-1e` 开放）。

## 2. Z50II 9 档模式拨盘映射（与 `M3-3v` 实测表一致）

| 模式 | ADC1 CH1 值 |
|---|---:|
| `P` | `118` (`0x076`) |
| `S` | `490` (`0x1EA`) |
| `A` | `1010` (`0x3F2`) |
| `M` | `1531` (`0x5FB`) |
| `U3` | `2034` (`0x7F2`) |
| `U2` | `2535` (`0x9E7`) |
| `U1` | `3048` (`0xBE8`) |
| `SCN` | `3571` (`0xDF3`) |
| `AUTO` | `3964` (`0xF7C`) |

## 3. 具体要求

1. **修改 `z502_webui/server.py`**：
   - 定义上述 `MODE_DIAL_ADC` 常量表。
   - 新增 `POST /api/mode`：
     - 接受 JSON `{"mode": "M"}`（不区分大小写）或 `{"adc": 1531}`（范围 `0..4095` 整数）；非法模式或越界值返回 HTTP `400`。
     - 实机模式调用 QMP `qom-set /machine mcu-mode-adc <int>`；`--dry-run` 模式仅更新内存状态，返回 HTTP `200` 及 `{"ok": true, "mode": ..., "adc": ...}`。
   - 在 `GET /api/status` 返回体中补充当前 `mode` 与 `mode_adc` 字段。
2. **修改 `z502_webui/gui.html`**：
   - 在机身控制区域新增紧凑的“模式拨盘”按钮组或下拉选择器（`P / S / A / M / U1 / U2 / U3 / SCN / AUTO`），点击即调用 `POST /api/mode` 并高亮当前选中档位。
3. **更新 `tests/test_webui.py`**：
   - 新增测试覆盖：`POST /api/mode` 按名称切换 `M` / `AUTO`、按数值切换、非法模式/越界 ADC 返回 `400`、`GET /api/status` 反映更新后的 `mode` 与 `mode_adc`，以及 `gui.html` 包含模式拨盘控件。

## 4. 限制与交付

- **只允许修改**：`z502_webui/server.py`、`z502_webui/gui.html`、`tests/test_webui.py`。
- 禁止修改 `qemu/`、`tools/`、`project/roadmap.json`、`dashboard/index.html`。
- 如本机命令行策略阻止执行 `git` / `python`，请直接将更新后的三个文件写入 `F:\qwen3.8\nikonea\z502-c103-qemu\` 并在沙盒中跑通 `unittest`，由总控在本机执行最终验收与提交。
