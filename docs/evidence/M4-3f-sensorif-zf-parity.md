# M4-3f · `zf-qemu` `Z9_1508_GROUP` & `SENSOR-IF` Zf-Only Parity Spec

Pure source audit across `zf-qemu` and `z502-c103-qemu` (no binary reads, no existing files modified). `nikon-z502-c103` inherits `nikon-z63` (`qemu/hw/arm/nikon-z502-c103.c:57-59`), not `nikon-zf`, so every `object_dynamic_cast(..., "nikon-zf")` check evaluates to `NULL` on Z50II.

## 1. `Z9_1508_GROUP` Unmodeled Output Path (`nikon-z63-z9lab.c`)

- **Trigger (`zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c:20519-20547`)**: Guest writes a 15-bit lane bitmap (`& ~0x7fff == 0`) to `0x15083408` (group `0` = START) or `0x15083418` (group `1` = STOP), stored in `s->event_group_1508[group]` (readback at `:19432-19435`), then strobes `value == 1` (size 4) to `0x1508340c` (group `0`) or `0x1508341c` (group `1`) (quiescent `0` readback at `:19436-19439` when `event1508_group_model=on`).
- **How `zf-qemu` models outputs**:
  - With `event1508_group_model=on` (`:20527`), the strobe latches `s->event_group_latched[group] = s->event_group_1508[group]` and increments `s->event_group_requests[group]`.
  - When any of `event_secondary_timing_model`, `event_output0_boundary_model`, or `event_programmed_clock_model` is on (`:20530-20542`), it consumes `s->event_group_1508[group] = 0`, updates `s->event_output_group_running` (`|=` for group `0`, `&= ~` for group `1`), and invokes `event_secondary_timing_update(s)` (`:7089-7104`, ch1 timer → `event_pending_1508 |= 2`, GIC INTID `0xfe` / SPI `0xfe-32` at `:21965,23591`) and `event_front_boundary_update(s)` (`:6976-6994`, ch0 timer → `event_pending_1508 |= 1` + optional `event_global0_pending |= 0x80`).
  - With `event_programmed_clock_model=on` (`zf-qemu/qemu/hw/arm/nikon-expeed-programmed-clock.h:11-55`), each `event_timing_expire` tick (`nikon-z63-z9lab.c:7274-7276`) runs `programmed_clock_tick(s)`, ANDing `programmed_clock_configured_mask(s)` (ch `2..14` with `(c[7] & ~0x20) == 0x06011000`), `event_control_1508[3]`, and `event_output_group_running` to set `event_pending_1508 |= (1u << ch)` and assert `event_channel_irq` (INTID `0xfe`).
- **Why Z50II logs 12 `Z9_1508_GROUP` lines (`M4-2p`)**:
  1. `fprintf(stderr, "Z9_1508_GROUP group=%u bitmap=%x (unmodeled output)\n", ...)` at `nikon-z63-z9lab.c:20544-20545` is **unconditional** on every `0x1508340c`/`0x1508341c` strobe—even though `z63_z9lab_default_props` (`nikon-z63-z9lab.h:174,205`) already sets `event1508-group-model=on` and `event1508-secondary-timing-model=on` (causing `:20534` to clear `event_group_1508[group]` to `0` before printing).
  2. Functionally, `z63_z9lab_default_props` (`nikon-z63-z9lab.h:148-243`) **omits** `event1508-programmed-clock-model=on`, so group START/STOP strobes update `event_output_group_running` for ch `2..14`, yet `programmed_clock_armed_mask(s)` always returns `0` (`nikon-expeed-programmed-clock.h:28-31`) and ch `2..14` never assert INTID `0xfe`.

## 2. Explicit `nikon-zf`-Only Gates (`SENSOR-IF` / `DEV199` / `zf_still` / Clocks)

