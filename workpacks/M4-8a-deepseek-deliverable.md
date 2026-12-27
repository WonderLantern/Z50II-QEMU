# M4-8a · DeepSeek 交付回执（纯静态）

- 2026-12-25 · 工单 workpacks/M4-8a-deepseek.md · 分支 m4/pc-40c196d4-unmapped-static · worktree ../z502-c103-m4-8a · 基线 main 33724be
- 单脚本 .local/m4-8a/batch_m4_8a.py → .local/m4-8a/batch_m4_8a.out：0.731 s < 5 s，61/61 CHECK ALL PASS；纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）；3 窗 1096 B（0x300/0xc0/0xb8，192+48+46 ins）；numpy 全图 BL/B 位扫，无 80 MB 线性反汇编。
- §1 0x40c196d4 在 0x40c19514..0x40c196e0（116 ins）：`str w9,[x8,#0x10]`，前为 0x40c196c8 ldr x8,[x19,#8] / 0x40c196cc ldr w10,[x19,#0x18] / 0x40c196d0 add x8,x8,x10,lsl #7。函数 = 0x80 B 槽描述符填充/arm：memcpy([x19+0x28], x1, 0x48)（0x41248500），按 [x19+0x18] 填 [x19+8]+idx*0x80 槽 +0x14..0x3c；0x40c196a4 [x10+0x40]=1，0x40c196d4 [x8+0x10]=1；cfg[0x40]==1 时 +0x240 bank；0x40c196c4 [x8+0x44]=0x2020001。
- §2 BL/B 位扫：0x40c19514 唯一 BL 入 0x40ca8338（0x40ca82e0..0x40ca8380：0x40ca8330 ldp x0,x2,[x21] / 0x40ca8334 mov x1,x19）；x21=0xa028143d0+w0*0x20 = 6 槽表（0x40ca7ea8 起 0x40c001f4(0x17a..0x17f) 建，[+8]=0x40ca8038 回调）。
- §2 地址式：0x902c41200 = [x19+8] + ([x19+0x18]<<7) + 0x10。非 (a)：DRAM 0xa00000000..0xa40000000、BUFFER_EXT 0x840000000..0x900000000，T 高出 0x2c41200 在 4 GiB 洞（0x900000000..0xa00000000）；固件区表(0x449c0518)只到 0xa40000000/0x8c0000000。非 (b)：±0x100000000 → 0x802c41200/0xa02c41200 无 alias 映射/代码。→ (c) 未初始化/越界缓冲指针：T−0x10=0x902c411f0 低 7 位 0x70 非 0x80 对齐，合法 0x80 槽表算不出。
- §log：恰 24832 条 Z63_UNMAPPED read 0x902c41200..0x902c595fc size=4 pc=040c196d4，段 0x18400=0x308*0x80 槽，无 write；⚠ 0x40c196d4 是 str（写）而日志印 read → env->pc 是 !CF_PCREL linked-TB 滞后锚点（translate-a64.c:531-559），只作函数锚点，勿当精确访存指令。
- 交付：docs/evidence/M4-8a-40c196d4-unmapped.md（≤40 行）· python tools/check_project.py PASS · 已提交 m4/pc-40c196d4-unmapped-static。
