# M4-2h · 0x0400270A 读写者 × 0x041E0001/0x041E0002 × 全按 A∩B 读点（纯静态）

- 2026-12-25 · 分支 m4/0400270a-and-release-gate-static · worktree ../z502-c103-m4-2h · 基线 main 9ce8ec5 · 纯静态（未启 QEMU；未改 qemu/、tools/、tests/、project/roadmap.json）
- 输入 eg2295_0103d0.bi 80,017,781 B（base 0x40160000，sha256 824b1cfb…）· 单脚本 .local/m4-2h/batch_m4_2h.py → .local/m4-2h/batch_m4_2h.out（1.27 s < 5 s，71 CHECK ALL PASS）· 0x270a 4-byte 立即数全图向量筛 24 站 + 局部窗口反汇编；未全 80 MB 线性反汇编

## §1 0x0400270A 的读写者（Q1）

| 类 | 字面站 → 调用站 | 调用 | 语境 |
|---|---|---|---|
| 读×4 | 0x40FFC504→0x40FFC510 · 0x41002784→0x41002790 · 0x41002AD4→0x41002AE0 · 0x41006D70→0x41006E40 | bl 0x40E91944 (w0=0x0400270A,w1=0) | setA(92) 后紧接「0x0400270A==0?」NG 检查：0x40FFC464 w0==2 支（FrontEndService.c，x3=0x0A02AE6BF1）及另 3 处同型副本；失败日志 0x3A4B/0x3F6A/0x3FB3/0x4C17 |
| 读×3 | 0x4104067C→0x41040684 · 0x4108CA94→0x4108CAA0 · 0x41090CCC→0x41090CD4 | bl 0x40E9190C（返回 int 值）| 状态快照/状态判定读 0x0400270A 的 int 值 |
| 读×4 | 0x406B0604→0x406B060C · 0x406BA8DC→0x406BA90C · 0x406C136C→0x406C1380 · 0x406C2B6C→0x406C2B80 | bl 0x406AEEE0（0x40FE1288→0x40FE3B40 同一状态项库）| 该族状态机取值（w20=0x270a + csel 0x270a/0x270b 等）|
| 读×1 | 0x40EA135C 构 {0x270A}→0x40EA1378 | bl 0x40EEED10（fn 0x40EA1354）| 状态项变更监视：读后与旧值比，变→0x40EF216C |
| 写×2 | 0x40FFD02C→0x40FFD048 · 0x40FFE030→0x40FFE04C | bl 0x40FE16E4(0x0400270A,1,0,0x0A02AE6BF1,w4=0xAC5/0x857) | 0x041E0001 支 0x40FFD048 前 / 0x40FFE04C 前：把 0x0400270A 置 1 |

- 24 站=上表 14（读 12+写 2）+ 7 个事件码 switch 比较（0x406AF26C/0x406AF39C/0x406AFA50/0x406B002C/0x406C2AE4/0x40D5B570/0x40F05DBC）+ 2 个数据块（0x416207B4/0x41636BC8）+ 1 个派生（0x406BB16C: 0x270a+0x502=0x2c0c，非本项）。
- 结论：0x0400270A 是 FrontEndService 的通用 state item（M4-2f 的 bit92 NG 位）；4 个 0x40E91944 读点全是 setA(92) 之后同型 NG 检查，2 个 0x40FE16E4 写点只把它置 1。非 Live-View-ready / Still-ready / AF / Shutter / Silent 专用 gate。

## §2 0x041E0001 vs 0x041E0002（0x40D73BF8 bit2/bit5 vs bit3，Q2）

