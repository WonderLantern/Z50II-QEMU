# M4-7a Cross-Repo Audit: TENC `engine152c` `1 request / 0 jobs` (`0xe0000000`) & HE NEF Path

## 1. Root Cause: Why `engine152c` Stalls at `1 request / 0 jobs` on Z50II Default RAW
- **`0xe0000000` is a hardware NoC/FIFO endpoint (MIPU `151` -> TENC `152c`), never guest RAM** (`zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c:17720-17721`, `ycx81-z8-qemu/qemu/nikon-z8-lab.c:14227`). It is **not** caused by `z502-tenc.patch`'s 9 extra `Z63RegWindow` offsets (`nikon-z502-tenc.h:41-49`), because `z9lab` handles `0x152c0000..0x152c05ff` / `0x15ac0000..0x15ac00bf` when `engine152c-config-model=on`.
- **Cause A — `engine152c_request_start()` is a passive latch only**: When Z50II starts still HE capture (`c[0x52c/4]=1`, `c[0x530/4]=1`, `0x152c0008=1`), `zf-qemu` (`nikon-z63-z9lab.c:17840-17869`, `17926-17929`) and `z63-qemu` (`0026-...patch:3723-3750`) only set `engine152c_request_pending=true; engine152c_requests++` with zero DMA/IRQ; `get_engine152c_request_state()` (`nikon-z63-z9lab.c:17888-17889`) hardcodes `"jobs":0,"pixel_bytes":0,"completion_events":0`.
- **Cause B — MIPU `151` rejects `0xe0000000` side-output, killing previews + RAW**: On HE RAW, `engine151` inst 0 sets `c[0x21c/4]=3` (`raw_side`) and `raw_out=0xe0000000`. `zf-qemu`'s `engine151_raw_output_ready()` (`nikon-z63-z9lab.c:13573`) rejects `out < 0x840000000`, so `engine151_capture_pixels()` (`:13658`) returns `false` before starting inst 0. Neither NV16 preview planes (`:13697-13700`) nor `engine15e2` notifications (`:13737-13738`) run -> **3 zero-length JPEG previews + `StripByteCounts=0`**.
- **Cause C — Missing stream IRQ `0x10b` & stub HE coder**: `z63_z9lab_default_props` (`nikon-z63-z9lab.h:208-210`) omits `engine152c-stream-model=on`, leaving `engine152c_stream_irq` (INTID `0x10b`, `nikon-z63-z9lab.c:23633-23635`) unwired; `hw/arm/meson.build:44-45` links `nikon-he-runtime-absent.c:22-29`, where `wl_he_encode14()` always returns `0`.

## 2. Cross-Repo Comparison: How Valid Non-Zero NEFs Are Produced

| Repo | NEF RAW Path | Exact `file:line` Evidence | HE Still (`0xe0000000`) |
|---|---|---|---|
| `z63-qemu` | MIPU `151` RAM packed14 (`out>=0x840000000`) -> `engine1540` frame-pass / F0 lossless14 (IRQ `0x130`/`0x131`) | `patches/0026-...:3723-3750`; `patches/0039-...:375`; `patches/0049-...:8643-8701` | No (`request` latch only) |
| `zf-qemu` | Same as `z63-qemu`: `engine151_raw_output_ready()` RAM copy (`:13701-13723`) -> `engine1540` (`:18839-18883`); `engine15e2` writes 3 JPEG previews | `hw/arm/nikon-z63-z9lab.c:13564-13579,13701-13738,17840-17899,18839-18883`; `nikon-he-runtime-absent.c:22-29` | No (`0xe0000000` rejected at `:13573`) |
| `ycx81-z8-qemu` | **Finite HE Still FIFO**: `151` accepts `out==0xe0000000` via `engine152c_he_ready()`, runs `wl_he_encode14()` into `engine152c_request_out`, fires IRQ `0x10b` bits `1|2` (`6`), then STOP `0x152c000c=1` -> bit `3` (`8`) | `nikon-z8-lab.c:14231-14282,14404-14419,18332-18375,18561,18599-18610,22622-22626,22880-22889`; `nikon-he-runtime.cpp:19-35` | **Yes** (`engine152c-he-still-model`) |

