# M4-4e · 0x0A03CE8470 状态机 0→1→2→3 写入者与 0x40F7672C 分派窗（纯静态）

- 2026-12-25 · 分支 m4/ce8470-state-machine-static · worktree ../z502-c103-m4-4e · 基线 main af1a1f6 · 纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-4e/batch_m4_4e.py → .local/m4-4e/batch_m4_4e.out（1.080 s <5 s，43 CHECK ALL PASS）· 只 disasm 0x40F70000..0x40FB0000 256 KB（65536 insn），无全 80 MB 线性反汇编

## Q1 · 0x0A03CE8470 = EG RAM 独立软件状态机对象；全图 30 个引用全在 256 KB 窗内
- 30 个指针构造点（mov xN,#0x8470; movk xN,#0x3ce,lsl16; movk xN,#0xa,lsl32; movk xN,#0,lsl48）：0x40F76258, 0x40F7BB70, 0x40F7CDF0, 0x40F7D454, 0x40F7D6F8, 0x40F7D7F8, 0x40F7DBC0, 0x40F8253C, 0x40F82934, 0x40F82A6C, 0x40F82B84, 0x40F82C74, 0x40F82D14, 0x40F82E64, 0x40F854FC, 0x40F85A68, 0x40F85C34, 0x40F867BC, 0x40F875F4, 0x40F8FD58, 0x40F909E0, 0x40F90C28, 0x40F93A9C, 0x40F944EC, 0x40F9A55C, 0x40F9B33C, 0x40F9B654, 0x40F9CDA8, 0x40F9E258, 0x40F9E85C
- 只有 2 条指令写 [+0x10]：0x40F9B394 str w20,[x19,#0x10]（值 4）与 0x40F9B6C4 str w19,[x20,#0x10]（0x40F9B61C(w0) 的 6 个调用点写 w0）。无外设/中断/其他 BSS。

| 转移 | 写点 | 入口门 → 写 |
| --- | --- | --- |
| 0→1 | 0x40F82930 bl 0x40F9B61C(w0=1) | 回调 0x40F828CC（0x40F82870 注册：0x40FA00DC slot 0x2c + 0x40FA12D8）；bl 0x40F82538==1（首检 [state]==0，0x40F8254C..50）→0x40F8292C w0=1 |
| 1→2 | 0x40F82AAC bl 0x40F9B61C(w0=2) | 回调 0x40F82A6C：0x40F82A7C ldr w9,[x8,#0x10]; cmp #1; b.ne 0x40F82B20 → 0x40F82AA4 w0=2 |
| 2→3 | 0x40F82BAC bl 0x40F9B61C(w0=3) | 回调 0x40F82B7C：0x40F82B94 ldr w8,[x19,#0x10]; cmp #2; b.ne → bl 0x40F6B898(9) → 0x40F82BA8 w0=3 → str wzr,[x19,#0x18] → b 0x40F9B334 |
| 3→4 | 0x40F9B394 str w20,[x19,#0x10] (w20=4) | 0x40F9B334 门 state==3 (0x40F9B34C..354) → bl 0x40F7CE80(3,0) → bl 0x40FA437C bit0=1 → bl 0x40FA1F14(0x12) → 0x40F9B384 w20=4; 0x40F9B398 [x19,#0x1c]=1 |
| 其他 | 0x40F9B61C(w0) | 0x40F7D828→2（0x40F7D7EC，state 3或4: sub #3,cmp #1）；0x40F82D34→0（0x40F82D0C，state==5）；0x40F9E890→5（0x40F9E85C，[+0x14]!=0 且 state∈{2,3}→清 +0x14） |

- 状态值域 0..5（0x40F9B628 cmp w19,#5）；0x40F9B61C 首 mov w19,w0; cmp w19,#5; b.hi 0x40F9B654，0x40F9B6C4 即 str w19,[x20,#0x10]。各门均为 0x0A03CE… 的 RAM 状态字/标志。

## Q2 · 0x40F9B334 的两个 caller 的 1–2 层上游
- 0x40F93D80 ← 唯一引用 0x40F76A1C（mov x0,#0x3d80; movk x0,#0x40f9,lsl16；0x40F7672C 块内）→ 0x40F76A2C x1=sp+0x20,w2=4 → 0x40F771E4 bl 0x40FA12D8 回调注册（0x40F7672C 即 Q3 的 0x04270101 块）；无 BL/B 直呼。
- 0x40F82B7C ← 唯一引用 0x40F82B40（0x40F82B24 函数）→ 同式 bl 0x40FA12D8 注册（x1=xzr,w2=0）。1 层：0x40F82B24 ← BL 0x4039D760（0x4039D72C）；2 层：0x4039D72C ← BL 0x4046F290（0x4046EDFC 起函数）。
- 核对：→0x40F9B334 BL 仅 0x40F93D88（在 0x40F93D80）、B 仅 0x40F82BBC（在 0x40F82B7C）；0x40F93D80 起点即 bl 0x40F8B030; bl 0x40F9B334。

## Q3 · 0x40F75054 header 内唯一到 0x40F7672C 的窗 = 0x40F751AC（w0=0x04270101）
- 1.7 KB header 共 4 个 br x8：0x40F750BC / 0x40F75154 / 0x40F751CC / 0x40F7525C；只有 0x40F751AC 窗可到 0x40F7672C：
  0x40F751A4 mov w8,#0xfeff; 0x40F751A8 movk w8,#0xfbd8,lsl16; 0x40F751AC add w8,w0,w8; 0x40F751B0 cmp w8,#0xf; 0x40F751B4 b.hi 0x40F756E0; 0x40F751B8..C4 x9=0x0A02AE1100; 0x40F751C8 ldr x8,[x9,x8,lsl3]; 0x40F751CC br x8
- w8 = w0 + 0xFBD8FEFF (= −0x04270101) ⇒ 窗 0x04270101..0x04270110（16 项）。index 0 块 = 0x44C8EDC0[43] = 0x40F7672C；该 16 项 0x44C8EDC0[43..58]=0x40F7672C..0x40F76BE8（[48]=0x40F77C94 公共 epilogue）⇒ **0x04270101 → 0x40F7672C**。
- 更正：M4-3h 的 43 项窗 0x40F75098 只到 index 42（[42]=0x40F766A8=0x040D002B）；0x44C8EDC0[43] 不是它的一格，而是 0x40F751AC 窗的 index 0；0x40F7672C↔0x04270101（M4-3d：冷启 1 次）。
- 复算：python .local/m4-4e/batch_m4_4e.py → .local/m4-4e/batch_m4_4e.out（1.080 s <5 s，43 CHECK ALL PASS）；文中地址/立即数/跳转均已断言。