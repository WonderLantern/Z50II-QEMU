# M4-5c · 全图 setA(92)/clrA(92) 站点枚举 × 0x40FFC464 w0==2 上游（纯静态）

- 2026-12-25 · 分支 m4/set-bit92-callers-static · worktree ../z502-c103-m4-5c · 基线 main d5d1b50 · 纯静态（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-5c/batch_m4_5c.py → .local/m4-5c/batch_m4_5c.out（0.75 s < 5 s，68 CHECK ALL PASS）
- 方法：4-byte 向量筛 0x52800B80（mov w0,#0x5c）39 候选 → ±6 insn 内有 bl 0x40EA17DC / blr x8 仅 6 站（余 33 为无关数值参数）→ 每站局部窗口反汇编；未全 80 MB 线性反汇编；全图无 0x0A03CF1134 字面量（无直接写入）。

## §1 全部 setA(92)/clrA(92) 站点（4 置 + 2 清 = 6）

| 站点 mov w0,#0x5c → blr | 类 | 槽 | 包含函数 | 触发 / 备注 |
|---|---|---|---|---|
| 0x40FFC4FC → 0x40FFC500 | setA(92) | obj[0] | 0x40FFC464 | w0==2 支 0x40FFC484 → 0x40FFC4E0 bl 0x40EA17DC → … → blr x8；w0==3 支不置 |
| 0x41002774 → 0x41002780 | setA(92) | obj[0] | 0x41002624 | w1==0（0x410026B0 cbz w19→0x41002764）；只 0x40F61908 传 w1=w21=0（0x40F61680 入参 w19∈{0,1}），另 2 caller 固定 w1=2 |
| 0x41002AC4 → 0x41002AD0 | setA(92) | obj[0] | 0x41002A84 | 唯一 caller 0x40F502A0：0x40F50538 支 w2==0xd && [0x0A03CE2F64]==3 && [x19]==4；0x40F5057C 支 w20==[x19]==4 |
| 0x41006E28 → 0x41006E34 | setA(92) | obj[0] | 0x41006D50 | 唯一 caller 0x40F61530（fn 0x40F6125C）：0x40F43AFC&1 → 0x40F5CEB4(0x0A03CE6A98)!=0 → 0x407ACEE4&1 |
| 0x40FFD06C → 0x40FFD078 | clrA(92) | obj[8] | 0x40FFC7FC switch 0x041E0001 支 | 0x40FFD018 [0x0A03F548B0]==2 → 0x40FE16E4(0x0400270A,1,w4=0xAC5) → 0x40EA1354 → clrA |
| 0x40FFE064 → 0x40FFE070 | clrA(92) | obj[8] | 0x40FFC7FC switch 0x041E0001 支 | 0x40FFE020 0x40D73888(0x3e7)==1 → 0x40FE16E4(0x0400270A,1,w4=0x857) → 0x40EA1354 → clrA |

- 槽：set 走 obj slot0（0x40EA17DC 返回对象 [x0] 或 0x0A03F54768→obj 的 [x8]），clr 走 slot1 [x8,#8]；6 站同属 0x0A03F54768 单例对象。4 个 set 站 setA(92) 后均紧接 0x40E91944(0x0400270A,w1=0) NG 检查，失败日志依次 0x3A4B/0x3F6A/0x3FB3/0x4C17。

## §2 0x40FFC464 的 w0==2 上游 1–2 层

- L1：0x40FFC464 全图唯一 BL caller = 0x4100D7C0（在 0x4100D7B0：and w8,w0,#0xfffffffe; cmp #2; b.ne ret → 只 w0∈{2,3} 进；w0==2 → bl 0x40FFC464）。w0==2 支内 0x41037830 恒返 1 → 0x40FFC4E0 → 0x40FFC4FC setA(92) 必走，无否支。
- L2：0x4100D7B0 = getter 0x4100D770 返回对象 0x0A0297EF90 的 obj[8]（字面量 0x44b2cf98）。0x40D6C59C bl 0x4100D770 → 0x40D6C5A0 ldr x8,[x0,#8] → 0x40D6C5A4 mov w0,#2 → 0x40D6C5A8 blr x8；所在 0x40D6C448 是全模块 phase-2 sweep（0x40D6C448–0x40D6C60C 内 28 处 mov w0,#2，逐个 getter→[x0+8]→blr x8）。
- 0x40D6C448 唯一字面量 0x43e80f38 → DataReadPhase 块（0x43e80d20 块首名指针 0x43e81d1f；96 槽）；无 BL/B 直接 caller → 表驱动。**结论：bit92 = DataReadPhase 阶段全模块 phase-2 常规回调，0x4100D7B0 原样传阶段参数 w0=2 → 0x40FFC464 w0==2 支无条件 setA(92)；不是 error/timeout 专属，也非「FrontEndService not ready」偶发错误。**

## §3 三个同型 setA(92) 点（M4-2h 读点地址）的触发条件

- 0x41002784（setA 0x41002774，fn 0x41002624）：入口 w19=w1，0x410026B0 cbz w19→0x41002764 setA 支。3 caller 中 0x40F50648 / 0x40F536A0 固定 w1=2 不走此支；0x40F61908 传 w1=w21：0x40F616F4 orr w21,w19,#1（fn 0x40F61680 入参 w19=w0）→ w19∈{0,1} 时 0x40F618C4 mov w21,wzr → w1=0 → 置位；w19∈{2,3}→w21=2 不置。
- 0x41002AD4（setA 0x41002AC4，fn 0x41002A84，无参）：唯一 caller 0x40F502A0。0x40F50538 支需 w2==0xd && [0x0A03CE2F64]==3 && [x19]==4；0x40F5057C 支需 w20==[x19]==4 → bl 0x41002A84 → 入口 0x41002228(6) 后立即 setA(92)。
- 0x41006D70（setA 0x41006E28，fn 0x41006D50）：唯一 caller 0x40F61530（fn 0x40F6125C）。0x40F61370 bl 0x40F43AFC &1==1 → 0x40F5CEB4(0x0A03CE6A98)!=0（0x40F613F8 / 0x40F6142C）→ 0x40F61498 bl 0x407ACEE4 &1==1 → 才到 0x40F61530。

- 复算：python .local/m4-5c/batch_m4_5c.py → .local/m4-5c/batch_m4_5c.out（0.75 s，68 CHECK ALL PASS）
