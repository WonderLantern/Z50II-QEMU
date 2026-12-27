# Workpack M4-2b (ChatGPT #2) — Wire C1.03 TENC 9 Additional Register Offsets & Contract Tests

> **Project**: Open-source QEMU 10.2.4 (`GPL-2.0-or-later`) machine model `nikon-z502-c103`
> **Workspace**: `f:\qwen3.8\nikonea\z502-c103-qemu` (create an isolated git worktree on branch `m4/z502-tenc-offsets`, e.g. `../z502-c103-m4-2b`, based on latest `main`)

## 1. Objective (Pure Open-Source QEMU Register Modeling)

Prepare **M4-2** (HE NEF encoding backend) on `nikon-z502-c103` by adding the 9 C1.03-specific TENC register offsets identified in `.local/specs/M4-2a-tenc-he-spec.md` without altering `nikon-z63` or `nikon-zf` behavior:

- **TENC W1 (`0x152c0000`, size `0x1000`)**: 4 additional offsets `0x400`, `0x414`, `0x554`, `0x558`
- **TENC W2 (`0x15ac0000`, size `0x1000`)**: 5 additional offsets `0x58`, `0x84`, `0x100`, `0x11c`, `0x120`
- Keep all shared TENC (`0x1fb`, `INTID 0x10b`) and TDEC (`0x1fa`, `0x15300000`/`0x15b00000`, `INTID 0x10c`) behavior identical to `nikon-z63-tenc.h` / `nikon-z63-tdec.h`, while recording read/write state on the 9 Z50II offsets instead of halting as `UNMODELLED`.

## 2. Authoritative Specification & References

- `.local/specs/M4-2a-tenc-he-spec.md`
- `../zf-qemu/qemu/hw/arm/nikon-z63-tenc.h`
- `../zf-qemu/qemu/hw/arm/nikon-z63-tdec.h`
- `tools/build.py`

## 3. Deliverables & Constraints

1. **New minimal patch `qemu/z502-tenc.patch`** (appended to `tools/build.py` `PATCHES`, scoped strictly to `nikon-z502-c103` via machine flag):
   - Model read/write storage (or documented behavior per `.local/specs/M4-2a-tenc-he-spec.md`) for the 9 additional TENC W1/W2 offsets on `nikon-z502-c103` so HE encode paths never halt on unmodeled MMIO at those offsets.
   - Leave `nikon-z63` and `nikon-zf` fail-stop behavior untouched.
2. **WSL QTest / Integration Test (`tests/tenc_z502.py`)**:
   - Verify via QTest MMIO read/write on `nikon-z502-c103` that all 9 additional TENC W1 (`0x152c0000 + {0x400, 0x414, 0x554, 0x558}`) and W2 (`0x15ac0000 + {0x58, 0x84, 0x100, 0x11c, 0x120}`) offsets accept writes and read back cleanly with 0 `UNMODELLED` / 0 `Z63_STOP`.
   - Verify shared TENC/TDEC completion status (`+0x1c`) and existing `still_z502.py` regression pass.
3. **Strict Boundaries**:
   - Do **NOT** modify `project/roadmap.json`, `dashboard/index.html`, or battery/matrix files (`nikon-z502-matrix.h`).
   - Do **NOT** commit `.local/` files.

## 4. Verification Commands

```powershell
wsl.exe --exec python3 tools/build.py --source ../qemu-10.2.4 --subprojects /home/a/z63-qemu-work/subprojects --jobs 12
wsl.exe --exec python3 tests/tenc_z502.py
wsl.exe --exec python3 tests/still_z502.py
wsl.exe --exec python3 tests/smoke_z502.py --count
python tools/check_project.py
```

Commit on branch `m4/z502-tenc-offsets` and report commit hash, file list, and real test outputs.
