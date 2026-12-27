# M4-5l · Z6III/Zf 跨仓核查：LV HUD 曝光显示与 `0x150c020c` bit 5 生命周期

纯源码/补丁/文档跨仓审计（`z63-qemu`、`zf-qemu`），对照 Z50II `M4-5e` 现场（`0x150c020c` bit 5 仅 ACK 4 帧后屏蔽并在 `150C` reset 后保持 0，M 档 HUD 快门/光圈/ISO 空白）。

## 1. 跨仓核心证据表

| 核查项 | 结论 | 精确源码/补丁依据（`file:line`） |
| --- | --- | --- |
| **Z6III LV Statistics 生命周期** | **持续逐帧运行并 ACK**（非 4 帧后关闭）；日志仅打印前 4 帧但 DMA/ACK 持续数百帧 | `z63-qemu/patches/0024-Z-6III-live-view-s-frame-jobs-complete-the-frame-s-o.patch:52-56,61,162-170,193-201`（`z63-vd-statistics` 每 capture tick 发 1 帧，否则 lane 1 `sub_40E7383C` 永久等待曝光帧完成；实测单次 83 帧）；`0028-Z-6III-the-DSPs-bus-windows-reach-all-of-DRAM-live-v.patch:35`（66 s 完成 684 帧）；`0004-Z-6III-the-body-MCU-modelled-and-wired-to-the-EXPEED.patch:17533-17536`（`statistics_frames <= 4` 仅限制 stderr 打印） |
| **Zf `z63-vd-statistics=off` 含义** | **不关闭 Statistics**，而是切回 33.3 ms 独立周期定时器（30 Hz 持续发帧与 ACK） | `zf-qemu/zf_qemu/runtime.py:29`（默认开 `zf-statistics=on`）；`zf-qemu/qemu/hw/arm/nikon-z63-z9lab.h:666,688-702`（`zf_mio_only_init` 同时设 `z63-vd-statistics=off` 与 `statistics-model=on`）；`zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c:9743-9767,11754-11756`（`z63_vd_statistics=false` 时走 33.3 ms `statistics_timer`，W1C `0x150c0210` 后持续续期） |
| **`0x150c020c` bit 5 掩码作用** | bit 5=0 时 `statistics_pending`（`0x20`）对 GIC 和 `0x150c0210` 读值均不可见，**在 Z6III/Zf LV 中并非正常态** | `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c:9342-9348`（`engine150c_stop_irq_update` 将 `statistics_pending` 与 `engine_150c_init[0x20c/4]` 相与）；`:10083-10087`（读 `0x150c0210` 同样按 `0x20c` 掩码）；`:11378-11379`（bounded reset 取消挂起并清 0）；`0024-...patch:21,939`（启动默认 `0x20c=0xe0240048` 仅含位 29/30/31，Statistics 需固件显式置 bit 5） |
| **HUD 光圈显示前提** | 需合成镜头走通 EXPEED 串口连接并回复合法 `0x2870` 光圈码；无镜头显 `F--`，越界字节变**空白** | `z63-qemu/patches/0036-Z-6III-the-top-LCD-the-MCU-s-SPI2-by-DMA-a-128x128-m.patch:49`（无镜头显 `1.6" F--`）；`0054-Z-6III-the-controls-that-are-not-buttons-command-dia.patch:72`（无镜头无光圈可调）；`0057-Z-6III-a-synthetic-lens-on-the-mount-the-EXPEED-s-le.patch:23-28,118-123` & `0055-docs-z63-tools-the-body-MCU-s-lens-side-recovered-fr.patch:1409,1414-1418`（`lens=on` 走通 `0x10/0x74/0x76/0x15/0x2870` 后显 `F1`；`0x2870` `+0x19=0xE8` 越界则光圈显示为空）；`zf-qemu/tests/lens-profile-contract.c:10,18-44` & `zf-qemu/docs/usage.zh-CN.md:15-19`（`zf-lens-settings=50:100` 注入 `0x2870`） |
| **HUD 快门 / ISO 显示前提** | 需测光/曝光链路持续运转（Statistics → DSP 1 测光 `0x1a/0x1b` → 曝光模块）；测光超时则读数消失 | `z63-qemu/patches/0022-Z-6III-the-vector-DSPs-mailboxes-a-boot-message-and-.patch:36-52`（DSP 1 就绪并回包 `0x1a/0x1b` 后，曝光链路输出 `ISO 64000` / `1.6"`）；`0023-Z-6III-the-display-s-direct-input-live-view-under-th.patch:25`（取景下显曝光标尺与 ISO）；`0036-...patch:49-52`（状态更新为 `ISO-A 100`，**测光超时后曝光读数消失**）；`0054-...patch:66-72,110-124`（M 档由模式盘 ADC 选 `item 0x0000=3`，主拨盘改快门 `item 0x0205`）；`zf-qemu/tests/test_controls.py:13-22`（Zf 快门盘 20 档接点码） |
| **`r051` / `PRE` / `H+` / `SNOR_USER`** | 两仓均**无** `r051`/`PRE`/`H+` 致快门光圈空白的记录；`SNOR_USER` 缺失影响的是静帧参数表而非 HUD 空白 | `z63-qemu/patches/` 全文检索 `r051` 为 0 命中；`0002-Z-6III-the-loader-the-image-in-DRAM-and-both-cores-b.patch:3261-3358` & `zf-qemu/docs/inputs.md:20`（需真实 `SNOR_USER`）；`0038-Z-6III-the-still-s-capture-job-ends-the-upper-unit-s.patch:17-24`（`SNOR_USER` 资源 `0x5f` 全零仅令 upper unit `+0x10/+0x14` bit 0 为 0，阻塞静帧任务完成而非 HUD 曝光显示） |

