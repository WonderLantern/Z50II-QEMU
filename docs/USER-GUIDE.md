# Nikon Z50II C1.03 QEMU 操作手册

本手册串联 `z502-c103-qemu` 从环境准备、离线构建、一键启动、WebUI 交互、冒烟测试到 M4 拍照审计与 M5 插件回归的完整流程。所有私有固件、NOR 切片、运行日志与导出报告均保留在 Git 忽略目录 `.local/` 中。

## 1. 环境准备与输入校验

1. 参考 `config/local.example.json` 创建 `.local/config.json`，填入本机固件与 128 MiB NOR 备份路径；固定指纹与分区定义位于 `config/firmware-c103.json`。
2. 校验本地输入并只读切分 `loader` 与 `snor_user`（首次执行一次即可）：

```powershell
python tools/verify_inputs.py --config .local/config.json --extract-nor
```

3. 在 WSL 中离线构建 QEMU 10.2.4（构建不依赖相机数据，禁止联网下载；如缺少 `subprojects` 缓存可追加 `--subprojects <path>`）：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --jobs 12
```

构建通过版本与机型自检后，会将 `qemu-system-aarch64`、`qemu-img` 与 `libinsn.so` 输出至 `.local/build/`。

## 2. 一键启动与本地 WebUI 交互

### 2.1 Windows 一键入口 `z502.ps1`

根目录的 `z502.ps1` 把常用 WSL 命令包成单行动作，路径全部由 `$PSScriptRoot` 与 `wslpath` 推导，不写死主机路径。

```powershell
.\z502.ps1 build       # WSL 离线构建 QEMU（tools/build.py，默认 -Jobs 12）
.\z502.ps1 webui       # QEMU + WebUI 一键：自动带 --lens --battery-standin --dx-pattern colorbars --qmp-socket /tmp/z502.sock
.\z502.ps1 run         # 仅 QEMU，自动带同样的交互标志
.\z502.ps1 verify      # check_project + audit_release_readiness --strict + tools/m7_evidence.py
.\z502.ps1 movie       # M7 stock 录影整机探针（tests/m7_movie_live.py --contact --stock-menu）+ m7_evidence
.\z502.ps1 smoke       # tools/run_smoke_suite.py --wsl-quick
.\z502.ps1 dashboard   # tools/dashboard.py
.\z502.ps1 evidence    # 只跑 tools/m7_evidence.py
.\z502.ps1 help
```

- `webui` / `run` 自动追加 `--lens --battery-standin --dx-pattern colorbars --qmp-socket /tmp/z502.sock`，并在 `.local/seeds/nand.img` 存在且未显式指定 `-NandSeed` 时补 `--nand-seed`；启动前会清掉残留的 `/tmp/z502.sock`。
- 常用开关：`-Port`（WebUI 端口，默认 8765）、`-Mode`、`-ZPlugin <path>`、`-Qemu <path>`、`-NandSeed <path>`、`-RecordSeconds` / `-StopSeconds`（movie）、`-KeepSession`、`-DryRun`。动作后的剩余参数原样透传给下层命令。

### 2.2 `tools/launch_z502.py` 启动与参数

`tools/launch_z502.py` 统一编排 QEMU 启动参数、只读 NAND 种子拷贝、稀疏虚拟 SD 卡、DX Bayer 传感器帧与本地 WebUI（默认仅监听 `127.0.0.1`）。

```powershell
# 先用 --dry-run 检查完整启动计划（JSON），不实际拉起 QEMU
python tools/launch_z502.py --config .local/config.json --lens --battery-standin --dx-pattern colorbars --webui --dry-run

# 在 WSL 中实机启动并自动联动 WebUI（默认本机端口 127.0.0.1:8765）
wsl.exe --exec python3 tools/launch_z502.py --config .local/config.json --lens --battery-standin --dx-pattern colorbars --sd-size-gb 4 --qmp-socket /tmp/z502.sock --webui --webui-port 8765

