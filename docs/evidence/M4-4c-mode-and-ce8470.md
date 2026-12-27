# M4-4c · AUTO、P 档试拍与 CE8470 对照

基线 `main@af1a1f6`。在 WSL 直接复用 M3-4l 的 QEMU 10.2.4（SHA-256 前缀 `2909ce03a305`），零重编。每次冷启独用 `verify-7v71ipc_` 原厂格式化 4 GiB FAT32 SD（`NIKON Z50_2`）及同一 NAND 种子的副本。
公共设置为 `lens=on,G0=0,C12=1,battery-standin=on,sio-sink=9:8:7,z9-capture=on`，真实 MCU（`-smp 4,maxcpus=5`），DX 5600×3728 RGGB14 色条。拨盘 ADC 取自 `tests/mode_dial_z502.py`。

| 档位 / ADC | DX HUD 图标与曝光显示（快门 / 光圈 / ISO） | bit 92 / bit 5 | `CE8470+0x10` | 试拍结果 |
| --- | --- | --- | --- | --- |
| AUTO / 3964 | 绿色 AUTO 图标，三项均未显示 | `1→1` / `0→0` | `0→0` | INTID 59/60，采集与写卡计数全零，无新增媒体 |
| P / 118 | P，三项均未显示 | `1→1` / `0→0` | `0→0` | INTID 59/60，采集与写卡计数全零，无新增媒体 |
| M / 1531 | M，三项均未显示 | `1` / `0` | `0` | 本轮补采 HUD 快照。相同 CLI 的既有试拍无成片，见 [M4-3c Run 1](M4-3c-cli-sensorif-matrix.md) |

- AUTO、P 于 DX HUD 稳定后及释放观察结束后暂停 guest，通过 CPU 0 的 HMP `xp` 读取物理地址。M 仅于 DX HUD 采样。全部快照的 `0x0A03CF1134=0x10000000`（bit 92 对应该字的 bit 28）、`0x0A03CE2F10=0x000bfe00`（bit 5 为 0）。
- `0x0A03CE8470` 从 `+0x00` 至 `+0x3c` 的 16 个 32 位字在全部快照中一致，`+0x20=0x0000001f`、`+0x24=0x00000001`，其余 14 字为 0。`0x0A03CE3AD0` 的单字和 `0x0A03CE3BF0` 至 `+0x14` 的六字亦全为 0。
- AUTO、P 各执行半按 1 s → 半按加全按 0.5 s → 释放观察 3 s。两档的 capture-sync 端口写和 PD7 事件、D980 请求/输入/帧、TENC 写、JPEG 作业及 SD 写命令/写块均为 0。释放后 HUD 与各自试拍前整帧一致，未见 Err。
- 三个正式运行各读 SD 1219 块、写 0 块，各卡副本运行前后 SHA-256 前缀均为 `461c2788d71a`。QEMU 均退出 0，未见 `UNMODELLED` 或 `Z63_STOP`。
- AUTO 首次取样捕获了 HUD 图标出现前的彩条，归档为 `AUTO-pre-HUD`。表中 AUTO 数据来自增加 HUD 控件就绪判定后的独立冷启。正式运行的截图、QMP/HMP 记录和原始日志位于 `.local/m4-4c/`。
