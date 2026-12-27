# M4-5s · 50:180 镜头配置与 VD 统计 A/B 冷启动

基线代码为 main@fbf1d25。WSL 直接复用 M3-4l 的 QEMU 10.2.4，前后 SHA-256 前缀均为 2909ce03a305，零重编。每组使用独立 NAND 和 M3-4l 原厂格式化 4 GiB SD（NIKON Z50_2）副本。
公共参数为真实 MCU（-smp 4,maxcpus=5）、lens=on、G0=0、C12=1、mcu-mode-adc=1531、battery-standin=on、sio-sink=9:8:7 和 z9-capture=on。两组 QOM 均确认加载同一 DX 5600×3728 RGGB14 彩条源。
从 QMP cont 到发出 stop 请求，A 为 6.000172 s、B 为 6.000393 s（宿主单调时钟）。在暂停状态直接用 QMP 取 720×480 PPM，并在 CPU 0 上通过 HMP xp /1wx 0x0A03CF1134 读取 bit 92（字内 bit 28）。

| 观测 | 历史基线（M4-5b / M4-5m） | Run A | Run B |
| --- | --- | --- | --- |
| 机器属性 | 默认镜头及 capture 属性 | zf-lens-settings=50:180 | A + z9-capture-props=z63-vd-statistics=off;statistics-model=on |
| 6 s 画面 / PPM SHA-256 前缀 | M 档 DX HUD，快门和光圈空白 / 5ad98fe9a4e2 | 与历史 HUD 同哈希，F1.8 未显示 / 5ad98fe9a4e2 | 全屏 RGB 为 0，未见 M 档 HUD 或曝光参数 / 66013e80092d |
| bottom_shutter_aperture 非黑像素 | 16,640 / 16,640（由相同 PPM 哈希得出） | 16,640 / 16,640 | 0 / 16,640 |
| HMP 字值 / bit 92 | 0x10000000 / 1 | 0x10000000 / 1 | 0x18000009 / 1 |
| Statistics 帧 / 完成 / 应答（QOM） | 5 / 5 / 3（M4-5b，5 s / 8 s） | 5 / 5 / 3 | 0 / 0 / 0 |
| Z9_STATISTICS_DMA 日志行 | 4（M4-5f） | 4 | 0 |
| 150C 提交 / 启动 / 处理 / 完成（QOM） | 11 / 7 / 0 / 0（M4-5b，5 s / 8 s） | 11 / 7 / 0 / 0 | 0 / 0 / 0（模型关闭） |
| 试拍与新增媒体 | M4-5m 仅冷启 | 未满足试拍条件，无新增媒体 | 未满足试拍条件，无新增媒体 |

- compare_hud_diff.py 分别检查单帧并做 A/B 对照。阈值 16，bottom_shutter_aperture 的 16,640 个像素全部变化。A 的彩条背景落入 ROI，非黑像素计数不能用来判定曝光字符是否显示。
- 两组 QOM 镜头属性均为 50:180。0x2870 的 6 字节和 50 字节阶段日志条数分别为 A 33 / 34、B 54 / 54。首段回复为 55 00 00 00 00 ab。第二段可见回复在两组相同，零基偏移 21/25/26/27/28/30 为 50/50/50/14/14/14（十六进制）。
- A 的四条 Z9_STATISTICS_DMA 记录数为 64/40/40/40，目标均为 0xa242fc400。Z9_150C_CONTROL / Z9_150C_STOP 日志行数为 A 18 / 466、B 0 / 0。
- A、B 均正常退出（0），无 UNMODELLED、Z63_STOP 或 guest_writes 日志。各读 1,219 个 SD 块、写 0 个块，卡副本前后 SHA-256 前缀均为 461c2788d71a。冷启期间 Z9_D980_INPUT 日志 A 12 条、B 0 条。
- B 的 z9-capture-props 回读仅含显式传入的两项。zf-qemu@e673d38 的 qemu/hw/arm/nikon-z63-z9lab.h:620–630 在该属性非空时以整串替换默认项。B 实测 statistics-state.enabled 为 true，engine150c-state.enabled 为 false。此次黑帧无法单独归因于 VD 统计模式。
- 原始 PPM、HMP/QMP、单帧报告、A/B 报告、日志及运行脚本保存在 .local/m4-5s/。首次 A 因截图封装拒绝暂停状态而在取图前退出，保留于 A-harness-attempt/。表中 A 来自修正截图调用后的新冷启。
