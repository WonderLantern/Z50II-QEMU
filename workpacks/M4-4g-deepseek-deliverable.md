# M4-4g · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-4g-deepseek.md · 分支 m4/40f82538-gate-static · worktree ../z502-c103-m4-4g · 基线 main fd5a6d3。
- 单脚本 .local/m4-4g/batch_m4_4g.py → .local/m4-4g/batch_m4_4g.out：1.066 s <5 s，36 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；只 disasm 0x40F82538..0x40F82960 1064 B/266 insn + 小窗。
- **Q1**：0x40F82538 返回 1 需 18 步全过（表内 1..18：state==0 → 0x40E9190C(0x2012)==8 → 0x40F45D6C()&1==0 → 0x40F45F04()&1==0 → 0x40FA3F40(7,0x0A02AE2568)==0x88 → … → ([0x0A03CE8C40]|[0x0A03CE8D4C])!=0）；任一失败 tag + 0x40FAEF00(0x16) → w0=0；第 17 步子门 0x40F827C8 已在证据展开。
- **Q2**：0x40F82870 ←(B)0x4039D660 @0x4039D620 ←(BL)0x40410174 @0x404100D0 ←(BL)0x4041203C @0x40412014 ←(B)0x4040D144/0x4040FB70（state==5 链）。0x40F82870: 0x40FA00DC(0x2c) → 0x40FA12D8(0x40F828CC,x1=x20,w2=8) 注册。
- **Q3**：0x4046EDFC = w0 事件码巨型跳表分派器（0x429B43C8 主表；唯一 BL 0x4046FA74；0x449F0100 指针表），0x4046F290 在 0x404165FC()&0xff==4 支路 → 0x4039D72C → 0x40F82B24；±512B 无串。CE8470+0x20 == 0x0A03CE8490 word0，实为独立全局 bitmask（0x1f），位测试/改位 46 处（0x40F87540、0x40F87644、0x40F87E58 等）。
- 交付：docs/evidence/M4-4g-40f82538-gate.md（45 行 ≤45）· python tools/check_project.py PASS · 已提交。
