# Nikon Z50II C1.03 · W2-C2 SD 动态加载与 Clean-Room 跳板 R5 最终收口闭环报告

- **会话目录**：`docs/evidence/z50ii-sd-dynload-v421/`（相对 `REPO_ROOT`，零本地私有路径字面量）
- **构建标签**：`W2C2-R5`（对齐 W3-A `fxcore_abi_c103.h` ABI v3 / `loader_id=0x5A500106`）
- **结论**：`FINAL_AUDIT_CHATGPT_R4.md` 列出的全部 3 项阻断与 2 处 SPEC 精确表述（B2/B3 热重入连续隔离无瞬态归零窗口、B4 两条公开 Arena API 配对收紧并消除 #2 跳板错跳、`ARENA_TRAMPOLINE_SPEC.md` §1.3/§3.3 同步）已完成最小化收口、Capstone 静态红线审计全 0、Unicorn **18/18 PASS**、`wl52_pack.py verify`（0 errors / 0 warnings）与 `z502_preflight.py --mode offline`（0 FAIL）全绿（纯离线，未改动 `arena_trampolines_c103.S`/`.bin`、原厂 `.bi`、历史会话及 R1–R4 终审报告，未启动 QEMU）。

## 1. R5 最终收口摘要（对应 `FINAL_AUDIT_CHATGPT_R4.md` 3 项阻断 + 2 处 SPEC 同步）

| 收口项 | R5 修改内容 | 验证证据 |
|---|---|---|
| **1. B2/B3 热重入连续隔离（`sd_dynload_c103.c`）** | `sd_dynload_init_state()` 首条状态区写维持 32 位 `stlr` 清零 `state_flags` (`+0x0C`)；若检测到 `st->magic == SD_DYNLOAD_STATE_MAGIC`（热重入），严禁执行整块 `zero_bytes` 清零循环，改为逐字段复位需要清零的字段，且对 `slot_invalid != 0` 的已隔离模型槽完全不写入 `status`、`slot_invalid`、`partial_bytes_cleared` 与 `last_rc`（同时不对已撤活的 `state_flags` 做 1 B 写）。冷启动（`magic` 无效）维持原有完整初始化逻辑 | `T15` 热重入全程 `UC_HOOK_MEM_WRITE` 实证：首写为 `(STATE_VA+0x0C, 4B, 0)`，`state_flags` 1 B 写次数 `= 0`，受损槽 0 `status` (`+0x64`) 与 `slot_invalid` (`+0x78`) 写 0 次数均为 `0`，返回后维持 `slot_invalid=1, status=6, partial_bytes_cleared=16384`，仅二次有效加载后恢复 `0` |
| **2. B4 两条公开 Arena API 配对收紧 + 消除 #2 跳板错跳（`sd_dynload_c103.h/.c`）** | ① `sd_dynload_load_arena_from_sd()`（负责发布 `state_flags` 激活跳板）仅允许唯一登记物理别名配对 `(0x40940000, 0x0A16340000)`，与 #2 跳板固定直接分支目标 `0x40941D50` 严格 1:1 一致；任何其他配对（含原址 `(0x401E4000, 0x401E4000)` 与错配 `(0x401E4000, 0x0A17004000)`）在写入前一律返回 `-21`、目标区 0 写入且 `state_flags=0`。② `sd_dynload_relocate_arena()`（纯内存重定位，不发布激活态）删除原址 RX 加独立 scratch RW 例外，严格只允许 `(0x40940000, 0x0A16340000)` 或同址 `(0x401E4000, 0x401E4000)`；对 `(0x401E4000, 0x0A17004000)` 返回 `-21` 且目标区 0 写入 | `T09` 在 Unicorn 映射同址 `0x401E4000` 为 RW 目的窗通过 7,600 B bit-exact 校验；`T16` 实证两条公开 API 对 `(0x401E4000, 0x0A17004000)` 与 `(0x40940000, 0x0A17004000)` 均返回 `-21` 且 `UC_HOOK_MEM_WRITE` 计 0 次写入，SD 入口对 `(0x401E4000, 0x401E4000)` 返回 `-21`、0 写入且 `state_flags=0` |
| **3. `ARENA_TRAMPOLINE_SPEC.md` 精确同步** | ① §1.3 写清：默认入口返回 `-19` 仅针对通过 Pass 1 校验并到达写门控的合法模型文件（坏 CRC 先在 Pass 1 返回 `-10`）；Pass 2 故障置 `slot_invalid=1 / status=6` 仅在 `written > 0` 时触发（零写入头失败返回 `-11 / status=5 / slot_invalid=0`）；补写热重入全程不触碰已隔离槽字段的连续隔离合同。② §3.3 写清：SD 发布入口仅接受 `(0x40940000, 0x0A16340000)`，与 #2 跳板直接分支目标 `0x40941D50` 严格一致 | 与 `sd_dynload_c103.h/.c`、`arena_trampolines_c103.S` 及 `T12/T14/T15/T16/T18` 实测完全一致 |

