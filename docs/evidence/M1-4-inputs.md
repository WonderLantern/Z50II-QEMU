# M1-4 · 输入映射与开机错误页清除（含 §1-§9 全量证据）

> 状态：进行中（2026-12-23）。下面只写已经过复现验证的部分，未完成项列在 §6。
> 工单：`workpacks/M1-4-deepseek.md` · 分支 `m1/inputs-and-clear-err`（worktree `../z502-c103-m1-4`，基线 main 51f933c）

## 1. 已确认：SNOR_USER 无保存的故障记录

- `.local/inputs/snor_user.bin` 中按 z63 `snor_user_clear_error.py` 的格式（`4d000000 04000000`）找到 2 条 record：`0x4954ec`、`0x8754ec`，两条的 items 0x4a00..0x4a03 全为 `00 00 00 00`。
- 直接跑 z63 工具：`snor_user_clear_error.py snor_user.bin /tmp/snor_out.bin` → `no saved error record found; nothing written`。
- 结论：开机错误页不是 SNOR_USER 里的保存错误记录造成的。

## 2. 已确认：开机 1.74 s 的开关输入扫描链路

- `0x803632C`（开关表 0x804F630，66 行/29 enabled）**只在初始化时被调用 1 次**（z63log mcall 5 s 计数 = 1）。
  - 它先 `memcpy(0x20013d80, 0x20013d30, 0x28)`（调用点 0x803633b，mcall 命中），再用 29 行表把 4 组 src 位映射成 state 字节 0x20013e48..0x20013e8b。
  - 之后把 0x20013d80..0x20013da8 的多个 0x28 块 memset 清 0（0x80362ef 等）。
- 4 个输入读取器（0x8036f18 → 0x8034688 / 0x8034768 / 0x8034720 / 0x8034640）各读一张 12B 表：
  - `0x08050558` 13 项（→0xa321，默认），`0x080505f4` 5 项（→0x11），`0x0805063c` 4 项（→4），`0x08050630` 1 项（→0）。
  - 每项 `{u8 type=(port<<4)|pin, u8 level, u16 pad, u32 mask, u32 extra}`；读数等于 level 时 `result |= mask`。
  - 结果写 [0x2001af48]=0xa321、+4=0x11、+0x10=4；0x20013d30 块可见 +4=0xa321、+8=0x11、+0x18=4、+0=0x2000。
- 单 pin 按下的 state 索引（sim 用 4 张表 + 29 行 state 表；与运行期一致）：
  - 0x25 PC5 → state 0（电源开关，低=开）；0x61 PG1 → state 2（快门半按）；0x6d PG13 → state 3（快门全按）；
  - 0x62 PG2 → state 11（AF-ON 候选）；0x1f PB15 → 66；0x50 PF0 → 67；0x55 PF5 → 39；0x07 PA7 → 64；0x11 PB1 → 65。
  - 其余 state（0x20013d90 的 19-bit 词，如 4,6,7,8,...）还没有来源 → 属 I2C1 4 个 device（未解）。
- 默认（无 mcu-pins）时 2.4 s 的 state 字节 = state0,66,67 = 1（peek 实测）；state 0 的 mask 同时能被 0x60(PG0) 与 0x25(PC5) 置上（共享 mask），需注意。

## 3. 已确认：释放态输入需要 PC5 保持低（电源开）

- 把上面 4 张表的全部 pin 按 `level` 的反值驱动（视为 released）+ C5=0（电源开关保持 on）→ 2.8 s state 数组只剩 state0=1。
- 若把 C5 也置 1：相机在 ~8 s 自己关断（`Z63_POWER: the EXPEED dropped its power-hold line`）。→ PC5=1 是 power off。
- 这个 released 态下屏幕仍是 Err 错误页（两个 hash 每秒交替：`84adbe84e6da` 带 M 图标版 / `1a5a1a84d29c` 原版）；错误页不因此消失。

## 4. 已确认：QMP 运行期 qom-set mcu-pins 按快门可清 Err 进入取景就绪

