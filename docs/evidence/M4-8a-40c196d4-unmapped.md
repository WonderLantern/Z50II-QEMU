# M4-8a · pc=0x40c196d4 所在函数与 0x902c41200 地址来源（纯静态）

- 2026-12-25 · 分支 m4/pc-40c196d4-unmapped-static · worktree ../z502-c103-m4-8a · 基线 main 33724be · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· .local/m4-8a/batch_m4_8a.py → .local/m4-8a/batch_m4_8a.out：0.731 s < 5 s，61/61 CHECK ALL PASS · 3 capstone 窗共 1096 B（W1 0x40c19500..0x40c19800 = 0x300 B / 192 ins）；numpy 全图 BL/B 位扫，无 80 MB 线性反汇编

## §1 0x40c196d4 所在函数 = 0x40c19514..0x40c196e0（116 ins）— 0x80 B 槽描述符填充/arm

| 项 | 证据 |
|---|---|
| 边界 | 前邻 0x40c19510 `ret`；0x40c19514 `str x20,[sp,#-0x20]!`；0x40c19518 `stp x19,x30,[sp,#0x10]`；0x40c196e0 `ret`；116 条连续 |
| 定位点 | 0x40c196c8 `ldr x8,[x19,#8]` → 0x40c196cc `ldr w10,[x19,#0x18]` → 0x40c196d0 `add x8,x8,x10,lsl #7` → 0x40c196d4 `str w9,[x8,#0x10]`（w9=1，0x40c196a0） |
| 首部 | 0x40c19524 `ldr x0,[x19,#0x28]`；0x40c1952c `mov w2,#0x48`；0x40c19530 `bl 0x41248500`（libc memcpy：x1=x20 的 0x48 B 配置 → [x19+0x28]） |
| 填槽 | x19=对象；[x19+8]=槽数组基，[x19+0x18]=槽号（×0x80）。0x40c19544 `add x10,x8,x10,lsl #7` 后 0x40c1954c [x10+0x14]… 0x40c19684 写 +0x14..0x3c；0x40c196a4 [x10+0x40]=1；0x40c196c4 [x8+0x44]=0x2020001；0x40c196d4 终写 [x8+0x10]=1（就绪） |
| 第二 bank | cfg[0x40]==1 时走 `add x11,x8,#0x240`（0x40c195f4）写 +0x240 槽（0x40c19650/64）；else +0x30/+0x34/+0x38/+0x3c |
| 判型 | 不是 memcpy/checksum/DMA 拷贝/RAMDMP/cache flush：是「取 0x48 B 请求配置→填 0x80 B 槽并 arm 的队列槽描述符初始化」 |

## §2 直接 BL 调用者与 0x902c41200 来路

- 全图 numpy BL/B 位扫：0x40c19514 的唯一 BL/B 引用 = **0x40ca8338**（BL）；所在函数 0x40ca82e0..0x40ca8380（`sub sp,sp,#0x30` … `ret`）：0x40ca8330 `ldp x0,x2,[x21]` / 0x40ca8334 `mov x1,x19` / 0x40ca8338 `bl 0x40c19514`；该函数有 4 个 BL/B 入（0x40ca800c/0x40ca8470/0x40ca85ec/0x40ca8774）。
- 入参对象=6 槽表：0x40ca82ec..0x40ca8304 `mov x8,#0x43d0; movk #0x281<<16; movk #0xa<<32; add x21,x8,x9,lsl #5` → 0xa028143d0 + w0*0x20；该表 0x40ca7ea8..0x40ca7f00 用 0x40c001f4(0x17a..0x17f) 建 6 指针（[+0]=obj，0x40ca7f58 [+8]=0x40ca8038 回调，0x40ca7f48 [+0x10]=0）。
- 地址式：**0x902c41200 = [x19+8] + ([x19+0x18]<<7) + 0x10**；x19=[0xa028143d0+w0*0x20]。即 [x19+8] 槽数组基 + [x19+0x18] 槽号；.bi 内无 0x902c41200 字面 → 只能由这两个字段算坏的指针。
- 判 (a)：Z63_DRAM_BASE 0xa00000000 size 0x40000000；BUFFER_EXT 0x840000000..0x900000000（zf-qemu nikon-z63.c:371-372/1544-1545）。固件区表 0x449c0518（size,base）只到 0xa40000000 与 0x8c0000000。T 在 0x900000000 之上 0x2c41200 → 4 GiB 洞（0x900000000..0xa00000000）→ 非合法 DRAM → 非 (a)。
- 判 (b)：T−0x100000000=0x802c41200（0x800000000 第二视图，QEMU 明确未映射）；T+0x100000000=0xa02c41200（在 DRAM 内）。但无任何 ±0x100000000 的构造代码/alias 映射 → 非 (b)。
- 判 (c)：合法槽=0x80 对齐基+k*0x80；T−0x10=0x902c411f0 低 7 位 0x70 非 0x80 对齐 → 不可能是合法槽基址的整数槽 → **未初始化/越界缓冲指针**（不是高址 DRAM，不是别名窗口）。数值巧合：T−TENC out 0x8FE366600=0x48DAC00=2*pitch*h(0x2660*0xE90)+0x300000，只记不立论。
- 旁证：qemu.log 恰 24832 条 `Z63_UNMAPPED read addr=0x902c41200..0x902c595fc size=4 pc=0x040c196d4`，段 0x18400=24832*4=0x308×0x80（776 槽），全 pc 同值、无 write。
- ⚠ 方向/精度：日志写 “read” 而 0x40c196d4 是 `str`（写）。z63_unmapped_read 是设备读回调；QEMU a64 !CF_PCREL 的 linked-TB 只在 unlinked 路径 gen_a64_update_pc（translate-a64.c:531-559），env->pc 可为旧锚点 → pc 只证明“落在该函数”，不可当精确访存指令。
- 复算：python .local/m4-8a/batch_m4_8a.py → .local/m4-8a/batch_m4_8a.out（0.731 s，61/61 CHECK ALL PASS）