| | 0x041E0001（bit2/bit5）| 0x041E0002（bit3，冷启 32 次）|
|---|---|---|
| 发送点 | 0x40D74688 · 0x40D74AEC：w0=w20=0x041E0001, x1=0x0A035D32D8 | 0x40D74BA0 add w0,w20,#1 →0x041E0002, x1=0x0A035D6B98（0x40D74B44..60 构）|
| 接收分流 | 0x40FFCA6C..78 cmp→b.eq 0x40FFCFE0 | 0x40FFCA7C..88 cmp→b.eq 0x40FFD084 |
| 前端执行 | 0x40FFD018 [0x0A03F548B0]==2 → 0x40FFD048 0x40FE16E4(0x0400270A,1) → 0x40FFD058 0x40EA1354 → 0x40FFD06C w0=0x5c 槽 blr = clrA(92) | 0x40FFD084 w0=0x2000→0x4100D420 →0x40FFD090 0x4100C698（清 0x0A03F56E00 槽13）→0x40FFD0AC memcpy(0x0A03F57770,x19,0x30) →0x40FFD0BC 0x40E986D4(4×i16) →0x40FFDE60 strb 1→0x0A03F54850 |
| 语义 | **放行/清 NG**：0x0400270A 置 1 并 clrA(92) | **预置**：0x30B 块→0x0A03F57770、0x0A03F54850=1，供 0x4100C9E8 的 0x4100CA4C 检查/0x4100CA70 拷贝；不碰 0x0400270A/bit92 |

- 0x40FFD084 支 CFG 到 0x40FFDE60→0x40FFE394 返回，不到 0x40FE16E4 / 0x40EA1354 / 0x40FFD06C 的 0x5c 槽（无 clrA92，无 0x270a）。0x40D73BF8：0x40D73C18 tst w19,#0x3f；0x40D73C88 tbnz #2→0x40D73CF4；0x40D73C8C tbnz #5→0x40D746C4；0x40D73C90 tbnz #3→0x40D74B30。
- 0x041E0002 另有 6 个构造/比较站（0x40F77DDC, 0x4108CC58, 0x4108CE38, 0x4108CFA4, 0x4108D020, 0x4109115C）→ 通用预置消息；M4-2g：0x40FFC7FC 冷启获 32×0x041E0002、0×0x041E0001。

## §3 全按 A∩B 读点与「是否唯一阻塞」（Q3）

| [0x0A03CF11D4] 读点 | 形式 | 是否在 0x40FA6C20 state0 全按路径 |
|---|---|---|
| 0x40FA6F70 → bl 0x40FA39A4（ldrb w0,[x8]; ret）| tst w0,#1 → 0x40FA6F78 mov w8,#3 → 0x40FA6F7C csinc w20,w8,wzr,ne | **是**：0x40FA6C70(state0,w19=0) →…→ 0x40FA6F70 → w20=1（[11D4]==0）→ 0x40FA7224 and w8,w20,#0xf → 表 0x0A02AE3280[1]=0x40FA72AC → 0x40FA72BC state←1 → 0x40FA72F0 bl 0x40FA49DC → from 0x40FA72F4（M4-1f 测 lvl=43 code=0xff b=0x6ac）|
| 0x40FA5BA0 / 0x40FAD614 | 0x40FA39A4 的另 2 个 bl 调用点 | 否（不在 0x40FA6C20 内）|
| 0x40FA45A0 | 0x40FA455C 内 ldrb w8,[x8]; cbnz → 0x40FA2BE4 位测 | 否 |

- 读前无更早拒绝：0x40FA6C70 的 state0 前置链只读 EG 内状态字 [0x0A03CF13F0]/[0x12D4]/[0x1300]/[0x147C]/[0x13D0]/[0x13DC]/[0x1488]；M3-3x 全 93 条条件跳转无 快门类型/静音模式/无镜头释放/AF/capture index/McMngFlg 地址。M3-3z 全按中 [13E0]=1、[11D4]=0 与 w20=1 路径吻合 ⇒ 确实先走到 A∩B 读，不是被其它条件拦下。
- A∩B 不止 bit 92：A5∩B5 = word2 0x10000000 (bit 92) + word3 0x08000000 (bit 123)（M3-3z 三时点同）。0x40FA39A4 只返 1 个 bool（ldrb），读者只看非空；只清 bit92 仍有 bit123 → 交集仍非空 → [11D4] 仍 0 → 仍 w20=1 → 仍走 state←1。

- 复算：python .local/m4-2h/batch_m4_2h.py → .local/m4-2h/batch_m4_2h.out（1.27 s，71 CHECK ALL PASS）
