# M3-3z · 单次活体 TCG 探针：DspDa/0x0803C12C 命中事件 × EG 0x0A03CF1140/0x0A03CF1168 bitset

- 2026-12-24 · 分支 m3/live-bitsets-and-dspda · worktree ../z502-c103-m3-3z · 基线 main e75c600 · 未改 qemu/
- QEMU 10.2.4 SHA-256 7ec179426deacfd090a1ccb69cfd0a97b182537a232a53906fabbf6bbc2585c5（复用 M4-1g 构建）；只读 TCG 插件 .local/m3-3z/libm33z-probe.so（trace.txt / snapshots.json）。
- 单次 M 档冷启动：mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0,lens=on + 4 GiB FAT32 卡 + 5600×3728 DX 彩条 → HUD M [323]（boot-hud 173e049e796ce35e17fda6320020aeacf1661d15476d06456b82550b0f14d9e9）。

## §1 MCU DspDa (0x080326C0) 与 0x0803C12C 实测命中事件表

DspDa 0x080326C0（vCPU4；r0=事件位掩码；state=[0x20019B5E] 命中时读值；总命中 4）：

| # | t(µs) | pc | r0 | bit | state |
|---|---|---|---|---|---|
| 1 | 2947431 | 0x080326C0 | 0x1 | bit0 | 0 |
| 2 | 2949914 | 0x080326C0 | 0x2 | bit1 | 1 |
| 3 | 3184527 | 0x080326C0 | 0x10 | bit4 | 0 |
| 4 | 3185298 | 0x080326C0 | 0x2 | bit1 | 2 |

序列：bit0→state1，bit1→state0，bit4→state2，bit1→state4。**缺 bit12 (0x1000)**（state4 等待的下一个事件位）；其后 bit16 (0x10000) 亦未出现。

0x0803C12C（state=[0x2001BA08] 命中时读值；总命中 2）：

| # | t(µs) | pc | r0 | bit | state |
|---|---|---|---|---|---|
| 1 | 2949131 | 0x0803C12C | 0x1 | bit0 | 0 |
| 2 | 3184798 | 0x0803C12C | 0x2 | bit1 | 0 |

0x0803C12C 仅 bit0/bit1 各一次，无 bit12。0x0803277C 2 次均 r0=0x02090001（→r1=2 bit1），无 0x02090002；0x08033924 6 次 r0=0x100000/0x80000/0x4/0x400000/0x8/0x200000。

## §2 EG 0x0A03CF1140 / 0x0A03CF1168 三个时间点（QMP xp，stop 后读）

- 半按前（t=7.053s，按键前）：A=[0x00000088,0x00000000,0x03CF112C,0x0000000A,0xFFFFFFFF,0xFFEAFFFF,0xFFFFFFFF,0xFFFFFFFF,0x000000FF,0x00000000] B=[0x00000088,0x00000000,0x03CF1150,0x0000000A,0x00000000,0x00010000,0x10000000,0x60000000,0x000000D8,0x00000000] [11D4]=0x00 [13E0]=0x00000000
- 半按中（t=7.573s，keys=half 后 0.5s）：A 同上 B 同上 [11D4]=0x00 [13E0]=0x00000000
- 全按中（t=8.094s，keys=half+full 后 0.5s）：A 同上 B 同上 [11D4]=0x00 [13E0]=0x00000001

0x40FA2CB8 真实语义：w0=0x88 → nbits=136 → ceil(136/32)=5 词；[+8] 指针 A→0x0A03CF112C，B→0x0A03CF1150（三个时间点一致）：

- A5 = 00000000 00040000 10000000 08000000 00000000 ；B5 = FFFFFFFF FFEAFFFF FFFFFFFF FFFFFFFF 000000FF
- AND = 00000000 00000000 10000000 08000000 00000000
- 非零交集： (word_idx=2, bit_idx=28, global_bit=92) 0x10000000；(word_idx=3, bit_idx=27, global_bit=123) 0x08000000。三时间点完全相同，交集恒非零。

复跑：wsl.exe --exec python3 .local/m3-3z/run_m33z.py（run-final/snapshots.json、trace.txt）。