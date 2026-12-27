# M5-2b: C1.03 HSFC Internal Port Hardware Contract (Read-Only RE & TCG Trace)

- Branch `m5/hsfc-port-re-trace` (base `4630e0a`); inputs: stock C1.03 EG (`0x40160000`) & V1.1 combo EG; zero edits to `qemu/*.patch`, `project/roadmap.json`, or `dashboard/index.html`.
- Reproduce in WSL: `python3 tests/m5_hsfc_mmio_probe.py --sd-seed <empty-card> --nand-seed <nand> --mode C15 --json-out <out.json>` (compiles embedded read-only TCG plugin `hsfc_mmio_trace.so`; Windows check: `python tools/check_project.py`).

## 1. Upstream Launch Chain (`0x150c0008=0xff00`)

- `0x40cb0770` dispatches `0x422b0001/2/3` → `0x40cb07e4(w2=0x5 / 0x6 / 0x600004)` → `0x40cafb10` → `0x40c201c8` (`0x40c201e0: str w1, [x8, #8]`, LR `0x40cafb58`). Only `0x422b0003` enters `0x40caf908(w1=1)` to enable `0x150c020c` bits; `0x422b0002` (`0x6`) waits `0x3e8` ms on `0x0a0302cb60` bit `0x10` (satisfied in live run).
- In C15 `half`, `0x40caf884` → `0x40cafb10` → `0x40c201c8` executes three times with `x1=0x6 (x2=0x1)`, `0x59 (x2=0xc)`, and `0xff00 (x2=0xc)` — without calling `0x40caf908`, leaving `0x150c020c = 0xe0240048` (bits 26/28/5 masked).
- `0x40c201dc` mirrors `0xff00` to `0x150c0064`; `0x40c20324..0x40c20698` configure 8 crossbar slots (`0x150c0070..0x150c013c`); synchronous drivers touch `0x1508` (`event1508`), `0x150c` (`0x150c0000..0x150cea04`), `0x150d` (`0x150d5000..0x150d9500`), `0x1514` (`0x40c0df90..0x40c0ed60`), `0x151c` (`0x151c000c..0x151c1e1c`), `0x1542` (`0x40c2788c/e58/c70`), and `0x1543` (`0x40c270b0` writes internal FIFO tokens `0x15431200=0xe0000000`, `0x15431208=0xe0000500`, plus DRAM pairs `0x15431210..0x1543123c`).

## 2. MMIO → GIC INTID → ISR → Event Flag / Buffer → Unlock Contract

| MMIO Base + Offset | Bits / Field | GIC INTID (SPI) | ISR VA | Target Flag / Buffer | Unlock Condition |
| --- | --- | --- | --- | --- | --- |
| `0x150c0008` | `0x0100..0x8000` (bits 8–15, `0xff00`) | `0x106` (SPI `230`) | `0x40c1fd64` | `0x0a0302cb60` via `0x40caead4` | Unit enable; `0x40caf908` maps bits 8–15 to grp0 b24 / grp1 b13,15,17,20,23,26,28 |
| `0x150c020c/210` | b26 (`0x04000000`, unit `0x4000` D980) | `0x106` (SPI `230`) | `0x40c1fd64` | `0x0a0302cb60` b30 (`0x40000000`) | W1C `+0x210`; currently masked out of `0xe0240048` during C15 `half` |
| `0x150c020c/210` | b28 (`0x10000000`, unit `0x8000`) | `0x106` (SPI `230`) | `0x40c1fd64` | `0x0a0302cb60` b31 (`0x80000000`) | W1C `+0x210`; currently masked out of `0xe0240048` during C15 `half` |
| `0x150c020c/210` | b5 (`0x20`, stats) / b29,31 (`0xa0000000`) | `0x106` (SPI `230`) | `0x40c1fd64` | `0x0a0302cb60` b21 (`0x200000`) | Only `0xa0000000` observed in C15 `half` (90×); b5 masked |
| `0x150c024c..0x324` | IRQ groups 3–5 (`0x41030002..0x41030005`) | `0x107..0x10a` (SPI `231..234`) | `0x40c1fea0/ff10/ff9c/2000c` | `0x0a0280d6a8` callbacks | W1C each status word and invoke registered callback |
| `0x152c0000 +0x1c` | `0x700` (b8–10); clock `0x150c0010` b20 | `0x10b` (SPI `235`) | `0x40c30ee0` | `0x40cc07b0` → msg `0x42240001` → `0x0a03caa8e8` b7 (`0x80`) | TENC (`0x15ac` aux); `0x40cc0864`→`0x40c31264`; **0 accesses in C15** |
| `0x15300000 +0x1c` | `0x700` (b8–10); clock `0x150c0010` b21 | `0x10c` (SPI `236`) | `0x40c306f4` | `0x40cbfd30` → msg `0x42250001` → `0x0a03caa8e8` b8 (`0x100`) | TDEC (`0x15b0` aux); `0x40cbffbc`→`0x40c30728`; **0 accesses in C15** |
| `0x153c0000 / 15400000` | `+0x2c` mask `0x02020001` | `0x130 / 0x131` (SPI `272/273`) | `0x40c24c50` | `+0x44 |= 0x70000` | W1C `+0x2c` |
| `0x15420000 / 15c00000` | `0x15421xxx/2xxx/c018` + `0x15431200` | `0x6a` (SPI `74`) | `0x40c26094` | Internal FIFO `0xe0000000`/`0xe0000500` | Consumer of D980 `0xe0000000` tokens; 803R/803W (`1542`), 300R/620W (`1543`) |

