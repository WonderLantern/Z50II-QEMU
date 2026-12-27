# M0-6 DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M0-6-deepseek.md`（M0-6：C1.03 EG+Loader+SNOR_USER+NAND/Linux 四核冷启动 + z63log 移植）
- 等级：diagnostic_only · 2026-12-23
- 状态：完成。Round 3 已补 M1-1 运行期 2 项（见 docs/evidence/M1-1b-runtime-wires.md）。

## 1. 新增/修改文件
- `qemu/z502.patch`（修改 +53/-1：C1.03 TOP config-word 扩展）
- `tools/nand_provision_c103.py`（新增：C1.03 NAND 灌装）
- `tools/z63log-c103.c`（新增：C1.03 z63log 插件源）
- `docs/evidence/M0-6-coldboot.md`（新增，证据报告）
- `.local/m0-6/*`（脚本/日志，不入 Git）

## 2. 核心结论（≤15 行）
- TOP config 未建模停机 0xd150260@0x411510fc 已修（z502 专有 0x158/15c/160/260 放行）；15s 无 unmodeled。
- C1.03 STSQNAND=0x40d6d424，断点 0x40d6d434（bl 0x41152fcc 后）；read=0x411530ac；write=0x411531f8。
- `nand_provision_c103.py` 用固件 write 成功：w0=0,w1=13369,x2=0xa07800000 → 返回 0；NAND 0x16b000 出现 NISI。
- 灌装后 CPU3 PC=0xffff0000080184cc（Linux）；debug li 串口 156 行到 BusyBox shell；unmodeled 0。
- z63log 移植：log=0x40c06cfc、syslog=0x4017eb74、mcu=0x08021448；15s 11097 行（76 log / 11018 mcu / 0 syslog）。
- 未做：M1-1 运行期 2 项、camera-error hook、LI 侧 log 地址。

## 3. 本地验证命令及真实输出
- `python tools/check_project.py` → check_project: PASS
- `wsl -d Ubuntu -- bash .local/m0-6/run_nandprov2.sh` → store_write 0x411531f8(0, 13369, 0xa07800000) = 0 after 1.7 s
- `wsl -d Ubuntu -- bash .local/m0-6/run_debugli_boot.sh` → linux_serial_debug.log 156 行：Booting Linux on physical CPU 0x3 ... BusyBox v1.34.1
- `wsl -d Ubuntu -- bash .local/m0-6/run_plugin.sh` → 11097 lines

## 4. 剩余风险与建议下一步
- 做 M1-1 运行期闭环：capture-sync 2 MCU pin 与 mcu-spi-peer 实例号。
- M2 前处理 Z63_SIO instance 5 的 TX 无 peer 警告（pc=0xffff00000045a15c）。

## 5. Round 3 补（M1-1 运行期）
- `mcu-spi-peer=1:0`：SPI1↔serial 0 both up → 4 条 EXPEED→MCU 帧 sum ok；1:1 = 0 帧 → 确认 1:0。
- capture-sync：PF4 跳变 8 次（G8 0）→ 支持 F4=a3:12；EXTI imr bit7=PD7（port D）→ 支持 D7=a3:7。
- 仍只有 EXPEED→MCU 4 帧、无 MCU→EXPEED 回复（双向握手未闭合，勿作 DoD 验收）。
