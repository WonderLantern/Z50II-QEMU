# M4-5c · 回执（DeepSeek 纯静态）

- 2026-12-25 · 工单 workpacks/M4-5c-deepseek.md · 分支 m4/set-bit92-callers-static · worktree ../z502-c103-m4-5c · 基线 main d5d1b50。
- 单脚本 .local/m4-5c/batch_m4_5c.py → .local/m4-5c/batch_m4_5c.out：0.75 s <5 s，68 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；4-byte 向量筛 mov w0,#0x5c (0x52800B80) 39 候选 + ±6 insn 窗口，未全 80 MB 线性反汇编。
- 全图 setA(92)/clrA(92) 共 6 站：4 set（0x40FFC4FC / 0x41002774 / 0x41002AC4 / 0x41006E28）＋2 clr（0x40FFD06C / 0x40FFE064）；无 0x0A03CF1134 直接写入。
- 上游：0x40FFC464 唯一 BL caller 0x4100D7C0（0x4100D7B0，w0∈{2,3} 门）← 0x40D6C5A8 blr x8（0x40D6C448 DataReadPhase 全模块 phase-2 sweep；getter 0x4100D770→obj 0x0A0297EF90[8]→0x4100D7B0，w0=2）。bit92=DataReadPhase 常规 phase-2 初始化位，非 error/timeout。
- 三个同型点：0x41002784 ← fn 0x41002624 w1==0 支（0x40F61908 的 w21=0，w19∈{0,1}）；0x41002AD4 ← fn 0x41002A84（0x40F502A0，[x19]==4 / w2==0xd…）；0x41006D70 ← fn 0x41006D50（0x40F61530，0x40F43AFC&1→0x40F5CEB4!=0→0x407ACEE4&1）。
- 交付：docs/evidence/M4-5c-set-bit92-callers.md（32 行 ≤45）· python tools/check_project.py PASS · 已提交。
