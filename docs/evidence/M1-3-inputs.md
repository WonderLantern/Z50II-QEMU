# M1-3 · Z50II C1.03 机身输入映射静态核对

- 工单：`workpacks/M1-3-deepseek.md`（M1-3：核对 Z50II I2C 按键矩阵、模式盘、前后拨盘、快门触点与 RTC/IMU 映射）
- 等级：`diagnostic_only` · `STATIC_DERIVED` · 2026-12-23
- 来源：`ex2295_010300.bi` 524,288 B, SHA-256 `ade9b131…e048a`, base `0x08000000`
- 对照：`../zf-qemu/qemu/hw/arm/nikon-zf-matrix.h`、`nikon-z63-mcukeys.h`、`nikon-z63-imu.h`、`../z63-qemu` 补丁 0015/0030/0054

## 0. 结论速览（<=15 行）

1. ex2295 没有 Zf 式 row/column 矩阵表；机身输入走一张 66 行 × 0x20 B 的 switch-state 表 `0x0804F630`（29 行 enabled，转换函数 `0x0803632C`）。
2. 每行：`u8 enabled@0; u32 *src@4; u32 mask@8; u32 mask2@0xC; u8 *dst@0x10`；`(*src & mask)!=0 → *dst=1`，否则 0。C1.03 mask2 全 0。
3. 4 个 32-bit 源字：`0x20013D84`(1 bit,0x80) `0x20013D88`(5 bit) `0x20013D90`(19 bit) `0x20013D98`(4 bit)；dst 0x20013E48..0x20013E8B（state index=dst-0x20013E48，29 个不同槽）。
4. 10 个 GPIO 直连 pin 表 `0x080505F4`（10×12 B）：0x25 PC5, 0x61 PG1, 0x56 PF6, 0x62 PG2, 0x1F PB15, 0x6A PG10, 0x6D PG13, 0x55 PF5, 0x50 PF0, 0x11 PB1。
5. 与 Z63 同名同脚：PC5、PG1(半按)、PG2、PG13(全按)；其余 6 pin 为 Z50II 改脚。10 个 pin 位 = 10 个 bit = 0x20013D84/88/98 的 1+5+4。
6. 拨盘 D1 `0x0803E780`：PE7(a)/PE13(b)（同 Z63 主拨盘）；D2 `0x0803E728`：PA10(a)/PA11(b)（Z63 为 PF11/PF14）。
7. 拨盘规则 D1: 0→1 −1, 1→0 +1；D2: 2→0 −1, 0→2 +1；count 字节 0x2001AC6E(D1)/0x2001AC6D(D2)，prev 0x2001A871/0x2001A870。（方向与 Z63 记载相反，须实测）
8. 模式拨盘 ADC 阶梯 `0x0803E668`：9 段 (0..0xEC→0, 0xED..0x2E8→1, 0x2E9..0x4FC→2, 0x4FD..0x6FA→3, 0x6FB..0x8EA→6, 0x8EB..0xAE3→5, 0xAE4..0xCED→4, 0xCEE..0xEF9→9, 0xEFA..0xFFF→10)。
9. Z63 code→名: 0=P,1=S,2=A,3=M,6=U3,5=U2,4=U1,10=AUTO；Z50 多出 code 9（新档，未名，候选 SCN）。
10. 快门 EG 侧：C1.03 EG pin 描述符 idx35=p3b4、idx36=p3b5，与 Z63 EXT_INT_4/5(59/60) 完全一致（候选，M1-4 才验消费者）；MCU 侧 PG1/PG13。
11. ex2295 用 I2C1(0x40005400) 4 个 device 对象（0x2001A764/0x2001B6E0/0x2001AEF0/0x2001B844）；无 FMPI2C1(0x40006000) → Z63 的 FMPI2C1 0x22/0x23 扩展器表不适用。
12. RTC：ex2295 有 STM32 内部 RTC 0x40002800 + RtcMgEvF/Mtx/Svci 名；IMU 未闭合（C1.03 EG 有 POSTSERV 名 0x4b2b189、Gyro 串）。
13. 运行期旁证（z63log mcall, 8s）：0x803E780/0x803E728 各 15300 次、0x803E668 1340 次、0x803632C 仅 1 次（init）；t≈1.6s dialroot 0x2001A92C 已填；t=2.4s 状态字全 0=“全按下”默认。
14. 未解：state byte→实体键名；photo/video lever 位；IMU 映射；I2C 4 个从机地址。
15. 上述 1–8/10 为静态确认；9 的名称推断、10 的消费者、12 的 IMU 为待验。

