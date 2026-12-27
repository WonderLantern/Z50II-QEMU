# M4-8c · DeepSeek 交付回执（纯静态）

- 2026-12-25 · 工单 workpacks/M4-8c-deepseek.md · 分支 m4/power-off-40c161e0-static · worktree ../z502-c103-m4-8c · 基线 main c828b71
- 单脚本 .local/m4-8c/batch_m4_8c.py → .local/m4-8c/batch_m4_8c.out：0.116 s < 5 s，68/68 CHECK ALL PASS；纯静态只读（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）；7 capstone 窗共 844 B / 211 ins；numpy 全图 BL 位扫。
- §1 0x40c161e0 = 0x40c161a4..0x40c161e4 的 GPIO 位写助手 `str w8,[x10]`（x0[0xc] 门；x0[4] port index→0xa02d9f1c0；x0[8] bit）：bit11 + w1=0 → 写 0x08000000 → 清 port3 bit11 → 掉 power-hold。唯一调用者 0x40c083d8（在 0x40c08270 状态机内，后接 `b .` 死循环）；句柄 0xa02c38438 = 资源 0x2a = pin 表 idx42 {port3,bit11}。
- §2 L2 = 0x40c08270..0x40c08418（107 ins）: 读 0x25 句柄(idx37 {port3,bit6}) 经 0x40c161e8 → w19；0x40c02874→ldrb 0xa02c0c6e2 异常标志→w0；0x40c082c4 cmp w19,#1（须=1）、0x40c082d0 tbnz w0,#0（须=0）、0x40c0837c cmp w9,#0xa（>=10 次）→ 0x40c08388 起 [0xa02c38440]=1 → 0x40c05314 → 0x40c08a58 → 0x40c01548 → 0x40c083d8 drop。
- §3 判定 (d) emergency power-off（zf-qemu nikon-z63.c:2378-2380 三路线之三，after ten bad readings of an input）；非 (a) PC5 全程 driven 0 且 0 条 MCU_FRAME，非 (b) 待机路径 pc=0x82012f0（M2-3f:22），非 (c) 状态机不读 0x0A03CAF3EC。
- 交付：docs/evidence/M4-8c-power-off-40c161e0.md（≤45 行）· python tools/check_project.py PASS · 已提交 m4/power-off-40c161e0-static。