# Nikon Z50II C1.03 · W2-C2 Clean-Room 底座跳板与模型尺寸核对规范

## 1. 本地 IPU 模型（PCNNP 740 / 744 / 754）真实头部与尺寸核对

数据源：`${REPO_ROOT}/research_af/repos/expeed7-models/optimized_models/ipu/`（相对于仓库根目录，无硬编码本机路径）与 W2-C1 静态审计 `anchors_dynload.json`。

### 1.1 Z8M1 64 字节头部布局（小端）

| 偏移 | 类型 | 字段 | 说明 |
|---|---|---|---|
| `+0x00` | `u32` | `magic` | 固定 `0x314D385A`（ASCII `"Z8M1"`） |
| `+0x04` | `u32` | `version` | 固定 `1` |
| `+0x08` | `u32` | `flags` | 模型类别标记（740=`6`, 744=`0`, 754=`4`） |
| `+0x0C` | `u32` | `reserved0` | `0` |
| `+0x10` | `u32` | `body_len` | 紧随 64 B 头之后的裸 body 字节数 |
| `+0x14` | `u32` | `body_crc32` | `body[0 .. body_len)` 的 IEEE CRC32 |
| `+0x18` | `u32` | `reserved1` | `0` |
| `+0x1C` | `u32` | `nor_hdr_len` | 对应原厂 NOR 头长（740/744/754 均为 `0xB0`） |
| `+0x20` | `u32` | `tag_or_ver` | 740=`0x2E4`(740), 754=`0x2F2`(754), 744=`2/3/4`（版本号） |
| `+0x24..+0x3B` | `u32[6]` | `reserved2` | 全 `0` |
| `+0x3C` | `u32` | `hdr_crc32` | `header[0x00 .. 0x3C)` 前 60 字节的 IEEE CRC32 |

### 1.2 三模型精确尺寸、校验与 740 长度差异说明

| 模型 | SD 槽位路径 | 文件总长 (Z8M1) | 裸 body 长度 | 原厂 NOR `+0x20` | DRAM body VA | DONE VA | 原厂 `body+0xBC` | 优化版 `body+0xBC` |
|---|---|---|---|---|---|---|---|---|
| **PCNNP_740** (动物) | `A:\Z502\MODELS\PCNNP740.BIN` | `1,165,700 B` | `1,165,636 B` (`0x11C944`) | `0x11C944` | `0x0A00EAC0B0` | `0x0A028136FC` | `0xC378BE27` | `0xC37ABE2B` |
| **PCNNP_744** (鸟类) | `A:\Z502\MODELS\PCNNP744.BIN` | `1,543,790 B` | `1,543,726 B` (`0x178E2E`) | `0x178E2E` | `0x0A0124C0B0` | `0x0A02813760` | `0xBBB53A29` | V4:`0xBBB43A25` / V3:`0xBBB33A25` / V2:`0xBBB43A26` |
| **PCNNP_754** (飞机) | `A:\Z502\MODELS\PCNNP754.BIN` | `1,540,614 B` | `1,540,550 B` (`0x1781C6`) | `0x1781C6` | `0x0A013CC0B0` | `0x0A02813774` | `0x28D7AF46` | `0x28B7AF62` |

**关于 PCNNP_740 的 `1,165,604 B` (`0x11C924`) 与 `1,165,636 B` (`0x11C944`) 差异校验说明**：
- W2-C1 静态审计已确认：原厂 `eg2295_0103d0.bi` 在 `0x42220000` 处的 NOR 头 `+0x20` 字段为 `0x11C944`（`1,165,636 B`），且 `expeed7-models` 的 `PCNNP740.BIN` 实测 `hdr.body_len = 0x11C944`（总长 `64 + 1,165,636 = 1,165,700 B`），双 CRC32 均通过。
- 历史脚本 `build_v41_2_full.py` 曾使用的 `1,165,604 B`（`0x11C924`）比原厂实际 body 短 `0x20`（32 B）。
- **本模块校验策略**：
  1. **Z8M1 模式（默认推荐）**：强制校验 `magic == "Z8M1"`、`version == 1`、`hdr_crc32`、`hdr.body_len == slot.body_size`（740 为 `0x11C944`）、实际读出长度严格等于 `64 + body_len`（无截断且无尾部垃圾），并流式校验 `body_crc32`；通过后才在第二遍流式写入 DRAM。
  2. **裸 body 兼容模式（无 Z8M1 头）**：当首 4 字节非 `"Z8M1"` 时，默认要求文件总长严格等于 `slot.body_size`；仅当调用方显式置位 `SD_DYNLOAD_FLAG_ALLOW_740_SHORT_RAW` 时，才额外允许 740 接受 `1,165,604 B`（`0x11C924`）历史裸 body（写完后记录 `SD_DYNLOAD_MODEL_ST_LOADED_RAW_ALT`，不覆盖尾部 32 B 之外区域）。默认关闭该标志以防止静默接受截断文件。

