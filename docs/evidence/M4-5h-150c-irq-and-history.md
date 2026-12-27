# M4-5h: `engine150c_irq` GIC Wiring, `0x150c0210` Bit-5 (`0x20`) Paths & Patch History

## 1. Exact GIC SPI / INTID Wiring (`engine150c_irq`)
- **GIC instance**: `nikon-z63.c:81,1955-1974` creates `TYPE_ARM_GICV3` (`Z63_GIC_NUM_IRQ = 320`) and passes `s->gic` into `z63_z9lab_init()` (`nikon-z63.c:5375-5379`) or `zf_mio_only_init()` (`nikon-z63.c:5363-5373`).
- **IRQ binding**: `nikon-z63-z9lab.c:21823` (standalone) and `23559` (`z63_z9lab_init`) wire `s->engine150c_irq = qdev_get_gpio_in(gic, 0x106 - 32)` → **GIC SPI `230` (`0xE6`), ARM GICv3 INTID `262` (`0x106`)**.
- **Shared aggregation**: `engine150c_stop_irq_update()` (`nikon-z63-z9lab.c:9334-9350`) drives a single boolean `qemu_set_irq(s->engine150c_irq, !!(grp2 | grp1 | grp0))` across Group 0 (`+0x204 & +0x200`), Group 1 (`+0x210 & +0x20c`), and Group 2 (`+0x21c & +0x218`), then calls `statistics_update(s)` (`9348`).

### All Group 1 Bits Sharing `0x150c020c` (Enable) / `0x150c0210` (Masked Status + W1C) / `0x150c0214` (Raw)
| Bit | Mask | State Field(s) | Producer / Purpose | Exact `file:line` (`zf-qemu/qemu/hw/arm/`) |
|---|---|---|---|---|
| 5 | `0x00000020` | `statistics_pending` | Statistics DMA completion | `nikon-z63-z9lab.c:9344,9813,10084,11725,11754` |
| 13,15,17 | `0x0002a000` | `engine150c_direct_stop_pending1` | Direct stop (engines `0x200/0x400/0x800`) | `nikon-z63-z9lab.c:11432,11660,11725,11735` |
| 26 | `0x04000000` | `primary_d980_pending` / `direct_stop_pending1` | D980 single/stream or engine `0x4000` stop | `nikon-z9-d980.h:154`; `z9lab.c:11433,11728` |
| 28 | `0x10000000` | `engine150c_direct_stop_pending1` | Direct stop (engine `0x8000`) | `nikon-z63-z9lab.c:11434,11729` |
| 29,30 | `0x60000000` | `raw_primary_pending` / `raw_source_pending` | Primary path (eng 1/16) frame/source end | `nikon-z9-pixels.h:43-50,569-575`; `z9lab.c:23024` |
| 31 | `0x80000000` | `raw_primary_pending` | `z63-150c-path2-end` or `input_pair` end | `nikon-z63-z9lab.c:11727,11730,23066-23078`; `pixels.h:498` |

*(Group 0 `+0x204` bits `0x4/0x8/0x10/0x40/0x400/0x8000/0x100000` + direct stops and Group 2 `+0x21c` stop causes also OR onto INTID `0x106`, `nikon-z63-z9lab.c:9343-9347`.)*

