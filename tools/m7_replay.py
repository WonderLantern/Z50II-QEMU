"""C1.03 isolated AArch64 replay. No RTOS, DMA, sensor or interrupt emulation."""
import hashlib
import json
import struct
import zlib
from functools import lru_cache
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import (UC_ARM64_REG_X0 as X, UC_ARM64_REG_LR as LR,
                                 UC_ARM64_REG_SP as SP, UC_ARM64_REG_PC as PC)

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT.parent / "firmware/Z50_2_0103/eg2295_0103d0.bi"
ZS = ROOT.parent / "z50ii_af_upgrade/sessions/c103-v4.1.1-fxcore-og-zs2-20261228/out"
EG = 0x40160000
DATA = 0x9FDFB2000
REC = 0xA02980F40
COPY = 0xA04946C28
BLOCK = 0xA02BA3738
STATE = 0xA164C0000
REG = 0xA10000000
DESC, CTX, SIZE, PARAM = (REG + n * 4096 for n in range(1, 5))
END = 0x40000000
# Entry offsets from matching local ELF symbol tables, keyed to exact packages.
PATCHES = {
    10: ("cf213dfe99009b37d2f48ab1aa64ab69ed7b2d50dac6feb7e2e17a0a4b6d076d",
         [0x3060, 0x3080, 0x38a0, 0x1e60, 0x2a40, 0x2ba0, 0x1d60, 0x3780, 0x3480]),
    11: ("0296e2f414b6c309573758a02a509fffae05a99ada8ddde93adcca6a2cd8b287",
         [0x3740, 0x3760, 0x3780, 0x1fe0, 0x28c0, 0x2a20, 0x1da0, 0x3340, 0x3040]),
    12: ("9a9cacf275e2265a8b464df26ad02bdfca7e11644bc3b5f426678dc89123227a",
         [14272, 14304, 14336, 8032, 9792, 12704, 13280, 11680, 11968]),
}


@lru_cache
def firmware():
    data = FW.read_bytes()
    if hashlib.sha256(data).hexdigest() != "824b1cfbaca58e29351bf997eb385bc04eb84da8006074968dff5764dd7ef7a8":
        raise ValueError("EG fingerprint mismatch")
    return data