| Gate Location (`zf-qemu/qemu/hw/arm/...`) | Guard Condition | Enabled Scope (Excluded on `nikon-z502-c103`) |
| --- | --- | --- |
| `nikon-z63.c:4874-4906` | `object_dynamic_cast(..., "nikon-zf")` | `SENSOR-IF` (`0x15080000`) 46 extra modelled words (retention only): `0x00d0, 0x00d4, 0x00e0, 0x00ec`, `0x10a8..0x10b4` (4), `0x1280..0x12fc` (32), `0x133c, 0x1340`, `0x3420..0x342c` (4). |
| `nikon-z63.c:4986-4995` | `object_dynamic_cast(..., "nikon-zf")` | `DEV199` (`ISP-APB-DEV-0x199`) 1458 config words via `zf_isp199_config_offset_verified(off)` (`nikon-zf-isp199-config.h:8-16`: `0xb8..0x704`, `0x7e4..0x814`, `0x900..0x14f0`, `0x1a00..0x1d3c`, `0x1e00..0x1f0c`). |
| `nikon-z63-z9lab.h:651-702` + `nikon-z63.c:5358-5374,5916-6122` | `zf-multi-io-counter` / `zf-statistics` setters require `"nikon-zf"` | `zf_mio_only_init` statistics bundle: **`event1508-programmed-clock-model=on`** (`:691`), `z63-lv-frame-done=on` (`:692`), `raw-pipeline-input-pair-model=on` (`:699`), `statistics-model=on` (`:701`). |
| `nikon-z63-z9lab.h:703-708` + `nikon-z63.c:6248` | `zf-still` setter requires `"nikon-zf"` | `zf_mio_only_init` still bundle: `zf-native-still-source=on`, `zf-frame-gpio=on`, `zf-mio-capture=on`, **`primary-d980-live-single-model=on`**, `primary-preview-reset-model=on`, `primary-reset-idle-stop-model=on`, `primary-reset-queued-start-model=on`, `event1508-secondary-timing-model=on`, plus video pipeline props. |

*Delta vs Z50II `z9-capture=on` (`nikon-z63-z9lab.h:148-243`)*: Z50II already inherits `event1508-group-model=on` (`:174`) and `event1508-secondary-timing-model=on` (`:205`), but lacks `event1508-programmed-clock-model=on`, `primary-d980-live-single-model=on` (required by `qemu/still-0059-0060.patch:40-41`), `raw-pipeline-input-pair-model=on`, `zf-frame-gpio=on`, `zf-mio-capture=on`, and the 46 `SENSOR-IF` / 1458 `DEV199` Zf words.

## 3. Minimal Portable Patch Design Spec for Z50II (Z63/Zf Untouched)

Apply only the subset confirmed by `M4-3c` (zero guesswork, keeping `nikon-z63` and `nikon-zf` behavior identical):

1. **Zero-rebuild `M4-3c` probe**: test `sio-sink=9:8:7` via `--extra-machine-opt sio-sink=9:8:7` (`tools/launch_z502.py:386-389`, overriding `nikon-z63.c:5682`). Note `z63_z9lab_init` (`nikon-z63-z9lab.h:625-627`) replaces `z63_z9lab_default_props` completely when `z9-capture-props` is non-empty, so CLI probing of `event1508-programmed-clock-model=on` / `primary-d980-live-single-model=on` must either pass the full default string + additions or use Patch 2 below.
2. **Z50II `z9lab` prop append (`qemu/z502-dx-sensor.patch` or new `qemu/z502-sensorif-parity.patch` → `nikon-z63-z9lab.h:620-631`)**: in `z63_z9lab_init()`, when `!(props && *props)` and `object_dynamic_cast(owner, MACHINE_TYPE_NAME("nikon-z502-c103"))`, append only the `M4-3c`-proven props (e.g. `event1508-programmed-clock-model=on;primary-d980-live-single-model=on`, and `zf-frame-gpio=on;zf-mio-capture=on` only if exposure-sync requires them) to `z63_z9lab_default_props`.
3. **Z50II `SENSOR-IF` / `DEV199` word admission (`qemu/z502-sensorif-dump.patch` → `nikon-z63.c:4874,4986`)**: only if `M4-3c` logs unmodeled writes in those ranges, add a Z50II-scoped `if (object_dynamic_cast(OBJECT(machine), MACHINE_TYPE_NAME("nikon-z502-c103")))` block admitting only C1.03-observed offsets (do not relax Z63/Zf checks).
4. **Z50II `sio-sink` default (`qemu/hw/arm/nikon-z502-c103.c:44`)**: if `M4-3c` confirms SIO 7 unblocks a stall, add `object_property_set_str(obj, "sio-sink", "9:8:7", &error_abort);` in `z502_instance_init()` (leaving `nikon-z63.c:5682` at `"9:8"` for Z63/Zf).
5. **`Z9_1508_GROUP` log handling (`nikon-z63-z9lab.c:20544`)**: optional cosmetic cleanup only—guard the `(unmodeled output)` `fprintf` on `!(s->event1508_group_model && (s->event_secondary_timing_model || s->event_programmed_clock_model))` (or print `s->event_group_latched[group]` as modelled) so active ch `2..14` clocks do not false-positive parser anomaly thresholds.
