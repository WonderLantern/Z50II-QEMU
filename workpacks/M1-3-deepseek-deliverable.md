# M1-3 DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M1-3-deepseek.md`（M1-3：核对 Z50II I2C 按键矩阵、模式盘、前后拨盘、快门触点与 RTC/IMU 映射）
- 等级：diagnostic_only（STATIC_DERIVED）· 2026-12-23
- 结论文件：`docs/evidence/M1-3-inputs.md`（证据）；` .local/specs/M1-3-inputs-spec.md`（ChatGPT 接力纯规格）；`.local/specs/M1-3-inputs.json`（机器可读）

## 1. 新增/修改文件
- `docs/evidence/M1-3-inputs.md`（新增，证据报告）
- `.local/specs/M1-3-inputs-spec.md`（新增，无敏感词纯规格表）
- `.local/specs/M1-3-inputs.json`（新增，机器可读）
- `.local/m1-3/*.py`（新增，分析/复跑脚本：verify_m1_3.py / switch_stats.py / parse_switch_tables.py / dial_pinobjects.py / dis_modedial.py …）
- `.local/m1-3/peekplug.c` + `libpeek.so`（新增，运行期 MCU RAM 快照插件）
- `project/roadmap.json` + `dashboard/index.html`（dashboard.py set M1-3 done + note）

## 2. 核心结论（≤15 行）
- ex2295 无 Zf 行列矩阵表；switch-state 表 0x0804F630: 66×0x20 B，29 行 enabled，转换函数 0x0803632C。
- 项 {u8 on@0, u32 *src@4, u32 mask@8, u32 mask2@0xC, u8 *dst@0x10}; mask2 全 0; dst 0x20013E48..0x20013E8B（state idx=dst-0x20013E48）。
- 4 个源字：0x20013D84(1 bit 0x80), 0x20013D88(5 bit), 0x20013D90(19 bit), 0x20013D98(4 bit)。
- GPIO 直连 pin 表 0x080505F4（10×12 B）: PC5,PG1,PF6,PG2,PB15,PG10,PG13,PF5,PF0,PB1。
- 同 Z63 同脚：PC5、PG1（半按）、PG2、PG13（全按）; 其余 6 pin 为 Z50II 改脚。
- 拨盘 D1 0x0803E780: PE7/PE13（同 Z63 main）; D2 0x0803E728: PA10/PA11（Z63 是 PF11/PF14）。
- 拨盘转移 D1: 0→1 −1 / 1→0 +1; D2: 2→0 −1 / 0→2 +1; count 0x2001AC6E/0x2001AC6D; prev 0x2001A871/0x2001A870。
- 模式 ADC 阶梯 0x0803E668: 0..0xEC→0, 0xED..0x2E8→1, 0x2E9..0x4FC→2, 0x4FD..0x6FA→3, 0x6FB..0x8EA→6, 0x8EB..0xAE3→5, 0xAE4..0xCED→4, 0xCEE..0xEF9→9, 0xEFA..0xFFF→10。
- Z63 code→名 (0=P,1=S,2=A,3=M,6=U3,5=U2,4=U1,10=AUTO); Z50 多出 code 9（新档，候选 SCN）。
- 快门 EG 侧: EG pin idx35→p3b4, idx36→p3b5（同 Z63 EXT_INT_4/5=59/60 候选）; MCU 侧 PG1/PG13。
- ex 有 I2C1 0x40005400 的 4 个 device 对象; 无 FMPI2C1 → Z63 的 0x22/0x23 扩展器不适用。
- RTC: ex STM32 内部 0x40002800 + RtcMgEvF/Mtx/Svci; IMU 未核（EG 有 POSTSERV 0x4b2b189、Gyro 串）。
- 运行期: z63log mcall 8s → 0x803E780 15300, 0x803E728 15300, 0x803E668 1340, 0x803632C 1（init）; peek t≈1.6s dialroot 0x2001A92C 填充。
- 未解: state byte→实体键名、photo/video 选择器位、IMU 映射、4 个 I2C 从机地址。

## 3. 本地验证命令及真实输出
- `wsl.exe --exec python3 .local/m1-3/verify_m1_3.py` → 25 行 PASS + `VERIFY PASS`（见 §5）
- `python tools/check_project.py` → `check_project: PASS`
- z63log mcall: `mcall=0x803e780` → 15300 hits / 8 s; `0x803e728` → 15300; `0x803e668` → 1340; `0x803632c` → 1
- peek plugin: `dialroot_2001a92c`（t=1.6s）非零; `swstate_20013d80` 全 0（同 Z63 “全按下”态）

## 4. 剩余风险与建议下一步
- M1-4: 用 mcu-keys 逐 bit 驱动 29 个 state 槽 → z63log/z63state 确认 → 回填实体键名；并验 photo/video 选择器。
- 模式 code 9 名称待实测。IMU 映射/I2C 4 device 从机地址未核。
- 不得把 Z63 nikon-z63-mcukeys.h 的 bit 名直接套到 Z50II：位序、bits、脚位都不同。

## 5. verify_m1_3.py 输出（节选）
```
PASS ex size/sha
PASS switch table: enabled == 29
PASS switch table: dst range 0x20013E48..0x20013E8B
PASS switch table: word counts | 19/5/4/1
PASS gpio pin table 0x080505F4 ids
PASS dial pin object 0x2000e28c -> gpio 0x40021000 mask 0x80
PASS dial pin object 0x2000e2ec -> gpio 0x40021000 mask 0x2000
PASS dial pin object 0x2000debc -> gpio 0x40020000 mask 0x400
PASS dial pin object 0x2000decc -> gpio 0x40020000 mask 0x800
PASS dial e780 literal root 0x2001a92c
PASS mode ladder cmp 0xec present
PASS EG pin 35 -> port3 bit4
PASS EG pin 36 -> port3 bit5
PASS ex has I2C1 base 0x40005400
PASS ex has no FMPI2C1 0x40006000
PASS ex has RTC base 0x40002800 x3
VERIFY PASS
```