## 3. Capture Entry Points, Wait Flags & Release Path

- **`0x40e745c8` (frame handoff, table `0x44d7e7d0`/`0x44d851e8`)**: requires `[x23+0x220]` (allocated by `0x40e744e8` via `0x41018634`, waiting `0x0a03caa924` mask `0x80000001`, `1000 ms`) and `[x23+0x540]`. Calls `0x40e52c74(cb=0x40e728a8)` → `0x40e7387c`, then waits **`0x0a03caa8e8` bit `0x100` (`3000 ms`)**.
- **`0x40e52c74` (TDEC/encode start)**: writes `0x42250001` + callback `0x40e728a8` to `0x0a0292a000`, posts to `0x0a03032940` (`0x40cbff60` → `0x40cbffbc` → `0x40c30728`). When `0x40e728a8` receives `0x42250001` (from INTID `0x10c` `0x40c306f4` → `0x40cbfd58`), it sets `0x0a03caa8e8` bit `0x100` (other codes: `0x421d0011→0x200`, `0x421f0021→0x40`, `0x42240001→0x80`, `0x422a0001→0x400`, `0x43010001→0x10`).
- **`0x406d42ac` (card write entry)**: invoked by `0x40e6f0ac` (`w0=0`, `0x406d5490`) and `0x40e6f288` (`w0=1`, `0x406d5944`) inside writer task `0x40e6f164` (gates on `[x23+0xc20]` queue depth, `0x0a03caadb0`, `[x24+0x4a0]`; signals `0x0a03caa924` bits `0x20`/`0x40` on slot completion).
- **`0x40e6fd14` (`a2_release`, inside `0x40e6fc28`)**: teardown path (not an ISR waiter); frees `R+0x540` (`0x4101f3e0`), `+0x270`, `+0x478`, `+0x480..0x498`, `+0x4a0`, `+0x4a8..` and sets `0x0a03caa924` bits `0x1/0x8/0x10/0x20/0x80`.

## 4. Live WSL C15 Probe Summary (`tests/m5_hsfc_mmio_probe.py`)

- `hsfc_mode=6`, `engine150c_active`: `ready=0x3f5f` → `half/released/final=0xff5f`, `D980=0`, `152c=0`, `JPEG=0`, `card=0 JPG/0 NEF`, `wait_timeouts=[]`, QEMU exit `0`.
- Call counts: `eng150c_ctrl=3` (`0x6`, `0x59`, `0xff00`), `ret_cb08ec=1` (`x0=1`), `isr_106_150c=15` (plus 102 `0x150c0210` reads across `pre`/`half`), `cap_err_log=75` (`0x1a`/`0x1b`/`0x38` active during `half` after `0x22(1, 0xc, 0x111111)`, stopping in `full`/`post`). Zero hits on `0x40e745c8`, `0x40e52c74`, `0x406d42ac`, `0x40e6fd14`, INTID `0x10b`, or INTID `0x10c`.
- MMIO blocks (`R / W / unique regs`): `1508_event` `528/856/165`, `150c_core` `693/5468/1225`, `150d` `582/3994/1760`, `1514` `67/81/8`, `151c` `59/4439/221`, `1542` `803/803/11`, `1543` `300/620/134`; **`152c_tenc`, `1530_tdec`, `15e2_jpeg`: `0/0/0`**.

## 5. Stock C15 (JPEG) vs V1.1 C15 (RAW-only, Pool 0x3E `0x41019104`)

- Byte diff between stock C1.03 EG and V1.1 combo EG confirms **0 changed bytes** in `0x40c00000..0x40c40000` (drivers/ISRs), `0x40ca0000..0x40cc2000` (`0x150c` / TENC / TDEC workers), and `0x40e50000..0x40e5f000`.
- V1.1 hooks only downstream of `0x40e52c74` + `0x0a03caa8e8` bit `0x100`: `0x40e74760` (`keep` → `0x401ac070`), `0x40e7476c` (`re_store` → `0x401ac0e8`), `0x40e6fd14` (`release` → `0x401ac15c`), and `0x40e7ca40`/`0x40e7cf5c` (`fill0`/`fill1`).
- **Conclusion**: **One shared internal-port hardware completion model unlocks both M5-2 (stock C15 JPEG) and M5-3 (V1.1 C15 RAW-only).** The missing link is the internal consumer path between `0x150c0008=0xff00` + D980/`0x15431200` `0xe0000000` tokens (`0x1542`/`0x1543` + `0x150c` internal stream) and the frame-ready producer that populates `[x23+0x220]/[x23+0x540]` and wakes `0x40e745c8`.
