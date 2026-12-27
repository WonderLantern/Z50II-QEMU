# M4-1r · 0x40FFD048（clrA(92)）的函数入口与调用者（纯静态）

- 2026-12-24 · 分支 m4/clr92-caller · worktree ../z502-c103-m4-1r · 基线 main acb6a08 · 纯静态（未启动 QEMU；未改 qemu/、tools/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单批脚本 .local/m4-1r/batch_m4_1r.py → .local/m4-1r/batch_m4_1r.out（脚本 0.96 s / 墙钟 1.27 s，<5 s）
- 窄域：只反汇编 0x40FFC800..0x40FFD200 的 640 条；BL/B 引用只在 0x40FE0000..0x41020000（256 KB，65536 条）内扫；8 B 指针用 bytes.find

## §1 函数入口 = 0x40FFC7FC

- 0x40FFC7F8 ret 之后紧接 0x40FFC7FC `sub sp, sp, #0xb0` → 0x40FFC800 `stp x23,x22,[sp,#0x80]`；0x40FFD048 在其大 switch 内（0x40FFD018 检查 [0x0A03F548B0]==2）。
- 同族：0x40FFE3A8 是另一 switch handler（部分同一 0x41080DDC 注册点亦构到它）。

## §2 调用者 / 分发消息号

- 无直接 BL/B：0x40FE0000..0x41020000 全扫 65536 个 u32，BL/B 目标==0x40FFC7FC 的 0 条；全文件 8 B 字面量 bytes.find 0 条、4 B 0 条 → 不是直接 call。
- 256 KB 内 33 个 mov/movk 构建 0x40FFC7FC 的块；其中 10 个块后随 0x41080DDC 调用点（近邻构到 0x40FFC7FC，R14）→ 回调登记：
  4100481C 410074C0 41008024 41008288 41008370 41009540 410099A4 4100A5F4 4100D004 4100D0C8
- 例 410047EC..4100481C：x8=0x40FFC7FC → [sp+0x10] 描述符 → w0=1 调 0x41080DDC。⇒ 0x41080DDC 注册池里的状态/消息回调，由分发器以 w0=消息号、x1=上下文调用（非 GIC INTID/MMIO 直调）。
- 通往 0x40FFD048 的消息号：0x40FFCA6C `mov w8,#1`；0x40FFCA70 `movk w8,#0x41e,lsl16` → w8=0x041E0001；0x40FFCA74 `cmp w0,w8`；0x40FFCA78 `b.eq 0x40FFCFE0` ⇒ w0==0x041E0001。

## §3 触发条件链（w0==0x041E0001 后）

- 0x40FFCFE0: bl 0x4100b7b4(x19) → bl 0x40d313c0(0x0A03F54714,0x11) → w21。
- 0x40FFD018 `ldr w8,[0x0A03F548B0]` → `cmp w8,#2` → `b.ne 0x40FFDDD8`；须 FrontEndService state==2（M4-1q 实测已 3 次进 state2）。
- 0x40FFD048 `bl 0x40FE16E4(0x0400270A,1,0,0x0A02AE6BF1,0xAC5)` → `cmn w0,#2` / `cbnz w0,0x40FFDDC4`：返回值必须为 0。
- 0x40FFD058 `bl 0x40EA1354` → 0x40FFD06C `w0=0x5c` → ldr x8,[0x0A03F54768]; ldr x8,[x8,#8]; blr x8 = clrA(92)。
- 结论：缺的是 w0=0x041E0001 这条消息；满足 state==2 且 0x40FE16E4 返回 0 时 0x40FFC7FC 才走到 0x40FFD048 的 clrA(92)。

## §4 复算

- `python .local/m4-1r/batch_m4_1r.py` → .local/m4-1r/batch_m4_1r.out（0.96 s，R13/R14 ASSERT OK）。
- 数据点：R1 640 条；R4 0 条；R5 0/0；R7 33 块；R11 13 站点（其中 10 个 nearEntry，R14）。
- 注：0x40FFC7FC switch 的其余消息不符即走 0x40FFE394 return；本判定只对 0x041E0001 一路。
