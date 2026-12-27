# M4-2n · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-2n-deepseek.md · 分支 m4/40f4052c-bit5-root-static · worktree ../z502-c103-m4-2n · 基线 main 5a7d9b1。
- 单脚本 .local/m4-2n/batch_m4_2n.py → .local/m4-2n/batch_m4_2n.out：0.791 s <5 s，61 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；窗口 0x40F40300..0x40F40600（192 ins）等窄窗，未全 80 MB 线性反汇编。
- **Q1**：0x40F4052C 所在函数入口 **0x40F404DC**（stp x19,x30,[sp,#-0x10]!；前 40F404D8 ret）。0x40F404DC→0x40F4052C 无任何条件分支（cond 集空，唯一分支=尾 b 0x40F55CAC）⇒ 门控=被调度。body：40F404E4 w0=0xd→bl 0x40F61EB8（slot 0xd=0x0A03CE7688 表）；40F404F0..14 造 0x0A03CE3765/0x0A03CE2F90、w2=0x50→bl 0x41248500（copy 0x50B）、40F4051C strb 1；40F40524 w0=0x20→40F4052C b 0x40F55CAC。无 bl 0x40F0E2D8/0x40FAEF00 日志，无字符串。
- **Q2**：L1 0x40F3F7BC @0x40F3FC50 造 x0=0x40F404DC→bl 0x40F3DC14（入队 0x0A03CE1048 + 0x40C002A0(0x0A03CE0FF0,1)）←0x40F99950 / 0x40F9F244（0x40F994A8 / 0x40F9F14C）← state selector 0x40F978F8 / 0x40F9EDA0：state-code 0x20→0x40F994A8+mask0x400 / 0x40F9F14C+mask8；0x40F9739C→0x40F978F8；0x40F76768→0x40F75054 的 0x40F7672C 块（0x44C8EDC0[43]）。
- **Q2 续**：至 L3 的精确条件=**state-code 0x20**（同值命中两套状态机）；全链纯 EG 软件状态机，无 GPIO/TIM/ADC 外设条件。message ID 未定（dispatch 走 RAM 0x0A02AE… 跳表，静态无初值）；已排除误路 0x040B1104→0x40F765F8（CFG 不达 0x40F7672C）。
- **Q3**：bit0 0x40F40C8C=[0A03CE3218]!=0支（清bit11、[0A03CE4BB4]=1）；bit1 0x40F40CA8=同支==0∧[x19+0x20]&8==0（清bit17）；bit2 0x40F40CCC=0x40F407A0 出口恒发 b；bit3 0x40F55764=[x19+0x590]+0x24e0≠0支（清bit12）；bit4 0x40F55830=0x40F54E2C 尾恒发。bit0..2 同出 0x40F407A0；bit3/4 同出 0x40F54E2C。
- 交付：docs/evidence/M4-2n-40f4052c-root.md（39 行 ≤45）· python tools/check_project.py PASS · 已提交。
