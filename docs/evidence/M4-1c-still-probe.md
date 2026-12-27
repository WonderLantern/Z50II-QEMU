# M4-1c 原生静态拍摄探针

- 日期 2026-12-24。基线 **661e9b7**，分支 **m4/live-still-probe**。
- **两次冷启动均进入 DX 彩条 HUD，显示剩余 [231] 张。MCU 读到了快门的三个状态，首拍未触发文件写入，JPG 0 / NEF 0。** 按工单条件未执行后两拍。

## 环境与输入

- WSL，QEMU 10.2.4，TCG，`-smp 4,maxcpus=5`，真实 ex2295 MCU 镜像和每轮独立复制的 M0-6 NAND seed。复用 M3-3s 构建，`d733dde..661e9b7` 的 `qemu/` 和 `tools/build.py` 差异为空，QEMU SHA-256 为 `09d1f48b798dbab47b1da02eb67c65f9138eb5983df02edc0bd9ab29b3a86258`。
- `lens=on,battery-standin=on,z9-capture=on,zf-sd-drive=sd0`，D5 为 0。QMP 确认 **5600×3728 RGGB14** 输入，帧 SHA-256 为 `ca864654687e63782f32a84a3862dec57e02c9e7120d82bd930bbbc14a47adff`。
- 每轮用 `mkfs.fat -F 32` 初始化新的 4,294,967,296 B 稀疏 raw 卡。LBA0 是 FAT32 VBR，扇区 512 B、簇 4096 B、FAT 2 份、根簇 2。开机前根目录为空。
- 两轮 HUD PPM SHA-256 均为 `209601295e5580f23f1409e40807295389b614b77b43108997ea04abe002f521`。屏幕为彩条、M/U3、`F--` 和 `[231]`，无 `[For]` 或 Err。开机 8,205 次 SD 读、41 次块写。复测冷启动记录 20 条 SDHCI 命令响应超时，随后正常识别卡。

## 首拍复测

- 以 `qmp.jsonl` 起点计时，`half` @ 6.613033 s、`half+full` @ 7.118284 s、释放 @ 7.622488 s，三个状态均通过 QMP 回读。从释放起观察 15 s，采样 HUD 哈希与开机一致。
- CPU4 读取 GPIOG IDR `0x40021810`。按住半按时主值 `0xae25`（PG1/PG13 = 0/1），全按时主值 `0x8e25`（0/0），释放后 `0xae27`（1/1）。各主值分别出现 906、1028、1044 次。
- 快门观察窗从 `qemu.log` 字节 1026902 开始。未见 EXPEED GPIO port 3 数据字 `0x0d15100c` 写入或 PD7 握手边沿。PF4 有矩阵扫描写，且该线的 `Z63_MCU_WIRE` 打印额度在开机用完，无法把 PF4 活动归为拍摄同步。
- 未见快门电机动作或新增 `Z9_D980_INPUT`。D980 `writes/submits/frames=0/0/0`，单帧 `armed=false, epoch=0, requests=0`。JPEG `requests/jobs/bytes=0/0/0`，TENC/TENC-2 寄存器写入 0。快门窗 SDHCI CMD24/25 和 SD 块写均为 0。
- 冷启动有 `Z63_LENS: power off`，全程镜头有效帧 0，首拍窗无新增镜头上电或 family 9 帧。快门窗有 84 条帧头 `sum=BAD`，QEMU 仍在运行，未显示 Err。现有证据把阻塞范围缩到 MCU 输入读到之后、D980 单帧请求之前。镜头状态和通信帧校验与释放阻塞之间的因果尚未证实。
- `UNMODELLED`、`Z63_STOP`、0x38 NACK 命中均为 0。两次均通过 QMP `quit` 退出，QEMU 退出码 0。

复测最后一条 SD 块写在开机阶段，最后一条 MCU 帧和 QEMU 末尾如下。

