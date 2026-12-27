# M4-5d · `Z9_150C` (`0` Processed) 与 `Statistics` (5 Frames / 3 Acks) 源码基线分析

基于 `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`（及同目录 `nikon-z9-pixels.h`）静态精读，核查 `M4-4h` 中 `RAW 1514` 持续增长（`43→95→148`）而 `Statistics` 冻结于 `5 frames / 5 completions / 3 acks`、`Z9_150C` 为 `7 start / 0 processed / 0 completion` 的成因与判定。

## 1. `Statistics` 冻结于 `5 frames / 5 completions / 3 acks` 的源码链路

`nikon-z63-z9lab.c` 中**无独立 `statistics_complete()`**，DMA 写入与完成事件均在 `statistics_tick()` 内联完成：

| 环节 | `file:line` | 关键条件与行为 |
| --- | --- | --- |
| VD 绑定开关 | `nikon-z63-z9lab.c:23323,23694` | `z63_z9lab_vd_statistics_on = true`，绑定到 `s->z63_vd_statistics` |
| VD 触发入口 | `nikon-z63-z9lab.c:7235-7241` | `event_timing_expire()` 仅在 `z63_vd_statistics && statistics_active(s)` 时推进；若 `statistics_pending != 0` 则置 `statistics_owed = true` 并**跳过** `statistics_tick()` |
| 活动门控 | `nikon-z63-z9lab.c:9743-9747` | `statistics_active()` 要求 `statistics_model && statistics_timer && (engine150c_active & 8) && !(engine150c_stop_requested & 8)` |
| 补发门控 | `nikon-z63-z9lab.c:9749-9768` | `statistics_update()` 在 `z63_vd_statistics` 下删除 33.3 ms 独立定时器，仅当 `statistics_owed && statistics_active(s) && !statistics_pending` 时补发 |
| DMA 与挂起 | `nikon-z63-z9lab.c:9770-9821` | `statistics_tick()` 入口再查 `!statistics_active(s) \|\| statistics_pending`（`:9779`）；校验 `config150d_latched` 失败则仅 `statistics_rejects++`（`:9790-9797`）；通过后写 12×30 均值并同步 `statistics_frames++`（`:9809`）、`statistics_pending = 0x20`（`:9813`）、`statistics_events++`（`:9814`），经 `engine150c_stop_irq_update()` 按 `engine_150c_init[0x20c/4] & 0x20` 拉高 `engine150c_irq`（`:9344,9815`）。`Z9_STATISTICS_DMA` 日志仅打印前 4 帧（`:9816-9820`） |
| W1C 应答 | `nikon-z63-z9lab.c:11754-11756` | Guest 写 `0x150c0210` 清 `0x20`：`statistics_acks += !!(statistics_pending & value)` 并清 `statistics_pending`，随后调 `engine150c_stop_irq_update()` 触发 `statistics_update()` 消费 `statistics_owed` |
| 复位取消 | `nikon-z63-z9lab.c:11370-11379` | `primary_bounded_reset_write()` 将 `engine150c_active = 0`（`:11370`），并 `statistics_cancelled += !!statistics_pending; statistics_pending = 0;`（`:11378-11379`） |

**`5 completions / 3 acks` 且冻结的精确解释**：
1. **为何 `acks (3) < completions (5)`**：`statistics_tick()` 严格单发（`statistics_pending != 0` 时无法产生下一帧，`:7236,9779`）。要出现 2 次未 ACK 差值，必然有**至少 1 次（至多 2 次）**挂起态 `0x20` 未经 `0x150c0210` W1C，而是被 `primary_bounded_reset_write()` 静默清零并计入 `statistics_cancelled`（`:11378-11379`）。
2. **为何停在 5 帧不再推进（两类直接停机条件）**：
   - **挂起未应答死锁**：第 5 帧置位 `statistics_pending = 0x20`（`:9813`）后，若 guest 屏蔽 `0x150c020c` bit 5（`:9344,10085-10087`）或不再对 `0x150c0210` 写 W1C `0x20`，则 `statistics_pending` 永不为 0，后续 VD 仅反复置 `statistics_owed = true`（`:7237`），完全锁死。
   - **单元 bit 3 (`150d`) 被停用/复位未重启**：guest 经 `0x150c000c` 置 `engine150c_stop_requested |= 8`（`:11687`）→ `0x150c0034` 清 `engine150c_active &= ~8`（`:11713`），或 bounded reset 清零 `engine150c_active`（`:11370`）后未再启动 bit 3（`:12156`），导致 `statistics_active(s)` 恒假（`:9745-9746`）。（若 bit 3 仍活且 `pending == 0`，则仅可能是 `config150d_latched` 校验失败导致 `descriptor_rejects` 递增，`:9790-9797`。）
3. **为何 `RAW 1514` 仍增长至 148**：`event_timing_expire()` 独立推进 `raw_pipeline_tick()`（`:7260-7265`，开关 `z63_z9lab_lv_frame_done_on = true` 见 `:23305,23693`）；`raw_pipeline_tick()`（`nikon-z9-pixels.h:220-295`）仅依赖 `z63_raw_owed`、`engine150c_active & 2`（`:287`）及 `1543/151/1518` 状态（`:293-294`），**完全不检查 `statistics_pending` 或 `engine150c_active & 8`**。

## 2. `Z9_150C: 7 start / 0 processed / 0 completion` 判定

- **LV 下完全正常，属于 QOM 硬编码常量，并非卡死。**
- `get_engine150c_state()`（`nikon-z63-z9lab.c:12199-12207`）仅读取真实计数器 `engine150c_commits` / `engine150c_starts`（在 `:12144,12174` 递增），而 **`"processed_jobs":0,"completion_events":0` 是写死在格式串里的字面量 `0`**（`:12205`），结构体 `NikonZ9State` 中根本不存在这两个字段；`Z9_150C_CONTROL` 日志亦无条件打印固定文案 `waiting for input, no DMA/completion`（`:12179-12181`）。
- 实际各通路完成事件分别记在各自子模型（`statistics_events`、`raw_primary_events`、`primary_d980_events`、`engine150c_stop_events`），**不会**回写到 `engine150c` 的 `processed_jobs` / `completion_events`。

## 3. 可执行结论（对 M 档快门速度 / AE 空白的影响）

- **`Z9_150C` (`0 processed / 0 completion`)**：**非故障（无害）**。不可作为 LV 或测光异常依据，无需修复。
- **`Statistics` (`5 frames / 5 completions / 3 acks` 冻结)**：**真实停滞，高概率阻塞 M 档 AE/测光与快门显示**。源码注释明确记录（`nikon-z63-z9lab.c:23308-23321`）：LV 帧作业 lane 1（`sub_40E7383C`）无超时等待曝光模块由 statistics 完成事件触发的 `0x40f0008` 帧结束通知，缺失 statistics 的帧将永不完成。
- **下一步核查（零改码）**：直接读取下一次 LV 运行的 QOM `statistics-state`（`pending`、`cancelled_pending`、`descriptor_rejects`）与 `engine150c-state`（`active & 8`）及 `0x150c020c` bit 5，即可一行区分是 `pending=0x20` 未 ACK 死锁、bit 3 (`150d`) 停用未重启，还是描述符被拒。
