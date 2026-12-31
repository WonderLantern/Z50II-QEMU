/*
 * Nikon Z50II C1.03 - FXCore ABI v3 Clean-Room SD Dynamic Loader (W2-C2 R5)
 *   1. PCNNP 740 / 744 / 754 resident DRAM model loader (Z8M1 + raw body)
 *      with two-pass streaming CRC32/size verification, Pass 2 fault
 *      quarantine/zero-wipe, strict close() status tracking, and W2-C1 gates
 *      (NEVER touches DSP ELF#2).
 *   2. Pure-integer AArch64 in-camera relocator for arena_v35.bin (7,600 B)
 *      with UB-free signed delta math, overflow/capacity guards, and failure
 *      zero-wipe isolation.
 *
 * Clean-Room note: contains preimage verification metadata words only;
 * zero stock code payloads, zero model weights, zero arena_v35.bin payloads.
 */
#include "sd_dynload_c103.h"

/* C1.03 verified 3-arg open / 4-arg read / 1-arg close signatures */
typedef int32_t (*c103_fs_open_fn)(const char *path, uint32_t flags, uint32_t attr);
typedef int32_t (*c103_fs_read_fn)(int32_t fd, void *buf, uint32_t len, uint32_t *out_read);
typedef int32_t (*c103_fs_close_fn)(int32_t fd);

static inline int32_t fw_fs_open(const char *path, uint32_t flags, uint32_t attr) {
    return ((c103_fs_open_fn)(uintptr_t)C103_FW_FS_OPEN)(path, flags, attr);
}

static inline int32_t fw_fs_read(int32_t fd, void *buf, uint32_t len, uint32_t *out_read) {
    return ((c103_fs_read_fn)(uintptr_t)C103_FW_FS_READ)(fd, buf, len, out_read);
}

static inline int32_t fw_fs_close(int32_t fd) {
    return ((c103_fs_close_fn)(uintptr_t)C103_FW_FS_CLOSE)(fd);
}

/* Inline cache maintenance (ZERO ROM cache direct calls, ZERO ic iallu;
 * uses remaining-byte decrement so 64 B stepping can NEVER wrap UINT64_MAX) */
static void cache_clean_inv_range(uint64_t start_va, uint64_t len) {
    uint64_t addr;
    uint64_t rem;
    if (len == 0ULL || start_va > UINT64_MAX - len) {
        return;
    }
    addr = start_va & ~63ULL;
    rem  = len + (start_va - addr);
    for (;;) {
        __asm__ volatile("dc civac, %0" :: "r"(addr) : "memory");
        if (rem <= 64ULL) {
            break;
        }
        rem -= 64ULL;
        addr += 64ULL;
    }
    __asm__ volatile("dsb sy" ::: "memory");
}

static void cache_sync_code_range(uint64_t rw_va, uint64_t rx_va, uint64_t len) {
    uint64_t addr;
    uint64_t rem;
    cache_clean_inv_range(rw_va, len);
    if (len == 0ULL || rx_va > UINT64_MAX - len) {
        return;
    }
    addr = rx_va & ~63ULL;
    rem  = len + (rx_va - addr);
    for (;;) {
        __asm__ volatile("ic ivau, %0" :: "r"(addr) : "memory");
        if (rem <= 64ULL) {
            break;
        }
        rem -= 64ULL;
        addr += 64ULL;
    }
    __asm__ volatile("dsb sy\n\tisb" ::: "memory");
}

/* Atomic 32-bit release store for unified state_flags (paired with ldar in trampolines) */
static inline void publish_state_flags(sd_dynload_state_t *st, uint32_t flags_val) {
    __asm__ volatile("stlr %w0, [%1]" :: "r"(flags_val), "r"(&st->state_flags) : "memory");
}

/* Precondition: callers already checked a_start + a_len and b_start + b_len do not overflow */
static inline int32_t ranges_overlap(uint64_t a_start, uint64_t a_len,
                                     uint64_t b_start, uint64_t b_len) {
    uint64_t a_end = a_start + a_len;
    uint64_t b_end = b_start + b_len;
    return (a_start < b_end && b_start < a_end) ? 1 : 0;
}

/* Little-endian helpers (pure integer, alignment-safe) */
static inline uint32_t rd_le32(const uint8_t *p) {
    return ((uint32_t)p[0]) |
           ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) |
           ((uint32_t)p[3] << 24);
}

static inline void wr_le32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v & 0xFFu);
    p[1] = (uint8_t)((v >> 8) & 0xFFu);
    p[2] = (uint8_t)((v >> 16) & 0xFFu);
    p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static void copy_bytes(uint8_t *dst, const uint8_t *src, uint32_t len) {
    uint32_t i;
    for (i = 0u; i < len; i++) {
        dst[i] = src[i];
        __asm__ volatile("" ::: "memory");
    }
}

static void zero_bytes(uint8_t *dst, uint32_t len) {
    uint32_t i;
    for (i = 0u; i < len; i++) {
        dst[i] = 0u;
        __asm__ volatile("" ::: "memory");
    }
}

/* IEEE 802.3 CRC-32 nibble table (64 B in .rodata, zero relocations) */
static const uint32_t k_crc32_nib[16] = {
    0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu,
    0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu,
    0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu
};

uint32_t sd_dynload_crc32_update(uint32_t crc, const uint8_t *data, uint32_t len) {
    uint32_t i;
    for (i = 0u; i < len; i++) {
        crc ^= (uint32_t)data[i];
        crc = (crc >> 4) ^ k_crc32_nib[crc & 0x0Fu];
        crc = (crc >> 4) ^ k_crc32_nib[crc & 0x0Fu];
    }
    return crc;
}

/* Model slot descriptors (inline 8.3 path array => ZERO relocations in .rodata) */
typedef struct {
    uint32_t model_id;
    uint32_t body_size;
    uint32_t alt_raw_size; /* 0 if none; 1,165,604 for 740 legacy compat */
    uint32_t stock_bc_word;
    uint64_t dram_body_va;
    uint64_t done_va;
    char     sd_path[32];
} model_slot_spec_t;

