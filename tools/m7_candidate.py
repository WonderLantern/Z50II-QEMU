"""WSL offline-only candidate. Reproduce v11 first. All outputs under .local."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import zlib

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "z50ii_af_upgrade/sessions/c103-v4.1.1-fxcore-og-zs2-20261228"
OUT = ROOT / ".local/m7/diagnostic"
SYMS = ["og_desc_bld_before", "og_desc_reg_before", "og_size_6k_before",
        "og_sens_copy_b", "og_sens_copy_a", "og_flight_tick", "hv_stop_before",
        "og_enc_param_before", "z502_nctg_101_wrap"]


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    tree = ast.parse((SOURCE / "build_combo_v411_fxcore_og_zs2.py").read_text())
    flags = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                 and getattr(n.targets[0], "id", None) == "CFLAGS")
    code = (SOURCE / "wl_patch_og_zs2.c").read_text()
    for version in (11, 12):
        if version == 12:
            # Output-only mode must leave all five upstream geometry words stock.
            for old, new in [
                ("    *(volatile uint16_t *)(uintptr_t)OG_C103_EB14_H_VA = enable ?",
                 "    uint32_t full = enable && !og_bit(0x2000u);\n"
                 "    *(volatile uint16_t *)(uintptr_t)OG_C103_EB14_H_VA = full ?"),
                *[(f"{field} = enable ?", f"{field} = full ?") for field in
                  ("OG_C103_EAD0_H_VA", "OG_C103_ACT_H_VA ", "OG_C103_CROP_Y_VA", "OG_C103_CROP_H_VA")],
                ("s->version = 11u;", "s->version = 12u;"),
                ("OG_DEFAULT_MASK  0x07FEu", "OG_DEFAULT_MASK  0x30EEu"),
                ("s->enable = 1u; s->target_mode", "s->enable = 0u; s->target_mode"),
                ("s->session_active = 0u;", "s->session_active = 0u; s->last_mode_was_og = 0u;"),
            ]:
                if code.count(old) != 1:
                    raise ValueError(old)
                code = code.replace(old, new)
        src = OUT / f"candidate{version}.c"
        src.write_text(code)
        obj, elf, binary = (src.with_suffix(s) for s in [".o", ".elf", ".bin"])
        subprocess.run(["aarch64-linux-gnu-gcc", *flags, "-I", SOURCE, "-c", src, "-o", obj], check=True)
        subprocess.run(["aarch64-linux-gnu-ld", "-T", SOURCE / "out/wl_patch_og_zs2_v11.ld",
                        "-o", elf, obj], check=True)
        subprocess.run(["aarch64-linux-gnu-objcopy", "-O", "binary", elf, binary], check=True)
        raw = binary.read_bytes()
        if version == 11:
            original = (SOURCE / "out/WL_ZS2_V11.PATCH").read_bytes()
            if sha256(original).hexdigest() != "0296e2f414b6c309573758a02a509fffae05a99ada8ddde93adcca6a2cd8b287" or raw != original[64:]:
                raise ValueError("source/toolchain does not reproduce v11")
    sym = subprocess.check_output(["aarch64-linux-gnu-nm", "--defined-only", elf], text=True)
    names = {line.split()[2]: int(line.split()[0], 16) for line in sym.splitlines()}
    raw += bytes(-len(raw) % 4)
    if len(raw) > 0x6000 or names["wl_patch_entry"] != 0x40900000:
        raise ValueError("unexpected layout")
    blob = struct.pack("<4sIIIIIQIIIII12s", b"WL52", 3, 0x5A500106, 0, 0x40900000,
                       names["wl_patch_entry"], 0xA16580000, len(raw), 0, 0,
                       zlib.crc32(raw), 0x30ee, b"OG-M7-TEST") + raw
    meta = dict(sha256=sha256(blob).hexdigest(), size=len(blob), crc=hex(zlib.crc32(raw)),
                offsets=[names[k]-0x40900000 for k in SYMS], scope="offline only")
    (OUT / "WL.PATCH").write_bytes(blob)
    (OUT / "manifest.json").write_text(json.dumps(meta, indent=2))
    (OUT / "OG.CFG").write_text("enable=1\ntarget_mode=15\nmask=0x30EE\n")
    print(meta)


if __name__ == "__main__":
    build()