### 1.3 安全门控与零污染两阶段流式加载策略

- **绝不触碰 DSP ELF#2**：遵守 W2-C1 裁决，本模块仅读写上述三处常驻 IPU DRAM body 槽位及 FXCore 私有 `ram_ext_va` 区域。
- **前置门控**：
  1. `*(volatile uint64_t *)0x0A02F9B8B8 == 0x0A00200000ULL`（Arena 基址已初始化）。
  2. 对应槽位 `*(volatile uint32_t *)done_va != 0`（原厂 DMA 搬运完成标志已置位）。
  3. IPU/DMA 独占窗口门控（`0x40C90E40` 对应队列上下文）：生产默认入口 `wl_patch_entry()` 保持 `ipu_busy_va == 0`（fail-closed，对通过 Pass 1 校验并到达写门控的合法模型文件返回 `-19` 且 0 字节写入模型 DRAM；坏 CRC 等损坏文件先在 Pass 1 返回 `-10` 等校验错误）；显式调用 `sd_dynload_set_ipu_gate()` 武装允许写模型时，调用方集成层必须前置持有覆盖整个 Pass 2 写入及故障清零周期的 IPU 停机 DMA 独占窗口（单次采样 `ipu_busy_va == 0` 本身不构成独占窗口）。
- **零污染两阶段流式机制（无需大块 staging buffer）**：
  - **Pass 1（纯校验）**：`open` → 读首 64 B 判断 Z8M1/裸 body → 使用 `SD_DYNLOAD_IO_BUF_VA` (`0x0A16581000`) 中 `0x4000` (16 KiB) 缓冲循环 `read` 至 EOF（严格校验 `nread <= remaining`），计算总字节数与 `body_crc32` → `close`（记录返回码）。任一错误直接返回，**常驻 DRAM 0 字节写入**。
  - **Pass 2（安全写入 + 故障隔离）**：仅在 Pass 1 全部通过且门控复检通过后再次 `open` → 若为 Z8M1 复核 64 B 头魔数/版本/长度/CRC → 分块读入 `0x4000` (16 KiB) 缓冲拷贝至 `dram_body_va` 并边写边复算 CRC32 → 验证 1 B EOF → `close`（记录返回码）。Pass 2 故障触发 `slot_invalid=1, status=INVALIDATED(6)` 仅在 `written > 0` 时生效（立即将已写区间置零并执行 `dc civac + dsb sy`）；零写入阶段发生的头校验失败返回 `-11` / `status=5 (REJECTED)` / `slot_invalid=0`。
- **热重入连续隔离合同**：`wl_patch_entry()` 与 `sd_dynload_init_state()` 的首条状态区写操作均为 32 位 `stlr` 清零 `state_flags` (`+0x0C`)。在初始化阶段（`sd_dynload_init_state()`），若检测到 `st->magic == SD_DYNLOAD_STATE_MAGIC`（热重入），严禁执行整块字节清零循环或对 `state_flags` 做 1 B 写，改为逐字段清零需要复位的字段，对 `slot_invalid != 0` 的已隔离模型槽不写入 `status`、`slot_invalid`、`partial_bytes_cleared` 与 `last_rc`。随后 `wl_patch_entry()` 进入模型检查阶段时，若遇到缺文件等非加载结果，`record_slot_nonload_result()` 会将受损槽的 `status` 维持重写为 `INVALIDATED(6)` 并将 `last_rc` 更新为本次返回码（如缺文件为 `1`），而 `slot_invalid=1` 与 `partial_bytes_cleared` 全程不写入且保持不变；整个热重入执行期间不出现任何 `status` 或 `slot_invalid` 瞬态归零窗口，直至下一次完整有效的 Pass 2 重载成功才解除隔离。

---

## 2. `arena_v35.bin` 机内纯整数重定位引擎规格

