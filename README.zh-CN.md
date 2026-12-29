<p align="right"><a href="README.md">English</a> | <b>简体中文</b></p>

# Nikon Z50II C1.03 QEMU (`z502-c103-qemu`)

独立、模块化、洁净室管理的 **Nikon Z50II（固件 C1.03 / Ver.01.03.d0）** QEMU 10.2.4 仿真工程与插件回归测试床。

本项目基于同代 EXPEED 7 开源参考架构（`zf-qemu` / `z63-qemu` / `z8-qemu`）构建模块化外设补丁，挂载真实 **STM32F4 机身 MCU（`ex2295_010300.bi`，`-smp 4,maxcpus=5`）联仿** 与完整 **128 MiB 真机 NOR 切片（`loader` + `SNOR_USER`）**，**全程零 `guest_writes`、零伪造图像字节**。

## 当前达成状态（核心里程碑 M0–M5 100%）

| 里程碑 | 状态 | 核心能力与实测验收 |
| :--- | :---: | :--- |
| **M0 准备与启动** | ✅ 100% | 固件/NOR 校验切分、QEMU 10.2.4 离线构建（`1997/1997`，`-Werror`）、4×A53 + Linux 4.14.313 BusyBox + NAND + `z63log-c103` 冷启动 |
| **M1 真 MCU 联仿** | ✅ 100% | 真实 `ex2295_010300.bi` 与 EXPEED 双向 256B 帧握手、PF 4×5 按键矩阵、拨盘、9 档模式盘 ADC 与两段快门 |
| **M2 显示与菜单** | ✅ 100% | 双输出 LCD/EVF scanout、眼传感器切换、FT5x 后屏触控、全菜单遍历与 3 次独立冷启动回归 |
| **M3 取景与 SD 卡** | ✅ 100% | DX `5600×3728` 14-bit RGGB 合成取景、合成 Z 卡口镜头、单槽 SDHCI 与原厂菜单格式化 4 GiB FAT32 SD 卡 |
| **M4 JPG 与 HE 拍图** | ✅ 100% | 连续 3 对原厂 MPF JPEG（`5568×3712`）+ 14-bit TicoRAW HE NEF（`5600×3728`）落盘，外部独立像素解码与拍后 Live View 恢复全通（[M4 证据](docs/evidence/M4-final-3jpg-3he-nef.md)） |
| **M5 插件回归床** | ✅ 100% | 原厂 C15（23 张 JPEG）& C30（45 张 JPEG）预拍闭环（[M5-2c](docs/evidence/M5-2c-hsfc-pipeline-pass.md)、[M5-2d](docs/evidence/M5-2d-stock-c30-continuous-pass.md)）；外挂 C1.03 V1.1 合体插件实测 C15 `15+3` 精确落盘 **18 NEF / 0 JPG**、`cancel/early-full/wrap` 零泄漏与 14-bit 独立解码（[M5-3e](docs/evidence/M5-3e-v11-e2e-acceptance.md)）；v18 拍照 LCD/EVF 电量 HUD 实测通过（[M5-3c](docs/evidence/M5-3c-v18-four-mode-hud.md)） |
| **M6 WebUI 与扩展** *(可选)* | ✅ 体验完善 | 交互式 localhost WebUI（3 FPS 推流、暂停/恢复/重启/下载 LCD PNG、独立会话清理、机身按键/触控/眼感应/9 档模式盘、DCIM 导出）与 Windows 一键脚本 [`z502.ps1`](z502.ps1) |
| **M7 4K 10-bit H.265 录像** *(新增)* | ✅ 双轨闭环 | 实证拍照/视频拨杆（`PF4×PF7`）与 Wave5 `INTID 120`；打通原厂 `3840×2160` `30000/1001` 10-bit HEVC + `soun` 48 kHz 双声道音视频双轨 `DSC_*.MOV`（**216 帧 / 7.207 秒**全轨可解、0 故障）与 Open Gate `engine1542` 精确诊断（[M7 证据](docs/evidence/M7-movie-h265.md)、[Open Gate 诊断](docs/evidence/M7-opengate-diag.md)） |

详细进度与更新记录见 [CHANGELOG.md](CHANGELOG.md)、[project/roadmap.json](project/roadmap.json)、[docs/ROADMAP.md](docs/ROADMAP.md) 与离线看板 [dashboard/index.html](dashboard/index.html)。

---

## 快速开始

### 1. 查看项目进度面板（CLI + Web）

```powershell
# 终端查看总进度条与 M0–M6 各阶段进度条
python tools/dashboard.py

# 启动本地可交互 Web 管理面板
python tools/dashboard.py --serve --port 8770

# 或直接打开离线静态面板
start dashboard\index.html
```

### 2. 初始化本地输入（仅需执行一次，产物留在 `.local/`，不入库）

用户需自备本地合法获取的 Nikon Z50II C1.03 原厂固件与本机 128 MiB NOR 备份，运行指纹校验并只读切分 `loader` 与 `SNOR_USER`：

```powershell
python tools/verify_inputs.py --config .local/config.json --extract-nor
```

### 3. WSL 离线构建 QEMU 10.2.4

WSL（Ubuntu）需安装 Python 3.12+（含 venv）、Git、GCC、Make、Meson、Ninja、pkg-config，以及 GLib、zlib、libfdt、pixman、libjpeg、x264、x265 开发包。构建本身无需任何相机固件数据：

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /path/to/subprojects --jobs 12
```

构建器从固定上游提交导出 QEMU `10.2.4`（`3e0bcba1ca7d`）与 `zf-qemu`（`e673d38`）并应用 `qemu/z502-*.patch` 补丁序列，将 `qemu-system-aarch64`、`qemu-img` 和 `libinsn.so` 发布至 `.local/build/`。

### 4. 核心回归与实跑验证

```powershell
# 项目全量静态与离线自检（Windows / WSL 均可）
python tools/check_project.py
python tools/audit_m4_final_patches.py --repo . --strict
python tools/audit_release_readiness.py --repo . --strict

