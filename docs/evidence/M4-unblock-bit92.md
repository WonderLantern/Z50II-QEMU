# M4 · Z50II 实时取景通道 0 与 bit 92

基线 `e9beaf5`，WSL QEMU 10.2.4，原始 C1.03 与 STM32F4，`-smp 4,maxcpus=5`。
M 档 ADC 1531，`lens=on` 默认 50:100，G0=0、C12=1，满电模型，`sio-sink=9:8:7`，
DX 5600×3728 RGGB14 彩条，M3-4l 原厂格式化 4 GiB FAT32 卡副本（NIKON Z50_2）。
输入校验通过，启动前 DCIM 无 JPG/NEF。原始追踪和图像只存本地。

## 冷启动定位

- 复用 M4-5w `c32dd0124739`。8 秒时 720×480 M 档 HUD、SD 读 1,219 块、状态字 2。
  首轮 85 次 `0x0411000A` 从 `0x4100DCD4` 到达 `0x40FFE550`，全部通过
  `0x40FFE594`，经 `0x40FFE5B0` 调用 `0x4100C9E8`。全走 `0x4100CC34`，
  链表为空，全部在 `0x4100CC50` 因对象 +0x40 为 1 返回。两条 AESV 调用均 0 次。
- 复测中 `S[0x14..0x17]` 和槽 7 均为 0。对象 +0x40 的两个写点
  `0x40FFAD08 / 0x4100AB8C` 都取 `0x40F18354` 返回值。帧时间
  `[0xA03CDD708]` 不晚于门限 `[0xA03CDB810]`，命中 `0x40F18538` 返回 1。
  帧时间由 `0x40F273DC` 用 `[0xA03CDCB58]` 减曝光时长得到。
- 通道 0 中断在 `0x40C2B8BC / 0x40C2B8D4` 读取并应答 `0x15080048` bit 0，
  `0x41129574` 发 `0x02010005`，`0x40F24A34` 采样计数器更新时间。旧模型中该事件仅 11 次后就停止，
  同时 `0x02010002/04` 仍各有 129 次周期回调。另一次追踪中 `0x40CB0BC8` 等待返回 0，
  随后状态 3 经 `0x40CB0AFC` 关闭统计，未改动此路径。

## 模型修复

实时取景也发出 channel 0 front 2 → 3，日志显示 primary=6、control=4409、epoch=0。
原 `primary_d980_finite_input_owned()` 仅凭 prepared 就让周期通道让位给单帧输入。
此时 D980 未启动，两个生产者都不发帧中断。Z50II 上只有已锁存单帧源的准备状态才占用通道，
保留当前 group 3 bit 9、armed、active 和复位锁存逻辑。沿用 `event_timing_expire()`、
原中断掩码与 W1C。无注入、固件补丁或按 PC 改写行为。

## 首拍路径与验证

使用指定的固定版本与 12 路构建，最终 QEMU SHA-256 前缀 `a57911c90cb8`。默认 capture 配置，
无 `z9-capture-props` 覆盖。9 秒附近的两次冷启动快照均为 prepared，尚无 D980 单帧请求。

| 构建 | 1508 ticks / inputs / acks | 帧时间 / 门限 | CPU0 `xp /1wx 0xA03CF1134` |
| --- | --- | --- | --- |
| M4-5w | 146 / 11 / 17 | 0x2ff927 / 0x309fc4 | 0x10000000 |
| 最终 | 151 / 151 / 157 | 0x8f131c / 0x301f73 | 0 |

首帧对象 +0x40 变为 0，经 `0x4100CC80 → 0x4100CABC → 0x4100CBA0` 申领槽 7，
AESV bit 2 发出 `0x041E0001`。首次 `0x40FFD078` 以 w0=92 调用，返回到
`0x40FFD07C` 时读数从 `0x90000000` 变为 `0x80000000`。全程 39 条该消息、38 次路径 A 清位。
按键前 M 档 HUD 为 1/4000、F1、ISO AUTO 100。

