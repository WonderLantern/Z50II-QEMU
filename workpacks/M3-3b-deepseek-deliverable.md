# M3-3b DeepSeek 回执（5 分钟纯静态收尾）

- 工单 workpacks/M3-3b-deepseek.md；基线 375f47a；分支 m3/shutter-lens-final；worktree ../z502-c103-m3-3b
- 产物：docs/evidence/M3-3b-shutter-lens-final.md；.local/specs/M3-3b-shutter-lens-final.md；本回执
- 纯静态：未启动 QEMU、未改 qemu/、未改 project/roadmap.json。
- 1) 快门供电使能：PB11(state+0x10)+PC1(state+0x14) 成对、低有效；0x8033514 两脚同置 0（非二选一）。
- 2) 传感器 PC9/PC11 → TIM4_CH2/TIM4_CH4（TI2/TI4）；码表 0x8050bac = 3,2,0,1，起始态 2(LL)（同 Z63）。
- 3) 镜头在位 PD5（0x2001b0e8+0x34，低有效，不是 PG0）；供电输出 PF1/PF5/PD3/PG8 高有效。
- check_project.py：PASS；提交 m3/shutter-lens-final。