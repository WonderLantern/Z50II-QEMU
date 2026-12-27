# M4-8g: M4 最终补丁合入规范与干净化静态审计（`../z502-c103-m4-final`）

## 1. 审计范围与执行命令
- **审计目标**：`../z502-c103-m4-final`（扫描 `qemu/z502-*.patch` 13 份、`qemu/hw/arm/nikon-z502-*.h` 9 份、`qemu/hw/arm/nikon-he-*` 2 份，共 24 个文件，另核对 `tools/build.py`）。
- **复现命令**：
  ```bash
  python3 tools/audit_m4_final_patches.py --repo ../z502-c103-m4-final --strict \
    --json-out /tmp/m4-8g-audit.json
  ```

## 2. 已达标项（PASS — 5/7）
| 检查项 | 状态 | 实测结论 |
| :--- | :--- | :--- |
| `debug_markers` | PASS | 24 个目标文件无 `Z502_HE_FAIL`、`Z502_151_REJECT`、`Z502_151_CTRL_REJECT`、`ZF_SD_G12`、`DEBUG_TMP`、`TODO_REMOVE` 残留（仅保留生产日志 `Z502_HE_STILL` / `Z502_RAMDMP`）。 |
| `guest_writes` | PASS | 全量补丁与头文件无 `guest_writes` 痕迹。 |
| `private_paths` | PASS | 无 Windows 盘符路径或 `/home/`、`/Users/`、`/mnt/` 私密绝对路径。 |
| `build_manifest` | PASS | `tools/build.py` `PATCHES` 声明的 13 份 `z502-*.patch` 全部落盘、无重复、无遗漏；`sync_board()` 已同步 `nikon-he-runtime.cpp` 与 `nikon-he-forward.inc`。 |
| `he_sig_bytes` | PASS | `qemu/hw/arm/nikon-he-forward.inc:232-239` 已落盘 5 级小波 `group_counts(w/2)` 位宽修正（Z50II `w=5600` / `cols=2800` 为 89 bits → `sig_bytes = 12`，覆盖基础值 11）。 |

## 3. 尚待从构建缓存同步回 Git 补丁的项（WARN / `--strict` 阻断 — 2/7）
1. **`sd_noc_group12`（`qemu/z502-sd.patch`）**：
   - 当前文件仍为 28 行基线（1207 字节，仅含 `nikon-z502-sd.h` 接线与 capability JSON），**尚未包含 NoC group 12 的 8 对 R/W 窗映射表**（DRAM `0xa00000000..0xa40000000` 与 `Z63_BUFFER_EXT` `0x840000000..0x900000000`）。
   - 同步回补丁后需确保所有 32-bit 总线窗口满足 `bus_start + size <= 0x100000000`（无 32-bit 回绕），并重跑 `--strict` 验收。
2. **`sensorif_pc_gate`（`qemu/z502-sensorif-dump.patch`）**：
   - **已达标部分**：第 11 行已具备严格 `cpu->env.pc != 0x40c07cb4ULL` PC 门控。
   - **待同步部分**：当前仅覆盖单段 `Z63_SENSORIF_BASE`（`0x15080000`、`0x3c4`，1/11 段），**其余 EXPEED 7 RAMDMP 寄存器窗口（共 11 段）尚未从构建缓存同步回 Git 补丁**。

## 4. 新增文件与沙盒单测验收
- 新增 3 个文件（未修改任何现有文件）：`tools/audit_m4_final_patches.py`、`tests/test_audit_m4_final_patches.py`、`docs/evidence/M4-8g-patch-hygiene-audit.md`。
- 沙盒单测：`python3 -m unittest discover -s tests -p test_audit_m4_final_patches.py -v` → **13/13 PASS**（`tempfile` 合成夹具，零二进制入库）。