## 2. 针对工单三项问题的核实结论

1. **Z6III / Zf 进入 LV HUD 时，Statistics (`0x150c0210` bit 5) 是否持续 ACK？**
   **是。** Z6III（`z63-vd-statistics=on`，随每个 capture tick 触发）与 Zf（`z63-vd-statistics=off` + `statistics-model=on`，走 33.3 ms 独立定时器）在 LV 期间均持续投递 Statistics 并被固件不断 ACK（Z6III 实测 83–684 帧连续完成，且单帧缺 Statistics 会导致 lane 1 永久挂死）。`Z9_STATISTICS_DMA` 只打印前 4 帧仅是 `statistics_frames <= 4` 的日志限流，并非 4 帧后关闭。
2. **参考仓中 M 档 HUD 显示快门速度/光圈（而非空白）的精确前提？**
   - **光圈**：EXPEED 镜头串口连接必须走通（`lens=on`）且 `0x2870` 光圈编码合法（无镜头为 `F--`，越界码会令光圈显示为**空白**）。
   - **快门/ISO**：测光与曝光链路必须处于激活且未超时状态（Statistics 持续送达 → DSP 1 测光 `0x1a/0x1b` → 曝光模块刷新）；一旦测光超时或断流，曝光读数即消失。两仓均无 `r051`/`PRE`/`H+` 决定空白的证据。
3. **`0x150c020c` bit 5 = 0 在 Zf 上是否正常，还是 Z50II 缺少重使能触发？**
   **不正常；Z50II 缺失 `150C` reset 后的重使能触发。** Zf 的 `zf_mio_only_init` 设 `z63-vd-statistics=off` 只是切换 QEMU 侧的触发时钟源（从 VD 耦合切回 33.3 ms 定时器），仍依赖固件保持 `0x150c020c` bit 5 = 1 才能拉起 `0x106` 中断并在 `0x150c0210` 读出 bit 5。Z50II 在 `M4-5e` 中于 `150C` bounded reset 前将 `0x150c020c` 从 `0xe0240068` 写回 `0xe0240048`（清 bit 5）且 reset 后未再置 1，致使第 6 帧起 Statistics 永久不可见、测光/曝光链路断流。

## 3. Verdict

- **收敛结论**：`0x150c020c` bit 5 = 0 **不是** Zf/Z6III 的正常 LV 态。下一步应聚焦追踪 Z50II 固件在 `150C` bounded reset 之后为何未再次调用 `0x40c2070c` 置位 `0x150c020c` bit 5，并同步核验测光超时标志与镜头 `0x2870` 光圈字节范围。
