# M4-2i · M 档快门窗口原厂日志与 A/B 快照

基线 `9ce8ec5`。WSL 直接复用 M3-4l 的 QEMU 10.2.4（SHA-256 前缀 `2909ce03a305`）。原厂格式化 4 GiB FAT32 卡 `NIKON Z50_2` 的源卡与运行副本前后哈希前缀均为 `461c2788d71a`。仅本地编译 `z63log-c103.so`，用其只读 `call=` 探针计数。
真实 MCU 联仿 `-smp 4,maxcpus=5`，QOM 回读 `lens=on,G0=0,C12=1,mcu-mode-adc=1531`。连续四帧确认 M 档 DX HUD，帧 SHA-256 `5ad98fe9a4e29f0a3de7119910b9b5b8c43bdb5c81646870a97d7726b1095157`，启动 SD 读 1219 块。
HUD 稳定后约 1 s 半按，半按 `1.000 s`，叠加全按 `0.500 s`（扣除中点 HMP 暂停约 13 ms），释放后观察 `2.000 s`。QOM 回读三次按键值，CPU1 依次应答 INTID `59 → 60 → 59、60`。

| 阶段 | EG 0x40C06CFC | syslog 0x4017EB74 | MCU 0x08021448 | 0x40F55CAC | 0x40F87724（testA(92)） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 半按前 0.200 s | 497 | 0 | 0 | 0 | 0 |
| half | 2476 | 0 | 0 | 0 | 0 |
| half+full | 1674 | 0 | 0 | 0 | 0 |
| release 后 2.000 s | 5406 | 0 | 0 | 0 | 0 |

窗口 10,053 行，序号 `10458–20510` 连续。冷启至窗口前 0x40F55CAC 命中 2 次（#812、#992），0x40F87724 为 0。下列为按键边沿相关 EG 原文，第一组半按，第二组全按，末行为释放。

```text
10981 8381662 cpu1 log mod=0x2 lvl=24 a=0x4e5 code=0x3b b=0x3b from=0x40fa5024
10982 8381800 cpu1 log mod=0x2 lvl=24 a=0x666 code=0x0 b=0x0 from=0x40fad7fc
13442 9381164 cpu1 log mod=0x2 lvl=24 a=0x508 code=0x3c b=0x3c from=0x40fa50b8
13445 9388393 cpu1 log mod=0x2 lvl=24 a=0x2519 code=0x1 b=0x1 from=0x40fa6848
13446 9388712 cpu1 log mod=0x2 lvl=23 a=0x12eb code=0x0 b=0x0 from=0x40fa6a84
13447 9388744 cpu1 log mod=0x2 lvl=23 a=0x1346 code=0x1 b=0x5 from=0x40fa6a9c
13448 9388767 cpu1 log mod=0x2 lvl=23 a=0x134a code=0x5 b=0x0 from=0x40fa6ab0
13451 9389338 cpu1 log mod=0x2 lvl=23 a=0x18dc code=0x0 b=0x0 from=0x40fa71b0
13452 9389376 cpu1 log mod=0x2 lvl=23 a=0x18e0 code=0x1 b=0x0 from=0x40fa71d4
13453 9389406 cpu1 log mod=0x2 lvl=23 a=0x18e4 code=0x0 b=0x0 from=0x40fa7208
13454 9389561 cpu1 log mod=0x2 lvl=42 a=0x0 code=0x40000 b=0x10000000 from=0x40fa49c0
13455 9389603 cpu1 log mod=0x2 lvl=42 a=0x0 code=0x0 b=0x699 from=0x40fa72f0
13456 9389629 cpu1 log mod=0x2 lvl=43 a=0xffffffff code=0xffeaffff b=0xffffffff from=0x40fa4a0c
13457 9389677 cpu1 log mod=0x2 lvl=43 a=0xffffffff code=0xff b=0x6ac from=0x40fa72f4
13459 9389965 cpu1 log mod=0x2 lvl=22 a=0xcd01 code=0x0 b=0x0 from=0x40f7ce54
15130 9894859 cpu1 log mod=0x2 lvl=24 a=0x254f code=0x0 b=0x0 from=0x40fa7be4
```

| A 地址 | HUD | 全按中点 | B 地址 | HUD | 全按中点 |
| --- | --- | --- | --- | --- | --- |
| 0x0A03CF112C | 0x00000000 | 0x00000000 | 0x0A03CF1150 | 0xFFFFFFFF | 0xFFFFFFFF |
| 0x0A03CF1130 | 0x00040000 | 0x00040000 | 0x0A03CF1154 | 0xFFEAFFFF | 0xFFEAFFFF |
| 0x0A03CF1134 | 0x10000000 | 0x10000000 | 0x0A03CF1158 | 0xFFFFFFFF | 0xFFFFFFFF |
| 0x0A03CF1138 | 0x00000000 | 0x00000000 | 0x0A03CF115C | 0xFFFFFFFF | 0xFFFFFFFF |
| 0x0A03CF113C | 0x00000000 | 0x00000000 | 0x0A03CF1160 | 0x000000FF | 0x000000FF |

HMP 两次均用暂停态 `xp /5wx`。A/B 两次快照相同，A bit 92 均为 1，#13454/#13456 的字段分别对应 A/B 前三字。全按进入 EG 事件序列，D980 请求、JPEG 作业、窗口 SD 块写均为 0，具体拒拍谓词仍未确认。QEMU 退出 0，停机标记 0。
原始 `eg.log`、无删减 `shutter-window.log`、`qmp.jsonl` 和 HUD 帧在 `.local/m4-2i/capture/`。逐阶段去重计数 `.local/m4-2i/capture/shutter-window-dedup.txt`，新增签名明细 `.local/m4-2i/phase-signatures.txt`。
