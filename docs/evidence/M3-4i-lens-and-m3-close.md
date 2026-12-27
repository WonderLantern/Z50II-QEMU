# M3-4i · 镜头检测、SIO 3 与 M3 验收

基线 `f98b3a4`，独立分支 `m3/lens-detect-and-m3-close`。使用原厂 Cortex-M4 镜像联仿，NAND 与 SD 均在测试目录中独立运行。

## 引脚与唤醒

| CPU #4 HUD 暂停后 HMP `xp` | 16 B pin 对象的地址与字段 | 实测含义 |
| --- | --- | --- |
| `0x2001b118`（+0x30） | `0x2000e0cc` · `2b 2000f5f2 40020800 00000800` | PC11，供电输出。安装态 ODR bit 11 为 1 |
| `0x2001b11c`（+0x34） | `0x2000e0dc` · `2c 2000f5f2 40020800 00001000` | PC12，低有效检测。安装态 IDR bit 12 为 0 |

- QEMU 改用 PC12 检测和 PC11 高有效输出判定供电。M3/M4 测试通过 `C12=0` 安装合成镜头。PD5 继续供 `D5=a3:7` 的 capture-sync 接线使用。
- TCG 观察到 EG `0x41143750` 调用 `0x40ca6540` 时实例参数为 3，SIO 3 MMIO 范围 `0x0e700300` 有配置写。GPIO `0x0d151210` 的 `0x08000000` 把 port 4 bit 11（REQ）初始化为低，冷启、插拔和半按均未观察到其拉高，也未观察到 SIO 3 TX 或时钟。
- 在 PC11 下降后的原厂供电窗口内，以 QMP 安装输入将 PC12 拉低，MCU 实测进入 `0x0803997c` 交换路径。TCG 记录 MCU SPI3 DR `0x40003c0c` 写入 `0xa1`、`0xff` 后回读 `0x0`。板级默认对端为 `1:0+4:1`，SPI3 无对端时回读零。此次交换仍未引出 EG REQ，原厂期望的 SPI3 应答与触发 EG 的条件仍待确认。

## 验收

- WSL 完成 1,996 步干净构建，QEMU 与 qemu-img 均为 10.2.4。QEMU SHA-256 为 `90a0dc7036d884549f82536dbbf56bfa9e13a6ba54ebb1d4650ad6aab7bb64b7`。
- 指定基线的 `ok` 仍映射 PG10。格式化测试改用原厂确认页上已验证的触屏坐标 `360:310`，并复用 M3-4h 的棋盘格、计数器与 VBR 读盘检查。
- 冷启显示 5600×3728 RGGB14 彩条和四种 DISP 画面。触屏确认后有 44 条 CMD24/25、2,192 次写块。4 GiB 卡的 FAT32 卷标为 `NIKON Z50_2`。带卡重启实读 VBR LBA 8192，显示棋盘格及剩余 231 张。
- 冷启和重启均记录 `UNMODELLED=0`、`Z63_STOP=0`、`0x38 NACK=0`。两次合成镜头有效帧均为 0，`m3_lens_sd_lv.py` 退出 1，M3-3 未通过。
- 引脚 C 契约通过。M4 探针恢复 `scanout`、`startup_error` 及矩形参数兼容。WSL 模式拨盘 6/6、冒烟计数 5/5、SD 3/3、传感器 2/2 通过。

- 完整 M2 菜单回归退出 1，失败点为 `eye-far-i-redraw` 显示 Err。各做三轮交替复测，基线 1/3、新构建 2/3 出现相同 Err 帧前缀 6270705f82eb。样本不足以判断发生率是否变化。Windows `check_project.py` 通过，166 项中 1 项跳过。

本地证据位于 `.local/acceptance/`、`.local/runs/m3-3/verify-ty0jepa6/`、`.local/pin-probe-vyrc_1_h/` 与 `.local/pin-probe-yjkbsmoh/`。验收使用原厂处理流程和 QMP 输入设备。