## 2. 产物清单（W2C2-R5 精确字节数、CRC32 与 SHA-256）

| 文件 (`out/`) | 大小 | IEEE CRC32 | SHA-256 |
|---|---:|---|---|
| `WL_SD_DYNLOAD.PATCH` | 7,488 B | `0xC5D24540` | `62fa80eabb9ff00cd3fc0d477973c0e8cbd39d0d596c4315e999b12f37e4701d` |
| `sd_dynload_c103.bin` | 7,424 B | `0x6030F702` | `3b3e0c1c2eaf4973eec34dfc2544c12454199eef70e5f37cc122fc33702b1d89` |
| `sd_dynload_c103.elf` | 74,792 B | `0x91513ED9` | `0b56f0420eba2b33985808b01bfcffd7d2148a401df97c6240c8faefb115c2cc` |
| `arena_trampolines_c103.bin` | 2,056 B | `0x9B2A3CBA` | `56b1c267fa020cfa95058a131ee33b3e1ca1be661ebad29e28453fd7f970802b` |
| `arena_trampolines_c103.elf` | 70,200 B | `0x59AD707D` | `2733a2fd55d9a87f5890c1c72fa1308477d3fff418d1b12131e6b30a2e15ac78` |
| `compile_audit_report.json` | 1,619 B | `0xB77A4DAD` | `cbf80c4e74225be49839ef914188cc1579945b057a0297dab2256fbbb4e93412` |
| `symbols.json` | 718 B | `0x4CC292E4` | `32a7fae3e30d39f32df4bd0e3ef96f09504f96fc74495708c71f293d677efa6a` |
| `trampoline_manifest.json` | 6,476 B | `0x223280BA` | `c9ab2fc42b32a066bd48b6159c8b5d77f314af5318fc6a66fcb2700f90ad3ed` |
| `unicorn_sd_dynload_report.json` | 3,460 B | `0x3EA9ACD1` | `feefc3d51210db05bb0c7e195e881860421901c89453d18731427b097aff3fc9` |

## 3. Capstone 静态编译审计与离线门禁

### 3.1 `WL_SD_DYNLOAD.PATCH` / `sd_dynload_c103.bin`
- 链接基址：`0x40900000`（`.text = 6,364 B`, `.rodata = 1,056 B`, total `7,424 B`）
- WL52 头部：`<6IQ5I12s`, `loader_id = 0x5A500106`, `abi_version = 3`, `build_tag = W2C2-R5`, `payload_crc32 = 0x6030F702`, `file_crc32 = 0xC5D24540`, `data_va = 0x0A16580000`
- 红线清零：`.data = 0`, `.bss = 0`, `.got = 0`, `relocs = 0`, `insns = 1,591`, `fp_simd = 0`, `ll_sc = 0`, `x18 = 0`, `banned_rom_cache = 0`, **`ic_iallu = 0`**
- 缓存与原子同步：`dc_civac = 8`, `ic_ivau = 2`, `dsb_sy = 5`, `isb = 1`, `stlr = 6`