~~~text
sdcard_write_block addr 0x200 size 0x200
qemu-system-aarch64: Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=19 len=96 count=1 index=1 sum=ok
Z9_PRIMARY194_PARAMETER addr=150d423c value=270; retained only
Z9_PRIMARY194_PARAMETER addr=150d4240 value=1e4; retained only
Z9_PRIMARY194_PARAMETER addr=150d4244 value=1b2; retained only
~~~

## 离线导出与复现

- 停机后根目录为 `NIKON001.DSC`、`DCIM`、`NIKON`，`DCIM/` 为空。`sd_export.py` 退出 0，manifest 计数 JPG 0 / NEF 0。`audit_media_c103.py` 退出 1，原文 `no JPG or NEF files found`。
- `wsl.exe --exec python3 tests/m4_still_live_probe.py` 退出 1，表示首拍未落盘。`python tools/check_project.py` 通过。
- 本地完整原始证据在 `.local/runs/m4-1c/still-_4rxsv6c/`，含 `qemu.log`、`qmp.jsonl`、`boot-hud.ppm`、`shot-1.ppm`、`card.img`、`sd-export.json`、`export/manifest.json`、`audit.json`。阶段字节偏移见同级 `probe-rerun.log`。
- 首次试跑保存在 `.local/runs/m4-1c/still-qpph3a7c/` 和 `.local/runs/m4-1c/probe.log`。复测增加了按键期间的 MMIO 读追踪，首拍结果一致。

## M4-1d 模式拨盘与快门触点复测

基线 `265a587`，分支 `m4/mode-m-still-probe`。复用 `817f45b` 的 QEMU 10.2.4 构建，两个提交的 `qemu/` 和 `tools/build.py` 文件内容一致。QEMU SHA-256 为 `ca0765c627598e68d2930a3e71e81f274d478eb5729b96d77e61b1740bfad5ef`。每次冷启动使用真实 ex2295、独立 NAND seed 副本和新建的 4 GiB FAT32 卡，加载 5600×3728 RGGB14 DX 彩条，开启 `battery-standin`。

### 模式输入与 HUD

- `qom-list /machine` 有 `mcu-mode-adc`，无 `mode-dial` 或 `mcu-adc`。默认 getter 返回 ADC1 CH1 的 `2048 (0x800)`。HUD 左上角显示 **M/U3**，底部显示 `F--`、剩余 `[231]`。
- CLI `-machine nikon-z502-c103,mcu-mode-adc=1531` 退出 1。QMP 对 `mcu-mode-adc=1277/1531/1786` 返回同样的 `mcu-mode-adc requires a running native Zf MCU`。继承的 getter 可读，setter 检查 Zf 机型。Z50II 自有 `mcu-keys` 解析器也拒绝 `mode=M` 以及三种数值 token。
- 为验证真实 MCU 采样到 M 档后的行为，本地 Python 诊断通过 `ptrace` 在 `-S` 下设置本次探针启动的 QEMU 子进程的 **宿主 ADC1 CH1 模型输入**。用固定 ELF 的 `current_machine` 定位实例，用 getter 确认该 16 位字段的偏移。设置前后均经 QMP 回读校验。诊断只改变这一模拟电平，固件、guest 内存和 ADC 寄存器由原有 QEMU 模型及真实 MCU 处理。诊断代码保存在忽略的 `.local/m4_ad_hoc_adc.py`，绑定上述 QEMU 指纹。
- 三个候选电平都在 MCU 的 ADC1 DR（`0x4001204c`）原生读数中出现。该寄存器还读到其它采样的 `0x800`。三轮 HUD 均显示单独的 **M**、`F--`、`[323]` 和 DX 彩条。第四轮关闭镜头 peer 并将安装触点 D5 置 1，HUD 一致。各轮开机阶段均有 8,205 次 SD 块读和 41 次块写。

