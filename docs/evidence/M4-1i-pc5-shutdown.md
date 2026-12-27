# M4-1i / M4-1k · PC5 关机 Sensor-IF 快照偏移与 STM32 RNG

基线 main ee0c271（M4-1i 6b00ec1）· 分支 m4/pc5-shutdown-complete · worktree ../z502-c103-m4-1k

## 1. qemu/z502-sensorif-dump.patch（M4-1k 增量）

- z502_sensorif_read 的 4 B 读白名单 14 → 29：新增 0x0190..0x01c8 共 15 项，逐项显式枚举；
  0x004c/0x0058 与 0x0130..0x0168 原样保留；写入仍走 z63_regwindow_write。
- 工单所举 0x01cc 已在 z63_sensorif_offsets 原白名单：readl 回 0、不停机，不是未声明边界。
  真正相邻未声明是 0x01f0（0x01c8 后第一个缺口）：readl 触 SENSOR-IF unmodeled read
  addr=0x0150801f0 size=4 pc=0x040c07cb4 停。

## 2. qemu/z502-stm32-rng.patch（新增，补丁栈末尾）

- 新头文件 hw/arm/nikon-z502-stm32-rng.h：仅在 s->real_mcu.z502 时 z502_stm32_rng_init，
  覆盖 0x50060800..0x5006080b：CR(+0) R/W（RNGEN bit2、IE bit3）、SR(+4) 在 RNGEN 置位时
  DRDY(bit0)=1、DR(+8) 为 xorshift32 确定性非零序列（种子 0x9e3779b9）；非法访问
  调 z63_stm32_stop。不影响 nikon-z63 / nikon-zf（zf 的 zf_rng_init 保持）。
- tools/build.py PATCHES 末尾接入 z502-stm32-rng.patch；tests/test_build.py last 断言更新。

## 3. QTest（tests/shutdown_z502.py，4 tests，23.1 s，OK）

- 29 个快照 readl 全 OK 0，无 SENSOR-IF stop；29 个快照 writel 0x1 各自 SENSOR-IF
  unmodeled write addr=... size=4 -- stopping；0x01cc readl 回 0（原白名单）；
  0x01f0 readl 触 SENSOR-IF unmodeled read 停。

## 4. 活体 PC5 关机（mcu-mode-adc=1531 · DX 5600x3728 彩条 · lens=off · battery-standin=on）

- 冷启动 → M 档 HUD（boot-hud 173e049e…，剩余 323 张），QMP qom-set mcu-pins C5=1。
- 7.83 s 后 QEMU 退出 3：29 个快照偏移不再出现；同一 PC 0x40c07cb4 的拷贝循环继续读
  0x0150801f0..0x0150801fc、0x015080204..0x015080218 共 10 个未声明偏移 → 10 条
  Z63 SENSOR-IF unmodeled read，UNMODELLED=10，Z63_STOP=0。
- **未达成** UNMODELLED=0：15 项已被消费，但下一段 10 个缺口仍停，未走到 STM32 RNG。
  继续试探（未提交）逐项放行同一循环的更多缺口后，还会撞 ISP-APB-DEV-0x199 的
  0x0150c8818..0x0150c8838（pc=0x040c07cb4）。
- 复现：wsl.exe --exec python3 tests/shutdown_z502.py；本地证据 .local/runs/m4-1k/。

## 5. 回归（WSL，m4-1k worktree）

| 命令 | 结果 |
| --- | --- |
| wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12 | OK，QEMU 10.2.4，nikon-z502-c103 |
| wsl.exe --exec python3 tests/shutdown_z502.py | OK，4 tests，23.1 s |
| wsl.exe --exec python3 tests/mode_dial_z502.py | OK，6 tests，6.8 s |
| wsl.exe --exec python3 tests/smoke_z502.py --count | OK，5 tests，2.2 s |
| wsl.exe --exec python3 tests/sensor_z502.py | OK，2 tests，1.2 s |
| python tools/check_project.py | PASS，151 tests，1 skipped |
