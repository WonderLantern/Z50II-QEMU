# M4-1z · 回执（DeepSeek 纯静态窄域）

- 工单 workpacks/M4-1z-deepseek.md · 分支 m4/offset-24e0-and-bit14-static · worktree ../z502-c103-m4-1z · 基线 main e9fdce9。
- 单脚本 .local/m4-1z/batch_m4_1z.py → .local/m4-1z/batch_m4_1z.out：1.46 s <5 s，ASSERT OK；纯静态只读，仅 eg2295_0103d0.bi；未启 QEMU，未改 qemu/、tools/、tests/、project/roadmap.json。
- **Q1**：唯一非零写者 0x40E9579C：0x40E96794/9C/A4 strb → [+0x24e0..2]，x19=[x19+0x590]（0x40F59318 bl，x1=x21=0x40F58F40 存的 [x19+0x590]）；0x24E0=[x21+0x18]，w10/w9 为布尔式。清零写者 0x40F51328、0x40F559CC/D0 只写 0；36 处 movz #0x24E0 其余皆读。
- **Q2**：0x40F58EC0 为 0x40F58EA8 函数体中段；bl 0x40F58EA8 唯一 0x40F58A48 ∈0x40F55CAC（w0 位图链），bl 0x40F58EC0=0，无指针/vtable。0x40F55CAC 21 个 BL/B 调用方（w0 位图，不是消息号）。
- **Q3**：0x40FFF88C/0x40FFF980 ← 0x40FFF710 子分发 table 0x44C93E18[4] → w0=0x04220005 → 0x40FFF83C 块；0x40FFFAC8 非 w0 消息：0x40FFFA80 由 0x40D30504 注册（0x40FFC6C4，x0=0x0A03F54790），0x40FFE3A8 CFG 不可达。0x40FFE3A8 top-switch 闭包止于 0x40FFF708，不含三点。
- **[0x0A03F55AA0+0x10]**：0x40C7A890 count++（0x40C7A8DC），唯一调用 0x41007DFC ∈0x41007CD4；前置 [obj+0x590]+0x24E0==0。
- 交付：docs/evidence/M4-1z-24e0-and-bit14.md（36 行 ≤45）· python tools/check_project.py PASS · 分支已提交。
