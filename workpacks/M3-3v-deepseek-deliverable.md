# M3-3v DeepSeek 回执

分支 m3/mode-dial-and-fam9 · 基线 main 265a587 · worktree ../z502-c103-m3-3v。未启动 QEMU，未改 qemu/ 与 project/roadmap.json。
产出：docs/evidence/M3-3v-mode-dial-and-fam9.md（44 行）；.local/specs/M3-3v-mode-dial-spec.md（42 行，未入库）；.local/m3-3v/batch_m3_3v.py（单批脚本）。

① 模式拨盘 9 段（0x0803E668，L=ubfx>>2）: 0=P, 1=S, 2=A, 3=M, 6=U3, 5=U2, 4=U1, 9=未名(Z50II 新段,候选SCN), 10=AUTO。
   ADC1 通道 1；推荐 L 中点: P 0x076 / S 0x1EA / A 0x3F2 / M 0x5FB / U3 0x7F2 / U2 0x9E7 / U1 0xBE8 / 9 0xDF3 / AUTO 0xF7C；
   推荐 ADC 原值(L<<2): P 0x1D8 / S 0x7A8 / A 0xFC8 / M 0x17EC / U3 0x1FC8 / U2 0x279C / U1 0x2FA0 / 9 0x37CC / AUTO 0x3DF0。
② ex2295 9/1/2 状态机入口 0x08033924（McMngFlg，ctx 0x20015378，state=[+1]，event bit3）。
   判据 p[4]==0xF1：0x08033C1E（state2）/0x08033C78（state3）/0x080340A6（state0/4）；==0xF1 走 0x102/0x103 回复 9/1/3。
   !=0xF1：state2→strb #3 置 state3 丢弃；state3→0xE 事件 state:=0；state0/4→公共尾后 state:=2。
   分叉 PC 预测：state0→0x080340A6；state2→0x08033C1E。
验证：python tools/check_project.py → PASS；已提交 m3/mode-dial-and-fam9。
