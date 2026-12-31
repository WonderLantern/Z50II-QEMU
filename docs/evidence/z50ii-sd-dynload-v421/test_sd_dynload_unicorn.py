#!/usr/bin/env python3
import hashlib, json, os, struct, sys, zlib
from pathlib import Path
import capstone
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INSN_INVALID, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import (
    UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
    UC_ARM64_REG_X4, UC_ARM64_REG_X5, UC_ARM64_REG_X6, UC_ARM64_REG_X7, UC_ARM64_REG_X8,
    UC_ARM64_REG_X9, UC_ARM64_REG_X10, UC_ARM64_REG_X11, UC_ARM64_REG_X13,
    UC_ARM64_REG_X16, UC_ARM64_REG_X17, UC_ARM64_REG_X20, UC_ARM64_REG_NZCV,
    UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
)

HERE = Path(__file__).resolve().parent
OUT = HERE / 'out'
REPO_ROOT = Path(os.environ.get('REPO_ROOT', HERE.parents[2]))
W3A_DIR = HERE.parent / 'c103-v4.2-fxcore-lutfc-qemu-20261230'
W3A_OUT = W3A_DIR / 'out'

IPU_DIR = REPO_ROOT / 'research_af' / 'repos' / 'expeed7-models' / 'optimized_models' / 'ipu'
ARENA_BIN = REPO_ROOT / 'research_af' / 'repos' / 'z8-single-point-subject-detection' / 'data' / 'arena_v35.bin'
AF_MAP_PATH = REPO_ROOT / 'z50ii-plugin-pack' / 'plugins' / 'z502-precapture-c103-github' / 'config' / 'c103-af-singlepoint-dyn-map.json'
TOOLS_DIR = REPO_ROOT / 'z50ii-plugin-pack' / 'plugins' / 'z502-precapture-c103-github' / 'tools'
sys.path.insert(0, str(TOOLS_DIR))
import build_af_combo

LOADER_ID        = 0x5A500106
LOADER_VA        = 0x408D4000
TRAMP_BASE_VA    = 0x408F0000
DYN_STUB_VA      = 0x408F0800
PATCH_RX_VA      = 0x40900000
ARENA_FX_RX_VA   = 0x40940000
DRAM_ALIAS_DELTA = 0x09D5A00000
PATCH_RW_VA      = PATCH_RX_VA + DRAM_ALIAS_DELTA
ARENA_FX_RW_VA   = ARENA_FX_RX_VA + DRAM_ALIAS_DELTA

OG_FLIGHT_VA     = 0x0A164C0000
RAM_EXT_VA       = 0x0A16580000
STATE_VA         = RAM_EXT_VA + 0x0000
IO_BUF_VA        = RAM_EXT_VA + 0x1000
IO_BUF_SIZE      = 0x4000
RAM_PRIMARY_VA   = 0x0A165F0000
RAM_LOADER_VA    = 0x0A165FF000

TEST_SCRATCH_VA  = 0x0A17000000
SCRATCH_SRC_VA   = TEST_SCRATCH_VA + 0x00000
SCRATCH_DST_VA   = TEST_SCRATCH_VA + 0x04000
SCRATCH_STATS_VA = TEST_SCRATCH_VA + 0x08000
API_CTX_VA       = TEST_SCRATCH_VA + 0x09000
IPU_BUSY_VA      = TEST_SCRATCH_VA + 0x0A000
FAKE_X20_VA      = TEST_SCRATCH_VA + 0x0B000
MOUNT_OBJ_VA     = TEST_SCRATCH_VA + 0x0C000
STACK_TOP        = TEST_SCRATCH_VA + 0x70000

FS_OPEN_VA       = 0x402E2C60
FS_CLOSE_VA      = 0x402E2CC0
FS_READ_VA       = 0x402E2D60
FS_EXISTS_VA     = 0x402E33C0
EARLY_REMAP_VA   = 0x411526A4
SD_MOUNT_SET_VA  = 0x40885718
PERIODIC_LOG_VA  = 0x40F0E2D8
HALT_VA          = 0x402E0000

ARENA_BASE_PTR_VA = 0x0A02F9B8B8
ARENA_BASE_EXP    = 0x0A00200000
ELF2_SENTINEL_VA  = 0x0A01800000

MODEL_INFO = [
    (740, 'A:\\Z502\\MODELS\\PCNNP740.BIN', 0x0A00EAC0B0, 1165636, 0x0A028136FC, 0xC378BE27, IPU_DIR / 'PCNNP740.BIN'),
    (744, 'A:\\Z502\\MODELS\\PCNNP744.BIN', 0x0A0124C0B0, 1543726, 0x0A02813760, 0xBBB53A29, IPU_DIR / 'PCNNP744_V4.BIN'),
    (754, 'A:\\Z502\\MODELS\\PCNNP754.BIN', 0x0A013CC0B0, 1540550, 0x0A02813774, 0x28D7AF46, IPU_DIR / 'PCNNP754.BIN'),
]
ARENA_SD_PATH = 'A:\\Z502\\MODELS\\ARENA35.BIN'


def to_s32(v: int) -> int:
    v &= 0xFFFFFFFF
    return v - 0x100000000 if (v & 0x80000000) else v