static const model_slot_spec_t k_model_specs[SD_MODEL_SLOT_COUNT] = {
    {
        740u,
        C103_PCNNP740_BODY_SIZE,
        C103_PCNNP740_ALT_SHORT_SIZE,
        C103_PCNNP740_STOCK_BC_WORD,
        C103_PCNNP740_DRAM_BODY_VA,
        C103_PCNNP740_DONE_VA,
        "A:\\Z502\\MODELS\\PCNNP740.BIN"
    },
    {
        744u,
        C103_PCNNP744_BODY_SIZE,
        0u,
        C103_PCNNP744_STOCK_BC_WORD,
        C103_PCNNP744_DRAM_BODY_VA,
        C103_PCNNP744_DONE_VA,
        "A:\\Z502\\MODELS\\PCNNP744.BIN"
    },
    {
        754u,
        C103_PCNNP754_BODY_SIZE,
        0u,
        C103_PCNNP754_STOCK_BC_WORD,
        C103_PCNNP754_DRAM_BODY_VA,
        C103_PCNNP754_DONE_VA,
        "A:\\Z502\\MODELS\\PCNNP754.BIN"
    }
};

static const char k_arena_sd_path[32] = "A:\\Z502\\MODELS\\ARENA35.BIN";

/* arena_v35.bin relocation tables */
typedef struct {
    uint64_t src_va;
    uint64_t dst_va;
} u64_pair_t;

typedef struct {
    uint32_t off;
    uint32_t old_word;
    uint32_t new_word;
} word_patch_t;

static const u64_pair_t k_branch_map[12] = {
    { 0x403852C8ULL, 0x40389350ULL },
    { 0x40DB7650ULL, 0x40DBB88CULL },
    { 0x40DFE878ULL, 0x40DFF7A8ULL },
    { 0x40DFE898ULL, 0x40DFF7C8ULL },
    { 0x40DFE988ULL, 0x40DFF8D0ULL },
    { 0x40DFEA00ULL, 0x40DFF948ULL },
    { 0x40E03740ULL, 0x40E056A8ULL },
    { 0x40E038E8ULL, 0x40E05878ULL },
    { 0x40E03DB0ULL, 0x40E05D40ULL },
    { 0x40E116E8ULL, 0x40E13BE0ULL },
    { 0x40E236B0ULL, 0x40E256E8ULL },
    { 0x40E24E18ULL, 0x40E26E50ULL }
};

static const u64_pair_t k_const64_map[17] = {
    { 0x0000000A02920514ULL, 0x0000000A02922F44ULL },
    { 0x0000000A02920518ULL, 0x0000000A02922F48ULL },
    { 0x0000000A0292051CULL, 0x0000000A02922F4CULL },
    { 0x0000000A02920530ULL, 0x0000000A02922F60ULL },
    { 0x0000000A029E6B68ULL, 0x0000000A02AFC798ULL },
    { 0x0000000A029EB718ULL, 0x0000000A02B054A8ULL },
    { 0x0000000A029EB814ULL, 0x0000000A02B055A4ULL },
    { 0x0000000A03227884ULL, 0x0000000A033681BCULL },
    { 0x0000000A034F7998ULL, 0x0000000A0365AC60ULL },
    { 0x0000000A037D68B8ULL, 0x0000000A03939E78ULL },
    { 0x0000000A037D9414ULL, 0x0000000A0393C9D4ULL },
    { 0x0000000A037D9420ULL, 0x0000000A0393C9E0ULL },
    { 0x0000000A0382E840ULL, 0x0000000A039923C0ULL },
    { 0x0000000A0382E888ULL, 0x0000000A03992408ULL },
    { 0x0000000A0382E890ULL, 0x0000000A03992410ULL },
    { 0x0000000A0382E8F0ULL, 0x0000000A03992470ULL },
    { 0x0000000A038FD9B0ULL, 0x0000000A03A1F1D8ULL }
};

static const uint64_t k_unchanged_const64[4] = {
    0x00000000A0000000ULL,
    0x00000000A0600000ULL,
    0x0000000800000000ULL,
    0x0000001000000000ULL
};

static const word_patch_t k_struct_patches[19] = {
    { 0x00F4u, 0xF944F129u, 0xF9452D29u },
    { 0x0114u, 0xB940592Au, 0xB940612Au },
    { 0x01F8u, 0xD10A62A9u, 0xD109C2A9u },
    { 0x0538u, 0xB9414A88u, 0xB9413A88u },
    { 0x05E4u, 0xB9417A88u, 0xB9416A88u },
    { 0x05ECu, 0x3946A288u, 0x39466288u },
    { 0x05F4u, 0x9106829Au, 0x9106429Au },
    { 0x08BCu, 0xB9414A80u, 0xB9413A80u },
    { 0x0A2Cu, 0xB9417A88u, 0xB9416A88u },
    { 0x0A90u, 0xB9414A8Au, 0xB9413A8Au },
    { 0x0F0Cu, 0xB9413E88u, 0xB9412E88u },
    { 0x1254u, 0xB9414A88u, 0xB9413A88u },
    { 0x129Cu, 0xB9414A88u, 0xB9413A88u },
    { 0x1318u, 0xB9414A88u, 0xB9413A88u },
    { 0x1594u, 0xB9414A88u, 0xB9413A88u },
    { 0x16DCu, 0xB9414A88u, 0xB9413A88u },
    { 0x1D70u, 0xB9404AE9u, 0xB9404EE9u },
    { 0x1D8Cu, 0xB940A2EBu, 0xB940AEEBu },
    { 0x1D94u, 0xB940A6EBu, 0xB940B2EBu }
};

static const word_patch_t k_dyn_s1_patches[6] = {
    { 0x0118u, 0x7100055Fu, 0x5100054Bu },
    { 0x011Cu, 0x54000060u, 0x7100057Fu },
    { 0x0120u, 0x7100315Fu, 0x54000069u },
    { 0x0124u, 0x540012A1u, 0x7100315Fu },
    { 0x0128u, 0x5280022Au, 0x54001281u },
    { 0x012Cu, 0xD503201Fu, 0x5280022Au }
};

/* Read up to req bytes; strictly rejects nread > remaining to prevent overrun */
static int32_t fs_read_chunk(int32_t fd, uint8_t *buf, uint32_t req) {
    uint32_t got_total = 0u;
    if (req > SD_DYNLOAD_IO_BUF_MAX) {
        return -1;
    }
    while (got_total < req) {
        uint32_t remaining = req - got_total;
        uint32_t nread = 0u;
        int32_t rc = fw_fs_read(fd, buf + got_total, remaining, &nread);
        if (rc != 0) {
            return -1;
        }
        if (nread == 0u) {
            break;
        }
        if (nread > remaining) {
            return -1;
        }
        got_total += nread;
    }
    return (int32_t)got_total;
}

