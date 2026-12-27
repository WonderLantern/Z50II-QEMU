# M4-1r DeepSeek 回执

分支 m4/clr92-caller · 基线 main acb6a08 · worktree ../z502-c103-m4-1r · 纯静态，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
产出：docs/evidence/M4-1r-clr92-caller.md（32 行）；.local/m4-1r/batch_m4_1r.py → .local/m4-1r/batch_m4_1r.out（0.96 s，R13/R14 ASSERT OK）。
① 函数入口 0x40FFC7FC：0x40FFC7F8 ret 后 `sub sp, sp, #0xb0`；0x40FFD048 在其大 switch 内。
② 无直接 BL/B（256KB 0 条）、无 8B 字面量；256KB 33 个 mov/movk 构建块里 10 个 0x41080DDC 注册点 → 状态/消息回调（非 GIC/MMIO 直调）。
③ 分发消息号 w0=0x041E0001：0x40FFCA6C..0x40FFCA78 cmp w0,#0x41e0001 → b.eq 0x40FFCFE0。
④ 触发条件：w0==0x041E0001 → [0x0A03F548B0]==2（M4-1q 已进 state2）→ 0x40FE16E4(0x0400270A,1,..)==0 → 0x40EA1354 → 0x40FFD06C w0=0x5c → clrA(92)。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m4/clr92-caller。
