# M4-3e · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-3e-deepseek.md · 分支 m4/sio7-and-state20-static · worktree ../z502-c103-m4-3e · 基线 main 5f33b3f。
- 单脚本 .local/m4-3e/batch_m4_3e.py → .local/m4-3e/batch_m4_3e.out：0.227 s <5 s，32 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；窗口均 ≤2 KB。
- **Q1**：0x40C14C6C 属 0x40C14B04（state-0 块 0x40C14BFC）；x23=0x0E700000，idx=[x19+8]，x10=x23+idx*0x100（idx=7→0x0E700700）；+0x0c bit10=0x400 DMA，+0x4c RX 阈值，0x40C14C6C 为 +0x3c |=1 enable，0x40C14C80..8C +0x64 |=1 start ⇒ **SIO 7 = BVRPRO（body VR）DMA**（z63 同位注释 + 0x44C8CDF9 "BVRPRO" 服务名）；只查状态位（0x40C14C7C tbnz #5 等），**不需特定回包**，持续 clocking 即可。
- **Q2**：w8 来自结构字段 [x0+0x10]（0x40F97908 / 0x40F9EDAC ldr w8,[x0,#0x10]），同 selector 尾 0x40F97B70 / 0x40F9EFFC 写回；进入 0x20 唯一路 = state 0x10 臂（0x40F97B2C→0x40F97B38 w8=0x20 ↔ 0x40F9EFD0→0x40F9EFDC；handler 0x40F99428 / 0x40F9F38C）⇒ 纯软件状态机，无外设事件。
- **Q3**：header 43 项窗口 0x040D0001..0x040D002B（0x40F75098..0x40F750BC：w8=w0−0x040D0001，cmp #0x2a，跳表 0x0A02AEFA8）→ 第 43 项 **w0=0x040D002B**；0x44C8EDC0[43]=0x40F7672C（313 项表 0x44C8EDC0..0x44C8F788）；RAM 跳表无静态初值，此为唯一 43 项窗口 + 1-based 43rd 对应。
- 交付：docs/evidence/M4-3e-sio7-and-state20.md（36 行 ≤45）· python tools/check_project.py PASS · 已提交。
