# M3-3z2 DeepSeek 回执

分支 m3/eg-bitset-map · 基线 main e75c600 · worktree ../z502-c103-m3-3z2 · 纯静态（未启动 QEMU，未改 qemu/ 与 project/roadmap.json）。
产出：docs/evidence/M3-3z2-bitset-map.md；.local/specs/M3-3z2-bitset-map-spec.md；.local/m3-3z2/batch_m3_3z2.py（单批）。
① §1：0x40FA2CB8 逐 word tst：n=[x0]（A/B 均 0x88=136）→ words=ceil(136/32)=5 ⇒ 5×u32=20 B（word4 低 8 位有效）；[x0+8]=wordptr，A→0x0A03CF112C，B→0x0A03CF1150。
② §2：通用 set_bit=0x40FA2B20、clear_bit=0x40FA2B58、test_bit=0x40FA2B90；高层带重算：setA=0x40FA35E4 · clrA=0x40FA37C4 · setB=0x40FA3C74 · clrB=0x40FA3AAC（重写 [0x0A03CF11D4]=(A∩B==∅) 与 [0x0A03CF11D0]=(A∩C!=∅)）。
③ §2：写者穷举：A 13 处 / B 12 处地址常量全部属 init/上述 wrapper/测试，无直接 str；raw set_bit 21 点中仅 0x40FA367C=setA、0x40FA3CEC=setB。
④ §2：调用量 setA 96/45 id · clrA 76/45 · setB 17/10 · clrB 21/13；B 另有 4 个数组循环（0x0A02AE3B64×8 / 0x0A02AE300C×6 / 0x0A02AE3AD0×4）。全 bit_id→调用点表在 spec §4/§5。
⑤ §3：bit 对照表重点：bit 92=w2.28（0x10000000）、bit 123=w3.27（0x08000000）均**无 setA/clrA 调用点**（唯一静态提及 testA(0x5c)@0x40F87728，fn 0x40F871D8）→ 非 wrapper 路径；全 47 个 A-id 表见 spec §4。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m3/eg-bitset-map。