<p align="right"><a href="REUSE-MAP.en.md">English</a> | <b>简体中文</b></p>

# 跨仓复用图谱（Z50II C1.03 QEMU）

> 核心原则：**凡是同代 EXPEED 7 参考仓已经验证跑通的通用外设、构建器、TCG 插件与 WebUI，优先直接移植并标注上游来源与许可证（GPL-2.0-or-later），只把精力集中在 Z50II C1.03 的机型差异点。**

---

## 1. 本地参考仓定位

| 参考仓（相对本目录） | QEMU 版本 | 机型 / 存储 | 对 Z50II C1.03 的核心价值 |
| :--- | :--- | :--- | :--- |
| `../qemu-10.2.4` | `10.2.4` (`3e0bcba1ca7d`) | 上游官方源 | 离线构建基线，免重复下载 |
| `../zf-qemu` | `10.2.4` | Zf C3.01 / **SD + microSD (FAT32)** (`e673d38`, 2026-11-02) | **主参考底座**：45 行板级子类化、SD `0x17820000/0x17828200`、电池替身、离线 `build.py`、Python 启动器与 WebUI（注意：早于 `z63-qemu` 11/29 补丁，需补合 0058–0061） |
| `../z63-qemu` | `10.2.4` | Z6III C2.00 / CFexpress + 空 SD (`2587125`, **2026-11-29 已同步**) | 61 个功能补丁（**含新增 0058–0061：MCU 50 MHz/TIM10/M4 局部复位、拍照准入竞态、拍后取景恢复、GFX op2 正向渲染与第 5 DISP 哨兵**）、STM32F4 真 MCU、`z63log`/`z63watch`/`z63ftrace`、`nand_provision.py` |
| `../z8-qemu` (`RdWing/z8-qemu`) | `11.1.1` | Z8 C3.11 / CFexpress (`d50b07d`, **2026-11-08 已同步**) | 功能型 HE/HE★ NEF 拍图与审计脚本、`0x17a00000/0x17a00044` EXS 卡检测追踪、`0x0d151404` syscon 信号量回归、`tools/nav_sequence.py` 可配置菜单按键序列 |
| `YCX81/z8-qemu`（远端跟踪） | `11.1.1` | Z8 纯硬件仿真（`93e3673`, **2026-12-21 活跃更新**） | QMP/QTest/GDB Socket 缓冲、时钟/寄存器轮询合并、`--extra-cflags`、Linux C11 构建修复与 `z8-sd-empty-fixture` |
| `../zr-qemu` | `10.2.4` | ZR / CFexpress (`a188b37` / `shared441`, 2026-10-23) | `rom_base=0x40160000` 同构采集链、Wave5 编码与 `make_cmos.py` |
| `../z502-c102-qemu/plugins/z502-precapture-c103` | — | **Z50II C1.03 实机** | 完整 128 MiB 真机 NOR 备份、C1.03 权威符号表 `symbols/z50ii-c103.json`、实机验收通过的 V1.1 预拍+电量插件 |
| `../z502-c102-qemu` | `10.2.4` | Z50II C1.02（历史归档） | **仅复用硬件地址笔记与测试思路，严禁整块拷贝单文件 C 代码** |

---

## 2. 按子系统拆分的精确复用清单

### 2.1 构建系统与板级架构（M0）
- **复用源**：`../zf-qemu/tools/build.py`、`../zf-qemu/qemu/hw/arm/nikon-zf.c`、`../zf-qemu/qemu/hw/arm/Kconfig`、`meson.build`。
- **移植策略**：
  - 维持 `qemu/hw/arm/` 下的独立源码目录，通过 `tools/build.py --source ../qemu-10.2.4` 离线装配并编译 `qemu-system-aarch64` 与 `qemu-img` 到 `.local/build/`。
  - `nikon-z502-c103.c` 效仿 `nikon-zf.c`（仅 45 行），以 `nikon-z63` 公共 EXPEED 7 底座为父类，只覆写 Z50II 特有属性（`image-in-dram=false`、`mcu-peer=false`、Z50II `mcu-wires` 等）。

