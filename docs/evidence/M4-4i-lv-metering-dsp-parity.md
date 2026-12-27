# M4-4i: LV 4-Lane Completion, Metering & DSP Bus Window Parity (`z63-qemu` / `zf-qemu` vs `z502-c103-qemu`)

**Scope**: Pure cross-repo source audit (`z63-qemu`, `zf-qemu`, `z502-c103-qemu`). No firmware bytes, no binary reads, no existing files modified.

## Verdict: **100% CLEAN (NO Z50II PARITY GAP)**
`nikon-z502-c103` inherits `nikon-z63` directly (`qemu/hw/arm/nikon-z502-c103.c:57-62`, `parent_init` at `:29`) and gets **all 4 LV frame completion lanes, `z63-vd-statistics`, DSP IPCU/run-state, and full-DRAM DSP NoC bus windows** with **zero** hardcoded `6048×4032` FX dimensions/strides, **zero** missing NoC/DSP mappings, and **zero** Z63-only or Zf-only machine guards on the `z9-capture=on` mainline path.

## 1. LV 4-Lane Frame Completion & Metering (`5600×3728` DX Audit)

| Component / Lane | Default & Wiring (`zf-qemu` / `z502`) | Geometry / Stride & Machine Gate Check | Status |
|---|---|---|---|
| **Machine / `z9-capture` hook** | `nikon-z63.c:5375-5381, 6354-6355` loads `z63_z9lab_default_props` (`nikon-z63-z9lab.h:148-243`) | No `nikon-z63`/`nikon-zf` guard; `z502-c103` inherits identically. | **PASS** |
| **Lane 0 stg 2 (`engine150c-bit2-model`)** | Default `on` (`nikon-z63-z9lab.h:191`); pulsed on capture tick (`nikon-z63-z9lab.c:7252-7254, 9997-10009`); W1C `+0x204 bit 2` (`:11722`) | Dimension-agnostic; gated only on `engine150c_active & 2`. | **PASS** |
| **Lane 2 (`+0x210 bit 31`, `z63-150c-path2-end`)** | Default `on` (`nikon-z63-z9lab.h:200`, `nikon-z63-z9lab.c:23700-23705, 23751`); raised on boundary (`:23066-23083`); W1C (`:11730`) | Dimension-agnostic; gated only on `live & 4` and guest `+0x20c` bit 31. | **PASS** |
| **Lane 1 (`FRECT_LV` `engine1518[2]` b27/b29) & Lane 2/3 (`B0..B2` b12, RSZ `E` b0)** | `z63_z9lab_lv_frame_done_on = true` (`nikon-z63-z9lab.c:23305, 23693`); capture-tick driven (`:7260-7265`); raises `B0..B2\|=0x1000`, `FRECT_LV` b27 & `(++z63_frames%4==3)` b29, `E` b0 (`nikon-z9-pixels.h:518-535`) | Output LV `w,h,stride` read dynamically from guest `engine1542_config` (`nikon-z9-pixels.h:362-380`, `w,h<=4096`, `stride<=8192`). No FX hardcode. | **PASS** |
| **Lane 0 (`MIPU_LV` `engine151[1]` +0x44 b3)** | `raw-pipeline-1514-completion-model=on` (`nikon-z63-z9lab.h:185`); sets `engine151_pending[isp]\|=8` (`nikon-z9-pixels.h:456-460`); W1C (`nikon-z63-z9lab.c:14394-14396`) | Dimension-agnostic; fires after all 3 Y/UV plane writes succeed. | **PASS** |
| **Metering (`z63-vd-statistics` & `statistics-model`)** | `statistics-model=on` (`nikon-z63-z9lab.h:189`), `z63_z9lab_vd_statistics_on = true` (`nikon-z63-z9lab.c:23323, 23694`); tick-coupled (`:7235-7241, 9754-9761`) | `statistics_load()` (`:9832-9867`) reads `w,h` from `NZ9RAW1` and bins dynamically to `12×30` (64 B row, 1536 B/record, `:9770-9820`); `nikon-raw-pixels.h:9-10, 41-50` scales any even dims (`<=16384`, `<=64 MiB`). | **PASS** |
| **Z50II DX `5600×3728` enforcement** | `qemu/z502-dx-sensor.patch:25-35, 71-72` enforces `5600×3728` 14-bit RGGB (`41,753,632 B`) in `statistics_load()`; `:84-93` bounds `primary_d980_description()` to DX (`dx_pitch=9824 B`, `nikon-z502-sensor-geometry.h:10-17`) | Zero occurrences of `6048` or `4032` (as dimensions) across `zf-qemu/qemu/hw/arm/`. `z63-sensor-vd=on` (`nikon-z63-z9lab.h:201`) also inherited cleanly. | **PASS** |