# 指定模式拨盘档位与 .zplugin 离线补丁一键启动（--mode 亦支持 0..4095 原生 ADC 数值）
wsl.exe --exec python3 tools/launch_z502.py --config .local/config.json --lens --battery-standin --mode M --zplugin .local/plugin.zplugin.json --dx-pattern colorbars --qmp-socket /tmp/z502.sock --webui
```

> **交互与按键必选参数提醒**：
> - **`--dx-pattern colorbars`（启用 `z9-capture=on`）与 `--battery-standin`**：实机交互调试时务必带上。未启用 `z9-capture=on` 时固件会停在初始化等待帧，导致 WebUI Camera Controls 按键无响应；未启用 `--battery-standin` 时可能触发低电关机。
> - **WSL 下 QMP 套接字路径**：请通过 `--qmp-socket /tmp/z502.sock` 将 Unix Socket 放在 Linux 原生文件系统（`/tmp`），避免放在 `/mnt/<drive>/` 上引发连接异常。

常用可选参数：

- `--mode <P|S|A|M|U1|U2|U3|SCN|AUTO>`：设置启动时的 9 档模式拨盘预设（不区分大小写）或 `0..4095` 原生 12-bit ADC 数值，自动映射至 `mcu-mode-adc=<val>`。
- `--zplugin <path>`：传入 `.zplugin.json` 或 v6 `.zplugin` 包，离线合成临时补丁 EG 镜像至当次运行目录（不改动原版种子；与 `--eg-override` 互斥）。
- `--eg-override <path>`：挂载外部 C1.03 EG 补丁镜像（启动前自动调用 `tools/eg_patch_check.py` 核验）。
- `--sd-image <path>` / `--no-sd`：挂载已有 FAT32/qcow2 卡镜像，或禁用 SD 卡。
- `--no-nand` / `--nand-seed <path>`：禁用 NAND 或指定只读种子镜像（每次运行复制到 `.local/runs/`，不改动原种子）。

如需单独启动或离线预览控制面板，可直接运行 `tools/webui.py`（实机联调时须与 QEMU 处于同一宿主机/WSL 文件系统）：

```powershell
# 离线演示模式（无需 QEMU）
python tools/webui.py --dry-run --port 8765

# 连接到运行中的 QEMU QMP 套接字
wsl.exe --exec python3 tools/webui.py --qmp-socket .local/qmp.sock --sd-image .local/sd.img --port 8765
```

`z502_webui` 内置 9 档模式拨盘控件（`P`/`S`/`A`/`M`/`U1`/`U2`/`U3`/`SCN`/`AUTO`），点击按钮发送 `POST /api/mode`（支持 `{"mode": "M"}` 或 `{"adc": 1531}`，`0..4095`），界面通过 `GET /api/status` 返回的 `dial_mode` 与 `mode_adc` 字段同步当前档位状态。

### 2.3 WebUI 生命周期控制与临时会话

WebUI 顶栏的 **Pause** / **Resume** / **Restart** 按钮分别调用 `POST /api/vm/pause`、`POST /api/vm/resume`、`POST /api/vm/restart`。Pause / Resume 发送 QMP `stop` / `cont`；`--webui` 托管启动时 Restart 由 `tools/launch_z502.py` 的托管会话结束进程并按原计划重新拉起 QEMU（同时刷新一次性 NAND 副本），单独用 `tools/webui.py` 连接时退回 QMP `system_reset`，若 QEMU 因 `-no-reboot` 退出则返回 `warning`。`GET /api/status` 的 `can_restart_process` 字段表示是否支持进程级重启。LCD 面板右上角的 **Download PNG** 链接（`GET /api/frame/download`，等价 `GET /api/frame?download=1`）直接下载当前 720×480 帧，文件名 `z502-lcd-<timestamp>.png`。

`tools/launch_z502.py` 的每次自动启动使用独立临时会话目录（`.local/runs/launch-<YYYYMMDD-HHMMSS>-<8hex>`），在其中创建临时稀疏 SD 卡与 NAND 副本；按 Ctrl+C、收到 SIGTERM/SIGBREAK 或异常退出时按进程组回收后台 QEMU，并删除临时卡与自动会话目录（`--keep-session` 可保留）。`z502_webui` 的 `Camera` 自持 `TemporaryDirectory` 存放 `screendump` 的 `frame.ppm`，在 `server_close()` 时回收。

### 2.4 M7 整机录影与 Open Gate 诊断

- stock 4K 29.97p 10-bit H.265 录停双轨验收：WSL 运行 `python3 -B tests/m7_movie_live.py --contact --stock-menu`，再用 `python3 tools/m7_evidence.py` 复核（至少 150 帧、5 秒，`nb_streams=2` 的 `hvc1` + `soun` 双轨，`ffmpeg -v error -xerror` 全轨解码）。证据见 [M7-movie-h265.md](evidence/M7-movie-h265.md)。
- Open Gate `3840×2560` 的 `video_main` 拒收点归因：并非 QEMU `video-main-output` 模型过严，而是 V11 / V12 `WL.PATCH` 未同步上游 `engine1542` 缩放器高度（`0x15423330` 等仍是 2160）。证据见 [M7-opengate-diag.md](evidence/M7-opengate-diag.md)。

## 3. 看板与全量测试

唯一进度数据源为 `project/roadmap.json`，通过 `tools/dashboard.py` 查看或更新状态，并由 `tools/check_project.py` 与 `tools/run_smoke_suite.py` 执行守卫与回归：

```powershell
# 终端查看 M0–M6 进度条 / 启动本地 Web 看板（默认 127.0.0.1:8770）/ 更新任务状态
python tools/dashboard.py
python tools/dashboard.py --serve --port 8770
python tools/dashboard.py set M6-3b done