### 2.2 闪存（NOR / SNOR_USER / NAND）与 Linux CPU3（M0）
- **复用源**：
  - `../zf-qemu/qemu/hw/arm/nikon-z63-nor.h`、`nikon-z63-nand.h`
  - `../z63-qemu/z63-tools/nand_provision.py`、`li_debug_console.py`
- **Z50II C1.03 已核实分区（来自 128 MiB 真机 `nor-full-before.bin`）**：
  - `0x00000000 .. 0x00160000`（`1,441,792` B）：完整 `loader`（SHA-256 `f44b1382...`）
  - `0x00160000 .. 0x04daf975`（`80,017,781` B）：完整 `eg2295_0103d0.bi`（SHA-256 `824b1cfb...`，逐字节匹配）
  - `0x05980000 .. 0x08000000`（`0x2680000` = `40,370,176` B）：完整真机 `SNOR_USER`（含 `AFadjustkohatsu`、`SHUTTER`、双 bank 校准表与设置区）
- **工具支持**：`tools/verify_inputs.py --extract-nor` 自动校验并只读切分到 `.local/inputs/`。

### 2.3 调试与可观测性插件（M0，替代 GDB 断点海）
- **复用源**：`../z63-qemu/z63-tools/plugins/z63log.c`、`z63watch.c`、`z63ftrace.c`、`build.sh`。
- **C1.03 适配点**：在 C1.03 `eg2295_0103d0.bi`、`li2295_0103d0.bi`、`ex2295_010300.bi` 中定位对应原厂日志打印入口并配置插件参数，实现零停顿追踪。

### 2.4 真实机身 MCU 联仿（M1）
- **复用源**：`../zf-qemu/qemu/hw/arm/nikon-z63-stm32.h`、`nikon-z63-mcu.h`、`nikon-z63-mcukeys.h`、`nikon-zf-matrix.h`、`nikon-zf-gpio-input.h`、`nikon-z63-imu.h`、`nikon-zf-clock.h`，**并同步合入 `../z63-qemu/patches/0058-Z-6III-body-MCU-50MHz-tim10-and-local-reset.patch`**（STM32F4 改为 50 MHz、1 ms TIM10 节流、`SYSRESETREQ` 局部复位隔离，防止 M4 复位带崩整机 EXPEED）。
- **已验证同构点**：C1.03 `ex2295_010300.bi` 与 Z6III `ex2010_0200a0.bi` 向量表入口完全同构（STM32F4 Cortex-M4，`SP=0x20000c08`、`Reset=0x080002b5`）。
- **需核对的 Z50II 差异点**：
  1. EX↔EG 握手引脚映射（参照 `nikon-zf.c` 的 `mcu-wires` 字符串，反汇编核对 `ex2295_010300.bi` 的 SPI DMA 与 GPIO/EXTI 绑定）；
  2. Z50II 机身按键/拨盘/模式盘（无 Zf 复古拨盘，有 Z50II 专属 Picture Control 键、照片/视频拨杆、模式盘）的 I2C/矩阵扫描表；
  3. Z50II 快门两段触点（C1.02 已验证 EXPEED 侧 `0x0d15100c` bit4/bit5，pin35/36）。

### 2.5 显示、图形、眼传感器与触控（M2）
- **复用源**：`../zf-qemu/qemu/hw/arm/nikon-z63-gfx.h`、`nikon-z63-display.h`、`nikon-z63-scanout.h`、`nikon-z63-touch.h`、`nikon-zf-display3e.h`、`nikon-zf-eye.h`、`nikon-zf-eye-i2c.h`、`nikon-z63-noc.h`（含跨 NoC 窗口补丁），**并合入 `../z63-qemu/patches/0061-Z-6III-render-GFX-op-2-upright-and-disp5-sentinel.patch`**（补齐 FIFO B op 2 正向图层重采样与第 5 个 DISP 关闭哨兵）。
- **需核对的 Z50II 差异点**：Z50II 背屏 LCD 与 EVF 分辨率/stride、无顶屏（无需 `toplcd`）。

