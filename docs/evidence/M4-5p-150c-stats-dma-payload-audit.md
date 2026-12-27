# M4-5p Audit: 150C & `Z9_STATISTICS_DMA` Payload / Gating

- **Scope**: Pure cross-repo source audit of `zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c`, `z63-qemu/patches/0024*..0038*`, and `z502-c103-qemu/qemu/`.
- **Verdict**: `Z9_STATISTICS_DMA` writes **real, non-zero, static Bayer-derived 30×12 `uint16` block means** (720 B/record into 1536 B slots, leaving `+768..+1535` untouched). There are **zero** `is_zf`, `is_z63`, `6048`, or `4032` gates in `150C`/`Statistics`; behavior is gated by `z63_vd_statistics`, `z63_still`, and `z502_dx_sensor`.

## 1. `Z9_STATISTICS_DMA` Payload & Descriptor Registers

| Aspect | Exact Behavior | Source (`file:line`) |
|---|---|---|
| Payload source | `statistics_load()` precomputes 12×30 rounded Bayer averages from `NZ9RAW1` into `uint16_t statistics_means[12][30]` (static across all frames/records) | `nikon-z63-z9lab.c:9823-9860` |
| DRAM write layout | For `n=0..records-1`, `y=0..11`: writes 60 B (`30×uint16 LE`) at `target + n*1536 + y*64` (720 B/rec); row tail (`+60..+63`), slot second half (`+768..+1535`), and lanes `0, 2..15` are untouched | `nikon-z63-z9lab.c:9786-9807` |
| Guest addr & bank | Latched from `0x150d0000` bank 0 on `0x150c0064` bit 3; `bank = r[0x33c/4]&1` picks `0x150d0350/54` (b0) or `0x370/74` (b1); `target = encoded - 0x400000000` (`>=0xa00000000`, 32 B aligned, `encoded>>34==3`) | `nikon-z63-z9lab.c:1143-1173`, `9773-9777`, `9792-9794`, `12104-12112` |
| Count, stride, gates | `records = r[0x348/4]+1` (1..256); strict stride `r[0x3a8/4]==1536`; strict format `0x310==3`, `0x314==1`, `0x340==1`, `0x344<=1`, `0x34c==0`; mismatch silently increments `statistics_rejects` (no DMA/IRQ) | `nikon-z63-z9lab.c:9778`, `9790-9798` |
| Completion & IRQ | Sets `statistics_pending=0x20` (`0x150c0210` bit 5), updates GIC SPI `0x106` via `0x150c020c` bit 5; logs only first 4 frames (`statistics_frames <= 4`) | `nikon-z63-z9lab.c:9342-9348`, `9808-9820`, `23559` |

## 2. `0x150c0000..0x150c0fff`, Timing & Machine/Geometry Gating

| Item | Behavior & Gating | Source (`file:line`) |
|---|---|---|
| `020c`/`0210`/`0214` | `020c` stores Group-1 IRQ enable mask & calls `engine150c_stop_irq_update()`; `0210` = `raw & mask` (W1C clears `statistics_pending`, increments `statistics_acks`); `0214` = raw. No overflow/error bits modeled; `statistics_tick()` does not gate DMA on `020c` bit 5. | `nikon-z63-z9lab.c:9743-9747`, `10083-10088`, `11718-11756`, `15287`, `20123-20132` |
| `z63_vd_statistics` vs timer | Default `true` (`0024` patch): deletes 33.3 ms `statistics_timer`; fires `statistics_tick()` only on `event_timing_expire()` (`0x1508` groups 0 & 3 active), deferring via `statistics_owed` if pending. | `nikon-z63-z9lab.c:7235-7241`, `9749-9768`, `23694`; `0024*.patch:419-434` |
| Bounded reset (`0014`/`0000`/`0004`) | Stage 1→2 clears `engine150c_active = latched = 0` and `statistics_pending = 0` (leaving `statistics_owed` uncleared). `z63_still=on` relaxes `raw_quiescent`, retains all `configured` (`~0u` vs `0x401e`), and `still-0059-0060` clears `event_control_1508[0] &= ~1`. | `nikon-z63-z9lab.c:11270-11417`; `0037*.patch:96-172`; `still-0059-0060.patch:73-76` |
| `is_zf` / `is_z63` / `6048×4032` | **Zero** occurrences of `is_zf`, `is_z63`, `6048`, or `4032` in `nikon-z63-z9lab.c`. `statistics_load()` reads `w,h` from `NZ9RAW1`; `z502_dx_sensor` only enforces `5600×3728` 14-bit RGGB + DX D980 pitch. `zf_native_upper_frame` only admits `0x150c0204` bit 6 W1C. | `nikon-z63-z9lab.c:9832-9859`, `11723`; `z502-dx-sensor.patch:25-35`, `84-93` |
| Shared `+0x210` b29-31 | `z63_z9lab_150c_frame_end` (b29/30; `combined` gate removed in `mcu-0058`) and `z63_path2_end` (b31) share `020c`/`0210` with statistics bit 5. | `nikon-z63-z9lab.c:23020-23083`; `mcu-0058.patch:106-116` |

## 3. Hypotheses: Why Z50II Exits `150C` state3 After 3–4 ACKs

1. **Incomplete/static `0x150d` payload trips AE/state3 exit**: `statistics_tick()` populates only the first 720 B of static 30×12 Bayer means on lane 1, leaving `+768..+1535`, lanes `0, 2..15`, and `0x150d1200..1210` readback unmodeled (`nikon-z63-z9lab.c:1116-1117`, `9786-9807`). After 3–4 identical/half-populated stat frames, Z50II's AE/metering state machine can treat stats as invalid or finish warmup, issue bounded reset, and exit state3 without re-enabling `0x150c020c` bit 5.
2. **Bounded reset halts `1508` VD timing or post-reset descriptor hits silent reject**: With `z63_vd_statistics=on`, `statistics_tick()` runs only on `event_timing_expire()` (`7235-7241`, `9754-9762`); `still-0059-0060.patch:73-76` clears `event_control_1508[0]` bit 0 at reset stage 1→2 when `z63_still=on`, stopping VD ticks if firmware does not re-enable group 0. Alternatively, if post-reset Z50II `0x150d` lane 1 uses a DX stride (`!=1536`) or mode/format word outside `r[0x310/314/340/344/34c]`, `statistics_tick()` silently bumps `statistics_rejects` (`9790-9797`) without raising bit 5.
3. **Post-reset `0x150c0064`/`0x150c0008` re-arm fails admission**: Bounded reset clears `engine150c_active` and `engine150c_latched` (`11370`), while `statistics_active()` requires `engine150c_active & 8` (`9745`). Any post-reset `0x150c0008` bit-3 enable without a fresh `0x150c0064` bit-3 commit (or before `0x150c0014=0x4f04f` clears `primary_reset_stage`) is rejected via `unknown_access` (`11971-11980`, `12146-12149`), keeping bit 3 inactive so firmware never re-enables `0x150c020c` bit 5.

## 4. Next Read-Only Telemetry Checks

- Check QMP `statistics-state` (`descriptor_rejects`, `cancelled_pending`, `frames`, `acks`) and `config150d-latched` immediately after the 4th ACK and bounded reset.
- Check stderr for `Z63_Z9LAB_MISS 150c state` / `unknown_access` on `0x150c0064`/`0x150c0008` and verify whether `event_control_1508[0]` bit 0 is re-enabled post-reset.
