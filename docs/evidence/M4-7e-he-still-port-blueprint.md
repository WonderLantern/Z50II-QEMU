# M4-7e Blueprint: Porting `engine152c-he-still-model` + `nikon-he-runtime.cpp` to QEMU 10.2.4

## 1. Exact File List & `meson.build` C++17 Configuration

`zf-qemu/qemu/hw/arm/nikon-he-runtime.h` already matches `ycx81-z8-qemu/qemu/nikon-he-runtime.h` verbatim (declares `wl_he_encode14` and `wl_he_decode14`). Note that `nikon-z9-video-raw.h` (included at `nikon-z63-z9lab.c:17988`) links **both** `wl_he_decode14` (L101) and `wl_he_encode14` (L353).

- **Option A — Minimal encode-only (2 files, recommended for HE still-only)**:
  - `hw/arm/nikon-he-runtime.cpp` (strip `nikon-he-public/` includes; stub `wl_he_decode14` to `return 0;`)
  - `hw/arm/nikon-he-forward.inc` (pure C++17 STL; zero `nikon-he-public/` dependency)
- **Option B — Full verbatim runtime (35 files, enables `wl_he_decode14` too)**:
  - `hw/arm/nikon-he-runtime.cpp` + `hw/arm/nikon-he-forward.inc` (2 files)
  - `hw/arm/nikon-he-public/` (16 `.cpp` + 17 `.h` = 33 files):
    `nikon_he_{bayer,bit_reader,coefficient_decode,decode,dequantize,gcli_decode,gtli_table,idwt_horizontal,idwt_vertical,picture_header,precinct_decode,precinct_header,predecessor,predict_lut,subband_config,tile}.{cpp,h}` + `nikon_he_iqx_iqp_lut_data.h` (exclude `LICENSE.*` / `*.json` from compile list).

**QEMU 10.2.4 `meson.build` rules**:
- Root `qemu-10.2.4/meson.build:2` sets `cpp_std=gnu++11`, and `:81` only enables `cpp` when `host_os == 'windows'`. On Linux/WSL, `cpp` is OFF and `link_language` is unused.
- Patch `hw/arm/meson.build` (replace `'nikon-he-runtime-absent.c'` at L45; mirror `ycx81-z8-qemu/qemu/prepare_source.py:125-128`):
```meson
arm_ss.add(when: 'CONFIG_NIKON_Z63', if_true: [files('nikon-z63-z9lab.c'),
                                               dependency('libjpeg'), dependency('x265'), dependency('x264')])
if config_all_devices.has_key('CONFIG_NIKON_Z63')
  add_languages('cpp', required: true, native: false)
  z502_he = static_library('z502-he-runtime', files('nikon-he-runtime.cpp'), # + 16 nikon-he-public/*.cpp for Option B
                           override_options: ['cpp_std=c++17'])
  arm_ss.add(when: 'CONFIG_NIKON_Z63', if_true: declare_dependency(link_with: z502_he))
endif
```
- Because `add_languages('cpp', ...)` runs after root `meson.build:790`, C `warn_flags`/`qemu_cxxflags` are not forced onto C++ sources, `override_options` selects C++17, and Meson auto-links `libstdc++` into `qemu-system-aarch64` (`meson.build:4443`) with `--enable-werror`. Requires `g++` in WSL.

## 2. Function Signatures, Line Anchors & Struct Diffs (`nikon-z8-lab.c` → `nikon-z63-z9lab.c`)

**Type & Macro Renames (mandatory)**:
- `NikonZ8State` → `NikonZ9State`; `NIKON_Z8_LAB(obj)` → `NIKON_Z9_LAB(obj)`.
- All referenced `engine152c_*`, `engine151_*`, `primary_d980_*`, `engine150c_*`, `video_backend_*` fields **already exist with identical names** in `NikonZ9State`.
- **Compile blocker #1 (missing header)**: `nikon-z9-video-raw.h` (which includes `nikon-he-runtime.h`) is only included at `nikon-z63-z9lab.c:17988`. Add `#include "nikon-he-runtime.h"` before `engine151_capture_pixels()` (~L13564) or `--enable-werror` fails on `wl_he_encode14`.
- **Compile blocker #2 (missing helper)**: `primary_d980_channel_clock_ready(NikonZ9State *s)` (`Z8:7544-7557`) does **not** exist in `nikon-z63-z9lab.c`; port it right after `primary_d980_finite_input_owned` (`Z63:7218` — all 7 fields it reads exist in `NikonZ9State`).
- **Z8-only symbols to omit**: `z8_still` (`z63_still` in Z63), `z8_timed_single_model`, `native_mcu` (only appear in Z8-specific `primary_d980_live_source_retired` `Z8:7562` and `primary_live_photo_held_supplier` `Z8:12036`, not required by core HE still FIFO).