# 项目完整性自检（Schema + 防泄密守卫 + 主机单元测试）
python tools/check_project.py

# 查看并执行冒烟测试套件（报告写入 .local/reports/）
python tools/run_smoke_suite.py --list
python tools/run_smoke_suite.py --host-only
python tools/run_smoke_suite.py --wsl-quick
python tools/run_smoke_suite.py --wsl-full
python tools/run_smoke_suite.py --tag m4
```

`tools/run_smoke_suite.py --wsl-full` 现含 15 个 WSL 套件（6 个 `--wsl-quick` 快速套件 + 9 个全量集成套件，覆盖 `tests/mode_dial_z502.py` 9 档模式拨盘与 ADC 契约、`tests/shutdown_z502.py` Sensor-IF 快照只读守卫与 PC5 关机回归及 `tests/m5_hud_z502.py` 实时拍摄 HUD 与 `--eg-override` 预检），并支持 `--tag` 过滤（可重复指定，如 `--tag m4`、`--tag m5`，或单独运行 `wsl.exe --exec python3 tests/shutdown_z502.py`）；全套 WSL 回归基线见 `docs/evidence/M2-3d-wsl-regression-baseline.md`。

### 3.1 Worktree 只读审计与安全清理

并行分支与多 worktree 协作后，可使用严格只读的 `tools/worktree_audit.py` 盘点各非主 worktree 的工作区干净度与合并状态（自动保护主仓、未提交变更、未合并分支、Git 锁定项及 `--keep-pattern` 匹配项），支持 `--json-out` 与 `--md-out` 同时输出 JSON/Markdown 审计报告，并经 `--emit-ps1` 生成仅含 `safe_to_prune` 条目（不带 `--force`）的 PowerShell 清理脚本，人工复核后手动执行：

```powershell
# 只读审计并导出 JSON/Markdown 报告与待复核清理脚本（绝不自动删除）
python tools/worktree_audit.py --base-ref main --keep-pattern "*wip*" --json-out .local/reports/worktree-audit.json --md-out .local/reports/worktree-audit.md --emit-ps1 .local/reports/prune-worktrees.ps1
```

## 4. M4 拍图与虚拟 SD 导出审计

### 4.1 生成与校验 DX Bayer 测试帧

使用 `tools/make_dx_bayer.py` 生成 5600×3728 14-bit RGGB 合成帧（支持 `bars` / `checkerboard` / `--image` 导入及 32-bit `--frame-id` 水印）：

```powershell
python tools/make_dx_bayer.py --output .local/dx_bars.raw --pattern bars --nz9raw1 --frame-id 1
python tools/make_dx_bayer.py --verify .local/dx_bars.raw
```

### 4.2 端到端拍图编排（`jpg3` / `nef3` / `combo3x3`）

`tools/m4_capture_runner.py` 通过 QMP 驱动半按/全按快门、检查拍后 HUD 恢复并自动串联导出与媒体审计：

```powershell
# 主机离线演练（内置 Mock QMP 与合成 FAT32 卡，无需 QEMU）
python tools/m4_capture_runner.py --scenario combo3x3 --dry-run --json-out .local/reports/m4-dryrun.json

# 连接实机 QEMU（停机前先完成拍摄，再对 SD 镜像审计）
wsl.exe --exec python3 tools/m4_capture_runner.py --scenario nef3 --qmp-socket .local/qmp.sock --sd-image .local/sd.img --json-out .local/reports/m4-nef3.json
```

### 4.3 停机后导出与媒体结构/像素审计

确保 QEMU 已完全退出后再读取虚拟 SD 卡，避免脏缓存：

```powershell
# 仅列出 DCIM 下的 DSC_*.JPG / DSC_*.NEF 与哈希
python tools/sd_export.py .local/sd.img --list

# 导出到新目录并生成 manifest.json
python tools/sd_export.py .local/sd.img --output .local/exports/run1

