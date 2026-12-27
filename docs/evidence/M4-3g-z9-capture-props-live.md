# M4-3g · z9-capture-props 零重编实测

- 基线为 main@8367611。在 WSL 复用 M3-4l 的 QEMU 10.2.4，前后 SHA-256 均为 `2909ce03a3054842c750f72a9db4378fff53365ba39ffaa4aeeb0cbf0dad6530`。
- 各组冷启使用同一 NAND 种子及 M3-4l 原厂格式化 4 GiB FAT32 SD（卷标 `NIKON Z50_2`）的新副本。源卡与两副本前后 SHA-256 前缀均为 `461c2788d71a`。
- 公共设置为 `z9-capture=on,sio-sink=9:8:7,lens=on,mcu-mode-adc=1531,battery-standin=on`，MCU 输入 `G0=0,C12=1`，真实 MCU `-smp 4,maxcpus=5`，DX 5600×3728 RGGB14 色条。
- 从 `zf-qemu@e673d38:qemu/hw/arm/nikon-z63-z9lab.h:148-243` 按 C 字面量顺序拼接完整默认串（92 项，2663 字节，SHA-256 `757a591083ed5eed233b768e564e816f164d0beaf22952888a24db0105ac1c72`）。Run 2 按工单重复追加默认串已有的 `statistics-model=on`。两组 QOM 回读均与各自完整入参一致。

| 组 | `z9-capture-props` | `[0x0A03CE2F10]` / bit 5（前 → 后） | `[0x0A03CF1134]` / bit 92（前 → 后） | M 档 DX HUD 快门 / 光圈 | 试拍与 SD |
| --- | --- | --- | --- | --- | --- |
| Run 1 | 完整默认串 + `event1508-programmed-clock-model=on;primary-d980-live-single-model=on` | `0x000bfe00` → `0x000bfe00` / 0 → 0 | `0x10000000` → `0x10000000` / 1 → 1 | 均未显示，剩余 322 张 | D980 请求 / 输入 / 帧均 0，TENC 写 0，SD 全程读 1219 块、写 0 块，无新增 DCIM 媒体 |
| Run 2 | Run 1 + `raw-pipeline-input-pair-model=on;statistics-model=on` | `0x000bfe00` → `0x000bfe00` / 0 → 0 | `0x10000000` → `0x10000000` / 1 → 1 | 均未显示，剩余 322 张 | D980 请求 / 输入 / 帧均 0，TENC 写 0，SD 全程读 1219 块、写 0 块，无新增 DCIM 媒体 |

- 各组在半按前、释放观察后暂停 guest，用 HMP `xp /1wx` 读物理地址。bit 92 为第二个字的 bit 28。
- 每组执行一次半按 1 s → 半按加全按 0.5 s → 释放观察 3 s。两组都确认 GIC IAR 收到半按 INTID 59、全按 INTID 60。释放后采得的 HUD 与按键前整帧 SHA-256 一致（前缀 `5ad98fe9a4e2`），未见 Err。
- 两组完成启动、试拍及正常退出（退出码 0），没有属性错误或未知 MMIO 停机。Run 1 / Run 2 分别出现 12 / 13 条 `Z9_1508_GROUP` 日志。追加选项未使 HUD 显示曝光参数，也未观测到成片。
- 工具脚本、完整入参、QMP 记录、HUD 和原始日志均在 `.local/m4-3g/`。
