#ifndef SD_DYNLOAD_C103_H
#define SD_DYNLOAD_C103_H

#include <stdint.h>
#include <stddef.h>

/* FXCore ABI v3 (Z50II C1.03) Constants - strictly aligned with W3-A fxcore_abi_c103.h */
#define FXCORE_ABI_VERSION              3u
#define FXCORE_LOADER_ID_C103_ZS2       0x5A500106u
#define FXCORE_LOADER_ID_C103           FXCORE_LOADER_ID_C103_ZS2
#define FXCORE_WL_MAGIC                 0x32354C57u /* "WL52" */
#define FXCORE_PATCH_RX_VA              0x40900000ULL
#define FXCORE_PATCH_EFF_MAX            0x001C0000ULL
#define FXCORE_DRAM_ALIAS_DELTA         0x09D5A00000ULL
#define FXCORE_PATCH_RW_VA              (FXCORE_PATCH_RX_VA + FXCORE_DRAM_ALIAS_DELTA)

/*
 * Independent non-overlapping state RAM sub-region inside FXCORE_RAM_EXT_VA:
 *   - FXCORE_OG_FLIGHT_VA   : 0x0A164C0000..0x0A164FFFFF (used by FXCore OG + WL_LUT_FC)
 *   - WL_LUT_FC extended RAM: 0x0A164C0000..0x0A1657FFFF (768 KiB)
 *   - FXCORE_RAM_EXT_VA     : 0x0A16580000..0x0A1659FFFF (128 KiB, zeroed by early_boot_remap)
 *   - FXCORE_RAM_PRIMARY_VA : 0x0A165F0000..0x0A165FFFFF (Loader RAM at 0x0A165FF000)
 * sd_dynload owns 0x0A16580000..0x0A16584FFF (20 KiB total: 4 KiB state + 16 KiB IO buffer).
 */
#define FXCORE_RAM_EXT_VA               0x0A16580000ULL
#define FXCORE_RAM_EXT_SIZE             0x00020000u
#define SD_DYNLOAD_RAM_BASE_VA          FXCORE_RAM_EXT_VA
#define SD_DYNLOAD_STATE_VA             (SD_DYNLOAD_RAM_BASE_VA + 0x000000ULL) /* 4 KiB */
#define SD_DYNLOAD_IO_BUF_VA            (SD_DYNLOAD_RAM_BASE_VA + 0x001000ULL) /* 16 KiB */
#define SD_DYNLOAD_IO_BUF_SIZE          0x004000u                               /* 16 KiB */
#define SD_DYNLOAD_IO_BUF_MAX           0x100000u                               /* 1 MiB explicit API cap */

/* Default FXCore RX/RW sub-window for relocated arena_v35.bin (7,600 B) */
#define SD_DYNLOAD_ARENA_RX_VA          0x40940000ULL
#define SD_DYNLOAD_ARENA_RW_VA          (SD_DYNLOAD_ARENA_RX_VA + FXCORE_DRAM_ALIAS_DELTA)
#define SD_DYNLOAD_ARENA_WIN_SIZE       0x002000u /* 8 KiB reserved window for 7,600 B arena */

/* Default Clean-Room dynappend stub VA (inside trampoline blob @ 0x408F0000) */
#define SD_DYNLOAD_TRAMP_BASE_VA        0x408F0000ULL
#define SD_DYNLOAD_DEFAULT_DYN_STUB_VA  0x408F0800ULL

/* Verified C1.03 Filesystem Anchors (3-arg open, 4-arg read, 1-arg close) */
#define C103_FW_FS_OPEN                 0x402E2C60ULL
#define C103_FW_FS_CLOSE                0x402E2CC0ULL
#define C103_FW_FS_READ                 0x402E2D60ULL

/* Verified C1.03 Safety Gate & Model Anchors (W2-C1 Closed Audit) */
#define C103_ARENA_BASE_PTR_VA          0x0A02F9B8B8ULL
#define C103_ARENA_BASE_EXPECTED        0x0A00200000ULL
#define C103_IPU_ASYNC_SUBMIT_VA        0x40C90E40ULL

/* Hard Boundary: DSP ELF#2 pool (NEVER TOUCH per W2-C1 NO-GO verdict) */
#define C103_ELF2_POOL_START_VA         0x0A01800000ULL
#define C103_ELF2_POOL_END_VA           0x0A02800000ULL

