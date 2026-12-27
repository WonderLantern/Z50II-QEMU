# M4-3c · Sensor-IF / SIO 7 零重编 CLI 对照

从 `main@5f33b3f` 建立独立 worktree。在 WSL 复用 M3-4l 的 QEMU 10.2.4，二进制 SHA-256 前后均为 `2909ce03a3054842c750f72a9db4378fff53365ba39ffaa4aeeb0cbf0dad6530`。
各次启动独用 M3-4l 原厂格式化 4 GiB FAT32 SD（`NIKON Z50_2`）和同一 NAND 种子的副本。源卡与各副本的运行前后 SHA-256 前缀均为 `461c2788d71a`。
公共基线为 M 档 `mcu-mode-adc=1531`、`lens=on,G0=0,C12=1,battery-standin=on`、真实 MCU `-smp 4,maxcpus=5` 及 DX 5600×3728 RGGB14 色条。

| Run | CLI 与启动结果 | `[0x0A03CE2F10]` / bit 5 | `[0x0A03CF1134]` / bit 92 | SIO 7 告警 / DMA 配置 / sink 字日志 | `Z9_1508_GROUP` | HUD 快门 / 光圈 | 试拍与 SD |
| --- | --- | --- | --- | ---: | ---: | --- | --- |
| 1 | `z9-capture=on,sio-sink=9:8:7`，进入 M 档 DX HUD | `0x000bfe00` / 0，前后相同 | `0x10000000` / 1，前后相同 | 0 / 8 / 64 | 13 | 均未显示，剩余 322 张 | 一次半按/全按，D980 请求、输入和帧均 0，TENC 写 0，SD 读 1219 块、写 0 块，无新增媒体 |
| 2 | Run 1 加 `event1508-programmed-clock-model=on,primary-d980-live-single-model=on`，启动即拒绝 | — | — | 0 / 0 / 0 | 0 | — | 无 HUD，未试拍；无 SD I/O |
| 2 · 子集 | 两个追加属性均不可用，独立冷启复测 `z9-capture=on,sio-sink=9:8:7`，进入 M 档 DX HUD | `0x000bfe00` / 0，前后相同 | `0x10000000` / 1，前后相同 | 0 / 8 / 64 | 13 | 均未显示，剩余 322 张 | 一次半按/全按，D980 请求、输入和帧均 0，TENC 写 0，SD 读 1219 块、写 0 块，无新增媒体 |
| 3 | `zf-still=on,zf-statistics=on,event1508-programmed-clock-model=on,primary-d980-live-single-model=on,raw-pipeline-input-pair-model=on,sio-sink=9:8:7`，省略 `z9-capture=on`，启动即拒绝 | — | — | 0 / 0 / 0 | 0 | — | 无 HUD，未试拍；无 SD I/O |

- Run 2 与 Run 3 的首条错误均为 `qemu-system-aarch64: Property 'nikon-z502-c103-machine.event1508-programmed-clock-model' not found`。
- Run 2 去掉该属性后报 `qemu-system-aarch64: Property 'nikon-z502-c103-machine.primary-d980-live-single-model' not found`。单独检查 Run 3 的 RAW 属性也报 `qemu-system-aarch64: Property 'nikon-z502-c103-machine.raw-pipeline-input-pair-model' not found`。
- 可启动组在半按前及释放后用 HMP `xp /1wx` 读取两地址，bit 92 对应后者的 bit 28。试拍顺序为半按 1 s、半按加全按 0.5 s、释放观察 3 s。两组释放后各采样 7 帧，均与按键前 HUD 相同，未见 Err，QEMU 正常退出。
- SIO 7 首字为 `0x10f1`，sink 字日志在第 64 字截断。两组的 13 条 `Z9_1508_GROUP` 均为 `unmodeled output`。启动拒绝组的 0 表示日志无匹配行。
- Run 1 初次的 HUD 裁剪匹配超时，但保存的 M 档画面与 M4-2p 整帧哈希前缀 `5ad98fe9a4e2` 一致。正式试拍以该整帧哈希连续匹配四帧作为 HUD 就绪条件。
- 原始 QEMU 日志、QMP、截图和启动探针位于 `.local/m4-3c/`。
