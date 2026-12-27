# M3-4g · D5=a3:7 原厂 SD 格式化追踪

基线 `acb6a08`，分支 `m3/sd-format-trace`。WSL 输入校验通过。复用 M3-4e 的 QEMU 10.2.4，SHA-256 为 `0cc7b644919950370a9f7560c885ccb50d9cb240e0c3d2d09cc369cdab7540e7`。
每次以真实 MCU、独立 NAND 副本、DX 彩条、`battery-standin=on` 和空白 4 GiB 稀疏 SD 冷启。接线为 `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D5=a3:7`。

## 原厂菜单与 15 秒采样

- 设定菜单 → 格式化存储卡 → 红色「是」→ QMP `mcu-keys=ok`，保持 250 ms 后释放。以发出 OK 的主机单调时钟为零点。
- `capture5` 采样 15.000418 s。窗口开始前打开 QEMU 原生 `memory_region_ops_read/write`，按地址和设备名过滤，通过 `sdhci_*`、`sdcard_*` 全程跟踪主机和卡。
- 2.000 s 仍见「是」确认框，4.001 s 首次采样到 `Japaneseque_Arashida` 滤镜选择画面，保持至 14.501 s。未返回格式化菜单项。较轻的 `capture2/3` 也显示同一画面，分别在 2.000 s 和 1.000 s 首次采样到。

| 检查 | 结果 |
| --- | --- |
| SDHCI `0x17820024` | OK 前后均为 `0x01ff0000`。bit 19 为 1，按 QEMU `sdhci_set_readonly` 的极性表示允许写入，卡在位且 CMD/DAT inhibit 均为 0。 |
| SDHCI `0x1782002c / 0x17820030` | 前后均为 `0x000b0103 / 0x00000000`。15 s 内 CPU 对 SDH30 无访问，无 CMD24/25/32/33/38 或其他命令、错误、写块。 |
| EXS `0x17a0000c` | CPU0 在窗口内读 79 次，值均为 `0x01010200`，bit 0 低表示卡在位。窗口内无 EXS 写入。 |
| EXS `0x17a01000..0x17a01024` | 前后 HMP 快照全 0。窗口内没有 CPU 访问此 IRQ 状态区。 |
| 卡镜像 | 冷启有 36 条 SDHCI 命令，包括 CMD17 读取 LBA0。冷启另有 4 条 `read from empty buffer`。退出后 LBA0 签名 `0000`，实际分配 0 字节。 |

## EG 序列与定位

- `z63log-c103` 的 35,341 条窗口记录中，#37968–37970 依次在 `0x40d33d50 / 0x405152f8 / 0x40515308` 记录 `(a,code,b)=(0x200,0x800,0),(0x200,0x800,0),(0,0,0)`。
- 随后 #37971–37975 包含 `mod=0x1` 的 `a=0x29`，以及 `code=0x32` 的 `a=0x205 → 0x2f6 → 0x33d`。接着出现 `mod=0x8003` 状态日志，#38015/#38017 为 `lvl=39/38, a=1`。
- 窗口中 PG8 请求出现，PD5 → a3:7 有升降沿。camera-error 探针 `call=0x40e9c9f8` 零命中，无该探针报出的 `0x34/0x35`，也无 syslog 记录。EG 数字字段保留原值，其分发语义尚未验证。
- Zf `nikon-zf-sd.h` 用 generic SDHCI、INTID132、SDMA/ADMA2 和 NoC group 12；同树 `nikon-z63-usb.h` 以 EXS +0x0c bit 0 表示卡检测，IRQ 区为空闲时返回 0。采样中的卡检测与这些模型约定一致。
- 已定位到提交 SDHCI 命令之前。OK 后画面走到滤镜选择，具体触发分支仍待确认。最小修改建议是先沿 `0x40d33d50 → 0x405152f8` 的输入记录对照确认框回调，若确认事件被分派至滤镜入口，只修正该上下文的 OK 消费，再用 CMD24/25、写块和 FAT32 签名验收。

原始记录在 `.local/m3-4g/capture5/`，含 `command.json`、`window.json`、`ok15-{eg,sdhci,exs,qemu}.log` 和确认前后截图。冷启 trace 与寄存器快照同目录保留。
