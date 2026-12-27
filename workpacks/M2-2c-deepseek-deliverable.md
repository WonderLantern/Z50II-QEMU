# M2-2c DeepSeek 交付回执（交总控验收）

- 工单：workpacks/M2-2c-deepseek.md（纯静态单点核对：C1.03 触摸驱动 0x40cc2400..0x40cc3c00）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23
- 分支 m2/touch-proto-spec · worktree ../z502-c103-m2-2c · 基线 main 85b1444
- 产出：docs/evidence/M2-2c-touch-proto.md（46 行）；.local/specs/M2-2c-touch-proto-spec.md；.local/m2-2c/verify_m2_2c.py

## 核心结论
1. I2C：0x40c00468(0) → bank 0（0x0e005000）；7-bit 0x38（0x40ca7b50 lsr #16 取 bank；message+4=0x38）。
2. 上电：0x67=1 → 0x1f=1 → 200ms；读 0xA6 1B（<5 ready；否则 0x8A→读 0xAA）。配置序列：FC AA / FC 55 / 55 AA / 90→"T," / 61 / 6A→F0AA / B0… / BF 块 / 64 / 65 / 6A→F055 / 66 校验 / 07。
3. 读点：0x02 → n；n>0 → 0x03 读 6n 字节；每 6B：b0[7:6] 事件（==1 跳过）、X=((b0&0xF)<<8)|b1、ID=b2>>4、Y=((b2&0xF)<<8)|b3、b4=weight；n==0 为抬起。
4. 引脚：0x67=电源使能（先 1）、0x1f=复位（低有效，后 1；失败仅 0→1 脉冲）。

## 验证
- python .local/m2-2c/verify_m2_2c.py → VERIFY PASS
- python tools/check_project.py → check_project: PASS
- 未启动 QEMU；未改 qemu/、project/roadmap.json；无固件字节入 Git。