## 1. 方法

- 以 `ex2010_0200a0.bi`（Z63 C2.00 ex，524,288 B）为参照：字节级 52.5% 相同，`difflib` 指令助记符相似度定位同源函数。
- 段映射：`.local/m1-3/match_map.py` 产生 1,267 个相同字节段（334,202 B）并落盘 `z63_to_z50_segments.json`。
- 对 Z63 已知锚点（nikon-z63-mcukeys.h 注释里的 sub_* 地址）做助记符序列相似度扫描 → Z50II 同源函数。
- 数据表在镜像内直接读；指针/对象在 `ex-static-init-2000d000.bin` 静态重建块里读（同一 blob，M1-1 用过）。
- 运行期旁证：`z63log-c103.so` 的 `mcall=` 钩子 + 自写 `libpeek.so`（qemu_plugin_read_memory_vaddr）读取 MCU RAM 快照。

## 2. 开关状态输入表（静态确认）

### 2.1 表

- 表 `0x0804F630`，66 项 × 0x20 B（到 0x08050350）。
- 转换函数 `0x0803632C`：`memset(0x20013D80, 0, 0x28)`，然后 i=0..65。
- `enabled` 为 1 的行 29 个；`dst` 互不相同，覆盖 0x20013E48..0x20013E8B 共 68 槽中的 29 槽。
- 行 37 的 state index = 63（0x20013E87）→ state index 不是行号：必须按 dst。

### 2.2 源字与掩码

| 源字 | 位数 | 掩码 |
| :--- | ---: | :--- |
| 0x20013D84 | 1 | 0x80 |
| 0x20013D88 | 5 | 0x1,0x2,0x8,0x10,0x100 |
| 0x20013D90 | 19 | 0x1,0x2,0x4,0x8,0x10,0x200,0x400,0x800,0x1000,0x10000,0x20000,0x40000,0x80000,0x100000,0x1000000,0x2000000,0x4000000,0x8000000 |
| 0x20013D98 | 4 | 0x1,0x2,0x4,0x8 |

19-bit 字 0x20013D90 的位分布不是连续 0..18（有 bit25/26/27），与 Z63 的连续 19-bit 0x2001420C 不同；其余 3 个字共 10 bit 恰好等于 GPIO pin 表的 10 项。

### 2.3 全表（29 行 enabled）

| row | src_word | mask | state idx | dst |
|---:|---|---|---:|---|
| 0 | 0x20013d88 | 0x1 | 0 | 0x20013E48 |
| 2 | 0x20013d88 | 0x2 | 2 | 0x20013E4A |
| 3 | 0x20013d98 | 0x1 | 3 | 0x20013E4B |
| 4 | 0x20013d90 | 0x400 | 4 | 0x20013E4C |
| 6 | 0x20013d90 | 0x10 | 6 | 0x20013E4E |
| 7 | 0x20013d90 | 0x200 | 7 | 0x20013E4F |
| 8 | 0x20013d90 | 0x100 | 8 | 0x20013E50 |
| 11 | 0x20013d88 | 0x8 | 11 | 0x20013E53 |
| 15 | 0x20013d90 | 0x80000 | 15 | 0x20013E57 |
| 16 | 0x20013d90 | 0x40000 | 16 | 0x20013E58 |
| 17 | 0x20013d90 | 0x10000 | 17 | 0x20013E59 |
| 18 | 0x20013d90 | 0x20000 | 18 | 0x20013E5A |
| 25 | 0x20013d90 | 0x800 | 25 | 0x20013E61 |
| 26 | 0x20013d90 | 0x1000 | 26 | 0x20013E62 |
| 29 | 0x20013d90 | 0x8 | 29 | 0x20013E65 |
| 30 | 0x20013d90 | 0x1 | 30 | 0x20013E66 |
| 31 | 0x20013d90 | 0x2000000 | 31 | 0x20013E67 |
| 32 | 0x20013d90 | 0x2 | 32 | 0x20013E68 |
| 34 | 0x20013d90 | 0x100000 | 34 | 0x20013E6A |
| 35 | 0x20013d90 | 0x4000000 | 35 | 0x20013E6B |
| 36 | 0x20013d90 | 0x8000000 | 36 | 0x20013E6C |
| 37 | 0x20013d88 | 0x100 | 63 | 0x20013E87 |
| 39 | 0x20013d90 | 0x4 | 38 | 0x20013E6E |
| 40 | 0x20013d98 | 0x2 | 39 | 0x20013E6F |
| 41 | 0x20013d90 | 0x1000000 | 40 | 0x20013E70 |
| 62 | 0x20013d88 | 0x10 | 66 | 0x20013E8A |
| 63 | 0x20013d98 | 0x4 | 67 | 0x20013E8B |
| 64 | 0x20013d84 | 0x80 | 64 | 0x20013E88 |
| 65 | 0x20013d98 | 0x8 | 65 | 0x20013E89 |

