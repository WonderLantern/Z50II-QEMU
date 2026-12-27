# M1-1b 运行期复核：capture-sync 引脚与 mcu-spi-peer（M0-6 顺带）

- 日期：2026-12-23 · task：M0-6 第 3 项（顺带闭 M1-1 遗留） · 等级 diagnostic_only
- 运行：`.local/build/qemu-system-aarch64`（C1.03 构建 4899…）+ `nand_debug.img`（C1.03 debug li）
- 命令（candidate A）：
  `-machine nikon-z502-c103,mcu-image=ex2295_010300.bi,loader=…,snor-user=…,nand=nand_debug.img,mcu-wires=B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7,mcu-spi-peer=1:0`

## 1. mcu-spi-peer = 1:0（运行期确认）

- 设 `mcu-spi-peer=1:0` 后日志顺序：
  `Z63_MCU_LINK: SPI1 <-> serial instance 0 (declared, see mcu-spi-peer=)` →
  `SPI1 is not enabled (CR1.SPE clear) -- the link waits` → `serial instance 0 is not enabled -- the link waits` →
  `SPI1 and serial 0 are both up -- clocking` → 4 条 `Z63_MCU_FRAME` all `EXPEED->MCU ... sum ok`:
  f1r1k1 len28 (`01 02 00 00 30 31 2e 30 33 2e 64 30` = “01.03.d0”)、f2r2k2 len124、f2r2k3 len8、f2r2k4 len8。
- 负对照 `mcu-spi-peer=1:1`：同样出现 both up/clocking 但 `Z63_MCU_FRAME` = **0** 条。
- → 运行期确认 SPI1 的 serial 实例号是 **0**（候选 1:0）。

## 2. capture-sync 两条（运行期证据，支持候选 A）

- `Z63_MCU_WIRE: PF4 -> EXPEED port 3 bit 12 = 1` 等 8 次跳变（candidate A）→ MCU PF4 是活跃输出、接 a3:12。
- candidate C（`G8=a3:12`）：G8 只有 declared 行，0 次跳变 → 排除 G8。
- `Z63_STM32_DEBUG=1` 的 PIN/EXTI dump（5s）：
  `Z63_STM32 PIN exti imr=000220c9 rtsr=000220c9 ftsr=00002001 emr=00000000 syscfg=00006006 00003600 00000000 00000050`
  解码：line0=PG0、line3=PG3、line6=PG6、line7=PD7、line13=PF13（imr 位 0,3,6,7,13）。
  moder：PF4=1（output）、PG8=0（input，无 imr）、PD7=0（input）→ **PD7 是已武装的 EXTI 输入（line7，port D）**。
- 结论：运行期证据支持 `F4=a3:12 + D7=a3:7`（候选 A），G8 不是。
- 注意：z63 把 PF4 描述为 EXTI line4 输入；C1.03 imr bit4=0 且 PF4 moder=1（output）→ 方向与 Z63 的注释相反（F4 是 MCU→EXPEED a3:12）。角色名不应照抄 Z63。

## 3. 未闭合

- 加 candidate A + mcu-spi-peer=1:0 后仍只有 4 条 EXPEED→MCU 帧，**0 条 MCU→EXPEED 回复**（20s/60s 一样）；加 `mcu-pins=D13=1` 仍 4 条。
- 双向 256B 帧握手所缺的环节未找到（可能另有 mcu-pins/连线）。不能把候选 A 当 DoD 验收。