/* Resident IPU DRAM Model Slots (PCNNP 740 / 744 / 754) */
#define C103_PCNNP740_DRAM_BODY_VA      0x0A00EAC0B0ULL
#define C103_PCNNP740_BODY_SIZE         1165636u      /* 0x11C944 (stock NOR +0x20) */
#define C103_PCNNP740_ALT_SHORT_SIZE    1165604u      /* 0x11C924 (legacy -0x20 compat) */
#define C103_PCNNP740_DONE_VA           0x0A028136FCULL
#define C103_PCNNP740_STOCK_BC_WORD     0xC378BE27u

#define C103_PCNNP744_DRAM_BODY_VA      0x0A0124C0B0ULL
#define C103_PCNNP744_BODY_SIZE         1543726u      /* 0x178E2E */
#define C103_PCNNP744_DONE_VA           0x0A02813760ULL
#define C103_PCNNP744_STOCK_BC_WORD     0xBBB53A29u

#define C103_PCNNP754_DRAM_BODY_VA      0x0A013CC0B0ULL
#define C103_PCNNP754_BODY_SIZE         1540550u      /* 0x1781C6 */
#define C103_PCNNP754_DONE_VA           0x0A02813774ULL
#define C103_PCNNP754_STOCK_BC_WORD     0x28D7AF46u

/* Z8M1 64-byte Container Header */
#define Z8M1_MAGIC                      0x314D385Au   /* "Z8M1" */
#define Z8M1_VERSION                    1u
#define Z8M1_HDR_SIZE                   64u

/* arena_v35.bin Constants */
#define ARENA_V35_ORIG_VA               0x401E4000ULL
#define ARENA_V35_SIZE                  7600u
#define ARENA_V35_CRC32_ORIG            0xDAAFDF6Du
#define ARENA_V35_ZERO_START            992u
#define ARENA_V35_ZERO_END              1280u
#define ARENA_V35_S1_OFFSET             0x0000u
#define ARENA_V35_S2_OFFSET             0x1D50u

/* Model Slot Indices */
#define SD_MODEL_SLOT_740               0u
#define SD_MODEL_SLOT_744               1u
#define SD_MODEL_SLOT_754               2u
#define SD_MODEL_SLOT_COUNT             3u

/* Loader Flags */
#define SD_DYNLOAD_FLAG_ALLOW_740_SHORT_RAW  (1u << 0)
#define SD_DYNLOAD_FLAG_APPLY_DYN_S1         (1u << 1)
#define SD_DYNLOAD_FLAG_SKIP_CRC_CHECK       (1u << 2) /* rejected in production build */
#define SD_DYNLOAD_FLAG_SKIP_ICACHE_SYNC     (1u << 3) /* rejected in production build */

/* Unified atomic 32-bit state_flags bits (published via stlr, read via ldar) */
#define SD_STATE_FLAG_ARENA_ACTIVE      (1u << 0)
#define SD_STATE_FLAG_DYN_AF_ENABLED    (1u << 1)

/* State Magic & Return Codes */
#define SD_DYNLOAD_STATE_MAGIC          0x33444453u   /* "SDD3" */

#define SD_DYNLOAD_OK                    0
#define SD_DYNLOAD_SKIP_NOFILE           1
#define SD_DYNLOAD_ERR_ARG              -1
#define SD_DYNLOAD_ERR_GATE_ARENA       -2
#define SD_DYNLOAD_ERR_GATE_DONE        -3
#define SD_DYNLOAD_ERR_GATE_IPU_BUSY    -4
#define SD_DYNLOAD_ERR_GATE_ELF2_GUARD  -5
#define SD_DYNLOAD_ERR_IO               -6
#define SD_DYNLOAD_ERR_Z8M1_HDR         -7
#define SD_DYNLOAD_ERR_Z8M1_HDR_CRC     -8
#define SD_DYNLOAD_ERR_SIZE_MISMATCH    -9
#define SD_DYNLOAD_ERR_BODY_CRC         -10
#define SD_DYNLOAD_ERR_PASS2_MISMATCH   -11
#define SD_DYNLOAD_ERR_UNMAPPED_BRANCH  -12
#define SD_DYNLOAD_ERR_BRANCH_RANGE     -13
#define SD_DYNLOAD_ERR_UNMAPPED_CONST64 -14
#define SD_DYNLOAD_ERR_STRUCT_PREIMAGE  -15
#define SD_DYNLOAD_ERR_DYN_PREIMAGE     -16
#define SD_DYNLOAD_ERR_ADDR_OVERFLOW    -17
#define SD_DYNLOAD_ERR_CLOSE            -18
#define SD_DYNLOAD_ERR_GATE_IPU_UNARMED -19
#define SD_DYNLOAD_ERR_OVERLAP          -20
#define SD_DYNLOAD_ERR_BAD_ALIAS_PAIR   -21

