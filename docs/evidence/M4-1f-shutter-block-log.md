# M4-1f · M 档全按原厂日志

- 基线 `57d59b3`，分支 `m4/shutter-block-log`。两轮均复用 M3-3t 的 QEMU 10.2.4（SHA-256 `ca0765c627598e68d2930a3e71e81f274d478eb5729b96d77e61b1740bfad5ef`），使用真实 ex2295、独立 NAND 副本、新 4 GiB FAT32 SD 卡、5600×3728 RGGB14 彩条及 `battery-standin=on`。
- 复用 M4-1d 绑定该 ELF 的输入夹具，在暂停态将宿主 ADC1 CH1 模型输入设为 `0x5fb` 并经 QMP 回读。两轮确认 HUD 为 **M / F-- / [323]**，SD 启动读/写为 8205/41。
- 从现有 `tools/z63log-c103.c` 编译只读插件。通过 `call=0x40e9c9f8` 观察 C1.03 的 [camera-error 派发入口](M3-3d-err-and-lens-sio.md)。固件日志时间使用暂停态插件文件头对齐宿主单调钟，毫秒差为近似值。

## 半按、全按和释放

| 阶段 | 插件时钟，镜头开 / 关（秒） | 中断及 EG `mod=0x2`（两轮相同） | EG log / MCU 行数，镜头开；关 |
| --- | --- | --- | --- |
| 半按前 1 s | 12.775 / 11.401 起 | 取景日志包含 `mod=0x29 a=0x1e3b` | 513 / 0；326 / 0 |
| `half` | 13.775 / 12.401 | CPU1 应答 59，port 3 读 `0x10`，EG `a=0x4e5 code=0x3b` | 305 / 1；42 / 0 |
| `half+full` | 14.283 / 12.909 | CPU1 应答 60，port 3 读到 `0x30`，EG `a=0x508 code=0x3c` | 314 / 0；196 / 0 |
| 释放后 5 s | 14.796 / 13.416 起 | CPU1 应答 59、60，port 3 读到 `0x00`，EG `a=0x254f code=0x0` | 7868 / 2；4518 / 13 |

- 全按后两轮均出现 `a=0x2519 code=1`（约 +26 / +14 ms），随后是 `a=0x12eb/0x1346/0x134a`（`code=0/1/5`），再到 `lvl=43 code=0xff b=0x6ac from=0x40fa72f4`（约 +29 / +19 ms）及 `a=0xcd01 code=0`。这段序列可用来与一次成功放行对齐，字段语义尚未确认。
- MCU 行均为 `code=12004`（`from=0x80323a7`）。镜头开轮的半按 1 行、释放后 2 行均为 `value=0xa020000`。镜头关轮仅在释放后出现，值为 `0xa020000` ×6、`0x4130000` ×6、`0xf080000` ×1。两轮窗口均无 `syslog` 或 camera-error 钩子命中。
- 全按之后两轮的 capture-sync 端口写入、D980 单帧请求、JPEG job、SD 块写均为 **0**，`DCIM/` 无 JPG/NEF。释放后截图与按前逐字节一致，两轮均经 QMP `quit` 正常退出。
- **阻塞区间**在 EXPEED 消费全按并记录上述 CPU1 事件之后、发起 capture-sync 或 D980 单帧请求之前。现有日志尚未识别具体放行谓词。

## 首张 JPG 的参考条件

参考本地 `../z63-qemu`（`2587125`）的 README §What works、§Inputs、§Taking a photo，以及 `../zf-qemu`（`e673d38`）的 `docs/verification-status.md`。Zf 只给出有界合成源 JPEG 路径，以下成功操作来自 Z6III。

| 条件 | Z6III 首拍记录 | 本轮 C1.03 |
| --- | --- | --- |
| 取景与介质 | Bayer 彩条、capture model；新 CFexpress 由客体格式化 | DX 彩条、capture model、宿主 FAT32 SD；HUD [323] 且初始化有写入 |
| 快门类型 | d6 选全电子；Auto、机械和 EFCS 均有停滞记录 | 本轮未通过菜单强制全电子 |
| 按键与等待 | 直接半按，约 3 s 后全按再释放；约 30 s 落盘 | 依工单半按约 0.5 s、全按约 0.5 s、释放后观察 5 s；5 s 内连采集请求也未出现 |
| SNOR_USER | 参考快照已清旧 Err、准备 sensor version 和 capture index，README 将 capture index 列为释放前置 | 使用原 NOR 的 SNOR_USER 切片；C1.03 对应索引语义及状态未验证 |
| 镜头与无镜头释放 | 首拍启动示例无 `lens=on`；合成镜头握手另有演示，菜单无镜头释放未列为步骤 | `lens=on,D5=0` 有供电、未见 SIO3 唤醒或应答；`lens=off,D5=1` 同样进入全按日志序列 |
| AF 与 `McMngFlg` | 步骤未指定 AF 模式、释放优先或单独校验 MCU idle | 未改变或确认 AF／释放优先，也未采样 `McMngFlg` 状态；M 曝光档由 HUD 确认 |

## 最小复测动作

保持 `lens=off,D5=1`、M 档及同样的卡和按键间隔，仅在 Z50II 设置菜单开启「静音模式」，以取景图标确认全电子快门后重跑。优先看 CPU1 全按序列是否分叉及 capture-sync / D980 是否首次出现，再检查 JPG。「静音模式」会覆盖 d6；d6 的电子前帘是另一项。 [Nikon Z50II 静音模式](https://onlinemanual.nikonimglib.com/z50II/en/09-06-49.html) · [d6 快门类型](https://onlinemanual.nikonimglib.com/z50II/en/09-05-26.html)

复现（WSL 从 worktree 根目录运行，目录名须尚未使用）：`python3 -B .local/m4-1f/probe.py <目录名> [--no-lens]`。本轮完整日志与截图在 `.local/m4-1f/lens-{on,off}-final/`，含 `guest.log`、`shutter-window.log`、`qmp.jsonl`、`qemu.log` 和 `summary.json`。