## 3. Minimal C Patch Specification (`z502-c103-qemu/qemu/z502-he-still.patch`)
Port Z8's `engine152c-he-still-model` onto `zf-qemu` (`hw/arm/nikon-z63-z9lab.c`, `nikon-z63-z9lab.h`, `meson.build`):

1. **State fields** (`hw/arm/nikon-z63-z9lab.c:803`):
   - Add `bool engine152c_he_still_model, engine152c_he_pending, engine152c_he_stop_pending, engine152c_he_stop_done;` and `uint64_t engine152c_he_jobs, engine152c_he_bytes, engine152c_he_acks, engine152c_he_stop_requests, engine152c_he_stop_events, engine152c_he_stop_acks;` (mirroring `nikon-z8-lab.c:877-880`).
2. **MIPU `151` -> TENC `152c` FIFO handoff** (`hw/arm/nikon-z63-z9lab.c:13563, 13573, 13701`):
   - Add `engine152c_he_ready()` and `engine152c_he_ack()` before `engine151_raw_output_ready()` (from `nikon-z8-lab.c:14231-14263`).
   - At `:13573` (before `out < UINT64_C(0x840000000)`): insert `if (out == 0xe0000000) { return engine152c_he_ready(s, c, source, inbytes, y, uv, plane); }`.
   - At `:13701` (`if (raw_side)`): split into `if (raw_side && raw_out == 0xe0000000)` calling `wl_he_encode14(input, inbytes, iw, ih, pitch, packet, cap)` -> `address_space_write(..., s->engine152c_request_out, ..., cap)` -> `s->engine152c_he_jobs++; s->engine152c_he_bytes += cap; s->engine152c_he_pending = true; s->engine152c_request_pending = false; s->engine152c_stream_pending |= 6; engine152c_stream_irq_update(s);` (from `nikon-z8-lab.c:14404-14419`), keeping `else if (raw_side)` for RAM RAW.
3. **TENC `152c` STOP (`0x0c`), W1C ack (`0x1c`), timer & QOM** (`hw/arm/nikon-z63-z9lab.c`):
   - `:17651`: `case 0xc: *mask = (s->video_backend_drain_model || s->engine152c_he_still_model) ? 1 : 0; break;`.
   - `:17750` (before `engine152c_stream_tick`): port `engine152c_he_source_drained()`, `engine152c_he_stop_control()`, `engine152c_he_stop_tick()` (`nikon-z8-lab.c:18332-18375`); call `engine152c_he_stop_tick(s);` at `:17754`.
   - `:17847`: add `s->engine152c_he_pending ||` to `engine152c_request_start()` guard.
   - `:17904`: prepend `if (engine152c_he_stop_control(s, addr, value, size)) { return true; }`; at `:17918` guard `(!b && (o==0||o==4||o==8) && value && s->engine152c_he_stop_pending)`.
   - `:17940-17945` (`o == 0x1c` W1C): handle bit3 `engine152c_he_stop_done` ack (and `timer_del` if `!engine152c_stream_copy_model`) + wrap bit2 ack with `if (!engine152c_he_ack(s, value) && ...)` (`nikon-z8-lab.c:18599-18610`).
   - `:21600`: add realize check requiring `engine152c_stream_model && engine151_raw_output_model && primary_d980_packed14_model` (`nikon-z8-lab.c:22622-22626`).
   - `:22600`: register QOM props `engine152c-he-still-model` (bool) and `engine152c-he-still-state` (str).
   - `:23636`: change timer init to `if (s->engine152c_stream_copy_model || s->engine152c_he_still_model)` (only arm `timer_mod` immediately if `engine152c_stream_copy_model`, per `nikon-z8-lab.c:22884-22889`).
4. **Enable default props & real HE encoder**:
   - `hw/arm/nikon-z63-z9lab.h:209`: append `"engine152c-stream-model=on;"` and `"engine152c-he-still-model=on;"` (wires INTID `0x10b` at `nikon-z63-z9lab.c:23633-23635`).
   - `hw/arm/meson.build:44-45`: replace `'nikon-he-runtime-absent.c'` with `ycx81-z8-qemu/qemu/nikon-he-runtime.cpp` (+ `nikon-he-forward.inc`, `nikon-he-public/`) and `#include "nikon-he-runtime.h"` in `nikon-z63-z9lab.c` so `wl_he_encode14()` emits valid HE/TicoRAW bitstreams instead of returning `0`.
