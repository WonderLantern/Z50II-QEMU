# M4-5x Cross-Repo Precedent Audit: `AESV` Metering, HUD Exposure & Still Admission

Scope: read-only audit of `z63-qemu/patches/0001..0061`, `zf-qemu/`, and `z8-qemu/`.

## 1. Z6III Chronological Precedent Table (`z63-qemu/patches/`)

| Patch | Hardware Model / Change | Exact `file:line` | Effect on HUD Exposure / Metering / Still Admission |
|---|---|---|---|
| `0009` | `zr-primary-bank1-model` (`150c +0x24c` b5/6 -> `0x41D0001`), `event1508-aux-*`, `statistics-model`, `SNOR_USER` rec `0x63` ver `0x160` | `0009-*.patch:16-41` | Sensor streams (~35 ms); `150c` accepts first statistics job; HUD still blank (`:44-45`). |
| `0010` | `z63-150c-frame-end` (`150c +0x210` b29/30 on INTID `0x106`) | `0010-*.patch:7-21` | Sensor ch-0 primary-path jobs end every frame instead of 3 s timeout (`err 0x12/0x13`). |
| **`0022`** | **`nikon-z63-dspipc.h`**: 3 DSP IPCUs (`0x1c802000`/`0x1d802000`/`0x1fc02000`), boot `0xffffffff`, reply `{cmd,0,slot}`, **core `+0x050` b0 -> `+0x054` b3:2 (`8`/`0xc`)** | `0022-*.patch:14-52,334-411` | **Unblocks HUD exposure**: `DSPS1` stops spinning at `0x40c0a700`; DSP 1 runs photometry `0x1a`/`0x1b`, releasing photometry lock so exposure posts frame ends (`0x4150001`). HUD turns from blank to **`1.6"` / `ISO 64000`** (black scene, `:50-52`). |
| `0023` | `nikon-z63-scanout.h` direct NV12 input under YUVA overlay | `0023-*.patch:18-25` | Confirms live-view picture rendered beneath shooting HUD, exposure scale & ISO readout. |
| **`0024`** | **`z63-vd-statistics`** (1:1 `statistics_tick` on `event_timing_expire`, raising `150c +0x210` b5 `0x20`), `z63-sensor-vd`, `engine150c-bit2-model` (`0x41d0001`), `z63-150c-path2-end` | `0024-*.patch:52-56,162-211,419-434` | **Keeps metering/exposure alive per frame**: every captured frame gets paired `150d` statistics & exposure frame end (`0x40f0008`), unblocking LV lane 1 (`sub_40E7383C`). |
| `0028` | `nikon-z63-noc.h` DSP group 3/4/5 targets (`k * 128 MiB`) | `0028-*.patch:13-37,87-90` | Fixes DSP 1 `0x1a`/`0x1b` bus-address translation (`0xa` stale stack corrupting queue-0 lock); stops photometry deadlock at ~13 s. |
| `0030` | EXPEED shutter contacts: port 3 b4/5 (`EXT_INT_4/5`, INTID `59/60`) | `0030-*.patch:7-26` | Half/full press fires `sub_40FC7CDC -> sub_40FC4140(0/1)` release (MCU report alone does not). |
| `0031–32` | `SNOR_USER` `0x63+0x110840` sel 1 = `1`; `event1508-aux1-model` + `global0` b26 | `0031-*.patch:7-19`; `0032-*.patch:7-36` | Prevents `CAPSVC` abort (`0x411791A4`); satisfies still sensor stage `0x134` AND-wait (`0x405000`). |
| `0036` | Top LCD (`SPI2` DMA + `PD11->PD1` ready edge) | `0036-*.patch:49-52` | Confirms live HUD/LCD values: **`1.6" F--`**, **`ISO-A 64000` -> `ISO-A 100`**, blanks on meter timeout. |
| **`0037–39`** | **`z63-still-capture`**: `150c` bounded-reset/commit admission, upper `+0x14` b0 on `+0x204` b6 (`0x422D0001` -> `0x40F0009`), JPEG_1 + **`d6` electronic shutter** | `0037-*.patch:23-41`; `0038-*.patch:7-24`; `0039-*.patch:7-39` | **Clears first-still capture path**: `0x422D0001` ends, front end raises image-available, writes `DSC_nnnn.JPG` (mech/auto/EFCS still wait on output gate `0x2A01/0x274F`). |
| **`0057`** | **`nikon-z63-lens.h`** (SIO 3, pin 41 `EXT_INT_10`, pin 58; `0x10`/`0x74`/`0x76`/`0x15`/`0x2870`) | `0057-*.patch:12-29,118-123` | **Clears `F--` -> `F1`**: body leaves no-lens state (`A` -> **`P`, `F1`**, `0x2C19 = "10-1000mm f/1"`). |
| `0059` | Latch `source 0x200` across `150c` bounded reset + submitted D980 geometry check | `0059-*.patch:4-7,40-68` | Fixes still-capture admission race so reset does not drop the armed single-frame still window. |

