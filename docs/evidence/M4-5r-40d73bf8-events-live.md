# M4-5r · 0x40D73BF8 事件冷启动追踪

基线 main@fbf1d25，分支 m4/trace-40d73bf8-events。WSL 复用 M3-4l 的 QEMU 10.2.4（SHA-256 前缀 2909ce03a305），零重编。只读 TCG 插件从该 ELF 的虚拟时钟取时间，读取入口寄存器并统计五个 PC。
真实 MCU（-smp 4,maxcpus=5）。QMP 回读 lens=on、G0=0、C12=1、mcu-mode-adc=1531、battery-standin=on、sio-sink=9:8:7、z9-capture=on。DX 5600×3728 RGGB14 彩条及 M 档 HUD 已核对（截图 SHA-256 前缀 5ad98fe9a4e2）。
从 cont 到 stop 请求 6.000104 s，暂停后虚拟时钟 6.000344900 s，QMP quit 退出码 0。无 guest_writes、UNMODELLED 或 Z63_STOP。原厂格式化 4 GiB SD（NIKON Z50_2）使用新副本，读/写 1219/0 块，前后 SHA-256 前缀均为 461c2788d71a。

## 入口及下游命中

| 入口 w0 | w0 & 0x3f | 次数 |
| --- | --- | ---: |
| 0x00000001 | 0x01 | 1 |
| 0x00000008 | 0x08 | 54 |

其余掩码均为 0 次。按 bit 0–5 分别为 **1 / 0 / 0 / 54 / 0 / 0**。55 条入口均为 CPU1、LR=0x40C00294，虚拟时间 393584200–5997380800 ns。逐条记录 w0、x1、x2、LR，寄存器读取失败 0 次。

| PC | 命中 |
| --- | ---: |
| 0x40D73BF8 | 55 |
| 0x40D73CF4 | 0 |
| 0x40D74688 | 0 |
| 0x40D746C4 | 0 |
| 0x40D74AEC | 0 |

本轮 6 s 内，入口参数始终未置 bit 2 或 bit 5，两条对应分支的四个检查点均未执行。

## 暂停快照

HMP xp /16wx 0x0A035D2EA0（CPU0，各字为十六进制）：

    0A035D2EA0: 00000094 00000000 40c00264 00000000
    0A035D2EB0: 0000001a 00002000 00000002 53454100
    0A035D2EC0: 00004356 00000000 035d2ea0 0000000a
    0A035D2ED0: 00000001 00000000 00000126 56534541

HMP xp /1wx 0x0A03CF1134 = 0x10000000，bit 92 = 1。
QMP query-commands 对 statistics|z9lab 的匹配为 []，通用统计命令包括 query-stats 和 query-stats-schemas。通过 QMP qom-get 读取 /machine/z9lab：

| 属性 | 暂停值 |
| --- | --- |
| statistics-state | frames=5，completion_events=5，acks=3，descriptor_rejects=0，cancelled_pending=1，pending=0x20 |
| config150d-latched | enabled=true，commits=3，words 共 1345 个 |

插件、启动参数、原始追踪 trace.log=on、QMP 快照和截图均位于 .local/m4-5r/。QEMU 为短格式插件参数附加了 =on，离线核对使用实际日志文件名。
