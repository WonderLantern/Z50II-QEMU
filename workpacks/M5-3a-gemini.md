# Workpack M5-3a (Client Gemini #1) — v18 Four-Mode Battery HUD Frame ROI Audit Tool (`tools/m5_hud_audit.py`)

> **原则**：纯 Python 工具（标准库优先，支持原生 PPM P6 解析），**无需 WSL 构建，不改 `qemu/`、`tools/build.py`、`project/roadmap.json`**。若本机命令行策略拦截 `git`/`python`，可将交付文件写入 `..\z502-c103-m5-3a-stage\` 并回报沙盒单测结果由总控收编。
> **工作区**：独立 worktree `../z502-c103-m5-3a`（分支 `m5/v11-hud-audit`，基于最新 `main`）。

## 1. 目标

补齐 M5 里程碑「v18 四模电量百分比 HUD 显示」的自动化画面验收裁判，与已合入的 `tools/m5_plugin_audit.py`（负责 C15/C30 RAW-only 预拍 NEF 审计）形成完整 M5 双裁判闭环。

## 2. 参考文件

- `docs/evidence/M5-2a-v11-regression-spec.md`（v18 四模电量 HUD 规格）
- `tools/m5_plugin_audit.py`（CLI 风格与 JSON 报告约定）

## 3. 交付物与要求

1. **`tools/m5_hud_audit.py`**（纯 Python 标准库实现 PPM P6 解析，若装有 Pillow 则兼容 PNG）：
   - 支持读取 720×480 截图，校验尺寸精确为 `720×480` 且非全黑/纯色退化帧。
   - 支持 **stock vs patched ROI 差异比对**：给定 `--stock <ppm>`、`--patched <ppm>` 与 `--roi x,y,w,h`（默认内置 v18 电量图标所在 ROI，可 CLI 覆盖），计算 ROI 像素差异率、非黑前景像素数与全帧 SHA-256。
   - 支持 **四模批量校验（`--modes-json <manifest>` 或 `--mode-frame mode=path` 多次传入）**：
     - 校验 4 个视图模式（如 `view15`/`view16`/`view17`/`view18`）均提供有效 720×480 帧；
     - 校验各模式均不等于已知 Err 屏哈希（`--forbid-hash`）且彼此在 HUD 区域存在可区分像素差异（证明四模确实切换而非卡死同一帧）；
     - 输出 JSON 报告（`--json-out`），全部通过退出码 `0`，任一违规退出码 `1`。
2. **`tests/test_m5_hud_audit.py`**（`tempfile.TemporaryDirectory()` 动态生成合成 720×480 PPM P6 夹具，零二进制入库）：
   - 覆盖 PPM P6 解析、非 720×480 拒绝、纯黑帧拒绝；
   - 覆盖 stock vs patched ROI 差异正向通过与无差异（未打补丁）判负；
   - 覆盖四模批量校验正向通过、命中 `--forbid-hash`（Err 屏）判负、重复帧判负。

## 4. 严格边界

- **严禁**修改 `qemu/`、`tools/build.py`、`tools/m5_plugin_audit.py`、`tools/m4_capture_runner.py`、`z502_webui/`、`tools/run_smoke_suite.py`、`project/roadmap.json` 或 `dashboard/index.html`。
- **严禁**提交 `.local/` 或任何 `.ppm`/`.png` 二进制文件。

## 5. 本地验证命令

```powershell
python -m unittest discover -s tests -p test_m5_hud_audit.py -v
python tools/check_project.py
```

提交分支 `m5/v11-hud-audit`（或暂存至 `..\z502-c103-m5-3a-stage\`）并回报结果。
