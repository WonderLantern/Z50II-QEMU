# M5-1a DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M5-1a-deepseek.md`（纯静态单点核对：C1.03 电池数据源与 v18 四模电量 HUD 对接规格）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23
- 分支 m5/battery-spec · worktree ../z502-c103-m5-1a · 基线 main b96ae40
- 产出：docs/evidence/M5-1a-battery.md（38 行）；.local/specs/M5-1a-battery-spec.md；.local/m5-1a/verify_m5_1a.py

## 核心结论
1. nikon-zf-battery-standin.h 挂在 mcu-spi-peer 的 256B SPI 帧（128×16-bit），非 I2C 电池芯片/ADC；选择 raw[0]=4/raw[1]=2/raw[2]=112/raw[3]=0/raw[8]=3，at 4..59 写 wire[8]=3、其余 0，at 127 保和。
2. C1.03 同链路同形：diag12.log:434 有 EX→EG spi=4 sio=1 family=4 route=2 kind=3 len=112（全场 1 次）。
3. C1.03 EX 电池脚 PD13 = pin id 0x3d（0x803eee4 → 0x80404d0 → 0x8021134 → 对象 0x2000e1ec，GPIOD mask 0x2000）；同函数另取 PD14(0x3e)/PG3(0x63)；无电池 ADC 证据。
4. EG 侧 v18 只读 F3EC 0x0A03CAF3EC（u32 电压；写者 0x40E87264/0x40E872BC/0x40E875AC）；0–100% 原厂字段 0x0A03CAEE1C（0x0A03CAEDC0+0x5c）v18 不读。
5. 全同构；唯一差异：C1.03 默认 mcu-pins 无 D13=1（Zf 默认有），需补 D13=1。

## 验证
- python .local/m5-1a/verify_m5_1a.py → VERIFY PASS
- python tools/check_project.py → check_project: PASS
- 未启动 QEMU；未改 qemu/、project/roadmap.json；无固件字节入 Git。
