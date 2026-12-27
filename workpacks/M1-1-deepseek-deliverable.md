# M1-1 DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M1-1-deepseek.md`（任务 M1-1：反汇编核对 ex2295_010300.bi 与 EG 间 GPIO/SPI/EXTI 连线，生成 mcu-wires）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23

## 1. 新增/修改文件
- `docs/evidence/M1-1-mcu-wires.md`（新增，核心证据报告）
- `.local/specs/M1-1-spec.md`（新增，ChatGPT 接力纯规格）
- `.local/specs/M1-1-mcu-wires.json`（新增，机器可读）
- `.local/m1-1/*.py`（新增，分析/复跑脚本；`.local/` 不进 Git）

## 2. 核心结论（≤15 行）
- EG pin 表 0x4856bf8：C1.02→C1.03 64/64 同构；6 个握手位 portbit 6/6 命中。
- EX pin 对象已解码（ex-static-init-2000d000.bin）：PD12=ACK、PB14、PE3、PG6、PB5、PA5、PA0、PA4、PE5、PE2。
- mcu-wires 已实证 4 条：`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7`；capture 2 条沿用 Z63/Z8 假设 `F4=a3:12+D7=a3:7`。
- 候选 A（最可能）：`B14=a3:2+E3=a3:3+D12=a4:3+G6=a4:7+F4=a3:12+D7=a3:7`
- SPI1 0x40013000→0x40013808 SYSCFG_EXTICR1；无 SPI2/SPI4 → mcu-spi-peer 候选 `1:0`。

## 3. 本地验证命令及真实输出
- `python .local/m1-1/verify_m1_1.py` → VERIFY PASS（6/6 pin、64/64 同构、SPI1 2 次）
- `python .local/m1-1/decode_ex_pins.py` → DECODE PASS（10/10）
- `python tools/check_project.py` → check_project: PASS（12 tests OK）

## 4. 剩余风险与建议下一步
- M1-1b：TX ctx 0x30/0x34 pin 句柄与 capture-sync MCU pin 未解（getter 表在 BSS）。
- mcu-spi-peer 串口实例号待 EG SIO 表。
- 候选字符串前 4 条已实测；capture 2 条为假设，未闭环前不得作为 DoD 验收。
