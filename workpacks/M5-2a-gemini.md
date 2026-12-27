# Workpack M5-2a (Client Gemini) — C1.03 V1.1 Combo Plugin Regression Spec & Automated Pre-Capture Audit Tool (`tools/m5_plugin_audit.py`)

> **原则**：纯 Python 工具 + Markdown 规格文档，**不修改 `qemu/`、`tools/build.py`、`project/roadmap.json`，不需要执行 WSL QEMU 构建**（Windows 本地运行 `python tools/check_project.py` 即可验证）。
> **工作区**：独立 worktree `../z502-c103-m5-2a`（分支 `m5/v11-audit-spec`，基于最新 `main`）。

## 1. 目标

面向 **M5 里程碑（C1.03 V1.1 合体插件回归测试床：C15/C30 RAW-only 预拍 + v18 四模电量 HUD）**，提前构建标准化的回归验收规格与离线自动审计裁判，确保后续 QEMU 打通实拍后可直接一键验真机同款 V1.1 插件。

## 2. 只读参考资料

1. `../z502-c102-qemu/plugins/z502-precapture-c103/`（只读浏览目录结构、`symbols/z50ii-c103.json` 及 `releases/v1.1-combo-c15c30-battv18-20261215/` 下的文档/README；**严禁复制任何 `.bin`/`.zplugin`/固件/私密文件到本仓**）
2. 本仓现有工具：
   - `tools/sd_export.py`（虚拟 SD 卡导出）
   - `tools/audit_media_c103.py`（DX `5600×3728` JPG / 14-bit HE NEF 审计）
   - `tools/eg_patch_check.py`（外挂补丁 EG 校验）

## 3. 交付物与要求

1. **回归规格文档 `docs/evidence/M5-2a-v11-regression-spec.md`**（≤ 90 行）：
   - 汇总 V1.1 合体插件在 C1.03 QEMU 上的核心验证矩阵：
     - **v18 四模电量 HUD**：4 种显示模式、关键符号/数据源（含 `0x0A03CAF3EC`）与画面预期。
     - **C15/C30 RAW-only 预拍阶梯**：`1+1`（2 张 NEF, 0 JPG）→ `3+1`（4 张 NEF, 0 JPG）→ `15+3`（18 张 NEF, 0 JPG）。
     - **异常边界**：半按取消（0 张落盘、无内存/缓冲泄漏）、提前全按、环形缓冲回卷（只保留最近 N 张预拍帧，序号连续无重复/损坏）。
   - 不包含任何固件原始字节、密钥或私密路径。
2. **自动化预拍审计裁判 `tools/m5_plugin_audit.py`**：
   - 复用 `tools/sd_export.py` 与 `tools/audit_media_c103.py`，支持 CLI：
     - `--input <dir_or_sd_img>`（支持直接审计导出目录或 FAT32 镜像）
     - `--scenario {1+1,3+1,15+3,cancel,early-full,wrap}`（内置每个场景的精确门槛：如 `15+3` 要求 `nef_count == 18` 且 `jpg_count == 0`、`cancel` 要求 `nef_count == 0` 且 `jpg_count == 0`、`1+1` 要求 `nef_count == 2` 且 `jpg_count == 0` 等）
     - 校验文件名编号连续性、每张 NEF 均通过 `5600×3728` 14-bit 容器结构审计、无零字节/损坏文件、无重复文件哈希（防止假连拍写入同一帧）。
     - `--json-out <path>` 输出结构化回归报告；全部满足退出码 `0`，任一违规退出码非 `0`。
3. **自包含主机单元测试 `tests/test_m5_plugin_audit.py`**：
   - 在 `tempfile.TemporaryDirectory()` 中动态构造合成夹具（严禁提交任何 `.NEF`/`.JPG`/`.img` 二进制到 Git），覆盖：
     - `1+1` / `3+1` / `15+3` / `cancel` 正向通过
     - 混入 1 张独立 JPG 时 `15+3` 判定失败（严守 RAW-only 0 JPG 约束）
     - 重复 SHA-256 帧或少 1 张 NEF 时判定失败
     - 错误分辨率（`6048×4032`）NEF 判定失败

## 4. 严格边界

- **严禁**修改 `qemu/`、`tools/build.py`、`z502_webui/`、`tools/run_smoke_suite.py`、`project/roadmap.json` 或 `dashboard/index.html`。
- **严禁**提交 `.local/`、`.zplugin`、`.NEF`、`.JPG`、`.img` 或固件文件。

## 5. 本地验证命令（Windows 直接跑，约 5 秒）

```powershell
python -m unittest discover -s tests -p test_m5_plugin_audit.py -v
python tools/check_project.py
```

验证全通过后在分支 `m5/v11-audit-spec` 提交并回报 commit hash、文件清单与真实输出。
