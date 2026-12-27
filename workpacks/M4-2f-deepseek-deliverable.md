# M4-2f · 回执（DeepSeek 极速静态窄域）

- 工单 workpacks/M4-2f-deepseek.md · 分支 m4/bit92-meaning-and-40d750a8 · worktree ../z502-c103-m4-2f · 基线 main 82a09b5。
- 单脚本 .local/m4-2f/batch_m4_2f.py → .local/m4-2f/batch_m4_2f.out：0.41 s <5 s，41 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）。窗口 0x40D73B80..0x40D75C60 + 0x40FFC7FC/0x40FFD048 + 0x4100C9E8 门；未全 80 MB 线性反汇编。
- **Q1**：bit 92 (0x5c)＝FrontEndService 的 0x0400270A 状态项「未通过」NG 位（0x0A03CF1134 bit28）；置 0x40FFC4E0（0x40FFC464 w0==2）；清 0x40FFD048（clrA92，0x041E0001 支）；x3=0x0A02AE6BF1→"FrontEndService.c"（0x44C94BF1）；0x40FFD018 [0x0A03F548B0]==2。
- **Q2**：0x40D750A8→0x40D75A9C 的门 = S[0x14]/S[0x15]：0x40D75ACC..0x40D75AF0 ⇒ S[0x14]=S[0x14]?1:S[0x15]；3 次 hits S[0x14]/S[0x15]=00/00 → S[0x14] 仍 0 → 0x4100C9E8 0x4100CA04/0x4100CAB8 走 0x4100CC34 → 不到 0x4100CA88/0x4100CBA0 → 0x40D73BF8 w19 无 bit2/bit5 → 无 0x041E0001。false 字段 S[0x15]（源 [[x19+0x590]+0x24E0]=0）。
- 交付：docs/evidence/M4-2f-bit92-meaning.md（32 行 ≤45）· python tools/check_project.py PASS · 已提交。