- 用 qseq.py 起机（released+poweron 的 mcu-pins），t=10 s 时 `qom-set /machine mcu-pins` = 同串但 G1=0,G13=0（快门半按+全按）。
- ~t=22 s 屏幕从 Err 变成正常拍摄 HUD：hash `7c384d46984d`，画面 `runs/seq_press2/frame.png`（M 模式、DOF OFF、i、闪光、-E- 测光框）。
- 说明：`z63_prop_set_mcu_pins` 的运行时分支（`if (s->real_mcu_built) z63_stm32_pins(...)`）在 Z50II 机型上可用。
- 注意：`-machine ...,mcu-pins=...` 的值里逗号要在命令行双写为 `,,`；qom-set 的 value 是裸值（不带 `mcu-pins=` 前缀）。

## 5. 复现命令与证据文件（.local 仅本地）

- 构建：`wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12`
- `.local/m1-4/qrun.py`: QMP 起机跑 N 秒（含 qmp_capabilities → cont → quit）。
- `.local/m1-4/qseq.py`: 每秒打印 frame hash；到 t_event 时 qom-set /machine mcu-pins。
- `.local/m1-4/runs/seq_press2/`（成功：t=10 按快门 → t=22 取景）；`runs/relpon_peek/out.txt`（released 态 state=state0）；`runs/watch1,2,3`（0x20013d80/0x20013d30/0x2001af48 写点）；`runs/callmem2/log.txt`（memcpy/memset mcall）。

## 6. 未完成 / 下一步
- I2C1 4 个 device 的从机地址：25 s 的 I2C1 寄存器 watch 只看到 CR2=0x32（clock 芯片，与 z63 相同）；未见其它地址 → 需另查 device 对象字段或看 >25s。
- state index → 实体按键名（MENU/OK/上下左右/DISP/i/PLAY/DELETE/半按/全按）还没确认；EXPEED 的 ID_SW 名字表 0x40160000+0x2833154 已找到但和 state index 的关系未证。
- 错误页的 error code 来源还没定（z63log 的 error hook 未装；SNOR 无记录；released 仍有 error 页）。
- Z50II 专用 mcu-keys 表 / 走 QMP mcu-keys 的验证未做（当前用 qom-set mcu-pins 达成）。

## 7. 第 2 轮追加（I2C1 / 名字表）

- 25 s I2C1 寄存器 watch：CR2 只写 0x32 → 只有 0x32（时钟芯片）在 boot 被访问；DR 序列 0x64→0x10→0x65。
- QEMU stderr I2C NACK 只有 bank3 0x38 / bank0 0x38（IMU 探测，见 nikon-z63-imu.h）。
- 4 个 I2C1 device 对象其实是 4 个 service 对象（RtcExSvc / SbCtlSvc / BatChFlg / BatPdFlg），不是 4 个从机地址。
- EXPEED ID_SW 名字表 0x42993154（96 条，40B：name[36]+mask）已解析；“bank+bit”与“表序号”两种猜测都不 matched。

## 8. 第 3 轮：PF 矩阵线索

- 读 zf-matrix.h：Zf 用 PF 行输出/列输入扫描（menu row1 PF1→PF10 logical37, nav row3, lever row4），OK 走 PG10 direct。
- Z50II GPIOF moderate 实测: pin1..6,12 输出; pin7..11 输入+上拉; idr 0x2f9f → 同构 (更多行/5列)。列读取 helper 0x8025778，4 个 caller = 4 组 contact 检查。
- 错误码: 见 NOTES.md round3；SNOR 无记录，z63log 稳定态 4 种 signature，按快门后 burst 但无 0x3a/0xbe 同型；候选 mod=0x42 lvl=1 code=0x43cb from 0x40f1b15c 未证。

## 9. 第 4 轮：PF 矩阵行列→state 实测表

- GPIOF ODR 扫描: 0x001e→清 bit1/2/3/4 轮流（行=PF1..PF4）；列=PF7..PF11 上拉输入。
- 单列拉低实测: F7→{8,17,30,40}; F9→{4,16,35,38}; F10→{15,25,29,36}; F11→{6,26,34}; F8→{32,7,18,31} (推)。
- 全表: PF1 [30,32,38,29,6] / PF2 [8,7,4,25,26] / PF3 [17,18,16,15,34] / PF4 [40,31,35,36,-]（列 PF7..PF11）。
- zf-matrix 同名对位: PLAY30 i32 DISP38 MENU29; UP17 DOWN18 LEFT16 RIGHT15; DELETE31 ZOOM_IN35 ZOOM_OUT36。
- OK: G10=0 → state63。半按=2 全按=3。