# M4-5w · Z50II lens default and native settings reset

Base `9c3f22c`. WSL rebuilt pinned QEMU 10.2.4 with `tools/build.py --source ../qemu-10.2.4 --subprojects <SUBPROJECTS_DIR> --jobs 12`. Tested `qemu-system-aarch64` SHA-256 starts `c32dd0124739`.

- `lens=on` now enables the default `50:100` profile on Z50II when no override is present. The live QMP readback was `50:100`, and SIO 3 logged profiled `0x2870` replies. A paused QMP check preserved `zf-lens-settings=85:180`.
- Z50II unmodeled RAMDMP reads return zero at PC `0x40c07cb4` for aligned 4-byte accesses in `[0x15080000, 0x150803c4)`. A host check of the compiled predicate passed 13 assertions covering the PC, CPU presence, board type, size, alignment and span boundaries.

| WSL test | Result |
| --- | --- |
| `battery_z502.py` | Pass. Stand-in and baseline boot passed. QTest `readl 0x150801F0` still fail-stops. |
| `smoke_z502.py --count` | Pass. TCG recorded 168,505 instructions on CPU 0 and 95,899 on MCU CPU 4. |
| `sensor_z502.py` / `sd_z502.py` | Pass. Two sensor tests and three SD tests. |
| `m3_lens_sd_lv.py` | Pass. Four DISP modes, 222 cold-boot lens frames, native 4 GiB FAT32 format and reboot read at LBA 8192. |

## One native Reset all settings run

- Real MCU (`-smp 4,maxcpus=5`), M-mode DX bars, `lens=on`, `G0=0`, `C12=1`, `mcu-mode-adc=1531`, battery stand-in and disposable NAND, SNOR_USER and camera-formatted SD inputs.
- Setup → Reset all settings → Reset → Yes showed “Reset complete. Please turn the camera off.” QEMU logged 18 NOR erases, at least 3,072 program operations and a native power-hold drop before exiting 0.
- The emulator restarted with the same NAND and SD copies, reloading the SNOR_USER file. The M-mode DX HUD returned with [322] and blank shutter, aperture and ISO. SNOR persistence remains unverified.
- CPU 0 HMP `xp /1wx 0x0A03CF1134` read `0x10000000` before reset, `0x10000001` at completion and `0x10000000` after restart. Bit 92 was 1 in all three samples.
- `compare_hud_diff.py` passed. The before and reboot frames matched exactly (`60cc5f94e561`), with zero changed pixels in all five HUD regions.
- Reset and the separate PC5 power-off checks exited 0 with zero Sensor-IF stops. They logged zero `Z502_RAMDMP` hits. The positive path at `0x150801f0..0x15080218` was exercised in the host predicate check.

Local logs, menu frames and HUD diff are under `.local/m4-5w/`.
The full Windows project check passed on retry. The first Windows run failed the early-full dry run, and the WSL project-check attempt reported an out-of-space error and downstream test failures.