- 输入文件：`A:\Z502\MODELS\ARENA35.BIN`（固定 `7,600 B`，原始未重定位版 IEEE `CRC32 = 0xDAAFDF6D`）。
- 位置无关性实证：经 Capstone 扫描，`arena_v35.bin` 除 `zero_range [992, 1280)` 外包含 **0 条 `ADRP`/`ADR`/`LDR-literal` 指令**；所有内部跳转均为 PC 相对编码，平移至任意 4 字节对齐的 `target_rx_va`（如原址 `0x401E4000` 或 FXCore RX 子窗口 `0x40940000`）均保持内部相对偏移不变。
- 纯整数重定位步骤（严格与 `build_af_combo.py::build_relocated_arena()` 等价）：
  1. **长度与 CRC32 校验**：`len == 7600`，`crc32(raw) == expected_crc32`（默认 `0xDAAFDF6D`，可通过参数覆盖以兼容测试镜像）。
  2. **`zero_range` 清零**：将 `[992, 1280)`（`0x3E0..0x500`）清零。
  3. **35 处外部 `B`/`BL` 重定位（12 项 `branch_map`）**：扫描 `[0, 7600)` 跳过 `zero_range`，识别 `(w & 0x7C000000) == 0x14000000`，以源基址 `0x401E4000` 解算 `orig_tgt`；若 `orig_tgt` 落在 `[0x401E4000, 0x401E5DB0)` 外，查 12 项 `branch_map` 得 `new_tgt`，再按目标运行基址 `target_rx_va + off` 重算 26 位有符号相对偏移并校验 `±128 MiB` 范围。
  4. **41 处候选 / 35 处实改 `MOVZ+MOVK` 64 位常量链重定位（17 项 `const64_map` + 4 项 `unchanged_const64`）**：扫描 64 位 `MOVZ Xd, #imm16, LSL #0`（`(w & 0xFFE00000) == 0xD2800000`），向后 1..6 条指令收集同寄存器 `MOVK Xd, #imm16, LSL #sh`（`(nw & 0xFF800000) == 0xF2800000` 且 `rd` 相同），拼出 64 位值 `val`（含 `chain_len < 4u` 防护避免多余 `MOVK` 污染 `val`）；共识别 41 处候选链，其中 35 处命中 17 项映射表并回写新 `MOVZ`/`MOVK` 指令字，其余 6 处命中 4 项白名单保持不变，未命中则报错拒绝激活。
  5. **19 处 `struct_patches`**：按相对偏移 `va - 0x401E4000` 校验 `cur == old_word` 后写入 `new_word`。
  6. **可选 Dynamic-Area AF `S1_dyn_1..6`（6 处）**：当启用 `ARENA_RELOC_FLAG_APPLY_DYN_S1` 时，对 `+0x118..+0x12C` 执行校验并覆写（使动态区域 AF S/M/L 允许 mode 1/2）。
  7. **缓存维护**：写入目标 RW 别名（如 `target_rx_va + 0x09D5A00000`）后执行 `dc civac` + `dsb sy` + `ic ivau` + `dsb sy` + `isb`。

---

## 3. Clean-Room 底座最小转发跳板清单（16 + 13 处 AF 补丁 → 21 处 NOR 跳板）

### 3.1 去重与归类总览

`c103-af-singlepoint-dyn-map.json` 共定义 **16 处 `single_point_patches`** 与 **13 处 `dynamic_af.patches`**（合计 29 条）：
- **6 条属于 `arena_v35.bin` 内部**（`0x401E4118..0x401E412C`，即 `S1_dyn_1..6`）：由机内重定位器直接在 RAM 中应用，**无需任何 NOR 补丁**。
- **2 处 NOR 地址重叠**（`0x40E38E6C` = `mask_5`/`D5`，`0x40EE38EC` = `mask_6`/`D4`）：合并为 2 个单一 NOR 跳板点（按 `arena_active` 与 `dyn_af_enabled` 两位状态选择原厂值 / 单点值 / 单点+动态区域值）。
- **最终仅需 21 处 NOR 单指令 `b <trampoline>` 跳板**，全部由位于 `FXCORE_RAM_PATCH_EXT_VA` 的 `sd_dynload_state_t` 门控；冷启动默认 `arena_active = 0`、`dyn_af_enabled = 0`，**无 `ARENA35.BIN` 文件时 100% 原厂透传，零功能副作用**。

### 3.2 统一门控状态字（无文件时全 0）

```c
/* 位于 sd_dynload_state_t @ 0x0A16580000 固定偏移，冷启动由 FXCore 初始化为 0 */
uint32_t state_flags;     /* +0x0C: 统一 32 位原子发布字 (stlr 写 / ldar 读 + tbz/tbnz)
                           *   bit0 = SD_STATE_FLAG_ARENA_ACTIVE (1 = ARENA35.BIN 就绪)
                           *   bit1 = SD_STATE_FLAG_DYN_AF_ENABLED (1 = 动态区域 AF S/M/L) */
uint64_t arena_s1_va;     /* +0x18: 重定位后 target_rx_va + 0x0000 */
uint64_t arena_s2_va;     /* +0x20: 重定位后 target_rx_va + 0x1D50 */
uint64_t dyn_stub_va;     /* +0x28: FXCore 内置 Clean-Room dyn_stub_entry VA (0x408F0800) */
```