static int32_t close_and_record(sd_dynload_state_t *st, int32_t fd) {
    int32_t crc = fw_fs_close(fd);
    if (crc != 0) {
        st->close_err_count++;
        return SD_DYNLOAD_ERR_CLOSE;
    }
    return SD_DYNLOAD_OK;
}

static void record_slot_nonload_result(sd_model_slot_state_t *ms, uint32_t new_status, int32_t rc) {
    /* Preserve persistent quarantine if an earlier Pass 2 fault invalidated this slot */
    if (ms->slot_invalid != 0u) {
        ms->status = SD_MODEL_ST_INVALIDATED;
    } else {
        ms->status = new_status;
    }
    ms->last_rc = rc;
}

static void quarantine_partial_slot(sd_model_slot_state_t *ms, uint8_t *dram_dst,
                                    uint64_t dram_va, uint32_t written, int32_t rc) {
    if (written > 0u) {
        zero_bytes(dram_dst, written);
        cache_clean_inv_range(dram_va, written);
        ms->partial_bytes_cleared = written;
        ms->slot_invalid = 1u;
        ms->status = SD_MODEL_ST_INVALIDATED;
    } else {
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, rc);
    }
    ms->bytes_written = 0u;
    ms->body_crc32 = 0u;
    ms->last_rc = rc;
}

void sd_dynload_init_state(sd_dynload_state_t *st, const fxcore_loader_api_t *api) {
    uint32_t i;

    if (!st) {
        return;
    }
    /* FIRST write operation: atomically deactivate Arena/DYN via 32-bit stlr before any reset */
    publish_state_flags(st, 0u);

    /* Hot re-entry: reset fields individually without bulk zero_bytes() so state_flags
     * receives no 1-byte writes and quarantined slots (slot_invalid != 0) NEVER see any
     * transient zero-write to status, slot_invalid, partial_bytes_cleared, or last_rc. */
    if (st->magic == SD_DYNLOAD_STATE_MAGIC) {
        st->abi_version = api ? api->abi_version : FXCORE_ABI_VERSION;
        st->loader_id = api ? api->loader_id : FXCORE_LOADER_ID_C103_ZS2;
        st->reserved_pad = 0u;
        st->close_err_count = 0u;
        st->arena_s1_va = 0ULL;
        st->arena_s2_va = 0ULL;
        st->dyn_stub_va = 0ULL;
        st->ipu_busy_va = 0ULL;
        st->ipu_submit_anchor_va = C103_IPU_ASYNC_SUBMIT_VA;
        st->arena_last_rc = 0;
        st->arena_close_err = 0u;
        st->arena_stats.relocated_branches = 0u;
        st->arena_stats.relocated_const64 = 0u;
        st->arena_stats.struct_patches = 0u;
        st->arena_stats.dyn_s1_patches = 0u;
        st->arena_stats.input_crc32 = 0u;
        st->arena_stats.output_crc32 = 0u;
        for (i = 0u; i < SD_MODEL_SLOT_COUNT; i++) {
            sd_model_slot_state_t *ms = &st->models[i];
            ms->model_id = k_model_specs[i].model_id;
            ms->bytes_written = 0u;
            ms->body_crc32 = 0u;
            ms->body_bc_word = 0u;
            if (ms->slot_invalid == 0u) {
                ms->status = SD_MODEL_ST_UNTOUCHED;
                ms->last_rc = 0;
                ms->partial_bytes_cleared = 0u;
            }
        }
        return;
    }

    /* Cold start (magic invalid): full zero-init */
    zero_bytes((uint8_t *)st, (uint32_t)sizeof(sd_dynload_state_t));
    st->magic = SD_DYNLOAD_STATE_MAGIC;
    st->abi_version = api ? api->abi_version : FXCORE_ABI_VERSION;
    st->loader_id = api ? api->loader_id : FXCORE_LOADER_ID_C103_ZS2;
    st->ipu_submit_anchor_va = C103_IPU_ASYNC_SUBMIT_VA;
    st->dyn_stub_va = 0ULL;
    publish_state_flags(st, 0u);
    for (i = 0u; i < SD_MODEL_SLOT_COUNT; i++) {
        st->models[i].model_id = k_model_specs[i].model_id;
        st->models[i].status = SD_MODEL_ST_UNTOUCHED;
    }
}

int32_t sd_dynload_set_dyn_stub(sd_dynload_state_t *st, uint64_t stub_va) {
    if (!st) {
        return SD_DYNLOAD_ERR_ARG;
    }
    if (stub_va != 0ULL && (stub_va & 3ULL) != 0ULL) {
        return SD_DYNLOAD_ERR_ARG;
    }
    st->dyn_stub_va = stub_va;
    return SD_DYNLOAD_OK;
}

/* Explicit model-write arming gate.
 * Contract: Within offline single-package sign-off, callers may arm ipu_busy_va ONLY
 * from an integration layer that holds an IPU-halted DMA exclusive window covering
 * Pass 2 and any quarantine zero-wipe. Single-shot polling of ipu_busy_va alone does
 * NOT establish DMA exclusivity. Production wl_patch_entry() leaves this 0 (fail-closed). */
int32_t sd_dynload_set_ipu_gate(sd_dynload_state_t *st, uint64_t ipu_busy_va) {
    if (!st) {
        return SD_DYNLOAD_ERR_ARG;
    }
    if (ipu_busy_va != 0ULL && (ipu_busy_va & 3ULL) != 0ULL) {
        return SD_DYNLOAD_ERR_ARG;
    }
    st->ipu_busy_va = ipu_busy_va;
    return SD_DYNLOAD_OK;
}