class Replay:
    def __init__(self, version, mask):
        u = self.u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        for a, n in [(REG, 0x20000), (STATE, 4096), (COPY & ~4095, 4096),
                     (0x15640000, 0x40000), (END, 4096)]:
            u.mem_map(a, n)
        for a, n in [(0x40CC5000, 8192), (0x4296C000, 4096), (0x41663000, 4096),
                     (0x406DB000, 4096), (0x43F82000, 4096),
                     (0x40C5A000, 0x4000), (0x40C30000, 0x20000), (0x40C71000, 0x4000), (0x4165F000, 4096),
                     (0x41036000, 4096), (0x41248000, 4096),
                     (0xA02980000, 0x4000), (0xA02BA3000, 4096), (0xA02B3C000, 4096)]:
            off = a - (DATA if a > REG - 0x10000000 else EG)
            u.mem_map(a, n)
            u.mem_write(a, firmware()[off:off+n])
        self.writes = []
        u.hook_add(UC_HOOK_MEM_WRITE, self.store, begin=0x15640000, end=0x1567ffff)
        self.version = version
        if version:
            sha, entries = PATCHES[version]
            path = ROOT / ".local/m7/diagnostic/WL.PATCH" if version == 12 else ZS / f"WL_ZS2_V{version}.PATCH"
            blob = path.read_bytes()
            if hashlib.sha256(blob).hexdigest() != sha or zlib.crc32(blob[64:]) != self.get_blob_crc(blob):
                raise ValueError("WL package mismatch")
            self.entries = dict(zip("bld reg size pre post tick stop enc nctg".split(), entries))
            u.mem_map(0x40900000, 0x6000)
            u.mem_write(0x40900000, blob[64:])
            self.put(STATE, "9I", 0x3146474F, version, int(bool(mask)), 0, 0, 0, 3, 1, mask)
        # Workpack's runtime geometry as a fixture. The file initializer differs.
        self.initial = self.sensor(REC)
        self.put(REC + 6, "H", 5600)
        for i in (2, 0x19e, 0x1f4):
            self.put(REC + i, "H", 3184)
        u.mem_write(REC + 0x202, bytes(u.mem_read(BLOCK + 0x30, 16)))

    @staticmethod
    def get_blob_crc(blob):
        return struct.unpack_from("<I", blob, 44)[0]

    def store(self, u, access, addr, size, value, _):
        self.writes.append([hex(u.reg_read(PC)), hex(addr), hex(value)])

    def get(self, addr, fmt="I"):
        return struct.unpack("<" + fmt, self.u.mem_read(addr, struct.calcsize("<" + fmt)))

    def put(self, addr, fmt, *values):
        self.u.mem_write(addr, struct.pack("<" + fmt, *values))

    def run(self, start, end=END, **regs):
        u = self.u
        u.reg_write(SP, REG + 0x10000)
        u.reg_write(LR, END)
        for key, val in regs.items():
            u.reg_write(X + int(key[1:]), val)
        try:
            u.emu_start(start, end, count=20000)
        except Exception as exc:
            raise RuntimeError(f"{start:#x} failed at {u.reg_read(PC):#x}") from exc
        if u.reg_read(PC) != end:
            raise RuntimeError(f"unexpected exit {u.reg_read(PC):#x}")
        return u.reg_read(X) & 0xffffffff

    def hook(self, name, **regs):
        self.u.mem_write(REG, bytes(256))
        for key, val in regs.items():
            self.put(REG + 8 * int(key[1:]), "Q", val)
        if self.version:
            self.run(0x40900000 + self.entries[name], x0=REG)
        return self.get(REG, "29Q")

    def sensor(self, base):
        return [self.get(base + i, "H")[0] for i in (6, 2, 0x19e, 0x1f4)]

    def copy(self):
        self.u.mem_write(COPY, bytes(self.u.mem_read(REC, 0x1c)))
        self.hook("pre", x0=COPY+0x1c, x1=REC+0x19c, x2=0x78)
        self.run(0x41248500, x0=COPY+0x1c, x1=REC+0x19c, x2=0x78)
        self.hook("post")

    def scaler(self):
        self.u.mem_write(REG + 0x10000, bytes(0x70))
        self.run(0x41036288, 0x410362fc, x0=SIZE+256, x19=SIZE)
        regs = self.hook("size", **{f"x{i}": self.u.reg_read(X+i) for i in range(26)})
        self.run(0x410362fc, 0x410366bc, **{f"x{i}": v for i, v in enumerate(regs)})
        words = self.get(SIZE, "54H")
        return dict(sens_h=words[37], act_h=words[7], crop_y=words[17],
                    mid_h=words[9], out_h=words[1], x19=words)

    def descriptor(self, name, height):
        if name == "bld":
            channel = 500
            raw = self.builder(1, 0, 0 if height == 2176 else 2)
        else:
            channel = 498
            stack = REG + 0x10010
            self.u.mem_write(stack, bytes(0x5c))
            self.run(0x40cc6124, 0x40cc6350, x19=1, x20=2, x21=0, x22=0, x23=0, x25=1)
            raw = bytes(self.u.mem_read(stack, 0x5c))
        self.u.mem_write(DESC, raw)
        self.put(CTX, "I", channel)
        before = self.get(DESC+32, "9I")
        self.hook(name, x1=DESC)
        self.writes = []
        rc = self.run(0x40c71cc8, x0=CTX, x1=DESC)
        if rc:
            raise ValueError(f"descriptor rejected rc={rc}")
        self.run(0x40c74a10, x0=CTX)
        return dict(name=name, channel=channel, raw_before=raw.hex(),
                    raw_after=self.u.mem_read(DESC, 0x5c).hex(), before=before, after=self.get(DESC+32, "9I"),
                    h=self.get(DESC+48, "H")[0], pad=self.get(DESC+64, "H")[0],
                    f42=self.get(DESC+66, "H")[0], writes=self.writes,
                    active=self.get(STATE+20)[0])

    def builder(self, fmt, alt, mode):
        # Begin after the stock memset. Stop before the context lookup.
        stack = REG + 0x10010
        self.u.mem_write(stack, bytes(0x5c))
        self.run(0x40cc55b4, 0x40cc5bc0, x19=fmt, x20=2, x21=alt, x22=mode)
        return bytes(self.u.mem_read(stack, 0x5c))

    def reservations(self):
        slots = {}
        if self.version:
            offsets = ([0x2940, 0x1820, 0x2840, 0x17a0, 0xf20, 0x27a0] if self.version == 10
                       else [0x2620, 0x1860, 0x2520, 0x17e0, 0xf60, 0x2820])
            if self.version == 12:
                offsets = [0x23a0, 0x1860, 0x22a0, 0x17e0, 0xf60, 0x25a0]
            self.entries.update(zip("49b 49a 50b 50a dims_b dims_a".split(), offsets))
        for key, slot, count in [("49", 0xa02b3cce0, 14), ("50", 0xa02b3ce20, 5)]:
            original = self.get(slot)[0]
            n = self.hook(key+"b", x1=count)[1]
            size = self.get(slot)[0]
            self.hook(key+"a")
            slots[key] = dict(size=size, count=n, budget=count*original, used=size*n,
                              restored=self.get(slot)[0] == original, slot=hex(slot))
        return slots

    def dims(self, t):
        self.put(PARAM, "II", t, 2)
        self.put(PARAM+8, "HH", 5600, 3184)
        self.hook("dims_b", x0=PARAM, x1=PARAM+8)
        self.hook("dims_a", x0=1)
        return self.get(PARAM+8, "HH")[1]

    def encoder(self, height):
        # Synthetic VDI capabilities, no device boot implied.
        for p in (0xa0280d000, 0xa02e49000):
            self.u.mem_map(p, 4096)
        for addr, value in [(0xa0280dd18, 2), (0xa02e49dd8, 4096),
                            (0xa02e49de0, 2), (0xa02e49e20, 1)]:
            self.put(addr, "I", value)
        for i, value in [(12, 12), (20, 3840), (24, height), (36, 30),
                         (176, 10), (0x410, 1), (0xbc, 1), (0x100, 1)]:
            self.put(PARAM+i, "I", value)
        self.hook("enc", x0=PARAM)
        return self.run(0x40c414b8, x0=PARAM)

    def nctg(self):
        # Stock table index 2 selects 3840x2160. Execute the real serializer
        # including the indirect call made from the installed wrapper.
        self.put(SIZE+0x20c, "I", 2)
        entry = self.get(0xa02983678, "Q")[0]
        if entry != (0x40900000 + self.entries["nctg"] if self.version else 0x406db0d8):
            raise ValueError(f"unknown serializer {entry:#x}")
        if self.run(entry, x0=SIZE+0x200, x1=PARAM) != 1:
            raise ValueError("NCTG serializer failed")
        return hex(self.get(PARAM+196)[0])


