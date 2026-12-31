# Nikon Z50II C1.03 W3-B 方案 A 生产级组合补丁 E2E 联调报告 (`v4.2.1`)

## 1. 总结与签核状态

- **构建目标**：基于 W3-B 方案 A（统一单入口组合分派器，**零改动 58-Hook FXCore Loader**），静态链接已签核的 W3-A `WL_LUT_FC` 与 W2-C2 R5 `WL_SD_DYNLOAD`，生成生产级 `out/WL_COMBO_V421.PATCH`。
- **复用底座**：`local_releases/c103-v4.2.0-verified-20261231/CleanRoom-v4.2.0-FXCore.zplugin`（`512,592 B`，SHA-256 `bfaa405c1a566de3266c3c417325885df7e8eff1f74fecd5daa633a89c5474af`，apply-sim EG SHA-256 `1bbcb2d54f5bc938ef0328684286c12f9dd3c047028bf1a8d3f54f9138d7b3a6`），零修改历史 `sessions/`、`local_releases/` 与原厂 `.bi`。
- **离线门禁**：编译红线全 `0`，`wl52_pack.py verify` **PASS**，Unicorn 回归 **9/9 PASS**。
- **QEMU 单槽串行联调**：4 个工况（`baseline` / `combo_default` / `combo_arri_fc` / `standalone_wake_probe`）全部 **PASS**，日志红线全部 `0/0/0/0`（`unmodelled / z63_stop / nack / guest_writes`），4 个 UTC 运行窗口严格不重叠，临时 4 GiB SD 镜像已全部清理。
- **严格预检**：`z502_preflight.py --mode strict` **PASS（0 FAIL）**。

## 2. 生产级产物与地址布局（源码实证 + 静态实证）

| 项目 | 实测值 |
| :--- | :--- |
| 产物路径 | `out/WL_COMBO_V421.PATCH`（`21,320 B`，payload `21,256 B`，`4,487 insns`） |
| SHA-256 | `1ac96a53442b28f20b7b3ada710afb6e8de50f791f929352d3403c176a79e3db` |
| `payload_crc32` / `file_crc32` | `0x3E929537` / `0xEA05767A` |
| `load_va` / `entry_va` / `end_va` | `0x40900000` / `0x40900000` / `0x40905308`（距 Arena RX 子窗 `0x40940000` 尚余 `240,888 B`） |
| `data_va`（分派器独占状态窗） | `0x0A16585000`（`[0x0A16585000, 0x0A16586000)`，`4 KiB`，owner=`w3b_combo_dispatch`） |
| Module 1 (`WL_LUT_FC`) RAM | `[0x0A164C0000, 0x0A16580000)`（`768 KiB`，`magic=0x4C464331`） |
| Module 2 (`WL_SD_DYNLOAD`) RAM | `[0x0A16580000, 0x0A16585000)`（`20 KiB`，`magic=0x33444453`），Arena RX `[0x40940000, 0x40942000)` |
| W1-A 唤醒探针预留窗（防污染哨兵） | `[0x0A16586000, 0x0A16589000)`（`12 KiB`，工况 2/3 全程保持全零） |
| 编译红线 | `.data=0`, `.bss=0`, `.got=0`, `relocs=0`, `fp_simd=0`, `ll_sc=0`, `x18=0`, `banned_rom_cache=0`, `ic_iallu=0` |
| SD 装载路径 | FAT 8.3 短名 `A:\Z502\WL.PAT`（False Color 配置 `A:\Z502\LUTFC.CFG`） |

## 3. Unicorn 离线回归结果（`out/unicorn_combo_v421_report.json`，实测 9/9 PASS）

| 用例 | 验证内容 | 结果 |
| :--- | :--- | :--- |
| `U01` | 双模块正常初始化（门禁就绪、无 SD 模型文件）：`rc=0`, `overall_status=1`, `hooks=0x3F`, `sd_flags=0`, `arena_rc=1` | PASS |
| `U02` | 冷启动 Arena 门禁未就绪：Module 2 fail-closed 优雅隔离（`mod2_rc=-2`, `sd_flags=0`），Module 1 保持活跃，`rc=0` | PASS |
| `U03` | ABI v3 192 B 校验拒绝（5 组非法输入全部返回 `-10` 且零写模块 RAM） | PASS |
| `U04` | Module 1 故障注入（严格模式）：`rc=-21` 中止并阻断 Module 2 初始化 | PASS |
| `U05` | Module 1 故障注入（隔离模式）：隔离 Module 1，Module 2 正常初始化（`rc=0`） | PASS |
| `U06` | Module 2 故障注入（严格回退）：`rc=-23`，Module 1 干净回退至 `0x0000`（`fc_mode=0/active_slot=0/apply_mask=0`） | PASS |
| `U07` | Module 2 故障注入（降级模式）：保留 Module 1 活跃，隔离 Module 2（`sd_flags=0`） | PASS |
| `U08` | 逆序卸载契约（`MOD2 -> MOD1`）：`deinit_order=[2, 1]`，双模块归零卸载 | PASS |
| `U09` | 跨区零污染：Tramp/Arena/Wake/Loader/ELF#2 哨兵全 `0 B` 改动 | PASS |