## 2. Zf & Z8 Cross-Repo Findings (`zf-qemu/`, `z8-qemu/`)

- **`150d` statistics record-count gate (`+0x348`)**: Z9/early Z6III (`0004-*.patch:17508`) only accepted `+0x348` in `{0x3f, 0x27}` and silently rejected everything else (`statistics_rejects++`), suppressing `statistics_pending = 0x20` (`150c +0x210` b5). Z8 added `0x13` (`z8-qemu/qemu/nikon-z8-lab.c:10304-10315`); **Zf relaxed it to full 8-bit `0..255`** because Zf submits `9` (`zf-qemu/qemu/hw/arm/nikon-z63-z9lab.c:9782-9798`).
- **DSP 1 `0x1a`/`0x1b` & NoC**: Zf carries `nikon-z63-dspipc.h:75-101` (`+0x050`/`+0x054` run/stop) and `nikon-z63-noc.h:50-54`, plus functional `0x1a`/`0x1b` motion/photometry jobs (`zf-qemu/qemu/hw/arm/nikon-expeed-dsp-boot.h:196-235`; `z8-qemu/qemu/nikon-expeed-dsp-boot.h:206-235`).
- **`150d` profile & AE scope in Z8**: `z8-qemu/docs/capture-machine-profile.json:51-71` requires `config150d-model`, `secondary150d-submit-model`, `engine150d-control-model`, `statistics-model`, `engine150d-readback-input=0:0:0:0:0`, and `statistics-raw`; Z8 explicitly marks `"automatic_exposure": false` (`z8-qemu/docs/backport-validation.json:499`, `z8-qemu/docs/native-mcu.md:518-519`).
- **Lens `0x2870` profile in Zf**: `zf-qemu/qemu/hw/arm/nikon-zf-lens-profile.h:59-75` + `nikon-z63-lens.h:74-76` drive focal/aperture log-codes (`payload[20,24,25,26,27,29]`) for real `F` readouts instead of `F--`.

## 3. Top 3 Z50II Checklist Items (Unblocking `AESV` `bit 2`/`bit 5` & `bit 92`)

1. **Check `150d` `statistics_tick()` rejects & `150c +0x210` bit 5 (`0x20`) delivery**: Verify `statistics_frames > 0` and `statistics_rejects == 0` in Z50II; check Z50II's latched `150d +0x310/+0x314/+0x340/+0x344/+0x348/+0x3a8` against Zf's 8-bit `+0x348` relaxation (`nikon-z63-z9lab.c:9790-9798`) and ensure `z63-vd-statistics` fires on every capture tick (`0024-*.patch:162-170`).
2. **Check DSP 1 (`XM6_CV`, `0x1d800000`/`0x1d802000`) boot, `+0x050`/`+0x054` run/stop, IPCU reply & NoC group-4 targets**: Verify `DSPS1` is not spinning on `+0x054` (`0022-*.patch:27-44`), DSP 1 photometry jobs `0x1a`/`0x1b` get `{cmd, 0, slot}` replies, and NoC group 4 maps `k * 128 MiB` (`0028-*.patch:87-90`) so photometry releases its lock and posts exposure frame ends.
3. **Check lens connect (`0x2870`) & still-admission prerequisites (`d6` electronic shutter + `150c` / `SNOR_USER` `0x63`)**: Confirm lens replies exit no-lens state (`0057-*.patch:23-29`) and check whether `bit 92 = 1` clears once `AESV` completes its first metering cycle + `d6` electronic shutter / `z63-still-capture` (`0038-*.patch:34-48`, `0039-*.patch:7-18`).
