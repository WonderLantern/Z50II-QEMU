# M3-4a DeepSeek 回执

分支 m3/cb-08033cec-static · 基线 main ee0c271 · worktree ../z502-c103-m3-4a · 纯静态，未启动 QEMU，未改 qemu/、tools/、project/roadmap.json。
产出：docs/evidence/M3-4a-cb-08033cec.md（23 行）；.local/specs/M3-4a-cb-08033cec-spec.md；.local/m3-4a/batch_m3_4a.py（单批）→ .local/m3-4a/batch_m3_4a.out。

① 0x08032F88 全 2 条：movs r1,#1 ; b.w 0x080331C8（mode=1）；4 调用点 0x08033A60/0x08033C44/0x08033CC2/0x080340C4 前均 ldr r0,=0x08033CED → 同一回调。
② 0x080331C8（42 条）: [0x2001B230]=0x1A → 0x08041B7C 写 0x2000F030[0x1A]=0x2000F098 ← 0x08033CED；mode1 描述子 0x10110000 → 0x08043578 设 EXTI_IMR/RTSR bit8 + SYSCFG_EXTICR + PUPDR 下拉。
③ 唯一读者 0x08041148（EXTI9_5）bit8 0x100 支 0x08041196–0x080411AE：0x080411AA ldr r0,[r4,#0x68] → blx → 0x08033CEC。触发 = GPIO pin8 上升沿 → EXTI line8（EXTI_PR bit8=0x100）；非 TIM/ADC/DMA/SPI，无 EG→EX 帧。
④ 0x08042368 读 TIM5->CNT（0x40000C00+0x24，经 [0x2000F1FC]，0x0804238C init）；0x08032D10 读 *(u16*)([0x2001B2D0]+0x24)。
⑤ 0x40F87728 = testA(0x5c)（bitset A word2.28）：[0x0A03CE8814]==1 ∧ [0x0A03CE8C40]==2 时置位→免 +0x64 计时（免超时），清零→每 tick +0x64 直至超时 → 0x40FA48CC/4990/49DC/0x40F88680。bit92 = 该等待态「条件满足/免超时」位。
验证：python tools/check_project.py → check_project: PASS；已提交分支 m3/cb-08033cec-static。
