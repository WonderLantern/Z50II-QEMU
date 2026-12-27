# M4-8g (Gemini · 纯 Python 审计工具与单测)：M4 最终补丁合入规范与干净化自动校验器

## 背景（基于 `main@0efdf3a`）
- `z502-c103-m4-final` 即将整理并合入 M4 最终补丁（`nikon-he-runtime.cpp`、`nikon-he-forward.inc`、`z502-he-still.patch`、`z502-dx-sensor.patch`、`z502-sd.patch`、`z502-sensorif-dump.patch` 等）。
- 在调试期间曾引入若干临时诊断日志（如 `Z502_HE_FAIL`、`Z502_151_REJECT`、`Z502_151_CTRL_REJECT`、`ZF_SD_G12`），且有 3 项关键修复必须保证完整落盘到 Git 补丁中而非仅停留在构建缓存：
  1. `nikon-he-forward.inc` 中针对 Z50II `w=5600` (`cols=2800`) 的 `sig_bytes` 修复（5 级 LB 0 为 89 bits → 12 字节）；
  2. `z502-sd.patch` 中 NoC group 12 的 8 对 R/W 窗映射（覆盖 DRAM `0xa00000000..0xa40000000` 与 `Z63_BUFFER_EXT` `0x840000000..0x900000000`，且任意窗口 `bus_start + size` 无 32-bit 溢出回绕）；
  3. `z502-sensorif-dump.patch` 中严格 `pc == 0x40c07cb4` 门控与 11 段 EXPEED 7 RAMDMP 寄存器窗口。

## 任务目标（纯新建 3 个文件，直接落盘至 `F:\qwen3.8\nikonea\z502-c103-qemu\`，不改现有文件、不运行本机 git/wsl）
1. `tools/audit_m4_final_patches.py`：
   - 支持 `--repo <dir>`（默认当前仓库，支持指向 `../z502-c103-m4-final`）、`--json-out <path>`、`--strict`。
   - 自动扫描 `qemu/z502-*.patch` 与 `qemu/hw/arm/nikon-z502-*.h` + `nikon-he-*`：
     - 拦截残留临时调试标记（`Z502_HE_FAIL`、`Z502_151_REJECT`、`Z502_151_CTRL_REJECT`、`ZF_SD_G12`、`DEBUG_TMP`、`TODO_REMOVE`）；
     - 拦截 `guest_writes` 与私密绝对路径；
     - 校验 `tools/build.py` 中声明的所有 `z502-*.patch` 文件均实际存在、无重复；
     - 校验 `nikon-he-forward.inc`（若存在）已包含 `sig_bytes` 5 级小波位宽修正；
     - 校验 `z502-sd.patch`（若含 group 12 窗表）无 32-bit `start + size` 回绕；
     - 校验 `z502-sensorif-dump.patch` 含 `0x40c07cb4` PC 门控。
   - 全部通过返回 `0`，任一违规返回 `1`。
2. `tests/test_audit_m4_final_patches.py`：
   - 基于 `tempfile.TemporaryDirectory()` 构造合成仓库夹具（零二进制入库），覆盖全绿正例、残留 `Z502_HE_FAIL` 判负、32-bit 回绕判负、`build.py` 缺补丁判负、`guest_writes` 判负、JSON 输出结构校验（≥ 8 项单测）。
3. `docs/evidence/M4-8g-patch-hygiene-audit.md`（≤ 45 行）：
   - 对当前 `z502-c103-m4-final` 目录执行一次静态审计总结（逐项列出哪些已达标、哪些尚未从构建缓存同步回 Git 补丁）。

## 验收
- 沙盒运行 `python3 -m unittest discover -s tests -p test_audit_m4_final_patches.py -v` 全绿。