### 3.2 `arena_trampolines_c103.bin`（未改动，与 R4 逐字节一致）
- 链接基址：`0x408F0000`（`.text = 856 B`, `.text.dyn_stub = 8 B @ 0x408F0800`, total `2,056 B`, `CRC32 = 0x9B2A3CBA`）
- 红线清零：`insns = 216`, `sites = 21/21 reachable (±128 MiB)`, `fp_simd = 0`, `ll_sc = 0`, `x18 = 0`, `banned_rom_cache = 0`, **`ic_iallu = 0`**, `ldar = 21`
- 基线兼容性：**CleanRoom-ONLY**（CleanRoom-v4.1.4 / v4.2.0 / v4.2.0-FXCore `0/21` 冲突；Full 基线 `21/21` 冲突）

### 3.3 `tools_v42` 离线门禁结果
- `wl52_pack.py verify out/WL_SD_DYNLOAD.PATCH --owner w2c2_sd_dynload --data-ram-size 0x5000`：退出码 **0**，`PASS`，`0 errors / 0 warnings`，`build_tag = W2C2-R5`
- `z502_preflight.py --session <session_dir> --mode offline`：退出码 **0**，`PASS=5 WARN=2 FAIL=0`（两条 WARN 为预期离线态无 `.zplugin` 与无 `qemu-*` 目录；FAT 8.3 与私有路径均 PASS）

## 4. Unicorn 仿真测试结果（18/18 PASS）

| 用例 | 结果 | 关键验证 |
|---|---|---|
| `T01_z8m1_740_744_754_load` | PASS | 武装空闲 IPU 门控后 3/3 Z8M1 模型 bit-exact 写入 DRAM，ELF#2 未触碰 |
| `T02_missing_files_skip` | PASS | 3/3 缺文件安全跳过，原厂 DRAM 未触碰 |
| `T03_bad_body_crc_zero_pollution` | PASS | `rc=-10`，740 DRAM 0 字节污染 |
| `T04_bad_hdr_crc_zero_pollution` | PASS | `rc=-8`，744 DRAM 0 字节污染 |
| `T05_wrong_size_rejected` | PASS | 截断/超长均 `rc=-9`，754 DRAM 未触碰 |
| `T06_done_zero_rejected` | PASS | `DONE==0` 时 `rc=-3`，744 DRAM 未触碰 |
| `T07_arena_and_ipu_busy_gates` | PASS | bad arena `rc=-2`，未武装 IPU 门控 `rc=-19`（0 写入），`ipu_busy` `rc=-4` |
| `T08_raw_body_and_740_alt_compat` | PASS | raw 1165636 正常；short 1165604 默认 `-9`，显式标志允许 (`status=4`) |
| `T09_arena_bitexact_0x401E4000` | PASS | 同址 `(0x401E4000, 0x401E4000)` `7,600 B` bit-exact（`sha256=a165c0084fe11d39...`, `br=35, c64=35, sp=19`） |
| `T10_arena_fxcore_0x40940000` | PASS | `35/35` 外部 `B/BL` 验证，`S1_dyn=6`，`dyn_stub_va=0x408F0800` 发布 |
| `T11_arena_missing_and_bad_crc` | PASS | 缺文件 `rc=1 (state_flags=0)`，坏 CRC `rc=-10 (state_flags=0)` |
| `T12_wl_patch_entry_abi_v3_192b` | PASS | 192 B API v3 校验，`state@0x0A16580000`，`OG_FLIGHT` 未触碰；默认入口有合法模型且未武装门控返回 `-19` 且 `arena=0` |
| `T13_b1_real_fxcore_loader_e2e` | PASS | 真实 `fxcore_loader_c103` 加载合法 8.3 `WL.PAT` 与 `WL~1.PAT`：`status=10, loaded=1, crc32=0x6030F702`，`OG_FLIGHT` 未触碰 |
| `T14_b1_b2_real_loader_atomic_rollback` | PASS | 坏 `ARENA35.BIN` 与“坏 CRC 模型 + 有效 `ARENA35.BIN`”走真实 Loader 均 `loaded=0, status=9 (INIT_FAIL)` 且 `arena_active=0, dyn_af_enabled=0` |
| `T15_b2_pass2_quarantine_close_bounds` | PASS | Pass 2 EOF 清零隔离后 `SKIP_NOFILE` 与热重入 `wl_patch_entry()` 全程 `UC_HOOK_MEM_WRITE` 实证：首写 `stlr 0@+0x0C`、`state_flags` 1 B 写 `= 0`、受损槽 `status`/`slot_invalid` 写 0 次数均为 `0` 且持续保持 `slot_invalid=1, status=6`，二次有效加载恢复 `0`；Pass 2 头篡改零写入 `status=5, slot_invalid=0`；close `-18`；`nread>remaining` `-6` |
| `T16_b4_prod_flags_overflow_isolation` | PASS | 禁测标志 `-1`，`cap=7601`/对齐 `-1`，非法 RX/RW 配对含两 API `(0x401E4000, 0x0A17004000)` 与 SD 入口 `(0x401E4000, 0x401E4000)` 均 `-21`（`0` 写入、`state_flags=0`），重叠 `-20`，ELF#2 `-5`，溢出 `-17`，preimage 失败清零 `-15` |
| `T17_b3_trampolines_21_inactive_diff` | PASS | 21/21 未激活原厂语义一致（含 #1 `x30=0x40E00750`、#2/#3 寄存器+NZCV、#5 hi/!hi） |
| `T18_b3_trampolines_active_and_dyn_stub` | PASS | 21/21 激活态 SP/DYN 路由，#2/#3 激活态 `x16/x17/SP/NZCV` 零污染，原子同步 `stlr=6 / ldar=21` |

