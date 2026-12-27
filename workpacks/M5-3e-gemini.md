# Workpack M5-3e (Client Gemini #1) — `.zplugin` Metadata to Standard Patch-Map Converter (`tools/zplugin_to_patchmap.py`)

> **原则**：纯 Python 标准库工具，**无需 WSL 构建，不改任何已有文件**。如本机命令策略拦截，可直接把 2 个新增文件写入主仓 `tools/` 与 `tests/` 并回报沙盒单测结果。
> **工作区**：独立 worktree `../z502-c103-m5-3e`（分支 `m5/zplugin-converter`，基于最新 `main`）。

## 1. 目标

打通 **M5-3 真机 V1.1 合体插件上 QEMU 回归的最后一米**：编写一个只读解析工具 `tools/zplugin_to_patchmap.py`，将 Z50II 插件描述文件（`.zplugin.json` / `.zplugin` 清单，参考 `../z502-c102-qemu/plugins/z502-precapture-c103/releases/v1.1-combo-c15c30-battv18-20261215/` 只读结构）无损转换为本仓 `tools/apply_patch_map.py` 的标准 JSON patch-map 格式（含 `base_size`、`hunks[{name, offset, expect_hex, write_hex}]`），便于在 `.local/` 中自动合成隔离测试镜像，**绝不把任何插件二进制或固件字节提交进 Git**。

## 2. 只读参考文件

- `tools/apply_patch_map.py`（目标 JSON schema 权威定义）
- `../z502-c102-qemu/plugins/z502-precapture-c103/releases/v1.1-combo-c15c30-battv18-20261215/Z50II-C103-A2-PreCapture-ENABLE1-RAWONLY-V11-C15C30-BATT-V18.zplugin.json`（只读查看字段结构，严禁复制其内容到 Git）

## 3. 交付物与要求

1. **`tools/zplugin_to_patchmap.py`**：
   - CLI：`--input <zplugin_or_json>`、`--output <patch_map.json>`、`--base-size <N>`（可选，默认从 `config/firmware-c103.json` 读取 EG 大小 `80017781`）、`--summary`。
   - 支持解析 `.zplugin.json` 常见 patch 块结构（自动校验偏移合法、hex 长度偶对齐、无重叠块），输出与 `tools/apply_patch_map.py` 100% 兼容的标准 JSON patch-map。
2. **`tests/test_zplugin_to_patchmap.py`**（`tempfile.TemporaryDirectory()` 自包含主机单测，零二进制与真实插件内容入库）：
   - 构造合成 `.zplugin.json` 夹具 → 转换生成 patch-map → 直接调用 `tools/apply_patch_map.py` 在合成临时镜像上打补丁并验证输出字节与 SHA-256 精确匹配；
   - 验证非法 hex / 越界偏移 / 重叠块时清晰报错退出非 `0`。

## 4. 严格边界

- **严禁**修改任何已有文件（不改 `qemu/`、`tools/apply_patch_map.py`、`project/roadmap.json`、`dashboard/index.html`）。
- **严禁**提交任何 `.zplugin`、`.bin` 或真实插件数据到 Git。

## 5. 本地验证命令

```powershell
python -m unittest discover -s tests -p test_zplugin_to_patchmap.py -v
python tools/check_project.py
```
