# M3-3h DeepSeek 交付回执（交总控验收）

- 工单 workpacks/M3-3h-deepseek.md · 2026-12-24 · 分支 m3/msg-03030011-root · worktree ../z502-c103-m3-3h · 基线 main b2e190f
- 产出：docs/evidence/M3-3h-msg-03030011-root.md（≤50 行）；.local/specs/M3-3h-msg-03030011-spec.md（未入 Git）；本回执
- 未启动 QEMU、未改 qemu/ 与 project/roadmap.json

## 核心结论
1. 0x03030011 发出块 0x41145920：w0=0x03030011（mov w0,#0x11; movk #0x303,lsl16）、x1=[x0+8]、br [0xA04B31C48]；选择器 0x411458f8 的 ldrb [x0] byte==1 → 0x41145920（跳表 0x448bbb78[0]）。
2. 同一 switch：byte==3→0x41145948→0x03030021；5→0x03030022；6→0x03030012；7→0x03030013；9→0x03030023；11→0x03030026。它是 ErrorInformationService record id 0xa 的入口对 0x411458b0/0x411458b4（record @0x43f7ca60，{0x411458b0,0x411458b4,0x40fee2c0,0xa}）。
3. 模块 = capture-sync：0x41145a98 同函数配 pin 0x2b(pin43 p3b12) 与 0x26(pin38 p3b7/EXT_INT_7 0x3e)。不是 MCU 帧/MMIO/EXPEED 中断/超时：全图 0x03030011 立即数只在 0x411454e8..0x41145508 与 0x41145920..0x41145a4c 两簇。payload=*(u32*)[x0+8]（小端 4B，0x41145518..0x41145554），0x39 从调用方 payload 原样拷入。
4. w20 bit1 唯一置位块 0x41145654（w1=2→0x40C002A0→0x40D309B4）；入口 0x41145628 switch index0=w0==0x03030021（0x448bbb48[0]）。0x03030021 由同一 0x411458f8 switch byte==3 的 0x41145948 发出；链 →0x41145628→0x41145654→0x40C002A0(0xA04B31A78,2)→w20 bit1→0x41145248→0x40F16340→0x40F165B8→flags=4。
5. 0x1ff 全表：bit0←0x03030011; bit1←0x03030021; bit2←0x03030022; bit3←0x03030023; bit4←0x03030024; bit5←0x03030025; bit6←0x03030012; bit7←0x03030026; bit8←0x03030013（置位块 0x41145558/0x41145654/0x41145670/0x41145688/0x411456c0/0x411456d8/0x4114560c/0x411456f0/0x4114558c）。

## 验证
- python tools/check_project.py → PASS；未提交 .local/ 与二进制；详见 docs/evidence/M3-3h-msg-03030011-root.md。