/* Per-model status enum */
#define SD_MODEL_ST_UNTOUCHED           0u
#define SD_MODEL_ST_SKIPPED_NOFILE      1u
#define SD_MODEL_ST_LOADED_Z8M1         2u
#define SD_MODEL_ST_LOADED_RAW          3u
#define SD_MODEL_ST_LOADED_RAW_ALT      4u
#define SD_MODEL_ST_REJECTED            5u
#define SD_MODEL_ST_INVALIDATED         6u /* Pass 2 failed after partial write; slot zeroed & quarantined */

/* Exact W3-A FXCore ABI v3 API struct (192 B, matches fxcore_abi_c103.h) */
typedef void (*fxcore_tick_cb_t)(void);

typedef struct {
    uint32_t abi_version;
    uint32_t struct_size;
    uint32_t loader_id;
    uint32_t hook_slot_count;
    uint32_t capabilities;
    uint32_t profile;
    uint32_t patch_mount_gen;
    uint32_t patch_drive;
    uint64_t slot_valid_mask[2];
    uint64_t before_only_mask[2];
    int32_t  (*register_hook)(uint32_t slot_id, uint32_t stage, void *fn);
    int32_t  (*register_tick)(fxcore_tick_cb_t fn);
    uint32_t (*get_mount_gen)(uint32_t slot);
    uint64_t reserved[13];
} fxcore_loader_api_t;

_Static_assert(sizeof(fxcore_loader_api_t) == 192u, "ABI v3 API struct must be 192 B");

typedef struct {
    uint32_t relocated_branches;
    uint32_t relocated_const64;
    uint32_t struct_patches;
    uint32_t dyn_s1_patches;
    uint32_t input_crc32;
    uint32_t output_crc32;
} sd_arena_reloc_stats_t;

typedef struct {
    uint32_t model_id;
    uint32_t status;
    int32_t  last_rc;
    uint32_t bytes_written;
    uint32_t body_crc32;
    uint32_t body_bc_word;
    uint32_t slot_invalid;           /* 1 = quarantined after Pass 2 fault */
    uint32_t partial_bytes_cleared;  /* non-zero if Pass 2 zeroed partial write */
} sd_model_slot_state_t;

typedef struct {
    uint32_t magic;                  /* +0x00: SD_DYNLOAD_STATE_MAGIC */
    uint32_t abi_version;            /* +0x04: 3 */
    uint32_t loader_id;              /* +0x08: 0x5A500106 */
    /* Unified atomic 32-bit publication word (stlr / ldar; 0 = 100% stock passthrough)
     *   bit0 = SD_STATE_FLAG_ARENA_ACTIVE
     *   bit1 = SD_STATE_FLAG_DYN_AF_ENABLED */
    uint32_t state_flags;            /* +0x0C */
    uint32_t reserved_pad;           /* +0x10 (kept 0) */
    uint32_t close_err_count;        /* +0x14 */
    uint64_t arena_s1_va;            /* +0x18 */
    uint64_t arena_s2_va;            /* +0x20 */
    uint64_t dyn_stub_va;            /* +0x28 */
    /* Required IPU/DMA busy/idle gate VA for model DRAM writes (0 = unarmed, fail-closed) */
    uint64_t ipu_busy_va;            /* +0x30 */
    uint64_t ipu_submit_anchor_va;   /* +0x38 */
    /* Arena load diagnostics */
    int32_t  arena_last_rc;          /* +0x40 */
    uint32_t arena_close_err;        /* +0x44 */
    sd_arena_reloc_stats_t arena_stats; /* +0x48 (24 B) */
    /* Model load diagnostics */
    sd_model_slot_state_t models[SD_MODEL_SLOT_COUNT]; /* +0x60 (3 * 32 B) */
} sd_dynload_state_t;

