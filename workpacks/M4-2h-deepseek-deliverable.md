# M4-2h · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-2h-deepseek.md · 分支 m4/0400270a-and-release-gate-static · worktree ../z502-c103-m4-2h · 基线 main 9ce8ec5。
- 单脚本 .local/m4-2h/batch_m4_2h.py → .local/m4-2h/batch_m4_2h.out：1.27 s <5 s，71 CHECK ALL PASS；纯静态只读（未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json）；0x270a 全图 4-byte 立即数筛 24 站 + 局部窗口；未全 80 MB 线性反汇编。
- **Q1**：0x0400270A 读写者＝0x40E91944 读 4 站（0x40FFC504/0x41002784/0x41002AD4/0x41006D70，setA(92) 后同型 NG 检查）＋0x40E9190C 读 3 站＋0x406AEEE0 读 4 站＋0x40EA1354 读 1 站；0x40FE16E4 写 2 站（0x40FFD02C/0x40FFE030→置1）。是 FrontEndService 通用 state item，非 Live-View/Still/AF/Shutter/Silent 专用 gate。
- **Q2**：0x041E0001＝放行（state==2→0x40FE16E4 置 0x0400270A=1→clrA(92)）；0x041E0002＝预置（0x40FFD084：槽13释放→0x30B 块→0x0A03F57770→0x0A03F54850=1，不碰 0x0400270A/bit92）。bit2/5→0001，bit3→add w0,w20,#1→0002。
- **Q3**：全按 state0：0x40FA6C70→0x40FA6F70→bl 0x40FA39A4→ldrb [0x0A03CF11D4]→tst→0x40FA6F7C csinc→w20=1→0x40FA72AC→0x40FA72BC state←1→0x40FA72F4；读前无更早拒绝。A∩B = bit92|bit123 两位，不是 bit92 唯一。
- 交付：docs/evidence/M4-2h-0400270a-and-gate.md（42 行 ≤45）· python tools/check_project.py PASS · 已提交。
