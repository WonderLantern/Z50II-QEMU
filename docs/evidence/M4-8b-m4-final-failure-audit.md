# M4-8b Failure Audit: `0x902c41200` Unmapped & `HE=0` (`tmp_l5thklp`)

## 1. Why `0x902c41200..0x902c595fc` Triggered `Z63_UNMAPPED`
- **`zf-qemu/qemu/hw/arm/nikon-z63.c` memory map**:
  - Main DRAM: `Z63_DRAM_BASE = 0xA00000000ULL`, `Z63_DRAM_SIZE = 1024 * MiB` (`0x40000000`) -> **`0xa00000000..0xa40000000`** (`nikon-z63.c:371-372,4613-4615`; `0x800000000`/`0x860000000` aliases intentionally unmapped per `nikon-z63.c:312-325`).
  - Buffer Ext: `Z63_BUFFER_EXT_BASE = 0x840000000ULL`, `Z63_BUFFER_EXT_SIZE = 0x0c0000000ULL` (3 GiB) -> **`0x840000000..0x900000000`** (`nikon-z63.c:1544-1545,4650-4652`).
  - Catch-all `z63-unmapped` covers `0..0x1000000000` at priority `-1000` (`nikon-z63.c:4604-4606`). Its handler `z63_unmapped_read()` (`nikon-z63.c:1399-1423`) logs `Z63_UNMAPPED read` and requests `SHUTDOWN_CAUSE_GUEST_PANIC` (exit 3).
  - The entire **`0x900000000..0xa00000000`** band is unmapped.
- **`ycx81-z8-qemu/qemu/nikon-z8-lab.c` comparison**:
  - Main RAM at `0xa00000000..+ram_size` (`nikon-z8-lab.c:22771`); image banks `image_bank_ranges[]` = `{0x840000000,0x8adf8da00}`, `{0x8adf8dc00,0x8fff47400}` (`zr`: `{0x840000000,0x8fff47400}`, `nikon-z8-lab.c:102-113,22772-22783`).
  - `dma_ram_range()` (`22022-22051`), `engine151_raw_output_ready()` (`14277`), `engine151_capture_pixels()` (`14351-14353`), and `engine152c_request_start()` (`18485`) all hard-cap image addresses at `<= 0x900000000`.
- **Log evidence (`qemu.log:39943..64774`)**:
  - Immediately after SD card writes (`39900..39936`), `pc=0x040c196d4` issues 24,832 sequential 4-byte reads (`0x18400` = 99,328 B) across **`0x902c41200..0x902c595fc`**, which sits `+0x02c41200` (~44.25 MiB) above `Z63_BUFFER_EXT`'s `0x900000000` ceiling.

## 2. Why `D980=1, HE=0` (`qemu.log:33400..39950` vs `z502-he-still.patch`)
- **Upstream D980 + 153 + 152C all succeeded**:
  - `qemu.log:33423,33543`: `Z9_D980_INPUT` `arm` -> `dma` (`epoch=1, completed=1, frames=1`).
  - `qemu.log:34004-34005,34061`: `Z9_153_FRAME_PASS bank=1 source=8b178d000 target=8b178d000 bytes=36623872 geometry=5600x3728 stride=9824` (sets `primary_d980_last_physical=0x8b178d000`, `5600x3728`, `pitch=9824`).
  - `qemu.log:34069..34164`: `Z9_152C_CONFIG` programs `c[0]=0, c[4]=0, c[0x100]=1, c[0x104]=1, c[0x108]=0, c[0x52c]=1, c[0x530]=1 (codec=1), c[0x544]=0x2660 (9824), c[0x548]=0x15e0 (5600), c[0x54c]=0xe90 (3728), c[0x550]=d[0x44]=0x777400, d[0x14]=0x15e0, d[0x1c]=0xe90, d[0x48]=14 (+14 FIFO words at 34116..34129), in=0xe0000000 (34138-34139), out=0x8fe2c1600 (34146-34147; out+cap=0x8fea38a00 <= 0x8fff47400), d[0x38]=1, c[0x14]=1, c[0x404]=0, c[8]=1 (34164)`.
  - Because `34164` logged `Z9_152C_CONFIG bank=0 offset=8 value=1` (printed only after `engine152c_request_start()` returns `true`, `nikon-z8-lab.c:18585-18648`), `engine152c_request_pending=true` was armed. **Every 152C-side condition in `engine152c_he_ready()` (`z502-he-still.patch:90-105`) passes**, including non-overlap against `source=0x8b178d000` and NV16 `y=0x8c4a11e00`, `uv=0x8c5dc7e00` (`qemu.log:34972-34973`).
