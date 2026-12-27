# M2-2c 静态核对：C1.03 触摸驱动 0x40cc2400..0x40cc3c00 · I2C 协议

- 2026-12-23 · 分支 m2/touch-proto-spec · 基线 main 85b1444 · 纯静态，未启动 QEMU、未改 qemu/
- 输入 eg2295_0103d0.bi（80,017,781 B, base 0x40160000）；关键函数 0x40cc2918 / 0x40cc29dc / 0x40cc30f8 / 0x40cc3b2c
- 消息结构（0x40ca7774 消费，0x40ca7b38 取 bank）：+0 u32 count=1；+4 u16 addr；+8 tx 指针；+0x10 rx 指针；+0x18 u32 tx_len；+0x1c u32 rx_len。
- 收发：0x40cc3d60 → 0x40ca7978(锁) → 0x40ca7b38(bank=w0>>16, msg) → 0x40ca7a60(解锁)；首次失败 delay1 重试 1 次。

## 1 I2C bank / 7-bit 地址：确认 bank 0，0x38
- 0x40cc2980 mov w0,wzr → 0x40cc2984 bl 0x40c00468 → w0→[0xa03033578]（0x40cc29b0）；0x40ca7b50 lsr w19,w0,#0x10 = bank 索引。
- 0x40c00468 返回 (index<<16)|(1<<index) 形：idx=0 → bank 0 = 0x0e005000（Z63 同族 nikon-z63-i2c.h Z63_I2C_BASE=0x0e005000, 4 bank ×0x400）；0x40c00468(3)=眼传感器 bank3 同编码。
- 所有消息 +4 都是 0x38：0x40cc2570 w25=0x38 → strh 0x40cc25c8；0x40cc3224 w20=0x38 → 0x40cc3238；→ 7-bit slave 0x38（Z63 为 0x55，不同）。

## 2 上电握手（0x40cc2438 主任务 + 0x40cc3b2c）
- 上电：0x67=1 → delay(1) → 0x1f=1 → timer 200ms（0x40cc2478/0x40cc249c/0x40cc24b4）；timer 回调 0x40cc28a0 置 event bit4。
- bit4 处理 0x40cc25c0：读 0xA6 1B（tx 0xA6, rx 1）→ 存 0xa03033594。值 <5 → ready（0xa03033590=0xa03033591=1；0x40cc3c48；timer 0x7d0）。
- 值 >=5 → 0x40cc3b2c：tx 1B 0x8A → rx 1B 期望 0xAA → 成功同 ready；失败 [0xa030335b4]++（>2 放弃）、0x1f 0→1 pulse、timer 200ms。
- event bit3=8 也调 0x40cc3b2c（同一 0x8A→0xAA 检查）。

## 3 初始化/配置序列（0x40cc30f8，成功路径；v=[x19+8]，[x19]=数据指针，块长 128）
| 位置 | 写 | 读/期望 |
|---|---|---|
| 0x40cc387c | 3B EB AA 09 | R3B = EB AA 08 |
| 0x40cc321c | 2B FC AA | — |
| 0x40cc3250 | 2B FC 55 → 再调 0x40cc387c | R3B = EB AA 08 |
| 0x40cc3298 | 2B 55 AA | — |
| 0x40cc32fc | 4B 90 00 00 00 | R2B = 54 2C ("T,") |
| 0x40cc3374 | 1B 61；0x40cc3a14 发 6A | R2B = F0 AA（15 次） |
| 0x40cc33f4 | 4B B0 v[23:16] v[15:8] v[7:0] | — |
| 0x40cc3464 | 每块 6B BF 00 (k>>1) (k<<7) (len>>8) (len) + 128B 数据，k=0..ceil(v/128)-1 | 每块 6A R2B = 10 k |
| 0x40cc3608 | 1B 64；6B 65 00 00 00 hi(v) lo(v) | 6A R2B = F0 55 |
| 0x40cc3708 | 1B 66 → R1B；1B 07 | 66 回包 == 块数据 XOR；后等 200 |
- 0x40cc3a14 = 发 1B 6A 读 2B 的 prefix 校验（参数 expected0, expected1, retries, delay）；上表 6A 都走它。未出现 0xA4/0xA8/0xA3 之类的芯片 ID 读。

## 4 中断后读触控点（0x40cc2670 起，ready 后）
- 触发：EXT_INT_14（pin 描述符 idx45 {0x2d,port3,bit14}）→ 0x40cc29dc：x0=0xa030332f8, w1=1 → b 0x40d309b4 置 event bit0；主任务 0x1b wait 的 bit0 进入 0x40cc2670。
- 先 W 1B 02 → R 1B n（点数）；n>10 丢弃。n>0：W 1B 03 → R 6*n 字节（单次事务）；每 6B 一条。
- 每条：b0[7:6] 事件位（==1 的条跳过）、X=((b0&0xF)<<8)|b1、b2[7:4]=手指 ID、Y=((b2&0xF)<<8)|b3、b4=权重；最多 9 条。
- n==0 → 无手指（抬起）；[0xa030335bc]=(n==0)，回调 (w0=0, x1=sp+0x88)。X/Y 范围 720×480（0x2817820 的 0x2d0/0x1e0）。
- 与 FT5x06 同构：0x02=TD_STATUS、0x03 起 6B/点（XH/XL/YH/YL/weight/id）；driver 只认「事件位 !=1」的条。

## 5 控制引脚 0x1f / 0x67（描述符 idx31={0x1f,port3,bit0}; idx103={0x67,port7,bit10}）
- 0x67 = 电源使能 PWR（高有效）：上电先 0x67=1（0x40cc2478 / 0x40cc2c84 / 0x40cc2e84），下电最后 0x67=0（0x40cc2d3c）。
- 0x1f = 复位 RST（低有效，0=assert）：0x67↑后 delay 1 才 0x1f↑（0x40cc249c）；下电先 0x1f↓（0x40cc2d18）→delay→0x67↓。
- 0x40cc3b2c 失败只做 0x1f 0→1 pulse（0x40cc3c04..0x40cc3c30）→ 0x1f 是 RESET；0x40cc2c70 w0==2 同上电序列，else 同下电。

复跑：python .local/m2-2c/verify_m2_2c.py → VERIFY PASS（静态只读）。
