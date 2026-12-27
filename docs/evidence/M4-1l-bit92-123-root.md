# M4-1l · bit 92 (0x40FFC464) / bit 123 (0x40F0ECF4) 源头与清零条件（纯静态）

- 2026-12-24 · 分支 m4/bit92-123-root · worktree ../z502-c103-m4-1l · 基线 main d8c43f3 · 纯静态（未启动 QEMU；未改 qemu/、tools/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单批脚本 .local/m4-1l/batch_m4_1l.py → .local/m4-1l/batch_m4_1l.out

## §1 bit 92 源头与清零条件

- 0x40FFC464 全长 320 条（0x40FFC464–0x40FFC7F8）：`cmp w0,#3`→0x40FFC534；`cmp w0,#2; b.ne 0x40FFC7F0`。w0==2 支路 0x40FFC48C–0x40FFC530（唯一 setA(92)）；w0==3 支路 0x40FFC534–0x40FFC7EC 是参数初始化（0x41018074 等），无 setA/clrA(92)；其它 w0 直接 ret。
- w0==2 序列：0x40FFC4B8–C4 写 [sp+0x1c]=0x140C 后 `bl 0x41037830` → 0x40FFC4C8 `tbnz w0,#0`（恒真）→ 0x40FFC4E0 `bl 0x40EA17DC; str x0,[0x0A03F54768]; ldr x8,[x0]; w0=0x5c; blr x8` → setA(92)（LR 0x40FFC504）→ 0x40FFC504 `w0=0x0400270A; w1=0; bl 0x40E91944` → 0x40FFC52C `bl 0x40EA1354` → ret。
- 0x41037830 恒返 1（`bl 0x4104C618` 后 `mov w0,#1; ret`）；0x4104C618 只把 0x140C 两字节落下：低 0x0C→[0x0A0472DD90]，高 0x14→[0x0A0472DD94]。**非判定：0x3A3D 日志支路为死路（更正 M4-1j「0x41037830 失败打 0x3A3D」）**。
- 0x40E91944→0x40EEEDC8(mode 1)→0x40FE1708(单条, x4=0x0A02B67E3F,w5=0x7e4)→0x40FE1614：1-item 状态项查询；读 0x0400270A 当前值，t=1.126 s 返回 0（打 0x3A4B）→ 该状态项为 0。0x0400270A 即「通过」判定用的状态位（置 1 的写接口是 0x40FE16E4）。
- 入口：0x4100D7B0 `and w8,w0,#0xfffffffe; cmp #2; b.ne→ret; bl 0x40FFC464`；M4-1j CTX t=1015188 cpu2 `pc=0x40ffc464 x0=2 x1=7 x30=0x4100d7c4`，t=1126573 setA(92)。w0==2 支路无条件 setA：0x41037830 恒 1，必走 0x40FFC4E0。
- **clrA(92) 只有两条**（facade 0x40EA17DC 的 [x0+8] 槽；均先 0x40FE16E4(0x0400270A,1,...) 置 1）：① 0x40FFD048（前置 0x40FFD018 [0x0A03F548B0]==2；x3=0x0A02AE6BF1,w4=0xAC5）→0x40FFD058 bl 0x40EA1354→0x40FFD06C `w0=0x5c; ldr x8,[0x0A03F54768]; ldr x8,[x8,#8]; blr x8`；② 0x40FFE04C（前置 0x40FFE020 0x40D73888(0x3e7)==1，w4=0x857）→0x40FFE064 同槽。冷启动两条未走（M4-1j 201 次 clrA 无 92）。
- 另 3 处 w0=0x5c：0x41002774 / 0x41002AC4 / 0x41006E28 仍是 [x0] 槽 setA(92)（非清）；直接 setA/clrA 调用点无 id 92/123（93/66 全查无 0x5c/0x7b）。启动不置 92 只有不调 0x4100D7B0(w0=2)：w0==2 分支内无否分支可绕，事后只能靠上面两条 clrA。

## §2 bit 123 源头与清零条件

- 0x40F0ED64 `mov x20,#0xb638; movk #0x3cd<<16; movk #0xa<<32` ⇒ **x20=0x0A03CD0B638**（0x40F0F2C0 的 x22 同）。[x20]=状态号 0..5（0x40F0ED74 cmp #5 → 跳表 file 0x44C9E040 = 0x40F0ED98 / 0x40F0EE68 / 0x40F0EEF4 / 0x40F0F098 / 0x40F0F114 / 0x40F0F130）。
- **更正 M4-1j 的「w0=0x800 支路」**：0x40F0ED58 `tbz w19,#0xc → 0x40F0F29C`，w19=0x800 时在此直返，静态到不了 0x40F0F174（CFG 穷举 6 个 w19 值：只有 0x1000 可达，且必须 [x20] 状态 0 → 0x40F0ED98…0x40F0EE64 → 0x40F0F174；state 1..5 均不可达）。0x40F0F130 是 state 5 的另块，不是 0x800 支路。
- 0x40F0F174 块：`ldr w8,[x20,#0x3c]; ldr w10,[x20,#4]; cmp w8,#5; cinc → 2/3`，[x20+4]==1→3；存 [sp+0x60]，`bl 0x40F1A144(sp+0x60,w1=0)` 后 `bl 0x40EA17DC; ldr x8,[x0]; w0=0x7b; blr x8 → setA(123)`；再 `bl 0x40F1A2B4(0)`。
- 0x40F1A144：读 `ldp w1,w3,[x21]`、`ldp w8,w9,[x21,#8]`，`w2=(w9+w8<<8)&0xffff`，`bl 0x40F381CC(w0=8,w1,w2,w3)`，再 `bl 0x411457CC` 成功则 0x14 B 拷到 0x0A03CD0C4F8；它只把 [sp+0x60] 的 5×u32 块发出（[2|3,0,0,0,0] → 0x40F381CC(8,2|3,0,0)），不读 x20。
- **[x20+0x3c]/[x20+4] 写者**：0x40F042C8（逐字段 setter，caller 0x40F0E040/0x40EA192C）的 0x40EEE8FC 返回值落位：0x400022B→0x40F05AA0 `str w0,[x20,#0x3c]`；0x4000012→0x40F053D8 `str w0,[x20,#4]`；另 0x40F17AE8 `bl 0x41248500(0x0A03CD0B638,x0,0xe0)` 0xe0 快照全覆盖写入。全图 0x0A03CD0B638 字面引用仅 5 处（0x40F0ED64/0x40F0F2C0/0x40F15648/0x40F17B10/0x40F1B964），无其他写者。
- **clrA(123) 唯一路径**：0x40F16E24 `bl 0x40EA17DC; ldr x8,[x0,#8]; w0=0x7b; blr x8`（slot1 清位）——0x40F16340 大 switch 的 w0=0x03030004（w8=w0−0x03030001 idx3；file 0x44C9E2F0[3]=0x40F16E24）分支；随后 `bl 0x40F3821C(6,0,0,0)` + `0x40F376A4(2..8)`。冷启动无这条。
- 与 9/1/2 / 快门状态 / 镜头状态 / SNOR_USER 关联核实：该判定只读 CaptureSequenceService 自己的 [x20+0x3c]/[x20+4]（写者来自 0x400022B/0x4000012 设置项与 0x40F17AE8 快照），无 9/1/2、快门/镜头、SNOR_USER 引用——无这些来源的等待条件。
- 复跑：wsl.exe --exec python3 .local/m4-1l/batch_m4_1l.py → .local/m4-1l/batch_m4_1l.out（866 行，S1/S2 asserts OK）。
