# M4-5t · Cross-Repo Audit: Sensor-IF `0x150801f0..0x218`, `zf_temperature_input` & `is_zf` Guards

Scope: Pure cross-repo source/patch audit of `z502-c103-qemu`, `zf-qemu`, and `z63-qemu` (no `.bi` reads, no `git`/`wsl`).

## 1. Sensor-IF `0x150801f0..0x15080218` (`M4-5i` Stop at PC `0x40c07cb4`)

- **Not modeled as real registers in Z6III or Zf**: `zf-qemu/qemu/hw/arm/nikon-z63-sensorif.h:113` models only `0x0200` between `0x01ec` and `0x021c`, leaving exactly 10 unmodeled 32-bit words (`0x1f0..0x1fc`, `0x204..0x218`). In `z9lab`, `event_aux_1508` (`nikon-z63-z9lab.c:6338-6344`) covers four `0x24`-byte banks at stride `0x60` (`0x10c..0x12c`, `0x16c..0x18c`, `0x1cc..0x1ec`, `0x22c..0x24c`) and `event_field_1508` (`nikon-z63-z9lab.c:6556-6624`) has no cases in `0x1f0..0x218`.
- **Z6III handling**: Power-down / settings-save copies whole registered pages (incl. `0x15080000`, `0x3c4` B) into NOR record 83 (`RAMDMP_E.BIN`) from `Z63_RAMDMP_LOAD_PC = 0x40c07914`. `z63_ramdmp_load()` returns `0` for any unmodeled read at that exact PC while keeping every other PC strict (`z63-qemu/patches/0018-Z-6III-the-power-down-register-dump-reads-through.patch:54-87,106-108`; `zf-qemu/qemu/hw/arm/nikon-z63.c:1336,1364-1397`).
- **Zf handling**: Opt-in `zf-ramdump-zeros=on` (`nikon-z63.c:1371-1385,5880-5887`) permits 4-byte aligned reads only at PC `0x40c07cc8` across 11 spans, starting with `{0x15080000, 0x3c4}` (`zf-qemu/qemu/hw/arm/nikon-zf-ramdump.h:14-35`).
- **Z50II gap & QTest constraint**: `z502-c103-qemu/qemu/z502-sensorif-dump.patch:31-53` only allowlists 29 static offsets (`0x004c..0x01c8`, no PC check), so Reset-all-settings continuing the RAMDMP loop at PC `0x40c07cb4` hit the 10 words in `0x150801f0..0x15080218` (`docs/evidence/M4-5i-reset-and-single-shot.md:15`). **Critical**: `tests/battery_z502.py:90-96` asserts QTest `readl 0x150801F0` MUST stop; therefore `0x1f0..0x218` must NOT be added unconditionally to `z502_sensorif_read`, only gated on `cpu->env.pc == 0x40c07cb4`.

## 2. `zf_temperature_input(702)` Channel & Boot / LV / Capture Impact

- **Peripheral channel**: **EXPEED I2C bank 3, 7-bit address `0x48`** (NOT an ADC channel). `zf_temperature_input(702)` seeds a signed 12-bit big-endian sample in bits `15..4` read via `ptr=0` after config `ptr=1` receives `0x60a0`/`0x61a0` (`nikon-zf-temperature.h:6-9,22-61`; routed in `nikon-z63.c:2430-2431,2449,2464,2477-2479`; QOM `i2c48-raw` at `nikon-z63.c:6910-6921,7765-7767`). Distinct from GIC IRQ `Z63_SPI_TEMPERATURE=193` (`nikon-z63-spi.h:215`) and IMU temp `0x1d..0x1e` on `bank3@0x68` (`nikon-z63-imu.h:71-79`).
- **Z6III / Zf / Z50II impact**: Z6III does not model `bank3@0x48` (`zf_eye_ready=false`; falls through to `z63_imu_start` NACK, `nikon-z63-imu.h:62`) and boots, runs LV, and captures stills normally. Zf polls `bank3@0x48` (`Own40c8f870/40c8f980/40c8f9e4`) so it needs fixture `702`. On Z50II, `z502-touch-eye.patch:53-59,218-220` intentionally isolates `i2c_to_temperature` to `zf_only`, and live 7 s cold-boot I2C tracing (`docs/evidence/M4-4d-i2c-sio8-audit.md:11-20`) recorded **0 accesses to `0x48` (and `0x3e`) across all 4 banks** — no impact on boot, LV, or still admission.

