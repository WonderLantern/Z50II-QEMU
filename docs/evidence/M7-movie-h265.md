# M7 C1.03 4K Main 10 验收与诊断记录

**状态：stock 整机 4K 29.97p 10-bit H.265 已通过原厂录停双轨验收。视频 189 帧、6.3063 秒，音轨为 48 kHz 双声道 24-bit PCM。OG `3840×2560` 拒收点已归因到 V11 / V12 `WL.PATCH` 漏改上游 `engine1542` 缩放器高度（见 [M7-opengate-diag.md](M7-opengate-diag.md)），OG v12 真机候选待验收。** 这里区分整机 QEMU、隔离 AArch64 回放和合成码流。原厂 EG、EX、发行目录只读。所有本地二进制和运行记录放在 `.local`，不随源码提交。v12 只用于离线诊断。

## 整机边界

使用 QEMU 10.2.4、原厂 C1.03 EG 与真实 STM32F4 EX。诊断对照可以使用隔离目录中的衍生 EG。stock 运行使用原厂 EG 和 DX 色条输入，EX 由 `-smp 4,maxcpus=5` 启动，`mcu-peer=off`、`gfx-skip-unmodelled=false`。

- EX 拍照／视频拨杆为 PF4×PF7（矩阵 row 3、col 0）。`ex2295_010300.bi` 的 `0x0804f630` 对应状态索引 40（`0x28`），`0x0803d830..0x0803d844` 将该状态写入 SPI 报告体偏移 `0x53`（含头 `0x57`）。0 为拍照、1 为视频。QEMU 保持 `video-lever` 触点后，原厂 UI 进入 Video LiveView。主输出为 3840×2160，预览为 720×406。
- `eg2295_0103d0.bi` 的 `0x40c329fc..0x40c32a24` 将 Wave5 ISR `0x40c351e0` 注册到 GIC INTID 120（SPI 88）。整机探针为 Wave5 配置该 INTID，最终实测 `irq_number=120`、`rejects=0`。
- `pf2-pf9` 是 EX 矩阵触点的探针名。按下后可观察到第二次 `hv_reg`，原厂代码在 `0x40c71fec` 写 `0x08700f00`，对应 3840×2160。种子的默认视频设置为 60p、H.265 8-bit，验收通过原厂菜单选择 29.97p、H.265 10-bit。
- 视频专用硬件模型统一门控在 QOM 属性 `z502-movie-lut-model` 下（默认关闭，仅视频探针开启），保证默认/拍照/C15/FX 三态与上游行为一致，零 `guest_writes`。

整机探针保留板级默认属性，另启用视频输入、150c bit6、1543、152c、YUV、Wave5 及主机诊断编码器。TCG 插件只读，记录实际执行的 PC、描述符、x19 结果、REC6、SENS_COPY 和写事务。启用 `Z502_M7_TRACE` 后，在 Wave5 成功读取输入时另统计解包后 Y/U/V 的末尾重复行，平坦画面本身不能证明内存未写。探针只导出测试卡内的 `DSC_*.MOV`，退出后清理自己创建的临时卡。

## Stock 录停闭环与根因修复

原厂菜单已选中 H.265 10-bit（MOV）和 3840×2160 30p。切换文件类型会重置帧率，所以先选文件类型，再选帧率。退出菜单后用 LCD 上的 `2160p30`、`H.265 10-bit` 和 `N-Log` 字样确认已回到视频 HUD，再按录像触点。30p 是菜单标称值，实测码流为 `30000/1001`。

### 1. 三路帧边界事件（`0x40e54db8` 等待 `mask=0x7`）

