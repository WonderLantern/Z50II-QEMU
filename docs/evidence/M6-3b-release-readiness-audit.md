# M6-3b 发布就绪静态审计报告

- **日期**：2026-12-25 | **范围**：`z502-c103-qemu` 全仓纯静态只读核对（零 git/wsl 写操作）
- **新增工具与单测**：`tools/audit_release_readiness.py`、`tests/test_audit_release_readiness.py`
- **沙盒验收**：`python3 -m unittest discover -s tests -p test_audit_release_readiness.py -v` **10/10 PASS**（0.057s）

## 1. 五项静态检查汇总

| # | 检查项 | 现状 | 关键统计与发现 |
| --- | --- | --- | --- |
| 1 | 隐私路径与大体积二进制 | **需清理** | 跟踪目录 `docs/tools/tests/qemu` 无 >256 KiB 二进制；但 `docs/evidence/` 有 13 篇早期记录含 `--subprojects` 本机 Unix home 路径，`tools/` 4 个守卫脚本含检测正则字面量 |
| 2 | Markdown 内部相对链接 | **PASS** | `README.md`（16 处）与 `docs/*.md`、`docs/evidence/*.md` 文档互链全部有效，**0 处死链** |
| 3 | Roadmap 与 Dashboard 同步 | **PASS** | `project/roadmap.json`（`updated_at=2026-12-25`，25 任务，M0–M6）与 `dashboard/index.html` 内嵌 `STATE` 完全一致 |
| 4 | `tools/*.py` 单测覆盖清单 | **WARN (97.4%)** | **37/38** 已由 `tests/test_*.py` 覆盖（超过 `--strict` 默认 80% 门槛）；仅 1 项待补测 |
| 5 | `release_bundle.py` 排除规则 | **PASS** | `tools/release_bundle.py` 存在且覆盖 `.local`、`*.bi`、`*.bin`、`*.img` 全部 4 项规则 |

## 2. 重点发现项与发布前建议

1. **私密路径残留（硬门禁）**：
   - `docs/evidence/` 中 `M0-6-coldboot.md`、`M1-2-mcu-handshake.md`、`M1-4-inputs.md`、`M2-1-scanout.md`、`M2-3-menu-regression.md`、`M2-3d-wsl-regression-baseline.md`、`M3-3-liveview-sd.md`、`M3-4c-pa8-exti8-verify.md`、`M3-4d-g8-a3-12-verify.md`、`M4-1i-pc5-shutdown.md`、`M4-5w-lens-profile-and-reset-pass.md`、`M5-1-battery.md` 的构建命令示例残留本机 Unix home 路径，发布前应替换为 `<SUBPROJECTS_DIR>` 占位符。
   - `tools/release_bundle.py`、`tools/m5_regression_matrix.py`、`tools/verify_all_pipelines.py`、`tools/workpack_status.py` 在注释或脱敏正则中包含示例路径字面量，非真实泄密但会触发纯静态正则告警；建议改用动态拼接或占位符消除误报。
2. **工作区未跟踪大文件提示**：
   - 仓库根目录存在 32 MiB 的 `dramdump.bin`（已被 `.gitignore` 的 `*.bin` 忽略且不在扫描子目录内），打包前确认勿误入发布归档。
3. **单测覆盖缺口**：
   - 唯一未匹配 `tests/test_*.py` 的工具为 `tools/nand_provision_c103.py`（37/38 = 97.4%），可按需补充合成临时目录单测以达 100%。
4. **Markdown 伪链接提示**：
   - 少数早期证据文档含寄存器记法（如 `[root+4](D1)`、`[state+0x2c](PE13)`），建议以行内反引号包裹以免被通用 Markdown 链接检查器误判为相对路径。

## 3. 复现命令

```bash
python3 tools/audit_release_readiness.py --repo . --json-out .local/audit.json --md-out .local/audit.md --strict
python3 -m unittest discover -s tests -p test_audit_release_readiness.py -v
```