### 3.3 全部 21 处 NOR 跳板映射表

#### A 类：控制流入口转发（3 处）

| # | NOR VA | 原厂指令 | 无文件时透传动作 (`bit0==0`) | 激活时动作 (`bit0==1` / `bit1==1`) | 寄存器/标志安全性 |
|---|---|---|---|---|---|
| 1 | `0x40E0074C` (`entry_S1_producer`) | `bl 0x40E256E8` (`0x940093E7`) | `ldar` 读取 `state_flags` (`+0x0C`)，`tbz #0` 后显式置 `x30 = 0x40E00750` 并 `br 0x40E256E8` | 显式置 `x30 = 0x40E00750` 后 `ldr x16, [state, #arena_s1_va]; br x16` | 两侧均精确复刻原厂 `BL` 返回地址语义（`x30 = 0x40E00750`），`x16`/`x17` 为调用者保存 scratch |
| 2 | `0x4038934C` (`entry_S2_dualbox_E`) | `cmp w8, #0x13` (`0x71004D1F`) | 压栈保存 `x16/x17`，`ldar`+`tbz #0` 后 `ldp x16, x17, [sp], #16; cmp w8, #0x13; b 0x40389350` | 校验 `arena_s2_va != 0` 后先 `ldp x16, x17, [sp], #16`，再直接 PC-relative `b 0x40941D50` (`arena_s2_fixed`) | 激活态与未激活态均零 `x16/x17/SP` 污染；未激活态 NZCV 与原厂 `cmp` 一致 |
| 3 | `0x40384490` (`dyn_display_hook`) | `ldr w8, [x20, #4]` (`0xB9400688`) | 压栈保存 `x16/x17`，`ldar`+`tbz #1` 后 `ldp x16, x17, [sp], #16; ldr w8, [x20, #4]; b 0x40384494` | 校验 `dyn_stub_va != 0` 后先 `ldp x16, x17, [sp], #16`，再直接 PC-relative `b 0x408F0800` (`dyn_stub_entry`) | 激活态与未激活态均零 `x16/x17/SP/NZCV` 污染 |

> **SD 发布入口配对约束**：`sd_dynload_load_arena_from_sd()`（负责发布 `state_flags` 激活跳板）仅接受唯一登记物理别名配对 `(0x40940000, 0x0A16340000)`，与 #2 跳板直接分支目标 `0x40941D50` 严格 1:1 一致；任何其他配对（含原址 `(0x401E4000, 0x401E4000)` 与错配 `(0x401E4000, 0x0A17004000)`）在写入、缓存维护与 `stlr` 发布前一律返回 `-21`、目标区 0 写入且不写 `state_flags`（调用前未激活时保持 `0`，调用前已激活时保留既有激活状态）。纯内存重定位接口 `sd_dynload_relocate_arena()`（不发布激活态）仅允许 `(0x40940000, 0x0A16340000)` 或同址 `(0x401E4000, 0x401E4000)`。

#### B 类：条件分支与自然化门控（2 处）

| # | NOR VA | 原厂指令 | 无文件时透传动作 (`bit0==0`) | 激活时动作 (`bit0==1`) | 寄存器/标志安全性 |
|---|---|---|---|---|---|
| 4 | `0x40E2B114` (`naturalize`) | `mov w8, #1` (`0x320003E8`) | `mov w8, #1; b 0x40E2B118` | `b 0x40E2B038` | `x8` 在原厂路径被覆盖，可直接借 `x8` 以 `ldar` 读 `state_flags` (`+0x0C`) 并用 `tbnz w8, #0` 判定（不改 NZCV） |
| 5 | `0x40EF7D8C` (`cond_branch`) | `b.hi 0x40EF7DB0` (`0x54000128`) | `b.hi 0x40EF7DB0; b 0x40EF7D90` | `b 0x40EF7DB0` | **严禁使用 `cmp`/`subs`**；压栈保存 `x16/x17` 后仅用 `ldar`+`tbnz #0` 判定，恢复 `x16/x17` 后再执行 `b.hi`，100% 保留原厂 NZCV |

#### C 类：AF 模式掩码与标志立即数门控（16 处唯一 NOR 地址）

