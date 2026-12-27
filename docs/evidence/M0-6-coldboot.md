# M0-6 C1.03 四核冷启动 + z63log 移植

- 工单：`workpacks/M0-6-deepseek.md`（M0-6）
- 等级：diagnostic_only（本地 fixture）· 2026-12-23
- 状态：主线达成。余 M1-1 两个运行期项未做。

## 1. 改动/新增文件

- `qemu/z502.patch`（修改，+53/-1）：C1.03 TOP 配置字扩展（4 hunk，nikon-z502-c103 only）。
- `tools/nand_provision_c103.py`（新增）：C1.03 版 NAND 灌装（固件自己的 store write）。
- `tools/z63log-c103.c`（新增）：z63log 的 C1.03 hook 化版本。
- `.local/m0-6/*`：probe_official.py / sample.py / nand_provision_c103.py（工作副本）/ z63log-c103.c（副本）/ 日志（不入 Git）。

## 2. 核心结论（≤15 行）

- 首个未建模停机 TOP 0xd150260 @0x411510fc 已修：C1.03 TOP 初始化循环（0x41151030..0x4115113c）14 字 RMW，z63 名单缺 0x158/0x15c/0x160 且 0x260 被 zf 闸门挡。
- 修后 15s 无 unmodeled。CPU0-2 = 0x40189a94 idle；CPU3 = 0x82013d4（WorkSRAM service page 的 wfe 循环，等 [0xd151404] bit0）；CPU4 M4 活。
- C1.03 STSQNAND=0x40d6d424；断点 0x40d6d434（`bl 0x41152fcc` 之后）。read=0x411530ac，write=0x411531f8。
- nand_provision_c103.py 用固件自身 write：w0=0,w1=13369,x2=0xa07800000 → 返回 0（1.7s）；NAND 中 0x16b000 出现 NISI，5/1024 blocks 有数据。
- 灌装后 CPU3 PC = 0xffff0000080184cc（Linux kernel），串口（debug li）156 行：`Booting Linux on physical CPU 0x3` → Linux 4.14.313 → BusyBox；0 unmodeled。
- stock li 的 console 为 disabled（serial 0 字节）；z63 的 li_debug_console.py 原样可用于 C1.03 li（dtb 3845→3813）。
- z63log 移植：log=0x40c06cfc、syslog=0x4017eb74、mcu=0x08021448（error 未定位）。15s 捕获 11097 行（76 log / 11018 mcu / 0 syslog）。

## 3. 过程与证据

### 3.1 TOP config（首个未建模停机）

- 修前：`Z63 TOP unmodeled read addr=0x00d150260 size=4 pc=0x0411510fc -- stopping`。
- 0x411510fc 是 `ldr w9,[x8,#0x24]`，x8=0xd15023c → 0xd150260。该循环（0x41151030..0x4115113c）对 14 个 32-bit 字做 RMW：
  {0x158,0x15c,0x160,0x188,0x208,0x20c,0x210,0x214,0x21c,0x220,0x224,0x23c,0x248,0x260}。
- 修法：`z63_top_is_config(Object *obj, hwaddr addr)` 对 nikon-z502-c103 追加 0x158/0x15c/0x160/0x260；read/write 的 `addr >= 0x250 && !nikon-zf` 闸门对 z502 放行。
- `tools/build.py --subprojects <SUBPROJECTS_DIR> --jobs 4` 重新构建通过（`.local/build/qemu-system-aarch64` 18:20）。

### 3.2 C1.03 NAND 灌装（关键地址）