## 3. GPIO 直连 pin 表（静态确认）

- 表 `0x080505F4`，10 项 × 12 B：`u32 pin_id = (port<<4)|pin`，`u32 x`（1,2,4,8,16…），`u32 0`。
- pin_id 序列：0x25(PC5), 0x61(PG1), 0x56(PF6), 0x62(PG2), 0x1F(PB15), 0x6A(PG10), 0x6D(PG13), 0x55(PF5), 0x50(PF0), 0x11(PB1)。
- Z63 对照（0x8057adc 的三段 4/4/2 = 同一张 10 项）：0x25 PC5、0x61 PG1、0x6e PG14、0x1b PB11、0x22 PC2、0x56 PF6、0x62 PG2、0x6d PG13、0x6f PG15、0x46 PE6。
- 同脚：PC5(电源)、PG1(半按)、PG2(AF-ON)、PG13(全按) 4 个；其余 6 个 Z50II 改脚。
- Z50II 手册（02-01 照相机机身）没有独立 AF-ON 按钮：背面是 A(g) AF/AE-L 按钮；顶部有 视频录制、ISO、曝光补偿、优化校准(Picture Control)、主/副指令拨盘、照片/视频选择器、模式拨盘；正面 Fn1/Fn2。
- 待验：10 个 pin 的名字除 PG1/PG13（同 Z63 同脚直证）外未定。

## 4. 拨盘（静态确认）

| | 函数 | 引脚 a,b | pin 对象 | prev | count | 转移规则 |
|---|---|---|---|---|---|---|
| D1 | 0x0803E780 | PE7,PE13 | 0x2000E28C(id71,GPIOE,0x80) / 0x2000E2EC(id77,GPIOE,0x2000) | 0x2001A871 | 0x2001AC6E | 0→1 −1; 1→0 +1 |
| D2 | 0x0803E728 | PA10,PA11 | 0x2000DEBC(id10,GPIOA,0x400) / 0x2000DECC(id11,GPIOA,0x800) | 0x2001A870 | 0x2001AC6D | 2→0 −1; 0→2 +1 |

- phase=(a<<1)|b；a=`[root+4](D1)`/`[root+0x20](D2)` 的读(0x803CEEC 得 0/1)，b=`[root+8]`/`[root+0x24]`。root=0x2001A92C。
- Z63: main=PE7/PE13 (sub_8044D3C), sub=PF11/PF14 (sub_8044D94)。→ D1 同 PE7/PE13 故候选 main；D2=新脚 PA10/PA11 (Z63 无对应) 候选 sub。
- 注意：D1/D2 的加减方向与 Z63 记述相反（Z63 main: 0→2 −1 / 2→0 +1；Z63 sub: 1→0 −1 / 0→1 +1）。只按位序读，不预设“正方向”。
- 调用者（z63log 的 from）：0x803DE2D→0x803E728，0x803DE31→0x803E780（同一 timer 回调 0x803DE22 体）。

## 5. 模式拨盘 ADC 阶梯（静态确认）

- 0x0803E668 取 `ubfx r0, r0, #2, #0x10`（ADC 原始值 >>2，12-bit），按区间出 code 写状态字节 6（`[r6,#6]`）。
- 区段（闭区间）: [0,0xEC]→0; [0xED,0x2E8]→1; [0x2E9,0x4FC]→2; [0x4FD,0x6FA]→3; [0x6FB,0x8EA]→6; [0x8EB,0xAE3]→5; [0xAE4,0xCED]→4; [0xCEE,0xEF9]→9; [0xEFA,0xFFF]→10；落空则保留旧 `[r6,#6]`。
- Z63 的 8 段 code 序为 0,1,2,3,6,5,4,10（对应 P,S,A,M,U3,U2,U1,AUTO 的 EXPEED 读法）。Z50 前 7 段 code 同序，另多 0xCEE..0xEF9 的 code 9（新档，未名；候选“SCN”）。
- 采样周期: 0x0803E3B2 每 8ms 调 0x0803E668（z63log mcall: 8s 1340 次）；同 Z63 “SwichCy8”。

