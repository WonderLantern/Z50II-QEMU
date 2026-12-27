# Workpack M4-3 (ChatGPT) — Offline Virtual SD Card Exporter & DX (5600×3728) JPG / HE NEF Independent Audit Tool

> **Project**: Open-source Python tooling (`GPL-2.0-or-later`) for `z502-c103-qemu`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m4/sd-export-and-audit`, e.g. `../z502-c103-m4-3`)
> **Base commit**: current `main` (`2d06bde` or newer)

## 1. Objective (Pure Open-Source Python Tooling — Zero QEMU C Changes)

Build the offline verification toolchain that exports captured media files (`DCIM/*/DSC_*.JPG`, `DSC_*.NEF`) from a virtual FAT32 SD card image (raw/qcow2) and independently audits their container structure, dimensions (`5600×3728` 14-bit DX geometry), EXIF/IFD metadata, and pixel integrity, ready for M4 (3x JPG + 3x HE NEF) and M5 (18x C15/C30 RAW-only NEF) acceptance gates.

## 2. Reference Tools (Read First)

1. `../z8-qemu/tools/nef_ifds.py`
2. `../z8-qemu/tools/audit_nef.py`
3. `../z8-qemu/tools/audit_he_nef.py`
4. `../z8-qemu/tools/audit_he_pixels.py`
5. `tools/make_dx_bayer.py` and `qemu/hw/arm/nikon-z502-sensor-geometry.h` (authoritative Z50II DX geometry: `5600×3728`, 14-bit RGGB).

## 3. Deliverables & Requirements

1. **`tools/sd_export.py`**:
   - Export files from a virtual SD card image (`.img` raw FAT32 or `.qcow2` via `qemu-img` / `mtools` / pure-Python FAT32 parser fallback when raw FAT32 is used so host unit tests run cleanly on Windows without external binaries).
   - List and extract `DCIM/` contents into a specified output directory (e.g. `.local/exports/...`), emitting a JSON manifest (`files`, `jpg_count`, `nef_count`, sizes, SHA-256 hashes).
2. **`tools/audit_media_c103.py`**:
   - **JPG audit**: validate JPEG SOI/EOI markers, dimensions (and optional Pillow decode when installed), non-degenerate pixel variance (reject all-black/all-zero/single-color frames).
   - **NEF / HE NEF audit**: parse TIFF/NEF IFDs (inspired by `../z8-qemu/tools/nef_ifds.py` and `audit_he_nef.py`), verify:
     - Valid TIFF/NEF header & SubIFD chain
     - Active/raw image geometry matches Z50II DX expectations (`5600×3728` or configurable expected geometry)
     - Embedded JPEG preview presence & non-zero payload
     - Compression tag classification (uncompressed / lossless / HE `0x8799` / TicoRAW)
     - Optional external decoder hook (`redlamp-libraw` / `dcraw` / `tifffile` / `rawpy`) when available on the host, gracefully reporting `structural_pass` vs `pixel_decode_pass` in JSON output.
   - **Batch gate CLI**:
     - `--min-jpg N --min-nef M --max-jpg K` (supports both M4 `3 JPG + 3 NEF` and M5 `0 JPG + 18 NEF` gates)
     - Exit code `0` on pass, non-zero on violation, with machine-readable `--json-out` report.
3. **Host Unit Tests (`tests/test_audit_media.py`)**:
   - Pure-Python self-contained tests (run automatically under `python tools/check_project.py` on Windows with zero external binary dependencies):
     - Synthetic minimal FAT32 raw image in `tempfile` containing `DCIM/100NZ502/DSC_0001.JPG` and `DSC_0001.NEF` → verify `tools/sd_export.py` extracts both with exact SHA-256.
     - Synthetic valid JPEG + degenerate all-zero JPEG → verify audit passes valid and rejects degenerate.
     - Synthetic valid TIFF/NEF with `5600×3728` SubIFD + embedded JPEG preview + HE compression tag → verify audit passes; wrong dimensions (`6048×4032`) or truncated SubIFD → verify audit fails.
     - Verify M4 (`--min-jpg 3 --min-nef 3`) and M5 (`--max-jpg 0 --min-nef 18`) gate logic.

## 4. Strict Boundaries

- Do **NOT** modify `qemu/`, `tools/build.py`, `project/roadmap.json`, or `dashboard/index.html`.
- Do **NOT** commit any `.local/` files, sample `.NEF`/`.JPG` binaries, or disk images (generate all test fixtures dynamically in `tempfile.TemporaryDirectory()`).

## 5. Verification Commands

```powershell
python -m unittest discover -s tests -p test_audit_media.py -v
python tools/check_project.py
```

Commit on branch `m4/sd-export-and-audit` (or fast-forward to local `main` if clean) and report commit hash, file list, and real test outputs.
