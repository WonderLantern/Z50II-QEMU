# M4-1o DeepSeek 回执

分支 m4/frontend-state2 · 基线 main d8f6c64 · worktree ../z502-c103-m4-1o · 纯静态，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
产出：docs/evidence/M4-1o-frontend-state2.md（26 行）；.local/specs/M4-1o-frontend-state2-spec.md；.local/m4-1o/batch_m4_1o.py（单批）→ .local/m4-1o/batch_m4_1o.out（161 行，S1/S2 asserts OK）。

① event1（1→2）三函数：0x410046F4（call 0x41004858）← 0x41003D8C ∈0x41002C78（[x19+0xA58]+0x14/+0x17≠0）与 0x410062B4 ∈0x41006178 尾（←0x40F58C4C，[+0x54]≠2）；0x410048F4（0x41004C4C）← 0x41003DC4 ∈0x41002C78（[x19+0xB82]≠0 && w29==1）与 0x41004EBC ∈0x41004DE8（[0x0A03F54840]≠0 && 0x41004010()≠0）；0x41006D50（0x4100750C）← 0x40F61530 ∈0x40F6125C（←0x40F444A0/0x40F447D8 ∈0x40F44388）。
② event0（0→1）四点：0x41001F64 ∈0x4100144C（w2!=0：0x40F60F58 w2=1，0x40F53270 w2=0 永不到；w23 由 0x40f17ae8 走通）；0x41006348 ∈0x410062C8（0x410020f0(...)!=0）；0x410070E0 ∈0x41006D50（0x29f!=2、0x40fe136c=0、0x407aea3c!=0、w21!=0、0x40f17ae8!=0、0x410020f0!=0）；0x41007CB0 ∈0x41007B2C（无前置闸，←0x40F58AC0 的 [+0x54]≠2 支）。
③ 结论：当前 QEMU 缺 SENSOR-IF 的 sensor 就绪/状态回读响应——0x0A03F54758 bit8/bit0x10 事件位无人置位（0x40d30a8c 等待，0x3e8 超时），state0 不动；QEMU z502_sensorif 仅 29 个 4B 快照白名单、读全 0。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m4/frontend-state2。
