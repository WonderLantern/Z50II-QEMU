# M3-3 合成镜头、DX 取景与 SD 验收

## M3-4l 实测

基线 `main@1d22fd3`，分支 `m3/lens-pg0-pb11-close`。WSL 从固定版本源码完成 1,996 步构建，QEMU 与 qemu-img 均为 10.2.4。使用 C1.03 EG 和真实 EX Cortex-M4 联仿，`-smp 4,maxcpus=5`。

- Z50II 通过 PG0 低有效检测、PB11/PA9 任一路高有效供电。验收使用 `lens=on,G0=0,C12=1`，SIO 3 首个有效命令为 `0x001f`。引脚依据见 [M3-4j](M3-4j-true-lens-pins.md) 和 [M3-4k](M3-4k-lens-pg0-verify.md)。
- `tests/m3_lens_sd_lv.py` 退出 **0**。DX 5600×3728 RGGB14 中央视野显示预期彩条，识别 basic HUD、minimal display、information display 和 detailed HUD 四种 DISP 画面。首按仍在 basic HUD，后续三按依次到达其余画面。
- 原厂菜单通过触屏确认格式化 4 GiB 稀疏卡，发出 44 条 CMD24/25，写入 2,192 块。离线确认 LBA 0 签名 `55aa`、FAT32 VBR 位于 LBA 8192，卷标为 `NIKON Z50_2`，根目录含 `NIKON001.DSC` 和 `DCIM`。
- 带卡重启读取 LBA 8192 的 VBR，HUD 显示预期棋盘格与剩余张数。冷启和重启分别收到 **223** 和 **200** 个有效镜头帧，均正常退出且 `UNMODELLED=0`、`Z63_STOP=0`、`0x38 NACK=0`、未供电镜头请求为 0。

## M 档 bit 92 和试拍

- 独立冷启设 `mcu-mode-adc=1531`，DX HUD 确认 M 档。HMP 读前已有 201 个有效镜头帧。CPU 4 读到 GPIOB `MODER=0x156a5992`、`ODR=0x4980`，PB11 为输出高电平。
- HUD 半按前及释放后各用 HMP `xp /1wx 0x0A03CF1134` 读一次，两次均为 `0x10000000`（bit 92 = 1）。本次连接镜头及按键序列均未观测到 bit 92 清零。
- 半按 1 s，叠加全按 0.5 s，释放观察 3 s。CPU 1 应答 INTID 59/60，EXPEED 触点依次为 `0x10 → 0x30 → 0x00`。capture-sync、D980 请求、TENC 写、JPEG 作业与试拍期间 SD 写块均为 0，DCIM 无新增照片。

## 回归

| 检查 | 结果 |
| --- | --- |
| WSL `smoke_z502.py --count` / `sd_z502.py` / `sensor_z502.py` | 5/5、3/3、2/2，均退出 0 |
| WSL `mode_dial_z502.py` / C 契约 | 6/6、1/1，均退出 0 |
| Windows `python tools/check_project.py` | 166 项，跳过 1 项，退出 0 |

WSL C 契约用 `python3 -m unittest discover -s tests -p test_shutter_lens_z502.py -v` 执行。QEMU 构建命令为 `python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12`。

本地证据位于 `.local/runs/m3-3/verify-7v71ipc_/`、`.local/runs/m3-4l/bit92-itm1jelp/`、`.local/m3-accept.log` 和 `.local/bit92.log`。HMP 探针留在 `.local/m3-4l-bit92.py`。

## 先前验收

- M3-3c、M3-3e 和 M3-3i 分别验证了早期 GPIO 接线、SIO 5 试验和 SIO 3 恢复，真实 MCU 联仿仍为 0 个有效镜头帧，SD 格式化未完成。
- M3-3r 将快门反馈接回 PC6→TIM3 TI1 / PC7→TIM3 TI2，起始状态由 6 变为 0。补测看到四种 DISP 画面，镜头及 SD 门槛仍未通过。
- M3-4k 在 PG0 拉低时确认 SIO 3 REQ，DX/DISP、原厂 SD 格式化及重启均完成，镜头供电试验使用 PB0/PA9，有效帧仍为 0。早期详细记录见基线 `1d22fd3` 中本文件的历史版本。
