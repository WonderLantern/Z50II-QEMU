# M4-5i · Single frame + JPEG FINE and native Reset all settings

Started at `main@b62c3f7` and reused M3-4l QEMU 10.2.4 (SHA-256 prefix `2909ce03a305`, zero rebuilds). Each cold boot used fresh NAND, SNOR_USER and native-formatted 4 GiB FAT32 SD (`NIKON Z50_2`) copies.
Both runs used real MCU (`-smp 4,maxcpus=5`), `lens=on,G0=0,C12=1,mcu-mode-adc=1531,battery-standin=on,sio-sink=9:8:7,z9-capture=on`, and DX 5600×3728 RGGB14 bars. QEMU was paused between screenshot checkpoints.

| Run | Native UI and HUD | HMP word / bit state | D980 input / still requests / still frames | TENC writes | SD write commands / blocks and DCIM export |
| --- | --- | --- | --- | --- | --- |
| 1 · `S` + JPEG FINE, clean retry | Photo Shooting Menu verified `FINE` under SDR and `S` in place of H+. Two MENU presses returned to M-mode DX bars and [285]. Shutter, aperture and ISO stayed blank before and after the shot. | `0x10000000` / 1 and `0x000bfe00` / 0 before and after. | 0 / 0 / 0 | 0 | 0 / 0. Export 0 JPG, 0 NEF. |
| 2 · Reset all settings | Setup → Reset all settings → Reset → warning → Yes. The second tap on Yes triggered emulated NOR erase/program activity. QEMU exited 3 before returning to the HUD. Post-reset shutter, aperture and ISO unavailable. | No post-reset HMP sample. | No post-reset shot window | No post-reset shot window | 0 / 0 overall. Export 0 JPG, 0 NEF. |

- Both cold-boot images showed M, DX bars and [322], with blank shutter, aperture and ISO (`5ad98fe9a4e2`). HMP on CPU 0 read `0x10000000` at `0x0A03CF1134` (word bit 28 is bit 92 = 1) and `0x000bfe00` at `0x0A03CE2F10` (bit 5 = 0).
- Run 1 retry screenshots `quality-fine.png`, `release-single.png`, `menu-exit.png` and `post-shot.png` verify settings and HUD (`f45c93a6eb95` before and after). The trial sent half for 1 s, half+full for 0.5 s and release for 3 s. JPEG jobs were 0 and QEMU quit with exit 0.
- Run 1's first attempt used MENU then half-press to exit and reached a black M-mode Err screen with [285]. On Err, HMP gave `0x10000009` / bit 92 = 1 and `0x000bfe00` / bit 5 = 0. An Err-state trial yielded zero D980 input/requests/frames, TENC writes and SD writes.
- Run 2's first button attempt exited to Picture Control before showing the final warning. A half-press returned to the boot HUD and the photo menu still showed RAW. This **pre-reset** trial logged D980 input/request/frame counts 7/0/0, TENC writes 0 and SD writes 0. Bit 92 was 1 (`0x90000000`) and bit 5 was 0 (`0x000afe00` before, `0x000bfe00` after).
- Run 2's touch retry saved the final warning (`reset-via-touch.png`) and highlighted Yes (`reset-yes.png`). After submitting Yes, the last NOR counters showed 18 erase operations and at least 2,816 program operations. Ten unmodeled Sensor-IF reads at `0x150801f0` through `0x15080218` (PC `0x40c07cb4`) stopped QEMU. The repository's GitHub search for this boundary returned no matches.
- All three sessions read 1,219 SD blocks. Source and working SD SHA-256 values matched before and after (prefix `461c2788d71a`). Raw screenshots, QMP timelines, logs and export manifests are in `.local/m4-5i/`.