## 2. Every Path Masking, Clearing, or Dropping `0x20` & Bit-31 Interaction
- **Direct `+0x20c` mask write**: Admitted at `nikon-z63-z9lab.c:15287-15291` (`mask = UINT32_MAX`, `20081,20123`) and re-evaluates IRQ (`20130-20132`). If guest clears bit 5 in `+0x20c`, `+0x210` masks bit 5 to `0` (`10085-10087`) and suppresses `engine150c_irq`, while `statistics_pending` stays `0x20` (still visible in raw `+0x214`, `10083-10084`), blocking `statistics_update()`/`statistics_tick()` (`9757,9763,9779`).
- **Only 2 clear paths**: (a) Guest W1C to `+0x210` with bit 5 (`11754-11756`: increments `statistics_acks`, clears `statistics_pending`, calls `engine150c_stop_irq_update()`), and (b) primary reset stage (`11378-11379,11394`: increments `statistics_cancelled`, zeroes `statistics_pending` **without** incrementing `statistics_acks`).
- **W1C rejection hazard**: `11731-11732` checks `if (size != 4 || (value & ~allowed)) goto invalid;` — a combined W1C write (e.g. `0x80000020` when neither `z63_path2_end` nor `raw_pipeline_input_pair_model` is on, or any unmodeled bit) rejects the **entire** write and drops the `0x20` ACK.
- **Bit-31 / shared-IRQ edge-vs-level hazard**: `engine150c_stop_irq_update()` outputs a single OR'd line (`9342-9347`). If INTID `0x106` is configured **edge-triggered** in guest GICD_ICFGR and any peer bit (e.g. `+0x210` bit 31 `z63-150c-path2-end`, bits 29/30, or `+0x204` bit 2) already holds `engine150c_irq == 1` when `statistics_tick()` sets `0x20` (`9813-9815`), `qemu_set_irq(..., 1)` emits **no 0→1 edge**; if the ISR already read `+0x210` and only W1C'd the earlier bit, `0x20` is stranded. On a level-triggered SPI, `engine150c_irq` remains asserted until `0x20` is W1C'd or masked in `+0x20c`.

## 3. Historical `z63-qemu` / `zf-qemu` Patch Audit (`z63-qemu/patches/`)
- **`0004-...patch:17472-17538`**: Imported Z9 `statistics_model` (33.3 ms timer, `statistics_pending = 0x20`, `+0x210` W1C).
- **`0024-...patch:53-56,109-110,162-170,193-201`**: Added `z63-vd-statistics` + `statistics_owed` (and `z63-150c-path2-end` bit 31 at `:21-23,98,211`). Off-tick frames missed statistics so lane 1 (`sub_40E7383C`) hung; `statistics_owed` defers 1 tick while `statistics_pending != 0` and drains in `statistics_update()` only after `statistics_pending == 0`.
- **`0027-...patch:4-18,34-38`**: Fixed an analogous `z63_raw_owed` stall (dropped owed RAW frame when group 0 stopped).
- **`0026`/`0049`/`0059`/`0060`**: Merged upstream Group 1 peers (`raw_source_pending`, `primary_d980_pending`) and quiescence checks; **zero patches in `0025..0061` ever fixed a `statistics_pending = 0x20` or `statistics_owed` deadlock**. (`zf_mio_only_init` at `nikon-z63-z9lab.h:666` sets `z63-vd-statistics=off`.)

## 4. Root-Cause Hypotheses for Frame-5 Freeze (`5 frames / 5 completions / 3 acks`, `pending=0x20`)
1. **Arithmetic proof of 1 silent reset**: Because `statistics_tick()` returns if `statistics_pending != 0` (`9779`), reaching 5 completions with only 3 ACKs and 1 pending (`0x20`) requires `statistics_cancelled >= 1` (`11378-11379`, primary reset cleared frame 4's `0x20` without ACK), then frame 5's `0x20` was never ACKed.
2. **Guest masked bit 5 in `+0x20c` (or disabled INTID `0x106`)**: After the frame-4/5 transition, guest clears `+0x20c` bit 5 (or GIC enable for INTID `0x106` / SPI 230), hiding `0x20` from `+0x210` and `engine150c_irq` while leaving `statistics_pending = 0x20` permanently stuck.
3. **Edge-triggered INTID `0x106` masking or W1C rejection**: Either (a) peer bits (`+0x210` bit 31/29/30 or `+0x204` bit 2) held `engine150c_irq` high during frame 5's `0x20` raise on an edge-triggered SPI, losing the edge, or (b) guest W1C'd `+0x210` with an unallowed bit (`11731`), dropping the `0x20` clear.
4. **Diagnostic next check (no binary edit)**: Log `+0x20c`, raw `+0x214`, `statistics_cancelled`, GICD_ISENABLER/ICFGR for INTID `0x106`, and any `unknown_access` on `+0x210` around frames 4–5.