static int32_t check_model_gates(const sd_dynload_state_t *st, const model_slot_spec_t *spec,
                                 uint32_t require_ipu_gate) {
    uint64_t arena_base;
    uint32_t done_val;

    /* Hard guard: destination must never overlap DSP ELF#2 pool [0x0A01800000, 0x0A02800000) */
    if (spec->dram_body_va > UINT64_MAX - (uint64_t)spec->body_size) {
        return SD_DYNLOAD_ERR_ADDR_OVERFLOW;
    }
    if (spec->dram_body_va + (uint64_t)spec->body_size > C103_ELF2_POOL_START_VA) {
        return SD_DYNLOAD_ERR_GATE_ELF2_GUARD;
    }

    /* Gate 1: Arena base pointer initialized to 0x0A00200000 */
    arena_base = *(volatile const uint64_t *)(uintptr_t)C103_ARENA_BASE_PTR_VA;
    if (arena_base != C103_ARENA_BASE_EXPECTED) {
        return SD_DYNLOAD_ERR_GATE_ARENA;
    }

    /* Gate 2: Model DONE flag != 0 */
    done_val = *(volatile const uint32_t *)(uintptr_t)spec->done_va;
    if (done_val == 0u) {
        return SD_DYNLOAD_ERR_GATE_DONE;
    }

    /* Gate 3: IPU/DMA exclusive idle gate.
     * Pass 1 (verify-only, require_ipu_gate=0) rejects if busy; Pass 2 (DRAM write,
     * require_ipu_gate=1) is fail-closed and requires an explicitly armed idle pointer. */
    if (st->ipu_busy_va == 0ULL) {
        if (require_ipu_gate != 0u) {
            return SD_DYNLOAD_ERR_GATE_IPU_UNARMED;
        }
    } else {
        if ((st->ipu_busy_va & 3ULL) != 0ULL) {
            return SD_DYNLOAD_ERR_ARG;
        }
        if (*(volatile const uint32_t *)(uintptr_t)st->ipu_busy_va != 0u) {
            return SD_DYNLOAD_ERR_GATE_IPU_BUSY;
        }
    }
    return SD_DYNLOAD_OK;
}