> **零额外寄存器技巧**：下表全部 16 处原厂指令均为“向目标寄存器 `wRd` 写入新值”的纯输出指令（包括 `D6` 中 `w10` 仅作输出、输入为 `w3`）。因此跳板可直接借用 `xRd` 加载 `state_flags` (`0x0A1658000C`) 并执行单条 32 位 `ldar`，使用 `tbnz #0`/`tbnz #1` 分支后再向 `wRd` 赋原厂值或激活值——**0 栈操作、0 额外 scratch 寄存器、0 NZCV 破坏**。

| # | NOR VA | 标签 | 目标寄存器 | 无文件原厂值 | 仅单点激活值 | 单点+动态区域激活值 | 返回 VA |
|---|---|---|---|---|---|---|---|
| 6 | `0x40FFF244` | `logical_imm` | `w9` | `0x3FF8` | `0x3FFE` | `0x3FFE` | `0x40FFF248` |
| 7 | `0x40439044` | `mask_1` | `w10` | `0x3878` | `0x387E` | `0x387E` | `0x40439048` |
| 8 | `0x40DBA6B0` | `mask_2` | `w13` | `0x3878` | `0x387E` | `0x387E` | `0x40DBA6B4` |
| 9 | `0x40DFD61C` | `mask_3` | `w10` | `0x3018` | `0x301E` | `0x301E` | `0x40DFD620` |
| 10 | `0x40E28B98` | `mask_4` | `w10` | `0x3018` | `0x301E` | `0x301E` | `0x40E28B9C` |
| 11 | `0x40E38E6C` | `mask_5` + `D5` | `w11` | `0x3058` | `0x305A` | `0x305E` | `0x40E38E70` |
| 12 | `0x40EE38EC` | `mask_6` + `D4` | `w9` | `0x3058` | `0x305A` | `0x305E` | `0x40EE38F0` |
| 13 | `0x40EF7E60` | `mask_7` | `w10` | `0x3878` | `0x387E` | `0x387E` | `0x40EF7E64` |
| 14 | `0x40EF8640` | `mask_8` | `w10` | `0x3858` | `0x385E` | `0x385E` | `0x40EF8644` |
| 15 | `0x40EF8A0C` | `mask_9` | `w11` | `0x3838` | `0x383E` | `0x383E` | `0x40EF8A10` |
| 16 | `0x40EFA090` | `mask_10` | `w10` | `0x3018` | `0x301E` | `0x301E` | `0x40EFA094` |
| 17 | `0x40FA7FD0` | `mask_11` | `w9` | `0x3878` | `0x387E` | `0x387E` | `0x40FA7FD4` |
| 18 | `0x40DB9904` | `D1` | `w1` | `0x387A` | `0x387A` | `0x387E` | `0x40DB9908` |
| 19 | `0x40DB994C` | `D2` | `w9` | `0x385A` | `0x385A` | `0x385E` | `0x40DB9950` |
| 20 | `0x40DB9D98` | `D3` | `w9` | `0x301A` | `0x301A` | `0x301E` | `0x40DB9D9C` |
| 21 | `0x40EF7D58` | `D6` | `w10` | `and w10, w3, #2` | `and w10, w3, #2` | `and w10, w3, #6` | `0x40EF7D5C` |

### 3.4 实际编译产物、基线兼容性与 Clean-Room 合规性

- **可编译源码与清单**：`arena_trampolines_c103.S` → `out/arena_trampolines_c103.bin`（`2,056 B`，含 `.text = 856 B`、`.text.dyn_stub = 8 B @ 0x408F0800`，链接基址 `0x408F0000`），静态清单见 `out/trampoline_manifest.json`。
- **静态审计**：`216` 条指令（含 `21` 条 `ldar`），`fp_simd=0`, `ll_sc=0`, `x18=0`, `banned_rom_cache=0`, `ic_iallu=0`，零重定位；全部 21 处 NOR 补丁点 `[0x40384490 .. 0x40FFF244]` 均在 `0x408F0000` 的 ±128 MiB 单指令 `B` 可达范围内（21/21 reachable）。
- **CleanRoom-ONLY 兼容性**：21/21 跳板与 CleanRoom-v4.1.4 / v4.2.0 / v4.2.0-FXCore 基线 **0/21 冲突**；与 Full 基线 **21/21 冲突**，严禁混用于 Full 基线。
- **Clean-Room 声明**：全部纯自研 AArch64 汇编，**不含 1 字节原厂固件代码、`arena_v35.bin` 字节或 PCNNP 权重**。