## 5. 单包部署合同 & SD 8.3 交付规范

- **单包部署 RAM 独占合同**：
  - W2-C2 `WL_SD_DYNLOAD.PATCH` 独占 `[0x0A16580000, 0x0A16585000)`（4 KiB state + 16 KiB IO buf），`fxcore_registry.json` 中 `w2c2_sd_dynload_state` 仅允许 `w2c2_sd_dynload`。
  - W3-A `WL_LUT_FC.PATCH` 独占 `[0x0A164C0000, 0x0A16580000)`（768 KiB），两者状态与缓冲区间零交叠。
  - **双包同槽 RX 窗口共存**：当前 `fxcore_loader_c103` 为单入口 RX 窗口 `0x40900000`。W2-C2 与 W3-A 同时启用所需的统一分派合并包或多槽 RX 扩展列为后续独立里程碑，不在本次单包签核范围内。
- **SD 卡 8.3 交付命名**：
  - 模型文件固定为 `A:\Z502\MODELS\PCNNP740.BIN`、`PCNNP744.BIN`、`PCNNP754.BIN`、`ARENA35.BIN`（宿主机素材 `PCNNP744_V4.BIN` 仅用于本地测试）。
  - 动态补丁包在 SD 卡使用合法 8.3 短名 **`A:\Z502\WL.PAT`**（或 **`A:\Z502\WL~1.PAT`**）。

## 6. 复现命令（相对路径 / `REPO_ROOT`）

```powershell
# 从会话目录执行（可选设置 $env:REPO_ROOT 指向仓库根目录）
python -B build_sd_dynload_c103.py
python -B test_sd_dynload_unicorn.py
python -B ..\..\tools_v42\wl52_pack.py verify out\WL_SD_DYNLOAD.PATCH --owner w2c2_sd_dynload --data-ram-size 0x5000
python -B ..\..\tools_v42\z502_preflight.py --session . --mode offline
```