int32_t sd_dynload_load_model(sd_dynload_state_t *st, uint32_t slot_idx,
                              uint8_t *io_buf, uint32_t io_buf_len, uint32_t flags) {
    const model_slot_spec_t *spec;
    sd_model_slot_state_t *ms;
    int32_t gate_rc;
    int32_t close_rc;
    int32_t fd;
    int32_t n;
    uint32_t is_z8m1 = 0u;
    uint32_t expected_body_len = 0u;
    uint32_t expected_body_crc = 0u;
    uint32_t expected_hdr_crc = 0u;
    uint32_t total_body_read = 0u;
    uint32_t pass1_crc = 0xFFFFFFFFu;
    uint32_t pass2_crc = 0xFFFFFFFFu;
    uint32_t pass2_written = 0u;
    uint32_t extra_read = 0u;
    uint8_t  extra_byte = 0u;
    uint8_t *dram_dst;

    if (!st || !io_buf || io_buf_len < 256u || io_buf_len > SD_DYNLOAD_IO_BUF_MAX ||
        slot_idx >= SD_MODEL_SLOT_COUNT) {
        return SD_DYNLOAD_ERR_ARG;
    }
    /* Production build forbids test-only CRC/ICACHE bypass flags */
    if ((flags & (SD_DYNLOAD_FLAG_SKIP_CRC_CHECK | SD_DYNLOAD_FLAG_SKIP_ICACHE_SYNC)) != 0u) {
        return SD_DYNLOAD_ERR_ARG;
    }

    spec = &k_model_specs[slot_idx];
    ms = &st->models[slot_idx];
    ms->model_id = spec->model_id;
    /* Do NOT clear slot_invalid / partial_bytes_cleared here: persistent quarantine
     * clears ONLY after a subsequent full verified Pass 2 load succeeds. */

    /* Pass 1 safety gates (verify-only, 0 DRAM writes; require_ipu_gate=0) */
    gate_rc = check_model_gates(st, spec, 0u);
    if (gate_rc != SD_DYNLOAD_OK) {
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, gate_rc);
        return gate_rc;
    }

    /* ---------------- PASS 1: Verify-Only Streaming (0 DRAM writes) ---------------- */
    fd = fw_fs_open(spec->sd_path, 0u, 0u);
    if (fd < 0) {
        record_slot_nonload_result(ms, SD_MODEL_ST_SKIPPED_NOFILE, SD_DYNLOAD_SKIP_NOFILE);
        return SD_DYNLOAD_SKIP_NOFILE;
    }

    n = fs_read_chunk(fd, io_buf, Z8M1_HDR_SIZE);
    if (n < 0) {
        (void)close_and_record(st, fd);
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_IO);
        return SD_DYNLOAD_ERR_IO;
    }
    if ((uint32_t)n < Z8M1_HDR_SIZE) {
        (void)close_and_record(st, fd);
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_SIZE_MISMATCH);
        return SD_DYNLOAD_ERR_SIZE_MISMATCH;
    }

    if (rd_le32(io_buf) == Z8M1_MAGIC) {
        uint32_t ver = rd_le32(io_buf + 0x04u);
        uint32_t h_body_len = rd_le32(io_buf + 0x10u);
        uint32_t h_body_crc = rd_le32(io_buf + 0x14u);
        uint32_t h_hdr_crc  = rd_le32(io_buf + 0x3Cu);
        uint32_t calc_hdr_crc = sd_dynload_crc32_update(0xFFFFFFFFu, io_buf, 0x3Cu) ^ 0xFFFFFFFFu;

        if (ver != Z8M1_VERSION) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_Z8M1_HDR);
            return SD_DYNLOAD_ERR_Z8M1_HDR;
        }
        if (calc_hdr_crc != h_hdr_crc) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_Z8M1_HDR_CRC);
            return SD_DYNLOAD_ERR_Z8M1_HDR_CRC;
        }
        if (h_body_len != spec->body_size) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_SIZE_MISMATCH);
            return SD_DYNLOAD_ERR_SIZE_MISMATCH;
        }
        is_z8m1 = 1u;
        expected_body_len = h_body_len;
        expected_body_crc = h_body_crc;
        expected_hdr_crc = h_hdr_crc;
        total_body_read = 0u;
    } else {
        /* Raw headerless body: first 64 B are part of body */
        is_z8m1 = 0u;
        expected_body_len = spec->body_size;
        pass1_crc = sd_dynload_crc32_update(pass1_crc, io_buf, Z8M1_HDR_SIZE);
        total_body_read = Z8M1_HDR_SIZE;
    }

    /* Stream remainder of file to verify exact EOF length & body CRC32 */
    for (;;) {
        n = fs_read_chunk(fd, io_buf, io_buf_len);
        if (n < 0) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_IO);
            return SD_DYNLOAD_ERR_IO;
        }
        if (n == 0) {
            break;
        }
        total_body_read += (uint32_t)n;
        /* Guard against oversized trailing garbage */
        if (total_body_read > spec->body_size) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_SIZE_MISMATCH);
            return SD_DYNLOAD_ERR_SIZE_MISMATCH;
        }
        pass1_crc = sd_dynload_crc32_update(pass1_crc, io_buf, (uint32_t)n);
    }
    close_rc = close_and_record(st, fd);
    if (close_rc != SD_DYNLOAD_OK) {
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, close_rc);
        return close_rc;
    }
    pass1_crc ^= 0xFFFFFFFFu;

    if (is_z8m1) {
        if (total_body_read != expected_body_len) {
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_SIZE_MISMATCH);
            return SD_DYNLOAD_ERR_SIZE_MISMATCH;
        }
        if (pass1_crc != expected_body_crc) {
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_BODY_CRC);
            return SD_DYNLOAD_ERR_BODY_CRC;
        }
    } else {
        uint32_t ok_len = (total_body_read == spec->body_size);
        uint32_t ok_alt = ((flags & SD_DYNLOAD_FLAG_ALLOW_740_SHORT_RAW) != 0u &&
                           spec->alt_raw_size != 0u &&
                           total_body_read == spec->alt_raw_size);
        if (!ok_len && !ok_alt) {
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_SIZE_MISMATCH);
            return SD_DYNLOAD_ERR_SIZE_MISMATCH;
        }
        expected_body_len = total_body_read;
        expected_body_crc = pass1_crc;
    }

    /* Re-verify safety gates right before touching resident DRAM (require_ipu_gate=1:
     * fail-closed if ipu_busy_va is unarmed or busy) */
    gate_rc = check_model_gates(st, spec, 1u);
    if (gate_rc != SD_DYNLOAD_OK) {
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, gate_rc);
        return gate_rc;
    }

    /* ---------------- PASS 2: Streaming Write to Resident DRAM + Fault Quarantine ---------------- */
    fd = fw_fs_open(spec->sd_path, 0u, 0u);
    if (fd < 0) {
        record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_IO);
        return SD_DYNLOAD_ERR_IO;
    }

    if (is_z8m1) {
        uint32_t calc_hdr_crc2;
        n = fs_read_chunk(fd, io_buf, Z8M1_HDR_SIZE);
        if (n != (int32_t)Z8M1_HDR_SIZE) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_IO);
            return SD_DYNLOAD_ERR_IO;
        }
        calc_hdr_crc2 = sd_dynload_crc32_update(0xFFFFFFFFu, io_buf, 0x3Cu) ^ 0xFFFFFFFFu;
        if (rd_le32(io_buf) != Z8M1_MAGIC ||
            rd_le32(io_buf + 0x04u) != Z8M1_VERSION ||
            rd_le32(io_buf + 0x10u) != expected_body_len ||
            rd_le32(io_buf + 0x3Cu) != expected_hdr_crc ||
            calc_hdr_crc2 != expected_hdr_crc) {
            (void)close_and_record(st, fd);
            record_slot_nonload_result(ms, SD_MODEL_ST_REJECTED, SD_DYNLOAD_ERR_PASS2_MISMATCH);
            return SD_DYNLOAD_ERR_PASS2_MISMATCH;
        }
    }

    dram_dst = (uint8_t *)(uintptr_t)spec->dram_body_va;
    while (pass2_written < expected_body_len) {
        uint32_t want = expected_body_len - pass2_written;
        if (want > io_buf_len) {
            want = io_buf_len;
        }
        n = fs_read_chunk(fd, io_buf, want);
        if (n <= 0 || (uint32_t)n > want) {
            (void)close_and_record(st, fd);
            quarantine_partial_slot(ms, dram_dst, spec->dram_body_va,
                                    pass2_written, SD_DYNLOAD_ERR_IO);
            return SD_DYNLOAD_ERR_IO;
        }
        copy_bytes(dram_dst + pass2_written, io_buf, (uint32_t)n);
        pass2_crc = sd_dynload_crc32_update(pass2_crc, io_buf, (uint32_t)n);
        pass2_written += (uint32_t)n;
    }

    /* Verify exact EOF in Pass 2 (no trailing bytes appended mid-read) */
    if (fw_fs_read(fd, &extra_byte, 1u, &extra_read) != 0 || extra_read != 0u) {
        (void)close_and_record(st, fd);
        quarantine_partial_slot(ms, dram_dst, spec->dram_body_va,
                                pass2_written, SD_DYNLOAD_ERR_PASS2_MISMATCH);
        return SD_DYNLOAD_ERR_PASS2_MISMATCH;
    }

    close_rc = close_and_record(st, fd);
    pass2_crc ^= 0xFFFFFFFFu;

    if (close_rc != SD_DYNLOAD_OK) {
        quarantine_partial_slot(ms, dram_dst, spec->dram_body_va,
                                pass2_written, close_rc);
        return close_rc;
    }

    if (pass2_written != expected_body_len || pass2_crc != expected_body_crc) {
        quarantine_partial_slot(ms, dram_dst, spec->dram_body_va,
                                pass2_written, SD_DYNLOAD_ERR_PASS2_MISMATCH);
        return SD_DYNLOAD_ERR_PASS2_MISMATCH;
    }

    cache_clean_inv_range(spec->dram_body_va, pass2_written);

    ms->bytes_written = pass2_written;
    ms->body_crc32 = pass2_crc;
    ms->body_bc_word = rd_le32(dram_dst + 0xBCu);
    ms->slot_invalid = 0u;
    ms->partial_bytes_cleared = 0u;
    ms->last_rc = SD_DYNLOAD_OK;
    if (is_z8m1) {
        ms->status = SD_MODEL_ST_LOADED_Z8M1;
    } else if (pass2_written == spec->body_size) {
        ms->status = SD_MODEL_ST_LOADED_RAW;
    } else {
        ms->status = SD_MODEL_ST_LOADED_RAW_ALT;
    }
    return SD_DYNLOAD_OK;
}

int32_t sd_dynload_load_all_models(sd_dynload_state_t *st,
                                   uint8_t *io_buf, uint32_t io_buf_len, uint32_t flags) {
    uint32_t i;
    int32_t loaded_cnt = 0;
    int32_t first_err = SD_DYNLOAD_OK;
    if (!st || !io_buf || io_buf_len < 256u || io_buf_len > SD_DYNLOAD_IO_BUF_MAX) {
        return SD_DYNLOAD_ERR_ARG;
    }
    for (i = 0u; i < SD_MODEL_SLOT_COUNT; i++) {
        int32_t rc = sd_dynload_load_model(st, i, io_buf, io_buf_len, flags);
        if (rc == SD_DYNLOAD_OK) {
            loaded_cnt++;
        } else if (rc < 0 && first_err == SD_DYNLOAD_OK) {
            first_err = rc;
        }
    }
    if (first_err < 0) {
        return first_err;
    }
    return loaded_cnt;
}