- **Exact failure point — `engine151` instance 0 START (`0x15100008=1`) rejected silently**:
  - `qemu.log:34343..34350`: `Z9_ENGINE1543_CONTROL base=0x15432000 value=0x103` (`34343`) -> `value=0x101` (`34349`) -> `Z9_1518_GATE instance=0 value=1` (`34350`).
  - Contrast live-view (`2999-3002`, `18021-18024`, `33435-33438`, `35332-35335`): `1543=0x101` is always immediately followed by `Z9_ENGINE151_START base=0x15140000` then `1518_GATE`. Here, **no `Z9_ENGINE151_START base=0x15100000`, no `Z9_151_CAPTURE_PIXELS`, and no `Z502_HE_STILL` occurred**; `ZF_JPEG` (`15E2`) never got `engine15e2_deferred_input_notify()` (`nikon-z8-lab.c:14457`) and cancelled twice with `jobs=0` (`qemu.log:34911,38457,39121`); `152C` never received W1C ACK (`offset=1c`) or STOP (`offset=c`) after `34164`.
  - In `engine151_write()` (`nikon-z8-lab.c:14917-14925`), `off==8` jumps to `goto invalid;` (before `ENGINE151_START`) and `s->compat=true` (`z502-dx-sensor.patch:152`) silences `unknown_access()` with zero log output. Because `engine151_capture_queue()` also returns `false` (`consumed_frame(0) != frames(1)`, `nikon-z8-lab.c:14478`), `0x15100008=1` failed in one of four unlogged gates:
    1. `engine151_control_ready(s,0)` -> `engine151_program_ready()` (`nikon-z8-lab.c:14097-14111`): `parameter_valid != ((1ULL<<46)-1)`, `c[0x1c/4]!=0x3f`, `c[0x260/4]!=0x1fff`, `c[0x264/4]!=0x3ff`, or param ptr `<0xa00000000` / `!dma_ram_range`.
    2. `engine151_capture_pixels()` (`nikon-z8-lab.c:14335-14358`): `c[0x200/4]!=0x10000`, `c[0x218/4]!=1`, `c[0x21c/4]` not in `{1,3}`, `c[0x220/4]!=19`, `iw/ih/pitch` mismatch, or `source`/`yaddr`/`uvaddr` outside `0x800000000..0x900000000` / `!dma_ram_range`.
    3. `engine151_raw_output_ready()` (`z502-he-still.patch:121-126`): `primary_d980_cache_format!=1`, `c[0x4a0/4]!=c[0x400/4]`, `c[0x4a4/4]|c[0x4a8/4]`, `c[0x4ac/4]!=1`, `c[0x4d0/4]!=c[0x430/4]`, or `raw_out!=0xe0000000`.
    4. `wl_he_encode14(...) != 1` (`z502-he-still.patch:139-143`): returns `false` before `Z502_HE_STILL` & `Z9_151_CAPTURE_PIXELS` without logging `encoded`.

## 3. Minimal Fix Spec (Single Incremental Ninja Rebuild)
1. **Map `0x900000000..0x940000000` (fixes `0x902c41200..0x902c595fc`)**:
   - In `zf-qemu/qemu/hw/arm/nikon-z63.c:1545` (or Z50II-only in `nikon-z502-c103.c`), extend `Z63_BUFFER_EXT_SIZE` from `0x0c0000000ULL` to `0x100000000ULL` (maps `0x840000000..0x940000000`, 4 GiB lazy RAM; leaves `0xa00000000` DRAM untouched).
   - If Z50II also places DMA/image buffers above `0x900000000`, extend `dma_ram_range()` (`nikon-z8-lab.c:22024-22034`) and the `0x900000000` upper checks in `engine151_capture_pixels` (`14351-14353`), `engine151_raw_output_ready` (`z502-he-still.patch:128`), and `engine152c_request_start` (`18485`) to `0x940000000` when `s->z502_dx_sensor` is set.
2. **Expose & unblock `engine151` `i=0` `HE=0` in `z502-he-still.patch` (`nikon-z63-z9lab.c`)**:
   - At `z502-he-still.patch:143` (inside `raw_side && raw_out==0xe0000000`), log `fprintf(stderr, "Z502_HE_FAIL encoded=%d iw=%u ih=%u pitch=%u cap=%u out=%" PRIx64 "\n", encoded, iw, ih, pitch, cap, s->engine152c_request_out);` before `return false;`.
   - At `engine151_write` `off==8` (`nikon-z8-lab.c:14918-14925` equivalent in `nikon-z63-z9lab.c`), before `goto invalid;` when `i==0`, log 1 line: `Z502_151_REJECT ctrl=%d pv=%" PRIx64 " c1c=%x c200=%x c218=%x c21c=%x c220=%x c400=%x c4a0=%x c4ac=%x raw_out=%" PRIx64 " fmt=%u` so the exact failing gate (1–4) is confirmed in 1 run, then relax only that verified Z50II-specific predicate under `s->z502_dx_sensor`.