### 2.6 单槽 SD 存储（M3）
- **复用源**：`../zf-qemu/qemu/hw/arm/nikon-zf-sd.h`、`nikon-zf-sd-mode3.h`、`nikon-zf-sdhci-probe.h`、`../zf-qemu/qemu/hw/sd/sd.c`、`sdhci-pci.c`。
- **已验证同构点**：Z50II 照片 SD 控制器基址 **`0x17820000` / `0x17828000` / `0x17828200`** 与 `nikon-zf-sd.h` 中定义的 `ZF_SD_MAIN_BASE` / `ZF_SD_SECOND_FRONT_BASE` / `ZF_SD_SECOND_BASE` **完全一致**。
- **需核对的 Z50II 差异点**：Z50II 为单 SD 槽，核对 C1.03 注册的中断号（对照 Zf 的 `INTID 132/135`）以及 `0x17a00000` / `0x17a00044` EXS 卡检测寄存器行为（可直接参考已同步的 `../z8-qemu` `exs-trace` 实测文档及 C1.02 隔离树 `nikon-z502-exs-sd.h`）。

### 2.7 传感器、合成镜头、HE 编码与 NEF 审计（M3–M4）
- **复用源**：
  - `../zf-qemu/qemu/hw/arm/nikon-z63-sensorif.h`、`nikon-z9-d980.h`、`nikon-z63-tenc.h`、`nikon-z63-tdec.h`、`nikon-z9-jpeg.h`、`nikon-expeed-lossless.h`、`nikon-he-runtime.h`、`nikon-z63-lens.h`
  - **同步合入 `../z63-qemu/patches/0059-Z-6III-still-capture-admission-race.patch` 与 `0060-Z-6III-still-live-view-recovery.patch`**（修复拍照准入竞态与拍后实时取景恢复问题）
  - `../z8-qemu/tools/audit_he_nef.py`、`audit_nef.py`、`make_cmos.py`、`nav_sequence.py`
  - `YCX81/z8-qemu` 近期工具优化思路（QMP/GDB Socket 缓冲、轮询合并、Linux C11 构建兼容）

---

## 3. 上游持续跟进方式

执行 `python tools/sync_upstreams.py --fetch --online` 可随时比对 [config/upstreams.json](../config/upstreams.json) 记录的基线与本地/GitHub 最新提交；确认安全后加 `--pull` 一键 fast-forward 干净的本地参考仓。
- **需核对的 Z50II 差异点**：传感器活动区改为 **DX `5600×3728` 14-bit RGGB**（区别于 Zf/Z6III 的 `6048×4032` 和 Z8 的 `8280×5520`）。

### 2.8 插件回归床与 WebUI（M5–M6）
- **复用源**：
  - `../zf-qemu/qemu/hw/arm/nikon-zf-battery-standin.h`（电池数据替身，对接 C1.03 v18 四模电量百分比 HUD 验证）
  - `../z502-c102-qemu/plugins/z502-precapture-c103/symbols/z50ii-c103.json` 与 `releases/v1.1-combo-c15c30-battv18-20261215/`（真机已验收的 C15/C30 RAW 预拍与电量 HUD 插件，作为黄金回归用例）
  - `../zf-qemu/zf_qemu/`（`gui.html`、`gui_server.py`、`runtime.py`、`qmp.py`、`media.py`、`sd_upload.py`）作为 M6 WebUI 与统一启动器模板。

---

## 3. 禁止复用的内容（黑名单）

- **禁止复用** `z502-c102-qemu/hw/arm/nikon-z502-c102.c` 及其隔离树 14,528 行代码。
- **禁止复用** `z502-c102-qemu/scripts/probe_bootrom.py` 里的 L2 伪 MCU 开关群与 `guest_writes` 注入链。
- **禁止复用** C1.02 早期带空洞的碎片 NOR 拼装脚本（`prepare_nor_fragment.py`）。
