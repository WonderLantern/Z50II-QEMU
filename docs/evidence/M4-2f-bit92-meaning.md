# M4-2f · bit 92 (0x5c) 原厂业务名 × 0x40D750A8→0x40D75A9C→0x041E0001 门控（纯静态）

- 2026-12-25 · 分支 m4/bit92-meaning-and-40d750a8 · worktree ../z502-c103-m4-2f · 基线 main 82a09b5 · 纯静态（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-2f/batch_m4_2f.py → .local/m4-2f/batch_m4_2f.out（0.41 s < 5 s，41 CHECK ALL PASS）· 窄域 W1 0x40D73B80..0x40D75C60(2104 ins)+0x40D75C0C 尾 0x78 B、W2 0x40FFC7FC..0x40FFE400(1793 ins)、0x40FFC464..0x40FFC7FC(230 ins)、0x4100C9E8 门；未全 80 MB 线性反汇编

## §1 bit 92 (0x5c) 的业务名 / 子系统

| 项 | 地址与字符串（实证） |
|---|---|
| 位位置 | A 0x0A03CF112C 的 word2 → 0x0A03CF1134，mask 0x10000000 = bit 92（word2.28）；B=0x0A03CF1150 |
| 置位 | 0x40FFC4E0 bl 0x40EA17DC → 0x40FFC4F8 ldr x8,[x0] → 0x40FFC4FC mov w0,#0x5c → 0x40FFC500 blr x8；入口 0x40FFC464 的 w0==2 支（0x40FFC484 cmp #2） |
| 清零 | 0x40FFD048 → 0x40FFD058 → 0x40FFD06C mov w0,#0x5c → 0x40FFD074 ldr x8,[x8,#8] → 0x40FFD078 blr x8（0x40FFC7FC switch 的 w0==0x041E0001 支，0x40FFCA6C..78） |
| 子系统串 | 0x40FFD024 mov x3,#0x6bf1 / movk #0x2ae,lsl16 / movk #0xa,lsl32 = 0x0A02AE6BF1 → "FrontEndService.c"（0x44C94BF1）；0x40FFD018 [0x0A03F548B0]==2 = FrontEndService state2 |
| 语义 | **FrontEndService 的 0x0400270A 状态项（state item）「未通过 / NG」位**：setA(92) 后 0x40FFC504 w0=0x0400270A, w1=0 → 0x40E91944 返 0 → log 0x3A4B；clrA(92) 前 0x40FE16E4(0x0400270A,1) 置 1 → 通过 |
| 读点 | 0x40F87724 mov w0,#0x5c → 0x40F87728 bl 0x40FA3A30 testA(92)：=1 跳 0x40F87730 免 0x64/tick 超时；=0 走 0x40F8773C 累计超时（0x40F871D8，M3-4a） |
| 邻串 | ±16 KB 无可读 ≥6 字母串（无 bit/name 字串）；唯一可读 "FrontEndService.c"；业务名取 0x0400270A 状态项 + FrontEndService，非 Lens/AF/Shutter/Card/Media/Battery |

**一句话：bit 92 = FrontEndService 的 0x0400270A 状态项「未通过」NG 位（0=通过；置 1 时该等待态每 tick +0x64 至超时）。**

## §2 0x40D750A8 → 0x40D75A9C → 0x40D73BF8 未发 0x041E0001 的精确判断

- 0x40D750A8 = 0x40D74FE4 内 bl 0x40D75A9C（0x40D74FE4 唯一 BL caller 0x4100AD68）；0x40D75A9C 另一 caller 0x40D73D7C（0x40D73BF8 bit2 块内）；0x40D73BF8 无直接 BL caller（0x40C0020C 注册，掩码 0x3f）。
- **门 = S[0x14]/S[0x15] 两字节**（S=[x0+0xA58]）。0x40D75A9C：0x40D75ACC ldrb w10,[x8,#0x14] → 0x40D75AD8 cbz w10,0x40D75AE4 → 0x40D75AE4 ldrb w8,[x8,#0x15] → 0x40D75AF0 strb w8,[x9,#0x14] ⇒ S[0x14] = S[0x14]?1:S[0x15]。
- 下游 0x4100C9E8：0x4100CA00 ldrb w9,[x8,#0x14]；0x4100CA04 cbz w9,0x4100CAB4 → 0x4100CAB4 ldrb w8,[x8,#0x15]；0x4100CAB8 cbz w8,0x4100CC34 → 仅 S14/S15 非 0 才到 0x4100CA88（bl 0x40D75C0C, bit5）或 0x4100CBA0（bl 0x40D75B44, bit2）。
- 该两 setter：0x40D75C84 w1=0x20 → 0x40D75C90 bl 0x40C002A0(0x0A035D2EA0)；0x40D75BBC w1=4 → 0x40D75BC8 同调 → w19 置 bit5/bit2 → 0x40D746C4 / 0x40D73CF4。
- 0x40D73BF8 入口 0x40D73C18 tst w19,#0x3f；0x40D73C1C b.eq 0x40D73CD4；0x40D73C88 tbnz w19,#2→0x40D73CF4；0x40D73C8C tbnz w19,#5→0x40D746C4；w20=0x041E0001 由 0x40D73C80/84 构；发送点 0x40D74688（bit2）/ 0x40D74AEC（bit5）。
- CFG 验证：两入口块到各自发送点全可达（629/283 节点），无别的出口 ⇒ **块内无第二道门**；门只在 w19 有没有 bit2/bit5（=0x40C002A0 有没有被上面两 setter 调）。
- M4-2c 的 3 hits：前两次 0x40D74FE4 返回 w0=0，第三次 1（M4-2g）；3 次 S[0x14]/S[0x15]=00/00（M4-2g）⇒ 0x40D75A9C 写回 0，0x4100C9E8 走 0x4100CC34 死路；0x40D73BF8 33 次掩码只 1/8（bit0/bit3）→ 0x041E0001 0 次。
- **false 字段 = S[0x15]（[obj+0xA58]+0x15）==0 且 S[0x14]==0；源 0x40F59A18 strh w10,[x8,#0x14] ← [[x19+0x590]+0x24E0]==0（M4-1x/1w）。**
- 附：0x40D75080 ldrb w8,[x25]; cbnz 0x40D75A64 要求 [0x0A035D2F14]==0（3 hits 成立）；第 3 次 0x40D75370 支 strb w22,[x25] 写 [0x0A035D2F14]=1 后停。

**复算：** python .local/m4-2f/batch_m4_2f.py → .local/m4-2f/batch_m4_2f.out（0.41 s，41 CHECK ALL PASS）