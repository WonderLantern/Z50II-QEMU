# M2-2b DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M2-2b-deepseek.md`（纯静态单点核对：C1.03 触摸屏 I2C/中断/电源与眼传感器/LCD-EVF 引脚）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23
- 分支 `m2/touch-eye-spec` · worktree `../z502-c103-m2-2b` · 基线 main `85d37b1`
- 产出：`docs/evidence/M2-2b-touch-eye.md`（38 行）；`.local/specs/M2-2-touch-eye-spec.md`；`.local/m2-2b/verify_m2_2b.py`

## 核心结论
- EG pin 描述符表 0x4856bf8 前 362 条 (num,port,bit) 三字段与 Z63 0x5095bf8 逐条 362/362 相同（0x28 整条 41/362）。
- 触摸中断 idx45={0x2d,port3,bit14}=EXT_INT_14；触摸电源 idx140={0x8c,port9,bit15}（同 Z63 同项存在，候选 init 未引用）。
- 候选 touch init 0x40cc2918 读 0x2d/0x1f/0x67 + 0x40c00468(0)；回调 0x40cc29dc；新增线 0x1f=p3b0、0x67=p7b10。
- 触摸候选 I2C 地址 0x38（非 Z63 0x55，同模块 0x40cc3b2c）；候选坐标 720x480（非 1024x682）。
- 眼传感器=同 Zf 双形态：GPIO idx44 {0x2c, port3, bit13}=EXT_INT_13（0x40c94934）；I2C bank3/0x38（0x40c94b0c/0x40c94d04）。
- LCD/EVF 翻转屏开关：待运行期确认（pin/switch 表无名字段，2 分钟止损）。

## 验证
- `python .local/m2-2b/verify_m2_2b.py` → VERIFY PASS
- `python tools/check_project.py` → check_project: PASS
- 未启动 QEMU；未改 qemu/、project/roadmap.json；无固件字节入 Git。