/* ---------------- Pure-Integer AArch64 arena_v35.bin Relocator ---------------- */
static int32_t lookup_u64_pair(const u64_pair_t *tbl, uint32_t count, uint64_t key, uint64_t *out) {
    uint32_t i;
    for (i = 0u; i < count; i++) {
        if (tbl[i].src_va == key) {
            *out = tbl[i].dst_va;
            return 1;
        }
    }
    return 0;
}

static int32_t is_unchanged_const64(uint64_t val) {
    uint32_t i;
    for (i = 0u; i < 4u; i++) {
        if (k_unchanged_const64[i] == val) {
            return 1;
        }
    }
    return 0;
}

int32_t sd_dynload_relocate_arena(const uint8_t *src_raw, uint32_t src_len,
                                  uint8_t *dst_rw, uint32_t dst_rw_cap,
                                  uint64_t target_rx_va,
                                  uint32_t expected_crc32, uint32_t flags,
                                  sd_arena_reloc_stats_t *out_stats) {
    uint32_t in_crc;
    uint32_t off;
    uint32_t idx;
    uint32_t i;
    uint32_t br_cnt = 0u;
    uint32_t c64_cnt = 0u;
    uint32_t dyn_cnt = 0u;
    uint64_t src_va_u64;
    uint64_t dst_va_u64;

    if (!src_raw || !dst_rw || src_len != ARENA_V35_SIZE || dst_rw_cap < ARENA_V35_SIZE ||
        (dst_rw_cap & 3u) != 0u || (target_rx_va & 3ULL) != 0ULL) {
        return SD_DYNLOAD_ERR_ARG;
    }
    /* Production build forbids test-only CRC/ICACHE bypass flags */
    if ((flags & (SD_DYNLOAD_FLAG_SKIP_CRC_CHECK | SD_DYNLOAD_FLAG_SKIP_ICACHE_SYNC)) != 0u) {
        return SD_DYNLOAD_ERR_ARG;
    }
    src_va_u64 = (uint64_t)(uintptr_t)src_raw;
    dst_va_u64 = (uint64_t)(uintptr_t)dst_rw;
    if ((dst_va_u64 & 3ULL) != 0ULL) {
        return SD_DYNLOAD_ERR_ARG;
    }
    if (target_rx_va > UINT64_MAX - (uint64_t)ARENA_V35_SIZE ||
        src_va_u64 > UINT64_MAX - (uint64_t)src_len ||
        dst_va_u64 > UINT64_MAX - (uint64_t)dst_rw_cap) {
        return SD_DYNLOAD_ERR_ADDR_OVERFLOW;
    }
    /* Enforce strict non-overlap between source and destination RW intervals */
    if (ranges_overlap(src_va_u64, (uint64_t)src_len, dst_va_u64, (uint64_t)dst_rw_cap)) {
        return SD_DYNLOAD_ERR_OVERLAP;
    }
    /* Hard guard: destination RW must never overlap DSP ELF#2 pool */
    if (ranges_overlap(dst_va_u64, (uint64_t)dst_rw_cap,
                       C103_ELF2_POOL_START_VA,
                       C103_ELF2_POOL_END_VA - C103_ELF2_POOL_START_VA)) {
        return SD_DYNLOAD_ERR_GATE_ELF2_GUARD;
    }
    /* Enforce registered RX/RW physical alias pair contract before any write:
     * strictly (0x40940000, 0x0A16340000) or in-place (0x401E4000, 0x401E4000). */
    if (!((target_rx_va == SD_DYNLOAD_ARENA_RX_VA && dst_va_u64 == SD_DYNLOAD_ARENA_RW_VA) ||
          (target_rx_va == ARENA_V35_ORIG_VA && dst_va_u64 == ARENA_V35_ORIG_VA))) {
        return SD_DYNLOAD_ERR_BAD_ALIAS_PAIR;
    }

    in_crc = sd_dynload_crc32_update(0xFFFFFFFFu, src_raw, src_len) ^ 0xFFFFFFFFu;
    if (expected_crc32 != 0u && in_crc != expected_crc32) {
        return SD_DYNLOAD_ERR_BODY_CRC;
    }

    /* Copy raw arena into writable destination and zero [992, 1280) */
    copy_bytes(dst_rw, src_raw, ARENA_V35_SIZE);
    zero_bytes(dst_rw + ARENA_V35_ZERO_START, ARENA_V35_ZERO_END - ARENA_V35_ZERO_START);

    /* Pass 1: Relocate all external B / BL instructions (UB-free signed arithmetic) */
    for (off = 0u; off < ARENA_V35_SIZE; off += 4u) {
        uint32_t w;
        if (off >= ARENA_V35_ZERO_START && off < ARENA_V35_ZERO_END) {
            continue;
        }
        w = rd_le32(dst_rw + off);
        if ((w & 0x7C000000u) == 0x14000000u) {
            uint32_t link = (w & 0x80000000u);
            uint32_t uimm26 = w & 0x03FFFFFFu;
            int64_t simm26 = (uimm26 & 0x02000000u)
                             ? ((int64_t)uimm26 - 0x04000000LL)
                             : (int64_t)uimm26;
            uint64_t orig_va = ARENA_V35_ORIG_VA + (uint64_t)off;
            uint64_t orig_tgt = (uint64_t)((int64_t)orig_va + (simm26 * 4LL));
            if (orig_tgt < ARENA_V35_ORIG_VA || orig_tgt >= ARENA_V35_ORIG_VA + ARENA_V35_SIZE) {
                uint64_t new_tgt = 0ULL;
                uint64_t site_va = target_rx_va + (uint64_t)off;
                int64_t delta;
                uint32_t new_w;
                if (!lookup_u64_pair(k_branch_map, 12u, orig_tgt, &new_tgt)) {
                    zero_bytes(dst_rw, ARENA_V35_SIZE);
                    return SD_DYNLOAD_ERR_UNMAPPED_BRANCH;
                }
                /* Overflow-safe signed branch range check */
                if (new_tgt >= site_va) {
                    uint64_t diff = new_tgt - site_va;
                    if (diff > 0x07FFFFFCULL || (diff & 3ULL) != 0ULL) {
                        zero_bytes(dst_rw, ARENA_V35_SIZE);
                        return SD_DYNLOAD_ERR_BRANCH_RANGE;
                    }
                    delta = (int64_t)diff;
                } else {
                    uint64_t diff = site_va - new_tgt;
                    if (diff > 0x08000000ULL || (diff & 3ULL) != 0ULL) {
                        zero_bytes(dst_rw, ARENA_V35_SIZE);
                        return SD_DYNLOAD_ERR_BRANCH_RANGE;
                    }
                    delta = -(int64_t)diff;
                }
                new_w = (link ? 0x94000000u : 0x14000000u) |
                        ((uint32_t)((uint64_t)(delta >> 2)) & 0x03FFFFFFu);
                wr_le32(dst_rw + off, new_w);
                br_cnt++;
            }
        }
    }

    /* Pass 2: Relocate 64-bit MOVZ + MOVK constant chains */
    for (idx = 0u; idx < (ARENA_V35_SIZE / 4u); idx++) {
        uint32_t w;
        uint32_t rd;
        uint64_t val;
        uint32_t chain_off[4];
        uint8_t  chain_sh[4];
        uint32_t chain_len = 0u;
        uint32_t k;

        off = idx * 4u;
        if (off >= ARENA_V35_ZERO_START && off < ARENA_V35_ZERO_END) {
            continue;
        }
        w = rd_le32(dst_rw + off);
        /* Match MOVZ Xd, #imm16, LSL #0 */
        if ((w & 0xFFE00000u) != 0xD2800000u) {
            continue;
        }
        rd = w & 0x1Fu;
        val = (uint64_t)((w >> 5) & 0xFFFFu);
        chain_off[0] = off;
        chain_sh[0] = 0u;
        chain_len = 1u;

        for (k = 1u; k <= 6u && (idx + k) < (ARENA_V35_SIZE / 4u); k++) {
            uint32_t noff = (idx + k) * 4u;
            uint32_t nw;
            if (noff >= ARENA_V35_ZERO_START && noff < ARENA_V35_ZERO_END) {
                break;
            }
            nw = rd_le32(dst_rw + noff);
            /* Match MOVK Xd, #imm16, LSL #sh with same rd */
            if ((nw & 0xFF800000u) == 0xF2800000u && (nw & 0x1Fu) == rd) {
                uint32_t hw = (nw >> 21) & 3u;
                uint32_t sh = hw * 16u;
                if (chain_len < 4u) {
                    val |= ((uint64_t)((nw >> 5) & 0xFFFFu)) << sh;
                    chain_off[chain_len] = noff;
                    chain_sh[chain_len] = (uint8_t)sh;
                    chain_len++;
                }
            }
        }

        if (chain_len >= 2u && val >= 0x40000000ULL) {
            uint64_t new_val = 0ULL;
            uint32_t c;
            if (is_unchanged_const64(val)) {
                continue;
            }
            if (!lookup_u64_pair(k_const64_map, 17u, val, &new_val)) {
                zero_bytes(dst_rw, ARENA_V35_SIZE);
                return SD_DYNLOAD_ERR_UNMAPPED_CONST64;
            }
            for (c = 0u; c < chain_len; c++) {
                uint32_t sh = (uint32_t)chain_sh[c];
                uint32_t imm16 = (uint32_t)((new_val >> sh) & 0xFFFFu);
                uint32_t new_w;
                if (sh == 0u) {
                    new_w = 0xD2800000u | (imm16 << 5) | rd;
                } else {
                    new_w = 0xF2800000u | ((sh / 16u) << 21) | (imm16 << 5) | rd;
                }
                wr_le32(dst_rw + chain_off[c], new_w);
            }
            c64_cnt++;
        }
    }

    /* Pass 3: Apply 19 struct offset patches with preimage verification & isolation */
    for (i = 0u; i < 19u; i++) {
        uint32_t cur = rd_le32(dst_rw + k_struct_patches[i].off);
        if (cur != k_struct_patches[i].old_word) {
            zero_bytes(dst_rw, ARENA_V35_SIZE);
            return SD_DYNLOAD_ERR_STRUCT_PREIMAGE;
        }
        wr_le32(dst_rw + k_struct_patches[i].off, k_struct_patches[i].new_word);
    }

    /* Pass 4 (Optional): Apply 6 Dynamic-Area AF S1 mode-2 allowlist patches */
    if ((flags & SD_DYNLOAD_FLAG_APPLY_DYN_S1) != 0u) {
        for (i = 0u; i < 6u; i++) {
            uint32_t cur = rd_le32(dst_rw + k_dyn_s1_patches[i].off);
            if (cur != k_dyn_s1_patches[i].old_word) {
                zero_bytes(dst_rw, ARENA_V35_SIZE);
                return SD_DYNLOAD_ERR_DYN_PREIMAGE;
            }
            wr_le32(dst_rw + k_dyn_s1_patches[i].off, k_dyn_s1_patches[i].new_word);
        }
        dyn_cnt = 6u;
    }

    if (out_stats) {
        out_stats->relocated_branches = br_cnt;
        out_stats->relocated_const64 = c64_cnt;
        out_stats->struct_patches = 19u;
        out_stats->dyn_s1_patches = dyn_cnt;
        out_stats->input_crc32 = in_crc;
        out_stats->output_crc32 = sd_dynload_crc32_update(0xFFFFFFFFu, dst_rw, ARENA_V35_SIZE) ^ 0xFFFFFFFFu;
    }
    return SD_DYNLOAD_OK;
}