| 位 | 原厂路径 | 整机观测（最终构建） |
|---|---|---|
| `0x1` | `0x15083384` 对应 1508 通道 13。INTID `0xfe` 的 ISR `0x40c2b888` 从 `0x15080048` 取待处理位并 W1C，回调在 `0x40e552e8` 置位 | 已启动的输出组在 YUV DMA 完成后产生边界，命中 `0x40e552e8` 共 425 次 |
| `0x2` | VPIPE `0x15200000`，固件 `0x40c77fc4..40c77fe0` 注册 INTID `0x136`。ISR `0x40c77fe4` 在 `+0x24` 读取并清除状态，最终到 `0x40e55948` | 已启用的 VPIPE 在主画面 Y/UV DMA 完成后产生边界，命中 `0x40e55948` 共 425 次 |
| `0x4` | `0x40caead4` 通过 `0x150c0210` 的位 18 和 21 分别发起 154C 通道 0 和 1 请求。INTID `0x72`、`0x73` 的 ISR 汇入 `0x40c30338`，通道 0 回调链到 `0x40e55710` | 原厂触发后读取两张 `0x204` 字节列表，校验 RAM 和目标寄存器，再提交 LUT。`0x40c30338` 命中 866 次，通道 0 回调 `0x40e55710` 命中 433 次 |

154C 的原厂 `0x40cae93c..0x40caeac0` 生成 129 项命令地址，覆盖 `0x150d7000`、`0x150d7400`、`0x150d9000`、`0x150d9300` 四个窗口。`0x40cb0658`、`0x40cb06e4` 向另一组 DMA 缓冲区打包 LUT 数据。模型消费固件选择的 bank，并在全部寄存器值提交后发出完成 IRQ。实际芯片的子单元时序仍待验证。

### 2. 打通 `hv_bld → CheckEncOpenParam → Wave5 → DSC_*.MOV` 的最小修复

全部修复遵循模块化 `nikon-z502-*.h`、真实 IRQ/W1C/DMA 边界与零 `guest_writes`：

- **`0x150c0204` 位 6 回执（`qemu/hw/arm/nikon-z502-movie.h`）**：`z502_movie_input_end()` 由实际视频 RAW 输入完成驱动置位 bit 6，沿用原 IRQ 与 W1C，解除 `0x40e5b110` 等待 `0x800000` 的超时（从每轮 2 条超时降为 0 条）。
- **统计中断掩码静默判断（`qemu/hw/arm/nikon-z502-movie.h` + `qemu/z502-movie-lut.patch`）**：录像路径 `0x40c206ac` 通过 `0x150c020c` 屏蔽了 bit 5（`0x20`），同步 `statistics_tick()` 留下的 raw bit 5 无法被 ISR 看到并 W1C，导致 `video_forced_stop_quiescent()` 误判非静默并卡住 `0x150c0034=0x1f87d`、`0x40cb0dfc`（3000 ms）与 `0x40e5b3a8` 等待 `0x37c00`（1500 ms）。新增 `z502_statistics_quiescent(pending, mask, movie_lut_model)`，仅在 `z502-movie-lut-model` 开启且该位被 `+0x20c` 屏蔽时视为静默，不清除 `statistics_pending`、不伪造 ACK；默认关闭时等价于 `!pending`。
- **4K supplier 准入（`qemu/hw/arm/nikon-z502-movie.h`）**：`z502_video_supplier_ready()` 仅在 `z502-movie-lut-model` 开启时放行 `0x15420104 = 0xa02`（4K 录像 `cfg[0]=0x0a`）。
- **Wave5 虚拟时间同步门控（`qemu/z502-movie-lut.patch` 中 `nikon-z9-wave5.h`）**：主机 x265 编码慢于 `QEMU_CLOCK_VIRTUAL` 推进导致固件 `queue_f908` 溢出（`SET_ERR bit=1`）。仅在 `z502-movie-lut-model` 开启时于 `wave5_tick()` 用 `QemuCond done` 同步等待当前编码任务完成，彻底消除 `bit=1`。
- **EMIO-E2 PCM RX → HDMAC 静音桥接（`qemu/hw/arm/nikon-z502-audio.h` + `qemu/z502-audio-hdmac.patch`）**：原厂 `0x40c1831c/3cc` 挂起固定源 `0x0e200138`（`B=0x2ae00000`）的 48 kHz 立体声 PCM RX HDMAC。仅在 `z502-movie-lut-model` 开启且 `EMIO-E2 +0x08 bit 12` 置位、HDMAC 通道就绪时，经真实 NoC group 0 地址翻译写入静音零数据（检查 `MEMTX_OK`），再调用 `z63_hdmac_progress()`（清 EB、置 SS=5、拉高真实 GIC HDMAC SPI），消除 60 帧后的 `SET_ERR bit=0x20` 中断。