## 3. `is_zf` Guard Audit Table

| Guard Site (`zf-qemu/qemu/hw/arm/nikon-z63.c`) | Behavior | Z50II Status / Reference | Action |
|---|---|---|---|
| `5181-5184` (`lens_on` default `zf_profile`) | Auto-enables `50:100` `0x2870` lens profile | Missed on Z50II (`z502-shutter-lens.patch:445-448`); falls back to 10–1000mm f/1.0 | **Widen** to `is_zf \|\| s->is_z502` |
| `1371-1388` (`z63_ramdmp_load`) | Z6III PC `0x40c07914` / Zf PC `0x40c07cc8` zero-read | Z50II uses PC `0x40c07cb4`; static list stops at `0x1f0..0x218` (`M4-5i:15`) | **Add** `s->is_z502` PC-gated branch |
| `5081-5087`, `2430-2431`, `6913/6925` (`zf_temperature`) | Seeds `702` & routes I2C `bank3@0x48` | `z502-touch-eye.patch:53-59,218-220` keeps `zf_only`; 0 bus hits (`M4-4d:20`) | **Keep** `is_zf`-only |
| `4874-4906` (extra `SENSOR-IF` offsets) | Marks 44 Zf-only `SENSOR-IF` words modelled | Z50II uses `z9-capture=on` (`z63_z9lab`), not Zf `mio_only` (`M4-5o:12,21`) | **Keep** `is_zf`-only |
| `4986-4995` (extra `DEV199` config masks) | Marks 1458 Zf `DEV199` words (`nikon-zf-isp199-config.h:8-16`) | Unneeded under `z9-capture=on`; widening weakens tripwire (`M4-5o:21`) | **Keep** `is_zf`-only |

## 4. Minimal Patch Spec for `nikon-z502-c103`

1. **Lens profile default (`z502-shutter-lens.patch:445-448` -> `nikon-z63.c:5181-5184`)**:
   - Widen `object_dynamic_cast(OBJECT(s), MACHINE_TYPE_NAME("nikon-zf"))` to `(... || s->is_z502)` so `lens=on` gets fixed 50mm (`50:100`) instead of 10–1000mm. (Runtime alternative without rebuild: pass `zf-lens-settings=50:180` since `nikon-z63.c:7068-7079` is ungated; note `50:100` still emits `0x00` = f/1.0 per `nikon-zf-lens-profile.h:47-50,73-74`.)
2. **PC-gated Z50II RAMDMP pass-through (`nikon-z63.c:1371-1388`, replacing further static additions to `z502-sensorif-dump.patch`)**:
   - In `z63_ramdmp_load()`, add a `s->is_z502` branch returning `true` (read `0`) ONLY when `cpu && cpu->env.pc == 0x40c07cb4ULL && size == 4 && !(addr & 3)` and `addr` lies in `{0x15080000, 0x3c4}` (plus any verified C1.03 RAMDMP spans). Keeps `tests/battery_z502.py:92` QTest `readl 0x150801F0` stop passing while unblocking native Reset-all-settings.
3. **Do NOT widen**: `nikon-z63.c:5081-5087` / `2430-2431` (`zf_temperature` I2C `bank3@0x48`), `4874-4906` (Zf `SENSOR-IF` offsets), and `4986-4995` (Zf `DEV199` masks) must remain `is_zf`-only unless a live Z50II trace actually triggers them.