## 4. 单槽串行 QEMU E2E 实测结果（`out/qemu_e2e_v421_report.json`，实测 4/4 PASS）

所有工况均在 `gfx-skip-unmodelled=false`、单进程串行条件下执行，每轮落盘 `launch-plan.json`、`zplugin.patch-map.json`、`run-window.json`、`result.json`、`qemu.log` 与 `qmp.jsonl`。

| 工况 | SD `A:\Z502\WL.PAT` | Loader (`loaded/status/crc32`) | 关键状态核验 | 日志红线 (`unmod/z63/nack/gw`) | 结果 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1. `baseline` | 无 | `0 / 2 / 0x00000000` | 原生 LiveView 启动正常（`boot_sec=6.7s`）；临时卡镜像删除后复查 `cleaned_ok=true` | `0 / 0 / 0 / 0` | PASS |
| 2. `combo_default` | `WL_COMBO_V421.PATCH` | `1 / 10 / 0x3E929537` | `FXCD v2` `overall_status=1` `active_mask=0b11` `init_order=[1,2]` `tick 581->1167`；`LFC1` `hooks=0x3F` `fc_mode=0` `tick 581->1171`；`SDD3` `state_flags=0` `ipu_busy_va=0` `models[740/744/754]=SKIP_NOFILE(1)` `arena_rc=1`；Wake 哨兵完整 `12,288 B` (`[0x0A16586000, 0x0A16589000)`) 于 `pre_boot`/`t0`/`t1` 三点均全零（`sha256=f3cc103136423a57...`）；临时卡镜像 `cleaned_ok=true` | `0 / 0 / 0 / 0` | PASS |
| 3. `combo_arri_fc` | `WL_COMBO_V421.PATCH` + `LUTFC.CFG` | `1 / 10 / 0x3E929537` | `LFC1` `cfg_loaded=1` `fc_mode=1` `fc_graded_frames 60->121`；LCD ROI 视觉差异 `115200/115200` (`changed_ratio=1.0`)；`SDD3` 前后状态完全一致（`sd_state_t0 == sd_state_t1`）；Wake 哨兵完整 `12,288 B` 于 `pre_boot`/`t0`/`t1` 三点均全零（`sha256=f3cc103136423a57...`）；临时卡镜像 `cleaned_ok=true` | `0 / 0 / 0 / 0` | PASS |
| 4. `standalone_wake_probe` | `WL_WAKE_PROBE.PATCH` | `1 / 10 / 0x6A6217BA` | `WPR1 v1` `readonly_enforced=1` `cntfrq=24000000` `hooks_skipped=0x7FF` `hooks_failed=0x000` `tick_calls 629->1305`；11 处原厂 Hook VA 指令字 11/11 零改写；文本缓冲输出 `Z502 WAKE_PROBE RO v1`；临时卡镜像 `cleaned_ok=true` | `0 / 0 / 0 / 0` | PASS |

### UTC 运行窗口（严格串行无重叠）与临时镜像删除后复查

- `qemu-baseline`：`2026-12-31T05:50:39.642143Z` ~ `2026-12-31T05:50:48.690163Z`（`temp_cleanup.cleaned_ok=true`）
- `qemu-combo_default`：`2026-12-31T05:50:49.329960Z` ~ `2026-12-31T05:50:59.309822Z`（`temp_cleanup.cleaned_ok=true`）
- `qemu-combo_arri_fc`：`2026-12-31T05:50:59.955642Z` ~ `2026-12-31T05:51:10.445140Z`（`temp_cleanup.cleaned_ok=true`）
- `qemu-standalone_wake_probe`：`2026-12-31T05:51:11.128327Z` ~ `2026-12-31T05:51:21.625789Z`（`temp_cleanup.cleaned_ok=true`）
- 汇总清理复查（`out/qemu_e2e_v421_report.json` `temp_cleanup_summary`）：`bios_work_dir_exists=false`，`remaining_tmp_z502_v421_entries=[]`，`all_cases_cleaned_ok=true`（复查时点 `2026-12-31T05:51:21.842003Z`）。

## 5. 硬件边界说明

- 本次联调覆盖离线静态审计、Unicorn 回归及 QEMU 全链路运行验证（`CleanRoom-v4.2.0-FXCore.zplugin` + `WL_COMBO_V421.PATCH` / `WL_WAKE_PROBE.PATCH`）。
- 实机 SD 卡上电与待机唤醒时序采集仍需在实机上按阶段双检推进（本次未调用 `ZFlashCli.exe`，未执行任何 USB 刷写操作）。