### 3. 单轨基线构建与实测结果

从零干净应用全部 21 个补丁构建 QEMU 10.2.4（`--enable-werror` 零告警，1997/1997）：

| 产物 | SHA-256 |
|---|---|
| `.local/m7-build/qemu-system-aarch64` | `2d80e512bbcf8a8b4998ff3b6f9cfa8f398f56a7186904abdd6b668519631f7b` |
| `.local/m7-build/qemu-img` | `065271a925ad53ca908c70dddfc572885a59265d5e36a1200f02161d74d90b19` |
| `.local/m7-build/libinsn.so` | `027f161cc85f87c04b081015b84a2530ef6874e4263db7a2c530bd687b08cdc4` |

无调试插件 `python3 -B tests/m7_movie_live.py --contact --stock-menu` 与 `python3 -B tools/m7_evidence.py`（结果写入 `.local/m7/live.json`）：

- **整机门控与故障**：`stock_menu_verified=true`、`reached_encoder=true`、`recording_verified=true`、`idle_group_strobes=234`、`faults` 全 0（`NACK bank 0=0`、`NACK bank 3=0`、`UNMODELLED=0`、`Z63_STOP=0`）。
- **关键执行点命中**：`40c414b8`（`CheckEncOpenParam`）=1、`40c72b44`（`hv_bld` Y）=2、`40c72e14`（`hv_bld` UV）=2、`40e46678`（stop）=1、`40c71cc8`（`hv_reg`）=6、`40e54dd4`（`mask=0x7` 超时记录）=3。
- **缩放与 REC6 统计**：`sizes = {'1920x1080': 4929, '3840x2160': 2122, '1280x852': 1671}`；`rec6 = {'5600x1058': 1124, '5600x3184': 931, '3872x2192': 118, '1864x1242': 3}`。
- **Wave5（INTID 120，`rejects=0`）**：`before` 0/0/0 → `press` `commands=217, writes=4242, output_bytes=43635` → `release` `commands=218, writes=4246, output_bytes=43635`。
- **导出媒体核验**：`DCIM/125NZ502/DSC_7826.MOV`（174451 字节）：
  - `ffprobe`：`mov,mp4,m4a,3gp,3g2,mj2`，`compatible_brands=qt  niko`，`hevc` `Main 10`（`hvc1`），`3840×2160`，`yuv420p10le`，`r_frame_rate=30000/1001`，`avg_frame_rate=30000/1001`，`duration=3.403400 s`，`nb_frames=102`，`bit_rate=101947 bps`；
  - `ffmpeg -v error -xerror -i DSC_7826.MOV -map 0:v:0 -f null -`：exit 0。
- **单轨基线的限制**：无 `icount` 时，`QEMU_CLOCK_VIRTUAL` 随宿主墙钟推进，旧桥接在 x265 约编码 4.5 帧时就提交了 1.001 s 音频。固件录制音频池满，在 `0x40d0887c` 设置错误值 `0x8`，随后在 `0x40d08880..0x40d0888c` 通知上层。该版文件有 102 帧和 1 条视频轨。

### 4. 原厂 Serial5 PCM 与 HDMAC

以 `0x40160000` 为装载基址，只读反汇编原厂 `eg2295_0103d0.bi`：

