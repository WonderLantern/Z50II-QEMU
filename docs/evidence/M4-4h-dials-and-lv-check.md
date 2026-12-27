# M4-4h · M 档命令拨盘与 LV 作业实测

基线 `fd5a6d3`，分支 `m4/dials-and-lv-job-check`。在 WSL 零重编复用 M3-4l QEMU 10.2.4（SHA-256 前缀 `2909ce03a305`）和现成的 `z63log-c103.so`（`9a06093054ac`）。
用独立 NAND 副本、真实 MCU（`-smp 4,maxcpus=5`）及 M3-4l 原厂格式化 4 GiB FAT32 SD `NIKON Z50_2` 的副本（`461c2788d71a`，运行前后相同）。SD 读 1219 块、写 0 块。
启动设置 `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`。连续四帧通过 DX 5600×3728 彩条与 M 档拍摄 HUD 检查，余量显示 [322]。

## 拨盘与 HUD

| 截图 | QMP 输入 | 快门速度 / 光圈 / ISO | 相对基线的像素差 |
| --- | --- | --- | ---: |
| `before.ppm` | M 档 DX HUD 基线 | 均未显示 | 0 |
| `main1.ppm` 至 `main3.ppm` | 主拨盘候选 PE7/PE13，各格一轮 `00→01→11→10→00` | 均未显示 | 每帧 0 |
| `sub1.ppm` 至 `sub3.ppm` | 副拨盘候选 PA10/PA11，各格一轮 `00→10→11→01→00` | 均未显示 | 每帧 0 |

七张 720×480 PPM 逐字节相同，SHA-256 为 `5ad98fe9a4e29f0a3de7119910b9b5b8c43bdb5c81646870a97d7726b1095157`。
`qom-list /machine` 列出 `mcu-dial`，无 `mcu-subdial`。两个 `dial-*=+1` 均返回 `mcu-dial requires a running native Zf MCU`，`mcu-keys` 同样拒绝 `dial-main` 和 `dial-sub`。
按 [M1-3 的引脚对应](M1-3-inputs.md) 改用 `qom-set mcu-pins`，每相保持约 80 ms。QOM 回读及 QEMU `driven` 记录确认全部相位下发。拨盘前及每轮后的 MCU 计数快照均为 0，固件是否识别了三格仍未确认。

## 冷启至最后一格的日志与计数

| 项目 | 实测 |
| --- | --- |
| `0x1EA7` / `1ea7` | 大小写不敏感搜索，`z63log-c103.log` 与 `qemu.log` 均为 0 条 |
| Battery stand-in | 1 次替换，`family4/route2/kind3` 112 B。QEMU 启动后宿主收日志时间 +2.821081 s，距 QMP `cont` +1.928458 s |
| `Z9_150C` | 日志 18 条 CONTROL、877 条 STOP。QOM 7 次 start、0 个 processed job、0 个 completion event |
| `FRECT_LV` / 0x151c | 两份日志中 FRECT 字样 0 条。`Z9_1518_GATE instance=2` 1 条。151c RAW 完成模型未启用，QOM 完成数 0 |
| `MIPU_LV` / 0x1514 | 两份日志中 MIPU 字样 0 条。0x15140000 START 1 条。QOM RAW 完成/应答在基线、主拨盘第 3 格、副拨盘第 3 格分别为 43/43、95/95、148/148 |
| Statistics | 日志 4 条 `Z9_STATISTICS_DMA`（只打印前四帧）。QOM 为 5 帧、5 次 completion、3 次 ack，三次采样相同 |
| D980 | 12 条 INPUT。QOM 0 次 submit、0 帧 |

本轮观测到 RAW 1514 和 statistics 完成，四路 LV 作业的整帧闭环仍未证实。QEMU 正常退出 0，未见 `UNMODELLED` 或 `Z63_STOP`。
原始 PPM、QMP 时间线、带宿主相对时间的 QEMU 日志及插件日志均在 `.local/m4-4h/`。首轮已进入 [322] HUD，旧截图判定等待超时，留档于 `initial/`。