- STSQNAND 任务函数 0x40d6d424：`bl 0x411533b0; mov w0,#1; bl 0x41152fcc; ... ldr w0,[0xa03585020]; bl 0x40c9d664; mov w0,#8; bl 0x4114fcb8; ...`
- 断点 0x40d6d434 = `bl 0x41152fcc` 返回后（store mount 完成），与 z63 的 0x40d71324/0x41189f78 同构。
- read 函数 0x411530ac：Linux 装载器 0x40c9d664 在 0x40c9d6ac 调它 `w0=0,w1=1,x2=0xa07800000`（还有 0x40c9d75c/780/7a0 用结构体字段）。
- write 函数 0x411531f8：`w0=unit, w1=units, x2=src`；内部循环 0x41153f68。
- 误试记录：0x41153194 形似 read/write 但无 source 指针（调的 0x41153e3c），调用返回 0 而 NAND 未变（仍是全 ff）→ 判不是 write；改 0x411531f8 后成功。
- 灌装实测：`stopped in STSQNAND (p01.01); li at 0xa07800000 intact`；`store_write 0x411531f8(0, 13369, 0xa07800000) = 0 after 1.7 s`；nand_prov.img 中 `NISI` 首次出现于 0x16b000；boot 日志 `NAND image ...: 5 of 1024 blocks hold data`。
- 灌装后 boot：CPU3 PC 从 0x82013d4 变为 0xffff0000080184cc（kernel text）。
- stock li 的 console 被 DTB 标 disabled → serial 0 字节；`li_debug_console.py` 原样跑 C1.03 li 成功（dtb_bytes 3845→3813，输出 li_debug sha256 2e4e4e…）；用其另灌 `nand_debug.img`。
- 串口日志（`linux_serial_debug.log`，156 行）：`[0.000000] Booting Linux on physical CPU 0x3`、`Linux version 4.14.313-ts-aarch64 ... #1 SMP PREEMPT Thu Jul 17 13:34:08 JST 2025` → … → `BusyBox v1.34.1 ... built-in shell (ash)` → `#`。
- 全程 unmodeled 0。Linux 起来后见 `Z63_SIO: instance 5 has TX words and no peer to clock them`（pc=0xffff00000045a15c）→ 待 M2 处理。

### 3.3 z63log → C1.03 移植

- log：0x40c06cfc（与 z63 0x40c06924 同型）；C1.03 symbol TRACE_EVENT 0x41023480 tail branch → 0x40c06cfc（x0=0x0a0402af40，w1=code，w2..w4；门控 0x0a0402af38）。
- syslog：0x4017eb74（z63 0x401842f8 的 32B chunk 命中 0x4017ee0c/0x4017eeb0）。健康启动 0 次调用（同 z63）。
- mcu：0x08021448（z63 0x080214c0 的 16B 前缀逐字节相同，函数体同型）。
- error：z63 0x40eb1414 在 C1.03 未定位（32B chunk / mnemonic 串无命中）。
- 插件：`tools/z63log-c103.c` → `.local/m0-6/libz63log-c103.so`；15s：11097 行（76 log / 11018 mcu / 0 syslog）。

## 4. 复现命令与真实输出

- `python tools/check_project.py` → `check_project: PASS`
- 构建：`wsl -d Ubuntu -- bash .local/m0-6/build_official3.sh` 等价：`python3 tools/build.py --subprojects <SUBPROJECTS_DIR> --jobs 4`
- 灌装：`wsl -d Ubuntu -- bash .local/m0-6/run_nandprov2.sh` → `store_write 0x411531f8(0, 13369, 0xa07800000) = 0 after 1.7 s`
- 调试串口：`wsl -d Ubuntu -- bash .local/m0-6/run_debugli_boot.sh` → `linux_serial_debug.log` 156 行，`Booting Linux on physical CPU 0x3` … BusyBox。
- 插件：`wsl -d Ubuntu -- bash .local/m0-6/run_plugin.sh` → `wc -l z63log-c103.out` = 11097。

## 5. 未完 / 下一步

- M1-1 运行期 2 项未动：capture-sync 2 条 MCU pin（F4/D7 vs G8）；EG SIO 实例号 mcu-spi-peer 1:0。
- z63log 的 camera-error hook 未定位；LI 侧 log 函数未单独定位；`Z63_SIO instance 5` 待 M2。

## 6. Round 3 追加（M1-1 运行期 2 项）

- `mcu-spi-peer=1:0`：`Z63_MCU_LINK: SPI1 <-> serial instance 0` → both up → 4 条 EXPEED→MCU 帧 sum ok；对照 1:1 = 0 帧 → 确认 serial 0。
- capture-sync：candidate A 的 PF4 跳变 8 次；G8 0 次 → 支持 `F4=a3:12`；EXTI dump imr=0x220c9 → PD7 line7 已武装（port D）→ 支持 `D7=a3:7`。详见 `docs/evidence/M1-1b-runtime-wires.md`。
- 仍未双向握手（0 条 MCU→EXPEED 帧）；见该文件。
