# M3-3x DeepSeek 回执

分支 m3/dspda-and-shutter-gate · 基线 main ead5a2b · worktree ../z502-c103-m3-3x · 纯静态（未启动 QEMU，未改 qemu/ 与 project/roadmap.json）。
产出：docs/evidence/M3-3x-dspda-and-shutter-gate.md（26 行）；.local/specs/M3-3x-dspda-and-shutter-gate-spec.md；.local/m3-3x/batch_m3_3x.py（单批）。
① §1：event 0x10→0x08032510 校验通过置 state=2、index=1、count=0；还需 bit1→bit12→bit16 才到 0x08032478；该站 r0=0x03050001（不是 0x504）是唯一走 bit11 0x800 → McMngFlg state2→0 的站。其余三站 r0=0x03050002 / 0x03050004 / 0x03050005。
② §1：全链无 GPIO/TIM/ADC 条件。bit1/bit16 仅由 [0x2001B228] 槽回调 0x0803277C 收 0x02090001/2 发；bit12 仅由 0x08033864→0x08032908 发。当前仿真只到 state2，无后续事件，永远到不了。
③ §2：函数 0x40FA6C20..0x40FA7BAC（995 指令，93 条件跳转）。0x40FA72F4 是 0x40FA72F0 bl 0x40FA49DC 的返回地址（lvl43），不是判定点。
④ §2：门控=入口 [0x0A03CF13E0]==0 → w20&0xf==1（T4[1]→0x40FA72AC）→ 0x40FA72BC 置 state=1 并打 lvl42/lvl43。w20=1 源 0x40FA6F70 bl 0x40FA39A4（ldrb [0x0A03CF11D4]==0）+ csinc。
⑤ 全 93 条条件跳转/字段表见 spec §2.4；无 快门类型/静音模式/无镜头释放/AF/capture index/McMngFlg 地址。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m3/dspda-and-shutter-gate。
