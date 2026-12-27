# M3-4k · PG0、PB0/PA9 与 SIO 3 冷启验证

基线 `5a9a31c`，分支 `m3/lens-pg0-and-m3-close`。在 WSL 完整构建 QEMU 10.2.4，共 1,996 步。以原厂 Cortex-M4 联仿，保留 `G8=a3:12+D5=a3:7` 和 `lens=on`，临时让镜头模型用 PG0 低有效检测及 PB0、PA9 的 ODR 高有效供电。冷启动对照只改变 PG0 输入，PC12 均为 1。

## GPIO 与 EG

| 冷启动 | PG0 IDR，启动前 → HUD | PB0 / PA9 ODR 位，启动前 → HUD | SIO 3 REQ | 有效帧 |
| --- | --- | --- | --- | --- |
| PG0=0，首测及复测 | 0 → 0 | 0 / 0 → 0 / 0 | 两次均拉高，模型供电为 0 | 0 |
| PG0=1，对照 | 1 → 1 | 0 / 0 → 0 / 0 | 观察窗口内无上升沿 | 0 |

- 暂停后用 CPU #4 HMP `xp` 读取寄存器。PG0=0 时 GPIOG IDR `0x40021810` 为 `0x2406 → 0xae66`，PB0、PA9 所在 ODR `0x40020414`、`0x40020014` 分别为 `0 → 0x4980`、`0 → 0x0100`。复测的 HUD 阶段，GPIOB/GPIOA IDR 分别为 `0xc882`、`0x2d80`，PB0 与 PA9 均读 0。限流 TCG 采样未捕获给这两位置高的 ODR/BSRR 写入，两轮 PG0=0 联仿也无模型上电事件。
- 三轮 TCG 函数追踪均命中 EG `0x41143750`，并在其初始化路径观察到 `0x40ca6540(x0=3)` 和 SIO 3 配置写。PG0=0 时另有 REQ 的 port 4 bit 11 置位，GPIO 写为 `0x0d151310 ← 0x08000800`。模型在两轮分别于虚拟时间 1.898 s、1.934 s 记录首次 `req=1, present=1, powered=0, awake=0`。两轮均有 8 次未供电的 REQ 拉高记录。
- PG0=0 下 EG 发起了请求，PB0/PA9 未给模型供电。未见 SIO 3 传输、`0x001f` 有效帧或信息显示中的 F1。工单规定在产生有效帧后才测 HMP `0x0A03CF1134` 的 bit 92，本轮未触发该检查。

## 验收

- `m3_lens_sd_lv.py` 仅在进程内将安装输入切换为 `G0=0`，其验收逻辑未变。确认 DX 5600×3728 RGGB14 彩条及 4 种 DISP，原厂 4 GiB 格式化发出 44 条 CMD24/25 并写入 2,192 块。FAT32 卷标为 `NIKON Z50_2`，带卡重启读到 LBA 8192 的 VBR，并显示棋盘格及剩余张数。
- 冷启和重启均为 `UNMODELLED=0`、`Z63_STOP=0`、`0x38 NACK=0`，镜头有效帧均为 0。脚本最终报告 `FAIL no valid synthetic lens frames during cold boot`，退出 1。
- 同一试验构建上，`smoke_z502.py --count` 5/5、`sd_z502.py` 3/3、`sensor_z502.py` 2/2、`mode_dial_z502.py` 6/6 通过。模式拨盘首轮缺少独立树的 NAND 种子，补齐本地副本后复跑通过。
- Windows `check_project.py` 通过，166 项中跳过 1 项。

试验接线已撤回。可重放的补丁和探针留在 `.local/pg0-trial.patch`、`.local/probe-pg0.py` 与 `.local/run-pg0.sh`，`.local/build/` 内保留的是试验构建。GPIO/TCG 证据见 `.local/pg0-0-dwlfdhh8/`、`.local/pg0-0-mova5ew6/`、`.local/pg0-1-wc56g5rn/`。完整验收见 `.local/acceptance/` 和 `.local/runs/m3-3/verify-kx_keop_/`。
