# M4-1x · 回执（DeepSeek 极速静态窄域）

- 工单 workpacks/M4-1x-deepseek.md · 分支 m4/s14-s15-writer-static · worktree ../z502-c103-m4-1x · 基线 main 1d22fd3。
- 单脚本 .local/m4-1x/batch_m4_1x.py → .local/m4-1x/batch_m4_1x.out：2.07 s <5 s，ASSERT OK；纯静态只读，仅 eg2295_0103d0.bi，窗口 0x40FFC000..0x41015000（25,600 ins）；未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json。
- **Q1**：窗口内无 S[0x14]/S[0x15] 写者（57 个 S 基址 store 无此 offset）。真写者 0x40F59A18 `strh w10,[x8,#0x14]`（0x40F58EC0 内，x8=[x21+0xA58]=S）=[[x19+0x590]+0x24E0] 16-bit 快照（S[0x16]=[+0x24E2]、S[0x17]=1）；归一化写者 0x40D75AF0 S[0x14]|=S[0x15]（0x40D75A9C，callers 0x40D73D7C/0x40D750A8）。
- **Q2**：S=0xB88 共享上下文，S=[0x0A03F54888+8]；[obj+0xA58] 唯一赋值 0x4100CF04（0x4100CDE8 内，0x4100CEE8 0xB88→0x40D31130）；指针由 0x4100211C str x19,[x21,#8]（0x410020F0）落。另一次赋值 0x40F59894（0x40F58EC0）。
- **Q3**：0x40FFC078/198 在 0x40FFA658（事件位 handler：0x40C0020C(0x0A03F546B0,0x40FFA658,0x1FFFFF)）体内；唯一前驱 0x40FFBE6C `tbz w0,#0`（0x40C7A69C(0x0A03F55AA0)：w0==0 ⇔ [x0+0x10]!=0）；需 w19 bit14 → 0x40FFBB88 → [x20+0x590]+0x24E0==0 → 0x40FFBE54。bit14 由 0x40FFF88C/0x40FFF980/0x40FFFAC8（0x40C002A0,0x4000）置；无 message id 直派。
- 交付：docs/evidence/M4-1x-s14-s15-writer.md（35 行 ≤45）· python tools/check_project.py PASS · 分支已提交。
