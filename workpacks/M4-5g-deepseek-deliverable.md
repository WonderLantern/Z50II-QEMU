# M4-5g · 回执（DeepSeek 纯静态）

- 2026-12-25 · 工单 workpacks/M4-5g-deepseek.md · 分支 m4/150c-bit5-isr-static · worktree ../z502-c103-m4-5g · 基线 main 85f225e。
- 单脚本 .local/m4-5g/batch_m4_5g.py → .local/m4-5g/batch_m4_5g.out：0.44 s <5 s，36/36 CHECK ALL PASS（整进程 0.76 s）；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；numpy 4-byte 向量筛 + ≤1 KB 局部反汇编，未全 80 MB 线性反汇编。
- ISR 入口 0x40c1fd64 / GIC INTID 0x106 (262，SPI 0xE6)：注册块 0x40c1fcb4，0x40c1fce0 w0=0x106 → bl 0x40c00710；同块 0x106..0x10a → 0x40c1fd64/0x40c1fea0/0x40c1ff10/0x40c1ff9c/0x40c2000c；与 zf-qemu nikon-z63-z9lab.c:21823 `qdev_get_gpio_in(gic,0x106-32)` 同号；ctx 0x0a280d6a8，[ctx+8]=150c 块基址。
- 0x40c1fd64 无条件读 0x150c0204/0210/021c → 原值写回 W1C（含 0x210 bit5）；`tst w9,0x7efdc00` 只管 0x21c stop-cause；0x40c1fe78 回调 [ctx+0x10](0x41030001,x1=sp 快照) → 0x40caead4 消费者：w20=[0x0a302ec08]&0x210 → 0x40caece8 tbnz #5 → 0x40caef14 w0=0x200000 (0x40cb0eac / 0x40d309b4 0x0a302cb60)。
- 屏蔽 bit5：运行时唯一按位写口 0x40c206ac 的 BIC 支（w1=0，[x2+4]→0x20c@0x40c207c8）；能到它并带 bit5 的只有 0x40caf908(w1=0) 收尾支 0x40cafe20 / 0x40cb0afc（输入位集 bit3→0x40caf9dc orr #0x20）。0x40caf5d0(w1=1 初装)静态 0x240000 不含 bit5；0x40cb0d98 w1=0 但 x2[1]=0。无按 bit5 的专门屏蔽位/跳 W1C 支路。
- 其它状态/清除偏移：同 ISR 还读+写回 0x150c0204、0x150c021c（配 0x150c0200/0x150c0218 掩码）；ISR 未引用 0x208/0x214/0x220；0x150c0214 只在 config writer 0x40c0ed1c..28。
- 交付：docs/evidence/M4-5g-150c-bit5-isr.md（36 行 ≤45）· python tools/check_project.py PASS · 已提交。