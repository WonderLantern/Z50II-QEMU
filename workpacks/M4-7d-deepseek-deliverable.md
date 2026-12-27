# M4-7d · DeepSeek 交付回执（纯静态）

- 2026-12-25 · 工单 workpacks/M4-7d-deepseek.md · 分支 m4/tenc-endpoint-and-postshot-static · worktree ../z502-c103-m4-7d · 基线 main 1b00381
- 单脚本 .local/m4-7d/batch_m4_7d.py → .local/m4-7d/batch_m4_7d.out：0.979 s < 5 s，103/103 CHECK ALL PASS；纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）；7 capstone 窗 5140 B / 1285 ins；numpy 全图 BL/B 位扫，无 80 MB 线性反汇编。
- §1 TENC：输入地址 = W1 0x220/0x224（4 槽，bank1 +0x20）；输出 DRAM = W1 0x120..0x15c；width 0x548 / height 0x54c / pitch 0x544 / capacity 0x550；位深 W2 0x48=14；作业 kick W1 0x8 0→1（0x40c310c4 序列）；状态 W1 0x1c & 0x700（0x40c30ee0）。
- §1 0xe0000000：input=3758096384 恰是 W1 0x220 槽0；是 D980 internal-stream token 非 RAM（M4-5y / z8-d980-internal；0x40e4a8e8 的 0xe000 比较）；QEMU engine152c_request_start 对 in 只 !in || in&31 就收 → requests=1；request state 的 jobs 是字面 0 → 1 request / 0 jobs。
- §1 9 个 Z50II 多出偏移：W1 0x554/0x558/0x400/0x414，W2 0x84/0x100/0x120/0x58/0x11c 全部落位（见 evidence）。
- §2 0x40E9C9F8 BL 仅 2 入（0x40F13384 清0 / 0x40F1B1B4）；0x40F1B088 BL/B 6 入；常量码 0x39/0x3A/0x40；表 0xA02AF2420 4 项 w0<=3，[0]=0x34（0x40F1A26C），索引 1/2/3 → 0x40F1FA98 / 0x40F1A484 / 0x40F1A4A8。
- §2 拍后候选超时：0x40F1A144 通用等事件（0x40D30B7C(0xA03CDB4F0,4,0xbb8)）超时→0x34；0x40F1A414 二段 flag8/0x10 → 表[2]/[3]；0x40F1F9A4 → 表[1]。无独立机械幕帘/MCU camera-error 码。
- 交付：docs/evidence/M4-7d-tenc-and-postshot-static.md（≤45 行）· python tools/check_project.py PASS · 已提交 m4/tenc-endpoint-and-postshot-static。
