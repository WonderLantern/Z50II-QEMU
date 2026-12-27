# M4-1j · EG bitset A bit 92 (0x5c) / bit 123 (0x7b) 活体 TCG 写入者

- 2026-12-24 · 分支 m4/bit92-123-writers · worktree ../z502-c103-m4-1j · 基线 main ee0c271
- QEMU 10.2.4 SHA-256 D5C24981A00E4699AB651F49287387B6B1455271DFA53FA779CAA7B99D90019A（复用 M4-1i 构建）。只读 TCG 插件 .local/m4-1j/libm41j-probe.so（trace.txt）。
- 单次 M 档冷启动 mcu-mode-adc=1531,battery-standin=on,z9-capture=on,zf-sd-drive=sd0,lens=on + 4 GiB FAT32 + 5600×3728 DX 彩条 → HUD M [323]（boot-hud 173e049e…）；870811 条译码、mem 回调命中两地址 22 次。
- Hook1：0x40FA35E4(setA,w0=id) / 0x40FA2B20(set_bit,x0=bitset,w1=id) 入口；Hook2：0x0A03CF1134 / 0x0A03CF1138 的 QEMU_PLUGIN_MEM_W 看写入值。

## §1 bit 92 (0x5c)

- 唯一 0→1：t=1126573µs cpu2，pc=0x40FA2B50（set_bit 内 `str w10,[x8,x9,lsl #2]`），vaddr=0x0A03CF1134，old=0x00000000 → new=0x10000000（word2 bit28）。
- LR 调用链：0x40FA2B50 ← 0x40FA2B20(set_bit) ← 0x40FA367C bl（LR 0x40FA3680）← 0x40FA35E4(setA, w0=92) ← **LR x30=0x40FFC504**（0x40FFC500 `blr x8`，x8=[0x0A03F54768] 所指对象首项）← 函数 0x40FFC464 的 w0==2 支路（0x4100D7B0 包装的 all-module phase-2 调用，LR 0x40D6C5AC）。
- 业务语义：w0==2 支路 = 「设置/状态 0x0400270A 未通过」检查——setA(92) 后紧接 0x40E91944(0x0400270A, w1=0)；返回 0 走 0x40F0E2D8(0xa, 0x3A4B, 0, 0) 日志（前面 0x41037830(0x140C) 失败打 0x3A3D）。同 id 另一次 setA LR=0x41002AD4（t=3356300）时位已 1，无变化。
- 清零：全 boot 无 clrA(92) 调用（all-id 探针 201 次 clrA 无 92/123）→ 只能切断 0x40FFC500 的 blr/setA(92)，或让该设置检查通过后重算 [0x0A03CF11D4]。

## §2 bit 123 (0x7b)

- 唯一 0→1：t=3393479µs cpu0，pc=0x40FA2B50，vaddr=0x0A03CF1138，old=0x00000080 → new=0x08000080（word3 bit27）。
- LR 调用链：0x40FA2B50 ← set_bit 0x40FA2B20 ← 0x40FA367C（LR 0x40FA3680）← setA 0x40FA35E4(w0=0x7b) ← **LR x30=0x40F0F1BC**（0x40F0F1B8 `blr x8`）← 函数 0x40F0ECF4 的 w0=0x800 事件支路（0x40C00294 事件循环；x1=0x109）。
- 业务语义：0x800 事件到达后在 0x40F0F174 取 [x20+0x3c]/[x20+4]：w8=[x20+0x3c]==5?3:2，[x20+4]==1 改写 3，存 [sp+0x60] 后 0x40F1A144(sp+0x60,0) → setA(0x7b)。该事件状态组合（w8=2 分支）未满足即置此禁止位。
- 清零：同样无 clrA(123) 调用；最小动作是让 0x40F0ECF4 的 0x800 事件分支不走 0x40F0F1B8 setA，或该支路取 w8=3 的替代分支。

## §3 解除这两个位的最小动作建议

- 先最小验证：对 A 词数组清位（0x0A03CF1134 &= ~0x10000000；0x0A03CF1138 &= ~0x08000000）后调 0x40FA2CB8 重算 → [0x0A03CF11D4]=1 放行（证明交集只此两位）。
- 根治：让 0x40FFC464(w0=2) 与 0x40F0ECF4(w0=0x800) 的判定源条件满足（见 §1/§2），或补一条对 92/123 的 clrA 调用；现有冷启动路径无任何清位调用。
- 复现：wsl.exe --exec python3 .local/m4-1j/run_m41j.py run1（已存 .local/m4-1j/trace.txt）。
