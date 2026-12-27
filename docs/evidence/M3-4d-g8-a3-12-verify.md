# M3-4d · EXPEED a3:12 → MCU PG8 实测

- 基线为 `main d8f6c64`，独立 worktree `../z502-c103-m3-4d`，分支 `m3/g8-a3-12-fix`。输入校验通过。
- WSL 执行 `python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12`，完整构建 QEMU 10.2.4（1996 步）。
- 两轮冷启动使用真实 MCU、独立 NAND 副本、`-smp 4,maxcpus=5`、5600×3728 RGGB14 DX 彩条，并启用 `mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0`。启动日志确认 SDH30 / INTID132 / `sd0`。
- 运行时接线为 `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+G8=a3:12+D7=a3:7`。以只读 TCG 插件、板级桥接日志及 QMP/HMP 快照观测，原厂菜单仅用 QMP 按键操作。

| 检查点 | 结果 |
| --- | --- |
| EXPEED 驱动方向 | 两次冷启动均由 EXPEED `PC=0x40c161e0` 写 `0x0d15100c=0x10001000`，掩码和置位均为 bit 12。桥接日志记录 `EXPEED port 3 bit 12 -> PG8 = 1`，随后 `0x10000000` 拉低。HUD 空闲快照为 `0x00006c05`，bit 12 为 0。 |
| PG8 与镜头模型 | 回调附近及 HUD 的 `GPIOG_MODER=0x40440000`，PG8 为输入。镜头供电判断只读取该脚的 MODER/ODR，外部电平沿正常抵达 EXTI。同期 `EXTICR3=0x00000006`，`EXTI_IMR=EXTI_RTSR=0x000221C9`。 |
| MCU 回调与状态 | 两次冷启动以及两项菜单操作均观察到 PG8 上升沿、CPU4 命中 `0x08033CEC`、`[0x2001533D]` 由 `0x0803396E` 写 `0x02` 再由 `0x08033A9E` 写 `0x00`。 |
| EXPEED bit 123 | `[0x0A03CF1138]` 的 bit 27 在冷启动置位后未清。FAT32 卡操作前后均为 `0x08000000`，空白卡由 `0x08000080` 变为 `0x080000A0`。 |
| 原厂 MENU 退出 | 4 GiB FAT32 卡冷启至 M 档彩条 HUD。进入设定菜单，按 MENU 返标签焦点，再按 MENU 退出，最终显示 Err。 |
| 原厂卡格式化 | 4 GiB 空白稀疏卡经设定菜单进入格式化，选择「是」并按 OK。等待返回超时，画面显示错误。离线检查镜像实际分配 0 字节，LBA0 签名 `0000`、分区类型 `0x00`，无 FAT32。 |

两项失败操作均由 `0x40F1B18C` 报 `0x35`，未命中旧 `0x34` 超时探针 `0x40F1A268`。G8 接线通过回调验收，退 MENU 回 HUD 和格式化验收未通过。

## 默认接线与回归

- 将默认请求线改为 `G8=a3:12` 并重编。QEMU SHA-256 从 `bfbd6156b7514af8b943a1da893f8cd1256d10c0ada1dfcef5824ef1a0902f07` 变为 `2eca97a2d2189d7fde9b27244b50ce4bcdc9a6b07d1badb56c126188489b1ebf`。
- `battery_z502.py`、`touch_eye_z502.py`、`mode_dial_z502.py`（6 项）、`sd_z502.py`（3 项）通过。模式拨盘用例首次缺少默认路径的 NAND 种子，补齐 worktree 本地副本后通过。
- 原样运行 `smoke_z502.py --count` 为 4/5，唯一失败是现有断言期望 `F4=a3:12`。在 `.local/` 包装器中仅调整该运行时预期，原五个用例含 CPU0/CPU4 指令计数通过。测试源文件未改动。
- `python tools/check_project.py` 通过。

原始日志、寄存器、画面及 SD 卡头在 `.local/m3-4d/`，分 `fat32-menu/`、`blank-format/` 及同名文本。
