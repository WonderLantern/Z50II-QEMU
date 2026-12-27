# M3-3f DeepSeek 交付回执（交总控验收）

- 工单 workpacks/M3-3f-deepseek.md · 2026-12-24 · 分支 m3/err-0x39-0x34-root · worktree ../z502-c103-m3-3f · 基线 main fef1a98
- 产出：docs/evidence/M3-3f-err-root.md（39 行）；.local/specs/M3-3f-err-root-spec.md（未入 Git）；本回执
- 未启动 QEMU、未改 qemu/ 与 project/roadmap.json

## 核心结论
1. 0x39 直接条件 = [0xA03CDC6C8]==0x39 && get(0x4a01)==0：0x40F1260C bl 0x40FE1288(0x4a01) 的返回 w0==0，且 0x40F12640 cbz w24 不跳（w24=1 来自状态表 0xA02AF0CF4 命中 0x39）。
2. get(0x4a01) 是通用状态变量注册表 0x40FE1288→0x40FE3B40 的 1 字节读数（0xA03E794B5，type1）；不是 MCU family-9 回复字段。
3. 0x4a02 闸门：get(0x4a02)∈1..0x45 且 0xA02AF0818+idx*16+0xC &0x869 非0 → 改报该值。
4. 0x34 直接条件 = 前态字 [0xA03CDC604]&0x1029==0、0x411457CC(x21)bit0==1、w1==0，且 0x40D30B7C(0xA03CDB4F0,4,buf,0xbb8) 返回 0（超时）→ 0x40F1A26C bl 0x40F1F8C8(0)→表[0]=0x34。
5. “在等什么”= 事件标志等待：对象 0xA03CDB4F0，flags=4（bit2），timeout 0xbb8=3000（底层 0x4017C040）；不是普通状态查询。
6. 供电极性未写反：0x8033514 把 PB11([0x2001b230+0x10])、PC1(+0x14) 先设输出再 0x804375e(...,0) 写 ODR=0，双低=使能（active-low）；z502_shutter_power 正确。
7. 0x80336ce 用 TIM2_CCR2 / TIM3_CCR2（0x2000e5ec/0x2000e62c，[obj+0xc]=4，base+0x34+4），都是 CH2 CCR2，非其他通道。
8. 初始电平：0x803b390→0x8050bc2[idx]=2（state5–8）→0x803bed4 表 0x8050bac[2]=(1,1) 低有效读码 → 物理 PC9/PC11=(0,0) 双低(LL)，不是 (1,1)。

## 验证
- python tools/check_project.py → PASS；未提交 .local/ 与二进制。
- 全部结论为 capstone Thumb/ARM64 静态反汇编直证；详见 docs/evidence/M3-3f-err-root.md。
