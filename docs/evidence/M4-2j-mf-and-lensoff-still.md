# M4-2j · M 档无镜头与挂镜头 MF 首拍

基线 `9ce8ec5`。输入校验通过。零重编，使用 M3-4l 的 QEMU 10.2.4（SHA-256 `2909ce03a3054842c750f72a9db4378fff53365ba39ffaa4aeeb0cbf0dad6530`）。
两组各用原厂格式化 4 GiB FAT32 `NIKON Z50_2` 卡和 M0-6 NAND 种子的独立副本。共同参数为 `mcu-mode-adc=1531`、真实 MCU（`-smp 4,maxcpus=5`）、DX 5600×3728 RGGB14 彩条与 `battery-standin=on`。

| 组别 | 试拍前 DX HUD | HMP 原值 / bit 92 前 → 后 | capture-sync a3:12 / a3:7 边沿 | D980 单帧请求 / 完成 | TENC 写 | JPEG 作业 | SD 写块 | DCIM JPG / NEF |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Run 1 · `lens=off,G0=1` | M，F--，剩余 322 张。对焦、释放模式及快门速度均未显示 | `0x10000000 / 1 → 0x10000000 / 1` | 0 / 0 | 0 / 0 | 0 | 0 | 0 | 0 / 0 |
| Run 2 · `lens=on,G0=0,C12=1`，原厂菜单切 MF | M，MF，H+，RAW L，DX，剩余 322 张。快门速度与光圈数值均未显示 | `0x10000000 / 1 → 0x10000000 / 1` | 0 / 0 | 0 / 0 | 0 | 0 | 0 | 0 / 0 |

- Run 1 从冷启 HUD 直接试拍。另一次同条件冷启只切 DISP，信息页显示 `MF`、叠帧 `PRE` 图标、`F--` 与 322 张，快门速度仍为空。
- Run 2 切详细 DISP 后 HUD 已显示 MF，照片拍摄菜单的对焦项却为 AF-C。打开原厂对焦页，高亮 `MF 手动对焦`，触摸 `360:258` 确认。父菜单从 AF-C 变为 MF，按两次 MENU 退到无 Err 的 M 档 DX HUD，再次确认 MF 后试拍。
- 预试中，`i` 菜单的对焦项显示 MF，按 OK 后弹出重启 Err。另一次在原厂对焦页按 OK 跳入优化校准预览，退出后 HUD 显示 MF，但该次缺少菜单回读，只作预试。
- 两组均发送 `half` 1 s → `half+full` 0.5 s → 清空按键并观察 5 s。实测 QMP 发送至下一指令或 HMP 读数间隔分别为 1.004 / 0.533 / 5.005 s、1.004 / 0.505 / 5.004 s。
- Run 1 释放后 HUD 无变化。Run 2 释放后第 1、2 秒画面显示 `r051`，第 3 秒起恢复 `[322]`，试拍采样未见 Err。
- CPU 0 以 HMP `xp /1wx 0x0A03CF1134` 读取，bit 92 对应读取字的 bit 28。计数限于试拍窗口。同步取 PG8/PD5 接线边沿，两组的 port 3 输出写与 D980 输入日志均为 0。TENC 计数含 TENC-2。
- 两组 QEMU 正常退出。随后分别运行 `tools/sd_export.py`，导出清单均为空，无媒体可交 `tools/audit_media_c103.py`。两组均未触发首拍。

原始日志、QMP、截图和导出位于 `.local/m4-2j/`。正式试拍目录为 `run1/`、`run2-touch/`。Run 2 的 `screen-03.png` 记录选项，`screen-04.png` 记录父菜单回读，`pre-shot.png` 记录试拍前 HUD。
