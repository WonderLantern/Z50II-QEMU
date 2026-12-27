# M1-1 静态核对：Z50II C1.03 EX↔EG GPIO/SPI/EXTI 连线（mcu-wires 候选）

- 日期：2026-12-23 · 任务：M1-1 · 执行者：DeepSeek（STEP-A 静态规格）
- 等级：**diagnostic_only（STATIC_DERIVED）**；未运行 QEMU、未改 guest 内存、未改固件
- 输入：`eg2295_0103d0.bi` 80,017,781 B（sha256 `824b1cfb…`，base `0x40160000`）；`ex2295_010300.bi` 524,288 B（sha256 `ade9b131…`，base `0x08000000`）
- 产物：`.local/specs/M1-1-spec.md`、`.local/specs/M1-1-mcu-wires.json`；复跑 `.local/m1-1/verify_m1_1.py`、`.local/m1-1/decode_ex_pins.py`

## 核心结论（≤15 行）

1. EG pin 描述符表 file offset `0x4856bf8`（stride 0x28，64 条）与 C1.02 同址表除 desc 指针 +0x1000 外**逐字段 64/64 相同** → EG 位号可继承同代。
2. 6 个 EG 握手位：pin33 p3b2（EXT_INT_2/INTID 0x39）、pin34 p3b3（EXT_INT_3/0x3a）、pin50 p4b3（ACK）、pin54 p4b7、pin43 p3b12（capture-sync req）、pin38 p3b7（EXT_INT_7/0x3e）。
3. EX 侧 **pin 对象**已从 `ex-static-init-2000d000.bin` 静态重建解出（16 B：+0 id、+4 nameptr、+8 GPIOx_BASE、+c mask）：
   RX ctx `0x2001a0c0`：+0x14→PD12（ACK）、+0x18→PB14、+0x1c→PB5、+0x20→PA5、+0x24→PA0、+0x28→PA4；
   TX ctx `0x2001a2d8`：+0x20→PG6、+0x24→PE3、+0x28→PE5、+0x2c→PE2、+0x30/?、+0x34/?。
4. **已由 EX pin 对象直接解出 4 条 mcu-wires**：`B14=a3:2`、`E3=a3:3`、`D12=a4:3`、`G6=a4:7`（与 Zf/Z8 参考一致）。
5. capture-sync 两条（a3:12/a3:7 的 MCU pin）**未解**，沿用 Z63/Z8 参考假设 `F4=a3:12`、`D7=a3:7`。
6. **mcu-wires 候选 A（最可能）**：`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7`（4 条已实证 + 2 条假设）；B 用 B12（已被 PB14 观测否定）、C 用 G8（capture 备选）。
7. EX SPI1 `0x40013000`→`+0x808=0x40013808 SYSCFG_EXTICR1`；无 SPI2/SPI4 常量 → 只有 SPI1 一条链路，`mcu-spi-peer` 候选 `1:0`。
8. 仍未闭合：capture-sync 的 MCU pin、TX ctx 0x30/0x34 两个未知 pin 句柄（getter 表 0x8040500/0x80404c0 的值在 BSS，静态无初值）、EG serial channel→SPI1 实例号。

## 证据点（可复跑）

| 事实 | 值 | 校验 |
| :--- | :--- | :--- |
| EG pin33/34/38/43/50/54 → portbit | p3b2 / p3b3 / p3b7 / p3b12 / p4b3 / p4b7 | `verify_m1_1.py` 6/6 OK |
| C1.03 表 vs C1.02 表 | 64/64 identical（忽略 desc） | `verify_m1_1.py` |
| EX pin 对象解码 | 10 条 10/10 对（D12,B14,B5,A5,A0,A4,G6,E3,E5,E2） | `decode_ex_pins.py` DECODE PASS |
| EX RX task 入口 / GPIO 写助手 | 0x08031dc4 字节 1cb5；0x0804375e 字节 0ab1 | `verify_m1_1.py` |
| EX SPI1 literal | 2 次 | `verify_m1_1.py` |
| EX 256B 校验 | 0x08031a64（sum 0xff，240B 分片） | c103 FINDINGS-07 同源 |

### EX pin 句柄→对象 的证据链（可行时重放）
- RX ctx 初始化 0x08031bcc..0x08031c3a：`ldrh [r4,#2]`→0x80404d0(0x3c)→0x8021134→`[r4,#0x14]`，同序 #[4]/[6]/[8]/[a]/[c]。
- TX ctx 初始化 0x08031fac..0x08032022：`0x80404d0(0x66/0x43/0x45/0x42)`→[0x20]/[0x24]/[0x28]/[0x2c]。
- 0x80404d0 / 0x8040500 / 0x80404c0 是指向全局 pin 表（0x2000efcc 字段 [0]/[0x1c]/[0x18]）的 getter；0x8021134 是 0x2000ead4 的指针数组取件
- 0x8021160 注册调用把 index→object：0x3c→0x2000e1dc、0x1e→0x2000dffc …0x43→0x2000e24c、0x66→0x2000e47c（脚本 `.local/m1-1/regidx.py` 等）
- 对象字段实测：如 0x2000e1dc = {0x3c, 0x2000f5fc, 0x40020c00, 0x1000} → port D bit 12

## 复跑

```
python .local/m1-1/verify_m1_1.py        # VERIFY PASS
python .local/m1-1/decode_ex_pins.py    # DECODE PASS (10/10)
```

## 剩余风险 / 下一步

1. **M1-1b**：解 TX ctx 0x30/0x34 两个 pin 句柄（0x8040500(4)/0x80404c0(5)）与 capture-sync（0x411458b0 系的等效）→ 确认 F4/D7；完成后 mcu-wires 全 6 条闭环。
2. mcu-spi-peer 的 EG serial channel 实例号需 EG 侧 SIO 实例表确认。
3. 候选 A 的 4 条可写注释注明"由 EX pin 对象实测"；capture 2 条标假设；未闭环前不得作为 DoD 验收。


## 附：Round 2 补查（capture-sync 候选，仍未闭合）

- 全量 pin 注册反查（299/300 解析成功）：`55→PD7 (0x2000e18c)`、`84→PF4 (0x2000e35c)`、`104→PG8 (0x2000e49c)`（同 Z63 所称 id 0x37 / 0x54）。
- `0x802cbd0` init（ctx 0x2001be44）同时配置 A5/A6/A7（=SPI1 SCK/MISO/MOSI）与 D7(0x37)→[ctx+0x14]、B15(0x10)、E6(0x46)、A12(0xc)：这是 SPI1 的 pin group，**D7 在此出现**（与 Z63/Z8 的 capture done 同值，可作弱旁证）。
- `0x8032afc` init（ctx 0x2001b230）包含 G8(0x68)→[ctx+0x1c]、C6/C7/D15/E10/C11/F15/B1/B12/B9/B13/B14/B15/B11 等大量 pin（疑按键/GPIO 汇总组），无确定性证据。
- `0x54`(PF4) 只见两处 pin 注册调用（0x8040308、0x8040b20），没有任何 0x80404d0-类 getter 引用 —— PF4 的使用点未找到。
- **结论**：capture-sync 两条保留候选 A 的 `F4=a3:12+D7=a3:7`（z8 同型且 D7 在 SPI1 pin group 中出现）；`G8=a3:12` 未被排除。TX ctx 0x30/0x34 仍未解（getter 表 0x8040500(4)/0x80404c0(5) 的值在 BSS）。
- 复跑：`.local/m1-1/pinrevmap.py`、`.local/m1-1/candpinmap.py`、`.local/m1-1/imm54.py`。
