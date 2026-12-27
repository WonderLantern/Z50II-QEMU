# M5-3a: V1.1 Combo EG Live Boot, v18 HUD & Single-Shot/C15 Probe

- **Branch**: `m5/v11-eg-boot-and-hud` (base `ee98a21`) · **Target**: `nikon-z502-c103`, QEMU 10.2.4 (built from `main`, SHA-256 `7feb48eda1e85133...`)
- **Rule compliance**: zero edits to `qemu/*.patch`, `project/roadmap.json`, or `dashboard/index.html`; zero firmware/binary artifacts tracked; zero guest memory writes.

## 1. Patch Image Generation & Preflight

Converted the sealed V1.1 combo `.zplugin` (`v1.1-combo-c15c30-battv18-20261215`) onto stock C1.03 EG via `zplugin_to_patchmap.py` → `apply_patch_map.py` → `eg_patch_check.py` → `m5_preflight_check.py`:

- Output `.local/inputs/eg_v11.bi`: `80,017,781 B`, SHA-256 `d10fe90b05a7d17707d146b97c0057c3fba7a68309a9beeac0c8c0992bf041d8` (matches package manifest).
- `632` records, `3,086` changed bytes across the `13` sealed 64 KiB NOR units `[26, 65, 66, 230, 231, 245, 246, 911, 913, 914, 916, 917, 1182]`.
- Code caves strictly confined to `0x401a0000..0x401a0e16` (`v18`, `743 B`, 102 hunks) and `0x401ac000..0x401ac6d1` (`V1.1`, `1,570 B`, 131 hunks); remaining hunks are expected hook/UI records (`0x4041c3b4..0x4042c3bc`, `0x40e6fd14..0x40e7cf60`, `0x40f510c4..0x40f6039b`, `0x438f2ce0..0x4395074b`, `0x449e5bc4..0x449e6075`). Zero overlap, zero out-of-bounds (`PREFLIGHT_PASS`).

## 2. Cold Boot & v18 Battery HUD (`tests/m5_v18_hud_live.py`)

Fixed 2-line import drift in `tests/m5_v18_hud_live.py` (`DISP_ERR` constant removed in `d19a7d7`; `crop(pixels, box)` moved to `m4_still_live_probe.py`), then ran against `.local/inputs/eg_v11.bi`:

| Round | Frames | `UNMODELLED` | `Z63_STOP` | `Err` | Diagnostic lines | Exit |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| stock | 4/4 unique valid | 0 | 0 | 0 | 208 | 0 |
| `eg_v11.bi` | 4/4 unique valid | 0 | 0 | 0 | 270 | 0 |

Battery ROI (`650,392,70,38`, `2,660` px) diffs between stock and `eg_v11.bi`: `view15` = `872 px (32.78%)`, `view16` = `834 px (31.35%)`, `view17` = `451 px (16.95%)`, `view18` = `0 px (0.00%)`; `view15` visually confirms `0%` rendered cleanly above `[ 322 ]` with zero overlap (`PASS M5-3h live HUD acceptance`). Note: `m5_v18_hud_live.py` cycles Still LCD DISP views (labeled `view15..view18` in that script) rather than switching photo/video & eye-near EVF.

## 3. Passthrough Single-Shot & C15 `1+1` Probe (`tests/m5_v11_boot_probe.py`)

Cold-booted `eg_v11.bi` with `mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7` and clean FAT32 SD seed:

- **Cold `HSFC_MODE` (`0x0a03ce7a48`)**: `0x02` (`non-HSFC(2)`, V1.1 gate inactive → passthrough).
- **Single-shot passthrough (M4 parity, Silent ON + RAW+JPEG Normal)**: **PASS**
  - `DSC_7826.JPG` (`518,032 B`) + `DSC_7826.NEF` (`8,299,008 B`), `audit_media_c103.py` exit `0`.
  - Counters: `D980=1`, `HE=1`, `HE ACK=1`, `HE STOP ACK=1`, `JPEG=22`, `resets=5`, `timing_active=true`; post-shot Live View `live-1` clean (`ticks=+5, inputs=+5, acks=+4`).
- **C15 `1+1` pre-capture probe (native `i`-menu `PRE 0.3s`, zero guest writes)**: **Blocked by missing key binding**
  - Native `i`-menu opened Pre-release capture options (`touch 420,315`) and switched `PRE OFF → PRE 0.3s` (`pre_menu_changed=true`).
  - `HSFC_MODE` stayed `0x02` (`non-HSFC(2)`) because the physical Release Mode button (`S/CL/CH/C15/C30/C60/C120`) is not mapped in `qemu/hw/arm/nikon-z502-matrix.h` (row 1 and row 3 cols 0/4 are `NULL`).
  - Shutter `half` (0.8s) → `half+full` (0.5s) executed as a second passthrough pair: `DSC_7827.JPG` (`518,032 B`) + `DSC_7827.NEF` (`8,299,008 B`), `D980 +1`, `HE +1`, `HE ACK +1`, `HE STOP ACK +1`, `resets +3`, `err_seen=false`, `jpeg_jobs` delta `0`, `mid_half_pcs` `cpu0=0x4017ce7c cpu4=0x0804be3c`, `end_pcs` `cpu0=0x40189a94 cpu4=0x0802011c`.
- **QEMU log**: `UNMODELLED=0`, `Z63_STOP=0`, `Z63_POWER=0`, `stop_ack_700f=2`, QEMU exit `0`.

## 4. Reproduce & Next Step

```powershell
# In WSL (with local .local/inputs/eg_v11.bi, nand_prov.img, and clean FAT32 card seed):
python3 tests/m5_v18_hud_live.py --overlay-eg .local/inputs/eg_v11.bi --nand-seed .local/m0-6/nand_prov.img
python3 tests/m5_v11_boot_probe.py --eg-patch .local/inputs/eg_v11.bi --nand-seed .local/m0-6/nand_prov.img --sd-seed <clean-card.img> --json-out .local/runs/m5-v11-boot-probe.json
# In Windows:
$env:PYTHONUTF8 = '1'; python tools/check_project.py
```

Next step (M5-3b): map the Z50II physical Release Mode button in `nikon-z502-matrix.h` (or supply a C15-configured NAND seed) so `HSFC_MODE` reaches `6` (`C15`) natively without guest writes, then run `1+1 → 3+1 → 15+3` RAW-only pre-capture and true 4-profile (Still/Video × LCD/EVF) v18 HUD verification.