# WSL 实机固件回归（需已就绪 .local/build 与 .local/inputs）
wsl.exe --exec python3 tests/smoke_z502.py --count
wsl.exe --exec python3 tests/m4_he_still.py --sd-seed <clean-4g-card.img> --nand-seed <nand.img>
wsl.exe --exec python3 tests/m5_stock_c15_live.py --sd-seed <clean-4g-card.img> --nand-seed <nand.img> --mode both

# V1.1 合体插件 6 场景 RAW-only 预拍实跑（支持 --dry-run）
wsl.exe --exec python3 tests/m5_v11_precapture_live.py --mode C15 --scenario all --eg-patch .local/inputs/eg_v11.bi --sd-seed <clean-4g-card.img> --nand-seed <nand.img> --nef-decoder-exe .local/bin/he_nef_decode_cli --require-nef-pixels

# M7 原厂 4K 29.97p 10-bit H.265 整机录停与证据校验
wsl.exe --exec python3 -B tests/m7_movie_live.py --contact --stock-menu
wsl.exe --exec python3 tools/m7_evidence.py
```

### 5. 启动交互式 WebUI 与 Windows 一键脚本（`z502.ps1`）

```powershell
# 推荐：Windows 一键脚本（自动配置 WSL /tmp QMP socket 与 colorbars）
.\z502.ps1 webui
.\z502.ps1 verify
.\z502.ps1 movie

# 或直接调用 Python 启动器
python tools/webui.py --help
```

---

## 文档导航

| 简体中文 | English | 说明 |
| :--- | :--- | :--- |
| [docs/USER-GUIDE.md](docs/USER-GUIDE.md) | [docs/USER-GUIDE.en.md](docs/USER-GUIDE.en.md) | 完整操作手册：构建、WebUI、M4 拍照审计与 M5 插件回归工作流 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | [docs/ROADMAP.en.md](docs/ROADMAP.en.md) | M0–M6 阶段目标、DoD 验收门槛与风险缓解 |
| [docs/REUSE-MAP.md](docs/REUSE-MAP.md) | [docs/REUSE-MAP.en.md](docs/REUSE-MAP.en.md) | 跨仓复用图谱（`zf-qemu` / `z63-qemu` / `z8-qemu` / `zr-qemu`） |
| [docs/LESSONS-FROM-C102.md](docs/LESSONS-FROM-C102.md) | [docs/LESSONS-FROM-C102.en.md](docs/LESSONS-FROM-C102.en.md) | C1.02 烂尾 8 大教训复盘与 C1.03 防复发守则 |
| [CHANGELOG.md](CHANGELOG.md) | [CHANGELOG.md](CHANGELOG.md) | 版本与里程碑更新日志（含 M7 4K 10-bit H.265 录像闭环） |
| [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md) | [docs/PLUGIN-DEV-STANDARDS.md](docs/PLUGIN-DEV-STANDARDS.md) | 插件开发固化规范：64 KiB NOR 单元门禁、SD 资产分离与同包 QEMU 闭环 |

## 目录结构

| 路径 | 职责 |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | 工程红线（8 条禁令）与标准 Git / DoD 验收规范 |
| [qemu/](qemu/) | 面向 QEMU 10.2.4 的模块化 `nikon-z502-c103` 补丁与板级源码 |
| [tools/](tools/) | 离线构建器、固件/NOR 校验、媒体与 14-bit HE NEF 审计、M5 插件回归工具链、看板与发布审计 |
| [tests/](tests/) | 离线单元测试、WSL 集成测试（M0–M5）、V1.1 六场景实跑器与 WebUI 合同测试 |
| [z502_webui/](z502_webui/) | 本地浏览器交互式相机控制台与 SD 媒体导出服务 |
| [docs/](docs/) | 路线图、复用图谱、C1.02 避坑复盘与全部 M0–M6 实证报告（`docs/evidence/`） |
| [config/](config/) | C1.03 固件固定指纹定义与上游参考仓库基线 |
| [project/roadmap.json](project/roadmap.json) | 项目进度唯一数据源（SSOT） |
| [dashboard/index.html](dashboard/index.html) | 自动生成的离线可视化看板 |
| `.local/` | **Git 忽略目录**：本地固件输入、QEMU 构建产物、SD/NAND 种子与运行日志 |

---

## 致谢与上游参考

本项目参考并致谢以下开源研究与工具项目：

- **QEMU**（`10.2.4`）与 **WonderLantern / `zf-qemu`、`z63-qemu`、`z8-qemu`**（EXPEED 7 模块化板级与外设仿真底座）
- **Nikon Z 系列开源社区**在 EXPEED 7 固件分析、TicoRAW HE 编码/解码与插件架构方面的公开研究

## 许可证与免责声明

- 本仓库源代码、补丁与脚本遵循 **[GNU General Public License v2.0 or later（GPL-2.0-or-later）](LICENSE)** 开源发布。
- 本仓库**不包含**任何尼康原厂固件、解密镜像、128 MiB NOR 备份、加密密钥、实拍 `.NEF`/`.JPG` 文件或个人隐私路径。
- 本项目为非官方独立研究工程，与尼康公司（Nikon Corporation）无任何隶属、授权或背书关系；"Nikon" 与 "Z50II" 为尼康公司商标。