- `0x40c7dc60` 调 `0x40c186d0` 选择 Serial5 RX FIFO，整机录制使用 `0x0e200138`。`0x40c7dca4/0x40c7dcac` 先后提交两个缓冲区，随后由 `0x40c17d04..0x40c17d28` 置 `0x0e200108` bit 12 开启 RX。
- `0x40c7e86c` 计算环形缓冲地址，分别在 `0x40c7e8d8/0x40c7e8f0` 调 `0x40c1831c/0x40c183cc`。DMA 描述符取 `0x4164bc50` 的模板，在 `0x40c18360/0x40c18410` 用 `字节数 / 4 − 1` 编程计数，`0x40c16ea8..0x40c16eb0` 最后置 EB。完成回调 `0x40c7e85c/0x40c7e864` 区分两个请求，固件自行回收和续提交。
- 录像 PCM 为 48,000 个立体声样本帧/秒。原厂 MOV 音轨构造在 `0x40cf2e8c..0x40cf2e94` 写入 `0xbb80` 时间标尺，在 `0x40cf2f7c..0x40cf2f8c` 写入 `soun` handler。固件音频池表 `0x42973750` 含 `192192` 字节块，和整机登记的 48,048 个 32 位字一致。TL4 转换请求把 `0x2eec0` 字节输入变为 `0x23310` 字节输出，与每声道由 32 位槽压缩到 24 位一致。Serial5 每秒提交 96,000 个 32 位字，一个 48,048 字块包含 24,024 个立体声样本帧，等于 29.97p 的 15 帧（0.5005 s）。
- 模型只消费 RX 已开启、DMA EB 已置位、全局通道已使能、固定源及 32 位描述符匹配、目标全段可经 NoC group 0 翻译的传输。静音块写入由 HDMAC 完成，`MEMTX_OK` 后清 EB 并置 SS=5，只有 CI 使能才拉高对应 GIC 中断。原厂 HDMAC ISR 在 `0x40c17060..0x40c17070` 读取 SS，在 `0x40c1707c..0x40c17084` 将 B 的位 16..20 清零并写回，再在 `0x40c17110` 分派原回调。固件负责生成 MOV 音轨。
- 在 Wave5 主机诊断编码期间，音频桥按有效图像数和配置帧率计算 96 kHz DMA 字进度。编码器等待期间的宿主时间不填充音频池。Wave5 结束包之后，已登记的 PCM 缓冲可继续按 Serial5 节拍完成。
- 只校正 PCM 节拍时，整机达到 274 个编码图像、Wave5 零拒绝，停止后卡目录仍没有 MOV。只读跟踪显示 TL4 启动超时，原厂在 `0x40cc1524..0x40cc1544` 等待共享区 `0xa00080000` 的 `0x53535353`，超时后状态为 `0x90000000`，PCM 转换在 `0x40cc1704` 提前返回。
- TL4 模型响应原厂 `0x40c2e430` 的启动请求，由 DSP 设备发布共享启动字并接管 `0x1b802000` IPCU。原厂在 `0x40c2e7e8/0x40c2e804` 注册 INTID 86、87，用于受理与回复。PCM 的输入、输出 DMA 地址来自原厂提交的 NoC group 10 描述符。该组由 `0x40cb8778` 查找读窗 118–125 与写窗 126–133。对应寄存器组每个读写对跨四个槽，覆盖完整主 DRAM，固件再加上既有的 DRAM 偏移。整机音频转换实测使用读地址 `0x75ed2000` 和写地址 `0x7df01000`。TL4 模型处理静音 PCM，原厂固件接收 IPCU 完成回复并自行封装音轨。

### 5. 原厂双轨长录验收

在 WSL 运行 `python3 -B tests/m7_movie_live.py --contact --stock-menu`。stock 菜单配置默认录像等待和停录等待各 45 秒墙钟，可用 `--record-seconds` 与 `--stop-seconds` 调整。实测在按停止后 20 至 25 秒之间完成封口和 Wave5 退出，原先等待 15 秒时固件还在收尾。

- QEMU SHA-256 为 `17c4e21125938b3156c43d1a69421092fcbe6e7062d27aeb6dca63c287ab9b18`。使用正式补丁栈重新导出源树，确认增量构建使用的六份受影响源码逐字节一致。
- 卡内原厂文件 `DCIM/125NZ502/DSC_7826.MOV` 为 2,029,666 字节，SHA-256 为 `e093a62ce9da950fab302a60e3b809d82b7711ed83ecbee4370dd911ee943416`。Wave5 INTID 120，`commands=392`，`output_bytes=82674`，零拒绝，整机的未知 MMIO、`Z63_STOP` 与 NACK 计数均为 0。
- `ffprobe` 确认 `nb_streams=2`，MOV handler 为 `vide` 和 `soun`。视频为 `hvc1` HEVC Main 10、`3840×2160`、`yuv420p10le`、`30000/1001`，实际解出 189 帧（6.306300 s）。音轨为 `lpcm` / `pcm_s24le`，48 kHz 双声道，302,696 个样本帧（6.306167 s）。两轨起点均为 0。
- `python3 tools/m7_evidence.py` 返回 0，并在 `.local/m7/live.json` 写入 `recording_verified=true`。stock 验收至少要求 150 帧和 5 秒及两条符合格式的轨道，再用 `ffmpeg -v error -xerror -i DSC_7826.MOV -map 0 -f null -` 解码全轨。
- Windows 在 `PYTHONUTF8=1` 下运行 `python tools/check_project.py` 通过（446 项测试，跳过 1 项）。`python tools/audit_release_readiness.py --repo . --strict` 通过。
- 音频来自设备模型的静音 PCM 输入。临时 SD 镜像由探针回收，录制文件和验收日志保存在 `.local/m7-contact/stock/`。