int32_t sd_dynload_load_arena_from_sd(sd_dynload_state_t *st,
                                      uint8_t *io_buf, uint32_t io_buf_len,
                                      uint64_t target_rx_va, uint64_t target_rw_va,
                                      uint32_t target_rw_cap, uint32_t flags) {
    int32_t fd;
    int32_t n;
    int32_t close_rc;
    uint32_t extra_read = 0u;
    uint8_t extra_byte = 0u;
    int32_t rc;
    uint32_t pub_flags;
    uint64_t io_va;
    uint64_t st_va;
    sd_arena_reloc_stats_t stats;

    if (!st || !io_buf || io_buf_len < ARENA_V35_SIZE || io_buf_len > SD_DYNLOAD_IO_BUF_MAX ||
        target_rx_va == 0ULL || target_rw_va == 0ULL ||
        (target_rx_va & 3ULL) != 0ULL || (target_rw_va & 3ULL) != 0ULL ||
        target_rw_cap < ARENA_V35_SIZE || (target_rw_cap & 3u) != 0u) {
        return SD_DYNLOAD_ERR_ARG;
    }
    if ((flags & (SD_DYNLOAD_FLAG_SKIP_CRC_CHECK | SD_DYNLOAD_FLAG_SKIP_ICACHE_SYNC)) != 0u) {
        return SD_DYNLOAD_ERR_ARG;
    }
    io_va = (uint64_t)(uintptr_t)io_buf;
    st_va = (uint64_t)(uintptr_t)st;
    if (target_rx_va > UINT64_MAX - (uint64_t)ARENA_V35_SIZE ||
        target_rw_va > UINT64_MAX - (uint64_t)target_rw_cap ||
        io_va > UINT64_MAX - (uint64_t)io_buf_len ||
        st_va > UINT64_MAX - (uint64_t)sizeof(sd_dynload_state_t)) {
        return SD_DYNLOAD_ERR_ADDR_OVERFLOW;
    }
    if (ranges_overlap(io_va, (uint64_t)io_buf_len, target_rw_va, (uint64_t)target_rw_cap) ||
        ranges_overlap(st_va, (uint64_t)sizeof(sd_dynload_state_t), target_rw_va, (uint64_t)target_rw_cap)) {
        return SD_DYNLOAD_ERR_OVERLAP;
    }
    if (ranges_overlap(target_rw_va, (uint64_t)target_rw_cap,
                       C103_ELF2_POOL_START_VA,
                       C103_ELF2_POOL_END_VA - C103_ELF2_POOL_START_VA)) {
        return SD_DYNLOAD_ERR_GATE_ELF2_GUARD;
    }
    /* Enforce unique registered physical RX/RW alias pair (0x40940000, 0x0A16340000)
     * strictly matching trampoline #2 fixed target 0x40941D50 before write, cache maint, or stlr publish */
    if (!(target_rx_va == SD_DYNLOAD_ARENA_RX_VA && target_rw_va == SD_DYNLOAD_ARENA_RW_VA)) {
        return SD_DYNLOAD_ERR_BAD_ALIAS_PAIR;
    }

    publish_state_flags(st, 0u);
    st->arena_s1_va = 0ULL;
    st->arena_s2_va = 0ULL;
    st->arena_close_err = 0u;

    fd = fw_fs_open(k_arena_sd_path, 0u, 0u);
    if (fd < 0) {
        st->arena_last_rc = SD_DYNLOAD_SKIP_NOFILE;
        return SD_DYNLOAD_SKIP_NOFILE;
    }

    n = fs_read_chunk(fd, io_buf, ARENA_V35_SIZE);
    if (n < 0) {
        (void)close_and_record(st, fd);
        st->arena_last_rc = SD_DYNLOAD_ERR_IO;
        return SD_DYNLOAD_ERR_IO;
    }
    if ((uint32_t)n != ARENA_V35_SIZE) {
        (void)close_and_record(st, fd);
        st->arena_last_rc = SD_DYNLOAD_ERR_SIZE_MISMATCH;
        return SD_DYNLOAD_ERR_SIZE_MISMATCH;
    }
    /* Verify exact EOF (no trailing bytes) */
    rc = fw_fs_read(fd, &extra_byte, 1u, &extra_read);
    close_rc = close_and_record(st, fd);
    if (close_rc != SD_DYNLOAD_OK) {
        st->arena_close_err = 1u;
        st->arena_last_rc = close_rc;
        return close_rc;
    }
    if (rc != 0 || extra_read != 0u) {
        st->arena_last_rc = SD_DYNLOAD_ERR_SIZE_MISMATCH;
        return SD_DYNLOAD_ERR_SIZE_MISMATCH;
    }

    zero_bytes((uint8_t *)&stats, (uint32_t)sizeof(stats));
    rc = sd_dynload_relocate_arena(io_buf, ARENA_V35_SIZE,
                                   (uint8_t *)(uintptr_t)target_rw_va, target_rw_cap,
                                   target_rx_va, ARENA_V35_CRC32_ORIG,
                                   flags, &stats);
    if (rc != SD_DYNLOAD_OK) {
        cache_clean_inv_range(target_rw_va, ARENA_V35_SIZE);
        st->arena_last_rc = rc;
        return rc;
    }

    cache_sync_code_range(target_rw_va, target_rx_va, ARENA_V35_SIZE);

    st->arena_stats = stats;
    st->arena_s1_va = target_rx_va + ARENA_V35_S1_OFFSET;
    st->arena_s2_va = target_rx_va + ARENA_V35_S2_OFFSET;
    st->dyn_stub_va = SD_DYNLOAD_DEFAULT_DYN_STUB_VA;
    pub_flags = SD_STATE_FLAG_ARENA_ACTIVE |
                (((flags & SD_DYNLOAD_FLAG_APPLY_DYN_S1) != 0u) ? SD_STATE_FLAG_DYN_AF_ENABLED : 0u);
    publish_state_flags(st, pub_flags);
    st->arena_last_rc = SD_DYNLOAD_OK;
    return SD_DYNLOAD_OK;
}

