# M3-3a DeepSeek 回执（单点静态核对）

- 工单 workpacks/M3-3a-deepseek.md；基线 c19dfce；分支 m3/shutter-lens-pins；worktree ../z502-c103-m3-3a
- 产物：docs/evidence/M3-3a-shutter-lens-pins.md；.local/specs/M3-3a-shutter-lens-spec.md；本回执
- 纯静态：未启动 QEMU、未改 qemu/、未改 project/roadmap.json。

## 结论摘要
1. 快门电机供电使能：未闭合。候选对 PB11(state+0x10)/PC1(state+0x14)，来自 0x8033514（=Z63 0x803a8a0 同形，双线置低）；二选一未分。
2. 快门电机 PWM：TIM2（obj 0x2000e5ec→0x40000000，[0xc]=4→CCR2，arg=1 正转）/ TIM3（obj 0x2000e62c→0x40000400，[0xc]=4→CCR2，arg=2 反转）；GPIO 引脚未定。
3. 快门位置传感器：候选 PC9(state+0x24) / PC11(state+0x28)；不是 PC6/PC7。TIM 捕获通道与码表未定。
4. 镜头在位检测：本轮未定位（未闭合）。
5. 镜头供电使能：本轮未定位（未闭合）。

- 同源锚点：0x803b194→0x8033e18、0x803a820→0x8033490、0x8042864→0x803c570、0x803aa48→0x80336ce、0x8042b0c→0x803c8b4、0x80421a0→0x803be40、0x8041c54→0x803b390。
- check_project.py：PASS；提交 m3/shutter-lens-pins。