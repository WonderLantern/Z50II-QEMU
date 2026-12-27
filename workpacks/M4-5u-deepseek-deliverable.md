# M4-5u · 回执（DeepSeek 纯静态）

- 2026-12-25 · 工单 workpacks/M4-5u-deepseek.md · 分支 m4/aesv-4100c9e8-gate-static · worktree ../z502-c103-m4-5u · 基线 main 9c3f22c。
- 单脚本 .local/m4-5u/batch_m4_5u.py → .local/m4-5u/batch_m4_5u.out：0.938 s <5 s，71/71 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；35 capstone 窗 max 0x400 B 总 0x39E4 B，全图 numpy BL 位扫 332812 条，无 80 MB 线性反汇编。
- §1: 0x40FFE548 w8=0x0411000A → 0x40FFE550 cmp / 0x40FFE554 b.ne 0x40FFECE8 返；唯一正面闸 0x40FFE590 bl 0x40C7A9B8(0x0A03F56D18,x19,0) → 0x40FFE594 cbz x0→0x40FFEA60（w0=0xA,w1=0xE9B→0x40FFF114）；0x40FFE598 tbz w21 非闸（两臂汇 0x40FFE5A4）；0x40FFE5A8 bl 0x4100B538 → 0x40FFE5B0 bl 0x4100C9E8。
- §2: 0x4100C9E8 256 ins/48 BB；S=[x19+0xA58]；S[0x14]!=0 & S[0x17]==0 → w9=1 → 0x4100CA24 bit5 臂；否则 w9=2 → 0x4100CABC bit2 臂（S[0x14]==0 → S[0x15]!=0→bit2 臂）。两臂首闸 0x4100C5C0(x19,0x80)（clz→idx7，0x0A03F56E00[7] 一次性申领，w0&1）→ 0x4100CA30 / 0x4100CB48 tbz → 0x4100CC54 早退；==1 才走 0x41248500 memcpy → 0x4100CA88 bl 0x40D75C0C / 0x4100CBA0 bl 0x40D75B44（BL 扫全图各唯一）。
- §2 机械闸: bit5 13 条 / bit2 11 条（共同 10）；总 32 条件支、24/29 块可到两靶块；见 evidence。早退 0x4100CC54 epilogue。
- §3: 全图写 [0x0A035D2F20] 5 条: 0x40D73D78 str w8 [1]; 0x40D7402C str w10 [2]; 0x40D74750 str w10 [1]; 0x40D74B28 str w8 [2]; 0x40D74EBC str wzr [0]。读仅 0x40D75B78/0x40D75C40；构址 0x40D73D50/0x40D74720/0x40D74EA8/0x40D75B68/0x40D75C30。
- 交付：docs/evidence/M4-5u-aesv-4100c9e8-gate.md（≤45 行）· python tools/check_project.py PASS · 已提交。