## Open Gate `3840×2560` 拒收点诊断结论

`COMBO-v4.1.2-FXCore-OG-ZS2-Test-Full.zplugin` + V11（`mask=0x07FE`）或 V12（`.local/m7/diagnostic/WL.PATCH`，`mask=0x30EE`）在整机 M7 QEMU 切入 `3840×2160 30p H.265 10-bit` 后按录像键：Wave5 已 0 故障协商为 `3840×2560`、10-bit、`30000/1001`、无裁切，并写出 89 字节 HEVC 序列头（`commands=9, rejects=0`）。随后 `pictures=0`，`video-main-output-state` 持续报 `registered main table geometry or format mismatch`（`v11-07fe` 223 帧 / 6696 拒、`v12-30ee` 207 帧 / 6458 拒），`surf0` 仍为 `3840×2160`。

`nikon-expeed-main-output.h` 拒收分支的只读诊断日志（打印 `width`、`height`、`storage_h`、`declared_h`、`wh`、`uh`、`stride`、`reservation` 与 `+0x200/+0x600/+0x218/+0x21c/+0x220`）在两组 profile 下给出同一元组：

```text
width=3840 height=2160 storage_h=2560 declared_h=2560 wh=0x0a000f00 uh=0x05000f00 stride=5120 reservation=13107200 r200=0x9 r600=0x9 r218=0xc80000 r21c=0x1400 r220=0x1400 b0c=0x1000200
```

