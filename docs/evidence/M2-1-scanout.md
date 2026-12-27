# M2-1 GFX 0061 移植与冷启动取帧

基线 `ca168df`，分支 `m2/gfx-0061-scanout`。构建和诊断工单已执行。M2 的正常取景 HUD、菜单、触控及 LCD/EVF 切换仍待验收。

## 改动与设计

- `qemu/gfx-0061.patch` 移植 FIFO B op 2、RGBA 至 YYUV+A 渲染和 DISP5 禁用第二 alpha 平面的 `0xffffffff` 哨兵。复用现有 NoC 连续跨窗和 scanout 模型，未知操作仍由原有停机路径报告。
- 移植按上游注释将 `0x4b3` 高半字作为 stride、低半字作为高度，与上游补丁代码的读取顺序有差异。固定长度包中的 `0x2000` 可以是数据。输出按有效宽度写入，行填充保持原值。正向双线性采样是 0061 的声明近似，C1.03 固件的 op 2 运行期语义待验证。[z63-qemu PR #4](https://github.com/WonderLantern/z63-qemu/pull/4)
- `tools/build.py` 在现有板级补丁之后应用 `gfx-0061.patch`。`qemu/hw/arm/nikon-z502-c103.c` 默认启用 `B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7` 及 `1:0+4:1`，两项机器属性支持命令行覆盖。板级入口 66 行。
- `tests/smoke_z502.py` 更新默认值断言。新增合成 QTest 在 CPU 暂停时写入测试像素和命令，检查跨 NoC 窗口取样、DISP5 哨兵、包头同值数据和行填充。冷启动单独使用校验通过的固件以及 M0-6 的 NAND 副本。
- 本文件记录复现和结果。构建日志、固件日志、NAND 副本、PPM 和 PNG 均在 Git 忽略的 `.local/` 下。

## 构建和回归

在 M2-1 worktree 根目录运行。

```powershell
wsl.exe --exec python3 tools/verify_inputs.py --config .local/config.json
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/reset_z502.py
wsl.exe --exec python3 tests/handshake_z502.py --spi-peer 1:0+4:1 --seconds 3
python tools/check_project.py
```

实测输出摘录，以上命令均退出 0。握手帧计数随宿主调度变化。

```text
Overall: PASS
[1996/1996] Linking target qemu-system-aarch64
QEMU emulator version 10.2.4
qemu-img version 10.2.4
nikon-z502-c103      Nikon Z50II C1.03 EXPEED 7 (experimental)
test_gfx_op2_cross_window (...) ... ok
TCG instructions per CPU: {0: 168500, 1: 0, 2: 0, 3: 0, 4: 95899}
Ran 5 tests in 2.897s
test_aircr (...) ... ok
Ran 1 test in 0.987s
QEMU exit=0, native 256-byte frames={'EG->EX': 58, 'EX->EG': 630}
PASS request 1:0 -> reply 4:1 -> PG6 high, PB14/PE3/PD12 observed
check_project: PASS
Ran 15 tests
```

## 30 秒冷启动复现

在 WSL 内的 worktree 根目录运行。将 `run` 指向独立目录可重复验证。`.local/config.json` 由本地输入校验工具读取。NAND 使用 M0-6 已灌装的 stock LI fixture，每次启动前复制一份。TCG 插件记录日志。

```bash
run=.local/runs/m2-1
m0=../z502-c103-qemu/.local/m0-6
mkdir -p "$run"
cp --sparse=always "$m0/nand_prov.img" "$run/nand.img"
timeout --kill-after=5s 30s env PYTHONPATH=tests python3 - "$run" "$m0" \
    >"$run/coldboot.out.log" 2>"$run/coldboot.err.log" <<'PY'
import os
from pathlib import Path
import sys
from smoke_z502 import QEMU, SMP, verified_images

run, m0 = map(Path, sys.argv[1:])
machine, bios = verified_images()
machine += f",nand={run / 'nand.img'},scanout-dump={run / 'frame.ppm'}"
os.execv(QEMU, [str(QEMU), "-machine", machine, "-cpu", "cortex-a53",
                "-smp", SMP, "-bios", bios, "-display", "none",
                "-serial", f"file:{run / 'serial.log'}", "-monitor", "none",
                "-no-reboot", "-plugin",
                f"{m0 / 'libz63log-c103.so'},out={run / 'guest.log'}"])
PY
echo "coldboot exit=$?"
file "$run/frame.ppm"
```

三次独立进程均由 30 秒 watchdog 结束，退出码 `124`。三张 PPM 均为 720×480、1,036,815 字节，SHA-256 相同。首帧日志为 `720x480 mode 0 format 6, 1 slot(s), slot 0 at 0xe1e4fe400 stride 1440`。末帧显示原厂 `Err` 及“请按快门释放按钮重置”。

| 检查项 | 三次冷启动的结果 |
| --- | --- |
| 原厂像素输出 | 3/3，逐字节一致的错误提示页 |
| `unmodeled` 或 `not modelled` 停机 | 0 |
| 固件触发 `Z63_GFX: op 2 #` | 0，运行期 DISP5 路径待检 |
| SIO 5 无时钟对端 | 3/3，首字 `0x80`，PC `0xffff00000045a15c` |
| Scanout LUT | 3/3，寄存器 `+0x1530` 为 `0x101`，模型报告该级未应用 |

SIO 5 等待与错误页在同一运行中出现。二者的因果关系待总控核查。公开上游检索确认 PR #4 在 Z 6III 上覆盖了 DISP 循环，SIO 关键词命中的 PR #5 涉及 MCU 时序与复位，未提供此 C1.03 SIO 5 链路的依据。[z63-qemu PR #4](https://github.com/WonderLantern/z63-qemu/pull/4) · [z63-qemu PR #5](https://github.com/WonderLantern/z63-qemu/pull/5)