## 6. 快门两段触点（EXPEED 侧，静态）

- C1.03 EG 的 pin 描述符表 0x4856BF8 (stride 0x28)：idx35→port3 bit4，idx36→port3 bit5；同 Z63 的 pin35/36 & EXT_INT_4/5 (INTID 59/60)。
- 候选：这两脚就是快门半按/全按（C1.02 0x0d15100c bit4/5 同址结论的延续）；消费者本轮不验，留给 M1-4。
- MCU 侧对应候选：PG1(半)/PG13(全)（§3）。

## 7. RTC / IMU

- ex2295 有 STM32 内部 RTC 基址 0x40002800 literal 3 处 + 任务名 RtcMgEvF(0x3811B)/RtcMgMtx(0x38128)/RtcMgSvci(0x51665) → 与 Z63 模型 z63_stm32_rtc 同构。
- C1.03 EG 有 POSTSERV 名 0x4b2b189、Gyro 串 4 处 → 可能同 Z63 的 posture 服务（未继续）。
- C1.03 Z50II 的 IMU 总线/地址未核。Z63 的 nikon-z63-imu.h 模型假设：I2C bank3 / addr 0x68 / ICM-42688-P / WHO_AM_I 0x47。
- ex2295 有 I2C1 (0x40005400) 4 个 device 对象：0x2001A764, 0x2001B6E0, 0x2001AEF0, 0x2001B844（首字均为 0x40005400）；从机地址未解。
- ex2295 没有 FMPI2C1 (0x40006000) 基址字面量 → Z63 的 FMPI2C1 0x22/0x23 按键扩展器映射不适用于 Z50II。

## 8. 运行期旁证（peek / z63log mcall）

- `z63log-c103.so` mcall 钩子 8s 窗口：0x803E780 15300、0x803E728 15300、0x803E668 1340、0x803632C 1（只 init 一次）。
- `libpeek.so` 内存快照：t≈1.6s 时 0x2001A92C 已被填满指针（dial root 初始化完）；t=2.4s 时 0x20013D80 的 4 个状态字全 0。
- 全 0 = 同 Z63 “没给 released 前所有键读 0=全按下”的状态。Z50II 的 released 需要 mcu-keys 的 Z50II 映射（见 M1-4）。
- 未：没有做 QMP mcu-keys/mcu-pins 的实际按键注入；本轮无 M1-4。

## 9. 与 Z63 的逐项差异（给 C 映射用）

- Z63 `nikon-z63-mcukeys.h` 的 key map 是按 Z63 的 0x23/0x22 扩展器和针脚写的，**不可直接沿用** Z50II。
- Z50II 的 19-bit 源字 0x20013D90 是“多路扩展输入”候选（位序不是连续 0..18）；其到实体键名的关系未证。
- 10 个 GPIO 脚只 4 个同 Z63 同名（PC5 PG1 PG2 PG13）；另 6 个是 Z50II 专属新脚。
- 拨盘 D1 同 Z63 main 同脚（PE7/13）；D2 改 PA10/11。模式阶梯 code 9 是 Z50II 新增。

## 10. 复现

```powershell
wsl.exe --exec python3 .local/m1-3/verify_m1_3.py      # → VERIFY PASS
python tools/check_project.py
```

脚本：`.local/m1-3/switch_stats.py`, `parse_switch_tables.py`, `dial_pinobjects.py`, `dis_modedial.py`, `dis_dial_funcs.py`, `dis_eg_pin_check.py`, `gen_spec_tables.py` …

## 11. 未解 / 风险

1. state byte → 实体键名 的对应（29 个槽）未做运行期命名实验；不得拿 Z63 名直接套。
2. photo/video 选择器位未定位。
3. IMU 映射未核；I2C1 4 个 device 的从机地址未解。
4. 快门 EG 侧消费者未验（M1-4）。
5. 上述所有 static 判断都需 `mcu-keys` 落地后的实测确认。
