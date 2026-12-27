# M4-3h · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-3h-deepseek.md · 分支 m4/msg-040d002b-sender-static · worktree ../z502-c103-m4-3h · 基线 main 8367611。
- 单脚本 .local/m4-3h/batch_m4_3h.py → .local/m4-3h/batch_m4_3h.out：0.842 s <5 s，39 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；窗口均 ≤2 KB。
- **Q1**：0x040D002B 全图无 4B 字面量、无 movz+movk 直构；唯一构造口 0x40F61F10/1C（mov w8,#0x40d0000; orr w0,w0,w8; br x2）的 129 个 BL 调用点里 w0=0x2b 恰 3 处：0x40F4C6C0 / 0x40F4C720 / 0x40F4CD94（同属 0x40F4AE2C）。门：A [0x0A03CE3BFD]==0 && [0x0A03CE3BFE]==1 && [0x0A03CE2F58]!=0；B [0x0A03CE3AD0]==3 && 槽 0x0A03CE7688[0x2b]（0x40F47DD8 注册）非 0；C [0x0A03CE3C00]==0 && 同 A 三条件。纯 EG RAM 软件状态机，无外设/中断。
- **Q2**：窗口 0x40F75098..0x40F750BC（cmp #0x2a，43 槽；x9=0x0A02AE0FA8，非 0x0A02AEFA8）按 index=w0−0x040D0001 读 0x44C8EDC0 313 项表： [42]=0x40F766A8=0x040D002B、[22]=0x40F77C94=公共 epilogue（0x040D0017 无动作）、[43]=0x40F7672C → w0=0x040D002C 越窗 ⇒ **M4-3e 的 [43]↔0x040D002B 是 off-by-one**，0x40F7672C↔0x040D002B 不成立（消息号未定）。
- **Q3**：0x40F9B3EC 是 0x40F9B3DC 块尾 b 0x40F9739C（函数 0x40F9B334，x19=0x0A03CE8470）；[x19+0x10]==3 → …bl 0x40FA437C bit0 → … → 0x40F9B39C cbz [x19] → w0=3,x1=xzr → 0x40F9739C（x1==0 走 0x40FAae40，无 payload；[x19+0x10]=0→0x40F978F8 选择器）⇒ 同一 state 机独立旁路。
- 交付：docs/evidence/M4-3h-040d002b-sender.md（30 行 ≤45）· python tools/check_project.py PASS · 已提交。
