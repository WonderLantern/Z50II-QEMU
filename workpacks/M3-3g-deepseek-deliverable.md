# M3-3g DeepSeek 交付回执（交总控验收）

- 工单 workpacks/M3-3g-deepseek.md · 2026-12-24 · 分支 m3/err-writers-and-eg-lens-sio · worktree ../z502-c103-m3-3g · 基线 main f4926a1
- 产出：docs/evidence/M3-3g-err-writers-lens-sio.md（41 行）；.local/specs/M3-3g-err-writers-lens-sio-spec.md（未入 Git）；本回执
- 未启动 QEMU、未改 qemu/ 与 project/roadmap.json

## 核心结论
1. 唯一写点 0x40F158E0 str w9,[x8]（x8=0xA03CDC6C8，w9=ldr [x19]），在 0x40F151E0 的 message 0x03030001 分支（0x40F152E4..0x40F152F0）；全图仅 0x40F1248C 读、0x40F158C8 写两处引用。
2. 上游：0x41145248 的 w20 bit0 → w0=0x03030001、x1=0xA04B31B38 → blr [0xA04B31B30]=0x40F151E0（0x411451C0 用 0x40C0020C 注册 0x1ff 位事件监听任务→0x40C00264→回调）。值 [0xA04B31B38] 由 message 0x03030011 payload 写入（0x41145554）。不是 MCU family-9 回复。
3. 0xA03CDB4F0 flags=4 唯一置位块：0x40F16F40 mov w1,#4 → 0x40F16F2C bl 0x40D309B4。入口 0x40F165B8（[0xA03CDC60C]==0 才走）∈0x40F16340 的 message 0x03030001 分支（表 0xA02AF02F0[0]=0x40F165B8）。
4. 该置位的上游同 0x41145248 的 w20 bit1；是 0x411451C0 注册的软件事件位/消息链，不是 EXT_INT/Sensor/GFX 中断。
5. EG RTOS 镜头 SIO = 3（同 Z63）：0x41143750 的 0x411437f8 mov w0,#2 → bl 0x40C00414 → w0 → 0x41143814 x1=0x4B26B80(8MHz,16bit,0xff) → 0x40CA6540(inst,cfg)；Z63 同型 0x4101addc w0=2→0x40aa040c→0x4101ae10 cfg 0xA02AFF508 → Z63 实例 3。
6. RDY pin41=port3 bit10=EXT_INT_10（0x4114382c w0=0x29）；REQ pin58=port4 bit11（0x4114375c w0=0x3a）。SIO5 是其 CPU3 Linux 内核地址 0xffff00000045a15c 的，不是 EXPEED 镜头。
7. 注：0x40C00414 的 lookup 表 0xA02C04FF8 刚过 .bi 文件尾（0x4C52FF8>0x4C4F975），数值 3 依 Z63 同 index 2 同型推得（已注明）。

## 验证
- python tools/check_project.py → PASS；未提交 .local/ 与二进制；详见 docs/evidence/M3-3g-err-writers-lens-sio.md。