def window(desc, addr):
    # Use the last RMW at the requested address. Missing stores are fatal.
    return int(next(v for _, a, v in reversed(desc["writes"]) if int(a,16) == addr), 16) >> 16


def model_sequence(desc, scaler, copies, coded, rc):
    """Conditional contract, not a measured hardware wait predicate."""
    states = ["preview", "start"]
    y = window(desc[2], 0x15661244)
    uv = window(desc[2], 0x15661644)
    if rc or not y or not uv:
        states.append("reject")
    elif min(copies) < scaler["sens_h"]:
        states.append("wait_input")
    else:
        states.extend(["record", "stop"])
        restored = (window(desc[3], 0x15661244) == 2160 and
                    window(desc[3], 0x15661644) == 1080 and not desc[3]["active"])
        states.append("preview" if restored else "wait_restore")
    return dict(states=states, y_window=y, uv_window=uv,
                input_deficit=max(0, scaler["sens_h"] - min(copies)),
                missing_y=max(0, coded-y), missing_uv=max(0, coded//2-uv))


def evaluate(version, mask, early_copy=False):
    a = Replay(version, mask)
    # Replay two orderings because OG_FLIGHT aggregates do not timestamp copy vs tick.
    if early_copy:
        a.copy()
    pools = a.reservations()
    desc = [a.descriptor("reg", 2160) for _ in range(2)]
    a.hook("tick")
    if not early_copy:
        a.copy()
    dims = {str(t): a.dims(t) for t in (3, 6)}
    a.u.mem_write(PARAM, bytes(4096))
    geom = [a.get(0xa02ba0000+i, "H")[0] for i in (0x3236,0x3262,0x328e,0x37aa,0x37ae,0x379e)]
    scaler = a.scaler()
    rec = a.sensor(REC)
    copies = [a.get(COPY+i, "H")[0] for i in (2, 30, 0x74)]
    blocks = {k: a.get(addr, "8H") for k, addr in
              [("open", BLOCK), ("stock", BLOCK+48), ("rec", REC+0x202), ("copy", COPY+0x82)]}
    coded = desc[1]["h"]  # Test input, not evidence of encoder negotiation.
    rc = a.encoder(coded)
    nctg = a.nctg()
    start = a.descriptor("bld", 2176)
    desc.append(start)
    a.put(PARAM+4, "I", 1)
    a.put(PARAM+18, "H", coded)
    stop_mode = a.hook("stop", x0=1, x1=3 if coded == 2560 else 2, x23=PARAM)[1]
    if stop_mode != 2:
        raise ValueError(f"unexpected stop mode {stop_mode}")
    stop = a.descriptor("bld", 2160)
    desc.extend([stop, a.descriptor("reg", 2160)])
    alerts = []
    for pool, reservation in pools.items():
        if reservation["used"] > reservation["budget"] or not reservation["restored"]:
            alerts.append(f"pool {pool} overflow or restore failure at {reservation['slot']}")
    if rc:
        alerts.append(f"0x40c414b8 reject {rc}")
    if geom[-1] != coded:
        alerts.append(f"0x0a02ba379e table output {geom[-1]} differs from coded {coded}")
    if int(nctg, 16) != (coded << 16 | 3840):
        alerts.append(f"0x406db11c NCTG {nctg} differs from coded {coded}")
    if geom[:2] != [scaler["sens_h"]]*2:
        alerts.append("0x410362fc geom table differs from scaler sensor height")
    if desc[-1]["active"]:
        alerts.append("0x40cc6358 final reg rearmed session without intervening mode reset")
    if len(set(rec[1:] + copies + [scaler["sens_h"]])) != 1:
        alerts.append(f"0x410816b4/0x410362fc REC6={rec[1:]} COPY={copies} ISP={scaler['sens_h']}")
    if scaler["sens_h"] > min(copies):
        alerts.append("0x410365e0 simulated input starvation")
    if scaler["crop_y"] + scaler["act_h"] > scaler["sens_h"]:
        alerts.append("0x41036650 crop exceeds input")
    for d in desc:
        stride, h = d["after"][1], d["h"]
        y, uv = d["after"][0], d["after"][2]
        if d["name"] == "bld":
            y, uv = uv, y
        if y < stride*h or uv < stride*(h//2):
            alerts.append(f"0x40c71cc8 {d['name']} plane capacity exceeded")
    # Upper bound from the programmed output window. Never assert DMA ownership.
    model = model_sequence(desc, scaler, copies, coded, rc)
    limit = min(coded, model["y_window"], scaler["out_h"])
    if start["h"] < coded:
        alerts.append(f"0x40c72b44 window short {start['h']}..{coded-1}")
    if scaler["out_h"] < coded:
        alerts.append(f"0x410365ec scaler short {scaler['out_h']} < {coded}")
    if stop["h"] != 2160 or stop["active"]:
        alerts.append(f"0x40e4667c stop mismatch h={stop['h']} active={stop['active']}")
    if start["pad"] and coded == start["h"]:
        alerts.append(f"0x40c72bb4 +40={start['pad']} semantics unverified")
    return dict(scope="Unicorn + assumed schedule, no measured DMA or IRQ", version=version,
                mask=hex(mask), early_copy=early_copy, file_initializer=a.initial, rec6=rec,
                copies=copies, blocks=blocks, geom=geom, dims=dims, pools=pools, scaler=scaler, descriptors=desc, coded=coded,
                check_rc=rc, nctg=nctg, stop_mode=stop_mode, rec_after_stop=a.sensor(REC),
                y_limit=limit, uv_limit=min(limit//2, model["uv_window"]), model=model, alerts=alerts)


CASES = [(0, 0), (11, 0), (11, 0xea), (11, 0x20fa), (10, 0xee), (11, 0xee),
         (11, 0x7fa), (11, 0x20fe), (11, 0x30fe), (11, 0x30ee), (12, 0x30ee),
         (12, 0x20ee), (12, 0x30e6), (12, 0x07fe), (12, 0x17fe)]


if __name__ == "__main__":
    results = {}
    for version, mask in CASES:
        for early in (False, True):
            name = f"v{version}-{mask:04x}-{'early' if early else 'late'}"
            r = results[name] = evaluate(version, mask, early)
            print(name, r["y_limit"], r["alerts"])
    out = ROOT / ".local/m7"
    out.mkdir(parents=True, exist_ok=True)
    (out / "replay.json").write_text(json.dumps(results, indent=2))