# 审计 JPG/NEF 容器、5600x3728 几何与像素非退化
python tools/audit_media_c103.py .local/exports/run1 --min-jpg 3 --min-nef 3 --nef-decoder auto --json-out .local/reports/m4-audit.json
```

## 5. M5 插件回归测试床工作流

### 5.1 补丁离线合成与 EG 镜像核验

先用 `tools/zplugin_to_patchmap.py` 将 `.zplugin.json` 或 v6 `.zplugin` 包转换为标准补丁映射（二进制 v6 包需传入只读 `--base`），再由 `tools/apply_patch_map.py` 基于只读原版镜像合成（绝不覆盖源文件），并用 `tools/eg_patch_check.py` 核验体积与指纹状态：

```powershell
python tools/zplugin_to_patchmap.py --input .local/plugin.zplugin --base .local/eg_stock.bin --output .local/patch_map.json --summary
python tools/apply_patch_map.py --base .local/eg_stock.bin --patch-map .local/patch_map.json --output .local/eg_patched.bin --check-eg-config config/firmware-c103.json --json-out .local/reports/patch-apply.json
python tools/eg_patch_check.py --eg-patch .local/eg_patched.bin
```

### 5.2 HUD 差异审计、实时回归与预拍门控

1. `tools/m5_hud_audit.py` 校验原版与补丁（如 v18 HUD）在 720×480 截图上的电池/HUD ROI 差异、四视图区分度并排除 Err 屏哈希：

```powershell
python tools/m5_hud_audit.py --stock .local/hud_stock.ppm --patched .local/hud_patched.ppm --modes-json .local/hud_modes.json --json-out .local/reports/m5-hud.json
```

2. `tools/m5_plugin_audit.py` 校验预拍组合场景（`1+1`、`3+1`、`15+3`、`cancel`、`early-full`、`wrap`）的连号连续性与唯一哈希，支持 `--json-out` 与 `--md-out` 输出结构化 JSON/Markdown 审计报告（含 `VERDICT: PASS/FAIL`）：

```powershell
python tools/m5_plugin_audit.py --input .local/sd.img --scenario 3+1 --json-out .local/reports/m5-precap.json --md-out .local/reports/m5-precap.md
```

3. `tools/m5_regression_runner.py` 汇总全部 M5 门控并产出带 `VERDICT: PASS/FAIL` 的 JSON 与 Markdown 报告；支持 `--zplugin` 配合只读 `--base-eg` 自动完成离线合成与门控：

```powershell
# 全链路离线自检
python tools/m5_regression_runner.py --dry-run --json-out .local/reports/m5-gate.json --md-out .local/reports/m5-gate.md

# 按实测清单或 --zplugin 离线合成执行发布门控
python tools/m5_regression_runner.py --manifest .local/m5_manifest.json --json-out .local/reports/m5-gate.json --md-out .local/reports/m5-gate.md
python tools/m5_regression_runner.py --manifest .local/m5_manifest.json --zplugin .local/plugin.zplugin --base-eg .local/eg_stock.bin --out-dir .local/runs/m5-patch --json-out .local/reports/m5-gate.json --md-out .local/reports/m5-gate.md
```

4. `tests/m5_v18_hud_live.py` 在 WSL 中分别冷启动原版与补丁 EG（支持 `--zplugin` 或 `--overlay-eg` 二选一），抓取四路 `DISP` 视图并校验电池 ROI 差异、零未建模/停机错误及无 Err 屏（证据保存在 `.local/m5-3g/`）：

```powershell
wsl.exe --exec python3 tests/m5_v18_hud_live.py --zplugin .local/plugin.zplugin --nand-seed .local/m0-6/nand_prov.img
```

## 6. 安全与防泄密纪律（8 条红线）

1. **严禁续写 C1.02 单文件代码**：新外设按模块化头文件拆分，保持板级入口精简。
2. **严禁手写伪 MCU 协议**：必须以 `-smp 4,maxcpus=5` 挂载真实 STM32F4 MCU 联仿，禁用 `mcu-peer` 类伪应答机。
3. **严禁使用 `guest_writes` 或静默伪寄存器**：未知 MMIO 默认停机并打印 PC，严禁靠伪补丁冒充验收。
4. **优先 TCG 插件排障**：日志与追踪使用 `z63log` 类轻量插件，避免重型 GDB 断点海。
5. **严禁主仓与隔离树长期割裂**：在分支/worktree 开发并通过 `tools/check_project.py` 后再合入 `main`。
6. **严禁提交私有数据与二进制**：固件、NOR、卡镜像、密钥、日志与报告全部留在 `.local/`，绝不入库。
7. **严禁多头维护进度数字**：唯一进度源为 `project/roadmap.json`，统一通过 `tools/dashboard.py set` 更新。
8. **严禁跨阶段硬冲且绝不操作真机**：严格按 `M0 → M6` 满足 DoD 推进；本仓库仅用于离线与 QEMU 仿真，绝不刷写真机、不写 NOR/NAND、不探测未知私有协议。
