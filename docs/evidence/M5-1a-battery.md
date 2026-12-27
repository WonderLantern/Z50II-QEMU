# M5-1a 静态核对：C1.03 电池数据源与 v18 四模电量 HUD 对接

- 2026-12-23 · 分支 m5/battery-spec · worktree ../z502-c103-m5-1a · 基线 main b96ae40 · 纯静态，未启动 QEMU、未改 qemu/
- 输入：eg2295_0103d0.bi（80,017,781 B，base 0x40160000，sha256 824b1cfb…）· ex2295_010300.bi（524,288 B，base 0x08000000，sha256 ade9b131…）
- 对照：../zf-qemu/qemu/hw/arm/nikon-zf-battery-standin.h；../z502-c102-qemu/plugins/z502-precapture-c103/docs/battery-pct-hud.md（v18）；z50ii-c103.json 无 battery 符号

## 1 nikon-zf-battery-standin.h 拦截的链路（不是 I2C 电池芯片，不是 STM32 ADC）

- 链：z63_mcu_link 的 mcu-spi-peer 256 B 帧（128×16-bit 字，低字节先），在 z63_mcu_link_pump 的 x.tx 前与 z63_real_mcu_spi_peer 的 out 前逐字调 zf_battery_standin_word；z63_mcu_link_note 在 128 字边界计 reports。
- 选择：raw[0]==4(family) && raw[1]==2(route) && raw[2]==112 && raw[3]==0(len) && raw[8]==3(kind)。头部：f[0]=family f[1]=route f[2:3]=len f[8]=kind f[0xfc]=count f[0xfd]=index f[0xff]=~sum。
- 改写：at 4..59 → 字节 8..119（112 B body）；wire[8]=3，其余置 0；at==127 用 wire[255]=raw[255]+old_sum-wire_sum 保和。

## 2 C1.03 ex2295_010300.bi：同一条链路（M1-2 已验收 log 只读引用，不重跑）

| 项 | Zf nikon-zf-battery-standin.h | C1.03 ex2295_010300.bi | 判定 |
|---|---|---|---|
| 链路 | mcu-spi-peer 256 B SPI 帧 | 同（mcu-spi-peer=1:0+4:1；EX→EG spi=4/sio=1 = SPI4 0x40013400；EG→EX SPI1 0x40013000；mcu-wires B14/E3/D12/G6） | 同 |
| 帧形状 | family 4 route 2 kind 3 len 112 | diag12.log:434 实见 Z502_FRAME dir=EX->EG bytes=256 spi=4 sio=1 family=4 route=2 kind=3 len=112 count=1 index=1 sum=ok，全场 1 次 | 同 |
| 电池脚 | PD13（pin id 0x3d） | 0x803eee4 movs r0,#0x3d → 0x80404d0 → 0x8021134 → pin 对象 0x2000e1ec（GPIOD, mask 0x2000）= PD13；同函数 0x3e=PD14, 0x63=PG3 | 同 |
| 外设 | — | GPIOD 0x40020C00；pin 对象见 ex-static-init-2000d000.bin 快照 | — |
| ADC | 未涉及 | ADC1 字面量 0x40012000 仅在 0x804300c/0x8043178（通用 ADC 驱动，不连电池任务） | 非 ADC |
| mcu-pins 默认 | D13=1 | Z502_RELEASED_PINS 无 D13 → 需补 D13=1 | 差 1 项 |

## 3 EG 侧 v18 四模电量 HUD 读取路径（eg2295_0103d0.bi）

- v18 读的是 F3EC = 0x0A03CAF3EC（u32，mV 域）：写者 0x40E87264 / 0x40E872BC / 0x40E875AC（mov x8,#0xf3ec + movk 0x3ca/0xa → str w19,[x8]）；成对 F3F0 0x0A03CAF3F0、标志 F3F4 0x0A03CAF3F4。
- v18 LUT 0x401a0e00 = [6020,6800,7080,7160,7230,7300,7360,7530,7710,7900,8150] mV 11 点；EMA>>5；6 帧降 1%；+8% 32 帧升；v_raw<6500 mV 红 0x3e；文本槽 0xC0/C1。
- 原厂 0–100% 精确电量：0x0A03CAEDC0 +0x5c = 0x0A03CAEE1C（u32，+0x44==1 有效，BatteryCheckService 0x40e850c8）— v18 不读它。
- 原厂格数：0x43EAD1B0 [100,35,35,20,20,5] / 0x43EAD1D0 [100,80,60,40,20,1]（0x40E8516C 的 0xA03CAF235==1 分支）；离散格数 info+0x20。
- 结论：v18 四模电量 HUD 只读 F3EC 电压（没有 0–100% 寄存器）；v18 文档见 docs/battery-pct-hud.md 第 48 行。

## 4 差异结论 → ChatGPT 实现 nikon-z502-battery-standin.h 的最小纯规格

- 完全同构，可整段照抄：ZfBatteryStandin{bool enabled; uint8_t raw[256],wire[256]; uint64_t reports;}；zf_battery_standin_selected 的 5 个条件（4/2/112/0/3）、at 4..59 写 wire[8]=3 其余 0、at==127 的保和公式 → 改名 z502_* 即可。
- 唯一差异：C1.03 的 Z502_RELEASED_PINS 缺 D13=1（Zf 的 z63_machine_instance_init 默认 mcu_pins D13=1）→ M5-1 要把 D13=1 加进 mcu-pins。
- 接入同 zf：z63_mcu_link_pump x.tx 前 / z63_real_mcu_spi_peer out 前 call word()；z63_mcu_link_note 边界 reports++；battery-standin 属性只允许 mcu-image= 时。
- 预期：在 C1.03 EX→EG SPI4/serial1 上重写那个 112 B 帧为 [8]=3 其余 0（原和保持）→ v18 读到 v_raw=0 → 输出 ---%。
- 复跑：python .local/m5-1a/verify_m5_1a.py → VERIFY PASS