- **归因**：不是 QEMU `video-main-output` 模型对 `2560` 高度、`5120` 步长、`+0x218` 或 `reservation` 的过严限制，而是 V11 / V12 `WL.PATCH` 漏改了上游 `engine1542` 缩放器输出高度。`storage_h=2560`、`stride=5120`、`r200=r600=9`、`r218=0xc80000`、`r618=0x640000`、`b0c=0x1000200` 全部通过；唯一失败项是 `storage_h - height = 2560 - 2160 = 400 > 64`，`height` 来自 `engine1542_config[18][0x30/4]`（`0x15423330`）。
- **缺失的固件寄存器地址（原值 2160 → 期望 2560）**：`0x15423330`、`0x1542331c`、`0x1542301c`、`0x1542311c`、`0x1542321c`、`0x15421150`。
- **次级门控**：修好 `0x15421150` 后，`qemu/z502-movie-lut.patch` 的 `engine1543_video_ready()`（`nikon-z63-z9lab.c`）仍硬编码 `a[0x50/4] <= 2160` 与 16:9 检查，须在 `z502-movie-lut-model` 门控下放宽以支持 `3840×2560` 3:2 输入。
- 本轮未修改 `z50ii_af_upgrade/` 历史发布包、原厂 `.bi`、`G:\` 或 stock 验收二进制。`tests/m7_movie_live.py --stock-menu` 已放宽为通用视频菜单定位，支持 `--package v4.1.2`、`--profile v11-07fe` / `v12-30ee`、`--binary`、`--out-dir` 的 v11/v12 对照。

完整诊断数据和寄存器地址表见 [M7-opengate-diag.md](M7-opengate-diag.md)。

## 单轨基线回归与审计矩阵

以下 QEMU 回归基于单轨基线构建 `2d80e512…` 在 WSL 串行完成，结果归档于 `.local/m7-regression-step4/` 与 `.local/m7-regression-step5/`。

| 验收门 | 结果 | 关键指标 |
|---|---|---|
| `tools/m7_evidence.py` | **PASS**（exit 0） | `recording_verified=true`、`stock_menu_verified=true`、`commands=218`、`output_bytes=43635`、faults 全 0 |
| `tests/test_build.py` | **PASS** | 9/9 通过（含新补丁与头文件校验） |
| `single`（静态单张） | **PASS**（rc 0） | `DSC_7826.JPG`（518032 B，`5568×3712`）+ `DSC_7826.NEF`（8299008 B，`5600×3728`），像素解码通过 |
| `C15` 15+3 稳定性 | **PASS（5/6 轮，连 4 轮全绿）** | `c15-1`、`c15-3..6` 全绿：`nef=18, jpg=0, unique_sha256=18, sequence_contiguous=true, pixel_decode=18, v12 mark 0→18 keep=18 fill=18, qemu_log 全 0`；无 1 张退化。`c15-2` 在 `post.ppm` 采样处遇 QMP `BrokenPipeError`（QEMU 提前退出，无 summary） |
| FX 三态（`wl_patch`） | **PASS** | `boot_ok=true`（3.95 s），`loaded=1, last_status=10, crc32=0xAC3E2003, size=23576, abi=3`，`og_flight_hdr` v12 `enable=1, target_mode=15, mask=0x30EE`，`z5p_hdr=0x3150355A`，`qemu_log` 全 0 |
| FX 三态（`empty+imenu`） | **PASS** | `boot_ok=true`（3.88 s），`loaded=0, last_status=2`，`imenu_3row` 通过（`720×480, diff_pixels=156237, row3_white_pixels=1600`），`qemu_log` 全 0 |
| FX 三态（`wl_skip`） | **PASS** | `boot_ok=true`（3.66 s），`loaded=0, last_status=1`，`qemu_log` 全 0 |
| `python tools/check_project.py` | **PASS**（exit 0） | 446 项 unittest（`OK (skipped=1)`），required files / roadmap schema / firmware schema / git 泄漏扫描全过 |
| `python tools/audit_release_readiness.py --repo . --strict` | **PASS**（exit 0） | 隐私/二进制扫描（321 文件，0 私密路径，0 `>256 KiB` 二进制）、markdown 链接（31/162，0 断链）、roadmap 同步（25 任务/7 里程碑，0 问题）、工具测试覆盖率 `43/45=95.6%`、发布包配置 4/4 |

注：FX 三态回归连跑两遍均全绿；诊断包为 v12 `WL.PATCH`（`SHA-256 9a9cacf2…`、`CRC32 0xAC3E2003`）与 `OG.CFG`（`enable=1, target_mode=15, mask=0x30EE`），按交付基线字段校验。`project/roadmap.json` 未修改。

## 最终回归验收（2026-12-29，阶段 2/3 收尾）

以下门禁在同一 `17c4e211…` 构建上复跑，日志与摘要保存在 `.local/m7-regression-step9/`（单项 JSON 位于 `.local/m7-regression-step4/`、`.local/m7-regression-step5/`、`.local/m7/live.json`）。

| 验收门 | 结果 | 关键指标 |
|---|---|---|
| `python3 tools/m7_evidence.py` | **PASS**（exit 0） | `recording_verified=true`、`stock_menu_verified=true`、`nb_streams=2`；视频 `hvc1` HEVC Main 10 `3840×2160` `yuv420p10le` `30000/1001` 216 帧 `7.207200 s`；音频 `lpcm` / `pcm_s24le` 48 kHz 双声道 `7.207167 s`；`commands=446`、`output_bytes=95337`、`rejects=0`、faults 全 0 |
| `single` | **PASS**（rc 0） | `DSC_7826.JPG`（518032 B，`5568×3712`）+ `DSC_7826.NEF`（8299008 B，`5600×3728`），`media-audit` pass=true |
| `C15` 15+3 | **PASS**（rc 0） | 18 NEF / 0 JPG，`pixel_decode_passed_count=18`，sequence `7826..7843` 连续，`unique_sha256_count=18`，v12 mark 0→18（keep=18 fill=18），`final_hud_ok=true`，`plugin_audit_exit=0`、`timing_audit_exit=0`，`qemu_log` 全 0 |
| FX 三态 | **PASS**（overall_pass=true） | `wl_patch` loaded=1 last_status=10 crc32=0xAC3E2003 size=23576 og_mask=0x30EE；`empty+imenu` loaded=0 last_status=2、`imenu_3row` pass；`wl_skip` loaded=0 last_status=1 |
| `tests/test_webui.py` | **PASS** | 31 项 unittest OK（1.398 s） |
| `python tools/check_project.py` | **PASS**（exit 0） | 470 项 unittest（`OK (skipped=1)`，172.803 s） |
| `python tools/audit_release_readiness.py --repo . --strict` | **PASS**（exit 0） | 323 文件 0 私密泄漏；163 份 Markdown / 36 相对链接 0 断链；roadmap 同步 0 问题；tools 覆盖率 43/45；发布包配置 4/4 |

阶段 3 收尾复跑后再次确认：WSL `/tmp` 无 `z502-m7*` / `z502-c15d*` 残留（临时 ffprobe/ffmpeg PATH shim `/tmp/z502-m7-ffbin` 已删），无临时 4 GB SD 镜像，无 `*.trace` 残留；`.local/m7-regression-step9/` 保留本轮门禁日志与摘要。未执行 `git push`。

## 临时残留清理

收尾阶段已清理 `.local/m7-refill-trace-*`（4 个目录）、`.local/m7-*-trace.{c,so}` 与 `.local/m7-trace.so`、中间 C15 试验目录 `.local/m7-c15-gated-*` 以及 WSL `/tmp/z502-m7-*`（含 4.2 GiB 临时卡镜像残留目录）。基础种子 `.local/seeds/`、最终构建 `.local/m7-build/` 与回归证据 `.local/m7/`、`.local/m7-contact/stock/`、`.local/m7-regression-step4/`、`.local/m7-regression-step5/` 予以保留。

## 隔离回放与推断

tools/m7_replay.py 校验 EG 和 WL 哈希，执行匹配版本的钩子和 EG 的两段描述符构造、校验、MMIO 编程、启动、缩放器尾部、memcpy、CheckEncOpenParam 及 NCTG 生成函数。运行期 REC6 采用工单的 5600×3184 输入。文件初始化值为 6064×3432，不能直接代替运行期值。编码器能力表、描述符上下文、工作栈和调用时序为测试输入。编码高取自 reg 结果，未独立观测 Wave5 协商。控制寄存器初值为零，未模拟真实侧效应。x19 中依赖前序栈的字段使用零初始化。模型的 wait_input、wait_restore 是条件断言，不能当作实测 IRQ、任务阻塞或传感器时序。

| 路径 | 从固件得到的写入 | 含义 |
|---|---|---|
| hv_reg | 0x40CC60DC 选择 0x1F2，0x40C71FEC 写 0x15649244 | 注册窗口 |
| hv_bld | 0x40CC5568..5578 在 w2=0 时选择 0x1F4，0x40C72B44 写 0x15661244，0x40C72E14 写 0x15661644 | 构造窗口 Y 与 UV |
| +0x3C、+0x40 | 0x40C72BA0、0x40C72BB4 更新 0x15661264，另一路 0x15661664 | 起录 0x00100002 和 0x00080002，停录均为零 |
| 停录 | 0x40E46678 设置 w2=0，0x40E4667C 调构造器，w3=2 | 与起录 w3=0 或 1 不同 |

以上通道按设备编号与 context[0] 一致进行回放，整机尚未捕获该映射。0x15649xxx 单组不足以描述两次 bld。原厂起录 w3=0 和 1 都产生 2176 行，但 +0x3A 不同。回放用 0。完整原始字节和每次写入见 .local/m7/replay.json。

* 0x20FA 的 reg 为 0x0A000F00，bld 为 0x08800F00、0x04400F00。即使 scaler 输出 2560，构造窗口也只到 Y 2176、UV 1088。相差 384、192，吻合工单给出的尾行。这里未测 DSC_7873/7876 的 DMA 或原片。0x00EA 还存在 scaler 输出 2160 的差异。
* 0x00EE 在 v10 中把第二次 bld 的 2160 改成 2560，重新置 session_active。v11 已保护该 bld。若中间无新 mode 回调，随后的 reg 仍能重新激活。v12 在 stop 清除 last_mode_was_og。未定位硬件实际等待的完成位。
* 0x07FA 早复制时，尚未激活的 sens_copy 回调返回，后续 tick 改 REC6，副本仍为 3184，ISP 需要 3728。晚复制时副本也为 3728。两种时序均保留 2176 行 bld。尚无依据确定哪种时序发生在黑屏现场。dims 在 t=3 和 t=6 的行为也不同，area=2 不是充分条件。
* 0x49 按 ABI 的每次 14→11，0x50 按 5→4 检查保留总量和还原。不能将单个压缩池槽位等同于未压缩平面的容量，未证明真实物理分配与帧所有权。

## 离线候选

tools/m7_candidate.py 先逐字节重建 v11，再在本地副本上生成 WL52 ABI 3 的 v12，不改变 0x5A500106 底座。无配置时默认关闭。测试配置 0x30EE 相对 0x20FA 关闭 REC6 交换，启用仅起录的 bld 和清除 +0x40，保留 +0x3C 和 +0x42。输出单独放大时保留五个输入几何字，只有 out_h 变为 2560。停录同时复位模式标记。该组合保留 5568×3132 输入，可能纵向拉伸，不能增加视场。0x17FE 是全高对照，晚复制时 5568×3712 可对齐，早复制仍有 544 行差，因此不能发布。两者均未证明最小性或真机安全性。

v12 文件 SHA-256 为 9a9cacf275e2265a8b464df26ad02bdfca7e11644bc3b5f426678dc89123227a，载荷 CRC32 为 0xAC3E2003。配置 SHA-256 为 b27b189ad38e176f6f6f2a8814945581fe06cc504be95b406d12c5653a4f6bb8。

合成样片由 tools/m7_wave5.c 调用与板级相同的 nikon-wave5-codec.h，使用 x265 无损 Main 10 和逐行条纹。ffmpeg 封装，测试追加 udta/NCDT/NCTG 中的 0x0101 数据。30 帧约 1.001 秒。53121 超出 10 位范围，测试使用码值 830 作平值并明确告警。不能用这个结果判断真实 ISP 如何解释 +0x40，也不能消除 [Zf Issue 8](https://github.com/QHXWL/zf-mods/issues/8) 的实机风险。NCTG 条目结构参考 [ExifTool Nikon.pm](https://github.com/exiftool/exiftool/blob/master/lib/Image/ExifTool/Nikon.pm)。

## 复现

从仓库根目录运行，将 QEMU_SUBPROJECTS 设为已有的 QEMU 子项目缓存后在 WSL 运行。Windows Python 需 Unicorn、NumPy、ffmpeg 和 ffprobe。WSL 需项目常规构建依赖、AArch64 交叉工具链、x264、x265 和 GLib 开发包。

~~~sh
python3 tools/build.py --build-dir .local/m7-build --jobs 12 --subprojects "$QEMU_SUBPROJECTS"
gcc -shared -fPIC -Wall -Werror -I../qemu-10.2.4/include/qemu $(pkg-config --cflags glib-2.0) qemu/m7-trace.c -o .local/m7-trace.so
gcc -O2 -Wall -Werror -I../zf-qemu/qemu/hw/arm tools/m7_wave5.c -o .local/m7-wave5 $(pkg-config --cflags --libs x265 x264 glib-2.0)
python3 -B tests/m7_movie_live.py --contact --stock-menu
python3 tools/m7_evidence.py
~~~

~~~powershell
python tools/m7_replay.py
python tests/test_m7_movie_h265_og.py -v
~~~

Windows 一键入口 `z502.ps1` 与 WebUI 生命周期控制（Pause / Resume / Restart / Download PNG）见 [USER-GUIDE.md](../USER-GUIDE.md) 第 2 节；`.\z502.ps1 movie` 等价于 `tests/m7_movie_live.py --contact --stock-menu` + `tools/m7_evidence.py`。

`tools/m7_evidence.py` 默认验收 stock。它核对构建指纹、菜单设置、INTID、起停执行点和整机故障计数，再用 WSL 的 ffprobe 和 ffmpeg 检查卡导出的媒体。缺失证据时返回非零。诊断对照可用 `--profile` 单独验收。合成样片位于 `.local/m7/synthetic-*`。