_Static_assert(offsetof(sd_dynload_state_t, state_flags)    == 0x0Cu, "offset state_flags");
_Static_assert(offsetof(sd_dynload_state_t, arena_s1_va)    == 0x18u, "offset arena_s1_va");
_Static_assert(offsetof(sd_dynload_state_t, arena_s2_va)    == 0x20u, "offset arena_s2_va");
_Static_assert(offsetof(sd_dynload_state_t, dyn_stub_va)    == 0x28u, "offset dyn_stub_va");
_Static_assert(sizeof(sd_dynload_state_t) <= 0x1000u, "state must fit in 4 KiB");

/* Public C API
 * IPU/DMA Exclusivity Contract:
 *   - Production wl_patch_entry() leaves ipu_busy_va == 0 (fail-closed: returns -19
 *     and performs 0 model DRAM writes if any model file is present).
 *   - Explicit model-slot writes via sd_dynload_set_ipu_gate() + sd_dynload_load_model()
 *     are strictly restricted to an integration layer that holds an IPU-halted DMA
 *     exclusive window covering Pass 2 and any quarantine zero-wipe; single-shot
 *     polling of ipu_busy_va alone does NOT constitute DMA exclusivity.
 * Hot Re-Entry Contract:
 *   - sd_dynload_init_state() and wl_patch_entry() atomically publish state_flags=0
 *     via 32-bit stlr as their FIRST write. When magic == SD_DYNLOAD_STATE_MAGIC (hot re-entry),
 *     only fields requiring reset are cleared individually (no bulk zeroing, no 1-byte writes
 *     to state_flags); quarantined slots (slot_invalid != 0) never have status, slot_invalid,
 *     partial_bytes_cleared, or last_rc written during re-init, preserving continuous isolation
 *     until a subsequent full verified Pass 2 reload clears them.
 * Arena RX/RW Alias & Alignment Contract:
 *   - dst_rw_cap / target_rw_cap must be >= 7,600 B and 4-byte aligned (else -1).
 *   - sd_dynload_load_arena_from_sd() strictly requires the unique registered physical alias pair
 *     (0x40940000, 0x0A16340000) matching trampoline #2 fixed target 0x40941D50; any other pair
 *     (including in-place (0x401E4000, 0x401E4000) or (0x401E4000, 0x0A17004000)) returns -21
 *     with 0 target writes and state_flags=0 before any cache maintenance or stlr publication.
 *   - sd_dynload_relocate_arena() (pure-memory relocation, no cache sync or stlr publication)
 *     strictly allows only (0x40940000, 0x0A16340000) or in-place (0x401E4000, 0x401E4000),
 *     returning -21 with 0 target writes for any other pair (including (0x401E4000, 0x0A17004000)).
 */
int32_t  wl_patch_entry(fxcore_loader_api_t *api);
void     sd_dynload_init_state(sd_dynload_state_t *st, const fxcore_loader_api_t *api);
int32_t  sd_dynload_set_dyn_stub(sd_dynload_state_t *st, uint64_t stub_va);
int32_t  sd_dynload_set_ipu_gate(sd_dynload_state_t *st, uint64_t ipu_busy_va);
uint32_t sd_dynload_crc32_update(uint32_t crc, const uint8_t *data, uint32_t len);
int32_t  sd_dynload_load_model(sd_dynload_state_t *st, uint32_t slot_idx,
                               uint8_t *io_buf, uint32_t io_buf_len, uint32_t flags);
int32_t  sd_dynload_load_all_models(sd_dynload_state_t *st,
                                    uint8_t *io_buf, uint32_t io_buf_len, uint32_t flags);
int32_t  sd_dynload_relocate_arena(const uint8_t *src_raw, uint32_t src_len,
                                   uint8_t *dst_rw, uint32_t dst_rw_cap,
                                   uint64_t target_rx_va,
                                   uint32_t expected_crc32, uint32_t flags,
                                   sd_arena_reloc_stats_t *out_stats);
int32_t  sd_dynload_load_arena_from_sd(sd_dynload_state_t *st,
                                       uint8_t *io_buf, uint32_t io_buf_len,
                                       uint64_t target_rx_va, uint64_t target_rw_va,
                                       uint32_t target_rw_cap, uint32_t flags);

#endif /* SD_DYNLOAD_C103_H */