__attribute__((section(".text.entry")))
int32_t wl_patch_entry(fxcore_loader_api_t *api) {
    sd_dynload_state_t *st;
    uint8_t *io_buf;
    uint32_t flags = SD_DYNLOAD_FLAG_APPLY_DYN_S1;
    int32_t models_rc;
    int32_t arena_rc;

    if (api == NULL ||
        api->abi_version != FXCORE_ABI_VERSION ||
        api->struct_size != (uint32_t)sizeof(fxcore_loader_api_t) ||
        api->loader_id != FXCORE_LOADER_ID_C103_ZS2) {
        return SD_DYNLOAD_ERR_ARG;
    }

    /* Always use verified independent RAM region 0x0A16580000 (no overlap with LUT/FC or OG flight) */
    st = (sd_dynload_state_t *)(uintptr_t)SD_DYNLOAD_STATE_VA;
    io_buf = (uint8_t *)(uintptr_t)SD_DYNLOAD_IO_BUF_VA;

    /* FIRST write operation: atomically revoke Arena/DYN activation before any state init */
    publish_state_flags(st, 0u);
    sd_dynload_init_state(st, api);
    models_rc = sd_dynload_load_all_models(st, io_buf, SD_DYNLOAD_IO_BUF_SIZE, 0u);
    if (models_rc < 0) {
        /* Atomic failure abort: do NOT load or activate Arena on model error */
        publish_state_flags(st, 0u);
        return models_rc;
    }
    arena_rc = sd_dynload_load_arena_from_sd(st, io_buf, SD_DYNLOAD_IO_BUF_SIZE,
                                             SD_DYNLOAD_ARENA_RX_VA,
                                             SD_DYNLOAD_ARENA_RW_VA,
                                             SD_DYNLOAD_ARENA_WIN_SIZE,
                                             flags);
    if (arena_rc < 0) {
        publish_state_flags(st, 0u);
        return arena_rc;
    }
    return SD_DYNLOAD_OK;
}
