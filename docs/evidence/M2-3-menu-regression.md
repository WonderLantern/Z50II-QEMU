# M2-3 · MENU 集成回归

## M3-3r 快门起始态复测

在 `f5813d1` 的独立工作树 `m3/fix-shutter-start-state` 中，TCG 探针在基线冷启动的 `0x08032c70` 捕获 `R0=0x40020800`，两次 `R1` 分别为 `0x40` 和 `0x80`，对应 GPIOC 的 PC6 和 PC7。Z50II 模型改用这两根反馈线和 TIM3 TI1/TI2，冷启动位置 0 将两线置高。

重编 QEMU 10.2.4 后，两次探针均测得 `0x0803c166` 的 `R0=1`，进入 `0x0803c168`。EX→EG `9/2/1` 负载由 `0100000006000000` 变为 `0100000000000000`（状态 0）。2.5 秒和 15 秒无按键启动的窗口末端均为 720×480 全黑，帧 SHA-256 前缀为 `66013e80092d`。运行时证据见 [M3-3 取景与 SD 报告](M3-3-liveview-sd.md#m3-3r-快门反馈接线与起始态)。

独立 QMP 复核保存了两种启动帧，`3d93d9687189` 为 1024×682 全黑，`66013e80092d` 为 720×480 全黑。保持全按 `full` 5 秒、释放后等待 3 秒，再按 `MENU` 0.8 秒，之后的 5 秒采样仍为后者。该 QEMU 正常退出 0，证据位于 `.local/m3-3r/control-diagnostic/`。

`tests/m2_menu_regression.py` 退出 **1**。三轮冷启动均只采到两种黑帧，拍摄 HUD 为 **0/3**，三次 QEMU 退出码均为 0。七个用例的 bank 0/3 `0x38` NACK、`UNMODELLED` 和 `Z63_STOP` 均为 0。菜单页、设置触控与 MENU 退出、i/DISP、眼感应四组交互用例均在 45 秒启动检查点超时，未进入对应的交互动作。

本轮截图和日志在 `.local/runs/m2-3/regression-wcfdux0s/`，验收输出在 `.local/m3-3r/wsl-full.log`。

## M3-3c 复测

基于 `776f537` 的 `m3/z502-shutter-lens` 分支使用 `tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12` 重编 QEMU，Ninja 完成 1,996 项。随后直接运行 `wsl.exe --exec python3 tests/m2_menu_regression.py`。脚本退出码为 **1**，M2-3 仍未通过。

| 检查 | 实测 |
| --- | --- |
| 三轮冷启动 | 3/3 先出现 Err `84adbe84e6da`，按 `full` 后进入 HUD `7c384d46984d`，松开后保持 |
| 顶层菜单 | 7/7 通过，照片拍摄标签 `db5b1bc72b3c` |
| USB 电力设置 | QMP 按键切换成功，触控增加 2 次 I²C 计数读取和 1 条触点记录 |
| MENU 退出 | `7201e50e1daf` → Err `84adbe84e6da`，持续按 `full` 等待 45 秒仍只观测到 Err `1a5a1a84d29c` 与 `84adbe84e6da` |
| i / DISP | i 菜单进入和退出均通过。第一次 DISP 仍为 HUD，第二次变为 Err `e1d3914e5da9` |
| 眼传感器 | near/far 的 GPIO3.13 为 `0/1`，bank 3 `0x38` 计数为 starts=7、writes=14。切 far 后按 `i` 等待 45 秒，帧一直为 `b7b9cd7e988e` |

7 个 QEMU 进程均以 0 退出，bank 0/3 的 `0x38` NACK、`UNMODELLED` 和 `Z63_STOP` 均为 0。运行日志记录 `PD5 driven 1`，未见 `Z502_SHUTTER` 电机转动或位置步进日志。主机契约测试验证四态及驱动判定，来宾触发 PWM 和 TIM4 捕获仍缺少运行证据。

本轮截图和来宾日志位于 `.local/runs/m2-3/regression-d0ym2ajk/`，验收输出位于 `.local/m3-3c-regression/m2_menu_regression.log`。

独立回归中，`smoke_z502.py --count` 通过 5/5，`inputs_z502.py` 和 `touch_eye_z502.py` 均退出 0。`check_project.py` 通过 60 项检查。独立眼传感器测试通过 GPIO 与 I²C 检查，集成测试仍超时于 LCD 重绘。

## 原 M2-3 验收

三次冷启动、七个顶层标签及可见设置切换均有通过证据。退出菜单后恢复 HUD 和 DISP 仍触发 Err，M2-3 未通过。

基线为 `b96ae40`，分支为 `m2/menu-regression`，机型为 QEMU 10.2.4 `nikon-z502-c103`。每轮从已配置 NAND 的新副本启动独立 QEMU 进程。测试使用原版 MCU 镜像、默认按键电平与 QMP 输入。

## 复现

在工作树准备 `.local/config.json`、其引用的输入和 `.local/m0-6/nand_prov.img`。下列命令从固定的 QEMU 与 Zf 源码构建并运行验收。

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12
wsl.exe --exec python3 tests/m2_menu_regression.py
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/touch_eye_z502.py
python tools/check_project.py
```

本轮运行目录为 `.local/runs/m2-3/regression-_2ibqikj/`。PPM 帧、启动日志和交互日志均保存在本地。

## 冷启动

| 轮次 | `full` 释放后 HUD SHA-256 前缀 | QEMU 退出 | bank 0 0x38 NACK | bank 3 0x38 NACK | UNMODELLED | Z63_STOP |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | `7c384d46984d` | 0 | 0 | 0 | 0 | 0 |
| 2 | `7c384d46984d` | 0 | 0 | 0 | 0 | 0 |
| 3 | `7c384d46984d` | 0 | 0 | 0 | 0 | 0 |

## MENU 顶层标签

| QMP 按键序列 | 画面 | PPM SHA-256 前缀 |
| --- | --- | --- |
| `menu` | 设定菜单项目列表 | `b646f1ad1b44` |
| `left` | 设定标签 | `781242eccf98` |
| `down` | 网络菜单 | `674232d0a7d7` |
| `down` | 我的菜单 | `5dd07b5904be` |
| `up × 2` | 返回设定标签 | `781242eccf98` |
| `up` | 播放菜单 | `c9f864b864f5` |
| `up` | 自定义设定菜单 | `8d8ee65bc7cd` |
| `up` | 视频拍摄菜单 | `4e53740824c2` |
| `up` | 照片拍摄菜单 | `db5b1bc72b3c` |

基线构建在进入照片拍摄标签时触发 GFX 停机。诊断观测到 36×36 的 RGBA8888 → RGBA8888 SRC_OVER 绘制，采样器字段为 `39/2/0/0`，paint 为 `bebebeff`。`qemu/gfx-0061.patch` 让这一格式和采样模式复用已有 stencil 着色路径。修复后的照片标签截图通过图像核对，菜单遍历正常退出，NACK、UNMODELLED 和 Z63_STOP 均为 0。

## 设置、触控和取景

| 操作 | 画面 | PPM SHA-256 前缀 |
| --- | --- | --- |
| 设定列表 `up × 5` | USB 电力输送 ON | `eaa2de855614` |
| `right` | USB 电力输送 OFF | `d7cbee56fbd3` |
| `touch=627:145` → `touch=up` | USB 电力输送 ON | `eaa2de855614` |
| `right` | USB 电力输送 OFF | `d7cbee56fbd3` |
| `menu` → `menu` | 设定标签 → 退出后 Err | `7201e50e1daf` → `84adbe84e6da` |

点按与抬起均被来宾消费，I²C 计数读 +2、触点记录 +1。探路中退出后重新打开设定，USB 电力输送仍显示 OFF（`389649365352`）。
另一条确认路径 `i → left × 4 → ok → right → ok` 打开优化校准，预览从「自动」`a4f0e971c56a` 到「标准」`70d9eded1765`，确认后出现 Err。

退出后保持 `full` 等待 45 秒，最后一帧仍为 Err（`1a5a1a84d29c`）。进程退出码 0，NACK、UNMODELLED、Z63_STOP 均为 0。
从独立冷启动的 HUD 按两次 `i`，画面为 `3f9085902578` → `7c384d46984d`。随后两次 `disp` 得到 `7c384d46984d` → Err `e1d3914e5da9`，QEMU 退出码为 0。

## 眼传感器及项目检查

`smoke_z502.py --count` 5/5 通过。`touch_eye_z502.py` 退出码为 0，确认单点、两点触控和眼传感器 near/far GPIO3.13 电平 `0/1`，两路 0x38 NACK 和未建模计数为 0。

集成测试中 near/far 后按 `i` 重绘为 `3f9085902578`，再按 `i` 回到 `7c384d46984d`。QEMU 退出码为 0，NACK、UNMODELLED、Z63_STOP 均为 0。持续 near 2 秒再切 far 的诊断中，画面一直为 `b7b9cd7e988e`。

扫描输出诊断观测到 mode 1 的控制字为 `+0x1200=0x12`、`+0x1280=0x13`。隔离候选可渲染 1024×768 EVF，但切 far 等待 15 秒后仍停留在 mode 1，LCD 仍黑屏。

`m2_menu_regression.py` 退出码为 1，失败项为设定退出恢复 HUD 和 DISP 后的 Err。
`check_project.py` 通过 38 项检查。
