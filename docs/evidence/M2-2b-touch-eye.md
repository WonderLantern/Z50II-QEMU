# M2-2b 静态核对：C1.03 触摸屏 I2C/中断/电源与眼传感器 / LCD-EVF 引脚

- 2026-12-23 · 分支 `m2/touch-eye-spec` · 基线 main `85d37b1` · 纯静态，未启动 QEMU、未改 `qemu/`
- 输入：`eg2295_0103d0.bi`（80,017,781 B，base 0x40160000）、`ex2295_010300.bi`（524,288 B，base 0x08000000）
- 参照：`../zf-qemu/qemu/hw/arm/nikon-z63-touch.h`、`nikon-zf-eye.h`、`nikon-zf-eye-i2c.h`

## 1 触摸屏（TPIS）— 与 Z63 同接线

- EG pin 描述符表 0x4856bf8（stride 0x28）前 362 条的 (num,port,bit) 三字段与 Z63 表 0x5095bf8 逐条 362/362 相同（0x28 整条仅 41/362，差异在指针字段）。
- 中断：idx 45 = {0x2d, port 3, bit 14} = Z63 resource 0x2d（EXT_INT_14）。
- 电源：idx 140 = {0x8c, port 9, bit 15} = Z63 resource 0x8c（同表同项存在，但候选 init 未引用，见下）。
- 候选触摸初始化 0x40cc2918：lookup 0x2d→[0xa03033560]；再 lookup 0x1f→[+8]、0x67→[+0x10]；0x40c00468(0) 取 I2C handle→[+0x18]；回调 0x40cc29dc。
  - 0x1f = idx 31 {port 3, bit 0}，0x67 = idx 103 {port 7, bit 10}，均由 0x40c161a4(desc,0/1) 拉电平；Z63 touch 无对应（新增线，语义待确认）。
  - 同模块 0x40cc3b2c 的 I2C 消息 [4]=0x38（按 Z63 同构消息布局的地址字段）→ 从机地址 0x38 候选（Z63 为 0x55；待运行期确认）。
- 坐标范围：TPIS 名串旁同构常量 Z63 0x2a13ff0=1024×682；C1.03 0x2817820=720×480（0x2d0/0x1e0）→ 候选 720×480。

## 2 眼传感器 — 同 Zf：GPIO 数字 + I2C 门控

- GPIO：idx 44 = {0x2c, port 3, bit 13}，同 Zf GPIO44 / port3 bit13（EXT_INT_13）。0x40c94934（0x40c94938 mov w0,#0x2c → lookup）→ [0xa02f8cd78]。
- I2C：bank 3、7-bit 0x38（同 nikon-zf-eye-i2c.h）。0x40c94b0c / 0x40c94d04 以 w0=#3→0x40c00468 取 handle，0x40ca7b38 收发；地址字段 0x38 在 0x40c94b54 / 0x40c94d38。
- 结论：GPIO 数字 near 信号与 I2C 测量门控并存，不是只有 I2C 接近传感器。

## 3 LCD/EVF / 翻转屏开关 — 待运行期确认

- EG pin 描述符表与 EX 开关表 0x0804F630 均无名字段。EX 有 "SwichEvF"/"SwMngEvF" 串（0x0803cd08 / 0x0803d018），EG 有 TFTEVFSR/TFTBACK/EVFTEMP 串，但未能与 pin 或 29 条 enabled 行直接绑定。2 分钟止损，未深挖。

## 对比表

| 项 | Z63 / Zf 参考 | C1.03 静态值 | 判定 |
| --- | --- | --- | --- |
| 触摸 I2C | bank 0 / 0x55 | bank0 handle；地址 0x38 候选 | 不同，待确认 |
| 触摸中断 | res 0x2d → p3b14 EXT_INT_14 | idx 45 同 | 同 |
| 触摸电源 | res 0x8c → p9b15 | idx 140 同项在；候选 init 未引用 | 待确认 |
| 触摸坐标 | 1024×682 | 720×480 候选 | 候选 |
| 眼传感器 GPIO | p3b13 EXT_INT_13 | idx 44 p3b13 | 同 |
| 眼传感器 I2C | bank3 0x38 | bank3 0x38 | 同 |

复跑：`python .local/m2-2b/verify_m2_2b.py` → VERIFY PASS（静态只读）。