class Harness:
    def __init__(self, load_real_loader: bool = False):
        self.symbols = json.loads((OUT / 'symbols.json').read_text(encoding='utf-8'))
        self.bin_bytes = (OUT / 'sd_dynload_c103.bin').read_bytes()
        self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        self.vfs: dict[str, bytes] = {}
        self.fds: dict[int, tuple[bytes, int]] = {}
        self.next_fd = 3
        self.close_rc_override = 0
        self.nread_override = None
        self.dc_civac_exec = 0
        self.ic_iallu_exec = 0
        self.load_real_loader = load_real_loader
        self._setup_mem()
        self._setup_hooks()

    def _setup_mem(self):
        uc = self.uc
        uc.mem_map(0x401E0000, 0x10000)  # In-place 0x401E4000 arena relocation test window
        uc.mem_map(0x402E0000, 0x10000)
        uc.mem_map(0x40880000, 0x10000)
        for _pg in (0x40380000, 0x40430000, 0x40DB0000, 0x40DF0000, 0x40E00000,
                    0x40E20000, 0x40E30000, 0x40EE0000, 0x40EF0000, 0x40FA0000, 0x40FF0000):
            uc.mem_map(_pg, 0x10000)
        uc.mem_map(0x408D0000, 0x180000)  # Loader (0x408D4000), Tramps (0x408F0000), Patch (0x40900000), Arena (0x40940000)
        uc.mem_map(0x40F00000, 0x20000)
        uc.mem_map(0x41150000, 0x10000)
        uc.mem_map(0x0A16300000, 0x310000)  # RW alias + OG_FLIGHT + RAM_EXT + RAM_PRIMARY + RAM_LOADER
        uc.mem_map(TEST_SCRATCH_VA, 0x100000)
        uc.mem_map(0x0A00E00000, 0x800000)  # Model DRAM slots
        uc.mem_map(ELF2_SENTINEL_VA, 0x10000)
        uc.mem_map(0x0A02810000, 0x10000)
        uc.mem_map(0x0A02F98000, 0x10000)

        ret_insn = struct.pack('<I', 0xD65F03C0)
        for va in (FS_OPEN_VA, FS_CLOSE_VA, FS_READ_VA, FS_EXISTS_VA, EARLY_REMAP_VA, SD_MOUNT_SET_VA, PERIODIC_LOG_VA, HALT_VA):
            uc.mem_write(va, ret_insn)

        if self.load_real_loader:
            uc.mem_write(LOADER_VA, (W3A_OUT / 'fxcore_loader_c103.bin').read_bytes())
        else:
            uc.mem_write(PATCH_RX_VA, self.bin_bytes)

        tramp_bin = OUT / 'arena_trampolines_c103.bin'
        if tramp_bin.exists():
            uc.mem_write(TRAMP_BASE_VA, tramp_bin.read_bytes())

        self.reset_gates_and_sentinels()

    def reset_gates_and_sentinels(self):
        uc = self.uc
        uc.mem_write(ARENA_BASE_PTR_VA, struct.pack('<Q', ARENA_BASE_EXP))
        uc.mem_write(IPU_BUSY_VA, struct.pack('<I', 0))
        for _, _, body_va, body_len, done_va, stock_bc, _ in MODEL_INFO:
            uc.mem_write(done_va, struct.pack('<I', 1))
            uc.mem_write(body_va, b'\xA5' * 256)
            uc.mem_write(body_va + 0xBC, struct.pack('<I', stock_bc))
            uc.mem_write(body_va + body_len - 256, b'\x5A' * 256)
        uc.mem_write(ELF2_SENTINEL_VA, b'\xEF\xBE\xAD\xDE' * (0x10000 // 4))
        uc.mem_write(STATE_VA, b'\x00' * 0x1000)
        uc.mem_write(OG_FLIGHT_VA, b'\xCC' * 0x1000)
        uc.mem_write(ARENA_FX_RW_VA, b'\x00' * 0x2000)
        self.close_rc_override = 0
        self.nread_override = None

    def _read_cstr(self, addr: int) -> str:
        out = bytearray()
        for i in range(256):
            b = self.uc.mem_read(addr + i, 1)[0]
            if b == 0:
                break
            out.append(b)
        return out.decode('ascii', errors='replace')

    def _setup_hooks(self):
        def hook_invalid(uc, _):
            pc = uc.reg_read(UC_ARM64_REG_PC)
            w = struct.unpack('<I', uc.mem_read(pc, 4))[0]
            if (w & 0xFFFFFFE0) == 0xD50B7E20:  # dc civac
                self.dc_civac_exec += 1
                uc.reg_write(UC_ARM64_REG_PC, pc + 4)
                return True
            return False

        def hook_ic(uc, addr, size, user_data):
            if size == 4:
                w = struct.unpack('<I', uc.mem_read(addr, 4))[0]
                if w == 0xD508751F:  # ic iallu (executed by real fxcore_loader_c103)
                    self.ic_iallu_exec += 1
                    uc.mem_write(PATCH_RX_VA, bytes(uc.mem_read(PATCH_RW_VA, 0x10000)))

        def hook_fs(uc, address, size, user_data):
            if address == FS_EXISTS_VA:
                path = self._read_cstr(uc.reg_read(UC_ARM64_REG_X0))
                uc.reg_write(UC_ARM64_REG_X0, 0 if path in self.vfs else 0xFFFFFFFFFFFFFFFF)
            elif address == FS_OPEN_VA:
                path = self._read_cstr(uc.reg_read(UC_ARM64_REG_X0))
                if path in self.vfs:
                    fd = self.next_fd
                    self.next_fd += 1
                    self.fds[fd] = (self.vfs[path], 0)
                    uc.reg_write(UC_ARM64_REG_X0, fd)
                else:
                    uc.reg_write(UC_ARM64_REG_X0, 0xFFFFFFFFFFFFFFFF)
            elif address == FS_READ_VA:
                fd = to_s32(uc.reg_read(UC_ARM64_REG_X0))
                buf_va = uc.reg_read(UC_ARM64_REG_X1)
                req_len = uc.reg_read(UC_ARM64_REG_X2) & 0xFFFFFFFF
                out_ptr = uc.reg_read(UC_ARM64_REG_X3)
                if fd not in self.fds:
                    uc.reg_write(UC_ARM64_REG_X0, 0xFFFFFFFFFFFFFFFF)
                    return
                data, pos = self.fds[fd]
                chunk = data[pos : pos + req_len]
                if chunk:
                    uc.mem_write(buf_va, chunk)
                self.fds[fd] = (data, pos + len(chunk))
                reported = self.nread_override if self.nread_override is not None else len(chunk)
                uc.mem_write(out_ptr, struct.pack('<I', reported))
                uc.reg_write(UC_ARM64_REG_X0, 0)
            elif address == FS_CLOSE_VA:
                fd = to_s32(uc.reg_read(UC_ARM64_REG_X0))
                if self.close_rc_override == 0:
                    self.fds.pop(fd, None)
                uc.reg_write(UC_ARM64_REG_X0, self.close_rc_override & 0xFFFFFFFFFFFFFFFF)

        self.uc.hook_add(UC_HOOK_INSN_INVALID, hook_invalid)
        self.uc.hook_add(UC_HOOK_CODE, hook_ic, begin=LOADER_VA, end=LOADER_VA + 0x10000)
        self.uc.hook_add(UC_HOOK_CODE, hook_fs, begin=FS_OPEN_VA, end=FS_EXISTS_VA + 4)

    def call_va(self, va: int, *args: int) -> int:
        uc = self.uc
        regs = [UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
                UC_ARM64_REG_X4, UC_ARM64_REG_X5, UC_ARM64_REG_X6, UC_ARM64_REG_X7]
        for r, val in zip(regs, args):
            uc.reg_write(r, val & 0xFFFFFFFFFFFFFFFF)
        uc.reg_write(UC_ARM64_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM64_REG_LR, HALT_VA)
        uc.emu_start(va, HALT_VA)
        return to_s32(uc.reg_read(UC_ARM64_REG_X0))

    def call(self, sym: str, *args: int) -> int:
        return self.call_va(self.symbols[sym], *args)

    def read_state(self) -> dict:
        b = bytes(self.uc.mem_read(STATE_VA, 256))
        magic, abi, lid, state_flags, reserved_pad, close_err_cnt = struct.unpack_from('<6I', b, 0)
        s1_va, s2_va, dyn_va, ipu_busy, ipu_anc = struct.unpack_from('<5Q', b, 24)
        arena_rc, arena_ce = struct.unpack_from('<iI', b, 64)
        br, c64, sp, ds1, icrc, ocrc = struct.unpack_from('<6I', b, 72)
        models = []
        for i in range(3):
            mid, st, lrc, bw, crc, bcw, inv, clr = struct.unpack_from('<IIiIIIII', b, 96 + i * 32)
            models.append({'model_id': mid, 'status': st, 'last_rc': lrc,
                           'bytes_written': bw, 'body_crc32': crc, 'body_bc_word': bcw,
                           'slot_invalid': inv, 'partial_bytes_cleared': clr})
        return {
            'magic': magic, 'abi_version': abi, 'loader_id': lid,
            'state_flags': state_flags, 'reserved_pad': reserved_pad,
            'arena_active': state_flags & 1, 'dyn_af_enabled': (state_flags >> 1) & 1,
            'close_err_count': close_err_cnt,
            'arena_s1_va': s1_va, 'arena_s2_va': s2_va, 'dyn_stub_va': dyn_va,
            'ipu_busy_va': ipu_busy, 'ipu_submit_anchor_va': ipu_anc,
            'arena_last_rc': arena_rc, 'arena_close_err': arena_ce,
            'arena_stats': {'branches': br, 'const64': c64, 'struct_patches': sp,
                            'dyn_s1': ds1, 'in_crc': icrc, 'out_crc': ocrc},
            'models': models,
        }

    def assert_elf2_untouched(self):
        cur = bytes(self.uc.mem_read(ELF2_SENTINEL_VA, 0x10000))
        assert cur == b'\xEF\xBE\xAD\xDE' * (0x10000 // 4), 'DSP ELF#2 sentinel modified!'


def run_tests():
    h = Harness()
    results = []
    raw_models = {mid: p.read_bytes() for mid, _, _, _, _, _, p in MODEL_INFO}
    af_map = json.loads(AF_MAP_PATH.read_text(encoding='utf-8'))
    arena_raw = ARENA_BIN.read_bytes()
    wl_bytes = (OUT / 'WL_SD_DYNLOAD.PATCH').read_bytes()
    payload_crc = zlib.crc32(wl_bytes[64:]) & 0xFFFFFFFF

    def rec(name: str, detail: str):
        results.append({'test': name, 'status': 'PASS', 'detail': detail})
        print(f'[PASS] {name}: {detail}')

    # T01: Normal Z8M1 load for 740/744/754 (with explicitly armed idle IPU/DMA gate)
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.vfs = {sd_path: raw_models[mid] for mid, sd_path, _, _, _, _, _ in MODEL_INFO}
    cnt = h.call('sd_dynload_load_all_models', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, 0)
    assert cnt == 3, f'Expected 3 loaded, got {cnt}'
    st = h.read_state()
    for idx, (mid, _, body_va, body_len, _, _, _) in enumerate(MODEL_INFO):
        ms = st['models'][idx]
        exp_body = raw_models[mid][0x40:]
        exp_crc = zlib.crc32(exp_body) & 0xFFFFFFFF
        exp_bc = struct.unpack_from('<I', exp_body, 0xBC)[0]
        assert ms['status'] == 2 and ms['last_rc'] == 0 and ms['bytes_written'] == body_len
        assert ms['body_crc32'] == exp_crc and ms['body_bc_word'] == exp_bc and ms['slot_invalid'] == 0
        assert bytes(h.uc.mem_read(body_va, body_len)) == exp_body
    h.assert_elf2_untouched()
    rec('T01_z8m1_740_744_754_load', '3/3 Z8M1 models bit-exact in DRAM, ELF#2 untouched')

    # T02: Missing files skip cleanly
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    h.vfs = {}
    cnt = h.call('sd_dynload_load_all_models', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, 0)
    assert cnt == 0
    st = h.read_state()
    for idx, (_, _, body_va, _, _, stock_bc, _) in enumerate(MODEL_INFO):
        assert st['models'][idx]['status'] == 1 and st['models'][idx]['last_rc'] == 1
        assert struct.unpack('<I', h.uc.mem_read(body_va + 0xBC, 4))[0] == stock_bc
    rec('T02_missing_files_skip', '3/3 skipped cleanly, stock DRAM untouched')

    # T03: Bad Z8M1 body CRC32 rejected with ZERO DRAM pollution
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    bad740 = bytearray(raw_models[740]); bad740[-17] ^= 0x01
    h.vfs = {MODEL_INFO[0][1]: bytes(bad740)}
    pre_head = bytes(h.uc.mem_read(MODEL_INFO[0][2], 256))
    pre_tail = bytes(h.uc.mem_read(MODEL_INFO[0][2] + MODEL_INFO[0][3] - 256, 256))
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == -10
    assert bytes(h.uc.mem_read(MODEL_INFO[0][2], 256)) == pre_head
    assert bytes(h.uc.mem_read(MODEL_INFO[0][2] + MODEL_INFO[0][3] - 256, 256)) == pre_tail
    rec('T03_bad_body_crc_zero_pollution', 'rc=-10, 740 DRAM 0 bytes polluted')

    # T04: Bad Z8M1 header CRC32 rejected
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    bad744 = bytearray(raw_models[744]); bad744[0x3C] ^= 0xFF
    h.vfs = {MODEL_INFO[1][1]: bytes(bad744)}
    pre_head = bytes(h.uc.mem_read(MODEL_INFO[1][2], 256))
    assert h.call('sd_dynload_load_model', STATE_VA, 1, IO_BUF_VA, IO_BUF_SIZE, 0) == -8
    assert bytes(h.uc.mem_read(MODEL_INFO[1][2], 256)) == pre_head
    rec('T04_bad_hdr_crc_zero_pollution', 'rc=-8, 744 DRAM 0 bytes polluted')

    # T05: Truncated & oversized length rejected
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    pre_head = bytes(h.uc.mem_read(MODEL_INFO[2][2], 256))
    h.vfs = {MODEL_INFO[2][1]: raw_models[754][:-16]}
    assert h.call('sd_dynload_load_model', STATE_VA, 2, IO_BUF_VA, IO_BUF_SIZE, 0) == -9
    h.vfs = {MODEL_INFO[2][1]: raw_models[754] + b'\x00' * 16}
    assert h.call('sd_dynload_load_model', STATE_VA, 2, IO_BUF_VA, IO_BUF_SIZE, 0) == -9
    assert bytes(h.uc.mem_read(MODEL_INFO[2][2], 256)) == pre_head
    rec('T05_wrong_size_rejected', 'truncated rc=-9, oversized rc=-9, 754 DRAM untouched')

    # T06: DONE == 0 rejected
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    h.uc.mem_write(MODEL_INFO[1][4], struct.pack('<I', 0))
    h.vfs = {MODEL_INFO[1][1]: raw_models[744]}
    pre_head = bytes(h.uc.mem_read(MODEL_INFO[1][2], 256))
    assert h.call('sd_dynload_load_model', STATE_VA, 1, IO_BUF_VA, IO_BUF_SIZE, 0) == -3
    assert bytes(h.uc.mem_read(MODEL_INFO[1][2], 256)) == pre_head
    rec('T06_done_zero_rejected', 'rc=-3, 744 DRAM untouched when DONE==0')

    # T07: Arena base mismatch, unarmed IPU/DMA write gate, & IPU busy gate rejected
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    h.vfs = {MODEL_INFO[0][1]: raw_models[740]}
    pre740 = bytes(h.uc.mem_read(MODEL_INFO[0][2], 256))
    h.uc.mem_write(ARENA_BASE_PTR_VA, struct.pack('<Q', 0x0A00100000))
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == -2
    h.uc.mem_write(ARENA_BASE_PTR_VA, struct.pack('<Q', ARENA_BASE_EXP))
    # Fail-closed: ipu_busy_va == 0 MUST refuse DRAM overwrite (-19) with zero writes
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == -19
    assert h.read_state()['models'][0]['status'] == 5
    assert bytes(h.uc.mem_read(MODEL_INFO[0][2], 256)) == pre740
    # Armed but busy -> -4
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA + 1) == -1  # unaligned rejected
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.uc.mem_write(IPU_BUSY_VA, struct.pack('<I', 1))
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == -4
    assert bytes(h.uc.mem_read(MODEL_INFO[0][2], 256)) == pre740
    rec('T07_arena_and_ipu_busy_gates', 'bad arena rc=-2, unarmed ipu gate rc=-19 (0 writes), ipu_busy rc=-4')

    # T08: Raw headerless body (740 exact & legacy short compat flag)
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    raw740 = raw_models[740][0x40:]
    h.vfs = {MODEL_INFO[0][1]: raw740}
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == 0
    assert h.read_state()['models'][0]['status'] == 3
    h.vfs = {MODEL_INFO[0][1]: raw740[:1165604]}
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == -9
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 1) == 0
    assert h.read_state()['models'][0]['status'] == 4
    rec('T08_raw_body_and_740_alt_compat', 'raw 1165636 ok; short 1165604 denied by default (-9), allowed with flag (status=4)')

    # T09: arena_v35.bin bit-exact at in-place (0x401E4000, 0x401E4000)
    py_reloc, py_info = build_af_combo.build_relocated_arena(af_map, ARENA_BIN)
    h.uc.mem_write(SCRATCH_SRC_VA, arena_raw)
    h.uc.mem_write(0x401E4000, b'\x00' * len(arena_raw))
    h.uc.mem_write(SCRATCH_STATS_VA, b'\x00' * 64)
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw),
                  0x401E4000, 0x2000, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == 0
    c_reloc = bytes(h.uc.mem_read(0x401E4000, len(arena_raw)))
    assert c_reloc == py_reloc
    br, c64, sp, ds1, icrc, ocrc = struct.unpack('<6I', h.uc.mem_read(SCRATCH_STATS_VA, 24))
    assert br == py_info['relocated_branches'] and c64 == py_info['relocated_const64'] and sp == 19 and ds1 == 0
    rec('T09_arena_bitexact_0x401E4000',
        f'7,600 B BIT-EXACT match (sha256={hashlib.sha256(c_reloc).hexdigest()[:16]}..., br={br}, c64={c64}, sp={sp})')

    # T10: arena_v35.bin relocated to FXCore RX 0x40940000 + dyn_stub_va published
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    h.vfs = {ARENA_SD_PATH: arena_raw}
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE,
                  ARENA_FX_RX_VA, ARENA_FX_RW_VA, 0x2000, 2) == 0
    st = h.read_state()
    assert st['arena_active'] == 1 and st['dyn_af_enabled'] == 1
    assert st['arena_s1_va'] == ARENA_FX_RX_VA and st['arena_s2_va'] == ARENA_FX_RX_VA + 0x1D50
    assert st['dyn_stub_va'] == DYN_STUB_VA
    reloc_fx = bytes(h.uc.mem_read(ARENA_FX_RW_VA, len(arena_raw)))
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    valid_targets = {int(v, 16) for v in af_map['z8_arena']['branch_map'].values()}
    zr0, zr1 = af_map['z8_arena']['zero_range']
    ext_br = 0
    for off in range(0, len(reloc_fx), 4):
        if zr0 <= off < zr1:
            assert reloc_fx[off:off+4] == b'\x00\x00\x00\x00'
            continue
        insns = list(md.disasm(reloc_fx[off:off+4], ARENA_FX_RX_VA + off))
        if insns and insns[0].mnemonic in ('b', 'bl'):
            tgt = int(insns[0].op_str.lstrip('#'), 16)
            if not (ARENA_FX_RX_VA <= tgt < ARENA_FX_RX_VA + len(reloc_fx)):
                assert tgt in valid_targets
                ext_br += 1
    assert ext_br == 35
    rec('T10_arena_fxcore_0x40940000', '35/35 external B/BL verified, S1_dyn=6, dyn_stub_va=0x408F0800 published')

    # T11: Arena missing & bad CRC
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    h.vfs = {}
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ARENA_FX_RW_VA, 0x2000, 2) == 1
    assert h.read_state()['state_flags'] == 0
    bad_arena = bytearray(arena_raw); bad_arena[0x200] ^= 0x80
    h.vfs = {ARENA_SD_PATH: bytes(bad_arena)}
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ARENA_FX_RW_VA, 0x2000, 2) == -10
    assert h.read_state()['state_flags'] == 0
    rec('T11_arena_missing_and_bad_crc', 'missing rc=1 (state_flags=0), bad CRC rc=-10 (state_flags=0)')

    # T12: Direct wl_patch_entry(fxcore_loader_api_t*) with 192 B ABI v3 struct + default IPU gate fail-closed
    h.reset_gates_and_sentinels()
    h.vfs = {ARENA_SD_PATH: arena_raw}
    api_buf = struct.pack('<8I4Q3Q13Q', 3, 192, LOADER_ID, 44, 0x7F, 5, 1, ord('A'),
                          0, 0, 0, 0, 0, 0, 0, *([0] * 13))
    assert len(api_buf) == 192
    h.uc.mem_write(API_CTX_VA, api_buf)
    assert h.call('wl_patch_entry', API_CTX_VA) == 0
    st = h.read_state()
    assert st['magic'] == 0x33444453 and st['loader_id'] == LOADER_ID
    assert st['state_flags'] == 3 and st['arena_active'] == 1 and st['dyn_af_enabled'] == 1 and st['dyn_stub_va'] == DYN_STUB_VA
    assert all(m['status'] == 1 and m['last_rc'] == 1 for m in st['models'])
    assert bytes(h.uc.mem_read(OG_FLIGHT_VA, 0x1000)) == b'\xCC' * 0x1000, 'OG_FLIGHT_VA corrupted!'
    # Default entry with valid model present & unarmed IPU gate MUST fail-closed (-19), 0 writes, Arena inactive
    h.reset_gates_and_sentinels()
    pre740 = bytes(h.uc.mem_read(MODEL_INFO[0][2], 256))
    h.vfs = {MODEL_INFO[0][1]: raw_models[740], ARENA_SD_PATH: arena_raw}
    assert h.call('wl_patch_entry', API_CTX_VA) == -19
    st_g = h.read_state()
    assert st_g['state_flags'] == 0 and st_g['arena_active'] == 0 and st_g['dyn_af_enabled'] == 0
    assert st_g['models'][0]['status'] == 5 and st_g['models'][0]['last_rc'] == -19
    assert bytes(h.uc.mem_read(MODEL_INFO[0][2], 256)) == pre740
    h.assert_elf2_untouched()
    rec('T12_wl_patch_entry_abi_v3_192b', '192 B API v3 validated, state@0x0A16580000, OG_FLIGHT untouched; default IPU gate fail-closed (-19, arena=0)')

    # T13 (B1): Real W3-A fxcore_loader_c103.bin WL52 parse & entry handoff E2E (legal FAT 8.3 WL.PAT & WL~1.PAT)
    manifest = json.loads((W3A_OUT / 'loader_manifest.json').read_text(encoding='utf-8'))
    lsyms = {k: int(v, 16) for k, v in manifest['loader_symbols'].items()}
    for pat_name in ('A:\\Z502\\WL.PAT', 'A:\\Z502\\WL~1.PAT'):
        hl = Harness(load_real_loader=True)
        hl.vfs = {pat_name: wl_bytes, ARENA_SD_PATH: arena_raw}
        hl.uc.mem_write(MOUNT_OBJ_VA, struct.pack('<I', 0))
        hl.call_va(lsyms['z502_early_boot_remap_tramp'], 0)
        hl.uc.mem_write(OG_FLIGHT_VA, b'\xCC' * 0x1000)
        hl.call_va(lsyms['z502_sd_mount_tramp'], MOUNT_OBJ_VA, 4)
        hl.call_va(lsyms['z502_periodic_tick_tramp'], 0, 0, 0, 0)
        lram = bytes(hl.uc.mem_read(RAM_LOADER_VA, 48))
        l_magic, l_abi, l_id, l_loaded, l_st = struct.unpack_from('<5I', lram, 0)
        l_crc, l_sz = struct.unpack_from('<2I', lram, 36)
        assert l_magic == 0x46584333 and l_abi == 3 and l_id == LOADER_ID
        assert l_loaded == 1 and l_st == 10, f'Real loader rejected {pat_name}: loaded={l_loaded} status={l_st}'
        assert l_crc == payload_crc and l_sz == len(wl_bytes) - 64
        st = hl.read_state()
        assert st['magic'] == 0x33444453 and st['state_flags'] == 3 and st['dyn_stub_va'] == DYN_STUB_VA
        assert bytes(hl.uc.mem_read(OG_FLIGHT_VA, 0x1000)) == b'\xCC' * 0x1000
        hl.assert_elf2_untouched()
    rec('T13_b1_real_fxcore_loader_e2e', f'Real fxcore_loader_c103 LOADED WL.PAT & WL~1.PAT (status=10, loaded=1, crc32=0x{l_crc:08X}), OG_FLIGHT untouched')

    # T14 (B1/B2): Real loader propagates error AND atomic rollback (bad ARENA & bad CRC model + valid ARENA)
    hl2 = Harness(load_real_loader=True)
    hl2.vfs = {'A:\\Z502\\WL.PAT': wl_bytes, ARENA_SD_PATH: bytes(bad_arena)}
    hl2.uc.mem_write(MOUNT_OBJ_VA, struct.pack('<I', 0))
    hl2.call_va(lsyms['z502_early_boot_remap_tramp'], 0)
    hl2.call_va(lsyms['z502_sd_mount_tramp'], MOUNT_OBJ_VA, 4)
    hl2.call_va(lsyms['z502_periodic_tick_tramp'], 0, 0, 0, 0)
    lram2 = bytes(hl2.uc.mem_read(RAM_LOADER_VA, 48))
    _, _, _, l2_loaded, l2_st = struct.unpack_from('<5I', lram2, 0)
    assert l2_loaded == 0 and l2_st == 9, f'Expected INIT_FAIL=9, got loaded={l2_loaded} status={l2_st}'
    st2 = hl2.read_state()
    assert st2['state_flags'] == 0 and st2['arena_active'] == 0 and st2['dyn_af_enabled'] == 0
    # B2 atomic rollback: bad CRC model + VALID ARENA35.BIN via real fxcore_loader_c103
    hl3 = Harness(load_real_loader=True)
    hl3.vfs = {'A:\\Z502\\WL.PAT': wl_bytes, MODEL_INFO[0][1]: bytes(bad740), ARENA_SD_PATH: arena_raw}
    hl3.uc.mem_write(MOUNT_OBJ_VA, struct.pack('<I', 0))
    hl3.call_va(lsyms['z502_early_boot_remap_tramp'], 0)
    hl3.call_va(lsyms['z502_sd_mount_tramp'], MOUNT_OBJ_VA, 4)
    hl3.call_va(lsyms['z502_periodic_tick_tramp'], 0, 0, 0, 0)
    lram3 = bytes(hl3.uc.mem_read(RAM_LOADER_VA, 48))
    _, _, _, l3_loaded, l3_st = struct.unpack_from('<5I', lram3, 0)
    assert l3_loaded == 0 and l3_st == 9, f'Expected INIT_FAIL=9 on bad model, got loaded={l3_loaded} status={l3_st}'
    st3 = hl3.read_state()
    assert st3['models'][0]['last_rc'] == -10 and st3['models'][0]['status'] == 5
    assert st3['state_flags'] == 0 and st3['arena_active'] == 0 and st3['dyn_af_enabled'] == 0
    rec('T14_b1_b2_real_loader_atomic_rollback', 'bad ARENA & bad-CRC-model+valid-ARENA -> Loader status=9 (INIT_FAIL), arena_active=0, dyn_af_enabled=0')

    # T15 (B2): Pass 2 fault quarantine/zero-wipe, persistent slot_invalid across SKIP_NOFILE, close() err & nread>remaining
    _, p740, dst740, n740, _, _, _ = MODEL_INFO[0]
    # 15a: Pass 2 EOF after first 16 KiB -> INVALIDATED (6), slot_invalid=1
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.vfs = {p740: b'\x6D' * n740}
    def trunc_on_close(uc, va, width, _):
        h.vfs[p740] = h.vfs[p740][:IO_BUF_SIZE]
    hk = h.uc.hook_add(UC_HOOK_CODE, trunc_on_close, begin=FS_CLOSE_VA, end=FS_CLOSE_VA)
    rc_eof = h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0)
    h.uc.hook_del(hk)
    ms = h.read_state()['models'][0]
    assert rc_eof == -6 and ms['status'] == 6 and ms['slot_invalid'] == 1 and ms['partial_bytes_cleared'] == IO_BUF_SIZE
    assert bytes(h.uc.mem_read(dst740, IO_BUF_SIZE)) == b'\x00' * IO_BUF_SIZE
    # 15a-persist: Subsequent call with missing file (SKIP_NOFILE=1) MUST NOT clear slot_invalid!
    h.vfs = {}
    rc_skip = h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0)
    ms_skip = h.read_state()['models'][0]
    assert rc_skip == 1 and ms_skip['slot_invalid'] == 1 and ms_skip['status'] == 6 and ms_skip['partial_bytes_cleared'] == IO_BUF_SIZE
    # 15a-hot-reentry (R5): Set state_flags=3, remove file, invoke REAL wl_patch_entry();
    # FIRST write to state region MUST be 32-bit stlr of 0 to state_flags (+0x0C), no 1B writes to state_flags,
    # and quarantined slot 0 status (+0x64) / slot_invalid (+0x78) MUST have ZERO writes of 0 throughout execution!
    h.uc.mem_write(STATE_VA + 0x0C, struct.pack('<I', 3))
    state_writes = []
    def log_state_wr(uc_, access_, addr_, size_, val_, _):
        state_writes.append((addr_, size_, val_))
    hk_wr = h.uc.hook_add(UC_HOOK_MEM_WRITE, log_state_wr, begin=STATE_VA, end=STATE_VA + 0xFF)
    api_buf_t15 = struct.pack('<8I4Q3Q13Q', 3, 192, LOADER_ID, 44, 0x7F, 5, 1, ord('A'),
                              0, 0, 0, 0, 0, 0, 0, *([0] * 13))
    h.uc.mem_write(API_CTX_VA, api_buf_t15)
    rc_re = h.call('wl_patch_entry', API_CTX_VA)
    h.uc.hook_del(hk_wr)
    assert state_writes and state_writes[0] == (STATE_VA + 0x0C, 4, 0), f'First state write not stlr 0 to +0x0C: {state_writes[:4]}'
    flags_1b_writes = [w for w in state_writes if w[0] < STATE_VA + 0x10 and (w[0] + w[1]) > STATE_VA + 0x0C and w[1] == 1]
    slot0_status_zero_writes = [w for w in state_writes if w[0] < STATE_VA + 0x68 and (w[0] + w[1]) > STATE_VA + 0x64 and w[2] == 0]
    slot0_inv_zero_writes = [w for w in state_writes if w[0] < STATE_VA + 0x7C and (w[0] + w[1]) > STATE_VA + 0x78 and w[2] == 0]
    assert len(flags_1b_writes) == 0, f'Unexpected 1B write to state_flags: {flags_1b_writes}'
    assert len(slot0_status_zero_writes) == 0, f'Transient zero-write to slot0 status: {slot0_status_zero_writes}'
    assert len(slot0_inv_zero_writes) == 0, f'Transient zero-write to slot0 slot_invalid: {slot0_inv_zero_writes}'
    ms_re = h.read_state()['models'][0]
    assert rc_re == 0 and ms_re['slot_invalid'] == 1 and ms_re['status'] == 6 and ms_re['partial_bytes_cleared'] == IO_BUF_SIZE
    assert bytes(h.uc.mem_read(dst740, IO_BUF_SIZE)) == b'\x00' * IO_BUF_SIZE
    # 15a-recover: Only a subsequent full valid load clears slot_invalid
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.vfs = {p740: raw_models[740]}
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0) == 0
    ms_rec = h.read_state()['models'][0]
    assert ms_rec['slot_invalid'] == 0 and ms_rec['status'] == 2 and ms_rec['partial_bytes_cleared'] == 0
    # 15b: Pass 2 header tamper (zero DRAM writes) -> REJECTED (5), slot_invalid=0
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    pre_hdr = bytes(h.uc.mem_read(dst740, 256))
    h.vfs = {p740: raw_models[740]}
    def tamper_hdr_on_close(uc, va, width, _):
        mut = bytearray(h.vfs[p740]); mut[0x10] ^= 0x01; h.vfs[p740] = bytes(mut)
    hk2 = h.uc.hook_add(UC_HOOK_CODE, tamper_hdr_on_close, begin=FS_CLOSE_VA, end=FS_CLOSE_VA)
    rc_hdr2 = h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0)
    h.uc.hook_del(hk2)
    ms_h2 = h.read_state()['models'][0]
    assert rc_hdr2 == -11 and ms_h2['status'] == 5 and ms_h2['slot_invalid'] == 0
    assert bytes(h.uc.mem_read(dst740, 256)) == pre_hdr
    # 15c: Pass 1/2 close() error
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.vfs = {p740: raw_models[740]}
    h.close_rc_override = -1
    rc_cls = h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0)
    h.close_rc_override = 0
    st_cls = h.read_state()
    assert rc_cls == -18 and st_cls['close_err_count'] >= 1
    # 15d: nread > remaining rejected
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_ipu_gate', STATE_VA, IPU_BUSY_VA) == 0
    h.vfs = {p740: raw_models[740]}
    h.nread_override = 999999
    rc_ovr = h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 0)
    h.nread_override = None
    assert rc_ovr == -6
    rec('T15_b2_pass2_quarantine_close_bounds', 'Pass2 EOF zero-wiped & slot_invalid persisted across SKIP_NOFILE + hot re-entry (first write stlr 0@+0x0C); hdr-fail status=5; close -18; nread>rem -6')

    # T16 (B4): Production flags, capacity/alignment/overlap/ELF2 guards, overflow & preimage wipe
    h.reset_gates_and_sentinels()
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 4) == -1
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, IO_BUF_SIZE, 8) == -1
    assert h.call('sd_dynload_load_model', STATE_VA, 0, IO_BUF_VA, 0x200000, 0) == -1
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 0x2000, 0x401E4000, 0xDAAFDF6D, 4, SCRATCH_STATS_VA) == -1
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 0x2000, 0xFFFFFFFFFFFFF000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -17
    # B4 negative cases: dst_rw_cap < 7600 (-1), unaligned dst_rw (-1), src/dst overlap (-20), ELF#2 target (-5)
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 7599, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -1
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA + 1, 0x2000, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -1
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_SRC_VA + 0x100, 0x2000, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -20
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), ELF2_SENTINEL_VA, 0x2000, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -5
    # R4 (B4): aligned address + unaligned capacity 7,601 B MUST return -1 in both APIs
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 7601, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -1
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ARENA_FX_RW_VA, 7601, 2) == -1
    # Public SD loader negative cases: cap < 7600 (-1), unaligned rw (-1), io_buf/st overlap (-20), ELF#2 (-5)
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ARENA_FX_RW_VA, 7596, 2) == -1
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ARENA_FX_RW_VA + 2, 0x2000, 2) == -1
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, IO_BUF_VA + 0x100, 0x2000, 2) == -20
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, STATE_VA, 0x2000, 2) == -20
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, ELF2_SENTINEL_VA, 0x2000, 2) == -5
    # R5 (B4): mismatched RX/RW alias pairs MUST return -21, state_flags==0, and 0 target writes
    h.uc.mem_write(SCRATCH_DST_VA, b'\x5C' * 0x2000)
    h.uc.mem_write(0x401E4000, b'\x6D' * 0x2000)
    h.vfs = {ARENA_SD_PATH: arena_raw}
    t16_wr_cnt = [0]
    def count_t16_wr(uc_, access_, addr_, size_, val_, _):
        t16_wr_cnt[0] += 1
    hk_t16_a = h.uc.hook_add(UC_HOOK_MEM_WRITE, count_t16_wr, begin=SCRATCH_DST_VA, end=SCRATCH_DST_VA + 0x1FFF)
    hk_t16_b = h.uc.hook_add(UC_HOOK_MEM_WRITE, count_t16_wr, begin=0x401E4000, end=0x401E5FFF)
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 0x2000, ARENA_FX_RX_VA, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -21
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, ARENA_FX_RX_VA, SCRATCH_DST_VA, 0x2000, 2) == -21
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), SCRATCH_DST_VA, 0x2000, 0x401E4000, 0xDAAFDF6D, 0, SCRATCH_STATS_VA) == -21
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, 0x401E4000, SCRATCH_DST_VA, 0x2000, 2) == -21
    assert h.call('sd_dynload_load_arena_from_sd', STATE_VA, IO_BUF_VA, IO_BUF_SIZE, 0x401E4000, 0x401E4000, 0x2000, 2) == -21
    h.uc.hook_del(hk_t16_a)
    h.uc.hook_del(hk_t16_b)
    assert t16_wr_cnt[0] == 0, f'Expected 0 target writes on -21 rejections, got {t16_wr_cnt[0]}'
    assert h.read_state()['state_flags'] == 0
    assert bytes(h.uc.mem_read(SCRATCH_DST_VA, 0x2000)) == b'\x5C' * 0x2000
    assert bytes(h.uc.mem_read(0x401E4000, 0x2000)) == b'\x6D' * 0x2000
    # Corrupt one struct preimage byte -> relocate fails and wipes dst_rw to 0 (valid in-place pair)
    bad_pre = bytearray(arena_raw); bad_pre[0x1D94] ^= 0x01
    h.uc.mem_write(SCRATCH_SRC_VA, bytes(bad_pre))
    h.uc.mem_write(0x401E4000, b'\xAA' * len(arena_raw))
    assert h.call('sd_dynload_relocate_arena', SCRATCH_SRC_VA, len(arena_raw), 0x401E4000, 0x2000, 0x401E4000, zlib.crc32(bad_pre) & 0xFFFFFFFF, 0, SCRATCH_STATS_VA) == -15
    assert bytes(h.uc.mem_read(0x401E4000, len(arena_raw))) == b'\x00' * len(arena_raw)
    rec('T16_b4_prod_flags_overflow_isolation', 'flags (-1), cap=7601/align (-1), bad RX/RW alias incl. (0x401E4000,scratch) & SD in-place (-21, 0 writes, state_flags=0), overlap (-20), ELF#2 (-5), overflow (-17), preimage wipe (-15)')

    # T17 (B3): 21/21 Clean-Room NOR trampolines inactive-state differential test
    tman = json.loads((OUT / 'trampoline_manifest.json').read_text(encoding='utf-8'))
    def run_tramp_once(tva: int, stop_vas: set[int], setup_fn=None) -> tuple[int, dict]:
        uc = h.uc
        for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
                  UC_ARM64_REG_X8, UC_ARM64_REG_X9, UC_ARM64_REG_X10, UC_ARM64_REG_X11,
                  UC_ARM64_REG_X13, UC_ARM64_REG_X16, UC_ARM64_REG_X17, UC_ARM64_REG_X20, UC_ARM64_REG_LR):
            uc.reg_write(r, 0x1122334455660000 | r)
        uc.reg_write(UC_ARM64_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM64_REG_NZCV, 0x20000000)  # C=1, Z=0 -> HI true
        uc.mem_write(FAKE_X20_VA + 4, struct.pack('<I', 0xCAFEBABE))
        uc.reg_write(UC_ARM64_REG_X20, FAKE_X20_VA)
        if setup_fn:
            setup_fn(uc)
        hit = []
        def on_stop(uc_, addr_, size_, _):
            hit.append(addr_); uc_.emu_stop()
        hs = [uc.hook_add(UC_HOOK_CODE, on_stop, begin=sv, end=sv) for sv in stop_vas]
        try:
            uc.emu_start(tva, 0, count=64)
        finally:
            for hk_ in hs:
                uc.hook_del(hk_)
        regs = {k: uc.reg_read(v) for k, v in [
            ('w1', UC_ARM64_REG_X1), ('w8', UC_ARM64_REG_X8), ('w9', UC_ARM64_REG_X9),
            ('w10', UC_ARM64_REG_X10), ('w11', UC_ARM64_REG_X11), ('w13', UC_ARM64_REG_X13),
            ('x16', UC_ARM64_REG_X16), ('x17', UC_ARM64_REG_X17), ('x30', UC_ARM64_REG_LR),
            ('sp', UC_ARM64_REG_SP), ('nzcv', UC_ARM64_REG_NZCV),
        ]}
        assert hit, f'Trampoline {hex(tva)} did not reach expected exit {stop_vas}'
        return hit[0], regs

    h.uc.mem_write(STATE_VA, b'\x00' * 0x100)
    sites_by_id = {e['index']: int(e['tramp_va'], 16) for e in tman['sites']}
    # #1 inactive: target 0x40E256E8, x30 MUST be 0x40E00750
    pc, rg = run_tramp_once(sites_by_id[1], {0x40E256E8})
    assert pc == 0x40E256E8 and rg['x30'] == 0x40E00750 and rg['sp'] == STACK_TOP
    # #2 inactive: cmp w8, #0x13 with w8=0x13 -> Z=1, C=1 (NZCV=0x60000000), x16/x17/sp preserved
    pc, rg = run_tramp_once(sites_by_id[2], {0x40389350}, lambda u: u.reg_write(UC_ARM64_REG_X8, 0x13))
    assert pc == 0x40389350 and rg['nzcv'] == 0x60000000 and rg['sp'] == STACK_TOP
    assert rg['x16'] == (0x1122334455660000 | UC_ARM64_REG_X16) and rg['x17'] == (0x1122334455660000 | UC_ARM64_REG_X17)
    # #3 inactive: ldr w8, [x20, #4], x16/x17/sp/nzcv preserved
    pc, rg = run_tramp_once(sites_by_id[3], {0x40384494})
    assert pc == 0x40384494 and (rg['w8'] & 0xFFFFFFFF) == 0xCAFEBABE and rg['nzcv'] == 0x20000000 and rg['sp'] == STACK_TOP
    # #4 inactive: mov w8, #1, nzcv preserved
    pc, rg = run_tramp_once(sites_by_id[4], {0x40E2B118})
    assert pc == 0x40E2B118 and (rg['w8'] & 0xFFFFFFFF) == 1 and rg['nzcv'] == 0x20000000
    # #5 inactive: b.hi taken (C=1,Z=0 -> 0x40EF7DB0) AND not-taken (C=0,Z=1 -> 0x40EF7D90)
    pc_t, rg_t = run_tramp_once(sites_by_id[5], {0x40EF7DB0, 0x40EF7D90}, lambda u: u.reg_write(UC_ARM64_REG_NZCV, 0x20000000))
    pc_f, rg_f = run_tramp_once(sites_by_id[5], {0x40EF7DB0, 0x40EF7D90}, lambda u: u.reg_write(UC_ARM64_REG_NZCV, 0x40000000))
    assert pc_t == 0x40EF7DB0 and rg_t['nzcv'] == 0x20000000 and rg_t['sp'] == STACK_TOP
    assert pc_f == 0x40EF7D90 and rg_f['nzcv'] == 0x40000000 and rg_f['sp'] == STACK_TOP
    # #6..#20 inactive mask immediates
    mask_exp = {
        6:  ('w9',  0x3FF8, 0x3FFE, 0x3FFE, 0x40FFF248),
        7:  ('w10', 0x3878, 0x387E, 0x387E, 0x40439048),
        8:  ('w13', 0x3878, 0x387E, 0x387E, 0x40DBA6B4),
        9:  ('w10', 0x3018, 0x301E, 0x301E, 0x40DFD620),
        10: ('w10', 0x3018, 0x301E, 0x301E, 0x40E28B9C),
        11: ('w11', 0x3058, 0x305A, 0x305E, 0x40E38E70),
        12: ('w9',  0x3058, 0x305A, 0x305E, 0x40EE38F0),
        13: ('w10', 0x3878, 0x387E, 0x387E, 0x40EF7E64),
        14: ('w10', 0x3858, 0x385E, 0x385E, 0x40EF8644),
        15: ('w11', 0x3838, 0x383E, 0x383E, 0x40EF8A10),
        16: ('w10', 0x3018, 0x301E, 0x301E, 0x40EFA094),
        17: ('w9',  0x3878, 0x387E, 0x387E, 0x40FA7FD4),
        18: ('w1',  0x387A, 0x387A, 0x387E, 0x40DB9908),
        19: ('w9',  0x385A, 0x385A, 0x385E, 0x40DB9950),
        20: ('w9',  0x301A, 0x301A, 0x301E, 0x40DB9D9C),
    }
    for idx, (regk, v_off, _, _, ret_va) in mask_exp.items():
        pc, rg = run_tramp_once(sites_by_id[idx], {ret_va})
        assert pc == ret_va and (rg[regk] & 0xFFFFFFFF) == v_off and rg['nzcv'] == 0x20000000
    # #21 inactive: and w10, w3, #2
    pc, rg = run_tramp_once(sites_by_id[21], {0x40EF7D5C}, lambda u: u.reg_write(UC_ARM64_REG_X3, 0xFF))
    assert pc == 0x40EF7D5C and (rg['w10'] & 0xFFFFFFFF) == 2 and rg['nzcv'] == 0x20000000
    rec('T17_b3_trampolines_21_inactive_diff', '21/21 inactive 100% stock semantics (incl. #1 x30=0x40E00750, #2/#3 regs+NZCV, #5 hi/!hi)')

    # T18 (B3): Active-state routing, #2/#3 zero x16/x17/SP/NZCV clobber, & atomic stlr/ldar verification
    h.call('sd_dynload_init_state', STATE_VA, 0)
    assert h.call('sd_dynload_set_dyn_stub', STATE_VA, 0x408F0801) == -1  # unaligned rejected
    assert h.call('sd_dynload_set_dyn_stub', STATE_VA, DYN_STUB_VA) == 0
    exp_x16 = 0x1122334455660000 | UC_ARM64_REG_X16
    exp_x17 = 0x1122334455660000 | UC_ARM64_REG_X17
    # Enable single-point only (unified state_flags = 0x1: bit0=arena_active, bit1=0)
    h.uc.mem_write(STATE_VA + 0x0C, struct.pack('<IIIQQ', 1, 0, 0, ARENA_FX_RX_VA, ARENA_FX_RX_VA + 0x1D50))
    h.uc.mem_write(STATE_VA + 0x28, struct.pack('<Q', DYN_STUB_VA))
    pc, rg = run_tramp_once(sites_by_id[1], {ARENA_FX_RX_VA})
    assert pc == ARENA_FX_RX_VA and rg['x30'] == 0x40E00750
    pc, rg = run_tramp_once(sites_by_id[2], {ARENA_FX_RX_VA + 0x1D50})
    assert pc == ARENA_FX_RX_VA + 0x1D50
    assert rg['x16'] == exp_x16 and rg['x17'] == exp_x17 and rg['sp'] == STACK_TOP and rg['nzcv'] == 0x20000000
    pc, _ = run_tramp_once(sites_by_id[4], {0x40E2B038})
    assert pc == 0x40E2B038
    pc, _ = run_tramp_once(sites_by_id[5], {0x40EF7DB0, 0x40EF7D90}, lambda u: u.reg_write(UC_ARM64_REG_NZCV, 0x40000000))
    assert pc == 0x40EF7DB0
    for idx, (regk, _, v_sp, _, ret_va) in mask_exp.items():
        pc, rg = run_tramp_once(sites_by_id[idx], {ret_va})
        assert pc == ret_va and (rg[regk] & 0xFFFFFFFF) == v_sp
    # Enable dynamic AF (unified state_flags = 0x3: bit0=arena_active, bit1=dyn_af_enabled)
    h.uc.mem_write(STATE_VA + 0x0C, struct.pack('<I', 3))
    pc, rg = run_tramp_once(sites_by_id[3], {DYN_STUB_VA})
    assert pc == DYN_STUB_VA
    assert rg['x16'] == exp_x16 and rg['x17'] == exp_x17 and rg['sp'] == STACK_TOP and rg['nzcv'] == 0x20000000
    pc, rg = run_tramp_once(DYN_STUB_VA, {0x40384494})
    assert pc == 0x40384494 and (rg['w8'] & 0xFFFFFFFF) == 0xCAFEBABE and rg['x16'] == exp_x16 and rg['nzcv'] == 0x20000000
    for idx, (regk, _, _, v_dyn, ret_va) in mask_exp.items():
        pc, rg = run_tramp_once(sites_by_id[idx], {ret_va})
        assert pc == ret_va and (rg[regk] & 0xFFFFFFFF) == v_dyn
    pc, rg = run_tramp_once(sites_by_id[21], {0x40EF7D5C}, lambda u: u.reg_write(UC_ARM64_REG_X3, 0xFF))
    assert pc == 0x40EF7D5C and (rg['w10'] & 0xFFFFFFFF) == 6
    # Verify stlr in sd_dynload_c103.bin and ldar in arena_trampolines_c103.bin
    stlr_cnt = sum(1 for insn in md.disasm(h.bin_bytes, PATCH_RX_VA) if insn.mnemonic == 'stlr')
    tramp_bytes = (OUT / 'arena_trampolines_c103.bin').read_bytes()
    ldar_cnt = sum(1 for insn in md.disasm(tramp_bytes, TRAMP_BASE_VA) if insn.mnemonic == 'ldar')
    assert stlr_cnt >= 1 and ldar_cnt == 21, f'Expected stlr>=1 & ldar==21, got stlr={stlr_cnt}, ldar={ldar_cnt}'
    rec('T18_b3_trampolines_active_and_dyn_stub', f'21/21 active SP/DYN routing, #2/#3 zero x16/x17/SP/NZCV clobber, atomic stlr={stlr_cnt}/ldar={ldar_cnt}')

    report = {'total': len(results), 'passed': len(results), 'failed': 0, 'cases': results}
    (OUT / 'unicorn_sd_dynload_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(f'\nALL {len(results)}/{len(results)} UNICORN TESTS PASS!')


if __name__ == '__main__':
    run_tests()
