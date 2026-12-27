# M5-4a 预检审计：6 个 M5 工具契约与 `M5-2a` 回归规格交叉核对

- 基线：`main@0efdf3a` · 对照规格：`docs/evidence/M5-2a-v11-regression-spec.md` · 预检器：`tools/m5_preflight_check.py`

## 1. 现有 6 个 M5 工具 CLI 与 JSON 契约矩阵

| 工具脚本 | 关键 CLI 参数 | JSON Schema / 裁决键 | 与 `M5-2a` 对齐状态 |
| --- | --- | --- | --- |
| `tools/m5_v11_full_verify.py` | `--scenarios`（逗号分隔）、`--qmp-socket`、`--sd-image`、`--v18-live-json`、`--zplugin`、`--dry-run`、`--json-out`、`--md-out` | `z502-c103-m5-v11-full-verify/1`；`M5_DOD_PASS` / `pass` / `verdict` / `stages` / `errors` | 已对齐 6 场景与 v18 四模；注意 `--scenarios` 为复数 |
| `tools/m5_precapture_runner.py` | `--scenario`（单场景）、`--qmp-socket`、`--sd-image`、`--expected-nef`、`--dry-run`、`--json-out`、`--md-out` | `z502-c103-m5-precapture-report/1`；`pass` / `pre_hud_ok` / `shutter_ok` / `post_hud_ok` / `export_ok` / `audit_ok` / `audit` | 已对齐 6 场景、5600×3728 几何与 0 JPG 门槛 |
| `tools/m5_plugin_audit.py` | `--input`、`--scenario`、`--expected-nef`、`--expected-geometry`、`--nef-decoder`、`--json-out`、`--md-out` | 无 `schema` 键；`pass` / `nef_count` / `jpg_count` / `sequence_contiguous` / `unique_sha256_count` / `duplicate_hashes` / `errors` | 完全匹配 `M5-2a` §2-§4（支持目录与 raw/qcow2 SD） |
| `tools/m5_precapture_timing_audit.py` | `--trace`、`--scenario`（可选）、`--json-out`、`--md-out` | `schema_version="m4-5y-v2"`；`status` / `passed` / `checks` / `counts` / `violations` | 6 场景计数与 FIFO/去重一致；字段命名与其他 3 工具不同 |
| `tools/m5_regression_matrix.py` | `--m4-json`、`--hud-json`、`--v11-json`、`--hud-diff-json`、`--allow-partial`、`--json-out`、`--md-out` | `z502-c103-m5-regression-matrix/1`；`verdict` / `pass` / `privacy_clean` / `gates` / `matrix_rows` / `errors` | 覆盖 6 场景 + `view15..view18` + 隐私路径扫描门禁 |
| `tools/eg_patch_check.py` | `--eg-patch <path>` | 纯文本 stdout（无 `--json-out`）；校验 `80,017,781` B、非全零及 SHA-256 | 对齐 `config/firmware-c103.json` EG 校验规则 |

## 2. 已对齐项与实跑前注意事项

- **已对齐项**：6 场景名（`1+1` / `3+1` / `15+3` / `cancel` / `early-full` / `wrap`）、RAW-only（`max_jpg=0`）、DX `5600×3728` 几何、序号连续性、SHA-256 去重与 v18 四模（`view15..view18`）在全部工具中一致。
- **注意 1（路径隐私门禁）**：`m5_v11_full_verify.py` 会在 JSON 中写入解析后的 `out_dir` / `json_out` 绝对路径；若直接喂给 `m5_regression_matrix.py --v11-json`，位于 `/home/`、`/mnt/`、`<WIN_USER_DIR>` 或 `<LOCAL_WORKSPACE_DIR>` 下的路径会触发 `Privacy Leak Gate` 判负。实跑汇总前应使用相对路径或将输出置于脱敏目录。
- **注意 2（参数名与裁决字段差异）**：`m5_v11_full_verify.py` 使用 `--scenarios`（复数）且仅支持单 `--sd-image` 透传，逐场景独立 SD 镜像实跑应调用 `m5_precapture_runner.py --scenario <name>`；`m5_precapture_timing_audit.py` 使用 `passed` / `violations` / `schema_version` 而非 `pass` / `errors` / `schema`，下游脚本解析时需区分。
- **注意 3（EG 补丁校验）**：`eg_patch_check.py` 仅输出文本摘要；进入 WSL QEMU 前建议先运行 `tools/m5_preflight_check.py --stock-eg <stock> --patched-eg <patched> --scenario-plan --json-out <out.json>`，同步校验 6 工具契约与补丁差异偏移区间（不泄露原始固件字节）。

## 3. 预检命令与单测验证

```bash
python3 tools/m5_preflight_check.py --dry-run --scenario-plan --md-out .local/runs/m5-preflight.md
python3 -m unittest discover -s tests -p test_m5_preflight_check.py -v
```
