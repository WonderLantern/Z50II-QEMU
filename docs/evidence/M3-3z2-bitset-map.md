# M3-3z2 · EG 0x0A03CF1140 / 0x0A03CF1168 Bitset 字典

- 2026-12-24 · 分支 m3/eg-bitset-map · worktree ../z502-c103-m3-3z2 · 基线 main e75c600 · 纯静态（未启动 QEMU；未改 qemu/、tools/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单批脚本 .local/m3-3z2/batch_m3_3z2.py

## §1 0x40FA2CB8 → bitset 精确长度

- 结构 {u32 bitcount@+0; u64 word_ptr@+8}（0x40FA2968: str w1,[x0]; str x2,[x0,#8]; ret）。0x40FA3450 四次 0x40FA2968(obj,0x88,ptr)：A 0x0A03CF1140→word 0x0A03CF112C；B 0x0A03CF1168→0x0A03CF1150；C 0x0A03CF1190→0x0A03CF1178；D 0x0A03CF11B8→0x0A03CF11A0。
- 0x40FA2CB8: ldr w10,[x0]; lsr w11,w10,#5; csetm w8,ne (w10&0x1f?−1:0); cinc w11,w11,ne ⇒ **words=ceil(bitcount/32)=5**（0x88=136 bit）; 循环 ldr w12,[x9,x8,lsl#2]; ldr w13,[x10,x8,lsl#2]; tst w13,w12; b.ne→1; 全 0→0 ⇒ 「A∩B 非空=1」。**136 bit = 5×u32 = 20 B**，word4 仅低 8 位有效。
- 同区：0x40FA2B90 test_bit · 0x40FA2C14 any · 0x40FA2C60 union-any · 0x40FA2BE4 同位双测 · 0x40FA2CB8 交集。默认：0x40FA3538 0x40FA2974(B,1) 全 136 位置 1；0x40FA3520.. 置 C 的 8 个默认位 0x7d,0x7e,0x5c,0x30,0x83,0x84,0x86,0x87。

## §2 set_bit / clear_bit 封装与写者

- **通用：0x40FA2B20 = set_bit(x0=bitset, w1=id)**（word=id>>5, 1<<(id&31)，已置返 0 / 新置返 1）；**0x40FA2B58 = clear_bit**（bic，有→清→返 1）；0x40FA2B90 = test_bit。
- **高层带重算：setA 0x40FA35E4 · clrA 0x40FA37C4 · setB 0x40FA3C74 · clrB 0x40FA3AAC** → 调 set_bit/clear_bit 后 0x40FA2CB8(A,B) 并写 [0x0A03CF11D4]=(A∩B==∅)，另写 [0x0A03CF11D0]=(A∩C!=∅)（值变才 strb）。
- 写者穷举（地址常量 xref）：A 13 处 / B 12 处全部是 init、上述 wrapper 的 test/intersect；无直接 str word 数组。raw 0x40FA2B20 21 个调用点里仅 0x40FA367C=setA、0x40FA3CEC=setB（余 19 属别的 bitset）。
- 调用量：setA 96/45 id，clrA 76/45，setB 17/10，clrB 21/13。B 另有 4 个数组循环（0x40FA446C→0x0A02AE3B64×8 等，数组不在 .bi）。bulk：0x40FA2974 fill · 0x40FA2A5C copy · 0x40FA2A98 or= · 0x40FA3EA0 setC 数组 · 0x40FA3F40 testA 数组 · 0x40FA3FF0 copy A→D。
- 全 47 个 A-id 的 setA/clrA 调用地址表 → .local/specs/M3-3z2-bitset-map-spec.md §4（B 表 §5）。

## §3 bit 编号对照表（查表入口）

| bit | word.bit | 置位 | 清位 | 推测/日志语义 |
|---|---|---|---|---|
| 92 | w2.28 = 0x10000000 | 无 setA/clrA 调用点 | 无 | 静态字典无写入者（仅 0x40F87728 testA(0x5c)，fn 0x40F871D8）→ 非 wrapper 路径 |
| 123 | w3.27 = 0x08000000 | 无 setA/clrA 调用点 | 无 | 同上（无静态提及） |

- A 47 个 id→setA/clrA 次数全表（bit:set/clr）：1:0/1, 35:1/1, 37:1/1, 42:1/1, 50:5/1, 51:1/1, 52:1/1, 53:1/1, 57:3/2, 58:1/1, 59:1/1, 60:3/3, 61:2/1, 62:2/2, 63:1/1, 64:4/1, 65:1/1, 66:1/2, 67:7/3, 70:1/1, 71:6/3, 72:3/2, 73:3/2, 74:2/3, 75:1/1, 76:2/2, 77:1/1, 78:3/2, 79:3/5, 80:1/1, 81:1/1, 82:1/2, 89:9/2, 90:1/1, 93:0/1, 106:1/1, 108:2/2, 109:1/1, 110:2/2, 111:1/1, 114:1/0, 115:1/0, 117:1/1, 121:1/1, 124:1/2, 126:1/1, 135:8/8。完整每 id 调用点地址表 spec §4。
- M3-3z 实测交集 = w2.28→**bit 92**、w3.27→**bit 123**（对上表首两行）。**查表结论：92/123 不在 setA/clrA 调用者字典内**——静态无任何 wrapper 写它们，下一步只能查非 wrapper 直写。
- 复跑：python .local/m3-3z2/batch_m3_3z2.py。全为静态直证，未启动 QEMU。