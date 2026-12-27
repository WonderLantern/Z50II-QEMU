# M4-8d Cross-Repo Audit: `Z63_POWER` (`power-hold`) & Multi-Shot / Battery ADC

## 1. Cross-Repo Evidence (`file:line`)

| Topic | Source (`file:line`) | Verified Behavior |
|---|---|---|
| `Z63_POWER` trigger | `zf-qemu/qemu/hw/arm/nikon-z63.c:2371-2410,2538-2540` | GPIO port 3 bit 11 (`0x00c`, `1<<11`) low calls `z63_power_hold_dropped()`; only 3 EXPEED paths drop it: standby (`sub_4019502C`), loader power-off (`sub_4009360C`), emergency power-off (`sub_40C07EB8`). |
| `power-off=` option | `zf-qemu/qemu/hw/arm/nikon-z63.c:5670,6560-6564,7676-7683` | Only `shutdown` (default, exit 0) or `continue` (no `ignore`). `power-off=continue` logs and leaves **EXPEED halted in WFI** (only MCU runs); wake is unmodeled (`2386-2389`, `nikon-z63-mcukeys.h:183-184`). |
| NOR + RAMDMP | `z63-qemu/patches/0018-Z-6III-the-power-down-register-dump-reads-through.patch:8-11`; `zf-qemu/qemu/hw/arm/nikon-z63.c:1317-1321` | Every clean power-down (including standby timer) saves NOR settings and runs RAMDMP before dropping `power-hold`. |
| Z6III 30 s standby | `z63-qemu/patches/0040-Z-6III-standby-runs-to-the-end-the-cores-WFI-status-.patch:7-15,41-43`; `0042-docs-plan.md-where-the-Z-6III-stands-phases-0-6-work.patch:379-382,407-411` | Untouched boot hits `Z63_POWER` at ~68 s (`AppC_Tim`, item `0x1521=5`, 30 s after LV). After any key press, Z6III never entered standby (unexplained); `smoke.sh` Linux check needed `power-off=continue` (`0042:431-432`). |
| Z6III 3-shot test | `z63-qemu/patches/0039-Z-6III-a-release-writes-a-JPEG-to-the-card-the-still.patch:12-13`; `0060-Z-6III-still-live-view-recovery.patch:7,21-35` | 3 consecutive JPEGs relied on d6=electronic + `1508`/`D980` LV recovery (`0060`); no `power-off` override was used because key input suppressed standby. |
| Zf multi-shot / launch | `zf-qemu/docs/verification-status.md:13`; `zf-qemu/zf_qemu/runtime.py:144,170` | Repeat capture is incomplete in `zf-qemu`; launches with `battery-standin=on` + `-no-shutdown`, zero `power-off`/`standby` handling in `zf_qemu/`. |
| `PC5` polarity | `zf-qemu/qemu/hw/arm/nikon-z63-mcukeys.h:176-184,230-231`; `z502-c103-qemu/qemu/hw/arm/nikon-z502-matrix.h:10-12` | `PC5=0` is power ON; `PC5=1` triggers clean power-down in ~8 s (`M1-4-inputs.md:30`, `M4-1i-pc5-shutdown.md:29-30`). `z502-c103-m4-final/tests/m4_he_still.py:135-142` (`m3_lens_sd_lv.py:27,76,153`) keeps `C5=0,D13=1`. |
| STM32 ADC channels | `zf-qemu/qemu/hw/arm/nikon-z63-stm32.h:2430-2432,2517-2530,3155-3159` | All 3×19 STM32 ADC channels init to mid-scale `0x800` (2048/4095, "not a measured voltage"). Only `ADC1 CH1` (mode dial) is ever written (`nikon-z63.c:7117`, `z502-mode-dial.patch:17-34`). |
| Battery stand-in | `zf-qemu/qemu/hw/arm/nikon-zf-battery-standin.h:17-49`; `z502-c103-qemu/qemu/hw/arm/nikon-z502-battery.h:11-28` | Both intercept EX→EG SPI4 `family=4/route=2/kind=3/len=112` (not STM32 ADC; `M5-1a-battery.md:21`). Zf zeroes payload except `wire[8]=3`; Z50II patches `0x0c/0x14/0x18(8200mV)/0x40/0x44/0x4c` and preserves all other native EX bytes (`z502-battery.patch:17-24,58-62`). |
| `0x0A03CAF3EC` = 6050 mV | `z502-c103-qemu/docs/evidence/M5-1-battery.md:19`; `M5-1a-battery.md:26-28`; `M5-1b-battery-full.md:29` | SPI4 `0x18` sets `0x0A03CAEE94=8200 mV` & `0x0A03CAEE1C=100%`, but `0x0A03CAF3EC` is fed by an independent chain (`0x0A03CAF1E8+0x10..+0x16` → `0x0A03CAF40C`) reading **6050 mV**—only 30 mV above the 6020 mV empty LUT floor (`M5-1a-battery.md:27`). |

## 2. Verdict

1. **`power-off=continue` cannot save Shot #2/#3**: `z63-qemu`/`zf-qemu` have no `power-off=ignore`; `continue` still lets EXPEED execute WFI and stop (`nikon-z63.c:2393,7682-7683`). Z6III's 3-shot run only survived because key presses incidentally suppressed its 30 s `AppC_Tim` standby (`0042:407-411`); Z50II's `m4_he_still.py:88-115` waits up to 65 s per shot without setting `c3` or refreshing standby.
2. **STM32 ADC & `6050 mV` risk**: Neither `zf-qemu` nor `z502-c103-qemu` feeds battery voltage to STM32F4 ADC (all non-mode channels sit at `0x800`). Because `z502_battery_full_word()` leaves non-whitelisted EX bytes untouched and `0x0A03CAF3EC` reads **6050 mV** (near the 6020 mV cutoff, matching mid-scale `0x800` on a ~12.1 V divider), **post-shot low-battery cutoff** and **standby timer (`c3` / `AppC_Tim`)** are the two primary suspects for the ~16 s post-Shot-#1 clean power-down (exact discriminator is M4-8c's `pc=0x40c161e0` caller trace).

## 3. Top 2 Actionable Fixes (for 3 Consecutive RAW + JPEG Shots)

1. **Defeat Standby / Auto-Power-Off in `m4_he_still.py` (test-side, zero QEMU hack)**:
   - Extend Custom Setting `c3` (Standby timer) inside `configure()` (`m4_he_still.py:46-66`), or inject a harmless keepalive key/touch between shots and trigger Shot #2/#3 immediately after `live()` confirms recovery (`m4_he_still.py:109-115`), preventing `AppC_Tim` expiry.
2. **Fix the `0x0A03CAF3EC = 6050 mV` Voltage Source (QEMU-side, if M4-8c confirms low-battery trigger)**:
   - Trace the producer of `0x0A03CAF1E8+0x10..+0x16` (`M5-1b-battery-full.md:29`): if it comes from unpatched EX→EG SPI4 `family=4/kind=3` payload words, override them to ~8200 mV in `z502_battery_full_word()` (`nikon-z502-battery.h:11-28`); if it comes from an STM32 ADC channel stuck at `0x800` (`nikon-z63-stm32.h:3157`), initialize that specific `m->adc.input[i][ch]` to the ~8.2 V code under `m->z502`.