**Exact 9 Patch Anchor Sites** (apply on top of `still-0059-0060.patch` + `z502-dx-sensor.patch`):

| # | Symbol / Change | `nikon-z8-lab.c` | `nikon-z63-z9lab.c` | Notes |
|---|---|---|---|---|
| 1 | Add 10 `engine152c_he_*` fields to state struct | L877-880 | after L803 | `still_model, pending, stop_pending, stop_done, stop_{requests,events,acks}, jobs, bytes, acks` |
| 2 | `engine152c_he_ready(...)`, `engine152c_he_ack(...)` + hook in `engine151_raw_output_ready` | L14230-14263, L14275 | before L13564, L13573 | Add forward decl `engine152c_stream_irq_update(NikonZ9State *s)`; `if (out==0xe0000000) return engine152c_he_ready(...)` before `out < 0x840000000` |
| 3 | `wl_he_encode14` branch in `engine151_capture_pixels` | L14404-14420 | L13701 | `if (raw_side && raw_out==0xe0000000) { ... } else if (raw_side)` |
| 4 | `engine152c_register` `0xc` write mask | L18228 | L17651 | `*mask = (s->video_backend_drain_model \|\| s->engine152c_he_still_model) ? 1 : 0;` |
| 5 | `engine152c_he_source_drained`, `engine152c_he_stop_control`, `engine152c_he_stop_tick` + tick call | L18332-18375, L18381 | before L17750, L17753 | Call `engine152c_he_stop_tick(s);` right after `timer_mod` in `engine152c_stream_tick` |
| 6 | `engine152c_request_start` busy guard | L18476 | L17847 | Add `\|\| s->engine152c_he_pending` |
| 7 | QOM `get/set_engine152c_he_still_model`, `get_engine152c_he_still_state` + class properties | L18500-18526, L23835-23836 | L17870, L22598 | Register `engine152c-he-still-model` (bool) & `engine152c-he-still-state` (str) |
| 8 | `engine152c_config_write` STOP, lock & W1C `0x1c` ACK | L18561, L18577, L18599-18605 | L17904, L17918, L17939-17945 | Call `engine152c_he_stop_control`; block `o==0\|4\|8` if `stop_pending`; handle bit3 stop ACK + `!engine152c_he_ack(s,value)` |
| 9 | **Both** init paths: prerequisite check + `engine152c_stream_timer` creation | L22622-22626, L22884-22889 | `z9_lab_init` L21599/21849 **and** `z63_z9lab_attach` L23636 | **Critical**: Z50II uses `z63_z9lab_attach`! Create `engine152c_stream_timer` when `stream_copy_model \|\| he_still_model`; only `timer_mod` immediately if `stream_copy_model` |

## 3. `tools/build.py` & `tests/test_build.py` Sync Checklist

1. **`tools/build.py` `PATCHES` (L18-27)**:
   - Add `OVERLAY / "z502-he-still.patch"` (patches `hw/arm/meson.build` + `hw/arm/nikon-z63-z9lab.c`).
   - **Order constraint**: `tests/test_build.py:18-21` (`test_scanout_outputs_patch_is_last`) asserts `build.PATCHES[-1] == OVERLAY / "z502-scanout-outputs.patch"`. Insert `z502-he-still.patch` **before** `z502-scanout-outputs.patch` (or update that assertion).
2. **`tools/build.py` `sync_board(src)` (L86-96)**:
   - Add `"nikon-he-runtime.cpp"`, `"nikon-he-forward.inc"` to the `OVERLAY / "hw/arm"` copy list.
   - If using **Option B**, also sync `OVERLAY / "hw/arm/nikon-he-public/*"` (ensuring `(src / "hw/arm/nikon-he-public").mkdir(parents=True, exist_ok=True)`).
3. **`tests/test_build.py` (`python tools/check_project.py` pass criteria)**:
   - Update `test_board_sync` (L68-98) to create fixture files for `"nikon-he-runtime.cpp"`, `"nikon-he-forward.inc"` (and `nikon-he-public/` if Option B) before calling `build.sync_board(src)`, otherwise `FileNotFoundError` fails the test.
   - Add `test_he_still_patch_is_part_of_build` asserting `OVERLAY / "z502-he-still.patch"` is in `build.PATCHES` and `.is_file()`.
