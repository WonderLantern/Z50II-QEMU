# M5-3b 工具链加固证据：外部 14-bit NEF 解码、隐私门禁与多场景编排

- 基线：`main@4630e0a` · 分支：`m5/v11-toolchain-hardening` · 对照：`docs/evidence/M5-4a-v11-preflight-audit.md`
- 变更范围：仅修改 `tools/m5_*.py`、`tests/test_m5_*.py` 与本证据文档；未触碰 `qemu/`、`z502_webui/`、`tests/m5_*.py`、`project/roadmap.json` 与 `dashboard/index.html`。

## 1. 3 处实跑前缺口闭环

1. **外部 14-bit HE NEF 像素解码（`tools/m5_plugin_audit.py`）**：
   - 修复 `--nef-decoder-exe <path>` 传入时默认 `nef_decoder="none"` 导致 `tools/audit_media_c103.py` 跳过外部解码的缺口，强制切换为 `external` 协议（`INPUT.NEF OUTPUT.u16le`）。
   - 开启 `--require-nef-pixels` 后，`1+1 / 3+1 / 15+3 / early-full / wrap` 每张落盘 `.NEF` 均强制校验 `pixel_decode_pass == True`；`cancel` 场景 0 文件保持 PASS。
2. **路径隐私门禁闭环（`tools/m5_v11_full_verify.py` & `tools/m5_regression_matrix.py`）**：
   - `m5_v11_full_verify.py` 落盘 JSON 与渲染 Markdown 前统一经 `tools/m5_report_sanitizer.py` 递归归一化仓库内相对路径并脱敏外部宿主机绝对路径（不泄露 `/home/`、`/mnt/`、`/Users/` 或 Windows 盘符路径）。
   - `m5_regression_matrix.py` 补充通用 Windows 盘符与 `/mnt/<drive>/`、`/Users/` 扫描回退规则，兼容既有 4 项专项规则；`m5_v11_full_verify.py` 产出 JSON 直通 `--v11-json` 时 `Privacy Leak Gate` 100% PASS。
3. **多场景独立镜像与时间线兼容（`tools/m5_v11_full_verify.py` & `tools/m5_precapture_runner.py`）**：
   - 新增 `--scenario-sd-map <json_or_k=v>`（支持 JSON 文件、内联 JSON 或逗号分隔 `k=v`），支持为 6 场景分别绑定独立 SD 镜像或已导出目录。
   - 透传 `--nef-decoder-exe` 与 `--require-nef-pixels` 至 `m5_precapture_runner.py` -> `m5_plugin_audit.py`。
   - 新增 `--timing-json` / `--timing-audit-json` 与 `normalize_timing_audit_report()`，兼容解析 `tools/m5_precapture_timing_audit.py` 的 `passed` / `violations` / `schema_version` 字段。

## 2. 单测与本地验收命令

- 新增单测覆盖：`tests/test_m5_plugin_audit.py`（6 场景外部解码 + 缺解码器/均匀像素/异常退出负例）、`tests/test_m5_v11_full_verify.py`（`--scenario-sd-map` 镜像+目录、像素透传、`timing_audit` 兼容、隐私串联）、`tests/test_m5_regression_matrix.py`（通用路径拦截与 `dry-run` 端到端直通）。
- 本地复验命令：

```powershell
python tools/check_project.py
python tools/audit_release_readiness.py --repo . --strict
```