| ADC1 CH1 | 镜头配置 | HUD | 本地证据目录 |
| --- | --- | --- | --- |
| `0x800` | `lens=on,D5=0` | M/U3，`[231]` | `still-f0zkk_ih` |
| `0x4fd` | `lens=on,D5=0` | M，`[323]` | `still-sc0z0vuz` |
| `0x5fb` | `lens=on,D5=0` | M，`[323]` | `still-5r8lcrii` |
| `0x6fa` | `lens=on,D5=0` | M，`[323]` | `still-v8r0j_gz` |
| `0x5fb` | `lens=off,D5=1` | M，`[323]` | `still-w6z4s7mp` |

### 首拍阻塞边界

- 半按触发 `EXT_INT_4`（INTID 59），全按触发 `EXT_INT_5`（INTID 60）。CPU1 的 `ICC_IAR1` 应答对应中断，释放时再次应答两路边沿。EXPEED port 3 bits 4/5 依次为 `0x10 → 0x30 → 0x00`。MCU PG1/PG13 稳态依次为 `0/1 → 0/0 → 1/1`。
- `0x5fb`、`lens=on` 一轮的全按在 QMP 时间轴 6.985914 s、日志字节 4092095。GIC 置 INTID 60，CPU1 随即应答并读出两个已闭合触点。

~~~text
gicv3_dist_set_irq GICv3 distributor interrupt 60 level changed to 1
gicv3_icc_iar1_read GICv3 ICC_IAR1 read cpu 0x1 value 0x3c
memory_region_ops_read cpu 1 mr 0x7f420cdd1ce0 addr 0xd15100c value 0x7c3d size 4 name 'z63-gpio-top'
~~~

- 四轮 M 档的首拍窗内，EXPEED port 3 数据字写入、PD7 握手日志、新增 D980 输入、TENC/TENC-2 写入、SDHCI CMD24/25 和 SD 块写均为 0。D980 `writes/submits/frames=0/0/0`，单帧 `armed=false,epoch=0,requests=0`，JPEG `requests/jobs/bytes=0/0/0`。镜头关闭的对照轮中，全按后 CPU1 读到 `0x783d`，两触点仍闭合，后续无捕获动作。
- 释放后约 15 s 内，采样的 M 档 HUD 哈希始终为 `173e049e796ce35e17fda6320020aeacf1661d15476d06456b82550b0f14d9e9`。未见 Err、QEMU 停机或新的快门电机动作。现有证据将阻塞定位在 **EXPEED 应答并读到全按之后、发出 capture-sync 或 D980 单帧请求之前**。固件内部具体拒绝条件尚未识别。

### 导出与复现

- 五轮均通过 QMP `quit` 正常退出。卡根目录为 `NIKON001.DSC`、`DCIM`、`NIKON`，`DCIM/` 无拍摄文件。每轮 `sd_export.py` 退出 0，JPG 0 / NEF 0。`audit_media_c103.py` 退出 1，报告 `no JPG or NEF files found`。首拍失败，依工单未执行后两拍。
- `wsl.exe --exec python3 tests/m4_still_live_probe.py` 复现默认模式与首拍结果，退出 1。`--expect-mode M` 可在按快门前验证 HUD，`--no-lens` 可切换镜头对照。已保留十六进制 M 档三点冷启动和无镜头对照的诊断命令如下。

~~~powershell
wsl.exe --exec python3 .local/m4_ad_hoc_adc.py 0x4fd --expect-mode M
wsl.exe --exec python3 .local/m4_ad_hoc_adc.py 0x5fb --expect-mode M
wsl.exe --exec python3 .local/m4_ad_hoc_adc.py 0x6fa --expect-mode M
wsl.exe --exec python3 .local/m4_ad_hoc_adc.py 0x5fb --expect-mode M --no-lens
python tools/check_project.py
~~~

- 运行证据位于本 worktree 的 `.local/runs/m4-1d/`，含 `probe-final.log`、`adc-*-final.log`、`adc-0x5fb-no-lens.log` 与上表目录。每个目录含 `boot-hud.ppm`、`boot-mode.ppm`、`qemu.log`、`qmp.jsonl`、`sd-export.json`、`export/manifest.json` 与 `audit.json`。
