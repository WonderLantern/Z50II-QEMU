# M1-4 DeepSeek 交付回执（交总控验收）

- 工单：`workpacks/M1-4-deepseek.md`（M1-4：验证 QMP 按键与半按/全按输入使相机自然进入拍摄就绪态）
- 等级：diagnostic_only（本地 fixture）· 2026-12-23 · 分支 `m1/inputs-and-clear-err`（worktree `../z502-c103-m1-4`，基线 main 51f933c）
- 结论文件：`docs/evidence/M1-4-inputs.md`（证据，含 §1–§9）

## 1. 新增/修改文件
- `docs/evidence/M1-4-inputs.md`（新增，证据草稿+追加 §§7–9）
- `workpacks/M1-4-deepseek-deliverable.md`（新增，本回执）
- `.local/m1-4/*`（本地分析脚本/日志：qrun.py, qseq.py, qseqk.py, peek2.c/libpeek2.so, libz63watch.so, zdis.py, sim_*.py, runs/*）

## 2. 核心结论（≤15 行）
1) SNOR_USER 无 saved error record：2 条 4d record(0x4954ec,0x8754ec) items 0x4a00..0x4a03=0；z63 snor_user_clear_error.py 输出 no saved error record found。
2) 开关输入链：0x804F630 66行/29 enabled → 0x803632C 在 1.74s 只调 1 次 → state 字节 0x20013E48..0x20013E8B；前后 memcpy(0x20013d80←0x20013d30,0x28) 后清零。
3) 4 张 12B 输入配置表 0x08050558(13)/0x080505f4(5)/0x0805063c(4)/0x08050630(1) 项={pinid=(port<<4)|pin, level, mask}；读 pin==level 时 result|=mask → 0x2001af48 → block 0x20013d30。
4) 19-bit 0x20013d90 = PF 矩阵：行 PF1..PF4 (ODR 0x001e 逐 bit 清), 列 PF7..PF11 (上拉输入)；列测: F7→{8,17,30,40} F9→{4,16,35,38} F10→{15,25,29,36} F11→{6,26,34} F8→{32,7,18,31}。
5) 全表 (列 PF7→PF11): PF1 [30 PLAY,32 i,38 DISP,29 MENU,6]; PF2 [8,7,4,25,26]; PF3 [17 UP,18 DOWN,16 LEFT,15 RIGHT,34]; PF4 [40,31 DELETE,35 ZOOM_IN,36 ZOOM_OUT,-]。
6) 直连: 半按=state2 (PG1), 全按=state3 (PG13), OK=state63 (PG10), AF-ON 候选=state11 (PG2), 电源=state0 (PC5, 低=开)。
7) released 态 = 所有配置 pin 取 level 的反值, 但 PC5 必须=0 (把 C5 置1 → 8s 内 power-hold 掉电); 此时 state 数组只剩 state0=1, 屏幕仍 Err。
8) 验证: released+poweron 起机, t=10s QMP `qom-set /machine mcu-pins` 补 G1=0,G13=0 → ~t=22~23s 屏幕变正常拍摄 HUD (hash 7c384d46984d, runs/seq_press2/frame.png)。
9) 同一时点 qom-set /machine mcu-keys 'full' → t=23s 同样进 7c384d46984d → QMP mcu-keys 走 z63 键名 full→PG13(+half→PG1) 的路径有效。
10) 错误码来源未定：z63log 的 code=0x3a/a=0xbe 同型行无; 稳定 error 态 signature 4 种 (含偶发 mod0x42 lvl1 code0x43cb from 0x40f1b15c); 按快门后 10.48s 有 burst。
11) 判因: 错误页不因 released (state0 only) 消失, 所以不是'全按下'造成; 按快门半/全按后消失=按快门是复位动作本身。

## 3. 本地验证命令及真实输出
- build: `wsl --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12` → 1996/1996, version 10.2.4
- released+poweron measured: `qrun.py ... relpon_peek 2.5` → state array = state0 only.
- `qseq.py ... seq_press2 30 <released pinesc> 10 '<released but G1=0,G13=0>'` → t=22..30 hash=7c384d46984d (viewfinder PNG).
- `qseqk.py ... seq_mcukeys_full3 30 <released pinesc> 10 'full' '' mcu-keys` → t=23..30 hash=7c384d46984d.
- `qseq.py ... seq_released 30 <released pinesc>` → 8s 时 power-hold drop 退出（PC5=1 的反例）.
- `qrun.py ... coltest_f7/f9/f10/f11 2.5` + peek → 列→state 表见 §2.4.

## 4. 剩余风险与建议下一步
- 错误码的精确来源尚未定（待：C1.03 的 camera-error 函数/error 变量；z63log 的 error hook 未移植）。
- 名字对位来自 zf-matrix.h 同名推理，未做每个键的 UI 实测（MENU 等未实际按键验证屏幕变化）。
- QMP 按键走 z63 的 mcu-keys 名字表，只有 half/full/af-on 等直接 GPIO 键生效；Z50II 专用 mcu-keys 名称表（PF 矩阵 19 键）尚未实现为 QEMU 模型。
- 未改动 qemu 源码（本轮仅诊断/规格）；下一步建议：ChatGPT 按 spec 实现 z502 PF 矩阵 contact 模型 + z50 mcu-keys。