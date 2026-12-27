# M3-4c · PA8=a3:12 接线实测

- 基线 `main bd541bf`，独立 worktree `../z502-c103-m3-4c`，分支 `m3/pa8-exti8-verify`。
- WSL 执行 `python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12`，完成 1,996 步。QEMU 10.2.4 支持 `zf-sd-drive`，启动日志确认 SDH30 / INTID132 / `sd0`。
- 新建 `qemu-system-aarch64` SHA-256 为 `a8a43dcdd660e60e2e95dd32f367a6e6ec8f12cd3aafb00465e6d03ca2a0d283`。固件输入校验通过，每轮启动使用独立 NAND 副本、原厂 EX2295 和 `-smp 4,maxcpus=5`。
- 启动参数为 `mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+A8=a3:12+D7=a3:7`，`mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0`，沿用 M3 原厂菜单测试的镜头挂载设置，载入 5600×3728 RGGB14 DX 彩条。
- 用只读 TCG 插件记录 PC 命中和状态字节写入，用 QMP/HMP `xp` 按 CPU 地址空间读取寄存器。输入走原生 QMP 按键属性，无 `guest_writes`。

| 检查点 | 实测结果 |
| --- | --- |
| 首次 `9/1/2` 对应的状态机路径 | 两轮均在 CPU4 命中 `0x08034088`，随后 `0x0803396E` 将 `[0x2001533D]` 写成 `0x02`。帧类型依据 M3-3v 的分支映射，本次未独立解码 SPI 帧。HUD 就绪及操作前读取均为 `0x02`。 |
| `0x08033CEC` 与状态归零 | 从冷启动到操作结束均无回调命中。共享 ISR `0x08041148` 有命中，不能据此认定 EXTI8 触发。退菜单和格式化各自再次命中 `0x08033C00`，由 `0x08033C24` 写入 `0x03`，后续快照仍为 `0x03`。 |
| HUD 的 `bit 123` | 4 GiB FAT32 卡直接进 M 档彩条 HUD，`[0x0A03CF1138]=0x08000000`。空白卡操作前为 `0x08000080`。两轮均在操作触发 `0x34` 后才命中 `0x40F16E24`，寄存器分别变为 `0x00000000`、`0x00000080`。 |
| 原厂 MENU 退出 | FAT32 卡上 MENU 打开设定菜单，再按 MENU 返回标签焦点，再按 MENU 才退出。退出后实测 Err，未回 HUD。TCG 命中超时分支 `0x40F1A268`，固件日志 `from=0x40f1b18c` 发布 `a=0x34`。 |
| 原厂 SD 格式化 | 空白 4 GiB 稀疏卡，经一次已记录的全按快门操作后进入「格式化存储卡」，选「是」并按 OK。完成页等待超时，出现 Err 并记录同一 `0x34` 路径。退出模拟器后镜像分配 0 字节，LBA0 签名 `0000`、首分区类型 `0x00`，无 FAT32。 |

## 方向与 EXTI

- MCU 快照 `GPIOA_MODER=0xAA053BFF`，PA8 的 `MODER[17:16]=01` 为输出；`GPIOA_IDR=0x00002D80`，PA8 高。桥接冷启动抓到 `PA8 -> EXPEED port 3 bit 12 = 1`，EXPEED `GPIO_TOP+0x0C=0x7C05` 的 bit 12 为 1。当前模型在该模式下由 MCU ODR 驱动该线，EXPEED 侧读入；未观测到反向驱动 PA8 的电平变化。
- `SYSCFG_EXTICR3` 早期调试快照为 `0x00000000`，此时 `IMR/RTSR` 的 bit 8 均为 0。HUD 及操作前后直接读得 `EXTICR3=0x00000006`，line 8 此时选择 PG8。同期 `EXTI_IMR=EXTI_RTSR=0x000221C9`，`EXTI_PR=0x00000000`。这些结论限于 `bd541bf` 的本次仿真。

`A8=a3:12` 未通过 0x34 解除验收。默认接线保留 `F4=a3:12`，未进入改接线、重编和四项回归的条件分支。

原始本地证据在 `.local/m3-4c/`，包括 `menu-tab-exit/`、`format-live/` 及同名 `.txt`，保存 QMP 快照、画面、启动参数和日志。