## 2. DSP Bus Windows, NoC & IOMMU Mappings

| Subsystem | Implementation & Citations | Z50II Inheritance & Coverage | Status |
|---|---|---|---|
| **NoC bus windows (`noc-windows`)** | Default `true` (`zf-qemu/qemu/hw/arm/nikon-z63.c:5634`); `z63_noc_provision(&s->noc)` called unconditionally (`:5443-5444`) | Incorporates `z63-qemu` patches `0028` (DSP 0–2), `0048` (`z63_noc_translate`), and `0056` (group 0 HDMAC) verbatim in `zf-qemu/qemu/hw/arm/nikon-z63-noc.h:111-149, 193-216`. | **PASS** |
| **DSP 0/1/2 DRAM tiling** | `nikon-z63-noc.h:87-88, 123-124, 142-145`: groups 3 (DSP 0 `XM6_SEN`), 4 (DSP 1 `XM6_CV`, photometry `0x1a`/`0x1b`), 5 (DSP 2 `NP2K`) set `w[4] = k * 128 MiB` | DSP 0 & 1 (8×128 MiB) tile **100% of 1 GiB `Z63_DRAM_SIZE`** (`nikon-z63.c:372`); DSP 2 (6×128 MiB) tiles 768 MiB; matches `z63-qemu/patches/0028-...:87-90`. | **PASS** |
| **SD NoC / IOMMU interaction** | `zf_sd_provision_noc()` (`nikon-z63.c:5445-5448`, `nikon-zf-sd.h:140-151`); Z50II enabled via `qemu/z502-sd.patch:13-15` | Touches **only** group 12 bank 1; DSP groups 3–5 and group 0 are untouched. No `z502*.patch` alters DSP/NoC maps. | **PASS** |
| **DSP RAM, control & IPCU** | `nikon-z63.c:346-367, 4946-4971`; `nikon-z63-dspipc.h:157-160, 421-444` (3 IPCUs + `+0x050/+0x054` run/sleep state) | Unconditionally mapped on Z50II; answers boot (`0xffffffff`), ACKs jobs, and transitions sleep/wake (`0x8`/`0xc`) so photometry locks do not deadlock. | **PASS** |

## 3. Residual Runtime Observables (Not Code-Level Parity Gaps)
1. **Guest `150d` statistics descriptor match**: `statistics_tick()` (`nikon-z63-z9lab.c:9790-9797`) requires fixed `r[0x310/4]==3`, `r[0x314/4]==1`, `r[0x340/4]==1`, `r[0x3a8/4]==1536`, `r[0x348/4]<=0xff` (1..256 records). Check QOM `statistics_rejects == 0` at runtime on C1.03.
2. **Shared DSP IPCU stub**: As on Z63/Zf, `z63_dspipc` replies `{cmd, 0, slot}` without writing DSP output buffers (`nikon-z63-dspipc.h:61-66`); this is baseline behavior, not a Z50II regression.
3. **Isolated `zf-multi-io-counter` mode only**: `nikon-z63.c:4986` gates `dev199` Zf config bits on `nikon-zf`, which is unused under mainline `z9-capture=on`.