清位后分步验证了同一输入路径的后续条件。只改 prepared 时，复位后 group 0 关闭，
上层单元随后单独启动，VD 未重启，单帧请求为 0。重新评估现有 VD 定时器后出现 1 次请求，
但 65 次检查后取消。DX 实测 group 3 为 `0x4409`，通道在启用 D980 之前已运行。
按功能模型允许当前已提交、已武装且请求代次匹配的描述符接收该源，沿用 DMA 校验和完成中断。
此为仿真时序假设。另复用已有 JPEG DMA 停用与忙时复位处理，解决第二次配置时
`0x15E20400` 的停机，复位不会产生编码结果。

### JPEG 标准画质成功一次

- 独立冷启，无 TCG 插件。用原厂 MENU 进入照片拍摄菜单，触选相机页签、图像品质、JPEG/HEIF 标准
  （720×480 上依次为 35:40、527:374、252:373），确认 SDR、NORM、L。菜单检查点之间 QMP 暂停。
  两次 MENU 返回彩条 HUD，剩余 561，前端状态 2，bit 92 为 0。此前 i 菜单试验出现 Err。
- `half` 约 1 秒 → `half+full` 约 0.5 秒 → 释放。状态 2 → 4。D980 单帧请求/完成 1/1，
  5600×3728、行距 8416、31,374,848 字节。151 与 NV16 各完成 1 次，JPEG 含试编码共
  16 个作业。SD 读 1,283 块，写 1,340 块。QEMU 退出 0，UNMAPPED、UNMODELLED、Z63_STOP、
  0x38 NACK、guest_writes 均 0。**拍后出现 Err，未验证连续拍摄。**
- 停机后 `tools/sd_export.py` 导出唯一文件 `DCIM/125NZ502/DSC_7826.JPG`，518,032 字节。
  再次用 `--list` 核对卡内 SHA-256 与导出一致，
  `de98a09033016bef4876e4ae11ab7790404101a1acb85217a5e903dcffe39627`。
- 原文件是 MPF 多图 JPEG。Pillow 直接解码 3 帧，EXIF 机型 NIKON Z50_2。
  `tools/audit_media_c103.py` 整文件返回 1（首个 EOI 后仍有数据）。按 APP2 索引原样取
  3 段（偏移/长度分别为 0/333995、334336/75077、409600/108432，中间为零填充，末段止于 EOF）。
  对各段运行原工具 `--min-jpg 1 --max-jpg 1 --expected-geometry WxH`，依次为
  **5568×3712、640×424、1620×1080**，结构、基线 Huffman 与像素均通过。主图尺寸与
  151 输出及 EXIF 一致。各帧中央横线八个色条中心 RGB 与输入目标每通道相差不超过 3。
  本地证据在 `.local/photo/`，含 `export/`、`member0..2.json`、`mpcheck.log`。

### RAW 与回归

独立默认 RAW 试验（`.local/final/`）写了 764 块。D980 完成 36,623,872 字节，
但 TENC 的 `engine152c-request-state` 只有 1 个请求、0 个作业，输入端点 `0xe0000000`。
151 实例 0 未启动，JPEG 等待输入。导出的 `DSC_7826.NEF` 仅 205,824 字节，
RAW StripOffsets 指向 EOF，StripByteCounts 为 0，三个 JPEG 预览长度均为 0。
`--min-nef 1 --require-nef-pixels` 结构审计失败，不能算有效照片。

WSL `smoke_z502.py --count`、`battery_z502.py`、`sensor_z502.py`、`sd_z502.py`、
`m3_lens_sd_lv.py` 全通过。更新计量后的无卡 HUD 哈希，DISP 取样排除闪烁标尺，
仍识别 4 种模式。原厂格式化后重启读 LBA 8192，新增通道检查 ticks/inputs/acks 各增 3。
旧构建无插件对照中 2 秒 ticks 增 40，inputs/acks 均未增加。Windows
`python tools/check_project.py` 通过（297 项，跳过 1 项）。未更改里程碑或看板。
