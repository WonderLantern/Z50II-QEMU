# M4-2l · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-2l-deepseek.md · 分支 m4/40f55cac-21-callers-static · worktree ../z502-c103-m4-2l · 基线 main 9b7317b。
- 单脚本 .local/m4-2l/batch_m4_2l.py → .local/m4-2l/batch_m4_2l.out：0.527 s <5 s，59 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；窗口 0x40F55CAC..0x40F58EA8 3199 ins + 0x40F3F158..0x40F3F1B8 25 ins + 0x40F58940..0x40F58A60 72 ins；未全 80 MB 线性反汇编。
- **Q1**：21 个 BL/B 调用点全列于 evidence 表（16 BL + 5 B）。w0：40F3CC10=1, 40F3F0AC=0x6000, 40F4052C=0x20, 40F40C8C=1, 40F40CA8=2, 40F40CCC=4, 40F44A74=0x4000, 40F4A348=[x19+0x10], 40F55764=8, 40F55830=0x10, 40F56D34=0x40000, 40F56E40=0x80/0x100, 40F5882C=0x40★, 40F58BA0=0x100, 40F5CDAC=0x1000, 40F5CDC0=0x1000, 40F5D74C=0x2000, 40F5EFBC=0x800, 40F5F034=0x1000, 40F5F214=0x8000, 40F60010=0x200。
- **Q1 续**：0x80240(bit6|9|19；不是 0x800240) 交者仅 40F5882C(0x40,bit6) 与 40F60010(0x200,bit9)；bit19 由初值 0x0BFE00 自带。bit6 唯一 40F5882C 是 0x40F55CAC 自身体内 0x14020 支尾的自递归（先过 0x14020=bits5|14|16，缺 bit5←40F4052C 0x20；40F587A8→40F58800→41087B94()==1→0x40F3F158(0x80000)+41089534(40F3BD88)→w0=0x40）；无 AE/曝光/Sensor-Sync/Mode-Ready 外部通知。
- **Q2**：0x40F3F158(w0)=[0x0A03CE2F10]&=~w0（40F3F170 w20=w0；40F3F17C 0x40D30D18 锁 → 40F3F194 bic → 40F3F198 str → 40F3F1AC 0x40D30C88 解锁）→ 0x40F3F158(0x40) 清 bit6 不是判断。过闸条件 (w28&0x80240)==0x80240 ∧ ([0x0A0292F4CC]≠1 ∨ [0x0A03CE2F64]==0xe) → 0x40F58A1C → 0x40F58A48 bl 0x40F58EA8。
- **Q3**：不是 AE 通知；M4-2k HUD [0x0A03CE2F10]=0x0BFE00（含9,19 缺6）→ 0x80240 闸不过 → 0x40F58EA8 全 0 次 → clrA(92) 不发生；[0x0A0292F4CC]=3(≠1) 不拦。
- 交付：docs/evidence/M4-2l-40f55cac-callers.md（35 行 ≤45）· python tools/check_project.py PASS · 已提交。
