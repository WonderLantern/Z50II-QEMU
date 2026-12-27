# M4-5q · 回执（DeepSeek 纯静态）

- 2026-12-25 · 工单 workpacks/M4-5q-deepseek.md · 分支 m4/0a035d2ea0-bit2-bit5-static · worktree ../z502-c103-m4-5q · 基线 main fbf1d25。
- 单脚本 .local/m4-5q/batch_m4_5q.py → .local/m4-5q/batch_m4_5q.out：1.128 s <5 s，76/76 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；19 个 capstone 窗最大 0x418 B，全图 numpy BL/imm 位扫，无 80 MB 线性反汇编。
- §1 event group = 0x0A035D2ED8（0x40C0020C: add x0,x20,#0x38→0x40D308E4）；全图 6 个 0x0A035D2EA0 构址点: 注册 0x40D73B88 / bit0 0x40D74D50 / bit2 0x40D75B94→setter 0x40D75B44(w1=4→0x40D75BC8 bl 0x40C002A0) / bit5 0x40D75C5C→setter 0x40D75C0C(w1=0x20→0x40D75C90 bl 0x40C002A0) / bit3 0x40D769D0 / state 0x40D77070。setter 门: [0x0A035D2F20]==1 或 [arg0]==0→返 0；callers 0x4100CBA0←0x40D75B44、0x4100CA88←0x40D75C0C，同属 0x4100C9E8 ←0x40FFC198/0x40FFE5B0；0x40FFE5B0∈0x40FFE3A8 msg 0x0411000A（M4-1w 85 次），0x40FFC198∈0x40FFA658 bit14 支（0x40FFBAA0，M4-1w 0 次）。
- §2 0x40D73CF4..0x40D74690 18 条件支 / 0x40D746C4..0x40D74AF0 6 条件支；CFG 全两臂可达 0x40D74688 / 0x40D74AEC（reach 651/935），gates=0，无预发送出口 → 块内无门。条件清单见 evidence §2。
- §3 0x041E0002 = bit3：w20=0x041E0001 只 0x40D74688(bit2)/0x40D74AEC(bit5) 用；0x40D74BA0 add w0,w20,#1 → bit3 块 0x40D74B30 → 0x40D74BA8 ldr x8,[0x0A035D5260]; blr → 0x041E0002（42 次=bit3）。
- 交付：docs/evidence/M4-5q-0a035d2ea0-event-setters.md（≤45 行）· python tools/check_project.py PASS · 已提交。
