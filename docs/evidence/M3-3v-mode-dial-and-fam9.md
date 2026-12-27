# M3-3v · Z50II 模式拨盘 9 段 ADC 阶梯 + ex2295 9/1/2 状态机入口

基线 main 265a587 · 分支 m3/mode-dial-and-fam9 · 只读静态：未启动 QEMU，未改 qemu/ 与 project/roadmap.json。
图：ex2295_010300.bi（524288 B，base 0x08000000）；参照 eg2295_0103d0.bi 与 ../zf-qemu/qemu/hw/arm/nikon-z63-mcukeys.h。

## 1. 模式拨盘 9 段 ADC 阶梯 0x0803E668（复核）

- 0x0803E668: `ubfx r0,r0,#2,#0x10` 取 12-bit 档位量 L（r0 为 0x0803CD28 的 4 次均值，原值 = L<<2）；按闭区间给 code，落空保持旧 [r6,#6]。
- 区间与 code：0x000-0x0EC→0；0x0ED-0x2E8→1；0x2E9-0x4FC→2；0x4FD-0x6FA→3；0x6FB-0x8EA→6；0x8EB-0xAE3→5；0xAE4-0xCED→4；0xCEE-0xEF9→9；0xEFA-0xFFF→10。
- 名称沿用 Z63 donor 同序 code 表（nikon-z63-mcukeys.h:205-214）：0=P,1=S,2=A,3=M,4=U1,5=U2,6=U3,10=AUTO；Z50II 仅多出 code9 一段（0xCEE-0xEF9），Z63 无对应，未命名（候选 SCN）。
- 推荐值取区间中点（floor），并给 ADC 均值原值 = L<<2（供 0x0803CDC28 的入参域）：

| code | 挡位 | L 区间 | 推荐 L | 推荐 ADC 原值 |
|---:|---|---|---|---:|
| 0 | P | 0x000-0x0EC | 0x076 | 0x1D8 |
| 1 | S | 0x0ED-0x2E8 | 0x1EA | 0x7A8 |
| 2 | A | 0x2E9-0x4FC | 0x3F2 | 0xFC8 |
| 3 | M | 0x4FD-0x6FA | 0x5FB | 0x17EC |
| 6 | U3 | 0x6FB-0x8EA | 0x7F2 | 0x1FC8 |
| 5 | U2 | 0x8EB-0xAE3 | 0x9E7 | 0x279C |
| 4 | U1 | 0xAE4-0xCED | 0xBE8 | 0x2FA0 |
| 9 | 未名(Z50II 新段, 候选 SCN) | 0xCEE-0xEF9 | 0xDF3 | 0x37CC |
| 10 | AUTO | 0xEFA-0xFFF | 0xF7C | 0x3DF0 |

- ADC 通道号：ADC1 通道 1（同 Z63 donor：Z63_MCU_MODE_ADC=0=ADC1，Z63_MCU_MODE_CHANNEL=1，mcukeys.h:226-227）。Z50II 的通道号在 0x0803E0EA: movs r0,#8; bl 0x08040730; strb r0,[r5,#6] 写入 [0x2001A876]（r5=0x2001A870），入口 0x0803E678 以 [r5,#6] 参与 0x0803CD28；值为 0x08040730(8) 字节表查表结果（待读回确认）。

## 2. ex2295 处理 family=9 route=1 kind=2（9/1/2）的状态机入口

- 帧到达 RX 回调 0x08031E74 处 `blx r3`，r3=[0x2001A0C0+0x10]（RX 任务 0x08031DC4 循环）。
- 入口：0x08033924（McMngFlg 任务函数；表项 0x08033830 存 0x08033925，上下文对象 0x20015378，名字串 "McMngFlg"）；r0=事件位图，状态字节 [0x20015378+1]（0..4）。
- bit3（r4&8）块：0x08033950 `lsls r0,r4,#0x1c` → 0x08033958 ldrb r1,[r5,#1] → cmp r1,#5 → 0x08033960 tbb 表 0x08033964={03 07 0a 0d 03}:
  state0/4→0x0803396A: bl 0x08034088; 后 strb r6(=2)→state=2 | state1→0x08033972: strb #3→state=3 |
  state2→0x08033978: bl 0x08033C00 | state3→0x0803397E: bl 0x08033C58 | >=5→0x08033B88 缺省。
- 三处判 payload：p=[0x20015378+0x14]; r=byte[p+4]; cmp #0xF1：0x08033C1E（state2 体）、0x08033C78（state3 体）、0x080340A6（state0/4 体）。
  - ==0xF1：清 [0x2001537B]=0 → 0x080340D8(0x102) / 0x080340D8(0x103) → 0x08032F88 → 0x0803292C（4 字节参数来自 p+4/p+8/p+0xC/p+0x10）→ 回复路径。
  - 0x08033C00(state2) !=0xF1：strb #3,[0x20015379] 置 state=3 并返回，无回复（丢弃）。
  - 0x08033C58(state3) !=0xF1：写 0xE 型事件到 [0x20015378+0x798]，bl 0x08034038、0x08033762，state:=0；==0xF1 则走回复并 state:=2。
  - 0x08034088(state0/4) 无论 ==0xF1 与否都走公共尾 0x08032F88/0x0803292C；区别仅 `==0xF1` 额外 0x102/0x103；返回后 dispatcher 一律置 state=2。
- 分叉预测（M3-3u 对照）：冷启动首次 9/1/2 自 state0 → 0x080340A6 的 cmp；其后 state=2，再来的 9/1/2 落 0x08033C1E 的 cmp。两者 r=0xF1 与 r=0x00 的 beq 方向相反即第一分叉点。

## 3. 复现
- 单批脚本：.local/m3-3v/batch_m3_3v.py（读 ex2295 全图，输出阶梯表、状态分派/判 F1 地址与 tbb 表）。

（注：ADC 通道 1 为 Z63 同构引用；ex2295 的 0x08040730(8) 表值待运行期读回收口。其余地址均为静态直读。）
