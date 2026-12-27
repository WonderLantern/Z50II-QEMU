# M4-2m · 冷启 EG 时间线

复用 M4-2i 的 `../z502-c103-m4-2i/.local/m4-2i/capture/eg.log`，零重编、零重采。M4-2i 记录的配置为 `lens=on,G0=0,C12=1,mcu-mode-adc=1531`，使用已格式化 SD 副本，四帧确认 M 档 DX HUD。
以同批 `summary.json` 的 `window-start.guest_byte=813281` 界定冷启至 HUD 稳定后的按键观测窗口起点。该标记之前最后一条 EG 记录为 `#10457`（8.177701 s），EG 日志无法定位 HUD 首帧时刻。
`python tools/parse_z63log.py --input <eg.log> --fold-heartbeats --json-out .local/m4-2m/timeline.json --md-out .local/m4-2m/timeline.md`
全文件覆盖 1.084776–11.892186 s，含后续按键阶段。20,516 行，解析及保留 20,516 个事件，折叠为 20,293 项。`UNMODELLED`、`Z63_STOP`、`i2c_0x38_nack` 均为 0，解析器的 Err 码表为空。

## 两次命中

完整原文在 `.local/m4-2m/hit-812-raw.txt`（源文件 L803–833，`#797–827`）和 `hit-992-raw.txt`（L983–1013，`#977–1007`），各 31 行。

```text
810 4460362 cpu1 log mod=0x30 lvl=11 a=0x15e6 code=0x0 b=0x0 from=0x40ffac1c
811 4460922 cpu0 log mod=0x3 lvl=0 a=0xe code=0x6 b=0x4 from=0x40f443d4
812 4468281 cpu0 call pc=0x40f55cac x0=0x10000 x1=0x4017f8b0 x2=0x1 x3=0x6 from=0x40f39050
813 4468327 cpu0 log mod=0x30 lvl=0 a=0x7f50 code=0x10000 b=0xafe00 from=0x40f55d14
```

```text
989 4745607 cpu1 log mod=0x30 lvl=11 a=0x15e6 code=0x0 b=0x0 from=0x40ffac1c
990 4748647 cpu0 log mod=0x30 lvl=0 a=0x371e code=0x1 b=0x0 from=0x40f5e08c
991 4748674 cpu0 log mod=0x3 lvl=0 a=0xc code=0x6 b=0x7 from=0x40f443d4
992 4748694 cpu0 call pc=0x40f55cac x0=0x10000 x1=0x4017f8b0 x2=0x1 x3=0x6 from=0x40f39050
993 4748703 cpu0 log mod=0x30 lvl=0 a=0x7f50 code=0x10000 b=0xafe00 from=0x40f55d14
994 4748739 cpu0 log mod=0x16 lvl=9 a=0x11 code=0x17b44a10 b=0x0 from=0x410183bc
```

两次相隔 280.413 ms，调用参数、调用者及紧随的 `mod=0x30` 日志载荷相同。至 HUD 稳定后的窗口起点还有 3.429007 s，余下日志中该调用命中数为 0。

## NG、超时与外设

逐行检索全文件的数值字段和文字。M4-2h 的 `0x3A4B`、`0x3F6A`、`0x3FB3`、`0x4C17` 均为 0 次，`FrontEndService` 字样及带错误、失败、超时、NG 或异常字样的 `mod=0x2` 行均为 0 次。`.local/m4-2m/mod-0x2-raw.txt` 保留该模块全量 127 行，其中窗口前 93 行。
`#992` 后至窗口前仅有下列两条 `mod=0x2`，`a`、`code`、`b` 均为零，事件语义尚未解码。

```text
2948 5381304 cpu0 log mod=0x2 lvl=44 a=0x0 code=0x0 b=0x0 from=0x40f750d4
3235 5460883 cpu0 log mod=0x2 lvl=44 a=0x0 code=0x0 b=0x0 from=0x40f750d4
```

同批 `qemu.log` 记录镜头上电、SIO3 请求及回复。M4-2i 记录启动 SD 读 1,219 块，且 HUD 与全按快照的 bit 92 均为 1。EG 单流缺少外设初始化和状态转换的完整观测，无法从 `#992` 至 HUD 的记录定位具体失败步骤，或判定哪条就绪通知未到达。
