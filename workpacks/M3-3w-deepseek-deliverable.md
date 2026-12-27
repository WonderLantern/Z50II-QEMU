# M3-3w DeepSeek 回执

分支 m3/mcmngflg-state2-exit · 基线 main 57d59b3 · worktree ../z502-c103-m3-3w · 纯静态，未启动 QEMU，未改 qemu/ 与 project/roadmap.json。
产出：docs/evidence/M3-3w-mcmngflg-state2.md（43 行）；.local/specs/M3-3w-mcmngflg-state2-spec.md；.local/m3-3w/batch_m3_3w.py（单批）。

① 纠正基址：state=[0x2001533c+1]（0x2001533d），不是 0x20015378+1；0x20015378 是 0x08033804 注册的事件对象。
② 0x08033924 全事件位分支表与 16 个 [r5,#1] 写入点已列（见证据 §1）。
③ state2 归零仅两条：bit11 0x800 → 0x08033A9E→0；bit16 0x10000 → 0x08033AC2→0。state2→4：bit5 0x20→0x08033BF6、bit6 0x40→0x08033A7E。
④ 0x800 置位者唯一：0x08033D40（0x08033D24 回调，r0−0x504==0）→ 0x80214DA(0x20015378,0x800)；回调槽 0x20019B5C+8 由 0x0803388C→0x80328E0 注册，调用槽 0x080326A0。
   0x10000 置位者：0x08033D90（0x08033D54，r0==0x03050054）→ 0x80214DA。全链纯 MCU 内 DspDa 软件回调，无 GPIO/EXTI/TIM/ADC/快门/SPI 依据。
⑤ 0x08034088 尾部：0x080340C2→0x08032F88 挂 0x08033CEC 回调（置 bit9 0x200、写 [0x2001533c+4]）；0x080340C8→0x0803292C 写 [0x20019B5C+0x10] 并 0x80214DA(0x20019B74,0x10)。p[4]==0xF1 才加 0x102/0x103。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m3/mcmngflg-state2-exit。
